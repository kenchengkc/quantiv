"""Regression tests for carrying reported events across a rebuild.

An expected move is only observable before the print. Once an earnings date has
passed, `compute_em_math` returns None for it and a plain rebuild drops the row,
so the calendar renders the event with no forecast. These tests pin the rule that
reported events survive a rebuild while upcoming ones stay fail-closed.
"""

from __future__ import annotations

from datetime import date
import json

import pytest

from frontend_data.payloads import (
    attach_frozen_event_forecasts,
    enrich_reported_event_forecasts,
    preserve_reported_events,
)


def _event(ticker: str, earnings_date: str, **extra) -> dict:
    return {"ticker": ticker, "earnings_date": earnings_date, **extra}


def test_reported_events_survive_a_midweek_rebuild():
    """The bug: Mon/Tue reporters eroded out of the current week's bundle.

    Rebuilding on Thursday can no longer price Tuesday's print, so the fresh
    build only contains Thursday's event. The Tuesday row has to be retained
    with its forecast instead of silently disappearing.
    """
    fresh = [_event("ADBE", "2026-09-10", em_straddle_pct=0.108)]
    prior = [
        _event("CASY", "2026-09-08", em_straddle_pct=0.061),
        _event("CHWY", "2026-09-09", em_ml_pct=0.094),
        _event("ADBE", "2026-09-10", em_straddle_pct=0.108),
    ]

    merged = preserve_reported_events(fresh, prior, date(2026, 9, 10))

    assert [e["ticker"] for e in merged] == ["CASY", "CHWY", "ADBE"]
    assert merged[0]["em_straddle_pct"] == 0.061
    assert merged[1]["em_ml_pct"] == 0.094


def test_upcoming_events_stay_fail_closed():
    """A still-upcoming event that the fresh build declined to publish must not
    be resurrected from yesterday's bundle — absence of current evidence is the
    honest state for an event that has not reported yet."""
    fresh: list[dict] = []
    prior = [_event("HUBG", "2026-09-17", em_straddle_pct=0.052)]

    assert preserve_reported_events(fresh, prior, date(2026, 9, 14)) == []


def test_event_reporting_today_is_retained():
    """An event dated today has already been priced at least once, so it is
    retained rather than dropped mid-session."""
    prior = [_event("KR", "2026-09-11", em_ml_pct=0.047)]

    merged = preserve_reported_events([], prior, date(2026, 9, 11))

    assert [e["ticker"] for e in merged] == ["KR"]


def _banr_forecasts():
    prior = _event(
        "BANR", "2026-10-21", timing="amc", em_ml_pct=0.019621,
        display_forecast_pct=0.019621, display_forecast_method="ml",
        ml_snapshot_date="2026-10-19", model_horizon=2,
        forecast_id="prior-two-day", forecast_feature_hash="prior-features",
        forecast_frozen_eligible=True, p10=0.01, p90=0.04,
    )
    fresh = _event(
        "BANR", "2026-10-21", timing="amc", em_ml_pct=0.023732,
        display_forecast_pct=0.023732, display_forecast_method="ml",
        ml_snapshot_date="2026-10-20", model_horizon=1,
        forecast_id="current-one-day", forecast_feature_hash="current-features",
        forecast_frozen_eligible=True, p10=0.015, p90=0.05,
    )
    return prior, fresh


def test_same_day_unreported_refresh_keeps_current_admitted_forecast(tmp_path, monkeypatch):
    from frontend_data.forecast_artifacts import withhold_upcoming_ml
    import validate_public_contracts as contracts

    prior, fresh = _banr_forecasts()
    events = preserve_reported_events([fresh], [prior], date(2026, 10, 21))
    (tmp_path / "weeks").mkdir()
    (tmp_path / "symbols").mkdir()
    week = tmp_path / "weeks/2026-10-19.json"
    week.write_text(json.dumps({"metadata": {"as_of_date": "2026-10-20"}, "events": events}))
    (tmp_path / "symbols/BANR.json").write_text(json.dumps({
        "symbol": "BANR", "as_of_date": "2026-10-20", "expected_move": fresh,
        "earnings_history": [], "straddle_features": [],
    }))
    withhold_upcoming_ml(tmp_path, today=date(2026, 10, 21),
        eligible_forecast_ids={fresh["forecast_id"]},
        eligible_event_keys={"BANR|2026-10-21"})
    monkeypatch.setattr(contracts, "PUBLIC", tmp_path)
    contracts.validate_forecast_surface_parity()
    published = json.loads(week.read_text())["events"][0]
    for key in ("em_ml_pct", "forecast_id", "forecast_feature_hash", "ml_snapshot_date", "model_horizon", "p10", "p90"):
        assert published[key] == fresh[key]


