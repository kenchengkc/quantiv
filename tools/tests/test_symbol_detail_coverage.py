from datetime import date

import duckdb
import pytest

from frontend_data.display_payloads import _symbol_history
from frontend_data.payloads import build_screener_payload, build_symbol_detail, build_week_events
from frontend_data.realized_moves import enrich_realized_moves_from_ohlcv, reaction_label_lookup


def sparse_symbol_connection():
    conn = duckdb.connect()
    conn.execute('''CREATE TABLE earnings_events (
        ticker VARCHAR, earnings_dt DATE, timing VARCHAR, fiscal_year INTEGER,
        fiscal_q VARCHAR, eps_actual DOUBLE, eps_estimate DOUBLE,
        revenue_actual DOUBLE, revenue_estimate DOUBLE, source VARCHAR)''')
    conn.execute('''INSERT INTO earnings_events VALUES
        ('HUBG', '2026-02-05', 'after_market_close', 2025, 'Q4', .4, .3, 1000, 900, 'test'),
        ('HUBG', '2026-10-28', 'unknown', 2026, 'Q3', NULL, .48, NULL, 1100, 'test')''')
    conn.execute('''CREATE TABLE v_eligible_straddles (
        ticker VARCHAR, as_of_date DATE, expiry_date DATE, dte INTEGER,
        atm_strike DOUBLE, atm_iv DOUBLE, call_iv DOUBLE, put_iv DOUBLE,
        straddle_mid DOUBLE, straddle_pct DOUBLE, call_delta DOUBLE,
        call_gamma DOUBLE, call_vega DOUBLE, call_theta DOUBLE, quote_quality_status VARCHAR,
        estimated_spot DOUBLE)''')
    conn.execute('CREATE TABLE v_ohlcv (act_symbol VARCHAR, date DATE, close DOUBLE)')
    conn.execute('''INSERT INTO v_ohlcv VALUES
        ('HUBG', '2026-02-05', 40), ('HUBG', '2026-02-06', 36),
        ('HUBG', '2026-09-21', 31.68)''')
    return conn


@pytest.mark.parametrize(("ticker", "reports", "expected"), [
    ("NKE", [("2026-10-01", 2027, "Q1", .7), ("2026-12-17", 2027, "Q2", .5)],
     [("2026-12-17", "Q2 27"), ("2026-10-01", "Q1 27")]),
    ("CALM", [("2026-07-22", 2026, "Q4", .7), ("2026-09-30", 2027, "Q1", None)],
     [("2026-09-30", "Q1 27"), ("2026-07-22", "Q4 26")]),
    ("AAPL", [("2026-04-30", 2026, "Q2", .7), ("2026-07-30", 2026, "Q2", .5)],
     [("2026-07-30", "Q3 26"), ("2026-04-30", "Q2 26")]),
    ("NKE", [("2026-10-01", 2027, "Q1", .7), ("2026-10-07", 2027, "Q1", None)],
     [("2026-10-01", "Q1 27")]),
    ("MSFT", [("2026-10-27", None, None, None), ("2026-10-28", None, None, None)],
     [("2026-10-28", "Q1 27")]),
    ("MSFT", [("2026-01-28", 2026, "Q1", .7), ("2026-04-29", 2026, "Q2", .5)],
     [("2026-04-29", "Q3 26"), ("2026-01-28", "Q2 26")]),
])
def test_history_preserves_distinct_reports_and_collapses_revisions(ticker, reports, expected):
    cutoff = date(2026, 12, 18)
    with sparse_symbol_connection() as conn:
        conn.executemany("""INSERT INTO earnings_events
            (ticker, earnings_dt, fiscal_year, fiscal_q, eps_actual, timing, source)
            VALUES (?, ?, ?, ?, ?, 'amc', 'finnhub')""", [(ticker, *row) for row in reports])
        detail = build_symbol_detail(conn, ticker, cutoff, None)
        fallback = _symbol_history(conn, ticker, as_of_date=cutoff)
    for history in (detail["earnings_history"], fallback):
        assert [(row["date"], row["q"]) for row in history] == expected
        for row in history:
            assert row["q"] == f'{row["fiscal_q"]} {row["fiscal_year"] % 100:02d}'


