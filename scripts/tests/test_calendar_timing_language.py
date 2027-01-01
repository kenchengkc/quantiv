"""Release-language regressions, using synthetic announcement text."""

from datetime import date

import pytest

from reconcile_earnings_calendar import (
    _announcement_from_article,
    _session_from_text,
    choose_canonical_event,
    extract_earnings_announcement,
)


def test_replay_deadline_cannot_outscore_the_earnings_date() -> None:
    parsed = extract_earnings_announcement(
        "Example will hold its earnings call on November 5, 2026 to discuss results "
        "for the quarter ended September 30, 2026. The release will be distributed "
        "before the call. " + "Listeners may dial in or use the investor website. " * 6
        + "The earnings conference call replay will be available until December 5, 2026.",
        published_on=date(2026, 10, 14),
    )

    assert parsed == {"date": "2026-11-05", "timing": "unknown"}


@pytest.mark.parametrize("revision", [
    "to Monday, November 16, 2026, from November 5, 2026",
    "from November 5, 2026 to Monday, November 16, 2026",
    "from November 5, 2026 to November 16, 2026 and set a shareholder meeting for December 1, 2026",
])
def test_rescheduled_earnings_release_uses_replacement_date(revision: str) -> None:
    article = _announcement_from_article(
        provider="wire", title="Example Reschedules Third Quarter 2026 Earnings Call",
        body=f"Example rescheduled the release of its quarterly results and call {revision}. "
        "The results will be issued at 4:05 p.m. ET. The replay is available until December 16, 2026.",
        published_on=date(2026, 11, 4), official=False, url=None,
    )

    assert article is not None
    assert (article["date"], article["timing"]) == ("2026-11-16", "amc")
    previous = {"direct": True, "date": "2026-11-05", "published_on": "2026-10-14",
                "timing": "unknown"}
    decision = choose_canonical_event(
        current=None, baseline=None, as_of=date(2026, 11, 4), structured_votes=[],
        announcements=[{**previous, "provider": "wire"}, {**previous, "provider": "news"}, article],
    )
    assert (decision["date"], decision["timing"]) == ("2026-11-16", "amc")


@pytest.mark.parametrize("rescheduled", [
    "its conference call", "the release of the webcast discussing its results",
    "its earnings release webcast",
])
def test_rescheduled_call_alone_does_not_move_the_results_release(rescheduled: str) -> None:
    assert _announcement_from_article(
        provider="wire", title="Example Reschedules Third Quarter 2026 Earnings Call",
        body=f"Example rescheduled {rescheduled} to November 16, 2026. "
        "Example will release quarterly results as originally planned on November 5, 2026.",
        published_on=date(2026, 11, 4), official=False, url=None,
    ) is None


@pytest.mark.parametrize("schedule", [
    "from November 5, 2026 to a date to be determined and scheduled a shareholder meeting for November 16, 2026",
    "and will hold a webcast for November 16, 2026",
    "from November 5, 2026 pending review, with a press briefing moved to November 16, 2026",
])
def test_pending_earnings_release_cannot_borrow_another_events_date(schedule: str) -> None:
    assert _announcement_from_article(
        provider="wire", title="Example Reschedules Third Quarter 2026 Earnings Release",
        body=f"Example rescheduled its earnings release {schedule}.",
        published_on=date(2026, 11, 4), official=False, url=None,
    ) is None


def test_sets_date_title_admits_an_explicit_earnings_release() -> None:
    announcement = _announcement_from_article(
        provider="test",
        title="Example Sets Date for Third Quarter 2026 Earnings Release and Conference Call",
        body="Example will release financial results on November 5, 2026 after market close.",
        published_on=date(2026, 10, 14),
        official=True,
        url=None,
    )

    assert announcement is not None
    assert (announcement["date"], announcement["timing"]) == ("2026-11-05", "amc")


@pytest.mark.parametrize("summary,expected", [
    ("Example scheduled its results call for November 13, 2026 at 9 a.m. ET.", None),
    ("Example scheduled its results call for November 13, 2026 at 9 a.m. ET. "
     "The company will release its quarterly results after the market closes on November 12, 2026.",
     ("2026-11-12", "amc")),
    ("The company will release its results after the conference call on November 13, 2026.", None),
    ("The company will release its results and has scheduled a shareholder meeting for November 13, 2026.",
     None),
])
def test_headline_that_dates_a_call_requires_a_separate_release_date(summary, expected) -> None:
    article = _announcement_from_article(
        provider="news", title="Example Announces Third Quarter 2026 Earnings Conference Call for November 13, 2026",
        body=summary, published_on=date(2026, 10, 13), official=False, url=None,
    )
    assert (None if article is None else (article["date"], article["timing"])) == expected


