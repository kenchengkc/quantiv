from __future__ import annotations

from datetime import date, timedelta

import duckdb
import pytest

from frontend_data.display_forecast import (
    DisplayPolicy,
    build_universe_historical_prior,
    resolve_display_forecast,
)


POLICY = DisplayPolicy(
    max_leg_relative_spread=1.0,
    max_straddle_relative_spread=0.75,
    max_atm_delta_distance=0.60,
    max_post_event_expiry_days=30,
    min_ticker_history_events=2,
    ticker_history_window_events=4,
    universe_prior_window_days=730,
)
AS_OF = date(2026, 9, 14)
EVENT = date(2026, 9, 23)
EXPIRY = date(2026, 10, 16)


def _conn() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect()
    conn.execute(
        """
        CREATE TABLE v_options (
            date DATE,
            act_symbol VARCHAR,
            expiration DATE,
            strike DOUBLE,
            call_put VARCHAR,
            bid DOUBLE,
            ask DOUBLE,
            delta DOUBLE
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE earnings_events (
            ticker VARCHAR,
            earnings_dt DATE,
            timing VARCHAR
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE v_ohlcv (
            date DATE,
            act_symbol VARCHAR,
            close DOUBLE
        )
        """
    )
    conn.execute("""
        CREATE VIEW v_corporate_action_coverage AS
        SELECT DISTINCT ticker AS act_symbol, DATE '2023-01-01' AS window_start,
               DATE '2028-12-31' AS window_end FROM earnings_events
    """)
    return conn


def _pair(
    conn: duckdb.DuckDBPyConnection,
    *,
    strike: float = 120,
    call_bid: float = 2.65,
    call_ask: float = 4.50,
    call_delta: float | None = 0.4504,
    put_bid: float = 5.10,
    put_ask: float = 6.80,
    put_delta: float | None = -0.5398,
    expiry: date = EXPIRY,
) -> None:
    conn.executemany(
        "INSERT INTO v_options VALUES (?, 'PAYX', ?, ?, ?, ?, ?, ?)",
        [
            (AS_OF, expiry, strike, "Call", call_bid, call_ask, call_delta),
            (AS_OF, expiry, strike, "Put", put_bid, put_ask, put_delta),
        ],
    )


def _history(
    conn: duckdb.DuckDBPyConnection,
    ticker: str,
    moves: list[float],
) -> None:
    sessions = [date(2026, 7, 16), date(2026, 4, 16), date(2026, 1, 15), date(2025, 10, 16)]
    for event, move in zip(sessions, moves, strict=False):
        pre = event
        post = event + timedelta(days=1)
        conn.execute(
            "INSERT INTO earnings_events VALUES (?, ?, 'amc')",
            [ticker, event],
        )
        conn.executemany(
            "INSERT INTO v_ohlcv VALUES (?, ?, ?)",
            [
                (pre, ticker, 100.0),
                (post, ticker, 100.0 * (1.0 + move)),
            ],
        )


def _resolve(conn: duckdb.DuckDBPyConnection, **kwargs):
    return resolve_display_forecast(
        conn,
        ticker=kwargs.pop("ticker", "PAYX"),
        earnings_date=kwargs.pop("earnings_date", EVENT),
        timing=kwargs.pop("timing", "bmo"),
        as_of_date=kwargs.pop("as_of_date", AS_OF),
        ml_forecast=kwargs.pop("ml_forecast", None),
        strict_options=kwargs.pop("strict_options", None),
        universe_prior=kwargs.pop(
            "universe_prior",
            {
                "as_of_date": EVENT.isoformat(),
                "median_abs_move": 0.055,
                "event_count": 100,
                "symbol_count": 50,
            },
        ),
        policy=POLICY,
        **kwargs,
    )


def test_ml_wins_over_strict_options_for_headline_display():
    conn = _conn()
    _pair(conn)
    result = _resolve(
        conn,
        ml_forecast={"em_ml_pct": 0.041},
        strict_options={
            "em_baseline_iv": 0.096,
            "em_baseline_straddle": 0.081,
        },
    )
    assert result.method == "ml"
    assert result.pct == 0.041
    assert result.ml_status == "available"
    assert result.options_status == "decision_eligible"
    assert result.selected_options_details is not None
    assert result.selected_options_details["estimator"] == "atm_iv"


