"""A published calendar date must still be priced after a provider revision.

daily_score.py keys ML to the date it scored. When that date moves, requiring
ML used to drop the event, so the homepage rendered the calendar identity with
no expected move. Published identities fall through to options math (or a
realized-only row) instead of disappearing.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from frontend_data.payloads import (
    align_symbol_detail_to_published,
    apply_published_canonical,
    apply_published_symbol_dates,
    load_published_calendar_events,
    load_published_calendar_keys,
    ml_gate_drops_event,
    published_symbol_dates,
    resolve_event_timing,
    week_em_averages,
)


TODAY = date(2026, 9, 15)
ML = {("CNXC", "2026-09-24"): {"em_ml_pct": 0.0878}}


def test_published_revised_date_is_not_dropped_for_missing_ml():
    """CNXC's calendar date moved Sep 24 → 29; the forecast stayed on the 24th."""
    assert ml_gate_drops_event("CNXC", "2026-09-29", TODAY, ML, True, {("CNXC", "2026-09-29")}) is False


def test_unscored_unpublished_event_still_fails_closed():
    assert ml_gate_drops_event("ZZZZ", "2026-09-29", TODAY, ML, True, {("CNXC", "2026-09-29")}) is True


def test_matching_ml_key_is_never_dropped():
    assert ml_gate_drops_event("CNXC", "2026-09-24", TODAY, ML, True) is False


def test_past_events_do_not_require_ml():
    assert ml_gate_drops_event("KFY", "2026-09-09", TODAY, {}, True) is False


def test_require_ml_false_never_drops():
    assert ml_gate_drops_event("ZZZZ", "2026-09-29", TODAY, {}, False) is False


def test_load_published_calendar_keys_reads_identities(tmp_path: Path):
    (tmp_path / "calendar-reference.json").write_text(
        json.dumps({
            "events": [
                {"ticker": "cnxc", "earnings_date": "2026-09-29", "timing": "amc"},
                {"ticker": "HUBG", "earnings_date": "2026-09-17", "timing": "unknown"},
                {"ticker": "", "earnings_date": "2026-09-18"},
            ]
        }),
        encoding="utf-8",
    )

    assert load_published_calendar_keys(tmp_path) == {
        ("CNXC", "2026-09-29"),
        ("HUBG", "2026-09-14"),
    }


def test_load_published_calendar_keys_missing_file_is_empty(tmp_path: Path):
    assert load_published_calendar_keys(tmp_path) == set()


def test_published_symbol_dates_prefers_upcoming_print():
    events = [
        ("HUBG", date(2026, 8, 27), "unknown"),
        ("HUBG", date(2026, 9, 17), "unknown"),
        ("PRGS", date(2026, 6, 30), "unknown"),
        ("PRGS", date(2026, 9, 29), "amc"),
        ("FIZZ", date(2026, 9, 9), "bmo"),
    ]
    got = published_symbol_dates(events, TODAY)
    assert got["HUBG"] == (date(2026, 9, 17), "unknown")
    assert got["PRGS"] == (date(2026, 9, 29), "amc")
    assert got["FIZZ"] == (date(2026, 9, 9), "bmo")


def test_apply_published_symbol_dates_overwrites_stale_research():
    tickers = {"HUBG": date(2026, 8, 27), "AAPL": date(2026, 10, 1)}
    apply_published_symbol_dates(
        tickers,
        {"HUBG": (date(2026, 9, 17), "unknown")},
    )
    assert tickers["HUBG"] == date(2026, 9, 17)
    assert tickers["AAPL"] == date(2026, 10, 1)


def test_align_symbol_detail_drops_mismatched_expected_move():
    detail = {
        "next_earnings": "2026-08-27",
        "next_earnings_timing": "unknown",
        "expected_move": {"earnings_date": "2026-08-27", "straddle_pct": 0.08},
    }
    align_symbol_detail_to_published(detail, date(2026, 9, 17), "unknown")
    assert detail["next_earnings"] == "2026-09-17"
    assert detail["expected_move"] is None


@pytest.mark.parametrize(("research_timing", "published_timing"), [
    ("before_market_open", "amc"),
    ("after_market_close", "unknown"),
    ("amc", "amc"),
    (None, "amc"),
])
def test_published_session_does_not_relabel_existing_research(research_timing, published_timing):
    forecast = {"earnings_date": "2026-09-17", "straddle_pct": 0.08}
    if research_timing is not None:
        forecast["timing"] = research_timing
    detail = {"next_earnings": "2026-09-17", "expected_move": dict(forecast)}
    align_symbol_detail_to_published(detail, date(2026, 9, 17), published_timing)
    assert detail["next_earnings_timing"] == published_timing
    assert detail["expected_move"] == forecast