def test_hyphenated_quarter_title_admits_explicit_release() -> None:
    announcement = _announcement_from_article(
        provider="test",
        title="Cincinnati Financial Schedules Webcast to Discuss Third-Quarter 2026 Results",
        body="Cincinnati Financial will release financial results on November 5, 2026 after market close.",
        published_on=date(2026, 10, 14),
        official=True,
        url=None,
    )

    assert announcement is not None
    assert (announcement["date"], announcement["timing"]) == ("2026-11-05", "amc")


def test_wire_dateline_and_next_day_call_preserve_explicit_release_session() -> None:
    parsed = extract_earnings_announcement(
        "CINCINNATI , Oct. 7, 2026 /PRNewswire/ -- Example Corporation plans to release "
        "its third-quarter 2026 results on Monday, October 26, 2026, after the close "
        "of regular trading on the Nasdaq Stock Market. The company will hold a "
        "conference call to discuss third-quarter 2026 results on Tuesday, October 27, "
        "at 11 a.m. ET.",
        published_on=date(2026, 10, 7),
    )

    assert parsed == {"date": "2026-10-26", "timing": "amc"}


def test_market_session_before_call_bound_still_times_the_explicit_release() -> None:
    # Same clause structure as INDI's October 14, 2026 announcement: the
    # after-close bound times the earnings release, not its later call.
    parsed = extract_earnings_announcement(
        "Example will hold a call on November 5, 2026 at 5 p.m. Eastern Time. "
        "After the close of the market on November 5 and prior to the conference call, "
        "Example will issue its earnings press release.",
        published_on=date(2026, 10, 14),
    )

    assert parsed == {"date": "2026-11-05", "timing": "amc"}


@pytest.mark.parametrize(
    "body",
    [
        "Example will hold its earnings conference call on November 5, 2026 after market close.",
        "Example will release financial results on November 5, 2026 and, after close, host a conference call.",
        "After market close on November 5, 2026, Example will host a call to discuss its financial results.",
        "After market close on November 5, 2026 and prior to the conference call, Example will issue its earnings call transcript.",
        "Example will release financial results on November 5, 2026 before its conference call at 5 p.m. Eastern Time.",
    ],
)
def test_call_timing_does_not_supply_an_earnings_release_session(body: str) -> None:
    parsed = extract_earnings_announcement(body, published_on=date(2026, 10, 14))

    assert parsed == {"date": "2026-11-05", "timing": "unknown"}


def test_explicit_release_before_same_day_morning_call_across_sentences() -> None:
    # AROC's announcement gives the call date, its clock, and the publication
    # bound in three consecutive sentences. These are synthetic equivalents.
    parsed = extract_earnings_announcement(
        "Example will host a conference call on November 3, 2026 to discuss quarterly results. "
        "The call will begin at 8:30 a.m. Eastern Time. "
        "Example will release its quarterly earnings report prior to the conference call.",
        published_on=date(2026, 10, 23),
    )

    assert parsed == {"date": "2026-11-03", "timing": "bmo"}


def test_call_bound_checks_conflicting_clock_outside_the_date_excerpt() -> None:
    parsed = extract_earnings_announcement(
        "Example will host a conference call on November 3, 2026 to discuss quarterly results. "
        "The call will begin at 8:30 a.m. Eastern Time. "
        "Example will release its quarterly earnings report prior to the conference call. "
        + "Participants can register through the investor website. " * 10
        + "Another call will begin at 5 p.m. ET.",
        published_on=date(2026, 10, 23),
    )

    assert parsed == {"date": "2026-11-03", "timing": "unknown"}


@pytest.mark.parametrize(
    "call_date, clock, release, extra",
    [
        ("November 3, 2026", "5:00 p.m. Eastern Time", "earnings report prior to the conference call", ""),
        ("November 4, 2026", "8:30 a.m. Eastern Time", "earnings report prior to the conference call", ""),
        ("November 3, 2026", "8:30 a.m. Eastern Time", "earnings report prior to the conference call", " Another call will begin at 5 p.m. ET."),
        ("November 3, 2026", "8:30 a.m. Eastern Time", "earnings call transcript prior to the conference call", ""),
        ("November 3, 2026", "8:30 a.m. Eastern Time", "earnings report replay prior to the conference call", ""),
        ("November 3, 2026", "8:30 a.m. Eastern Time", "earnings report after the conference call", ""),
        ("November 3, 2026", "8:30 a.m. Eastern Time", "earnings report on November 2, 2026 prior to the conference call", ""),
    ],
)
def test_ambiguous_or_nonrelease_cross_sentence_call_bound_stays_unknown(
    call_date: str, clock: str, release: str, extra: str,
) -> None:
    session = _session_from_text(
        f"Example will host a conference call on {call_date} to discuss quarterly results. "
        f"The call will begin at {clock}. "
        f"Example will release its quarterly {release}.{extra}",
        report_day=date(2026, 11, 3),
    )

    assert session["timing"] == "unknown"