def test_latest_revision_wins_over_an_older_vendor_estimate():
    with sparse_symbol_connection() as conn:
        conn.execute("""INSERT INTO earnings_events (ticker, earnings_dt, source) VALUES
            ('ULTA', '2026-11-19', 'finnhub_calendar'), ('ULTA', '2026-12-03', 'reconciled')""")
        history = _symbol_history(conn, "ULTA", as_of_date=date(2026, 12, 18))
    assert [row["date"] for row in history] == ["2026-12-03"]


def test_missing_options_does_not_erase_independent_history_and_fundamentals():
    with sparse_symbol_connection() as conn:
        detail = build_symbol_detail(conn, 'HUBG', date(2026, 9, 21), None)
    assert detail is not None
    assert detail['spot_price'] == 31.68
    assert detail['straddle_features'] == []
    assert detail['expected_move'] is None
    past = next(row for row in detail['earnings_history'] if row['date'] == '2026-02-05')
    assert past['actual'] == pytest.approx(-.1)
    assert past['eps_actual'] == .4
    assert past['eps_surprise_pct'] == pytest.approx(1 / 3, abs=1e-6)
    assert past['implied'] is None


def test_snapshot_day_history_pairs_the_realized_move_with_pre_report_options():
    day = date(2026, 2, 5)
    with sparse_symbol_connection() as conn:
        conn.execute("UPDATE earnings_events SET timing='bmo' WHERE earnings_dt = ?", [day])
        conn.execute("INSERT INTO v_ohlcv VALUES ('HUBG', '2026-02-04', 32)")
        conn.execute("""INSERT INTO v_eligible_straddles
            (ticker, as_of_date, expiry_date, dte, atm_strike, straddle_mid, straddle_pct)
            VALUES ('HUBG', '2026-02-04', '2026-02-05', 1, 32, 2.56, .08)""")
        detail = build_symbol_detail(conn, "HUBG", day, None)
    row = next(row for row in detail["earnings_history"] if row["date"] == day.isoformat())
    assert row["actual"] == pytest.approx(.25)
    assert row["implied"] == pytest.approx(.08)
    assert row["implied_as_of"] == "2026-02-04"


def test_valid_event_forecast_survives_missing_current_options():
    with sparse_symbol_connection() as conn:
        detail = build_symbol_detail(conn, 'HUBG', date(2026, 9, 21), date(2026, 10, 28), {
            ('HUBG', '2026-10-28'): {'em_ml_pct': .07, 'horizon_days': 21, 'as_of': '2026-09-21'},
        })
    assert detail is not None
    assert detail['expected_move']['earnings_date'] == '2026-10-28'
    assert detail['expected_move']['em_ml_pct'] == .07
    assert detail['expected_move'].get('atm_iv') is None
    assert detail['straddle_features'] == []


@pytest.mark.parametrize("calendar_only", [False, True])
def test_screener_keeps_the_last_known_close_without_options(calendar_only):
    monday = date(2026, 10, 26)
    day = date(2026, 10, 28)
    cutoff = date(2026, 9, 22)
    key = ("HUBG", day.isoformat())
    with sparse_symbol_connection() as conn:
        if calendar_only:
            conn.execute("DELETE FROM earnings_events WHERE earnings_dt = ?", [day])
        conn.execute("INSERT INTO v_ohlcv VALUES ('HUBG', '2026-09-22', 0), ('HUBG', '2026-09-23', 99)")
        events = build_week_events(conn, cutoff, monday, day, {key: {"timing": "bmo", "em_ml_pct": .07}},
                                   published={key: "bmo"}, options_available=False)
        row, = build_screener_payload(cutoff, monday, {monday: {"events": events}})["events"]
        assert row["spot_price"] == 31.68
        assert row["spot_price_as_of"] == "2026-09-21"
        assert row["spot_price_source"] == "eod_close"
        assert row["em_ml_pct"] == .07
        assert row["em_straddle_pct"] is None
        assert "atm_strike" not in row