def test_ml_display_as_of_uses_model_snapshot_date():
    conn = _conn()
    result = _resolve(
        conn,
        ml_forecast={
            "em_ml_pct": 0.041,
            "ml_snapshot_date": "2026-09-09",
        },
    )
    assert result.method == "ml"
    assert result.as_of == "2026-09-09"


def test_strict_straddle_is_used_when_iv_and_ml_are_missing():
    conn = _conn()
    result = _resolve(
        conn,
        strict_options={
            "em_baseline_straddle": 0.081,
            "expiry_date": "2026-10-16",
            "atm_strike": 120.0,
            "straddle_price": 9.72,
        },
    )
    assert result.method == "straddle_implied"
    assert result.pct == 0.081
    assert result.options_status == "decision_eligible"
    assert result.ml_status == "unavailable_inputs"


@pytest.mark.parametrize("strict_options", [None, {"em_baseline_iv": 0.20}])
def test_held_options_skip_strict_and_indicative_forecasts(strict_options):
    conn = _conn()
    _pair(conn)
    _history(conn, "PAYX", [0.03, 0.05])

    result = _resolve(conn, strict_options=strict_options, options_available=False)

    assert result.method == "historical"
    assert result.pct == pytest.approx(0.04)
    assert result.options_status == "unavailable"
    assert result.fallback_reason == "options_held"
    assert result.historical_event_count == 2
    assert result.selected_options_details is None


def test_held_options_keep_validated_ml_without_option_provenance():
    conn = _conn()
    result = _resolve(
        conn,
        ml_forecast={"em_ml_pct": 0.041, "ml_snapshot_date": "2026-09-09"},
        strict_options={"em_baseline_iv": 0.20},
        options_available=False,
    )

    assert result.method == "ml"
    assert result.pct == 0.041
    assert result.as_of == "2026-09-09"
    assert result.options_status == "unavailable"
    assert result.selected_options_details is None


def test_held_options_without_ticker_history_use_universe_prior():
    conn = _conn()
    _pair(conn)

    result = _resolve(conn, options_available=False)

    assert result.method == "historical_prior"
    assert result.pct == 0.055
    assert result.options_status == "unavailable"
    assert result.fallback_reason == "insufficient_ticker_history"


def test_payx_like_pair_becomes_indicative():
    conn = _conn()
    conn.execute("INSERT INTO v_ohlcv VALUES (?, 'PAYX', 120)", [AS_OF])
    _pair(conn)
    result = _resolve(conn)
    assert result.method == "straddle_implied"
    assert result.options_status == "indicative"
    assert result.fallback_reason == "quote_quality"
    assert result.selected_options_details is not None
    assert result.selected_options_details["call_relative_spread"] > 0.50
    assert result.selected_options_details["call_relative_spread"] < 1.0
    assert result.pct > 0


def test_indicative_straddle_requires_the_close_from_the_quote_date():
    conn = _conn()
    _pair(conn)
    conn.execute("INSERT INTO v_ohlcv VALUES (?, 'PAYX', 110), (?, 'PAYX', 120)",
                 [AS_OF - timedelta(days=3), AS_OF + timedelta(days=1)])
    assert _resolve(conn).method == "historical_prior"


def test_indicative_expected_move_uses_eod_spot_not_atm_strike():
    conn = _conn()
    conn.execute(
        "INSERT INTO v_ohlcv VALUES (?, 'PAYX', 100.0)",
        [AS_OF],
    )
    _pair(
        conn,
        strike=120.0,
        call_bid=2.0,
        call_ask=3.0,
        call_delta=0.5,
        put_bid=7.0,
        put_ask=8.0,
        put_delta=-0.5,
    )

    result = _resolve(conn)

    assert result.method == "straddle_implied"
    assert result.pct == pytest.approx(0.10)
    assert result.selected_options_details is not None
    assert result.selected_options_details["estimated_spot"] == pytest.approx(100.0)