@pytest.mark.parametrize("bound", [
    "the evening before the conference call",
    "one day prior to the conference call",
    "prior to the conference call on the previous day",
])
def test_cross_sentence_prior_day_release_does_not_take_call_date(bound: str) -> None:
    parsed = extract_earnings_announcement(
        "Example will host a conference call on November 3, 2026 to discuss quarterly results. "
        "The call will begin at 8:30 a.m. Eastern Time. "
        f"Example will release its quarterly earnings report {bound}.",
        published_on=date(2026, 10, 23),
    )

    assert parsed == {"date": "2026-11-03", "timing": "unknown"}


@pytest.mark.parametrize("filler", ["", "Registration details are available online. " * 4,
                                    "Registration details are available online. " * 10])
@pytest.mark.parametrize("other_release", [
    "Example will issue fourth quarter results after the market closes on February 2, 2027.",
    "Example will issue fourth quarter results on February 2, 2027 after the market closes.",
    "On February 2, 2027, Example will issue fourth quarter results after the market closes.",
    "Example will issue fourth quarter results on February 2, 2027 at 4:05 p.m. Eastern Time.",
    "Example will issue fourth quarter results at 4:05 p.m. Eastern Time on February 2, 2027.",
    "Example will issue fourth quarter results on February 2, 2027 — after the market closes.",
    "Example will issue fourth quarter results on February 2, 2027 — at 4:05 p.m. Eastern Time.",
    "On February 2, 2027 — Example will issue fourth quarter results after the market closes.",
])
def test_another_event_date_cannot_supply_release_session(
    filler: str, other_release: str,
) -> None:
    parsed = extract_earnings_announcement(
        "Example will report financial results on November 3, 2026. "
        + filler + other_release,
        published_on=date(2026, 10, 23),
    )

    assert parsed == {"date": "2026-11-03", "timing": "unknown"}


@pytest.mark.parametrize("timing", ["after market close", "at 4:05 p.m. Eastern Time"])
def test_historical_release_session_does_not_time_future_event(timing: str) -> None:
    assert _session_from_text(
        "Example will report financial results on November 3, 2026. "
        f"Example reported results on February 2, 2026 {timing}.",
        report_day=date(2026, 11, 3),
    )["timing"] == "unknown"


@pytest.mark.parametrize("phrase,expected", [
    ("prior to the opening bell", "bmo"),
    ("before the open of regular trading", "bmo"),
    ("before the start of trading on the NYSE", "bmo"),
    ("after the closing bell", "amc"),
    ("following the closing bell", "amc"),
    ("after trading closes", "amc"),
    ("after the markets have closed", "amc"),
    ("after the U.S. market has closed", "amc"),
])
def test_explicit_trading_boundary_times_results_independently_of_call(phrase, expected):
    parsed = extract_earnings_announcement(
        f"Example will release its earnings {phrase} on November 3, 2026. "
        "The company will host a conference call at 8 a.m. ET on November 4, 2026.",
        published_on=date(2026, 10, 23),
    )

    assert parsed == {"date": "2026-11-03", "timing": expected}


@pytest.mark.parametrize("when", ["Prior to the opening bell", "At 7:00 a.m. ET"])
def test_explicit_time_before_publication_statement(when):
    parsed = extract_earnings_announcement(
        f"{when} on November 3, 2026, Example will release its quarterly results.",
        published_on=date(2026, 10, 23),
    )
    assert parsed == {"date": "2026-11-03", "timing": "bmo"}


@pytest.mark.parametrize("detail", [
    "Management will host a call after the closing bell.",
    "Example will announce a conference call to discuss earnings after the closing bell.",
    "After the closing bell, Example will announce an earnings call.",
    "After the closing bell, Example will publish the earnings call transcript.",
    "Example will post registration materials before the opening bell.",
    "Example will issue registration instructions prior to the opening bell.",
    "Investor registration begins at 8:00 a.m. ET.",
    "Example will post registration details at 8:00 a.m. ET.",
    "The dial-in link will be available before the conference call at 8:00 a.m. ET.",
    "Example will release results and hold a Q&A session at 8:00 a.m. ET.",
    "Example will issue a press release about dividends prior to the opening bell.",
    "A press release announcing the dividend will be issued before the opening bell.",
    "The earnings presentation will be available after the closing bell.",
    "Example will post an earnings slide deck at 7 a.m. ET.",
    "Example will release earnings with a Q&A session after the closing bell.",
    "Example will release earnings with a question-and-answer session before the opening bell.",
    "Example will issue fourth quarter earnings after the closing bell on February 2, 2027.",
    "Example will announce earnings in the morning.",
    "Example will announce earnings near the closing bell.",
    "Example will release its earnings no earlier than the opening bell.",
    "Example will not release earnings before the opening bell.",
    "Example will issue results after the close of registration.",
    "Example will release earnings before the start of trading in Tokyo.",
])
def test_nonrelease_or_ambiguous_timing_cannot_supply_a_session(detail):
    parsed = extract_earnings_announcement(
        "Example will report third quarter results on November 3, 2026. " + detail,
        published_on=date(2026, 10, 23),
    )

    assert parsed == {"date": "2026-11-03", "timing": "unknown"}


