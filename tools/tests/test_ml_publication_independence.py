"""Regression coverage for publishing ML independently of strict options math."""

from __future__ import annotations

from datetime import date

import pytest

import frontend_data.payloads as payloads


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return None

    def fetchall(self):
        return self._rows


class _Conn:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, _sql, _params=None):
        return _Rows(self._rows)


def _forecast(snapshot_date: date, timing: str = "bmo") -> dict:
    return {
        "timing": timing,
        "em_ml_pct": 0.085007,
        "em_ml_abs": 4.347697,
        "correction_factor": 0.540955,
        "model_horizon": 14,
        "snapshot_date": snapshot_date,
        "p10": 0.011632,
        "p25": 0.034987,
        "p50": 0.080091,
        "p75": 0.136412,
        "p90": 0.183762,
    }


def _published_row():
    return (
        "CBRL",
        date(2026, 9, 23),
        "before_market_open",
        "Q3",
        None,
        None,
        None,
        None,
        None,
    )


def test_matching_ml_survives_when_strict_options_math_is_unavailable(monkeypatch):
    monkeypatch.setattr(payloads, "compute_em_math", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        payloads,
        "screener_extras",
        lambda *_args, **_kwargs: {
            "iv_rank": None,
            "hist_move_avg_4q": None,
            "iv_crush_pct": None,
        },
    )

    event_key = ("CBRL", "2026-09-23")
    events = payloads.build_week_events(
        _Conn([_published_row()]),
        as_of_date=date(2026, 9, 14),
        week_start=date(2026, 9, 21),
        week_end=date(2026, 9, 25),
        ml_lookup={event_key: _forecast(date(2026, 9, 9))},
        provider_lookup={},
        require_ml=True,
        canonical={event_key},
        published={event_key: "bmo"},
    )

    assert len(events) == 1
    event = events[0]
    assert event["em_method"] == "ml_lightgbm"
    assert event["em_ml_pct"] == 0.085007
    assert event["model_horizon"] == 14
    assert event["ml_snapshot_date"] == "2026-09-09"
    assert event["em_straddle_pct"] is None
    assert event["em_iv_pct"] is None


def test_ml_for_different_earnings_date_is_not_reused(monkeypatch):
    monkeypatch.setattr(payloads, "compute_em_math", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        payloads,
        "screener_extras",
        lambda *_args, **_kwargs: {
            "iv_rank": None,
            "hist_move_avg_4q": None,
            "iv_crush_pct": None,
        },
    )

    event_key = ("CBRL", "2026-09-23")
    events = payloads.build_week_events(
        _Conn([_published_row()]),
        as_of_date=date(2026, 9, 14),
        week_start=date(2026, 9, 21),
        week_end=date(2026, 9, 25),
        ml_lookup={("CBRL", "2026-09-22"): _forecast(date(2026, 9, 8))},
        provider_lookup={},
        require_ml=True,
        canonical={event_key},
        published={event_key: "bmo"},
    )

    assert len(events) == 1
    event = events[0]
    assert event["em_method"] is None
    assert "em_ml_pct" not in event
    assert "model_horizon" not in event
    assert "ml_snapshot_date" not in event


@pytest.mark.parametrize("matching_ml", [True, False])
def test_new_optionless_event_requires_exact_ml_but_no_current_options(monkeypatch, matching_ml):
    event_day = date(2099, 9, 23)
    event_key = ("NEW", event_day.isoformat())
    row = ("NEW", event_day, "amc", "Q3", None, None, None, None, None)
    monkeypatch.setattr(payloads, "compute_em_math", lambda *_a, **_kw: pytest.fail("held upcoming options must not be queried"))
    monkeypatch.setattr(payloads, "screener_extras", lambda *_a, **_kw: {})
    forecast_key = event_key if matching_ml else ("NEW", "2099-09-22")
    events = payloads.build_week_events(
        _Conn([row]), as_of_date=date(2099, 9, 9),
        week_start=event_day, week_end=event_day,
        ml_lookup={forecast_key: _forecast(date(2099, 9, 9), "amc")},
        require_ml=False, canonical={event_key}, published={}, options_available=False,
    )
    assert len(events) == int(matching_ml)
    if matching_ml:
        assert events[0]["em_ml_pct"] == 0.085007
        assert events[0]["model_horizon"] == 14
        assert events[0]["ml_snapshot_date"] == "2099-09-09"
        assert events[0]["em_straddle_pct"] is None


