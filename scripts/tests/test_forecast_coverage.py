"""A forecast counts only when the corrected calendar and published evidence agree."""

import json

import pandas as pd
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import forecast_coverage
from event_forecast_ledger import _forecast_id
from ml.model_bundle import ModelBundleError, create_signed_monitor_receipt


DAY = "2027-01-04"
TIME = "2027-01-04T10:30:00+00:00"


def write(path, payload):
    path.write_text(json.dumps(payload))
    return path


def event(ticker, timing="amc", day=DAY, **values):
    return {"ticker": ticker, "earnings_date": day, "timing": timing, **values}


@pytest.fixture
def inputs(tmp_path, monkeypatch, request):
    private = Ed25519PrivateKey.generate()
    monkeypatch.setenv("MODEL_BUNDLE_PUBLIC_KEY", private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode())
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    window = {"start": "2026-12-31", "end": "2027-01-08"}
    write(tmp_path / "calendar-reference.json", {
        "release_id": "ref", "window": window, "events": [
            event("OLD", day=window["start"]), event("DONE"), event("MTCH", day="2027-01-06"),
            event("ML"), event("HOLD"), event("NO"), event("MISSING"), event("FLIP"),
            event("UNK", "unknown"), event("DUR", "dmh"), event("LATER", day="2027-01-07"),
        ],
    })
    identity = _forecast_id({"act_symbol": "ML", "earnings_date": DAY,
                             "scored_at": TIME, "model_bundle_id": "bundle"}, "hash")
    ml = dict(display_forecast_method="ml", ml_status="available", ml_publication_status="eligible",
              display_forecast_pct=0.1, em_ml_pct=0.1, forecast_id=identity, forecast_scored_at=TIME,
              forecast_model_bundle_id="bundle", forecast_feature_hash="hash",
              ml_snapshot_date=window["start"], model_horizon=4)
    write(tmp_path / "screener.json", {"events": [
        event("ML", "after_market_close", **ml), event("DONE", eps_actual=0),
        event("NO", display_forecast_method="historical", ml_publication_status="held"),
        event("UNK", **ml), event("FLIP", "before_market_open", **ml),
        event("LATER", **ml), event("HOLD", display_forecast_method="options_math"),
    ]})
    model = {"monitored_at": TIME, "snapshot_date": window["start"]}
    write(tmp_path / "control-plane.json", {"model": model})
    write(tmp_path / "reconciliation.json", {"window": {"start": DAY}, "decisions": {
        "ML": {"date": DAY, "timing": "amc", "timing_sources": ["issuer_press_release"]},
        "NO": {"date": DAY, "timing": "bmo", "timing_sources": ["sec_filing"]},
        "LATER": {"date": DAY, "timing": "amc", "timing_sources": ["sec_filing"]},
        "HOLD": {"date": DAY, "timing": "amc", "timing_sources": ["sec_filing"]},
    }})
    monitoring = write(tmp_path / "latest_monitoring.json", {
        **model, "schema": "quantiv.model-monitoring.v1", "champion_bundle_id": "bundle",
        "publication_eligibility": {
            "schema": "quantiv.event-forecast-eligibility.v1",
            "eligible_event_keys": [f"ML|{DAY}", f"MISSING|{DAY}", "OUT|2027-01-11"],
            "eligible_forecast_ids": [identity, "missing", "out"],
            "held_events": [{"event_key": f"HOLD|{DAY}", "reasons": ["model_critical"]}],
        },
    })
    ledger = tmp_path / "prediction_ledger.parquet"
    observation = {
        "act_symbol": "ML", "earnings_date": pd.Timestamp(DAY), "snapshot_date": pd.Timestamp(window["start"]),
        "bundle_id": "bundle", "role": "champion", "model_horizon": 4,
        "prediction": 0.1000004, "timing": "amc", "scored_at": TIME,
    }
    observation.update(getattr(request, "param", {}))
    pd.DataFrame([observation]).to_parquet(ledger, index=False)
    write(tmp_path / "latest_monitoring.receipt.json", create_signed_monitor_receipt(
        ledger_path=ledger, report_path=monitoring, snapshot_date=model["snapshot_date"],
        private_key=private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()),
    ))
    return ["--as-of", DAY, "--public-dir", str(tmp_path), "--monitoring", str(monitoring),
            "--output", str(tmp_path / "coverage.json"), "--reconciliation", str(tmp_path / "reconciliation.json")]


