#!/usr/bin/env python3
"""Recover point-in-time forecasts for already-reported earnings events.

The frontend rebuild cannot recompute an earnings forecast after the event. This
tool walks prior pinned releases and legacy Git week bundles to restore the strongest pre-event
forecast that Quantiv actually published for each reported event:

    frozen ML forecast > IV-based options forecast > strict straddle.

Fresh post-event facts (realized move, EPS/revenue actuals, corrected timing)
remain authoritative. Only forecast/pricing fields are frozen from history.

Dry-run by default; pass --apply to rewrite week bundles, screener, and matching
symbol payloads.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = REPO_ROOT / "apps" / "frontend" / "public"
WEEKS_DIR = PUBLIC_DIR / "weeks"
SYMBOLS_DIR = PUBLIC_DIR / "symbols"
CALENDAR_REFERENCE = PUBLIC_DIR / "calendar-reference.json"

for package_root in (REPO_ROOT / "tools", REPO_ROOT / "apps" / "ml"):
    if str(package_root) not in sys.path:
        sys.path.insert(0, str(package_root))
from frontend_data.payloads import build_screener_payload  # noqa: E402
from frontend_data.shared import WEEK_OFFSETS  # noqa: E402
from frontend_data.forecast_artifacts import has_reported_actuals, load_reported_event_keys  # noqa: E402
from calendar_reference import corrected_calendar_events, forecast_session_matches, normalize_timing  # noqa: E402
from event_forecast_ledger import EASTERN, event_cutoffs  # noqa: E402
from ml.source_coverage import forecast_snapshot_sessions  # noqa: E402

EventKey = tuple[str, str]

FORECAST_FIELDS = {
    "as_of_date",
    "spot_price",
    "spot_price_as_of",
    "spot_price_source",
    "atm_strike",
    "atm_iv",
    "em_straddle_pct",
    "em_iv_pct",
    "em_straddle_abs",
    "expiry_date",
    "days_to_expiry",
    "lead_time_days",
    "skew_atm",
    "term_slope",
    "em_method",
    "confidence",
    "em_ml_pct",
    "em_ml_abs",
    "correction_factor",
    "model_horizon",
    "intervals_calibrated",
    "ml_snapshot_date",
    "p10",
    "p25",
    "p50",
    "p75",
    "p90",
    "display_forecast_pct",
    "display_forecast_method",
    "display_forecast_as_of",
    "ml_status",
    "options_status",
    "fallback_reason",
    "historical_event_count",
    "hist_move_med_4q",
    "forecast_frozen",
    "forecast_id",
    "forecast_model_bundle_id",
    "ml_publication_status",
    "ml_publication_reason",
    "forecast_scored_at",
    "forecast_published_at",
    "forecast_feature_cutoff_at",
    "forecast_prediction_deadline_at",
    "forecast_feature_snapshot_at",
    "forecast_feature_hash",
    "forecast_frozen_eligible",
}

# An option observation is one unit: never attach a new percentage to an old
# expiry, strike, or observation date. ML identity and quantiles are separate.
OPTION_FIELDS = {
    "as_of_date", "spot_price", "spot_price_as_of", "spot_price_source",
    "atm_strike", "atm_iv", "em_straddle_pct",
    "em_iv_pct", "em_straddle_abs", "expiry_date", "days_to_expiry",
    "lead_time_days", "skew_atm", "term_slope",
}

ML_HISTORY_FIELDS = {
    "em_ml_pct",
    "em_ml_abs",
    "correction_factor",
    "model_horizon",
    "intervals_calibrated",
    "ml_snapshot_date",
    "p10",
    "p25",
    "p50",
    "p75",
    "p90",
}

FROZEN_HISTORY_FIELDS = ML_HISTORY_FIELDS | {
    "display_forecast_pct",
    "display_forecast_method",
    "display_forecast_as_of",
    "forecast_id",
    "forecast_model_bundle_id",
    "ml_publication_status",
    "ml_publication_reason",
    "forecast_scored_at",
    "forecast_published_at",
    "forecast_feature_cutoff_at",
    "forecast_prediction_deadline_at",
    "forecast_feature_snapshot_at",
    "forecast_feature_hash",
    "forecast_frozen_eligible",
}


def _restoration_context(today: date) -> tuple[bool, set[str]]:
    policy_path = PUBLIC_DIR / 'control-plane.json'
    if policy_path.is_file():
        policy = json.loads(policy_path.read_text())
        active = (policy.get('model') or {}).get('publication_policy') == 'quantiv.event-forecast-eligibility.v1'
    else:
        active = False
    return active, load_reported_event_keys(PUBLIC_DIR, today=today)


def _can_restore_event(key: EventKey, event: dict, today: date,
                       context: tuple[bool, set[str]]) -> bool:
    if key[1] < today.isoformat():
        return True
    if key[1] > today.isoformat():
        return False
    policy_active, reported_keys = context
    if has_reported_actuals(event) or f'{key[0]}|{key[1]}' in reported_keys:
        return True
    return not policy_active and event.get('ml_publication_status') is None


def _missing_current_ml(event: dict) -> bool:
    return (event.get("ml_publication_status") == "held"
            and event.get("ml_publication_reason") == "no_eligible_current_forecast")


def _git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, check=True
    ).stdout


def _load_reference_membership() -> tuple[dict[EventKey, str], dict[str, str]]:
    payload = json.loads(CALENDAR_REFERENCE.read_text(encoding="utf-8"))
    membership = {(ticker, day.isoformat()): timing
                  for ticker, day, timing in corrected_calendar_events(payload)}
    return membership, payload["window"]


def _superseded_dates(membership: dict[EventKey, str], window: dict[str, str]) -> set[EventKey]:
    """Only discard exact date corrections corroborated by the current reference."""
    config = REPO_ROOT / "config" / "earnings_overrides.json"
    discarded = set()
    for rule in json.loads(config.read_text(encoding="utf-8"))["overrides"]:
        match = rule.get("match") or {}
        if set(match) != {"date"} or not window["start"] <= match["date"] <= window["end"]:
            continue
        key = (rule["symbol"].upper(), match["date"])
        action = rule.get("action", "set")
        replacement = (rule.get("set") or {}).get("date")
        if key not in membership and (
            action == "remove" or (action == "set" and (key[0], replacement) in membership)
        ):
            discarded.add(key)
    return discarded


def _history(path: Path) -> list[str]:
    rel = path.relative_to(REPO_ROOT).as_posix()
    return _git("log", "--format=%H", "--", rel).decode().split()


def _bundle_at(commit: str, path: Path) -> dict | None:
    rel = path.relative_to(REPO_ROOT).as_posix()
    try:
        return json.loads(_git("show", f"{commit}:{rel}"))
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        return None


def _commit_at(commit: str) -> datetime | None:
    try:
        raw = _git("show", "-s", "--format=%cI", commit).decode().strip()
        parsed = datetime.fromisoformat(raw)
    except (subprocess.CalledProcessError, UnicodeDecodeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _pinned_week_history(membership: dict, today: date) -> dict[str, list[tuple[datetime, bytes]]]:
    """Read the immutable bytes named by merged pins during the active weeks' publication window."""
    dates = {date.fromisoformat(day) for _, day in membership if day <= today.isoformat()}
    weeks = {day - timedelta(days=day.weekday()) for day in dates}
    if not weeks:
        return {}
    eviction = _git("log", "--first-parent", "-1", "--diff-filter=D", "--format=%H",
                    "--", "apps/frontend/public/weekly.json").decode().strip()
    if not eviction:
        return {}
    # A week first enters the builder max(WEEK_OFFSETS) Mondays in advance.
    # Include Sunday UTC to cover its local-date boundary.
    since = min(weeks) - timedelta(weeks=max(WEEK_OFFSETS), days=1)
    pin_path = "apps/frontend/frontend-release.json"
    commits = _git("log", "--first-parent", "--reverse", "--format=%H %cI",
                   f"--since={since}T00:00:00Z", f"{eviction}^..HEAD", "--", pin_path)
    history: dict[str, list[tuple[datetime, bytes]]] = {}
    seen_releases: set[bytes] = set()
    with tempfile.TemporaryDirectory(prefix="quantiv-week-history-") as directory:
        public = Path(directory) / "public"
        pointer = Path(directory) / "frontend-release.json"
        for line in commits.decode().splitlines():
            revision, stamp = line.split()
            pin = _git("show", f"{revision}:{pin_path}")
            if pin in seen_releases:
                continue
            seen_releases.add(pin)
            pointer.write_bytes(pin)
            env = {**os.environ, "FRONTEND_DEPLOYMENT_POINTER": str(pointer),
                   "PUBLIC_DIR": str(public), "RCLONE_BIN": os.environ.get("RCLONE_BIN", "rclone"),
                   "FRONTEND_RELEASE_REQUIRED": "1"}
            subprocess.run(["bash", "scripts/materialize_frontend_release.sh"], cwd=REPO_ROOT,
                           env=env, check=True)
            for monday in weeks:
                path = public / "weeks" / f"{monday}.json"
                if path.is_file():
                    entries = history.setdefault(path.name, [])
                    content = path.read_bytes()
                    if not entries or entries[-1][1] != content:
                        entries.append((datetime.fromisoformat(stamp), content))
    return history