def test_indicative_selection_advances_to_next_spanning_expiry():
    conn = _conn()
    conn.execute("INSERT INTO v_ohlcv VALUES (?, 'PAYX', 120)", [AS_OF])
    first_expiry = date(2026, 9, 25)
    second_expiry = date(2026, 10, 2)
    # Nearest expiry is structurally valid but too wide for the display policy.
    _pair(
        conn,
        expiry=first_expiry,
        call_bid=0.05,
        call_ask=2.05,
        put_bid=0.05,
        put_ask=2.05,
    )
    # The next spanning expiry is usable and should be selected instead of
    # abandoning options and falling through to historical context.
    _pair(
        conn,
        expiry=second_expiry,
        call_bid=2.0,
        call_ask=3.0,
        put_bid=2.0,
        put_ask=3.0,
        call_delta=0.5,
        put_delta=-0.5,
    )

    result = _resolve(conn)

    assert result.method == "straddle_implied"
    assert result.selected_options_details is not None
    assert result.selected_options_details["expiry_date"] == second_expiry.isoformat()


def test_ful_like_pair_rejects_190pct_leg_and_uses_history():
    conn = _conn()
    # Put midpoint 1.05, spread 2.0 => ~190.5% relative spread.
    _pair(
        conn,
        call_bid=2.65,
        call_ask=4.50,
        put_bid=0.05,
        put_ask=2.05,
    )
    _history(conn, "PAYX", [0.03, 0.05, 0.07, 0.09])
    result = _resolve(conn)
    assert result.method == "historical"
    assert result.pct == pytest.approx(0.06)
    assert result.options_status == "unavailable"
    assert result.fallback_reason == "quote_quality"
    assert result.historical_event_count == 4


def test_no_same_strike_pair_uses_history():
    conn = _conn()
    conn.executemany(
        "INSERT INTO v_options VALUES (?, 'PAYX', ?, ?, ?, ?, ?, ?)",
        [
            (AS_OF, EXPIRY, 120.0, "Call", 2.0, 3.0, 0.5),
            (AS_OF, EXPIRY, 125.0, "Put", 5.0, 6.0, -0.5),
        ],
    )
    _history(conn, "PAYX", [0.02, 0.04])
    result = _resolve(conn)
    assert result.method == "historical"
    assert result.fallback_reason == "no_same_strike_pair"


def test_one_prior_event_uses_universe_prior():
    conn = _conn()
    _history(conn, "PAYX", [0.02])
    result = _resolve(conn)
    assert result.method == "historical_prior"
    assert result.pct == 0.055
    assert result.fallback_reason == "insufficient_ticker_history"
    assert result.historical_event_count == 1


def test_ticker_history_does_not_use_events_after_forecast_cutoff():
    conn = _conn()
    known_event = date(2026, 9, 10)
    future_event = date(2026, 9, 18)
    conn.executemany(
        "INSERT INTO earnings_events VALUES ('PAYX', ?, 'amc')",
        [(known_event,), (future_event,)],
    )
    conn.executemany(
        "INSERT INTO v_ohlcv VALUES (?, 'PAYX', ?)",
        [
            (known_event, 100.0),
            (known_event + timedelta(days=1), 104.0),
            (future_event, 100.0),
            (date(2026, 9, 21), 120.0),
        ],
    )

    result = _resolve(conn)

    assert result.method == "historical_prior"
    assert result.pct == pytest.approx(0.055)
    assert result.historical_event_count == 1


def test_generated_universe_prior_uses_forecast_cutoff_not_target_date():
    conn = _conn()
    known_event = date(2026, 9, 10)
    future_event = date(2026, 9, 18)
    conn.executemany(
        "INSERT INTO earnings_events VALUES (?, ?, 'amc')",
        [
            ("KNOWN", known_event),
            ("FUTURE", future_event),
        ],
    )
    conn.executemany(
        "INSERT INTO v_ohlcv VALUES (?, ?, ?)",
        [
            (known_event, "KNOWN", 100.0),
            (known_event + timedelta(days=1), "KNOWN", 104.0),
            # These rows deliberately simulate information that exists before
            # the target earnings event but only after the forecast cutoff.
            (future_event, "FUTURE", 100.0),
            (date(2026, 9, 21), "FUTURE", 120.0),
        ],
    )

    result = _resolve(conn, universe_prior=None)

    assert result.method == "historical_prior"
    assert result.pct == pytest.approx(0.04)
    assert result.as_of == AS_OF.isoformat()


def test_crossed_quote_is_never_indicative():
    conn = _conn()
    _pair(conn, call_bid=4.50, call_ask=2.65)
    _history(conn, "PAYX", [0.02, 0.04])
    result = _resolve(conn)
    assert result.method == "historical"
    assert result.fallback_reason in {"no_same_strike_pair", "quote_quality"}