def test_daily_report_keeps_calendar_gaps_separate_from_monitoring_universe(inputs, tmp_path):
    forecast_coverage.main(inputs)
    report = json.loads((tmp_path / "coverage.json").read_text())
    rows = {row["ticker"]: row for row in report["events"]}
    assert report["counts"]["upcoming"] == 8
    assert report["counts"]["published_ml"] == 1
    assert {symbol: row["status"] for symbol, row in rows.items()} == {
        "ML": "published_ml", "HOLD": "model_hold", "NO": "unavailable",
        "MISSING": "eligible_not_displayed", "FLIP": "session_mismatch",
        "UNK": "unknown_session", "DUR": "unsupported_session", "LATER": "unavailable",
    }
    assert rows["ML"]["timing_sources"] == ["issuer_press_release"]
    assert rows["ML"]["ledger_match"] == "exact"
    assert rows["HOLD"]["timing_sources"] == ["sec_filing"]
    assert rows["HOLD"]["reasons"] == ["model_critical"]
    assert rows["NO"]["timing_sources"] == rows["LATER"]["timing_sources"] == []
    assert [(row["ticker"], row["status"]) for row in report["outside_calendar"]] == [("OUT", "beyond_window")]
    summary = (tmp_path / "summary.md").read_text()
    assert "1 of 8" in summary and DAY in summary and "HOLD" in summary and "UNK" in summary
    assert "model_critical" in summary
    assert "MTCH" not in summary
    assert "New sessions" not in summary


@pytest.mark.parametrize("inputs", [
    {"timing": "bmo"}, {"prediction": 0.1000008}, {"role": "champion_evidence"},
    {"act_symbol": "OTHER"}, {"bundle_id": "old"}, {"earnings_date": pd.Timestamp("2027-01-06")},
    {"scored_at": "2027-01-04T11:00:00+00:00"}, {"snapshot_date": pd.Timestamp("2026-12-30")},
], indirect=True)
def test_signed_id_alone_cannot_hide_inconsistent_champion_evidence(inputs, tmp_path):
    forecast_coverage.main(inputs)
    report = json.loads((tmp_path / "coverage.json").read_text())
    assert report["counts"]["published_ml"] == 0
    assert report["counts"]["ledger_mismatch"] == 1


@pytest.mark.parametrize("inputs", [{"scored_at": "2027-01-02T10:30:00+00:00", "prediction": 0.12}], indirect=True)
def test_holiday_weekend_rescore_is_counted_and_identified_separately(inputs, tmp_path):
    forecast_coverage.main(inputs)
    report = json.loads((tmp_path / "coverage.json").read_text())
    assert report["counts"]["published_ml"] == 1
    row = next(row for row in report["events"] if row["ticker"] == "ML")
    assert row["ledger_match"] == "same_snapshot_rescore"
    assert "same snapshot" in (tmp_path / "summary.md").read_text()


def test_same_day_reported_event_only_in_symbol_history_is_no_longer_upcoming(inputs, tmp_path):
    symbols = tmp_path / "symbols"
    symbols.mkdir()
    write(symbols / "MISSING.json", {"symbol": "MISSING", "earnings_history": [
        {"date": DAY, "revenue_actual": 100},
    ]})
    forecast_coverage.main(inputs)
    report = json.loads((tmp_path / "coverage.json").read_text())
    assert report["counts"]["upcoming"] == 7
    assert report["counts"]["eligible_not_displayed"] == 0


@pytest.mark.parametrize("change", [{"em_ml_pct": True}, {"display_forecast_method": "historical"},
                                     {"forecast_feature_hash": "swapped"}, {"ml_publication_status": "held"}])
def test_incomplete_or_inconsistent_publication_is_not_coverage(inputs, tmp_path, change):
    screener = tmp_path / "screener.json"
    payload = json.loads(screener.read_text())
    payload["events"][0].update(change)
    write(screener, payload)
    (tmp_path / "reconciliation.json").unlink()
    forecast_coverage.main(inputs)
    coverage = json.loads((tmp_path / "coverage.json").read_text())
    assert coverage["counts"]["published_ml"] == 0
    assert all(not row["timing_sources"] for row in coverage["events"])


def test_tampered_monitoring_and_mismatched_control_snapshot_cannot_explain_holds(inputs, tmp_path):
    write(tmp_path / "control-plane.json", {"model": {"monitored_at": "2027-01-04T10:30:00Z"}})
    with pytest.raises(ValueError, match="control"):
        forecast_coverage.main(inputs)
    (tmp_path / "prediction_ledger.parquet").write_bytes(b"tampered")
    with pytest.raises(ModelBundleError, match="ledger"):
        forecast_coverage.main(inputs)
    assert not (tmp_path / "coverage.json").exists()


def test_discovery_attribution_requires_current_matching_evidence(inputs, tmp_path):
    source = tmp_path / "reconciliation.json"
    data = json.loads(source.read_text())
    for decision in data["decisions"].values():
        decision["discovery"] = {
            "prior_date": DAY, "prior_timing": "unknown", "sources": decision["timing_sources"],
            "raw_text": "private",
        }
    data["decisions"]["ML"]["discovery"]["sources"].append("sec_filing")
    write(source, data)
    forecast_coverage.main(inputs)
    rows = json.loads((tmp_path / "coverage.json").read_text())["events"]
    assert {row["ticker"]: row["discovery"] for row in rows if "discovery" in row} == {
        "ML": {"prior_date": DAY, "prior_timing": "unknown", "sources": ["issuer_press_release", "sec_filing"]},
        "HOLD": {"prior_date": DAY, "prior_timing": "unknown", "sources": ["sec_filing"]},
    }
    summary = (tmp_path / "summary.md").read_text()
    assert "| New sessions | Confirmed | Published ML |" in summary
    assert "| Issuer releases | 1 | 1 |" in summary
    assert "| SEC filings | 2 | 1 |" in summary
    assert "| Unique events | 2 | 1 |" in summary

    data["window"]["start"] = "2027-01-03"
    write(source, data)
    forecast_coverage.main(inputs)
    rows = json.loads((tmp_path / "coverage.json").read_text())["events"]
    assert all(not row["timing_sources"] and "discovery" not in row for row in rows)