def _week_publications(path: Path, pinned_weeks: list[tuple[datetime, bytes]]):
    for stamp, content in reversed(pinned_weeks):
        yield stamp, json.loads(content)
    for revision in _history(path):
        bundle = _bundle_at(revision, path)
        if bundle:
            yield _commit_at(revision), bundle


def _published_before_deadline(event: dict) -> bool:
    published = event.get("forecast_published_at")
    if not published:
        return False
    try:
        published_at = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
        earnings_date = date.fromisoformat(str(event.get("earnings_date") or "")[:10])
    except ValueError:
        return False
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    _feature_cutoff, prediction_deadline = event_cutoffs(
        earnings_date, event.get("timing")
    )
    return published_at.astimezone(EASTERN) <= prediction_deadline


def _positive(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _is_after_close(timing: Any) -> bool:
    normalized = str(timing or "").strip().lower()
    return normalized in {"after_market_close", "amc", "after_close"} or "after" in normalized


def _option_evidence_is_pre_event(event: dict) -> bool:
    earnings_date = str(event.get("earnings_date") or "")[:10]
    as_of = str(event.get("as_of_date") or "")[:10]
    if not earnings_date or not as_of:
        return False
    # Legacy public rows only have date-granular option provenance. A same-day
    # AMC row cannot prove it preceded the 15:55 cutoff, so require a prior
    # session here. Timestamped same-day evidence belongs in the new ledger.
    return as_of < earnings_date


def _forecast_rank(event: dict) -> tuple[int, str]:
    earnings_date = str(event.get("earnings_date") or "")[:10]
    ml = _positive(event.get("em_ml_pct"))
    ml_as_of = str(event.get("ml_snapshot_date") or "")[:10]
    ml_audited = (
        event.get("forecast_frozen_eligible") is True
        or _published_before_deadline(event)
    )
    if (
        ml is not None
        and ml_as_of
        and (not earnings_date or ml_as_of < earnings_date)
        and ml_audited
    ):
        return (4, str(event.get("forecast_scored_at") or event.get("forecast_published_at") or ml_as_of))

    as_of = str(event.get("as_of_date") or "")[:10]
    options_are_pre_event = _option_evidence_is_pre_event(event)
    iv = _positive(event.get("em_iv_pct"))
    if iv is not None and options_are_pre_event:
        return (3, as_of)

    strict = _positive(event.get("em_straddle_pct"))
    if strict is not None and options_are_pre_event:
        return (2, as_of)

    historical = _positive(event.get("hist_move_med_4q"))
    if historical is None and event.get("display_forecast_method") == "historical":
        historical = _positive(event.get("display_forecast_pct"))
    if historical is not None:
        return (1, str(event.get("display_forecast_as_of") or earnings_date))
    return (0, "")


def _candidate_for_session(candidate: dict, timing: str | None) -> dict | None:
    if forecast_session_matches(candidate.get("timing"), timing):
        return candidate
    # The four prior reactions are independent of this event's reaction window.
    # Build a median-only candidate so option and model provenance never cross it.
    median = _positive(candidate.get("hist_move_med_4q"))
    if median is None and candidate.get("display_forecast_method") == "historical":
        median = _positive(candidate.get("display_forecast_pct"))
    if median is None:
        return None
    return {"ticker": candidate["ticker"], "earnings_date": candidate["earnings_date"],
            "timing": timing, "hist_move_med_4q": median,
            "historical_event_count": candidate.get("historical_event_count")}


def _normalize_forecast(event: dict) -> dict:
    row = dict(event)
    if row.get("intervals_calibrated") is False:
        row.update({key: None for key in ("p10", "p25", "p50", "p75", "p90")})
    ml = _positive(row.get("em_ml_pct"))
    strict = _positive(row.get("em_straddle_pct"))
    iv = _positive(row.get("em_iv_pct"))
    options_are_pre_event = _option_evidence_is_pre_event(row)
    option_available = options_are_pre_event and (iv is not None or strict is not None)
    ml_audited = (
        row.get("forecast_frozen_eligible") is True
        or _published_before_deadline(row)
    )

    if ml is not None and ml_audited:
        row.update(
            {
                "em_method": "ml_lightgbm",
                "display_forecast_pct": ml,
                "display_forecast_method": "ml",
                "display_forecast_as_of": row.get("ml_snapshot_date")
                or row.get("as_of_date"),
                "ml_status": "available",
                "options_status": "decision_eligible" if option_available else "unavailable",
                "fallback_reason": None,
                "forecast_frozen": True,
                "forecast_frozen_eligible": True,
            }
        )
    elif iv is not None and options_are_pre_event:
        decision_eligible = strict is not None
        row.update(
            {
                "em_method": "options_math" if decision_eligible else row.get("em_method"),
                "display_forecast_pct": iv,
                "display_forecast_method": (
                    "options_math" if decision_eligible else "options_indicative"
                ),
                "display_forecast_as_of": row.get("as_of_date"),
                "ml_status": "unavailable_event",
                "options_status": "decision_eligible" if decision_eligible else "indicative",
                "fallback_reason": None if decision_eligible else "no_same_strike_pair",
                "forecast_frozen": True,
            }
        )
    elif strict is not None and options_are_pre_event:
        row.update(
            {
                "em_method": "options_math",
                "display_forecast_pct": strict,
                "display_forecast_method": "options_math",
                "display_forecast_as_of": row.get("as_of_date"),
                "ml_status": "unavailable_event",
                "options_status": "decision_eligible",
                "fallback_reason": None,
                "forecast_frozen": True,
            }
        )
    else:
        historical = _positive(row.get("hist_move_med_4q"))
        if historical is None and row.get("display_forecast_method") == "historical":
            historical = _positive(row.get("display_forecast_pct"))
        if historical is not None:
            row.update(
                {
                    "display_forecast_pct": historical,
                    "display_forecast_method": "historical",
                    "display_forecast_as_of": row.get("display_forecast_as_of")
                    or row.get("earnings_date"),
                    "ml_status": "unavailable_event",
                    "options_status": "unavailable",
                    "fallback_reason": row.get("fallback_reason") or "no_event_expiry",
                    "historical_event_count": int(row.get("historical_event_count") or 4),
                    "hist_move_med_4q": historical,
                    "forecast_frozen": True,
                }
            )
    return row


def _symbol_history_candidate(key: EventKey) -> dict | None:
    """Build point-in-time option evidence from the generated symbol history.

    Symbol history often retains the final event-day IV/straddle observation
    even after the compact week row has been rebuilt without forecast fields.
    Reusing that exact observation keeps the overview and symbol dashboard on
    the same frozen number without inventing a post-event estimate.
    """

    ticker, event_date = key
    path = SYMBOLS_DIR / f"{ticker}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    row = next(
        (
            item
            for item in payload.get("earnings_history") or []
            if str(item.get("date") or "")[:10] == event_date
        ),
        None,
    )
    if row is None:
        return None

    implied_as_of = str(row.get("implied_as_of") or "")[:10]
    if not implied_as_of:
        return None
    timing = row.get("timing")
    candidate: dict[str, Any] = {
        "ticker": ticker,
        "earnings_date": event_date,
        "timing": timing,
        "as_of_date": implied_as_of,
        "expiry_date": row.get("implied_expiration"),
        "days_to_expiry": row.get("implied_dte"),
        "lead_time_days": row.get("implied_lead_days"),
        "atm_strike": row.get("implied_atm_strike"),
        "atm_iv": row.get("implied_atm_iv"),
        "em_straddle_abs": row.get("implied_straddle_abs"),
        "em_straddle_pct": row.get("implied"),
    }

    atm_iv = _positive(row.get("implied_atm_iv"))
    dte = _positive(row.get("implied_dte"))
    if atm_iv is not None and dte is not None:
        candidate["em_iv_pct"] = atm_iv * math.sqrt(dte / 365.0)

    for field in ML_HISTORY_FIELDS:
        value = row.get(field)
        if value is not None:
            candidate[field] = value
    for field in (
        "forecast_id",
        "forecast_model_bundle_id",
        "ml_publication_status",
        "ml_publication_reason",
        "forecast_scored_at",
        "forecast_feature_cutoff_at",
        "forecast_prediction_deadline_at",
        "forecast_feature_snapshot_at",
        "forecast_feature_hash",
        "forecast_frozen_eligible",
    ):
        value = row.get(field)
        if value is not None:
            candidate[field] = value

    quality = row.get("implied_quality_status")
    if quality not in {None, "decision_eligible_eod"}:
        candidate["em_straddle_pct"] = None
        candidate["em_iv_pct"] = None

    return candidate if _forecast_rank(candidate)[0] > 0 else None



