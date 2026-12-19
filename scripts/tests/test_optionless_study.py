from datetime import datetime, timezone
import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from research import optionless_study as study
from research.optionless_evaluation import evaluate

NOW = datetime(2027, 7, 15, tzinfo=timezone.utc)


@pytest.fixture
def protocol():
    return study.read_protocol()


def sample(p, n=1):
    # Tuesday announcements after a Monday close, including both sides of DST.
    dates = pd.bdate_range("2027-01-05", "2027-06-29", freq="W-TUE")
    dates = dates[~dates.isin(pd.to_datetime(["2027-01-19", "2027-02-16", "2027-06-01"]))]
    events = dates[np.arange(n) % len(dates)]
    snapshots = events - pd.Timedelta(days=1)
    closes = (snapshots + pd.Timedelta(hours=16)).tz_localize("America/New_York").tz_convert("UTC")
    ledger = pd.DataFrame({
        "act_symbol": [f"TEST{i}" for i in range(n)], "earnings_date": events,
        "snapshot_date": snapshots, "model_horizon": 1, "timing": "bmo",
        "bundle_id": p["bundle_id"], "feature_protocol": p["feature_protocol"],
        "target_protocol": p["target_protocol"], "__cohort": "optionless",
        "feature_snapshot_at": closes.astype(str),
        "scored_at": (closes + pd.Timedelta(hours=5)).astype(str),
        "recorded_at": (closes + pd.Timedelta(hours=5, minutes=2)).astype(str),
        "em_math_pct": np.nan, "hist_move_med_4q": 0.1, "prediction": 0.04,
    })
    labels = pd.DataFrame({
        "__symbol": ledger.act_symbol, "__earnings_date": events,
        "__label_available_at": events, "__target_protocol": p["target_protocol"], "target": 0.04,
    })
    return ledger, labels


@pytest.mark.parametrize("prediction, expected", [
    (0.04, "win"), (0.12, "loss"), (0.0746611177998, "inconclusive"),
])
def test_decision_on_same_pairs(protocol, prediction, expected):
    ledger, labels = sample(protocol, 200)
    ledger["prediction"] = prediction
    result = evaluate(ledger, labels, protocol, NOW)
    assert result["verdict"] == expected
    assert result["baseline_mae"] == pytest.approx(3.46611177998)
    assert result["matched"] == 200
    assert set(result["intervals"]) == {"issuer", "week"}
    report = study.render(
        result, {"ledger": {"sha256": "digest"}},
        {"release_id": "verified", "calendar_source": {"sha256": "calendar"},
         "corporate_actions": {"receipt_id": "actions"}}, NOW,
    )
    assert f"Final verdict — {expected}." in report and "TEST0" not in report
    assert result["advantage"] == pytest.approx(3.46611177998 - abs(prediction - .04) * 100)


def test_exclusions_do_not_change_one_arm_or_replace_first_predictions(protocol):
    ledger, labels = sample(protocol, 12)
    ledger.loc[0, "hist_move_med_4q"] = 0.0
    ledger.loc[1, "hist_move_med_4q"] = np.nan
    ledger.loc[2, "em_math_pct"] = .02
    ledger.loc[3, "timing"] = "unknown"
    ledger.loc[4, "prediction"] = np.inf
    ledger.loc[5, "feature_protocol"] = "legacy"
    ledger.loc[6, "recorded_at"] = "2027-03-02T06:00:00Z"
    labels.loc[7, "__label_available_at"] = pd.Timestamp("2027-09-01")
    ledger.loc[8, "snapshot_date"] -= pd.Timedelta(days=1)
    ledger.loc[9, "bundle_id"] = "replacement"
    ledger.loc[10, "model_horizon"] = 2
    labels = labels.iloc[:-1]
    result = evaluate(ledger, labels, protocol, NOW)
    assert result["matched"] == 1
    assert result["baseline_mae"] == pytest.approx(4.0)
    assert result["verdict"] == "insufficient"
    assert result["screened"] == 10
    assert sum(result["excluded"].values()) == 9


def test_empty_or_short_study_still_reports(protocol):
    ledger, labels = sample(protocol, 199)
    result = evaluate(ledger, labels, protocol, NOW)
    assert result["verdict"] == "insufficient" and result["matched"] == 199
    empty = evaluate(ledger.iloc[:0], labels.iloc[:0], protocol, NOW)
    assert empty["verdict"] == "insufficient" and empty["matched"] == 0
    assert empty["model_mae"] is None


def test_no_early_looks_or_rewrites(protocol, tmp_path, monkeypatch):
    path = tmp_path / "results.md"
    path.write_bytes(b"registered")
    monkeypatch.setattr(study, "NOTICE", hashlib.sha256(path.read_bytes()).hexdigest())
    assert study.status(protocol, NOW, path) == "due"
    assert study.status(protocol, NOW.replace(day=14), path) == "waiting"
    path.write_text("A result already exists.")
    assert study.status(protocol, NOW, path) == "closed"