def test_amc_same_day_expiry_rejected_but_bmo_same_day_expiry_allowed():
    conn = _conn()
    conn.execute("INSERT INTO v_ohlcv VALUES (?, 'PAYX', 120)", [AS_OF])
    _pair(conn, expiry=EVENT)
    _history(conn, "PAYX", [0.02, 0.04])

    bmo = _resolve(conn, timing="bmo")
    amc = _resolve(conn, timing="amc")

    assert bmo.method == "straddle_implied"
    assert amc.method == "historical"
    assert amc.fallback_reason == "no_event_expiry"


def test_missing_deltas_fall_back_to_strike_proximity():
    conn = _conn()
    conn.execute("INSERT INTO v_ohlcv VALUES (?, 'PAYX', 120)", [AS_OF])
    _pair(conn, call_delta=None, put_delta=None)
    result = _resolve(conn)
    assert result.method == "straddle_implied"
    assert result.selected_options_details is not None
    assert result.selected_options_details["atm_delta_distance"] is None


@pytest.mark.parametrize("timing", ["unknown", "dmh", "during_market_hours"])
def test_unverified_timing_does_not_supply_ticker_or_universe_history(timing):
    conn = _conn()
    conn.executemany(
        "INSERT INTO earnings_events VALUES ('WABC', ?, ?)",
        [(date(2026, 4, 16), timing), (date(2026, 7, 16), timing)],
    )
    conn.executemany(
        "INSERT INTO v_ohlcv VALUES (?, 'WABC', ?)",
        [(date(2026, 4, 15), 100.0), (date(2026, 4, 17), 104.0),
         (date(2026, 7, 15), 100.0), (date(2026, 7, 17), 106.0)],
    )

    result = _resolve(conn, ticker="WABC")
    prior = build_universe_historical_prior(conn, cutoff=AS_OF)

    assert result.method == "historical_prior"
    assert result.pct == pytest.approx(0.055)
    assert result.historical_event_count == 0
    assert prior["median_abs_move"] is None
    assert prior["event_count"] == 0


def test_ticker_and_universe_history_use_exact_adjusted_bmo_amc_targets():
    conn = _conn()
    conn.executemany(
        "INSERT INTO earnings_events VALUES ('PAYX', ?, ?)",
        [(date(2026, 4, 16), "bmo"), (date(2026, 7, 16), "amc")],
    )
    conn.executemany(
        "INSERT INTO v_ohlcv VALUES (?, 'PAYX', ?)",
        [(date(2026, 4, 15), 100.0), (date(2026, 4, 16), 104.0),
         (date(2026, 7, 16), 100.0), (date(2026, 7, 17), 52.0)],
    )
    conn.execute("""
        CREATE TABLE v_splits AS SELECT 'PAYX' AS act_symbol,
            DATE '2026-07-17' AS ex_date, 2.0 AS to_factor, 1.0 AS for_factor
    """)
    conn.execute("""
        CREATE TABLE v_dividends AS SELECT 'PAYX' AS act_symbol,
            DATE '2026-07-17' AS ex_date, 1.0 AS amount
    """)

    result = _resolve(conn)
    prior = build_universe_historical_prior(conn, cutoff=AS_OF)

    assert result.method == "historical"
    assert result.pct == pytest.approx(0.05)
    assert result.historical_event_count == 2
    assert prior["median_abs_move"] == pytest.approx(0.05)
    assert prior["event_count"] == 2
    assert prior["symbol_count"] == 1


def test_missing_exact_reaction_close_cannot_be_replaced_by_nearest_price():
    conn = _conn()
    conn.executemany(
        "INSERT INTO earnings_events VALUES ('PAYX', ?, ?)",
        [(date(2026, 4, 16), "amc"), (date(2026, 7, 16), "bmo")],
    )
    conn.executemany(
        "INSERT INTO v_ohlcv VALUES (?, 'PAYX', ?)",
        [(date(2026, 4, 16), 100.0), (date(2026, 4, 20), 104.0),
         (date(2026, 7, 15), 100.0), (date(2026, 7, 17), 106.0)],
    )

    result = _resolve(conn)
    prior = build_universe_historical_prior(conn, cutoff=AS_OF)

    assert result.method == "historical_prior"
    assert result.historical_event_count == 0
    assert prior["event_count"] == 0