def _symbol_expected_move_candidate(key: EventKey) -> dict | None:
    """Recover a matching event forecast retained by the ticker page.

    Some thinly traded names keep valid pre-event option evidence in
    symbols/<ticker>.json even after the current analytical snapshot can no
    longer reconstruct that event. The ticker page already renders this
    evidence through the compatibility resolver; calendar recovery must see the
    same candidate.
    """

    ticker, event_date = key
    path = SYMBOLS_DIR / f"{ticker}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    expected = payload.get("expected_move") or {}
    if str(expected.get("earnings_date") or "")[:10] != event_date:
        return None

    candidate: dict[str, Any] = {
        "ticker": ticker,
        "earnings_date": event_date,
        "timing": expected.get("timing"),
        "as_of_date": expected.get("as_of_date") or payload.get("as_of_date"),
        "spot_price": expected.get("spot_price"),
        "spot_price_as_of": expected.get("spot_price_as_of"),
        "spot_price_source": expected.get("spot_price_source"),
        "skew_atm": expected.get("skew_atm"),
        "term_slope": expected.get("term_slope"),
        "expiry_date": expected.get("expiration"),
        "days_to_expiry": expected.get("dte"),
        "lead_time_days": expected.get("lead_time_days"),
        "atm_strike": expected.get("atm_strike"),
        "atm_iv": expected.get("atm_iv"),
        "em_straddle_abs": expected.get("straddle_abs"),
        "em_straddle_pct": expected.get("straddle_pct"),
        "em_iv_pct": expected.get("iv_pct"),
        "em_method": expected.get("em_method"),
    }
    for field in ML_HISTORY_FIELDS | {
        "forecast_id",
        "forecast_model_bundle_id",
        "ml_publication_status",
        "ml_publication_reason",
        "forecast_scored_at",
        "forecast_published_at",
        "forecast_feature_cutoff_at",
        "forecast_prediction_deadline_at",
        "forecast_feature_snapshot_at",
        "forecast_feature_hash",
        "forecast_frozen_eligible",
    }:
        value = expected.get(field)
        if value is not None:
            candidate[field] = value

    return candidate if _forecast_rank(candidate)[0] > 0 else None