def test_registration_is_pinned(tmp_path):
    path = tmp_path / "protocol.json"
    path.write_bytes(study.PROTOCOL.read_bytes().replace(b'"minimum_events": 200', b'"minimum_events": 1'))
    with pytest.raises(ValueError, match="registration"):
        study.read_protocol(path)


def test_rejects_same_day_after_close_and_before_snapshot(protocol):
    ledger, labels = sample(protocol, 2)
    ledger.loc[0, "timing"] = "amc"
    # A same-day morning score could pass an after-close publication deadline.
    ledger.loc[0, ["scored_at", "recorded_at"]] = "2027-01-05T08:00:00Z"
    ledger.loc[1, "scored_at"] = "2027-01-11T20:59:59Z"
    result = evaluate(ledger, labels, protocol, NOW)
    assert result["excluded"]["protocol, timing or freshness"] == 2
    assert result["matched"] == 0


def test_one_event_cannot_be_scored_twice(protocol):
    ledger, labels = sample(protocol)
    with pytest.raises(ValueError, match="Duplicate"):
        evaluate(pd.concat([ledger, ledger], ignore_index=True), labels, protocol, NOW)
    with pytest.raises(pd.errors.MergeError):
        evaluate(ledger, pd.concat([labels, labels]), protocol, NOW)


def test_resists_early_scoring_and_records_missing_evidence(protocol):
    ledger, labels = sample(protocol, 200)
    with pytest.raises(ValueError, match="checkpoint"):
        evaluate(ledger, labels, protocol, NOW.replace(day=14))
    # Lots of companies in one week cannot satisfy the time coverage minimum.
    ledger = ledger.assign(**{k: ledger[k].iloc[0] for k in ledger if k != "act_symbol"})
    labels = labels.assign(**{k: labels[k].iloc[0] for k in labels if k != "__symbol"})
    result = evaluate(ledger, labels, protocol, NOW)
    assert result["verdict"] == "insufficient"
    assert result["weeks"] == 1 and result["matched"] == 200


def test_finalization_uses_verified_release_and_publishes_an_empty_result(protocol, tmp_path, monkeypatch):
    import prospective_outcomes

    ledger, labels = sample(protocol)
    ledger["bundle_id"] = "another-bundle"
    source = {"release_id": "verified", "calendar_source": {"sha256": "calendar"}}
    source["corporate_actions"] = {
        "receipt_id": "actions", "query_start": "2026-01-01", "query_end": "2027-06-30",
        "source_options_date": "2027-07-14",
    }
    (tmp_path / "control").mkdir()
    pointer = tmp_path / "control/current_data_release.json"
    pointer.write_text(json.dumps({"release_id": "verified", "promoted_at": NOW.isoformat()}))
    receipt = {"created_at": NOW.replace(day=14).isoformat(), "ledger": {"sha256": "digest"}}
    with pytest.raises(ValueError, match="post-checkpoint"):
        study.final_analysis(tmp_path, protocol, NOW, ledger, receipt)
    receipt["created_at"] = NOW.isoformat()

    def verify(data, frame):
        assert data == tmp_path and frame is ledger
        return labels, source

    monkeypatch.setattr(prospective_outcomes, "read_verified_labels", verify)
    with pytest.raises(ValueError, match="Corporate actions"):
        study.final_analysis(tmp_path, protocol, NOW, ledger, receipt)
    source["corporate_actions"]["query_end"] = "2027-07-14"
    prices = tmp_path / "parquet/ohlcv/year=2027/month=07"
    prices.mkdir(parents=True)
    pd.DataFrame({"date": [pd.Timestamp("2027-06-30")], "close": [100.0]}).to_parquet(prices / "test.parquet")
    with pytest.raises(ValueError, match="Prices missing"):
        study.final_analysis(tmp_path, protocol, NOW, ledger, receipt)
    pd.DataFrame({"date": [pd.Timestamp("2027-07-01")], "close": [100.0]}).to_parquet(prices / "test.parquet")
    report = study.final_analysis(tmp_path, protocol, NOW, ledger, receipt)
    assert "insufficient" in report and "0 matched events" in report
    assert "verified" in report and study.REGISTRATION in report
    assert "TEST0" not in report
    source["release_id"] = "replaced"
    with pytest.raises(ValueError, match="release changed"):
        study.final_analysis(tmp_path, protocol, NOW, ledger, receipt)


def test_waiting_study_checks_signatures_without_loading_labels(tmp_path, monkeypatch):
    import sys

    checked = []
    monkeypatch.setattr(sys, "argv", ["optionless_study", "--data-dir", str(tmp_path)])
    monkeypatch.setattr(study, "status", lambda *_: "waiting")

    def check(path, protocol):
        checked.append(path)
        return None, None

    monkeypatch.setattr(study, "verified_ledger", check)
    monkeypatch.setattr(study, "final_analysis", lambda *_: pytest.fail("premature scoring"))
    study.main()
    assert checked == [tmp_path] and not (tmp_path / "validation").exists()
    monkeypatch.setattr(study, "status", lambda *_: "closed")
    study.main()
    assert checked == [tmp_path]
