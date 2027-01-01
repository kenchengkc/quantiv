"""Regression tests for conservative earnings-calendar reconciliation."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from reconcile_earnings_calendar import (
    _clean_text,
    alpha_article_mentions_symbol,
    choose_canonical_event,
    extract_earnings_announcement,
    extract_fiscal_identity,
    finnhub_article_mentions_company,
    headline_mentions_company,
    is_direct_earnings_announcement_title,
    reconcile_calendar,
    _candidate_symbols,
)


def _vote(provider: str, event_date: str, timing: str = "unknown") -> dict[str, str]:
    return {"provider": provider, "date": event_date, "timing": timing}


def _announcement(
    provider: str,
    event_date: str,
    timing: str = "unknown",
    *,
    official: bool = False,
    direct: bool = True,
    published_on: str = "2026-09-18",
) -> dict[str, object]:
    return {
        "provider": provider,
        "date": event_date,
        "timing": timing,
        "official": official,
        "direct": direct,
        "published_on": published_on,
    }


def test_direct_announcement_overrides_conflicting_vendor_dates() -> None:
    current = _vote("dolthub", "2026-09-22")
    baseline = _vote("baseline", "2026-09-21", "amc")
    votes = [
        current,
        _vote("finnhub_calendar", "2026-09-21", "amc"),
        _vote("alphavantage_calendar", "2026-09-22"),
    ]
    announcements = [
        _announcement(
            "finnhub_company_news",
            "2026-09-29",
            "amc",
            direct=True,
        )
    ]

    decision = choose_canonical_event(
        current=current,
        baseline=baseline,
        structured_votes=votes,
        announcements=announcements,
    )

    assert decision["date"] == "2026-09-29"
    assert decision["timing"] == "amc"
    assert decision["reason"] == "direct_announcement"
    assert decision["confidence"] == "confirmed"


def test_single_vendor_revision_cannot_replace_sticky_baseline() -> None:
    current = _vote("dolthub", "2026-10-01", "amc")
    baseline = _vote("baseline", "2026-10-01", "amc")
    votes = [
        current,
        _vote("finnhub_calendar", "2026-09-28", "amc"),
    ]

    decision = choose_canonical_event(
        current=current,
        baseline=baseline,
        structured_votes=votes,
        announcements=[],
    )

    assert decision["date"] == "2026-10-01"
    assert decision["reason"] == "baseline_sticky"


def test_two_independent_structured_sources_can_move_date() -> None:
    current = _vote("dolthub", "2026-09-29")
    baseline = _vote("baseline", "2026-09-29")
    votes = [
        current,
        _vote("finnhub_calendar", "2026-09-30"),
        _vote("alphavantage_calendar", "2026-09-30"),
    ]

    decision = choose_canonical_event(
        current=current,
        baseline=baseline,
        structured_votes=votes,
        announcements=[],
    )

    assert decision["date"] == "2026-09-30"
    assert decision["reason"] == "structured_consensus"
    assert decision["confidence"] == "corroborated"


def test_dolthub_plus_one_vendor_is_not_independent_corroboration() -> None:
    current = _vote("dolthub_calendar", "2026-09-30")
    baseline = _vote("baseline", "2026-09-29")
    votes = [
        current,
        _vote("finnhub_calendar", "2026-09-30"),
    ]

    decision = choose_canonical_event(
        current=current,
        baseline=baseline,
        structured_votes=votes,
        announcements=[],
    )

    assert decision["date"] == "2026-09-29"
    assert decision["reason"] == "baseline_sticky"


def test_external_calendar_consensus_never_establishes_session() -> None:
    current = _vote("dolthub_calendar", "2026-09-29", "bmo")
    baseline = _vote("baseline", "2026-09-29", "bmo")
    votes = [
        current,
        _vote("finnhub_calendar", "2026-09-30", "amc"),
        _vote("fmp_calendar", "2026-09-30", "amc"),
    ]

    decision = choose_canonical_event(
        current=current,
        baseline=baseline,
        structured_votes=votes,
        announcements=[],
    )

    assert decision["date"] == "2026-09-30"
    assert decision["reason"] == "structured_consensus"
    assert decision["timing"] == "unknown"


def test_unconfirmed_calendar_sessions_are_not_published() -> None:
    current = _vote("dolthub", "2026-10-01", "bmo")
    baseline = _vote("baseline", "2026-10-01", "amc")
    votes = [
        current,
        _vote("alphavantage_calendar", "2026-10-01", "unknown"),
        _vote("finnhub_calendar", "2026-10-01", "amc"),
    ]

    decision = choose_canonical_event(
        current=current,
        baseline=baseline,
        structured_votes=votes,
        announcements=[],
    )

    assert decision["date"] == "2026-10-01"
    assert decision["timing"] == "unknown"


def test_two_sources_must_agree_before_session_changes_with_new_date() -> None:
    current = _vote("dolthub", "2026-09-29", "bmo")
    baseline = _vote("baseline", "2026-09-29", "bmo")
    votes = [
        current,
        _vote("finnhub_calendar", "2026-09-30", "amc"),
        _vote("alphavantage_calendar", "2026-09-30", "unknown"),
    ]

    decision = choose_canonical_event(
        current=current,
        baseline=baseline,
        structured_votes=votes,
        announcements=[],
    )

    assert decision["date"] == "2026-09-30"
    assert decision["timing"] == "unknown"


def test_same_day_copies_of_the_original_yield_to_an_explicit_reschedule() -> None:
    original = _announcement("issuer", "2026-11-05", official=True, published_on="2026-11-04")
    revision = {**_announcement("wire", "2026-11-16", "amc", published_on="2026-11-04"),
                "supersedes_date": "2026-11-05"}
    decision = choose_canonical_event(
        current=None, baseline=None, structured_votes=[],
        announcements=[original, {**original, "provider": "news"}, revision],
    )
    assert (decision["date"], decision["timing"]) == ("2026-11-16", "amc")


@pytest.mark.parametrize("other_old,other_new", [
    ("2026-11-05", "2026-11-17"),  # Two replacements for the original date.
    ("2026-11-16", "2026-11-05"),  # Reversal, without intraday timestamps.
])
def test_same_day_conflicting_explicit_revisions_abstain_even_with_duplicates(other_old, other_new):
    revision = {**_announcement("wire", "2026-11-16", published_on="2026-11-04"),
                "supersedes_date": "2026-11-05"}
    other = {**revision, "provider": "issuer", "date": other_new,
             "supersedes_date": other_old, "official": True}
    decision = choose_canonical_event(
        current=None, baseline=None, structured_votes=[],
        announcements=[revision, {**revision, "provider": "news"}, other],
    )
    assert decision["date"] is None


def test_official_press_release_wins_over_direct_news_if_they_conflict() -> None:
    decision = choose_canonical_event(
        current=_vote("dolthub", "2026-09-29"),
        baseline=_vote("baseline", "2026-09-29"),
        structured_votes=[],
        announcements=[
            _announcement(
                "finnhub_company_news",
                "2026-09-30",
                direct=True,
                published_on="2026-09-10",
            ),
            _announcement(
                "twelvedata_press_release",
                "2026-10-01",
                "bmo",
                official=True,
                published_on="2026-09-12",
            ),
        ],
    )

    assert decision["date"] == "2026-10-01"
    assert decision["timing"] == "bmo"
    assert decision["reason"] == "official_announcement"


def test_generic_earnings_news_is_not_direct_announcement_evidence() -> None:
    assert is_direct_earnings_announcement_title(
        "AAR to announce first quarter fiscal year 2027 results on September 29, 2026"
    )
    assert is_direct_earnings_announcement_title(
        "NIKE, Inc. Announces First Quarter Fiscal 2027 Earnings and Conference Call"
    )
    assert not is_direct_earnings_announcement_title(
        "Zscaler (ZS) Q4 Earnings and Revenues Top Estimates"
    )
    assert not is_direct_earnings_announcement_title(
        "Nike Suffers a Larger Drop Than the General Market: Key Insights"
    )
    assert not is_direct_earnings_announcement_title(
        "Company Announces Results of Tender Offer on September 29"
    )


def test_extracts_date_and_session_from_forward_announcement() -> None:
    text = (
        "NIKE, Inc. Announces First Quarter Fiscal 2027 Earnings and Conference Call. "
        "NIKE will report results on October 1, 2026 following the close of regular "
        "stock market trading."
    )
    assert extract_earnings_announcement(
        text,
        published_on=date(2026, 9, 10),
    ) == {"date": "2026-10-01", "timing": "amc"}


def test_extractor_rejects_past_results_article() -> None:
    text = "Nike reported fiscal first-quarter results on September 15, 2026."
    assert (
        extract_earnings_announcement(
            text,
            published_on=date(2026, 9, 18),
        )
        is None
    )



def test_prior_quarter_announcement_cannot_override_current_event() -> None:
    decision = choose_canonical_event(
        current=_vote("dolthub", "2026-09-24", "bmo"),
        baseline=_vote("baseline", "2026-09-24", "bmo"),
        structured_votes=[],
        announcements=[
            _announcement(
                "finnhub_company_news",
                "2026-07-30",
                "bmo",
                direct=True,
                published_on="2026-07-14",
            )
        ],
        as_of=date(2026, 9, 19),
    )

    assert decision["date"] == "2026-09-24"
    assert decision["reason"] == "baseline_sticky"


def test_alpha_news_requires_target_ticker_relevance() -> None:
    assert alpha_article_mentions_symbol(
        {
            "ticker_sentiment": [
                {"ticker": "JEF", "relevance_score": "0.91"},
                {"ticker": "SPY", "relevance_score": "0.10"},
            ]
        },
        "JEF",
    )
    assert not alpha_article_mentions_symbol(
        {
            "ticker_sentiment": [
                {"ticker": "ZS", "relevance_score": "0.98"},
                {"ticker": "ACN", "relevance_score": "0.02"},
            ]
        },
        "ACN",
        min_relevance=0.1,
    )



def test_announcement_candidates_are_frontend_bounded_and_nearest_first() -> None:
    current = pd.DataFrame(
        [
            {"act_symbol": "AAA", "date": date(2026, 9, 20)},
            {"act_symbol": "BBB", "date": date(2026, 9, 21)},
            {"act_symbol": "CCC", "date": date(2026, 9, 25)},
        ]
    )
    baseline = pd.DataFrame(columns=["act_symbol", "date"])
    provider_votes = [
        {"provider": "finnhub_calendar", "symbol": "DDD", "date": "2026-09-19", "timing": "unknown"}
    ]

    symbols = _candidate_symbols(
        current,
        baseline,
        provider_votes,
        start=date(2026, 9, 19),
        end=date(2026, 10, 10),
        allowed_symbols={"AAA", "CCC", "DDD"},
        max_symbols=2,
    )

    assert symbols == ["DDD", "AAA"]


def test_announcement_candidates_prioritize_risk_and_skip_stable_confirmed_rows() -> None:
    current = pd.DataFrame(
        [
            {"act_symbol": "AAA", "date": date(2026, 9, 20)},
            {"act_symbol": "BBB", "date": date(2026, 9, 21)},
            {"act_symbol": "CCC", "date": date(2026, 9, 22)},
        ]
    )
    baseline = current.copy()
    provider_votes = [
        {
            "provider": "finnhub_calendar",
            "symbol": "DDD",
            "date": "2026-09-23",
            "timing": "unknown",
        }
    ]
    decisions = {
        "AAA": {
            "date": "2026-09-20",
            "timing": "amc",
            "reason": "baseline_confirmed",
            "structured_votes": [
                {
                    "provider": "finnhub_calendar",
                    "date": "2026-09-20",
                    "timing": "unknown",
                }
            ],
        },
        "BBB": {
            "date": "2026-09-21",
            "timing": "amc",
            "reason": "baseline_confirmed",
            "structured_votes": [
                {
                    "provider": "alphavantage_calendar",
                    "date": "2026-09-22",
                    "timing": "unknown",
                }
            ],
        },
        "CCC": {
            "date": "2026-09-22",
            "timing": "unknown",
            "reason": "baseline_sticky",
            "structured_votes": [],
        },
        "DDD": {
            "date": None,
            "timing": "unknown",
            "reason": "uncorroborated_new_event",
            "structured_votes": [
                {
                    "provider": "finnhub_calendar",
                    "date": "2026-09-23",
                    "timing": "unknown",
                }
            ],
        },
    }

    symbols = _candidate_symbols(
        current,
        baseline,
        provider_votes,
        start=date(2026, 9, 19),
        end=date(2026, 10, 10),
        allowed_symbols={"AAA", "BBB", "CCC", "DDD"},
        max_symbols=2,
        preliminary_decisions=decisions,
    )

    assert symbols == ["DDD", "BBB"]



def test_confirmed_baseline_survives_later_structured_vendor_consensus() -> None:
    baseline = {
        "provider": "baseline",
        "date": "2026-10-01",
        "timing": "amc",
        "confidence": "confirmed",
    }
    decision = choose_canonical_event(
        current=_vote("dolthub", "2026-10-01", "amc"),
        baseline=baseline,
        structured_votes=[
            _vote("finnhub_calendar", "2026-09-28", "amc"),
            _vote("alphavantage_calendar", "2026-09-28"),
        ],
        announcements=[],
        as_of=date(2026, 9, 19),
    )

    assert decision["date"] == "2026-10-01"
    assert decision["timing"] == "amc"
    assert decision["reason"] == "baseline_confirmed"
    assert decision["confidence"] == "confirmed"


def test_reconcile_does_not_create_event_outside_allowed_frontend_universe() -> None:
    current = pd.DataFrame(
        [
            {
                "act_symbol": "AAA",
                "date": date(2026, 9, 25),
                "timing": "unknown",
                "fiscal_year": 2026,
                "fiscal_q": "Q3",
                "eps_actual": None,
                "eps_estimate": None,
                "revenue_actual": None,
                "revenue_estimate": None,
                "source": "dolthub",
            }
        ]
    )
    baseline = current.copy()
    votes = [
        {
            "provider": "finnhub_calendar",
            "symbol": "ZZZ",
            "date": "2026-09-30",
            "timing": "amc",
        },
        {
            "provider": "alphavantage_calendar",
            "symbol": "ZZZ",
            "date": "2026-09-30",
            "timing": "unknown",
        },
    ]

    reconciled, report = reconcile_calendar(
        current,
        baseline,
        start=date(2026, 9, 19),
        end=date(2026, 11, 18),
        structured_votes=votes,
        announcements_by_symbol={},
        allowed_symbols={"AAA"},
    )

    assert "ZZZ" not in set(reconciled["act_symbol"])
    assert "ZZZ" not in report["decisions"]



def test_large_direct_announcement_move_replaces_old_anchor_without_duplicate() -> None:
    current = pd.DataFrame(
        [
            {
                "act_symbol": "FERG",
                "date": date(2026, 9, 22),
                "timing": "unknown",
                "fiscal_year": 2026,
                "fiscal_q": "Q3",
                "eps_actual": None,
                "eps_estimate": 2.0,
                "revenue_actual": None,
                "revenue_estimate": None,
                "source": "dolthub",
            }
        ]
    )
    baseline = current.copy()
    announcements = {
        "FERG": [
            _announcement(
                "finnhub_company_news",
                "2026-11-09",
                "bmo",
                direct=True,
                published_on="2026-09-18",
            )
        ]
    }

    reconciled, _ = reconcile_calendar(
        current,
        baseline,
        start=date(2026, 9, 19),
        end=date(2026, 11, 18),
        structured_votes=[],
        announcements_by_symbol=announcements,
        allowed_symbols={"FERG"},
    )

    rows = reconciled[reconciled["act_symbol"].eq("FERG")]
    assert rows["date"].tolist() == [date(2026, 11, 9)]
    assert rows["timing"].tolist() == ["bmo"]



def test_extracts_fiscal_identity_from_direct_announcement_title() -> None:
    assert extract_fiscal_identity(
        "McCormick & Company to Report 2026 Third Quarter Financial Results on October 1, 2026"
    ) == {"fiscal_year": 2026, "fiscal_q": "Q3"}
    assert extract_fiscal_identity(
        "AAR to announce first quarter fiscal year 2027 results on September 29, 2026"
    ) == {"fiscal_year": 2027, "fiscal_q": "Q1"}


def test_new_announcement_event_uses_announced_fiscal_identity_not_report_month() -> None:
    current = pd.DataFrame(columns=[
        "act_symbol", "date", "timing", "fiscal_year", "fiscal_q",
        "eps_actual", "eps_estimate", "revenue_actual", "revenue_estimate", "source",
    ])
    baseline = current.copy()
    announcements = {
        "MKC": [
            {
                "provider": "finnhub_company_news",
                "date": "2026-10-01",
                "timing": "bmo",
                "official": False,
                "direct": True,
                "published_on": "2026-09-16",
                "fiscal_year": 2026,
                "fiscal_q": "Q3",
            }
        ]
    }

    reconciled, _ = reconcile_calendar(
        current,
        baseline,
        start=date(2026, 9, 19),
        end=date(2026, 11, 18),
        structured_votes=[],
        announcements_by_symbol=announcements,
        allowed_symbols={"MKC"},
    )

    row = reconciled[reconciled["act_symbol"].eq("MKC")].iloc[0]
    assert row["date"] == date(2026, 10, 1)
    assert row["fiscal_year"] == 2026
    assert row["fiscal_q"] == "Q3"


def test_projected_or_estimated_headlines_are_not_direct_announcements() -> None:
    assert not is_direct_earnings_announcement_title(
        "AAR (AIR) Projected to Release Quarterly Earnings on Tuesday"
    )
    assert not is_direct_earnings_announcement_title(
        "Example Corp Expected to Report Third Quarter Earnings Next Week"
    )


def test_finnhub_news_must_identify_target_company_not_only_related_peer() -> None:
    peer_article = {
        "headline": "IDEX Gears Up to Report Q2 Earnings: What's in the Cards?",
        "related": "FERG",
    }
    assert not finnhub_article_mentions_company(
        peer_article,
        "FERG",
        "Ferguson Enterprises",
    )

    company_article = {
        "headline": "Ferguson Enterprises to Report Third Quarter Results",
        "related": "FERG",
    }
    assert finnhub_article_mentions_company(
        company_article,
        "FERG",
        "Ferguson Enterprises",
    )

    ticker_article = {
        "headline": "Datadog (DDOG) to Report Third Quarter Earnings",
        "related": "DDOG",
    }
    assert finnhub_article_mentions_company(
        ticker_article,
        "DDOG",
        "Datadog",
    )



def test_forward_earnings_date_beats_press_release_dateline() -> None:
    text = (
        "MINNEAPOLIS, September 15, 2026 — Apogee Enterprises today announced "
        "the company will report its fiscal 2027 second quarter results on "
        "Tuesday, October 6, 2026, before the market opens."
    )
    assert extract_earnings_announcement(
        text,
        published_on=date(2026, 9, 15),
    ) == {"date": "2026-10-06", "timing": "bmo"}


def test_morning_release_language_maps_to_bmo() -> None:
    text = (
        "Conagra Brands will release its fiscal 2027 first quarter results on "
        "Wednesday, September 30, 2026. A press release and supplemental "
        "materials will be issued that morning prior to a live question-and-answer "
        "session at 9:30 a.m. ET."
    )
    assert extract_earnings_announcement(
        text,
        published_on=date(2026, 8, 31),
    ) == {"date": "2026-09-30", "timing": "bmo"}



def test_all_announcement_transports_require_target_company_in_headline() -> None:
    assert headline_mentions_company(
        "NIKE, Inc. Announces First Quarter Fiscal 2027 Earnings",
        "NKE",
        "Nike",
    )
    assert headline_mentions_company(
        "Datadog (DDOG) to Report Third Quarter Earnings",
        "DDOG",
        "Datadog",
    )
    assert not headline_mentions_company(
        "IDEX Gears Up to Report Q2 Earnings",
        "FERG",
        "Ferguson Enterprises",
    )


def test_clean_text_removes_malformed_script_and_style_closing_tags() -> None:
    raw = (
        "Before"
        "<script>window.secret = 'remove';</script\t\n junk>"
        "Middle"
        "<style>.hidden { display: none; }</style extra>"
        "After"
    )

    assert _clean_text(raw) == "Before Middle After"


def test_conference_call_time_alone_does_not_set_release_session() -> None:
    text = (
        "Example Corp will report third quarter results on October 2, 2026. "
        "The company will host a conference call at 8:00 a.m. ET."
    )

    assert extract_earnings_announcement(
        text,
        published_on=date(2026, 9, 20),
    ) == {"date": "2026-10-02", "timing": "unknown"}


def test_results_explicitly_issued_before_morning_call_map_to_bmo() -> None:
    text = (
        "Example Corp will report third quarter results on October 2, 2026. "
        "Financial results will be issued before the conference call at 8:00 a.m. ET."
    )

    assert extract_earnings_announcement(
        text,
        published_on=date(2026, 9, 20),
    ) == {"date": "2026-10-02", "timing": "bmo"}



def test_confirmed_event_with_unknown_session_stays_in_announcement_lookup_budget() -> None:
    current = pd.DataFrame(
        [
            {"act_symbol": "AAA", "date": date(2026, 9, 20)},
            {"act_symbol": "BBB", "date": date(2026, 9, 21)},
        ]
    )
    baseline = current.copy()
    decisions = {
        "AAA": {
            "date": "2026-09-20",
            "timing": "amc",
            "reason": "baseline_confirmed",
            "structured_votes": [],
        },
        "BBB": {
            "date": "2026-09-21",
            "timing": "unknown",
            "reason": "baseline_confirmed",
            "structured_votes": [],
        },
    }

    symbols = _candidate_symbols(
        current,
        baseline,
        [],
        start=date(2026, 9, 19),
        end=date(2026, 10, 10),
        allowed_symbols={"AAA", "BBB"},
        preliminary_decisions=decisions,
    )

    assert symbols == ["BBB"]


@pytest.mark.parametrize("month", ["Oct", "Oct.", "October"])
def test_abbreviated_event_date_beats_release_dateline(month: str) -> None:
    text = (
        "September 29, 2026. Example Company announces its earnings schedule. "
        f"Results will be released {month} 27 before the New York Stock Exchange opens. "
        "An investor conference call follows at 8:30 a.m. ET."
    )
    assert extract_earnings_announcement(text, published_on=date(2026, 9, 29)) == {
        "date": "2026-10-27", "timing": "bmo",
    }


@pytest.mark.parametrize("clock", ["1:01 p.m. Pacific Time", "1:01 p.m. PT", "3:01 p.m. Central Time", "4:01 p.m. ET"])
def test_explicit_release_clock_converts_to_eastern_before_classifying(clock: str) -> None:
    text = (
        "Example Company will post financial results on October 20, 2026, "
        f"at {clock}. A conference call will follow at 5:00 p.m. ET."
    )
    assert extract_earnings_announcement(text, published_on=date(2026, 9, 14)) == {
        "date": "2026-10-20", "timing": "amc",
    }


def test_pacific_morning_release_during_eastern_session_is_not_bmo() -> None:
    assert extract_earnings_announcement(
        "Example Company will release earnings October 20, 2026 at 8:00 a.m. Pacific Time.",
        published_on=date(2026, 9, 14),
    ) == {"date": "2026-10-20", "timing": "unknown", "timing_conflict": True}


@pytest.mark.parametrize("text", [
    "Example Company will release earnings on October 20, 2026. "
    "The results will be discussed at 8:00 a.m. ET during a conference call.",
    "Example Company will report earnings on October 20, 2026. "
    "Management will discuss the earnings release at 8:00 a.m. ET during a conference call.",
    "Example Company will release earnings on October 20, 2026 and discuss the results "
    "at 8:00 a.m. ET during a conference call.",
])
def test_results_discussion_clock_is_not_an_earnings_release_clock(text: str) -> None:
    assert extract_earnings_announcement(
        text,
        published_on=date(2026, 9, 14),
    ) == {"date": "2026-10-20", "timing": "unknown"}


@pytest.mark.parametrize("day, clock", [
    ("October 20, 2026", "8:30 a.m. Eastern Standard Time"),
    ("December 20, 2026", "4:30 p.m. Eastern Daylight Time"),
])
def test_explicit_standard_or_daylight_zone_is_not_seasonal(day: str, clock: str) -> None:
    assert extract_earnings_announcement(
        f"Example Company will release earnings on {day} at {clock}.",
        published_on=date(2026, 9, 14),
    )["timing"] == "unknown"


def test_announced_date_with_unknown_session_is_still_looked_up() -> None:
    current = pd.DataFrame([{"act_symbol": "AAA", "date": date(2026, 10, 20)}])
    assert _candidate_symbols(
        current, current, [], start=date(2026, 10, 16), end=date(2026, 11, 6),
        preliminary_decisions={"AAA": {"date": "2026-10-20", "timing": "unknown",
                                      "reason": "direct_announcement"}},
    ) == ["AAA"]


def test_expanded_news_recovery_keeps_press_release_requests_bounded(monkeypatch) -> None:
    import reconcile_earnings_calendar as module
    transports = {"finnhub": [], "twelvedata": [], "alphavantage": []}
    for provider in transports:
        def fetch(symbol, *, _provider=provider, **kwargs):
            transports[_provider].append(symbol)
            return [{"provider": _provider, "date": "2026-10-20", "timing": "amc"}], {"status": "ok"}
        monkeypatch.setattr(module, f"fetch_{provider}_announcements", fetch)
    evidence, status = module._collect_announcements(
        ["AAA", "BBB", "CCC"], today=date(2026, 10, 16), finnhub_key=None,
        twelvedata_key=None, alphavantage_key=None, finnhub_delay=0,
        twelvedata_delay=0, alphavantage_delay=0, alpha_news_max=1,
        twelvedata_max_symbols=2,
    )
    assert transports == {"finnhub": ["AAA", "BBB", "CCC"],
                          "twelvedata": ["AAA", "BBB"], "alphavantage": ["AAA"]}
    assert {row["provider"] for row in evidence["CCC"]} == {"finnhub"}
    assert set(status["twelvedata_press_releases"]) == {"AAA", "BBB"}


def _calendar_row(symbol, day, *, source="dolthub", quarter="Q4", actual=None):
    return {"act_symbol": symbol, "date": day, "timing": "unknown",
            "fiscal_year": 2026, "fiscal_q": quarter, "source": source,
            "eps_actual": actual, "eps_estimate": 3.0,
            "revenue_actual": None, "revenue_estimate": None}


def _reconcile_november(rows, *, votes=None, announcements=None):
    current = pd.DataFrame(rows)
    return reconcile_calendar(
        current, current.copy(), start=date(2026, 11, 1), end=date(2026, 12, 31),
        structured_votes=votes or [], announcements_by_symbol=announcements or {},
    )


def test_confirmed_session_survives_repeated_refreshes_with_raw_vendor_rows():
    current = pd.DataFrame([{**_calendar_row("AAA", "2026-11-04"), "timing": "amc"}])
    baseline = pd.DataFrame([{**_calendar_row(
        "AAA", "2026-11-04", source="fmp+reconciled+prnewswire_press_release",
    ), "timing": "bmo", "eps_estimate": 1.0}])

    for day in (1, 2):
        baseline, report = reconcile_calendar(
            current, baseline, start=date(2026, 11, day), end=date(2026, 12, 31),
            structured_votes=[], announcements_by_symbol={},
        )
        assert report["decisions"]["AAA"]["reason"] == "baseline_confirmed"
        assert baseline["timing"].tolist() == ["bmo"]
        assert baseline["eps_estimate"].tolist() == [3.0]
    sources = baseline.iloc[0]["source"].split("+")
    assert sources.count("prnewswire_press_release") == 1
    assert "fmp" not in sources


@pytest.mark.parametrize("day,sessions,expected", [
    ("2026-11-05", ["unknown"], "unknown"),
    ("2026-11-04", ["bmo", "amc"], "unknown"),
    ("2026-11-04", ["amc"], "amc"),
])
def test_new_announcement_replaces_old_session_and_its_provenance(day, sessions, expected):
    prior = {**_calendar_row("AAA", "2026-11-04", source="dolthub+prnewswire_press_release"),
             "timing": "bmo"}
    releases = [_announcement("twelvedata_press_release", day, session, official=True)
                for session in sessions]
    result, _ = _reconcile_november([prior], announcements={"AAA": releases})

    assert result["date"].tolist() == [date.fromisoformat(day)]
    assert result["timing"].tolist() == [expected]
    sources = result.iloc[0]["source"].split("+")
    assert "twelvedata_press_release" in sources
    assert "prnewswire_press_release" not in sources


def test_recent_completed_announcement_repairs_nearby_projected_event():
    row = _calendar_row("AAA", "2026-11-04")
    evidence = {"AAA": [{**_announcement("issuer", "2026-10-28", "amc", official=True),
                         "fiscal_year": 2026, "fiscal_q": "Q3"}]}
    result, report = _reconcile_november([row], announcements=evidence)
    assert result["date"].tolist() == [date(2026, 10, 28)]
    assert result["timing"].tolist() == ["amc"]
    assert result["fiscal_q"].tolist() == ["Q3"]
    assert report["decisions"]["AAA"]["reason"] == "official_announcement"


@pytest.mark.parametrize("source,event_date", [("override", "2026-11-04"),
                                               ("finnhub", "2026-11-04"),
                                               ("dolthub", "2026-12-10")])
def test_completed_announcement_preserves_verified_or_distant_next_period(source, event_date):
    row = _calendar_row("AAA", event_date, source=source, quarter="Q4")
    evidence = {"AAA": [{**_announcement("issuer", "2026-10-28", "amc", official=True),
                         "fiscal_year": 2026, "fiscal_q": "Q3"}]}
    result, _ = _reconcile_november([row], announcements=evidence)
    assert result["date"].tolist() == [date.fromisoformat(event_date)]


def test_verified_share_classes_share_announcements_without_copying_financials():
    rows = [_calendar_row("GOOG", "2026-11-04"),
            _calendar_row("GOOGL", "2026-10-28", source="finnhub", quarter="Q3", actual=2.12),
            _calendar_row("MSGE", "2026-11-04")]
    evidence = {"GOOGL": [{**_announcement("issuer", "2026-10-28", "amc", official=True),
                           "fiscal_year": 2026, "fiscal_q": "Q3"}]}
    result, report = _reconcile_november(rows, announcements=evidence)
    goog = result[result.act_symbol.eq("GOOG")].iloc[0]
    googl = result[result.act_symbol.eq("GOOGL")].iloc[0]
    assert goog["date"] == date(2026, 10, 28)
    assert goog["timing"] == "amc"
    assert pd.isna(goog["eps_actual"])
    assert googl["eps_actual"] == 2.12
    assert result[result.act_symbol.eq("MSGE")].iloc[0]["date"] == date(2026, 11, 4)
    assert report["decisions"]["GOOG"]["announcement_evidence"][0]["evidence_symbol"] == "GOOGL"


def test_reported_share_class_removes_phantom_future_event_without_news():
    rows = [_calendar_row("GOOG", "2026-11-04"),
            _calendar_row("GOOGL", "2026-10-28", source="finnhub", quarter="Q3", actual=2.12)]
    result, report = _reconcile_november(rows)
    goog = result[result.act_symbol.eq("GOOG")].iloc[0]
    assert goog["date"] == date(2026, 10, 28)
    assert goog["fiscal_q"] == "Q3"
    assert goog["timing"] == "unknown"
    assert pd.isna(goog["eps_actual"])
    assert report["decisions"]["GOOG"]["reason"] == "reported_actuals"


def test_same_symbol_completed_actual_row_survives_phantom_cleanup():
    rows = [_calendar_row("AAA", "2026-11-04"),
            _calendar_row("AAA", "2026-10-28", source="finnhub", quarter="Q3", actual=0.0)]
    result, _ = _reconcile_november(rows)
    assert len(result) == 1
    assert result.iloc[0]["date"] == date(2026, 10, 28)
    assert result.iloc[0]["eps_actual"] == 0.0
    assert result.iloc[0]["fiscal_q"] == "Q3"


def test_share_classes_share_independent_calendar_date_votes():
    rows = [_calendar_row("GOOG", "2026-11-04"), _calendar_row("GOOGL", "2026-11-04")]
    votes = [{**_vote(provider, "2026-11-05"), "symbol": "GOOGL"}
             for provider in ("finnhub_calendar", "fmp_calendar")]
    result, report = _reconcile_november(rows, votes=votes)
    assert result["date"].tolist() == [date(2026, 11, 5)] * 2
    assert report["decisions"]["GOOG"]["date_sources"] == ["finnhub_calendar", "fmp_calendar"]


def test_share_class_votes_do_not_multiply_a_single_provider():
    rows = [_calendar_row("GOOG", "2026-11-04"), _calendar_row("GOOGL", "2026-11-04")]
    votes = [{**_vote("finnhub_calendar", "2026-11-05"), "symbol": symbol}
             for symbol in ("GOOG", "GOOGL")]
    result, _ = _reconcile_november(rows, votes=votes)
    assert result["date"].tolist() == [date(2026, 11, 4)] * 2


def test_conflicting_share_class_dates_from_one_provider_abstain():
    rows = [_calendar_row("GOOG", "2026-11-04"), _calendar_row("GOOGL", "2026-11-04")]
    votes = [{**_vote("finnhub_calendar", "2026-11-04"), "symbol": "GOOG"},
             {**_vote("finnhub_calendar", "2026-11-05"), "symbol": "GOOGL"},
             {**_vote("fmp_calendar", "2026-11-05"), "symbol": "GOOGL"}]
    result, _ = _reconcile_november(rows, votes=votes)
    assert result["date"].tolist() == [date(2026, 11, 4)] * 2


def test_recent_calendar_consensus_cannot_create_an_unanchored_past_event():
    rows = [_calendar_row("AAA", "2026-11-04")]
    votes = [{**_vote(provider, "2026-10-28"), "symbol": "ZZZ"}
             for provider in ("finnhub_calendar", "fmp_calendar")]
    result, _ = _reconcile_november(rows, votes=votes)
    assert result["act_symbol"].tolist() == ["AAA"]


def test_reported_share_class_retains_reconciled_session_but_not_financials():
    reported = _calendar_row("GOOGL", "2026-10-28", source="finnhub+reconciled", quarter="Q3", actual=2.12)
    reported["timing"] = "amc"
    result, _ = _reconcile_november([_calendar_row("GOOG", "2026-11-04"), reported])
    goog = result[result.act_symbol.eq("GOOG")].iloc[0]
    assert goog["date"] == date(2026, 10, 28)
    assert goog["timing"] == "amc"
    assert pd.isna(goog["eps_actual"])


def test_reconcile_still_clears_unverified_projected_session():
    row = _calendar_row("AAA", "2026-11-04")
    row["timing"] = "amc"
    result, _ = _reconcile_november([row])
    assert result.iloc[0]["timing"] == "unknown"


def test_duplicate_share_class_announcement_does_not_manufacture_date_majority():
    early = _announcement("news", "2026-11-04", published_on="2026-10-20")
    revised = _announcement("other_news", "2026-11-05", published_on="2026-10-30")
    rows = [_calendar_row("GOOG", "2026-11-04"), _calendar_row("GOOGL", "2026-11-04")]
    result, _ = _reconcile_november(rows, announcements={"GOOG": [early], "GOOGL": [early, revised]})
    assert result["date"].tolist() == [date(2026, 11, 5)] * 2


def test_contemporaneous_conflicting_share_class_announcements_do_not_move_date():
    rows = [_calendar_row("GOOG", "2026-11-04"), _calendar_row("GOOGL", "2026-11-04")]
    evidence = {symbol: [_announcement("issuer", day, official=True, published_on="2026-10-20")]
                for symbol, day in [("GOOG", "2026-11-05"), ("GOOGL", "2026-11-06")]}
    result, _ = _reconcile_november(rows, announcements=evidence)
    assert result["date"].tolist() == [date(2026, 11, 4)] * 2


def test_conflicting_reported_share_class_sessions_remain_unknown():
    rows = [_calendar_row("GOOG", "2026-11-04")]
    for symbol, timing in [("GOOG", "bmo"), ("GOOGL", "amc")]:
        row = _calendar_row(symbol, "2026-10-28", source="finnhub+reconciled", quarter="Q3", actual=2.12)
        row["timing"] = timing
        rows.append(row)
    result, report = _reconcile_november(rows)
    assert report["decisions"]["GOOG"]["timing"] == "unknown"
    # A conflicting sibling does not overwrite this security's recorded history.
    assert result[result.act_symbol.eq("GOOG")].iloc[0]["timing"] == "bmo"


@pytest.mark.parametrize("actual,expected", [(0, True), (2.12, True), (None, False),
                                           ("", False), ("N/A", False),
                                           (float("nan"), False), (float("inf"), False)])
def test_fetched_actual_evidence_reaches_share_class_reconciliation(monkeypatch, actual, expected):
    import reconcile_earnings_calendar as calendar
    monkeypatch.setattr(calendar, "_request_json", lambda *a, **k: (200, {
        "earningsCalendar": [{"symbol": "GOOGL", "date": "2026-10-28", "hour": "amc",
                              "year": 2026, "quarter": 3, "epsActual": actual}]
    }, None))
    votes, _ = calendar.fetch_finnhub_calendar(date(2026, 10, 18), date(2026, 12, 31), "test")
    rows = [_calendar_row("GOOG", "2026-11-04")]
    result, report = _reconcile_november(rows, votes=votes)
    goog = result[result.act_symbol.eq("GOOG")].iloc[0]
    assert goog["date"] == (date(2026, 10, 28) if expected else date(2026, 11, 4))
    assert goog["timing"] == "unknown"  # Actuals alone do not certify a release clock.
    assert pd.isna(goog["eps_actual"])
    if expected:
        assert goog["fiscal_q"] == "Q3"
        assert report["decisions"]["GOOG"]["reason"] == "reported_actuals"


def test_conflicting_reported_provider_dates_cannot_rewrite_future_event():
    rows = [_calendar_row("GOOG", "2026-11-04")]
    votes = [{**_vote(provider, day), "symbol": "GOOGL", "has_actuals": True}
             for provider, day in [("finnhub_calendar", "2026-10-28"), ("fmp_calendar", "2026-10-29")]]
    result, _ = _reconcile_november(rows, votes=votes)
    assert result[result.act_symbol.eq("GOOG")].iloc[0]["date"] == date(2026, 11, 4)


@pytest.mark.parametrize("symbol,projected,release,timing,year,quarter", [
    ("BOKF", "2027-01-19", "2027-01-15", "amc", 2026, "Q4"),
    ("MS", "2027-01-21", "2027-01-14", "bmo", 2026, "Q4"),
    ("GS", "2027-01-21", "2027-01-19", "bmo", 2026, "Q4"),
    ("BNY", "2027-01-12", "2027-01-15", "bmo", 2026, "Q4"),
    ("WDFC", "2027-01-14", "2027-01-11", "amc", 2027, "Q1"),
    ("ACI", "2027-01-12", "2027-01-12", "amc", 2026, "Q3"),
])
def test_reviewed_release_survives_repeated_vendor_estimates(symbol, projected, release, timing, year, quarter):
    vendor = pd.DataFrame([{**_calendar_row(symbol, projected, quarter="Q1"), "fiscal_year": 2027}])
    baseline = vendor.copy()
    for day in (1, 2):
        baseline, _ = reconcile_calendar(
            vendor, baseline, start=date(2027, 1, day), end=date(2027, 2, 28),
            structured_votes=[], announcements_by_symbol={},
        )
        assert len(baseline) == 1
        row = baseline.iloc[0]
        assert (str(row.date), row.timing, row.fiscal_year, row.fiscal_q) == (release, timing, year, quarter)
        assert "reviewed_announcement" in row.source
        assert row.eps_estimate == 3.0


@pytest.mark.parametrize("start,actual,sessions,expected", [
    (date(2026, 12, 30), None, [], "unknown"),
    (date(2027, 1, 4), 0.0, [], "unknown"),
    (date(2027, 1, 4), None, ["unknown"], "unknown"),
    (date(2027, 1, 4), None, ["bmo", "amc"], "unknown"),
    (date(2027, 1, 4), None, ["amc"], "amc"),
])
def test_reviewed_release_respects_observation_date_actuals_and_issuer_revisions(start, actual, sessions, expected):
    vendor = pd.DataFrame([_calendar_row("MS", "2027-01-21", actual=actual)])
    announcements = [_announcement("finnhub_company_news", "2027-01-21", session, published_on="2027-01-04")
                     for session in sessions]
    out, _ = reconcile_calendar(
        vendor, vendor, start=start, end=date(2027, 2, 28),
        structured_votes=[], announcements_by_symbol={"MS": announcements},
    )
    assert out.date.tolist() == [date(2027, 1, 21)]
    assert out.timing.tolist() == [expected]
    if actual is not None:
        assert out.eps_actual.tolist() == [actual]


def test_date_only_confirmation_never_authenticates_a_raw_vendor_session():
    raw = pd.DataFrame([{**_calendar_row("AAA", "2026-11-03", actual=2.35), "timing": "amc"}])
    baseline = pd.DataFrame([_calendar_row("AAA", "2026-11-03", source="reconciled+prnewswire_press_release")])
    for _ in range(2):
        baseline, report = reconcile_calendar(
            raw, baseline, start=date(2026, 11, 3), end=date(2026, 12, 31),
            structured_votes=[], announcements_by_symbol={},
        )
        assert report["decisions"]["AAA"]["timing"] == "unknown"
        assert baseline.eps_actual.tolist() == [2.35]
        assert baseline.timing.tolist() == ["unknown"]


@pytest.mark.parametrize("symbol,revision,sessions", [
    ("MS", "2027-01-21", ["unknown"]),
    ("JPM", "2027-01-14", ["bmo", "amc"]),
])
def test_reviewed_session_is_rechecked_and_does_not_return_after_revision(symbol, revision, sessions):
    row = _calendar_row(symbol, date.fromisoformat(revision))
    vendor = pd.DataFrame([row])
    baseline, report = reconcile_calendar(
        vendor, vendor, start=date(2027, 1, 3), end=date(2027, 2, 28),
        structured_votes=[], announcements_by_symbol={},
    )
    assert baseline.timing.tolist() == ["bmo"]
    assert _candidate_symbols(vendor, vendor, [], start=date(2027, 1, 3), end=date(2027, 2, 28),
                              preliminary_decisions=report["decisions"]) == [symbol]
    releases = [_announcement("twelvedata_press_release", revision, session, official=True,
                              published_on="2027-01-04") for session in sessions]
    for day, articles in ((4, releases), (5, [])):
        baseline, _ = reconcile_calendar(
            vendor, baseline, start=date(2027, 1, day), end=date(2027, 2, 28),
            structured_votes=[], announcements_by_symbol={symbol: articles},
        )
        assert baseline.date.tolist() == [date.fromisoformat(revision)]
        assert baseline.timing.tolist() == ["unknown"]


@pytest.mark.parametrize("prior_review", [False, True])
def test_reviewed_projection_cannot_recreate_an_already_reported_quarter(prior_review):
    vendor = pd.DataFrame([_calendar_row("JPM", "2027-01-12", actual=0.0),
                           _calendar_row("JPM", "2027-01-14")])
    baseline = vendor.copy()
    if prior_review:
        baseline.loc[1, ["source", "timing"]] = ["reconciled+reviewed_announcement", "bmo"]
    result, _ = reconcile_calendar(
        vendor, baseline, start=date(2027, 1, 13), end=date(2027, 2, 28),
        structured_votes=[], announcements_by_symbol={},
    )
    assert result.date.tolist() == [date(2027, 1, 12)]
    assert result.eps_actual.tolist() == [0.0]


def test_reviewed_notices_are_dated_and_match_their_source_window():
    import json
    from reconcile_earnings_calendar import REVIEWED_ANNOUNCEMENTS

    notices = json.loads(REVIEWED_ANNOUNCEMENTS.read_text())
    for symbol, notice in notices.items():
        assert notice.get("published_on"), symbol
        assert (date.fromisoformat(notice["published_on"]) <= date.fromisoformat(notice["observed_on"])
                <= date.fromisoformat(notice["date"])), symbol
        assert notice["timing"] in {"bmo", "amc"}
        assert notice["url"].startswith("https://")


@pytest.mark.parametrize("limit,expected", [
    (0, []), (1, ["FAR1"]), (2, ["NEAR1", "FAR1"]),
    (4, ["NEAR1", "NEAR2", "FAR1", "FAR2"]),
    (8, ["NEAR1", "NEAR2", "NEAR3", "FAR1", "FAR2"]),
])
def test_imminent_gaps_share_the_press_release_budget_with_oldest_lookups(monkeypatch, limit, expected):
    import reconcile_earnings_calendar as module

    dates = {s: "2027-01-05" for s in ["NEAR1", "NEAR2", "NEAR3", "RESOLVED"]}
    dates.update(FAR1="2027-01-24", FAR2="2027-01-25")
    state = {}
    for i, symbol in enumerate(("NEAR1", "NEAR2", "NEAR3"), 1):
        state = module.announcement_state.update_state(
            state, provider="twelvedata_press_releases", symbol=symbol, event_date=dates[symbol],
            observed_at=f"2026-12-2{i}T07:00:00Z", status="ok",
        )
    calls, delays = [], []

    def news(symbol, **kwargs):
        rows = [_announcement("finnhub", dates[symbol], "amc")] if symbol == "RESOLVED" else []
        return rows, {"status": "ok"}

    def press(symbol, **kwargs):
        calls.append(symbol)
        return [], {"status": "ok"}

    monkeypatch.setattr(module, "fetch_finnhub_announcements", news)
    monkeypatch.setattr(module, "fetch_twelvedata_announcements", press)
    monkeypatch.setattr(module.time, "sleep", delays.append)
    module._collect_announcements(
        list(dates), today=date(2027, 1, 1), finnhub_key=None, twelvedata_key="test",
        alphavantage_key=None, finnhub_delay=0, twelvedata_delay=8, alphavantage_delay=0,
        alpha_news_max=0, twelvedata_max_symbols=limit, candidate_dates=dates, lookup_state=state,
        imminent_unconfirmed={"NEAR1", "NEAR2", "NEAR3", "RESOLVED"},
    )
    assert calls == expected
    assert delays == [8] * (len(expected) - 1)


@pytest.mark.parametrize("source", ["sec_filing", "issuer_press_release"])
def test_new_discovery_is_measured_once_and_confirmation_survives_refresh(source):
    raw = pd.DataFrame([_calendar_row("AAA", "2026-11-18")])
    release = _announcement(source, "2026-11-12", "bmo", official=True, published_on="2026-10-29")
    baseline, report = reconcile_calendar(
        raw, raw, start=date(2026, 11, 1), end=date(2026, 12, 31),
        structured_votes=[], announcements_by_symbol={}, discoveries_by_symbol={"AAA": [release]},
    )
    assert report["decisions"]["AAA"]["discovery"] == {
        "prior_date": "2026-11-18", "prior_timing": "unknown", "sources": [source],
    }
    assert baseline.iloc[0]["date"] == date(2026, 11, 12)
    assert source in baseline.iloc[0]["source"].split("+")
    for day in [2, 3]:
        baseline, report = reconcile_calendar(
            raw, baseline, start=date(2026, 11, day), end=date(2026, 12, 31),
            structured_votes=[], announcements_by_symbol={}, discoveries_by_symbol={"AAA": [release]},
        )
        assert baseline.iloc[0]["timing"] == "bmo"
        assert "discovery" not in report["decisions"]["AAA"]


@pytest.mark.parametrize("case", ["already_known", "conflict", "disagree", "newer", "revised",
                                  "actual", "next_period", "outside", "retracted", "old_period"])
def test_discovery_cannot_bypass_existing_calendar_checks(case):
    raw = pd.DataFrame([_calendar_row("AAA", "2026-11-08", actual=2.8 if case == "actual" else None)])
    evidence = []
    release = _announcement("sec_filing", "2026-11-12", "bmo", official=True, published_on="2026-10-29")
    extra = [release]
    if case == "already_known":
        evidence.append({**release, "provider": "prnewswire_press_release", "timing": "amc"})
    if case == "conflict":
        extra.append({**release, "provider": "issuer_press_release", "timing": "amc"})
    if case == "disagree":
        extra.append({**release, "provider": "issuer_press_release", "date": "2026-11-10"})
    if case in {"newer", "revised"}:
        evidence.append({**release, "official": False, "provider": "finnhub_company_news",
                         "timing": "unknown", "published_on": "2026-10-30",
                         "date": "2026-11-13" if case == "revised" else "2026-11-12"})
    if case == "retracted":
        evidence.append({**release, "provider": "finnhub_company_news", "timing": "unknown",
                         "timing_conflict": True, "official": False})
    if case == "next_period":
        release["date"] = "2026-12-22"
    if case == "outside":
        release["date"] = "2026-10-26"
    if case == "old_period":
        raw.loc[0, "source"] = "fmp"
        release.update(fiscal_year=2026, fiscal_q="Q3")
    def assess(extra):
        return reconcile_calendar(
            raw, raw, start=date(2026, 11, 1), end=date(2026, 12, 31), structured_votes=[],
            announcements_by_symbol={"AAA": evidence}, discoveries_by_symbol={"AAA": extra},
        )
    original, _ = assess([])
    after, report = assess(extra)
    pd.testing.assert_frame_equal(original.drop(columns=["source"]), after.drop(columns=["source"]))
    assert "sec_filing" not in after.iloc[0]["source"].split("+")
    assert "discovery" not in report["decisions"]["AAA"]


@pytest.mark.parametrize("conflict", [False, True])
def test_missing_feed_cannot_make_an_old_filing_current_again(conflict):
    raw = pd.DataFrame([_calendar_row("AAA", "2026-11-08")])
    stale = _announcement("sec_filing", "2026-11-08", "bmo", official=True, published_on="2026-10-18")
    change = _announcement("finnhub_company_news", "2026-11-08" if conflict else "2026-11-12",
                           published_on="2026-10-31")
    if conflict:
        change["timing_conflict"] = True
    else:
        change["supersedes_date"] = stale["date"]
    baseline = raw
    for day in (1, 2, 3):
        baseline, report = reconcile_calendar(
            raw, baseline, start=date(2026, 11, day), end=date(2026, 12, 31), structured_votes=[],
            announcements_by_symbol={"AAA": [change]} if day == 1 else {},
            discoveries_by_symbol={"AAA": [stale]},
        )
        assert baseline.iloc[0]["timing"] == "unknown"
        assert baseline.iloc[0]["date"].isoformat() == change["date"]
        assert "discovery" not in report["decisions"]["AAA"]


@pytest.mark.parametrize("case", ["same_day", "vendor_actual", "out_of_range", "other_period"])
def test_discoveries_respect_evidence_outside_the_selected_anchor(case):
    row = _calendar_row("AAA", "2026-11-08")
    actual = _calendar_row("AAA", "2026-11-01", actual=0.0)
    release = _announcement("sec_filing", "2026-11-08", "bmo", official=True, published_on="2026-10-18")
    release.update(fiscal_q="Q4", fiscal_year=2026)
    extra = [release]
    known = []
    if case == "out_of_range":
        extra.append({**release, "date": "2026-12-21", "published_on": "2026-10-30"})
    if case == "other_period":
        known.append({**release, "timing": "unknown", "fiscal_q": "Q1", "fiscal_year": 2027})
    vote = {"symbol": "AAA", "has_actuals": True, **_vote("finnhub_calendar", "2026-11-01")}
    _, report = reconcile_calendar(
        pd.DataFrame([row, actual] if case == "same_day" else [row]), pd.DataFrame([row]),
        start=date(2026, 11, 1), end=date(2026, 12, 31),
        structured_votes=[vote] if case == "vendor_actual" else [],
        announcements_by_symbol={"AAA": known}, discoveries_by_symbol={"AAA": extra},
    )
    assert report["decisions"]["AAA"]["timing"] == "unknown"