def _symbol_historical_candidate(key: EventKey) -> dict | None:
    """Mirror the ticker page's four-prior-event historical median."""

    ticker, event_date = key
    path = SYMBOLS_DIR / f"{ticker}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    realized: list[tuple[str, float]] = []
    for row in payload.get("earnings_history") or []:
        event_iso = str(row.get("date") or "")[:10]
        actual = row.get("actual")
        if not event_iso or isinstance(actual, bool):
            continue
        try:
            number = float(actual)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(number):
            continue
        realized.append((event_iso, abs(number)))

    # Match buildHistorySeries(...).slice(-12), then the symbol page's
    # priorHistoricalForecastWindow(..., targetDate, 4).
    realized.sort(key=lambda item: item[0])
    prior = [value for iso, value in realized[-12:] if iso < event_date][-4:]
    if len(prior) < 2:
        return None
    ordered = sorted(prior)
    middle = len(ordered) // 2
    historical = (
        ordered[middle]
        if len(ordered) % 2
        else (ordered[middle - 1] + ordered[middle]) / 2.0
    )
    return {
        "ticker": ticker,
        "earnings_date": event_date,
        "display_forecast_pct": historical,
        "display_forecast_method": "historical",
        "display_forecast_as_of": event_date,
        "ml_status": "unavailable_event",
        "options_status": "unavailable",
        "fallback_reason": "no_event_expiry",
        "historical_event_count": len(prior),
        "hist_move_med_4q": historical,
        "forecast_frozen": True,
    }