def test_uncovered_corporate_actions_do_not_supply_display_history():
    conn = _conn()
    _history(conn, "PAYX", [0.02, 0.04])
    conn.execute("""
        CREATE OR REPLACE VIEW v_corporate_action_coverage AS
        SELECT NULL::VARCHAR AS act_symbol, NULL::DATE AS window_start,
               NULL::DATE AS window_end WHERE FALSE
    """)

    result = _resolve(conn)

    assert result.method == "historical_prior"
    assert result.historical_event_count == 0
    assert build_universe_historical_prior(conn, cutoff=AS_OF)["event_count"] == 0


def test_later_inferred_timing_does_not_supply_display_history():
    conn = _conn()
    _history(conn, "PAYX", [0.02, 0.04])
    conn.execute("ALTER TABLE earnings_events ADD COLUMN timing_source VARCHAR DEFAULT 'inferred'")

    result = _resolve(conn)

    assert result.method == "historical_prior"
    assert result.historical_event_count == 0
    assert build_universe_historical_prior(conn, cutoff=AS_OF)["event_count"] == 0


def test_verified_zero_reaction_counts_in_historical_median_and_provenance():
    conn = _conn()
    _history(conn, "PAYX", [0.0, 0.04])

    result = _resolve(conn)
    prior = build_universe_historical_prior(conn, cutoff=AS_OF)

    assert result.method == "historical"
    assert result.pct == pytest.approx(0.02)
    assert result.historical_event_count == 2
    assert prior["median_abs_move"] == pytest.approx(0.02)
    assert prior["event_count"] == 2


def test_all_zero_ticker_history_keeps_count_but_uses_positive_universe_prior():
    conn = _conn()
    _history(conn, "PAYX", [0.0, 0.0])

    result = _resolve(conn)
    prior = build_universe_historical_prior(conn, cutoff=AS_OF)

    assert result.method == "historical_prior"
    assert result.pct == pytest.approx(0.055)
    assert result.historical_event_count == 2
    assert prior["median_abs_move"] == 0.0
    assert prior["event_count"] == 2


def test_history_window_selects_verified_events_before_limiting():
    conn = _conn()
    _history(conn, "PAYX", [0.03, 0.05, 0.07, 0.09])
    conn.execute("INSERT INTO earnings_events VALUES ('PAYX', DATE '2026-08-13', 'unknown')")
    conn.executemany("INSERT INTO v_ohlcv VALUES (?, 'PAYX', ?)",
                     [(date(2026, 8, 12), 100.0), (date(2026, 8, 14), 101.0)])

    result = _resolve(conn)

    assert result.method == "historical"
    assert result.pct == pytest.approx(0.06)
    assert result.historical_event_count == 4


def test_nonfinite_reaction_is_excluded_before_history_count_and_median():
    conn = _conn()
    _history(conn, "PAYX", [float("inf"), 0.06, 0.02])

    result = _resolve(conn)
    prior = build_universe_historical_prior(conn, cutoff=AS_OF)

    assert result.method == "historical"
    assert result.pct == pytest.approx(0.04)
    assert result.historical_event_count == 2
    assert prior["median_abs_move"] == pytest.approx(0.04)
    assert prior["event_count"] == 2


def test_upcoming_missing_ml_uses_iv_then_straddle_then_verified_history():
    from frontend_data.display_forecast import resolve_upcoming_display_forecast
    conn = _conn()
    _history(conn, 'PAYX', [0.03, 0.05])
    kwargs = dict(ticker='PAYX', earnings_date=EVENT, timing='bmo',
                  as_of_date=AS_OF, ml_forecast=None)
    iv = resolve_upcoming_display_forecast(conn, **kwargs, strict_options={
        'em_baseline_iv': .09, 'em_baseline_straddle': .08})
    assert (iv.pct, iv.method) == (.09, 'options_math')
    straddle = resolve_upcoming_display_forecast(conn, **kwargs,
        strict_options={'em_baseline_straddle': .08})
    assert (straddle.pct, straddle.method) == (.08, 'straddle_implied')
    history = resolve_upcoming_display_forecast(conn, **kwargs, options_available=False)
    assert history.method == 'historical'
    assert history.pct == pytest.approx(.04)
    assert history.as_of == AS_OF.isoformat()
    assert history.ml_status != 'available'