@pytest.mark.parametrize("reported_in", ["fresh", "prior", "other_surface", "past"])
def test_reported_refresh_preserves_forecast_identity_with_value(reported_in):
    prior, fresh = _banr_forecasts()
    if reported_in == "fresh":
        fresh["eps_actual"] = 0.0
    elif reported_in == "prior":
        prior["revenue_actual"] = 123.0
    fresh["realized_move_pct"] = -0.03
    fresh["forecast_published_at"] = "2026-10-21T10:00:00Z"
    today = date(2026, 10, 22) if reported_in == "past" else date(2026, 10, 21)
    kwargs = {"reported_event_keys": {"BANR|2026-10-21"}} if reported_in == "other_surface" else {}
    event = preserve_reported_events([fresh], [prior], today, **kwargs)[0]
    for key in ("em_ml_pct", "forecast_id", "forecast_feature_hash", "ml_snapshot_date", "model_horizon", "p10", "p90"):
        assert event[key] == prior[key]
    assert "forecast_published_at" not in event
    assert event["realized_move_pct"] == -0.03


def test_reported_legacy_forecast_does_not_inherit_fresh_admission_identity():
    prior, fresh = _banr_forecasts()
    for key in list(prior):
        if key.startswith("forecast_"):
            prior.pop(key)
    event = preserve_reported_events([fresh], [prior], date(2026, 10, 22))[0]
    assert event["em_ml_pct"] == prior["em_ml_pct"]
    assert "forecast_id" not in event
    assert "forecast_frozen_eligible" not in event


@pytest.mark.parametrize("previous_median", [0.0, None, 0.031])
def test_reported_refresh_freezes_historical_context_with_its_as_of(previous_median):
    key = ("WHK", "2026-11-13")
    prior = _event(*key, as_of_date="2026-11-12", display_forecast_method="ml_unavailable",
                   ml_publication_status="held", ml_publication_reason="no_eligible_current_forecast")
    if previous_median is not None:
        prior.update(hist_move_avg_4q=previous_median, hist_move_med_4q=previous_median)
    fresh = _event(*key, as_of_date="2026-11-13", hist_move_avg_4q=0.007614,
                   hist_move_med_4q=0.007614, ml_publication_reason="feature_drift",
                   options_publication_source_date="2026-11-13", eps_actual=0.15)
    merged, = preserve_reported_events([fresh], [prior], date(2026, 11, 14))
    assert merged["as_of_date"] == "2026-11-12"
    assert merged.get("hist_move_med_4q") == merged.get("hist_move_avg_4q") == previous_median
    assert merged["ml_publication_reason"] == prior["ml_publication_reason"]
    assert "options_publication_source_date" not in merged
    assert merged["eps_actual"] == fresh["eps_actual"]


def test_fresh_rows_win_over_retained_rows():
    """A late EPS actual or corrected realized move landing in the fresh build
    replaces the retained copy instead of duplicating the event."""
    fresh = [_event("ADBE", "2026-09-10", realized_move_pct=0.0137, eps_actual=5.31)]
    prior = [_event("ADBE", "2026-09-10", realized_move_pct=None, eps_actual=None)]

    merged = preserve_reported_events(fresh, prior, date(2026, 9, 14))

    assert len(merged) == 1
    assert merged[0]["eps_actual"] == 5.31
    assert merged[0]["realized_move_pct"] == 0.0137


