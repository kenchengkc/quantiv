#!/usr/bin/env python3
"""Report ML coverage on the upcoming public earnings calendar."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime
import json
import math
import os
from pathlib import Path
import re
import sys

import pandas as pd

from calendar_reference import (
    DEFAULT_PUBLIC_FILE, MARKET_TZ, REPO_ROOT, _atomic_json,
    corrected_calendar_events, forecast_session_matches, normalize_timing,
)
from event_forecast_ledger import _forecast_id

sys.path.insert(0, str(REPO_ROOT / "apps/ml"))
sys.path.insert(0, str(REPO_ROOT / "tools"))
from frontend_data.forecast_artifacts import load_reported_event_keys  # noqa: E402
from ml.model_bundle import verify_monitor_receipt  # noqa: E402


VALIDATION = REPO_ROOT / "data/validation"
DISCOVERY_SOURCES = {"issuer_press_release": "GlobeNewswire", "sec_filing": "SEC"}
STOP_REASONS = {
    "HTTP 403": "HTTP 403", "HTTP 429": "HTTP 429", "Retry-After": "Retry requested",
    "request_limit": "Request limit reached", "time_limit": "Time limit reached",
    "consecutive_failures": "Repeated failures",
}
GAPS = {
    "unknown_session": "Session unconfirmed",
    "unsupported_session": "Unsupported session",
    "session_mismatch": "Calendar and screener sessions differ",
    "model_hold": "Model hold",
    "ledger_mismatch": "Displayed forecast could not be matched to the prediction ledger",
    "eligible_not_displayed": "Eligible forecast missing from screener",
    "unavailable": "No eligible forecast",
}


def _monitor(path: Path, public_dir: Path) -> dict:
    signed = verify_monitor_receipt(
        json.loads(path.with_suffix(".receipt.json").read_text()),
        ledger_path=path.with_name("prediction_ledger.parquet"), report_path=path,
    )
    report = json.loads(path.read_text())
    control = json.loads((public_dir / "control-plane.json").read_text())["model"]
    if (report.get("schema") != "quantiv.model-monitoring.v1"
            or report["publication_eligibility"].get("schema") != "quantiv.event-forecast-eligibility.v1"
            or report["snapshot_date"] != signed["snapshot_date"]
            or any(report[key] != control.get(key) for key in ("monitored_at", "snapshot_date"))):
        raise ValueError("Signed monitoring does not match the public control snapshot")
    return report


def _champion_scores(monitoring: Path, champion: str) -> dict:
    rows = pd.read_parquet(
        monitoring.with_name("prediction_ledger.parquet"),
        filters=[("bundle_id", "=", champion), ("role", "=", "champion")],
        columns=["act_symbol", "earnings_date", "snapshot_date", "model_horizon",
                 "scored_at", "timing", "prediction"],
    )
    return {
        (row.act_symbol, str(row.earnings_date)[:10], str(row.snapshot_date)[:10], row.model_horizon): row
        for row in rows.itertuples(index=False)
    }


def _ledger_match(row: dict, scores: dict) -> str:
    original = scores.get((row["ticker"], row["earnings_date"], row.get("ml_snapshot_date"),
                           row.get("model_horizon")))
    if original is not None:
        scored = pd.to_datetime(row["forecast_scored_at"], utc=True, errors="coerce")
        first = pd.to_datetime(original.scored_at, utc=True, errors="coerce")
        # The signed ledger keeps only the first score for an unchanged
        # snapshot. Weekend reruns can legitimately publish a later score.
        if first < scored:
            return "same_snapshot_rescore"
        if (first == scored and forecast_session_matches(original.timing, row["timing"])
                and round(original.prediction, 6) == row["em_ml_pct"]):
            return "exact"
    return "mismatch"


def _displayed_ml(row: dict, champion: str, eligible_ids: set[str]) -> bool:
    point = row.get("em_ml_pct")
    return (
        row.get("display_forecast_method") == "ml"
        and row.get("ml_publication_status") == "eligible" and row.get("ml_status") == "available"
        and type(point) in (int, float) and math.isfinite(point) and point > 0
        and row.get("display_forecast_pct") == point
        and row.get("forecast_model_bundle_id") == champion
        and row.get("forecast_id") in eligible_ids
        and row["forecast_id"] == _forecast_id({
            "act_symbol": row["ticker"], "earnings_date": row["earnings_date"],
            "scored_at": row.get("forecast_scored_at"), "model_bundle_id": champion,
        }, row.get("forecast_feature_hash") or "")
    )


def build_report(public_dir: Path, monitoring: Path, reconciliation: Path, as_of: date) -> dict:
    reference = json.loads((public_dir / "calendar-reference.json").read_text())
    screener = json.loads((public_dir / "screener.json").read_text())
    monitor = _monitor(monitoring, public_dir)
    policy = monitor["publication_eligibility"]
    eligible = set(policy["eligible_event_keys"])
    eligible_ids = set(policy["eligible_forecast_ids"])
    scores = _champion_scores(monitoring, monitor["champion_bundle_id"]) if eligible else {}
    held = {row["event_key"]: row["reasons"] for row in policy["held_events"]}
    reconciliation_data = json.loads(reconciliation.read_text()) if reconciliation.is_file() else {}
    run_day = datetime.fromisoformat(monitor["monitored_at"]).astimezone(MARKET_TZ).date()
    if reconciliation_data.get("window", {}).get("start") != run_day.isoformat():
        reconciliation_data = {}
    decisions = reconciliation_data.get("decisions", {})
    discovery_status = {}
    for source, stats in reconciliation_data.get("discovery_status", {}).items():
        if source not in DISCOVERY_SOURCES or not isinstance(stats, dict):
            continue
        numbers = {key: stats.get(key) for key in ("requests", "limit", "failures")}
        if all(type(n) is int and n >= 0 for n in numbers.values()):
            reason = stats.get("stop_reason")
            if reason is not None and (not isinstance(reason, str) or reason not in STOP_REASONS):
                reason = "unknown"
            discovery_status[source] = {
                **numbers, "stop_reason": reason,
                "status": stats.get("status") if stats.get("status") in ("ok", "partial", "error") else None,
            }
            if source == "issuer_press_release" and stats.get("channel") in ("financialcontent", "globenewswire"):
                discovery_status[source]["channel"] = stats["channel"]
                items = stats.get("feed_items")
                if isinstance(items, list) and all(i is None or type(i) is int and i >= 0 for i in items):
                    discovery_status[source]["feed_items"] = items

    displayed = {}
    for row in screener["events"]:
        key = f"{row['ticker']}|{row['earnings_date']}"
        if key in displayed:
            raise ValueError("Duplicate screener event")
        displayed[key] = row

    events = []
    calendar_keys = set()
    calendar = sorted(corrected_calendar_events(reference), key=lambda e: (e[1], e[0]))
    reported = load_reported_event_keys(public_dir, today=as_of) if any(day == as_of for _, day, _ in calendar) else set()
    for symbol, day, raw_session in calendar:
        key = f"{symbol}|{day}"
        if key in calendar_keys:
            raise ValueError("Conflicting calendar sessions")
        calendar_keys.add(key)
        row = displayed.get(key, {})
        if day < as_of or key in reported:
            continue

        session = normalize_timing(raw_session)
        decision = decisions.get(symbol, {})
        matches = (
            session != "unknown" and decision.get("date") == day.isoformat()
            and normalize_timing(decision.get("timing")) == session
        )

        ledger_match = None
        if session == "unknown":
            status = "unknown_session"
        elif session not in {"amc", "bmo"}:
            status = "unsupported_session"
        elif row and not forecast_session_matches(row.get("timing"), session):
            status = "session_mismatch"
        elif key in held:
            status = "model_hold"
        elif key not in eligible:
            status = "unavailable"
        elif _displayed_ml(row, monitor["champion_bundle_id"], eligible_ids):
            ledger_match = _ledger_match(row, scores)
            status = "ledger_mismatch" if ledger_match == "mismatch" else "published_ml"
        else:
            status = "eligible_not_displayed"
        event = {
            "ticker": symbol, "earnings_date": day.isoformat(), "timing": session,
            "timing_sources": decision.get("timing_sources", []) if matches else [],
            "status": status, "reasons": held.get(key, []), "ledger_match": ledger_match,
            "display_forecast_method": row.get("display_forecast_method"),
            "forecast_id": row.get("forecast_id") if status == "published_ml" else None,
        }
        discovery = decision.get("discovery")
        if matches and session in {"amc", "bmo"} and discovery:
            event["discovery"] = {name: discovery[name] for name in ("prior_date", "prior_timing", "sources")}
        events.append(event)

    outside = []
    for key in sorted((eligible | held.keys()) - calendar_keys):
        symbol, day = key.split("|")
        if date.fromisoformat(day) >= as_of:
            outside.append({
                "ticker": symbol, "earnings_date": day, "eligible": key in eligible,
                "status": "beyond_window" if day > reference["window"]["end"] else "not_on_calendar",
                "reasons": held.get(key, []),
            })
    counts = Counter(row["status"] for row in events)
    return {
        "schema": "quantiv.forecast-coverage.v1", "as_of": as_of.isoformat(),
        "window": reference["window"], "calendar_release_id": reference["release_id"],
        "monitored_at": monitor["monitored_at"], "snapshot_date": monitor["snapshot_date"],
        "champion_bundle_id": monitor["champion_bundle_id"],
        "counts": {"upcoming": len(events), "published_ml": counts["published_ml"],
                   **{key: counts[key] for key in GAPS}},
        "events": events, "outside_calendar": outside, "discovery_status": discovery_status,
    }


def summary(report: dict) -> str:
    counts = report["counts"]
    end = date.fromisoformat(report["window"]["end"])
    lines = [
        f"## Earnings forecasts for {report['as_of']}",
        "",
        f"ML forecasts appear for **{counts['published_ml']} of {counts['upcoming']}** upcoming events "
        f"through {end}.",
    ]
    rescored = sum(row["ledger_match"] == "same_snapshot_rescore" for row in report["events"])
    if rescored:
        lines.append(f"Later scores on the same snapshot account for **{rescored}** of those forecasts.")

    if report.get("discovery_status"):
        lines.extend(["", "| Source | Requests | Failed | Result |", "|---|---:|---:|---|"])
        for source, stats in report["discovery_status"].items():
            if stats["stop_reason"]:
                result = STOP_REASONS.get(stats["stop_reason"], "Stopped")
                if stats["status"] == "partial" and stats["stop_reason"] in {"request_limit", "time_limit"}:
                    result += " (partial results)"
            elif not stats["requests"]:
                result = "No lookups"
            elif stats["status"] == "error":
                result = "Source unavailable"
            elif stats["failures"] or stats["status"] == "partial":
                result = "Partial results"
            else:
                result = "Completed"
            label = DISCOVERY_SOURCES[source]
            if stats.get("channel") == "financialcontent":
                label += " via FinancialContent"
            lines.append(f"| {label} | {stats['requests']}/{stats['limit']} "
                         f"| {stats['failures']} | {result} |")
        lines.append("")

    discoveries = [row for row in report["events"] if row.get("discovery")]
    if discoveries:
        lines.extend(["", "| New sessions | Confirmed | Published ML |", "|---|---:|---:|"])
        for source, label in (("issuer_press_release", "Issuer releases"),
                              ("sec_filing", "SEC filings"), (None, "Unique events")):
            rows = [row for row in discoveries if source is None or source in row["discovery"]["sources"]]
            published = sum(row["status"] == "published_ml" for row in rows)
            lines.append(f"| {label} | {len(rows)} | {published} |")
        lines.append("")

    gaps = defaultdict(list)
    for event in report["events"]:
        if event["status"] in GAPS:
            # Only safe ticker characters may enter Markdown or workflow logs.
            symbol = event["ticker"]
            if not re.fullmatch(r"[A-Z0-9.-]{1,16}", symbol):
                symbol = "(invalid ticker)"
            reason = GAPS[event["status"]]
            if event["status"] == "model_hold":
                codes = [code for code in event["reasons"] if re.fullmatch(r"[a-z0-9_]{1,64}", code)]
                if codes:
                    reason += f" ({', '.join(codes)})"
            gaps[event["earnings_date"], reason].append(symbol)
    if gaps:
        lines.extend([
            f"{counts['unknown_session']} unconfirmed sessions · {counts['model_hold']} model holds · "
            f"{counts['eligible_not_displayed']} eligible forecasts missing from the screener",
            "", "| Report date | Reason | Tickers |", "|---|---|---|",
        ])
        for (day, reason), symbols in gaps.items():
            lines.append(f"| {day} | {reason} | {', '.join(symbols)} |")
    if report["outside_calendar"]:
        lines.extend(["", f"**{len(report['outside_calendar'])}** monitored outside this calendar."])
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-dir", type=Path, default=DEFAULT_PUBLIC_FILE.parent)
    parser.add_argument("--monitoring", type=Path, default=REPO_ROOT / "data/models/monitoring/latest_monitoring.json")
    parser.add_argument("--reconciliation", type=Path, default=VALIDATION / "earnings_calendar_reconciliation.json")
    parser.add_argument("--output", type=Path, default=VALIDATION / "forecast_coverage.json")
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(MARKET_TZ).date())
    args = parser.parse_args(argv)
    report = build_report(args.public_dir, args.monitoring, args.reconciliation, args.as_of)
    _atomic_json(args.output, report)
    markdown = summary(report)
    print(markdown, end="")
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as handle:
            handle.write(markdown)


if __name__ == "__main__":
    main()