def _merge_forecast(current: dict, historical: dict) -> dict:
    source = _normalize_forecast(historical)
    merged = dict(current)
    if normalize_timing(current.get("timing")) == "unknown" and normalize_timing(source.get("timing")) != "unknown":
        merged["timing"] = source["timing"]
    for field in FORECAST_FIELDS:
        value = source.get(field)
        if field in {'ml_publication_status', 'ml_publication_reason'} and current.get('ml_publication_status') is not None:
            continue
        if value is not None:
            merged[field] = value
    if source.get("intervals_calibrated") is False:
        merged.update({key: None for key in ("p10", "p25", "p50", "p75", "p90")})
    return merged


def _summary(events: list[dict]) -> dict:
    straddle = [
        e["em_straddle_pct"]
        for e in events
        if _positive(e.get("em_straddle_pct")) is not None
    ]
    iv = [
        e["em_iv_pct"]
        for e in events
        if _positive(e.get("em_iv_pct")) is not None
    ]
    return {
        "total_events": len(events),
        "avg_em_straddle_pct": sum(straddle) / len(straddle) if straddle else 0,
        "avg_em_iv_pct": sum(iv) / len(iv) if iv else 0,
    }


def recover_week(
    path: Path,
    membership: dict[EventKey, str | None],
    today: date,
    apply: bool,
    *,
    now: datetime | None = None,
    pinned_weeks: list[tuple[datetime, bytes]] | None = None,
) -> dict[EventKey, dict]:
    bundle = json.loads(path.read_text(encoding="utf-8"))
    events = bundle.get("events") or []
    by_key = {(e["ticker"], e["earnings_date"]): e for e in events}
    context = _restoration_context(today)
    now = now or datetime.now(timezone.utc)

    targets = {
        key: (timing if normalize_timing(timing) != "unknown" else (by_key.get(key) or {}).get("timing"))
        for key, timing in membership.items()
        if (_can_restore_event(key, by_key.get(key) or {}, today, context)
            or key[1] == today.isoformat() and _missing_current_ml(by_key.get(key) or {}))
        and bundle["window"]["start"] <= key[1] <= bundle["window"]["end"]
        and (key not in by_key or forecast_session_matches(by_key[key].get("timing"), timing))
    }
    if not targets:
        return {}

    best: dict[EventKey, dict] = {}
    published_ml: dict[EventKey, dict[str, dict]] = {}
    options: dict[EventKey, dict[str, dict]] = {}

    def consider_options(key: EventKey, candidate: dict) -> None:
        if not _option_evidence_is_pre_event(candidate):
            return
        if not any(_positive(candidate.get(f)) for f in ("em_iv_pct", "em_straddle_pct")):
            return
        by_session = options.setdefault(key, {})
        session = normalize_timing(candidate.get("timing"))
        previous = by_session.get(session)
        if previous is None or candidate["as_of_date"] > previous["as_of_date"]:
            by_session[session] = candidate

    for key in targets:
        if key in by_key:
            consider_options(key, by_key[key])
    for published_at, historical in _week_publications(path, pinned_weeks or []):
        for raw_event in historical.get("events") or []:
            event = dict(raw_event)
            if published_at is not None:
                event["forecast_published_at"] = published_at.astimezone(
                    timezone.utc
                ).isoformat()
            key = (event.get("ticker"), event.get("earnings_date"))
            if key not in targets:
                continue
            event = _candidate_for_session(event, targets[key])
            if event is None or _forecast_rank(event)[0] == 0:
                continue
            # A prior eligible publication proves this exact forecast was usable
            # before the deadline. An archive row alone cannot clear a hold.
            # Use the commit time, never a backdated embedded publication field.
            if (event.get("forecast_id") and event.get("ml_publication_status") == "eligible"
                    and event.get("display_forecast_method") == "ml"
                    and _forecast_rank(event)[0] == 4 and published_at is not None
                    and _published_before_deadline(event)):
                by_id = published_ml.setdefault(key, {})
                prior = by_id.get(event["forecast_id"])
                if prior is None or event["forecast_published_at"] < prior["forecast_published_at"]:
                    by_id[event["forecast_id"]] = event
            consider_options(key, event)
            previous = best.get(key)
            if previous is None or _forecast_rank(event) > _forecast_rank(previous):
                best[key] = event

    # Symbol payloads can retain evidence that the rebuilt week row no longer
    # has: a matching legacy expected_move, an exact historical option row, or
    # the ticker page's four-prior-event historical median. Reconcile all three
    # through the same ML -> IV -> history hierarchy used by the UI.
    historical_components: dict[EventKey, float] = {}
    for key in targets:
        for candidate in (
            _symbol_expected_move_candidate(key),
            _symbol_history_candidate(key),
        ):
            if candidate is None:
                continue
            candidate = _candidate_for_session(candidate, targets[key])
            if candidate is None:
                continue
            consider_options(key, candidate)
            previous = best.get(key)
            if previous is None or _forecast_rank(candidate) > _forecast_rank(previous):
                best[key] = candidate

        historical_candidate = _symbol_historical_candidate(key)
        if historical_candidate is not None:
            historical_components[key] = historical_candidate["hist_move_med_4q"]
            previous = best.get(key)
            if previous is None or _forecast_rank(previous)[0] <= 1:
                best[key] = historical_candidate

    changed: dict[EventKey, dict] = {}
    for key in sorted(targets):
        candidate = best.get(key)
        current = by_key.get(key)
        # Publication must precede both the original and current deadlines.
        verified = {identity: row for identity, row in (published_ml.get(key) or {}).items()
                    if _published_before_deadline({**row, "timing": targets[key]})}
        if key[1] == today.isoformat() and now < event_cutoffs(today, targets[key])[1]:
            # Until the event cutoff, retained estimates obey the same input
            # freshness window as current scoring. Afterwards they are frozen.
            fresh_sessions = {day.isoformat() for day in forecast_snapshot_sessions(now)}
            verified = {identity: row for identity, row in verified.items()
                        if str(row.get("ml_snapshot_date") or "")[:10] in fresh_sessions}
        recover_published = bool(current and _missing_current_ml(current) and verified)
        if not _can_restore_event(key, current or {}, today, context) and not recover_published:
            continue
        if recover_published:
            candidate = max(verified.values(), key=_forecast_rank)
        if candidate is None:
            continue
        if recover_published:
            repaired = _merge_forecast(current, candidate)
            repaired["ml_publication_status"] = "eligible"
            repaired.pop("ml_publication_reason", None)
            repaired = _normalize_forecast(repaired)
        elif current is None:
            repaired = _normalize_forecast(candidate)
            if normalize_timing(targets[key]) != "unknown":
                repaired["timing"] = targets[key]
        elif _forecast_rank(candidate) > _forecast_rank(current):
            repaired = _merge_forecast(current, candidate)
        elif _forecast_rank(current)[0] == 0:
            repaired = _merge_forecast(current, candidate)
        elif (
            _forecast_rank(candidate)[0] == 1
            and _forecast_rank(current)[0] == 1
            and (
                _positive(candidate.get("display_forecast_pct"))
                != _positive(current.get("display_forecast_pct"))
                or _positive(candidate.get("hist_move_med_4q"))
                != _positive(current.get("hist_move_med_4q"))
            )
        ):
            # Historical rows are deterministic from the ticker page's exact
            # four-prior-event cohort. On an equal-rank tie, that cohort wins
            # over legacy means or stale DB-derived historical values, and the
            # explicit median is retained for the calendar hover breakdown.
            repaired = _merge_forecast(current, candidate)
        else:
            # Even when the numerical forecast is already present, old bundles
            # may predate canonical display provenance. Normalize those fields.
            repaired = _normalize_forecast(current)

        # A tied ML forecast must not suppress newer eligible option evidence.
        # Keep the chosen ML forecast/provenance and transfer the entire option
        # snapshot independently. Option-led headlines keep their chosen snapshot.
        option = max(
            (row for session, row in options.get(key, {}).items()
             if forecast_session_matches(session, repaired.get("timing"))),
            key=lambda row: row["as_of_date"], default=None,
        )
        if (
            _forecast_rank(repaired)[0] == 4
            and option is not None
            and any(repaired.get(field) != option.get(field) for field in OPTION_FIELDS)
        ):
            repaired.update({field: option.get(field) for field in OPTION_FIELDS})
            repaired = _normalize_forecast(repaired)

        # Historical context is a separate hover component even when ML or
        # options supplies the frozen headline. Reconcile it from the same
        # prior-event cohort as the ticker page without replacing the forecast.
        if key in historical_components and not math.isclose(
            _positive(repaired.get("hist_move_med_4q")) or 0.0,
            historical_components[key],
            rel_tol=1e-6,
            abs_tol=1e-6,
        ):
            repaired["hist_move_med_4q"] = round(historical_components[key], 6)
        if repaired == current:
            continue

        by_key[key] = repaired
        changed[key] = repaired

    if not changed:
        return {}

    merged = sorted(by_key.values(), key=lambda e: (e["earnings_date"], e["ticker"]))
    bundle["events"] = merged
    if "summary" in bundle:
        bundle["summary"] = {**bundle["summary"], **_summary(merged)}

    if apply:
        path.write_text(json.dumps(bundle, indent=2, default=str), encoding="utf-8")
    return changed