def test_non_canonical_dates_are_not_resurrected():
    """A revised date the dedup collapsed away must not come back as a
    duplicate of the canonical event."""
    canonical = {("PLUS", "2026-09-09")}
    fresh = [_event("PLUS", "2026-09-09", em_straddle_pct=0.07)]
    prior = [
        _event("PLUS", "2026-09-08", em_straddle_pct=0.07),
        _event("PLUS", "2026-09-09", em_straddle_pct=0.07),
    ]

    merged = preserve_reported_events(fresh, prior, date(2026, 9, 14), canonical)

    assert [(e["ticker"], e["earnings_date"]) for e in merged] == [("PLUS", "2026-09-09")]


def test_output_stays_sorted_by_date_then_ticker():
    fresh = [_event("ZTS", "2026-09-09")]
    prior = [_event("ABM", "2026-09-08"), _event("AEO", "2026-09-09")]

    merged = preserve_reported_events(fresh, prior, date(2026, 9, 14))

    assert [(e["earnings_date"], e["ticker"]) for e in merged] == [
        ("2026-09-08", "ABM"),
        ("2026-09-09", "AEO"),
        ("2026-09-09", "ZTS"),
    ]


def test_fresh_reported_row_keeps_prior_ml_forecast_but_refreshes_outcome():
    fresh = [
        _event(
            "MU",
            "2026-09-16",
            em_ml_pct=None,
            display_forecast_pct=None,
            realized_move_pct=-0.071,
            eps_actual=2.91,
        )
    ]
    prior = [
        _event(
            "MU",
            "2026-09-16",
            em_ml_pct=0.083,
            model_horizon=1,
            ml_snapshot_date="2026-09-15",
            display_forecast_pct=0.083,
            display_forecast_method="ml",
            realized_move_pct=None,
            eps_actual=None,
        )
    ]

    merged = preserve_reported_events(fresh, prior, date(2026, 9, 17))

    assert len(merged) == 1
    event = merged[0]
    assert event["em_ml_pct"] == 0.083
    assert event["display_forecast_pct"] == 0.083
    assert event["display_forecast_method"] == "ml"
    assert event["ml_snapshot_date"] == "2026-09-15"
    assert event["realized_move_pct"] == -0.071
    assert event["eps_actual"] == 2.91



def test_frozen_event_archive_populates_reported_hero_and_history():
    detail = {
        "expected_move": None,
        "earnings_history": [
            {
                "date": "2026-09-16",
                "timing": "after_market_close",
                "actual": -0.071,
                "eps_actual": 2.91,
            }
        ],
    }
    archive = {
        ("MU", "2026-09-16"): {
            "act_symbol": "MU", "timing": "amc",
            "earnings_date": date(2026, 9, 16),
            "snapshot_date": date(2026, 9, 15),
            "model_horizon": 1,
            "em_ml_pct": 0.083,
            "em_ml_abs": 9.12,
            "p10": 0.03,
            "p25": 0.05,
            "p50": 0.08,
            "p75": 0.11,
            "p90": 0.14,
        }
    }

    result = attach_frozen_event_forecasts(
        detail,
        "MU",
        archive,
        current_event_date=date(2026, 9, 16),
        today=date(2026, 9, 17),
    )

    assert result["expected_move"]["display_forecast_method"] == "ml"
    assert result["expected_move"]["display_forecast_pct"] == 0.083
    assert result["expected_move"]["forecast_frozen"] is True
    assert result["earnings_history"][0]["em_ml_pct"] == 0.083
    assert result["earnings_history"][0]["ml_snapshot_date"] == "2026-09-15"
    assert result["earnings_history"][0]["forecast_frozen"] is True


def test_upcoming_event_does_not_replace_current_expected_move_with_archive():
    detail = {
        "expected_move": {
            "earnings_date": "2026-09-25",
            "em_ml_pct": 0.06,
        },
        "earnings_history": [],
    }
    archive = {
        ("MU", "2026-09-25"): {
            "act_symbol": "MU",
            "earnings_date": date(2026, 9, 25),
            "snapshot_date": date(2026, 9, 18),
            "model_horizon": 7,
            "em_ml_pct": 0.05,
        }
    }

    result = attach_frozen_event_forecasts(
        detail,
        "MU",
        archive,
        current_event_date=date(2026, 9, 25),
        today=date(2026, 9, 19),
    )

    assert result["expected_move"]["em_ml_pct"] == 0.06
    assert result["expected_move"].get("forecast_frozen") is None