def test_screener_never_fills_a_reported_event_with_a_post_report_price():
    day = date(2026, 2, 5)
    with sparse_symbol_connection() as conn:
        conn.execute("INSERT INTO v_ohlcv VALUES ('HUBG', '2026-02-04', 32)")
        event, = build_week_events(conn, date(2026, 2, 11), day, day, {},
                                   published={("HUBG", day.isoformat()): "amc"})
        assert event["spot_price"] == 32


@pytest.mark.parametrize("forecast_timing", ["bmo", "amc"])
def test_published_session_controls_forecast_and_realized_window(forecast_timing):
    day = date(2026, 2, 5)
    key = ("HUBG", day.isoformat())
    forecasts = {key: {"timing": forecast_timing, "em_ml_pct": .07}}
    with sparse_symbol_connection() as conn:
        conn.execute("ALTER TABLE earnings_events ADD COLUMN timing_source VARCHAR DEFAULT 'reported'")
        conn.execute("INSERT INTO v_ohlcv VALUES ('HUBG', '2026-02-04', 32)")
        events = build_week_events(conn, date(2026, 2, 11), day, day, forecasts, published={key: "bmo"})
        event, = events
        assert event["timing"] == "bmo"
        assert event.get("em_ml_pct") == (.07 if forecast_timing == "bmo" else None)
        assert event["realized_move_pct"] == pytest.approx(.25)
        enrich_realized_moves_from_ohlcv(conn, events, {key: "bmo"})
        assert event["realized_move_pct"] == pytest.approx(.25)
        assert event["realized_pre_price_date"] == "2026-02-04"
        assert event["realized_post_price_date"] == "2026-02-05"
        detail = build_symbol_detail(conn, "HUBG", date(2026, 2, 11), day, forecasts, published_timing="bmo")
        row = next(row for row in detail["earnings_history"] if row["date"] == day.isoformat())
        assert row["timing"] == "bmo"
        assert row["actual"] == pytest.approx(.25)


def test_inferred_duplicate_cannot_replace_reported_session_or_drop_other_labels():
    day = date(2026, 2, 5)
    with sparse_symbol_connection() as conn:
        conn.execute("ALTER TABLE earnings_events ADD COLUMN timing_source VARCHAR DEFAULT 'reported'")
        conn.execute("""INSERT INTO earnings_events (ticker, earnings_dt, timing, timing_source) VALUES
            ('HUBG', '2026-02-05', 'bmo', 'inferred'), ('OTHER', '2026-02-05', 'amc', 'reported')""")
        conn.execute("""INSERT INTO v_ohlcv VALUES ('HUBG', '2026-02-04', 32),
            ('OTHER', '2026-02-05', 20), ('OTHER', '2026-02-06', 21)""")
        events = [("HUBG", day, "bmo"), ("HUBG", day, "amc"), ("OTHER", day, "amc")]
        labels = reaction_label_lookup(conn, events, as_of_date=date(2026, 2, 11))
        assert labels["HUBG", day].signed_realized_move_pct == pytest.approx(-.1)
        assert labels["OTHER", day].signed_realized_move_pct == pytest.approx(.05)


def test_corrected_symbol_prices_fresh_options_for_new_session_and_skips_old_ml(monkeypatch):
    from frontend_data import payloads

    calls = []
    def options(_conn, _ticker, _as_of, _event_date, timing):
        calls.append(timing)
        return {"expiry_date": "2026-10-30", "days_to_expiry": 3, "lead_time_days": 1,
                "atm_strike": 100, "avg_iv": .3, "straddle_price": 6,
                "em_baseline_straddle": .06, "em_baseline_iv": .05}

    monkeypatch.setattr(payloads, "compute_em_math", options)
    with sparse_symbol_connection() as conn:
        conn.execute("UPDATE earnings_events SET timing='bmo' WHERE earnings_dt='2026-10-28'")
        detail = build_symbol_detail(conn, "HUBG", date(2026, 10, 27), date(2026, 10, 28), {
            ("HUBG", "2026-10-28"): {"timing": "bmo", "em_ml_pct": .42}
        }, published_timing="amc")
    assert calls == ["amc"]
    expected = detail["expected_move"]
    assert expected["timing"] == "amc"
    assert expected["iv_pct"] == .05
    assert "em_ml_pct" not in expected