def _symbol_expected_move(event: dict) -> dict:
    event = _normalize_forecast(event)
    mapped = {
        "earnings_date": event.get("earnings_date"),
        "timing": event.get("timing"),
        "as_of_date": event.get("as_of_date"),
        "spot_price": event.get("spot_price"),
        "spot_price_as_of": event.get("spot_price_as_of"),
        "spot_price_source": event.get("spot_price_source"),
        "skew_atm": event.get("skew_atm"),
        "term_slope": event.get("term_slope"),
        "expiration": event.get("expiry_date"),
        "dte": event.get("days_to_expiry"),
        "lead_time_days": event.get("lead_time_days"),
        "atm_strike": event.get("atm_strike"),
        "atm_iv": event.get("atm_iv"),
        "straddle_abs": event.get("em_straddle_abs"),
        "straddle_pct": event.get("em_straddle_pct"),
        "iv_pct": event.get("em_iv_pct"),
        "em_ml_pct": event.get("em_ml_pct"),
        "em_ml_abs": event.get("em_ml_abs"),
        "correction_factor": event.get("correction_factor"),
        "model_horizon": event.get("model_horizon"),
        "intervals_calibrated": event.get("intervals_calibrated"),
        "ml_snapshot_date": event.get("ml_snapshot_date"),
        "p10": event.get("p10"),
        "p25": event.get("p25"),
        "p50": event.get("p50"),
        "p75": event.get("p75"),
        "p90": event.get("p90"),
        "em_method": event.get("em_method"),
        "display_forecast_pct": event.get("display_forecast_pct"),
        "display_forecast_method": event.get("display_forecast_method"),
        "display_forecast_as_of": event.get("display_forecast_as_of"),
        "ml_status": event.get("ml_status"),
        "options_status": event.get("options_status"),
        "fallback_reason": event.get("fallback_reason"),
        "historical_event_count": event.get("historical_event_count"),
        # A retained ML publication hold can make this the rendered headline.
        # Compact symbol history may not contain enough rows to reconstruct it.
        "hist_move_med_4q": event.get("hist_move_med_4q"),
        "forecast_frozen": True,
        "forecast_id": event.get("forecast_id"),
        "forecast_model_bundle_id": event.get("forecast_model_bundle_id"),
        "ml_publication_status": event.get("ml_publication_status"),
        "ml_publication_reason": event.get("ml_publication_reason"),
        "forecast_scored_at": event.get("forecast_scored_at"),
        "forecast_published_at": event.get("forecast_published_at"),
        "forecast_feature_cutoff_at": event.get("forecast_feature_cutoff_at"),
        "forecast_prediction_deadline_at": event.get("forecast_prediction_deadline_at"),
        "forecast_feature_snapshot_at": event.get("forecast_feature_snapshot_at"),
        "forecast_feature_hash": event.get("forecast_feature_hash"),
        "forecast_frozen_eligible": event.get("forecast_frozen_eligible"),
    }
    return {key: value for key, value in mapped.items() if value is not None}