def test_reported_symbol_uses_iv_forecast_before_historical_median():
    detail = {
        "expected_move": None,
        "earnings_history": [
            {
                "date": "2026-09-09",
                "timing": "after_market_close",
                "actual": -0.14666,
                "implied": 0.081714,
                "implied_as_of": "2026-09-08",
                "implied_expiration": "2026-09-18",
                "implied_dte": 10,
                "implied_lead_days": 1,
                "implied_atm_strike": 70.0,
                "implied_straddle_abs": 5.72,
                "implied_atm_iv": 0.62145,
                "implied_quality_status": "decision_eligible_eod",
            }
        ],
    }

    result = attach_frozen_event_forecasts(
        detail,
        "COO",
        {},
        current_event_date=date(2026, 9, 9),
        today=date(2026, 9, 10),
    )

    expected = result["expected_move"]
    assert expected["display_forecast_method"] == "options_math"
    assert expected["display_forecast_pct"] == pytest.approx(round(0.62145 * (10 / 365.0) ** 0.5, 6))
    assert expected["display_forecast_as_of"] == "2026-09-08"
    assert expected["as_of_date"] == "2026-09-08"
    assert expected["options_status"] == "decision_eligible"
    assert expected["forecast_frozen"] is True


def test_archived_ml_wins_over_historical_iv_and_iv_is_preserved():
    detail = {
        "expected_move": None,
        "earnings_history": [
            {
                "date": "2026-09-16",
                "timing": "after_market_close",
                "actual": 0.013,
                "implied": 0.0498,
                "implied_as_of": "2026-09-16",
                "implied_dte": 16,
                "implied_atm_iv": 0.29635,
                "implied_quality_status": "decision_eligible_eod",
            }
        ],
    }
    archive = {
        ("FDX", "2026-09-16"): {
            "act_symbol": "FDX", "timing": "amc",
            "earnings_date": date(2026, 9, 16),
            "snapshot_date": date(2026, 9, 14),
            "model_horizon": 2,
            "em_ml_pct": 0.036898,
        }
    }

    result = attach_frozen_event_forecasts(
        detail,
        "FDX",
        archive,
        current_event_date=date(2026, 9, 16),
        today=date(2026, 9, 17),
    )

    assert result["expected_move"]["display_forecast_method"] == "ml"
    assert result["expected_move"]["display_forecast_pct"] == pytest.approx(0.036898)
    assert result["expected_move"]["em_ml_pct"] == 0.036898
    assert result["expected_move"]["ml_status"] == "available"



def test_reported_calendar_and_symbol_share_the_same_frozen_ml_forecast(
    monkeypatch: pytest.MonkeyPatch,
):
    evidence = {
        "timing": "bmo",
        "implied": 0.10087,
        "implied_as_of": "2026-09-09",
        "implied_expiration": "2026-09-25",
        "implied_dte": 16,
        "implied_lead_days": 1,
        "implied_atm_strike": 23.0,
        "implied_straddle_abs": 2.32,
        "implied_atm_iv": 0.5927,
        "implied_quality_status": "decision_eligible_eod",
    }
    monkeypatch.setattr(
        "frontend_data.payloads._historical_option_evidence",
        lambda _conn, ticker, _cutoff: (
            {date(2026, 9, 10): evidence} if ticker == "M" else {}
        ),
    )
    archive = {
        ("M", "2026-09-10"): {
            "act_symbol": "M", "timing": "bmo",
            "earnings_date": date(2026, 9, 10),
            "snapshot_date": date(2026, 9, 9),
            "model_horizon": 1,
            "em_ml_pct": 0.055115,
        }
    }
    calendar = [
        _event(
            "M",
            "2026-09-10",
            timing="bmo",
            display_forecast_pct=0.025883,
            display_forecast_method="historical",
        )
    ]

    changed = enrich_reported_event_forecasts(
        object(),
        calendar,
        today=date(2026, 9, 19),
        archive=archive,
    )

    expected_iv = 0.5927 * (16 / 365.0) ** 0.5
    assert changed == 1
    assert calendar[0]["display_forecast_method"] == "ml"
    assert calendar[0]["display_forecast_pct"] == pytest.approx(0.055115)
    assert calendar[0]["em_iv_pct"] == pytest.approx(round(expected_iv, 6))
    assert calendar[0]["em_straddle_pct"] == pytest.approx(0.10087)
    assert calendar[0]["em_ml_pct"] == pytest.approx(0.055115)

    detail = {
        "expected_move": None,
        "earnings_history": [
            {
                "date": "2026-09-10",
                "timing": "bmo",
                **evidence,
            }
        ],
    }
    symbol = attach_frozen_event_forecasts(
        detail,
        "M",
        archive,
        current_event_date=date(2026, 9, 10),
        today=date(2026, 9, 19),
    )

    assert symbol["expected_move"]["display_forecast_method"] == "ml"
    assert symbol["expected_move"]["display_forecast_pct"] == pytest.approx(0.055115)
    assert symbol["expected_move"]["display_forecast_pct"] == pytest.approx(
        calendar[0]["display_forecast_pct"]
    )