def test_load_published_calendar_events_skips_bad_rows(tmp_path: Path):
    (tmp_path / "calendar-reference.json").write_text(
        json.dumps({
            "events": [
                {"ticker": "HUBG", "earnings_date": "2026-09-17", "timing": "unknown"},
                {"ticker": "BAD", "earnings_date": "not-a-date"},
            ]
        }),
        encoding="utf-8",
    )
    assert load_published_calendar_events(tmp_path) == [
        ("HUBG", date(2026, 9, 14), "bmo"),
    ]


def test_week_em_averages_ignore_dates_only_published_rows():
    """Last week's published reporters have no recomputable expected move.

    The 2026-09-15 scheduled refresh crashed on KeyError: 'em_straddle_pct'
    while summarizing the Sep 7 week of 20 dates-only rows.
    """
    events = [
        {"ticker": "CASY", "earnings_date": "2026-09-08"},
        {"ticker": "KFY", "earnings_date": "2026-09-09", "em_straddle_pct": None, "em_iv_pct": None},
        {"ticker": "ADBE", "earnings_date": "2026-09-10", "em_straddle_pct": 0.10, "em_iv_pct": 0.12},
        {"ticker": "ORCL", "earnings_date": "2026-09-10", "em_straddle_pct": 0.30, "em_iv_pct": 0.18},
    ]
    assert week_em_averages(events) == (0.20, 0.15)
    assert week_em_averages(events[:2]) == (0.0, 0.0)


def test_apply_published_canonical_keeps_calendar_date_over_duckdb_revision():
    """AIR's homepage date is Sep 21; DuckDB collapse kept the Sep 22 revision."""
    canonical = {("AIR", "2026-09-22"), ("FERG", "2026-09-22")}
    published = {("AIR", "2026-09-21"), ("FERG", "2026-09-22")}
    kept, dropped = apply_published_canonical(canonical, published)
    assert ("AIR", "2026-09-21") in kept
    assert ("AIR", "2026-09-22") not in kept
    assert ("FERG", "2026-09-22") in kept
    assert dropped == [("AIR", "2026-09-22", "2026-09-21")]


def test_apply_published_canonical_injects_calendar_only_identities():
    """APOG is on the published week but missing from DuckDB's collapse window."""
    canonical = {("FERG", "2026-09-22")}
    published = {("FERG", "2026-09-22"), ("APOG", "2026-09-22")}
    kept, dropped = apply_published_canonical(canonical, published)
    assert ("APOG", "2026-09-22") in kept
    assert dropped == []


def test_resolve_event_timing_published_session_wins_over_duckdb():
    """AZO's calendar is AMC; DuckDB's BMO same-day row would fail the overlay."""
    assert resolve_event_timing("bmo", "amc") == "amc"
    assert resolve_event_timing("after_market_close", "bmo") == "bmo"


def test_resolve_event_timing_unknown_published_keeps_research_session():
    assert resolve_event_timing("bmo", "unknown") == "bmo"
    assert resolve_event_timing(None, None) == "unknown"
    assert resolve_event_timing("amc", "") == "amc"


def test_issuer_correction_applies_to_retained_calendar_reference(tmp_path: Path):
    (tmp_path / 'calendar-reference.json').write_text(json.dumps({'events': [
        {'ticker': 'HUBG', 'earnings_date': '2026-09-17', 'timing': 'unknown'},
        {'ticker': 'HUBG', 'earnings_date': '2026-09-10', 'timing': 'unknown'},
    ]}))
    assert load_published_calendar_events(tmp_path) == [('HUBG', date(2026, 9, 14), 'bmo')]


def test_alphabet_correction_discards_november_forecast_without_relabeling(tmp_path: Path):
    (tmp_path / 'calendar-reference.json').write_text(json.dumps({'events': [
        {'ticker': 'GOOG', 'earnings_date': '2026-11-04', 'timing': 'unknown'},
        {'ticker': 'GOOGL', 'earnings_date': '2026-10-28', 'timing': 'amc'},
    ]}))
    events = load_published_calendar_events(tmp_path)
    assert events == [('GOOG', date(2026, 10, 28), 'amc'), ('GOOGL', date(2026, 10, 28), 'amc')]
    detail = {
        'next_earnings': '2026-11-04',
        'expected_move': {'earnings_date': '2026-11-04', 'iv_pct': 0.063866, 'display_forecast_as_of': '2026-10-30'},
    }
    canonical = published_symbol_dates(events, date(2026, 11, 1))['GOOG']
    align_symbol_detail_to_published(detail, *canonical)
    assert detail['next_earnings'] == '2026-10-28'
    assert detail['expected_move'] is None
