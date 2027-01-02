"""Point-in-time SEC earnings schedules, including release exhibits."""
from datetime import datetime, timezone
import json

import pytest

from earnings_sec import fetch_sec_announcements


NOW = datetime(2027, 1, 2, 8, tzinfo=timezone.utc)
SYMBOL = "ABC"
NAME = "Abacus Systems"
FILINGS = "https://data.sec.gov/submissions/CIK0000001234.json"
BASE = "https://www.sec.gov/Archives/edgar/data/1234/000000123426000005/"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
TITLE = "Abacus Systems Announces Date of Fourth Quarter and Full Year 2026 Earnings Release"
SCHEDULE = ("Abacus Systems (NYSE: ABC) will release its fourth quarter and full year 2026 financial results "
            "before the market opens on Thursday, January 21, 2027.")
CALL = "The call will be held at 10:00 a.m. ET on January 22, 2027."


def run(*, statement=SCHEDULE, title=TITLE, filed="2026-12-31", accepted="2026-12-31T17:50:13Z",
        symbol=SYMBOL, cik="0000001234", mapping=None, form="8-K", items="8.01,9.01", exhibit="release.htm",
        doc_type="EX-99.1", primary="report.htm", body=None, unavailable=None, published="December 30, 2026",
        intro=None):
    recent = dict(form=form, items=items, filingDate=filed, acceptanceDateTime=accepted,
                  primaryDocument=primary, accessionNumber="0000001234-26-000005")
    data = {"cik": cik, "name": NAME, "tickers": [symbol],
            "filings": {"recent": {k: [v] for k, v in recent.items()}}}
    if body is None:
        body = f'Item 8.01. {CALL} <a href="{exhibit}">Press release</a>'
    if intro is None:
        intro = f"<h2>{title}</h2>"
    pages = {
        TICKERS: json.dumps(mapping if mapping is not None else {"0": {"ticker": SYMBOL, "cik_str": 1234}}),
        FILINGS: json.dumps(data),
        BASE + "report.htm": f"<html><body>{body}</body></html>",
        BASE + "release.htm": (f"<DOCUMENT>\n<TYPE>{doc_type}\n<SEQUENCE>2\n<TEXT>\n"
                               f"<html><body>{intro}<p>Boston, Mass., {published} – "
                               f"{statement} {CALL}</p></body></html></TEXT></DOCUMENT>"),
    }
    calls = []

    def fetch(url):
        calls.append(url)
        return None if unavailable and url == BASE + unavailable else pages[url].encode()

    rows, status = fetch_sec_announcements([SYMBOL], now=NOW, fetch=fetch)
    return rows, status, calls


def test_exhibit_uses_dated_release_not_the_filing_or_next_day_call():
    rows, status, calls = run()
    assert calls == [TICKERS, FILINGS, BASE + "report.htm", BASE + "release.htm"]
    assert len(rows) == 1
    row = rows[0]
    assert (row["symbol"], row["date"], row["timing"]) == (SYMBOL, "2027-01-21", "bmo")
    assert (row["published_on"], row["filed_on"], row["observed_on"]) == ("2026-12-30", "2026-12-31", "2027-01-02")
    assert (row["provider"], row["url"], row["official"]) == ("sec_filing", BASE + "release.htm", True)
    assert row["fiscal_q"] == "Q4" and row["fiscal_year"] == 2026
    assert status[SYMBOL]["status"] == "ok"
    assert CALL not in json.dumps([rows, status])


CONTACTS = ("<div><table><tr><td>Contacts:</td></tr><tr><td>Abacus Systems</td></tr>"
            "<tr><td>Example Contact</td><td>555-010-1234</td></tr></table></div>")


def test_contact_table_cannot_supply_identity_or_leak_into_the_exhibit_headline():
    rows, attempts, _ = run(intro=CONTACTS + f"<div><font>{TITLE}</font></div>")
    assert rows[0]["title"] == TITLE
    assert "555-010-1234" not in json.dumps([rows, attempts])


@pytest.mark.parametrize("intro", [
    CONTACTS + f"<div>{TITLE.replace(NAME, 'Another Company')}</div>",
    CONTACTS + f"<h2>{TITLE}</h2><div>{TITLE}</div>",
    f"<div>Contacts: Example Contact 555-010-1234 {TITLE}</div>",
    CONTACTS + f"<div>{TITLE} 555-010-1234</div>",
    CONTACTS + f"<div>{TITLE} contact@example.org</div>",
])
def test_ambiguous_contact_prefaces_do_not_confirm_an_exhibit(intro):
    assert not run(intro=intro)[0]


def test_contact_ticker_cannot_stand_in_for_the_issuer_in_the_release():
    intro = CONTACTS.replace(NAME, "Abacus Systems (NYSE: ABC)") + f"<h2>{TITLE}</h2>"
    assert not run(intro=intro, statement=SCHEDULE.replace(" (NYSE: ABC)", ""))[0]


def test_globe_newswire_dateline_requires_an_explicit_date_and_matching_ticker():
    published = "December 30, 2026 (GLOBE NEWSWIRE)"
    rows, _, _ = run(published=published)
    assert rows[0]["published_on"] == "2026-12-30"
    assert not run(published=published, statement=SCHEDULE.replace("ABC", "DEF"))[0]
    assert not run(published=published, statement=SCHEDULE.replace(" (NYSE: ABC)", ""))[0]
    assert not run(published="December 30 (GLOBE NEWSWIRE)")[0]
    assert not run(published="December 30, 2026 (Other)")[0]