def test_reported_timing_correction_does_not_relabel_prior_or_archived_ml(monkeypatch):
    day = date(2026, 10, 21)
    key = ("BANR", day.isoformat())
    prior = _event(*key, timing="bmo", em_ml_pct=.22, forecast_frozen_eligible=True)
    fresh = _event(*key, timing="amc", eps_actual=1.2)
    merged, = preserve_reported_events([fresh], [prior], date(2026, 10, 22))
    assert merged == fresh
    archive = {key: {"timing": "before_market_open", "em_ml_pct": .22, "freeze_eligible": True}}
    monkeypatch.setattr("frontend_data.payloads._historical_option_evidence", lambda *_: {})
    enrich_reported_event_forecasts(None, [merged], today=day, archive=archive)
    assert "em_ml_pct" not in merged
    detail = {"earnings_history": [{"date": day.isoformat(), "timing": "amc"}]}
    attach_frozen_event_forecasts(detail, "BANR", archive, current_event_date=day, today=day)
    assert "em_ml_pct" not in detail["earnings_history"][0]
    assert detail.get("expected_move") is None


def test_reported_week_does_not_relabel_an_old_options_snapshot(monkeypatch):
    day = date(2026, 10, 21)
    evidence = {"timing": "bmo", "implied": .11, "implied_as_of": "2026-10-20"}
    monkeypatch.setattr("frontend_data.payloads._historical_option_evidence", lambda *_: {day: evidence})
    event = _event("ABC", day.isoformat(), timing="amc")
    enrich_reported_event_forecasts(None, [event], today=day)
    assert event.get("display_forecast_pct") is None


def test_unknown_report_session_keeps_archived_ml_without_combining_other_session_options(monkeypatch):
    day = date(2026, 10, 21)
    evidence = {"timing": "bmo", "implied": .11, "implied_as_of": "2026-10-20"}
    monkeypatch.setattr("frontend_data.payloads._historical_option_evidence", lambda *_: {day: evidence})
    event = _event("ABC", day.isoformat(), timing="unknown")
    archive = {("ABC", day.isoformat()): {"timing": "amc", "em_ml_pct": .07}}
    enrich_reported_event_forecasts(None, [event], today=day, archive=archive)
    assert event["timing"] == "amc"
    assert event["display_forecast_pct"] == .07
    assert event.get("em_straddle_pct") is None


def test_unknown_history_session_preserves_the_audited_forecasts_own_timing():
    day = date(2026, 10, 21)
    key = ("ABC", day.isoformat())
    archive = {key: {"timing": "amc", "em_ml_pct": .07, "forecast_id": "audited"}}
    detail = {"earnings_history": [{"date": day.isoformat(), "timing": "unknown",
                "implied": .22, "implied_as_of": "2026-10-20"}]}
    attach_frozen_event_forecasts(detail, "ABC", archive, current_event_date=day, today=day)
    for node in (detail["earnings_history"][0], detail["expected_move"]):
        assert node["forecast_id"] == "audited"
        assert node["timing"] == "amc"
    assert detail["earnings_history"][0]["implied"] is None
    assert detail["expected_move"].get("straddle_pct") is None
