from __future__ import annotations

import json
import subprocess
from datetime import date, datetime
from pathlib import Path

import pytest

import scripts.restore_reported_forecasts as restore
from scripts.frontend_release import build_release, write_deployment_pointer


def _event(ticker: str, earnings_date: str, **extra) -> dict:
    return {"ticker": ticker, "earnings_date": earnings_date, **extra}


def test_week_history_follows_merged_pins_after_eviction_and_rejects_corruption(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    public = repo / "apps/frontend/public"
    public.mkdir(parents=True)
    (repo / "scripts").symlink_to(restore.REPO_ROOT / "scripts", target_is_directory=True)
    monkeypatch.setattr(restore, "REPO_ROOT", repo)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    def commit(stamp):
        monkeypatch.setenv("GIT_AUTHOR_DATE", stamp)
        monkeypatch.setenv("GIT_COMMITTER_DATE", stamp)
        subprocess.run(["git", "add", "apps/"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=Release", "-c", "user.email=release@example.com",
                        "-c", "commit.gpgsign=false", "commit", "-qm", "Update publication pin"],
                       cwd=repo, check=True)

    legacy = public / "weekly.json"
    legacy.write_text("{}")
    commit("2026-11-20T10:00:00+00:00")
    legacy.unlink()
    week = tmp_path / "source/weeks/2026-11-23.json"
    week.parent.mkdir(parents=True)
    remote = tmp_path / "remote"
    pin = repo / "apps/frontend/frontend-release.json"
    revisions = [("original", "2026-11-20T11:00:00+00:00"), ("updated", "2026-11-24T15:00:00+00:00")]
    for value, stamp in revisions:
        week.write_text(json.dumps({"events": [{"ticker": "A", "forecast_id": value}]}))
        archive, _, _, _ = build_release(week.parents[1], remote)
        write_deployment_pointer(remote, pin)
        commit(stamp)

    rclone = tmp_path / "rclone"
    rclone.write_text('#!/bin/sh\nset -eu\ntest "$1" = copyto\ncp "$2" "$3"\n')
    rclone.chmod(0o755)
    monkeypatch.setenv("RCLONE_BIN", str(rclone))
    monkeypatch.setenv("FRONTEND_R2_REMOTE", str(remote))
    membership = {("A", "2026-11-24"): "bmo", ("B", "2026-12-01"): "amc"}
    history = restore._pinned_week_history(membership, date(2026, 11, 24))
    assert list(history) == [week.name]
    assert [(json.loads(content)["events"][0]["forecast_id"], stamp)
            for stamp, content in history[week.name]] == [(value, datetime.fromisoformat(stamp))
                                                          for value, stamp in revisions]
    archive.write_bytes(b"damaged")
    with pytest.raises(subprocess.CalledProcessError):
        restore._pinned_week_history(membership, date(2026, 11, 24))


def test_reported_unavailable_row_cannot_publish_a_symbol_only_median(tmp_path, monkeypatch):
    import sys
    import validate_public_contracts as contracts

    key = ("WHK", "2026-11-13")
    symbols, weeks = tmp_path / "symbols", tmp_path / "weeks"
    symbols.mkdir()
    weeks.mkdir()
    # Older builds combined the November 12 publication with a median
    # computed after the release. The only genuine prior reaction is flat.
    event = _event(*key, as_of_date="2026-11-12", hist_move_med_4q=0.007614,
                   display_forecast_method="ml_unavailable", display_forecast_pct=None,
                   ml_publication_status="held", ml_status="unavailable_model")
    week = weeks / "2026-11-09.json"
    week.write_text(json.dumps({"metadata": {"as_of_date": "2026-11-13"},
                               "window": {"start": "2026-11-09", "end": key[1]}, "events": [event]}))
    path = symbols / "WHK.json"
    path.write_text(json.dumps({"symbol": key[0], "next_earnings": key[1], "expected_move": event,
                                "earnings_history": [{"date": "2026-08-12", "actual": 0.0},
                                                     {"date": key[1], "actual": None}]}))
    original = path.read_bytes()
    monkeypatch.setattr(restore, "PUBLIC_DIR", tmp_path)
    monkeypatch.setattr(restore, "SYMBOLS_DIR", symbols)
    monkeypatch.setattr(restore, "WEEKS_DIR", weeks)
    monkeypatch.setattr(restore, "_history", lambda _: [])
    monkeypatch.setattr(restore, "_load_reference_membership", lambda: (
        {key: None}, {"start": "2026-11-02", "end": "2026-12-05"},
    ))
    monkeypatch.setattr(contracts, "PUBLIC", tmp_path)
    monkeypatch.setattr(sys, "argv", ["restore", "--today", "2026-11-14", "--apply"])
    assert restore.main() == 0
    assert path.read_bytes() == original


def test_forecast_rank_prefers_ml_over_iv_when_both_are_pre_event():
    ml = _event(
        "ADBE",
        "2026-09-10",
        em_ml_pct=0.054358,
        ml_snapshot_date="2026-09-09",
        forecast_frozen_eligible=True,
    )
    options = _event(
        "ADBE",
        "2026-09-10",
        timing="amc",
        em_straddle_pct=0.108039,
        em_iv_pct=0.134685,
        as_of_date="2026-09-10",
    )

    assert restore._forecast_rank(ml) > restore._forecast_rank(options)


def test_normalize_legacy_row_prefers_ml_but_preserves_options_provenance():
    row = restore._normalize_forecast(
        _event(
            "FDX",
            "2026-09-16",
            timing="amc",
            as_of_date="2026-09-14",
            em_ml_pct=0.036898,
            ml_snapshot_date="2026-09-14",
            forecast_frozen_eligible=True,
            em_straddle_pct=0.042,
            em_iv_pct=0.052634,
        )
    )

    assert row["display_forecast_pct"] == pytest.approx(0.036898)
    assert row["display_forecast_method"] == "ml"
    assert row["display_forecast_as_of"] == "2026-09-14"
    assert row["ml_status"] == "available"
    assert row["options_status"] == "decision_eligible"
    assert row["forecast_frozen"] is True


def test_recover_week_repairs_present_row_instead_of_only_missing_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    path = tmp_path / "2026-09-14.json"
    path.write_text(
        json.dumps(
            {
                "window": {"start": "2026-09-14", "end": "2026-09-18"},
                "events": [
                    _event(
                        "FDX",
                        "2026-09-16",
                        realized_move_pct=0.013788,
                        em_method=None,
                        em_ml_pct=None,
                    )
                ],
                "summary": {
                    "total_events": 1,
                    "avg_em_straddle_pct": 0.0,
                    "avg_em_iv_pct": 0.0,
                },
            }
        ),
        encoding="utf-8",
    )

    historical = {
        "events": [
            _event(
                "FDX",
                "2026-09-16",
                timing="amc",
                as_of_date="2026-09-14",
                em_method="ml_lightgbm",
                em_ml_pct=0.036898,
                ml_snapshot_date="2026-09-14",
                model_horizon=2,
                em_straddle_pct=0.042,
                em_iv_pct=0.052634,
                p50=0.0396,
            )
        ]
    }
    monkeypatch.setattr(restore, "_history", lambda _path: ["abc"])
    monkeypatch.setattr(restore, "_bundle_at", lambda _commit, _path: historical)
    monkeypatch.setattr(
        restore,
        "_commit_at",
        lambda _commit: restore.datetime.fromisoformat("2026-09-15T20:00:00+00:00"),
    )
    monkeypatch.setattr(restore, "_symbol_history_candidate", lambda _key: None)
    monkeypatch.setattr(restore, "_symbol_expected_move_candidate", lambda _key: None)
    monkeypatch.setattr(restore, "_symbol_historical_candidate", lambda _key: None)

    repaired = restore.recover_week(
        path,
        {("FDX", "2026-09-16"): None},
        date(2026, 9, 19),
        apply=True,
    )

    assert ("FDX", "2026-09-16") in repaired
    payload = json.loads(path.read_text(encoding="utf-8"))
    event = payload["events"][0]
    assert event["display_forecast_method"] == "ml"
    assert event["display_forecast_pct"] == pytest.approx(0.036898)
    assert event["realized_move_pct"] == pytest.approx(0.013788)


def test_symbol_expected_move_maps_week_fields_to_symbol_contract():
    event = restore._symbol_expected_move(
        _event(
            "COO",
            "2026-09-09",
            timing="after_market_close",
            as_of_date="2026-09-08",
            em_straddle_pct=0.081714,
            em_iv_pct=0.097601,
            expiry_date="2026-09-18",
            days_to_expiry=10,
            lead_time_days=1,
        )
    )

    assert event["display_forecast_method"] == "options_math"
    assert event["display_forecast_pct"] == pytest.approx(0.097601)
    assert event["expiration"] == "2026-09-18"
    assert event["dte"] == 10
    assert event["forecast_frozen"] is True



def test_same_day_bmo_options_are_rejected_as_post_event_evidence():
    options = _event(
        "KR",
        "2026-09-11",
        timing="bmo",
        as_of_date="2026-09-11",
        em_straddle_pct=0.05,
        em_iv_pct=0.06,
    )
    ml = _event(
        "KR",
        "2026-09-11",
        timing="bmo",
        em_ml_pct=0.046961,
        ml_snapshot_date="2026-09-10",
        forecast_frozen_eligible=True,
    )

    assert restore._forecast_rank(options)[0] == 0
    assert restore._forecast_rank(ml)[0] > 0


def test_symbol_history_candidate_computes_prior_session_event_iv_forecast(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    symbols = tmp_path / "symbols"
    symbols.mkdir()
    (symbols / "FDX.json").write_text(
        json.dumps(
            {
                "earnings_history": [
                    {
                        "date": "2026-09-16",
                        "timing": "after_market_close",
                        "implied": 0.049818,
                        "implied_as_of": "2026-09-15",
                        "implied_expiration": "2026-10-02",
                        "implied_dte": 17,
                        "implied_atm_iv": 0.29635,
                        "implied_quality_status": "decision_eligible_eod",
                        "em_ml_pct": 0.036898,
                        "ml_snapshot_date": "2026-09-14",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(restore, "SYMBOLS_DIR", symbols)

    candidate = restore._symbol_history_candidate(("FDX", "2026-09-16"))

    assert candidate is not None
    assert candidate["em_straddle_pct"] == pytest.approx(0.049818)
    assert candidate["em_iv_pct"] == pytest.approx(
        0.29635 * (17 / 365.0) ** 0.5
    )
    assert restore._normalize_forecast(candidate)["display_forecast_method"] == "options_math"




def test_symbol_expected_move_candidate_recovers_legacy_pre_event_iv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    symbols = tmp_path / "symbols"
    symbols.mkdir()
    (symbols / "ABM.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-08-27",
                "expected_move": {
                    "earnings_date": "2026-09-08",
                    "timing": "before_market_open",
                    "expiration": "2026-09-18",
                    "dte": 22,
                    "lead_time_days": 12,
                    "atm_strike": 50.0,
                    "atm_iv": 0.545013,
                    "straddle_abs": 3.775,
                    "straddle_pct": 0.0755,
                    "iv_pct": 0.133805,
                    "em_method": "options_math",
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(restore, "SYMBOLS_DIR", symbols)

    candidate = restore._symbol_expected_move_candidate(("ABM", "2026-09-08"))

    assert candidate is not None
    assert candidate["em_iv_pct"] == pytest.approx(0.133805)
    assert candidate["em_straddle_pct"] == pytest.approx(0.0755)
    normalized = restore._normalize_forecast(candidate)
    assert normalized["display_forecast_method"] == "options_math"
    assert normalized["display_forecast_pct"] == pytest.approx(0.133805)


def test_symbol_historical_candidate_matches_ticker_page_four_prior_event_median(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    symbols = tmp_path / "symbols"
    symbols.mkdir()
    (symbols / "OXM.json").write_text(
        json.dumps(
            {
                "earnings_history": [
                    {"date": "2026-06-10", "actual": -0.170055},
                    {"date": "2026-06-09", "actual": 0.002780},
                    {"date": "2026-03-26", "actual": 0.086861},
                    {"date": "2025-12-10", "actual": -0.212361},
                    {"date": "2025-09-10", "actual": 0.276417},
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(restore, "SYMBOLS_DIR", symbols)

    candidate = restore._symbol_historical_candidate(("OXM", "2026-09-08"))

    assert candidate is not None
    assert candidate["hist_move_med_4q"] == pytest.approx(0.128458)
    assert candidate["display_forecast_pct"] == pytest.approx(0.128458)
    assert candidate["display_forecast_method"] == "historical"
    assert restore._forecast_rank(candidate)[0] == 1


def test_post_deadline_published_ml_does_not_outrank_pre_event_iv():
    candidate = _event(
        "M",
        "2026-09-10",
        timing="before_market_open",
        em_ml_pct=0.055115,
        ml_snapshot_date="2026-09-09",
        forecast_published_at="2026-09-10T15:42:00+00:00",
        as_of_date="2026-09-09",
        em_iv_pct=0.124093,
        em_straddle_pct=0.10087,
    )

    assert restore._forecast_rank(candidate)[0] == 3
    normalized = restore._normalize_forecast(candidate)
    # Normalization is presentation-only; ranking is the safety gate. The
    # recovery path therefore selects IV when the ML publication missed cutoff.
    candidate["em_ml_pct"] = None
    normalized = restore._normalize_forecast(candidate)
    assert normalized["display_forecast_method"] == "options_math"


def test_pre_deadline_published_ml_is_recoverable():
    candidate = _event(
        "M",
        "2026-09-10",
        timing="before_market_open",
        em_ml_pct=0.061359,
        ml_snapshot_date="2026-09-08",
        forecast_published_at="2026-09-09T15:35:05+00:00",
    )

    assert restore._forecast_rank(candidate)[0] == 4


@pytest.mark.parametrize("forecast", [
    {"em_ml_pct": 0.084787, "ml_snapshot_date": "2026-09-21",
     "forecast_frozen_eligible": True},
    {"em_iv_pct": 0.178292, "as_of_date": "2026-09-22"},
])
def test_recover_week_reconciles_historical_hover_without_replacing_forecast(
    tmp_path, monkeypatch, forecast,
):
    path = tmp_path / "2026-09-21.json"
    current = restore._normalize_forecast(_event(
        "CBRL", "2026-09-23", hist_move_med_4q=0.020598,
        realized_move_pct=-0.03, **forecast,
    ))
    path.write_text(json.dumps({
        "window": {"start": "2026-09-21", "end": "2026-09-25"},
        "events": [current],
    }))
    monkeypatch.setattr(restore, "_history", lambda _path: [])
    monkeypatch.setattr(restore, "_symbol_history_candidate", lambda _key: None)
    monkeypatch.setattr(restore, "_symbol_expected_move_candidate", lambda _key: current)
    monkeypatch.setattr(restore, "_symbol_historical_candidate", lambda _key: _event(
        "CBRL", "2026-09-23", display_forecast_pct=0.028203,
        display_forecast_method="historical", hist_move_med_4q=0.028203,
        historical_event_count=4,
    ))
    membership = {("CBRL", "2026-09-23"): None}
    assert restore.recover_week(path, membership, date(2026, 9, 22), apply=True) == {}
    repaired = restore.recover_week(path, membership, date(2026, 9, 25), apply=True)
    assert repaired[("CBRL", "2026-09-23")] == {**current, "hist_move_med_4q": 0.028203}
    assert json.loads(path.read_text())["events"][0] == repaired[("CBRL", "2026-09-23")]
    assert restore.recover_week(path, membership, date(2026, 9, 25), apply=True) == {}


@pytest.mark.parametrize("quality,snapshot,expected_iv", [
    ("decision_eligible_eod", "2026-09-15", 0.2917 * (17 / 365) ** 0.5),
    ("rejected", "2026-09-15", 0.052634),
    ("decision_eligible_eod", "2026-09-17", 0.052634),
    ("decision_eligible_eod", "2026-09-16", 0.052634),
])
def test_restoration_reconciles_option_snapshot_independently_of_ml_rank(
    tmp_path, monkeypatch, quality, snapshot, expected_iv,
):
    import validate_public_contracts as contracts

    symbols = tmp_path / "symbols"
    weeks = tmp_path / "weeks"
    symbols.mkdir()
    weeks.mkdir()
    event = restore._normalize_forecast(_event(
        "FDX", "2026-09-16", timing="amc", as_of_date="2026-09-14",
        em_ml_pct=0.036898, ml_snapshot_date="2026-09-14",
        forecast_id="frozen-id", forecast_scored_at="2026-09-15T17:31:28+00:00",
        forecast_frozen_eligible=True, em_iv_pct=0.052634, em_straddle_pct=0.042,
        expiry_date="2026-09-25", days_to_expiry=11,
    ))
    path = weeks / "2026-09-14.json"
    path.write_text(json.dumps({
        "metadata": {"as_of_date": "2026-09-25"},
        "window": {"start": "2026-09-14", "end": "2026-09-18"},
        "events": [event],
    }))
    # Model rank and score timestamp tie, but the option observation is newer.
    symbol = {"as_of_date": "2026-09-25", "next_earnings": "2026-09-16",
              "expected_move": restore._symbol_expected_move(event),
              "earnings_history": [{
                  "date": "2026-09-16", "timing": "amc", "implied_as_of": snapshot,
                  "implied_quality_status": quality, "implied": 0.050407,
                  "implied_atm_iv": 0.2917, "implied_dte": 17,
                  "implied_expiration": "2026-10-02",
                  "em_ml_pct": event["em_ml_pct"], "ml_snapshot_date": "2026-09-14",
                  "forecast_frozen_eligible": True,
                  "forecast_scored_at": event["forecast_scored_at"],
              }]}
    (symbols / "FDX.json").write_text(json.dumps(symbol))
    monkeypatch.setattr(restore, "SYMBOLS_DIR", symbols)
    monkeypatch.setattr(restore, "_history", lambda _path: [])
    monkeypatch.setattr(contracts, "PUBLIC", tmp_path)
    key = ("FDX", "2026-09-16")
    restore.recover_week(path, {key: None}, date(2026, 9, 26), apply=True)
    repaired = json.loads(path.read_text())["events"][0]
    assert repaired["em_iv_pct"] == pytest.approx(expected_iv)
    for field in ("forecast_id", "forecast_scored_at", "em_ml_pct", "display_forecast_pct"):
        assert repaired[field] == event[field]
    if quality == "decision_eligible_eod" and snapshot == "2026-09-15":
        assert repaired["expiry_date"] == "2026-10-02"
        assert repaired["days_to_expiry"] == 17
        assert repaired["as_of_date"] == snapshot
        assert repaired["em_straddle_pct"] == 0.050407
    restore._repair_symbol_payloads({key: repaired}, apply=True)
    contracts.validate_forecast_surface_parity()
    assert restore.recover_week(path, {key: None}, date(2026, 9, 26), apply=True) == {}


def test_point_only_restoration_clears_existing_symbol_and_history_bands(tmp_path, monkeypatch):
    monkeypatch.setattr(restore, "SYMBOLS_DIR", tmp_path)
    event = _event(
        "FDX", "2026-09-16", em_ml_pct=0.04,
        ml_snapshot_date="2026-09-15", forecast_frozen_eligible=True,
        intervals_calibrated=False,
        **{key: 0.05 for key in ("p10", "p25", "p50", "p75", "p90")},
    )
    path = tmp_path / "FDX.json"
    path.write_text(json.dumps({
        "expected_move": {"earnings_date": "2026-09-16", "p10": 0.02, "p90": 0.08},
        "earnings_history": [{"date": "2026-09-16", "p10": 0.02, "p90": 0.08}],
    }))

    assert restore._repair_symbol_payloads({("FDX", "2026-09-16"): event}, apply=True) == 1
    payload = json.loads(path.read_text())
    for row in (payload["expected_move"], payload["earnings_history"][0]):
        assert row["em_ml_pct"] == 0.04
        assert row["intervals_calibrated"] is False
        assert all(row.get(key) is None for key in ("p10", "p25", "p50", "p75", "p90"))
    assert restore._repair_symbol_payloads({("FDX", "2026-09-16"): event}, apply=True) == 0


def test_daily_rebuild_resynchronizes_symbols_when_calendar_is_unchanged(tmp_path, monkeypatch):
    import sys
    import validate_public_contracts as contracts

    symbols, weeks = tmp_path / "symbols", tmp_path / "weeks"
    symbols.mkdir()
    weeks.mkdir()
    key = ("FDX", "2026-09-16")
    event = restore._normalize_forecast(_event(
        *key, as_of_date="2026-09-15", em_iv_pct=0.06, em_straddle_pct=0.05,
        em_ml_pct=0.036898, ml_snapshot_date="2026-09-14", forecast_frozen_eligible=True,
    ))
    week = weeks / "2026-09-14.json"
    week.write_text(json.dumps({
        "metadata": {"as_of_date": "2026-09-25"},
        "window": {"start": "2026-09-14", "end": "2026-09-18"}, "events": [event],
    }))
    original_week = week.read_bytes()
    monkeypatch.setattr(restore, "SYMBOLS_DIR", symbols)
    monkeypatch.setattr(restore, "WEEKS_DIR", weeks)
    monkeypatch.setattr(restore, "_history", lambda _path: [])
    monkeypatch.setattr(restore, "_load_reference_membership", lambda: (
        {key: None}, {"start": "2026-09-14", "end": "2026-09-18"},
    ))
    monkeypatch.setattr(contracts, "PUBLIC", tmp_path)
    monkeypatch.setattr(restore, "_republish_manifest_and_screener", lambda: pytest.fail("calendar unchanged"))
    for day in ("2026-09-25", "2026-09-26"):
        monkeypatch.setattr(sys, "argv", ["restore", "--apply", "--today", day])
        # Simulate the daily generator resetting just the symbol projection.
        (symbols / "FDX.json").write_text(json.dumps({
            "as_of_date": day, "next_earnings": key[1], "earnings_history": [],
            "expected_move": {**restore._symbol_expected_move(event), "iv_pct": 0.09},
        }))
        with pytest.raises(contracts.ContractError, match="hover component mismatch"):
            contracts.validate_forecast_surface_parity()
        assert restore.main() == 0
        contracts.validate_forecast_surface_parity()
        assert week.read_bytes() == original_week
        assert restore.main() == 0


def test_refresh_and_ci_validate_real_publication_before_staging():
    import yaml

    root = Path(__file__).resolve().parents[2]
    refresh = yaml.safe_load((root / ".github/workflows/data-refresh.yml").read_text())
    steps = refresh["jobs"]["refresh"]["steps"]
    commands = [step.get("run", "") for step in steps]
    gate = next(i for i, cmd in enumerate(commands) if "tools/validate_public_contracts.py" in cmd)
    restore_step = next(i for i, cmd in enumerate(commands) if "restore_reported_forecasts.py --apply" in cmd)
    stage = next(i for i, step in enumerate(steps)
                 if step.get("uses") == "./.github/actions/stage-frontend-publication")
    assert restore_step < gate < stage
    assert not steps[gate].get("continue-on-error", False)
    ci = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())
    assert any("tools/validate_public_contracts.py" in step.get("run", "")
               for job in ci["jobs"].values() for step in job["steps"])


def test_restoration_preserves_historical_fallback_when_frozen_ml_is_held(tmp_path, monkeypatch):
    import sys
    import validate_public_contracts as contracts

    symbols, weeks = tmp_path / "symbols", tmp_path / "weeks"
    symbols.mkdir()
    weeks.mkdir()
    key = ("ZGN", "2026-10-22")
    current = _event(
        *key, as_of_date="2026-10-20", hist_move_med_4q=0.007166,
        ml_publication_status="held", ml_publication_reason="no_eligible_current_forecast",
        display_forecast_method="ml_unavailable", display_forecast_pct=None,
    )
    week = weeks / "2026-10-19.json"
    week.write_text(json.dumps({
        "metadata": {"as_of_date": "2026-10-21"},
        "window": {"start": "2026-10-19", "end": "2026-10-23"},
        "events": [current],
    }))
    symbol_path = symbols / "ZGN.json"
    symbol_path.write_text(json.dumps({
        "symbol": "ZGN", "next_earnings": key[1], "expected_move": current,
        # The compact history cannot independently reconstruct this fallback.
        "earnings_history": [{"date": "2026-09-03", "actual": 0.007166}],
    }))
    historical = _event(
        *key, em_ml_pct=0.033826, ml_snapshot_date="2026-09-30",
        forecast_frozen_eligible=True, hist_move_med_4q=0.007166,
    )
    monkeypatch.setattr(restore, "PUBLIC_DIR", tmp_path)
    monkeypatch.setattr(restore, "SYMBOLS_DIR", symbols)
    monkeypatch.setattr(restore, "WEEKS_DIR", weeks)
    monkeypatch.setattr(restore, "_history", lambda _path: ["prior"])
    monkeypatch.setattr(restore, "_bundle_at", lambda *_: {"events": [historical]})
    monkeypatch.setattr(restore, "_commit_at", lambda _: None)
    monkeypatch.setattr(restore, "_load_reference_membership", lambda: (
        {key: None}, {"start": "2026-10-19", "end": "2026-10-23"},
    ))
    monkeypatch.setattr(restore, "_republish_manifest_and_screener", lambda: None)
    monkeypatch.setattr(contracts, "PUBLIC", tmp_path)
    monkeypatch.setattr(sys, "argv", ["restore", "--apply", "--today", "2026-10-23"])

    assert restore.main() == 0
    restored = json.loads(symbol_path.read_text())
    calendar = json.loads(week.read_text())["events"][0]
    assert restored["expected_move"]["ml_publication_status"] == "held"
    assert restored["expected_move"]["ml_publication_reason"] == "no_eligible_current_forecast"
    assert restored["expected_move"]["hist_move_med_4q"] == 0.007166
    assert contracts._symbol_page_signature(restored, key[1])[0] == ("historical", 0.007166)
    assert contracts._resolved_forecast_signature(calendar) == ("historical", 0.007166)
    original_symbol = symbol_path.read_bytes()
    assert restore.main() == 0
    assert symbol_path.read_bytes() == original_symbol
    assert contracts._resolved_forecast_signature(
        json.loads(week.read_text())["events"][0],
    ) == ("historical", 0.007166)


@pytest.mark.parametrize('status', ['held', 'eligible', None])
def test_new_policy_same_day_unreported_forecasts_are_not_replaced(tmp_path, monkeypatch, status):
    path = tmp_path / 'week.json'
    current = _event('GOOD', '2026-10-13', ml_publication_status=status,
        display_forecast_pct=.05, display_forecast_method='historical', hist_move_med_4q=.05,
        ml_status='unavailable_model', options_status='unavailable', historical_event_count=4)
    if status == 'eligible':
        current.update(em_ml_pct=.08, ml_snapshot_date='2026-10-12', forecast_id='approved',
            forecast_model_bundle_id='current-bundle', forecast_scored_at='2026-10-13T10:00:00Z',
            forecast_frozen_eligible=True, display_forecast_pct=.08, display_forecast_method='ml',
            ml_status='available')
    path.write_text(json.dumps({'window': {'start': '2026-10-12', 'end': '2026-10-16'}, 'events': [current]}))
    original = path.read_bytes()
    (tmp_path / 'control-plane.json').write_text(json.dumps({'model': {
        'publication_policy': 'quantiv.event-forecast-eligibility.v1'}}))
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    monkeypatch.setattr(restore, '_history', lambda _path: ['old'])
    old = _event('GOOD', '2026-10-13', em_ml_pct=.99, ml_snapshot_date='2026-10-12',
                 forecast_frozen_eligible=True, forecast_id='old', forecast_scored_at='2026-10-13T12:00:00Z')
    monkeypatch.setattr(restore, '_bundle_at', lambda *_args: {'events': [old]})
    monkeypatch.setattr(restore, '_commit_at', lambda *_args: None)
    assert restore.recover_week(path, {('GOOD', '2026-10-13'): None}, date(2026, 10, 13), apply=True) == {}
    assert path.read_bytes() == original


def test_main_does_not_reserialize_same_day_approved_symbol_identity(tmp_path, monkeypatch):
    import sys
    import validate_public_contracts as contracts
    symbols, weeks = tmp_path / 'symbols', tmp_path / 'weeks'
    symbols.mkdir()
    weeks.mkdir()
    key = ('GOOD', '2026-10-13')
    event = restore._normalize_forecast(_event(*key, em_ml_pct=.08, ml_snapshot_date='2026-10-12',
        forecast_id='approved', forecast_model_bundle_id='current-bundle',
        forecast_scored_at='2026-10-13T10:00:00Z', forecast_frozen_eligible=True,
        ml_publication_status='eligible', as_of_date='2026-10-12'))
    week = weeks / '2026-10-12.json'
    week.write_text(json.dumps({'window': {'start': '2026-10-12', 'end': '2026-10-16'}, 'events': [event]}))
    expected = {**restore._symbol_expected_move(event), 'forecast_model_bundle_id': 'current-bundle',
                'ml_publication_status': 'eligible'}
    symbol = symbols / 'GOOD.json'
    symbol.write_text(json.dumps({'symbol': 'GOOD', 'as_of_date': '2026-10-12',
                                  'next_earnings': key[1], 'expected_move': expected, 'earnings_history': []}))
    before = symbol.read_bytes()
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    monkeypatch.setattr(restore, 'SYMBOLS_DIR', symbols)
    monkeypatch.setattr(restore, 'WEEKS_DIR', weeks)
    monkeypatch.setattr(restore, '_history', lambda _path: [])
    monkeypatch.setattr(restore, '_load_reference_membership', lambda: ({key: None}, {'start': '2026-10-12', 'end': '2026-10-16'}))
    monkeypatch.setattr(contracts, 'PUBLIC', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['restore', '--apply', '--today', '2026-10-13'])
    assert restore.main() == 0
    assert symbol.read_bytes() == before


@pytest.mark.parametrize('actual_origin', ['calendar', 'symbol_history'])
def test_reported_same_day_actuals_remain_recoverable_under_new_policy(tmp_path, monkeypatch, actual_origin):
    path = tmp_path / 'week.json'
    current = _event('REPORTED', '2026-10-13', eps_actual=0 if actual_origin == 'calendar' else None,
                     ml_publication_status='held')
    path.write_text(json.dumps({'window': {'start': '2026-10-12', 'end': '2026-10-16'}, 'events': [current]}))
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    if actual_origin == 'symbol_history':
        symbols = tmp_path / 'symbols'
        symbols.mkdir()
        (symbols / 'REPORTED.json').write_text(json.dumps({'symbol': 'REPORTED',
            'earnings_history': [{'date': '2026-10-13', 'revenue_actual': 0}]}))
        monkeypatch.setattr(restore, 'SYMBOLS_DIR', symbols)
    monkeypatch.setattr(restore, '_history', lambda _path: ['old'])
    old = _event('REPORTED', '2026-10-13', em_ml_pct=.04, ml_snapshot_date='2026-10-12',
                 forecast_frozen_eligible=True, forecast_id='reported', forecast_model_bundle_id='historical-bundle')
    monkeypatch.setattr(restore, '_bundle_at', lambda *_args: {'events': [old]})
    monkeypatch.setattr(restore, '_commit_at', lambda *_args: None)
    repaired = restore.recover_week(path, {('REPORTED', '2026-10-13'): None}, date(2026, 10, 13), apply=True)
    result = repaired[('REPORTED', '2026-10-13')]
    assert result['eps_actual'] == current['eps_actual'] and result['em_ml_pct'] == .04
    assert result['forecast_model_bundle_id'] == 'historical-bundle'
    assert restore._symbol_expected_move(result)['ml_publication_status'] == 'held'


def test_legacy_markerless_same_day_recovery_keeps_prior_behavior(tmp_path, monkeypatch):
    path = tmp_path / 'week.json'
    path.write_text(json.dumps({'window': {'start': '2026-10-12', 'end': '2026-10-16'},
                               'events': [_event('LEGACY', '2026-10-13')]}))
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    monkeypatch.setattr(restore, '_history', lambda _path: ['old'])
    old = _event('LEGACY', '2026-10-13', em_ml_pct=.04, ml_snapshot_date='2026-10-12',
                 forecast_frozen_eligible=True)
    monkeypatch.setattr(restore, '_bundle_at', lambda *_args: {'events': [old]})
    monkeypatch.setattr(restore, '_commit_at', lambda *_args: None)
    result = restore.recover_week(path, {('LEGACY', '2026-10-13'): None}, date(2026, 10, 13), apply=True)
    assert result[('LEGACY', '2026-10-13')]['em_ml_pct'] == .04


def test_retained_week_prunes_confirmed_reschedule_without_moving_forecast(tmp_path, monkeypatch):
    import sys
    import validate_public_contracts as contracts

    weeks = tmp_path / "weeks"
    weeks.mkdir()
    old = _event("STEM", "2026-11-05", em_ml_pct=0.103453, actual=0.155963)
    other = _event("OTHER", "2026-11-05")
    week = weeks / "2026-11-02.json"
    week.write_text(json.dumps({
        "events": [old, other], "window": {"start": "2026-11-02", "end": "2026-11-08"},
        "summary": {"total_events": 2},
    }))
    moved = _event("STEM", "2026-11-16", timing="amc")
    next_week = weeks / "2026-11-16.json"
    next_week.write_text(json.dumps({
        "events": [moved], "window": {"start": "2026-11-16", "end": "2026-11-22"},
    }))
    monkeypatch.setattr(restore, "PUBLIC_DIR", tmp_path)
    monkeypatch.setattr(restore, "WEEKS_DIR", weeks)
    monkeypatch.setattr(restore, "_load_reference_membership", lambda: (
        {("STEM", "2026-11-16"): None}, {"start": "2026-11-02", "end": "2026-12-05"},
    ))
    monkeypatch.setattr(restore, "_history", lambda _: [])
    published = []
    monkeypatch.setattr(restore, "_republish_manifest_and_screener", lambda: published.append(True))
    monkeypatch.setattr(contracts, "validate_forecast_surface_parity", lambda: None)
    monkeypatch.setattr(sys, "argv", ["restore", "--today", "2026-11-14"])
    assert restore.main() == 0
    assert json.loads(week.read_text())["events"] == [old, other]
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--apply"])
    assert restore.main() == 0
    assert json.loads(week.read_text())["events"] == [other]
    assert json.loads(week.read_text())["summary"]["total_events"] == 1
    assert json.loads(next_week.read_text())["events"] == [moved]
    assert restore.main() == 0
    assert published == [True]


@pytest.mark.parametrize("today", [date(2026, 11, 16), date(2026, 11, 18)])
def test_previously_published_ml_recovers_missing_current_hold(tmp_path, monkeypatch, today):
    from datetime import datetime

    key = ('TSN', '2026-11-16')
    historical = _event(*key, timing='bmo', em_ml_pct=.04027,
        ml_snapshot_date='2026-11-13', forecast_id='published-id',
        forecast_scored_at='2026-11-15T08:03:23+00:00', forecast_frozen_eligible=True,
        ml_publication_status='eligible', ml_status='available',
        display_forecast_method='ml', display_forecast_pct=.04027)
    current = {**historical, 'ml_publication_status': 'held',
               'ml_publication_reason': 'no_eligible_current_forecast',
               'forecast_published_at': '2026-11-17T08:00:00+00:00'}
    path = tmp_path / '2026-11-16.json'
    path.write_text(json.dumps({'window': {'start': key[1], 'end': '2026-11-20'}, 'events': [current]}))
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    monkeypatch.setattr(restore, 'SYMBOLS_DIR', tmp_path / 'symbols')
    monkeypatch.setattr(restore, '_history', lambda _: ['later', 'original'])
    monkeypatch.setattr(restore, '_bundle_at', lambda c, _: {'events': [current if c == 'later' else historical]})
    monkeypatch.setattr(restore, '_commit_at', lambda c: datetime.fromisoformat(
        '2026-11-17T08:00:00+00:00' if c == 'later' else '2026-11-15T08:32:29+00:00'))
    restored = restore.recover_week(path, {key: None}, today, apply=True)[key]
    assert restored['ml_publication_status'] == 'eligible'
    assert 'ml_publication_reason' not in restored
    assert restored['forecast_id'] == 'published-id'
    assert restored['em_ml_pct'] == .04027
    assert restored['forecast_published_at'] == '2026-11-15T08:32:29+00:00'
    assert restore.recover_week(path, {key: None}, today, apply=True) == {}


@pytest.mark.parametrize(('reason', 'original_date', 'commit_date', 'today'), [
    ('feature_drift', '2026-11-16', '2026-11-15', date(2026, 11, 18)),
    ('no_eligible_current_forecast', '2026-11-17', '2026-11-15', date(2026, 11, 18)),
    ('no_eligible_current_forecast', '2026-11-16', '2026-11-17', date(2026, 11, 18)),
    ('no_eligible_current_forecast', '2026-11-16', '2026-11-15', date(2026, 11, 15)),
])
def test_restoration_needs_exact_event_and_predeadline_publication(
    tmp_path, monkeypatch, reason, original_date, commit_date, today,
):
    from datetime import datetime

    key = ('TSN', '2026-11-16')
    current = _event(*key, em_ml_pct=.04, ml_snapshot_date='2026-11-13',
        forecast_id='published-id', forecast_frozen_eligible=True,
        ml_publication_status='held', ml_publication_reason=reason,
        forecast_scored_at='2026-11-15T08:00:00+00:00')
    original = {**current, 'earnings_date': original_date, 'ml_publication_status': 'eligible',
                'display_forecast_method': 'ml', 'display_forecast_pct': .04,
                'forecast_published_at': '2026-11-15T08:00:00+00:00'}
    path = tmp_path / 'week.json'
    path.write_text(json.dumps({'window': {'start': key[1], 'end': '2026-11-20'}, 'events': [current]}))
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    monkeypatch.setattr(restore, 'SYMBOLS_DIR', tmp_path / 'symbols')
    monkeypatch.setattr(restore, '_history', lambda _: ['original'])
    monkeypatch.setattr(restore, '_bundle_at', lambda *_: {'events': [original]})
    monkeypatch.setattr(restore, '_commit_at', lambda _: datetime.fromisoformat(commit_date+'T08:32:29+00:00'))
    restore.recover_week(path, {key: None}, today, apply=True)
    actual = json.loads(path.read_text())['events'][0]
    assert actual['ml_publication_status'] == 'held'
    assert actual['ml_publication_reason'] == reason


def test_event_morning_recovery_updates_both_calendar_and_symbol(tmp_path, monkeypatch):
    import sys
    from datetime import datetime
    import validate_public_contracts as contracts

    key = ('TSN', '2026-11-16')
    symbols, weeks = tmp_path / 'symbols', tmp_path / 'weeks'
    symbols.mkdir()
    weeks.mkdir()
    published = _event(*key, timing='bmo', as_of_date='2026-11-13',
        em_ml_pct=.04027, ml_snapshot_date='2026-11-13', forecast_id='published-id',
        forecast_scored_at='2026-11-15T08:03:23+00:00', forecast_frozen_eligible=True,
        ml_publication_status='eligible', ml_status='available',
        display_forecast_method='ml', display_forecast_pct=.04027)
    held = _event(*key, timing='bmo', ml_publication_status='held',
        ml_publication_reason='no_eligible_current_forecast', ml_status='unavailable_model',
        display_forecast_method='ml_unavailable', display_forecast_pct=None,
        as_of_date='2026-11-13')
    week = weeks / '2026-11-16.json'
    week.write_text(json.dumps({'metadata': {'as_of_date': '2026-11-13'},
        'window': {'start': key[1], 'end': '2026-11-20'}, 'events': [held]}))
    symbol = symbols / 'TSN.json'
    symbol.write_text(json.dumps({'symbol': 'TSN', 'as_of_date': '2026-11-13',
        'next_earnings': key[1], 'expected_move': held,
        'earnings_history': [{'date': key[1], 'ml_publication_status': 'held',
                             'ml_publication_reason': 'no_eligible_current_forecast'}]}))
    (tmp_path / 'control-plane.json').write_text(json.dumps({'model': {
        'publication_policy': 'quantiv.event-forecast-eligibility.v1'}}))
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    monkeypatch.setattr(restore, 'WEEKS_DIR', weeks)
    monkeypatch.setattr(restore, 'SYMBOLS_DIR', symbols)
    monkeypatch.setattr(restore, '_load_reference_membership', lambda: (
        {key: None}, {'start': key[1], 'end': '2026-11-20'}))
    monkeypatch.setattr(restore, '_history', lambda _: ['original'])
    monkeypatch.setattr(restore, '_bundle_at', lambda *_: {'events': [published]})
    monkeypatch.setattr(restore, '_commit_at', lambda _: datetime.fromisoformat('2026-11-15T08:32:29+00:00'))
    monkeypatch.setattr(restore, '_republish_manifest_and_screener', lambda: None)
    monkeypatch.setattr(contracts, 'PUBLIC', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['restore', '--apply', '--today', '2026-11-16'])
    assert restore.main() == 0
    restored = json.loads(symbol.read_text())
    assert restored['expected_move']['ml_publication_status'] == 'eligible'
    assert restored['expected_move']['forecast_id'] == 'published-id'
    assert 'ml_publication_reason' not in restored['earnings_history'][0]
    assert contracts._symbol_page_signature(restored, key[1])[0] == ('ml', .04027)
    contracts.validate_forecast_surface_parity()
    originals = week.read_bytes(), symbol.read_bytes()
    assert restore.main() == 0
    assert originals == (week.read_bytes(), symbol.read_bytes())


@pytest.mark.parametrize(('snapshot', 'hour', 'expected'), [
    ('2026-11-12', 12, 'eligible'), ('2026-11-11', 12, 'held'),
    ('2026-11-11', 22, 'eligible'),
])
def test_same_day_retention_uses_grace_until_event_cutoff(tmp_path, monkeypatch, snapshot, hour, expected):
    from datetime import datetime, timezone
    key = ('TEST', '2026-11-16')
    current = _event(*key, timing='amc', ml_publication_status='held',
                     ml_publication_reason='no_eligible_current_forecast')
    prior = {**current, 'ml_publication_status': 'eligible', 'forecast_id': 'prior',
             'em_ml_pct': .05, 'ml_snapshot_date': snapshot, 'forecast_frozen_eligible': True,
             'display_forecast_method': 'ml', 'display_forecast_pct': .05}
    path = tmp_path / 'week.json'
    path.write_text(json.dumps({'window': {'start': key[1], 'end': key[1]}, 'events': [current]}))
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    monkeypatch.setattr(restore, 'SYMBOLS_DIR', tmp_path / 'symbols')
    monkeypatch.setattr(restore, '_history', lambda _: ['prior'])
    monkeypatch.setattr(restore, '_bundle_at', lambda *_: {'events': [prior]})
    monkeypatch.setattr(restore, '_commit_at', lambda _: datetime(2026, 11, 12, 23, tzinfo=timezone.utc))
    restore.recover_week(path, {key: None}, date(2026, 11, 16), apply=True,
                         now=datetime(2026, 11, 16, hour, tzinfo=timezone.utc))
    assert json.loads(path.read_text())['events'][0]['ml_publication_status'] == expected


def test_restored_symbol_option_observation_keeps_its_own_as_of(tmp_path, monkeypatch):
    event = _event('ENR', '2026-11-17', as_of_date='2026-11-12',
        em_iv_pct=.11, em_straddle_pct=.10, expiry_date='2026-11-20',
        days_to_expiry=8, spot_price=25., atm_strike=25., atm_iv=.7,
        skew_atm=.0436, term_slope=.1)
    symbol = {'symbol': 'ENR', 'as_of_date': '2026-11-16',
              'expected_move': restore._symbol_expected_move(event)}
    (tmp_path / 'ENR.json').write_text(json.dumps(symbol))
    monkeypatch.setattr(restore, 'SYMBOLS_DIR', tmp_path)
    candidate = restore._symbol_expected_move_candidate(('ENR', '2026-11-17'))
    for field in ('as_of_date', 'spot_price', 'atm_strike', 'atm_iv', 'skew_atm', 'term_slope'):
        assert candidate[field] == event[field]


def test_timing_correction_cannot_reuse_ml_published_after_current_deadline(tmp_path, monkeypatch):
    from datetime import datetime

    key = ('TEST', '2026-11-16')
    current = _event(*key, timing='bmo', ml_publication_status='held',
                     ml_publication_reason='no_eligible_current_forecast')
    historical = _event(*key, timing='amc', em_ml_pct=.05, ml_snapshot_date='2026-11-13',
        forecast_id='midday-forecast', forecast_scored_at='2026-11-16T14:00:00+00:00',
        forecast_frozen_eligible=True, ml_publication_status='eligible',
        display_forecast_method='ml', display_forecast_pct=.05)
    path = tmp_path / 'week.json'
    path.write_text(json.dumps({'window': {'start': key[1], 'end': key[1]}, 'events': [current]}))
    monkeypatch.setattr(restore, 'PUBLIC_DIR', tmp_path)
    monkeypatch.setattr(restore, 'SYMBOLS_DIR', tmp_path / 'symbols')
    monkeypatch.setattr(restore, '_history', lambda _: ['midday'])
    monkeypatch.setattr(restore, '_bundle_at', lambda *_: {'events': [historical]})
    monkeypatch.setattr(restore, '_commit_at', lambda _: datetime.fromisoformat('2026-11-16T15:00:00+00:00'))
    restore.recover_week(path, {key: None}, date(2026, 11, 18), apply=True)
    event = json.loads(path.read_text())['events'][0]
    assert event['ml_publication_status'] == 'held'
    assert event['timing'] == 'bmo'


@pytest.mark.parametrize("source", ["git", "expected_move", "symbol_history"])
@pytest.mark.parametrize(("archived_timing", "reference_timing", "admitted"), [
    ("bmo", "amc", False), ("unknown", "amc", False),
    ("after_market_close", "amc", True), ("bmo", "unknown", True),
])
def test_restoration_selects_session_compatible_evidence(
    tmp_path, monkeypatch, source, archived_timing, reference_timing, admitted,
):
    key = ("TEST", "2026-11-16")
    window = {"start": key[1], "end": key[1]}
    reference = tmp_path / "calendar-reference.json"
    reference.write_text(json.dumps({"window": window, "events": [_event(*key, timing=reference_timing)]}))
    monkeypatch.setattr(restore, "CALENDAR_REFERENCE", reference)
    monkeypatch.setattr(restore, "PUBLIC_DIR", tmp_path)
    monkeypatch.setattr(restore, "SYMBOLS_DIR", tmp_path / "symbols")
    membership, _ = restore._load_reference_membership()
    path = tmp_path / "week.json"
    # Git history can reconstruct an entirely missing week row. The other two
    # sources exercise repair of a generated row that already has actuals.
    current = _event(*key, timing=reference_timing, eps_actual=0)
    path.write_text(json.dumps({"window": window, "events": [] if source == "git" else [current]}))
    prior = _event(*key, timing=archived_timing, em_ml_pct=.12, ml_snapshot_date="2026-11-13",
                   forecast_frozen_eligible=True, forecast_id="old", as_of_date="2026-11-13",
                   em_iv_pct=.15, hist_move_med_4q=.03)
    monkeypatch.setattr(restore, "_history", lambda _: ["original"] if source == "git" else [])
    monkeypatch.setattr(restore, "_bundle_at", lambda *_: {"events": [prior]})
    monkeypatch.setattr(restore, "_commit_at", lambda _: restore.datetime.fromisoformat("2026-11-13T19:00:00+00:00"))
    if source != "git":
        method = "_symbol_expected_move_candidate" if source == "expected_move" else "_symbol_history_candidate"
        monkeypatch.setattr(restore, method, lambda _: prior)

    restore.recover_week(path, membership, date(2026, 11, 18), apply=True)
    row, = json.loads(path.read_text())["events"]
    assert row["display_forecast_method"] == ("ml" if admitted else "historical")
    assert row["display_forecast_pct"] == (.12 if admitted else .03)
    if not admitted:
        assert row["timing"] == reference_timing
        for field in ("forecast_id", "em_ml_pct", "em_iv_pct"):
            assert row.get(field) is None
    if source != "git":
        assert row["eps_actual"] == 0


def test_unknown_reference_does_not_mix_two_known_reaction_windows(tmp_path, monkeypatch):
    key = ("TEST", "2026-11-16")
    window = {"start": key[1], "end": key[1]}
    path = tmp_path / "week.json"
    path.write_text(json.dumps({"window": window, "events": [_event(*key, timing="unknown", fallback_reason=None)]}))
    amc = _event(*key, timing="amc", em_ml_pct=.09, ml_snapshot_date="2026-11-12",
                 forecast_frozen_eligible=True, as_of_date="2026-11-12", em_iv_pct=.06)
    bmo = _event(*key, timing="bmo", as_of_date="2026-11-13", em_iv_pct=.14)
    monkeypatch.setattr(restore, "PUBLIC_DIR", tmp_path)
    monkeypatch.setattr(restore, "SYMBOLS_DIR", tmp_path / "symbols")
    monkeypatch.setattr(restore, "_history", lambda _: ["published"])
    monkeypatch.setattr(restore, "_bundle_at", lambda *_: {"events": [amc, bmo]})
    monkeypatch.setattr(restore, "_commit_at", lambda _: None)
    restore.recover_week(path, {key: "unknown"}, date(2026, 11, 18), apply=True)
    row, = json.loads(path.read_text())["events"]
    assert row["timing"] == "amc"
    assert row["em_ml_pct"] == .09
    assert row["em_iv_pct"] == .06
    assert restore.recover_week(path, {key: "unknown"}, date(2026, 11, 18), apply=True) == {}


def test_symbol_repair_respects_history_row_session(tmp_path, monkeypatch):
    key = ("TEST", "2026-11-16")
    row = {"date": key[1], "timing": "bmo", "actual": .02}
    symbol = tmp_path / "TEST.json"
    symbol.write_text(json.dumps({"next_earnings": key[1], "earnings_history": [row]}))
    monkeypatch.setattr(restore, "SYMBOLS_DIR", tmp_path)
    published = _event(*key, timing="amc", as_of_date="2026-11-13",
                       em_ml_pct=.14, ml_snapshot_date="2026-11-13", forecast_frozen_eligible=True)
    restore._repair_symbol_payloads({key: published}, apply=True)
    payload = json.loads(symbol.read_text())
    assert payload["earnings_history"] == [row]
    assert payload["expected_move"]["timing"] == "amc"
    assert payload["expected_move"]["em_ml_pct"] == .14