def _repair_symbol_payloads(recovered: dict[EventKey, dict], apply: bool) -> int:
    changed_files = 0
    for (ticker, event_date), event in sorted(recovered.items()):
        path = SYMBOLS_DIR / f"{ticker}.json"
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        changed = False
        for row in payload.get("earnings_history") or []:
            if str(row.get("date") or "")[:10] != event_date:
                continue
            if not forecast_session_matches(event.get("timing"), row.get("timing")):
                continue
            normalized = _normalize_forecast(event)
            if normalized.get("ml_publication_status") == "eligible" and "ml_publication_reason" in row:
                row.pop("ml_publication_reason")
                changed = True
            for field in FROZEN_HISTORY_FIELDS:
                value = normalized.get(field)
                if value is not None and row.get(field) != value:
                    row[field] = value
                    changed = True
            if normalized.get("intervals_calibrated") is False:
                for field in ("p10", "p25", "p50", "p75", "p90"):
                    if row.get(field) is not None:
                        row[field] = None
                        changed = True
            if normalized.get("display_forecast_pct") is not None:
                if row.get("forecast_frozen") is not True:
                    row["forecast_frozen"] = True
                    changed = True

        current_expected = payload.get("expected_move") or {}
        expected_date = str(current_expected.get("earnings_date") or "")[:10]
        next_date = str(payload.get("next_earnings") or "")[:10]
        if event_date in {expected_date, next_date}:
            frozen = _symbol_expected_move(event)
            if frozen.get("display_forecast_pct") is not None and frozen != current_expected:
                payload["expected_move"] = frozen
                changed = True

        if changed:
            changed_files += 1
            if apply:
                path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return changed_files