def test_retained_calendar_event_does_not_query_held_current_options(monkeypatch):
    event_day = date(2099, 9, 23)
    key = ("RETAINED", event_day.isoformat())
    monkeypatch.setattr(payloads, "compute_em_math", lambda *_a, **_kw: pytest.fail("held upcoming options must not be queried"))
    monkeypatch.setattr(payloads, "screener_extras", lambda *_a, **_kw: {})
    events = payloads.build_week_events(
        _Conn([]), as_of_date=date(2099, 9, 9), week_start=event_day, week_end=event_day,
        ml_lookup={key: _forecast(date(2099, 9, 9), "amc")}, published={key: "amc"}, options_available=False,
    )
    assert len(events) == 1 and events[0]["em_ml_pct"] == 0.085007


@pytest.mark.parametrize("calendar_only", [False, True])
@pytest.mark.parametrize("source,eligible", [("before_open", False), (None, False), ("after_close", True)])
def test_corrected_week_uses_only_forecasts_scored_for_its_session(monkeypatch, calendar_only, source, eligible):
    day = date(2099, 9, 23)
    key = ("CBRL", day.isoformat())
    rows = [] if calendar_only else [("CBRL", day, "bmo", "Q3", None, None, None, None, None)]
    monkeypatch.setattr(payloads, "screener_extras", lambda *_: {})
    fc = {**_forecast(date(2099, 9, 9), "amc"), "timing": source}
    event, = payloads.build_week_events(
        _Conn(rows), date(2099, 9, 9), day, day, {key: fc}, published={key: "amc"},
        options_available=False,
    )
    assert event["timing"] == "amc"
    assert ("em_ml_pct" in event) == eligible


@pytest.mark.parametrize("calendar_only", [False, True], ids=["database", "calendar"])
@pytest.mark.parametrize("priced", [False, True], ids=["unpriced", "priced"])
@pytest.mark.parametrize("with_ml", [False, True], ids=["no-ml", "ml"])
def test_weekly_option_fields(monkeypatch, calendar_only, priced, with_ml):
    day = date(2099, 9, 23)
    as_of = date(2099, 9, 9)
    key = ("PAIR", day.isoformat())
    rows = [] if calendar_only else [("PAIR", day, "amc", "Q3", None, None, None, None)]
    quote = {
        "estimated_spot": 100, "atm_strike": 101, "avg_iv": 0.26,
        "em_baseline_straddle": 0.05, "em_baseline_iv": 0.06, "straddle_price": 5,
        "expiry_date": day.isoformat(), "days_to_expiry": 14, "lead_time_days": 13,
    }
    monkeypatch.setattr(payloads, "compute_em_math", lambda *_: quote if priced else None)
    monkeypatch.setattr(payloads, "screener_extras", lambda *_: {})

    event, = payloads.build_week_events(
        _Conn(rows), as_of, day, day, {key: _forecast(as_of, "amc")} if with_ml else {},
        published={key: "amc"},
    )

    option_method = "options_math" if priced else None
    assert event["em_method"] == ("ml_lightgbm" if with_ml else option_method)
    assert event["em_straddle_pct"] == (0.05 if priced else None)
    assert event["em_iv_pct"] == (0.06 if priced else None)
    quote_fields = {
        "spot_price": 100, "atm_strike": 101, "atm_iv": 0.26, "em_straddle_abs": 5,
        "expiry_date": day.isoformat(), "days_to_expiry": 14, "lead_time_days": 13,
        "skew_atm": None, "term_slope": None, "confidence": "high",
    }
    assert {k: event[k] for k in quote_fields if k in event} == (quote_fields if priced else {"spot_price": None})
    assert ("realized_target_protocol" in event) == (not calendar_only)
    assert ("realized_label_source" in event) == (not calendar_only)