def test_summary_counts_missing_sessions_and_keeps_workflow_text_out(inputs, tmp_path):
    reference = tmp_path / "calendar-reference.json"
    payload = json.loads(reference.read_text())
    payload["events"].append(event("TICK|\n::error::[bad](link)", "unknown"))
    write(reference, payload)
    forecast_coverage.main(inputs)
    summary = (tmp_path / "summary.md").read_text()
    assert "2 unconfirmed" in summary
    assert "::error" not in summary and "[bad]" not in summary


def test_duplicate_publication_cannot_hide_a_conflicting_session(inputs, tmp_path):
    path = tmp_path / "screener.json"
    payload = json.loads(path.read_text())
    payload["events"].append(event("ML", "bmo"))
    write(path, payload)
    with pytest.raises(ValueError, match="Duplicate screener event"):
        forecast_coverage.main(inputs)


def test_source_budget_and_denial_are_visible_even_without_any_discoveries(inputs, tmp_path):
    path = tmp_path / "reconciliation.json"
    data = json.loads(path.read_text())
    data["discovery_status"] = {
        "candidates": 752,
        "issuer_press_release": {"requests": 1, "limit": 32, "failures": 1, "stop_reason": "HTTP 403",
                                 "status": "error", "response": "private"},
        "sec_filing": {"requests": 120, "limit": 120, "failures": 0, "stop_reason": "request_limit"},
    }
    write(path, data)
    forecast_coverage.main(inputs)
    report = json.loads((tmp_path / "coverage.json").read_text())
    assert report["discovery_status"]["issuer_press_release"]["stop_reason"] == "HTTP 403"
    assert "private" not in json.dumps(report)
    assert "| GlobeNewswire | 1/32 | 1 | HTTP 403 |" in (tmp_path / "summary.md").read_text()
    assert "| SEC | 120/120 | 0 | Request limit reached |" in (tmp_path / "summary.md").read_text()

    data["window"]["start"] = "2027-01-03"
    write(path, data)
    forecast_coverage.main(inputs)
    assert not json.loads((tmp_path / "coverage.json").read_text()).get("discovery_status")


def test_zero_matches_are_distinct_from_failed_requests(inputs, tmp_path):
    path = tmp_path / "reconciliation.json"
    data = json.loads(path.read_text())
    data["discovery_status"] = {
        "issuer_press_release": {"requests": 2, "limit": 32, "failures": 0, "stop_reason": None, "status": "ok"},
        "sec_filing": {"requests": 3, "limit": 120, "failures": 1, "stop_reason": "::error::untrusted"},
    }
    write(path, data)
    forecast_coverage.main(inputs)
    summary = (tmp_path / "summary.md").read_text()
    assert "| GlobeNewswire | 2/32 | 0 | Completed |" in summary
    assert "untrusted" not in summary


def test_invalid_index_with_http_success_is_not_a_completed_lookup(inputs, tmp_path):
    path = tmp_path / "reconciliation.json"
    data = json.loads(path.read_text())
    data["discovery_status"] = {
        "sec_filing": {"requests": 1, "limit": 120, "failures": 0, "stop_reason": None, "status": "error"},
    }
    write(path, data)
    forecast_coverage.main(inputs)
    assert "| SEC | 1/120 | 0 | Source unavailable |" in (tmp_path / "summary.md").read_text()


def test_partner_channel_is_distinct_from_direct_rss_even_with_no_new_sessions(inputs, tmp_path):
    path = tmp_path / "reconciliation.json"
    data = json.loads(path.read_text())
    data["discovery_status"] = {"issuer_press_release": {
        "channel": "financialcontent", "feed_items": [30, 30], "requests": 3, "candidates": 1,
        "articles": 1, "evidence": 0, "limit": 32, "failures": 0, "stop_reason": None, "status": "ok",
    }}
    write(path, data)
    forecast_coverage.main(inputs)
    result = json.loads((tmp_path / "coverage.json").read_text())
    wire = result["discovery_status"]["issuer_press_release"]
    assert wire["channel"] == "financialcontent" and wire["feed_items"] == [30, 30]
    summary = (tmp_path / "summary.md").read_text()
    assert "| GlobeNewswire via FinancialContent | 3/32 | 0 | Completed |" in summary