@pytest.mark.parametrize("kwargs", [
    {"statement": CALL}, {"statement": SCHEDULE.replace("ABC", "DEF")},
    {"statement": SCHEDULE.replace("before the market opens", "")},
    {"statement": SCHEDULE.replace("January 21, 2027", "December 15, 2026")},
    {"statement": "The dividend is payable on January 21, 2027 after market close."},
    {"published": "January 1, 2027"}, {"published": ""}, {"published": "December 30"},
    {"title": TITLE.replace(NAME, "Another Company")}, {"doc_type": "EX-10.1"},
    {"title": "Abacus Systems Announces Fourth Quarter Results"},
])
def test_unverified_ambiguous_and_unrelated_exhibits_are_rejected(kwargs):
    assert not run(**kwargs)[0]


@pytest.mark.parametrize("kwargs", [
    {"symbol": "DEF"}, {"cik": "4321"}, {"items": "5.02,9.01"}, {"form": "10-Q"},
    {"accepted": "2027-01-02T09:00:00Z"}, {"accepted": "bad"}, {"accepted": "2026-12-30"},
    {"filed": "2027-01-03"}, {"filed": "2026-09-01"}, {"primary": "../other.htm"},
    {"primary": "http://other.example/"}, {"primary": "report.htm?q=1"},
])
def test_only_verified_recent_filings_can_trigger_document_requests(kwargs):
    rows, _, calls = run(**kwargs)
    assert not rows and calls == [TICKERS, FILINGS]


def test_ambiguous_ticker_cannot_supply_an_issuer():
    rows, _, calls = run(mapping={str(k): {"ticker": SYMBOL, "cik_str": k} for k in (1, 2)})
    assert not rows and calls == [TICKERS]


@pytest.mark.parametrize("link", ["../other.htm", "//other.example/release.htm", "other.htm?token=value", "%2e%2e/a.htm"])
def test_exhibit_cannot_leave_the_filing_directory(link):
    rows, _, calls = run(exhibit=link)
    assert not rows and len(calls) == 3


def test_non_json_provider_response_does_not_create_evidence():
    rows, status = fetch_sec_announcements(["ABC"], now=NOW, fetch=lambda _: b"<html>Unavailable</html>")
    assert not rows
    assert not status or status["ABC"]["status"] == "error"


@pytest.mark.parametrize("statement", [
    "Abacus Systems will release results January 21, 2027 after the market closes in Tokyo.",
    "Abacus Systems will release results January 21, 2027 before the market opens in London.",
    "Abacus Systems will not release results January 21, 2027 before the market opens.",
])
def test_non_us_and_negated_sessions_cannot_confirm_a_release(statement):
    assert not run(statement=statement)[0]


@pytest.mark.parametrize("statement", [
    "Abacus Systems was scheduled to release results before market open January 21, 2027. "
    "The release has been postponed. A new date will be announced.",
    "Abacus Systems previously planned to release results before market open January 21, 2027. "
    "Results will now be released on January 25, 2027.",
    SCHEDULE + " The above release is canceled.",
    SCHEDULE + " Results will be released after the market closes.",
])
def test_disputes_supply_no_release_date_or_session(statement):
    rows = run(statement=statement)[0]
    assert len(rows) == 1 and rows[0]["date"] is None
    assert rows[0]["timing_conflict"] and rows[0]["timing"] == "unknown"


def test_an_incomplete_filing_cannot_hide_an_unread_revision():
    links = '<a href="release.htm">99.1</a><a href="update.htm">99.2</a>'
    rows, attempts, calls = run(body=links, unavailable="update.htm")
    assert len(calls) == 5 and attempts[SYMBOL]["status"] == "partial"
    assert not rows


def test_newer_withdrawal_blocks_an_older_release_across_both_sources():
    from datetime import date
    import pandas as pd
    from reconcile_earnings_calendar import reconcile_calendar

    prior = run()[0][0]
    notice = "The previously scheduled January 21, 2027 release has been postponed."
    rows, _, _ = run(statement=notice, published="December 31, 2026",
                     title="Abacus Systems Announces Postponement of Fourth Quarter Earnings Release")
    assert len(rows) == 1 and rows[0]["date"] is None
    assert rows[0]["timing_conflict"] and rows[0]["timing"] == "unknown"
    raw = pd.DataFrame([{"act_symbol": SYMBOL, "date": "2027-01-21", "source": "dolthub"}])
    for provider in ("sec_filing", "issuer_press_release"):
        release = {**prior, "provider": provider}
        baseline = raw
        for day in (2, 3):
            baseline, report = reconcile_calendar(
                raw, baseline, start=date(2027, 1, day), end=date(2027, 2, 1), structured_votes=[],
                announcements_by_symbol={}, discoveries_by_symbol={SYMBOL: [release] + (rows if day == 2 else [])},
            )
            assert baseline.iloc[0]["timing"] == "unknown"
            assert "discovery" not in report["decisions"][SYMBOL]


def test_sec_copy_of_wire_release_uses_same_explicit_us_market_boundary():
    statement = ("Abacus Systems (NYSE: ABC) will report its fourth quarter results after the U.S. "
                 "trading session market close on Thursday, January 21, 2027.")
    rows, _, _ = run(statement=statement)
    assert [(event["date"], event["timing"]) for event in rows] == [("2027-01-21", "amc")]
    assert not run(statement=statement.replace("U.S.", "Canadian"))[0]