@pytest.mark.parametrize("phrase", ["after the closing bell", "at 5:00 p.m. ET", "at 11 a.m. ET"])
@pytest.mark.parametrize("filler", ["", "Read the investor notice online. " * 12], ids=["near", "far"])
def test_conflicting_release_phrase_or_clock_leaves_session_unknown(phrase, filler):
    parsed = extract_earnings_announcement(
        "Example will post earnings prior to the opening bell on November 3, 2026. "
        + filler + f"Results will be released {phrase} on November 3, 2026.",
        published_on=date(2026, 10, 23),
    )

    assert parsed == {"date": "2026-11-03", "timing": "unknown", "timing_conflict": True}


@pytest.mark.parametrize("details", [
    "The dividend is payable on January 21, 2027 to shareholders of record as of January 6, 2027.",
    "The dividend is payable January 21, 2027 to shareholders of record at the close of business on January 6, 2027.",
    "The dividend will be paid on January 21, 2027 to stockholders of record on January 6, 2027.",
    "Example will pay a $0.20 dividend on January 21, 2027.",
    "Example will pay a quarterly dividend of $0.20 per share on January 21, 2027.",
    "The company will pay its dividend on Thursday, January 21, 2027 to holders of record on January 6, 2027.",
    "The record date is January 6, 2027 and the payment date is January 21, 2027.",
])
def test_dividend_dates_in_reported_results_are_not_future_earnings(details):
    assert _announcement_from_article(
        provider="twelvedata_press_release", title="Match Group Announces Third Quarter Results",
        body=details, published_on=date(2026, 11, 2), official=True, url=None,
    ) is None


def test_dividend_dates_do_not_displace_a_separately_scheduled_release():
    assert extract_earnings_announcement(
        "The dividend is payable on January 21, 2027 to shareholders of record on January 6, 2027. "
        "Example will report its fourth quarter results after market close on February 2, 2027.",
        published_on=date(2026, 12, 15),
    ) == {"date": "2027-02-02", "timing": "amc"}


def test_joint_earnings_and_dividend_announcement_is_still_a_release():
    assert extract_earnings_announcement(
        "Example will announce earnings and its dividend on January 6, 2027 before market open.",
        published_on=date(2026, 12, 15),
    ) == {"date": "2027-01-06", "timing": "bmo"}


@pytest.mark.parametrize("statement,expected", [
    ("Its third-quarter earnings release is scheduled for 8:00 a.m. ET.", "bmo"),
    ("The quarterly earnings press release will cross the wire at approximately 1:05 p.m. PST.", "amc"),
    ("Example will issue its earnings release and supplemental materials at 6:20 a.m. ET.", "bmo"),
    ("Example will release its financial results and supplemental materials before market open.", "bmo"),
    ("Example will report earnings after the market has closed in London.", "unknown"),
])
def test_release_clock_is_distinct_from_foreign_market_hours(statement, expected):
    parsed = extract_earnings_announcement(
        "Example will announce its quarterly earnings on November 3, 2026. " + statement,
        published_on=date(2026, 10, 23),
    )
    assert parsed["timing"] == expected


@pytest.mark.parametrize("statement", [
    "Results will be published at 11 a.m. ET.",
    "Results will be published before the opening bell. Earnings will be issued after the closing bell.",
])
def test_conflicting_release_evidence_vetoes_earlier_confirmation(statement):
    article = _announcement_from_article(
        provider="twelvedata_press_release", title="Example to Report Third Quarter 2026 Results",
        body="Example will report its quarterly earnings on November 3, 2026. " + statement,
        published_on=date(2026, 10, 23), official=True, url=None,
    )
    prior = {"date": "2026-11-03", "timing": "bmo", "confidence": "confirmed"}
    decision = choose_canonical_event(current=None, baseline=prior, structured_votes=[], announcements=[article])
    assert decision["timing"] == "unknown"
    assert not decision["timing_sources"]