def test_upcoming_held_ml_cannot_displace_independent_iv_forecast():
    from frontend_data.display_forecast import resolve_upcoming_display_forecast
    conn = _conn()
    result = resolve_upcoming_display_forecast(conn, ticker='PAYX', earnings_date=EVENT,
        timing='bmo', as_of_date=AS_OF, ml_forecast={'em_ml_pct': .5,
        'ml_publication_status': 'held'}, strict_options={'em_baseline_iv': .09})
    assert (result.pct, result.method) == (.09, 'options_math')
    assert result.ml_status != 'available'


def test_retained_stale_options_are_not_redated_as_current(tmp_path):
    import json
    from frontend_data.forecast_artifacts import withhold_upcoming_ml
    conn = _conn()
    _history(conn, 'PAYX', [.03, .05])
    path = tmp_path / 'weekly.json'
    path.write_text(json.dumps({'events': [{
        'ticker': 'PAYX', 'earnings_date': EVENT.isoformat(), 'timing': 'bmo',
        'as_of_date': '2026-09-01', 'em_iv_pct': .9,
        'display_forecast_method': 'ml', 'em_ml_pct': .8,
    }]}))
    withhold_upcoming_ml(tmp_path, today=AS_OF, conn=conn, as_of_date=AS_OF,
                         eligible_forecast_ids=set())
    result = json.loads(path.read_text())['events'][0]
    assert result['display_forecast_method'] == 'historical'
    assert result['display_forecast_pct'] == pytest.approx(.04)
    assert result['display_forecast_as_of'] == AS_OF.isoformat()


def test_event_day_ml_hold_does_not_create_a_new_option_forecast(tmp_path):
    import json
    from frontend_data.forecast_artifacts import withhold_upcoming_ml
    conn = _conn()
    path = tmp_path / 'weekly.json'
    path.write_text(json.dumps({'events': [{
        'ticker': 'PAYX', 'earnings_date': AS_OF.isoformat(), 'timing': 'bmo',
        'as_of_date': AS_OF.isoformat(), 'em_iv_pct': .9,
        'options_status': 'decision_eligible',
        'display_forecast_method': 'ml', 'em_ml_pct': .8,
    }]}))
    withhold_upcoming_ml(tmp_path, today=AS_OF, conn=conn, as_of_date=AS_OF,
                         eligible_forecast_ids=set())
    result = json.loads(path.read_text())['events'][0]
    assert result['display_forecast_method'] == 'ml_unavailable'
    assert result['display_forecast_pct'] is None

    assert result['em_iv_pct'] is None
    assert result['options_status'] == 'unavailable'
    from tools.validate_public_contracts import _resolved_forecast_signature
    assert _resolved_forecast_signature(result) is None


def test_current_indicative_iv_beats_straddle_and_stale_retained_iv(tmp_path):
    import json
    from frontend_data.forecast_artifacts import withhold_upcoming_ml
    from tools.validate_public_contracts import _resolved_forecast_signature
    conn = _conn()
    _pair(conn)
    conn.execute('ALTER TABLE v_options ADD COLUMN iv DOUBLE DEFAULT .4')
    expected = .4 * ((EXPIRY - AS_OF).days / 365) ** .5
    result = _resolve(conn, strict_options={'em_baseline_straddle': .08})
    assert result.method == 'options_indicative'
    assert result.pct == pytest.approx(expected)
    path = tmp_path / 'weekly.json'
    path.write_text(json.dumps({'events': [{
        'ticker': 'PAYX', 'earnings_date': EVENT.isoformat(), 'timing': 'bmo',
        'as_of_date': '2026-09-01', 'em_iv_pct': .9,
        'display_forecast_method': 'ml', 'em_ml_pct': .8,
    }]}))
    withhold_upcoming_ml(tmp_path, today=AS_OF, conn=conn, as_of_date=AS_OF,
                         eligible_forecast_ids=set())
    event = json.loads(path.read_text())['events'][0]
    assert event['em_iv_pct'] is None
    assert event['display_forecast_method'] == 'options_indicative'
    assert event['display_forecast_pct'] == pytest.approx(expected)
    assert _resolved_forecast_signature(event) == ('options_indicative', event['display_forecast_pct'])