def _republish_manifest_and_screener() -> None:
    manifest_path = WEEKS_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    week_payloads: dict[date, dict] = {}
    for week in manifest["weeks"]:
        payload = json.loads(
            (WEEKS_DIR / f"{week['start']}.json").read_text(encoding="utf-8")
        )
        week_payloads[date.fromisoformat(week["start"])] = payload
        week["count"] = len(payload.get("events") or [])
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    as_of_date = date.fromisoformat(manifest["as_of_date"])
    this_monday = date.fromisoformat(manifest["current_week"])
    screener = build_screener_payload(as_of_date, this_monday, week_payloads)
    (PUBLIC_DIR / "screener.json").write_text(
        json.dumps(screener, indent=2, default=str), encoding="utf-8"
    )
    current_week = week_payloads.get(this_monday)
    if current_week is not None:
        (PUBLIC_DIR / "weekly.json").write_text(
            json.dumps(current_week, indent=2, default=str), encoding="utf-8"
        )
    print(
        f"  republished weekly.json, weeks/manifest.json and screener.json "
        f"({screener['metadata']['event_count']} events)"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="write repaired public payloads")
    ap.add_argument("--r2-history", action="store_true", help="include verified historical releases from R2")
    ap.add_argument("--today", help="override the reported cutoff (YYYY-MM-DD)")
    args = ap.parse_args()

    today = date.fromisoformat(args.today) if args.today else date.today()
    membership, window = _load_reference_membership()
    history = _pinned_week_history(membership, today) if args.r2_history else {}
    print(
        f"calendar-reference window {window['start']}..{window['end']} "
        f"({len(membership)} events), reported cutoff {today.isoformat()}"
    )

    recovered: dict[EventKey, dict] = {}
    resolved: dict[EventKey, dict] = {}
    superseded = _superseded_dates(membership, window)
    removed = 0
    context = _restoration_context(today)
    for path in sorted(WEEKS_DIR.glob("*.json")):
        if path.name == "manifest.json":
            continue
        repaired = recover_week(path, membership, today, args.apply, pinned_weeks=history.get(path.name))
        bundle = json.loads(path.read_text(encoding="utf-8"))
        events = bundle.get("events") or []
        retained = [e for e in events if (e["ticker"], e["earnings_date"]) not in superseded]
        if len(retained) < len(events):
            count = len(events) - len(retained)
            removed += count
            print(f"  {path.name}: {count} superseded event(s)")
            if args.apply:
                bundle["events"] = retained
                if "summary" in bundle:
                    bundle["summary"].update(_summary(retained))
                path.write_text(json.dumps(bundle, indent=2, default=str), encoding="utf-8")
        # Symbols are rebuilt independently every day. Synchronize every active
        # reported forecast, including calendar rows whose values did not change.
        for event in retained:
            key = (event.get("ticker"), event.get("earnings_date"))
            # recover_week promotes independently supported forecasts on the
            # calendar first. Raw components on an explicitly unavailable row
            # must not be promoted only on the symbol page.
            if (key in membership and (_can_restore_event(key, event, today, context) or key in repaired)
                    and forecast_session_matches(event.get("timing"), membership[key])
                    and event.get("display_forecast_method") != "ml_unavailable"
                    and _forecast_rank(event)[0] > 0):
                resolved[key] = event
        if repaired:
            recovered.update(repaired)
            print(f"  {path.name}: repaired {len(repaired)} reported forecast(s)")
            for ticker, earnings_date in repaired:
                method = _normalize_forecast(repaired[(ticker, earnings_date)]).get(
                    "display_forecast_method"
                )
                print(f"    {earnings_date}  {ticker}  {method}")

    if not args.apply:
        print(
            f"\ndry run — {len(recovered)} repairs and {removed} superseded events to remove; "
            "re-run with --apply"
        )
        return 0

    symbol_count = _repair_symbol_payloads(resolved, apply=True)
    if recovered or removed:
        _republish_manifest_and_screener()
    # Fail in the producer, before committing/publishing an inconsistent corpus.
    from validate_public_contracts import validate_forecast_surface_parity
    validate_forecast_surface_parity()
    if not recovered and not symbol_count and not removed:
        print("nothing to restore; forecast surface parity passed")
        return 0
    print(
        f"\nrepaired {len(recovered)} reported forecasts "
        f"and {symbol_count} symbol payload(s), removed {removed} superseded event(s)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
