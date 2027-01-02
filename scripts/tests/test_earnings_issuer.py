"""Exercise GlobeNewswire discovery using the public RSS and NewsArticle formats."""

from datetime import date, datetime, timezone
import json

import pytest

import earnings_issuer
from earnings_issuer import ISSUER_FEEDS, fetch_issuer_announcements


TODAY = date(2027, 1, 2)
URL = "https://www.globenewswire.com/news-release/2026/12/31/1234567/0/en/example-bank-earnings.html"
TITLE = "Example Bank Announces Fourth Quarter 2026 Earnings Conference Call"
FEED = f"""<rss version="2.0"><channel xmlns:dc="http://dublincore.org/documents/dcmi-namespace/">
<item><link>{URL}</link><title>{TITLE}</title>
<category domain="https://www.globenewswire.com/rss/stock">Nasdaq:EXBK</category>
<dc:contributor>Example Bank</dc:contributor><dc:identifier>1234567</dc:identifier>
<pubDate>Thu, 31 Dec 2026 18:30 GMT</pubDate>
<description>Example Bank will report results before the market opens January 26, 2027.</description>
</item></channel></rss>""".encode()
ARTICLE = {
    "@type": "NewsArticle", "url": URL, "headline": TITLE, "datePublished": "2026-12-31T18:30:00Z",
    "author": {"@type": "Organization", "name": "Example Bank"},
    "publisher": {"@type": "Organization", "name": "GlobeNewswire"},
}
RELEASE = "Fourth quarter results will be released after the market closes on January 25, 2027."
CALL = "Example Bank (Nasdaq Global Market: EXBK) will host a call on January 26, 2027 at 9:00 a.m. Eastern Time."


@pytest.fixture(autouse=True)
def observation_time(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return datetime(2027, 1, 2, 12, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(earnings_issuer, "datetime", Clock)


def _page(release=RELEASE, *, lead=CALL, **metadata):
    return f"""<html><head>
    <script type="application/ld+json">{json.dumps({**ARTICLE, **metadata})}</script></head><body>
    <div itemprop="articleBody"><p>{lead}</p>
    <p>{release}</p></div>
    <p>Example Bank will release results before market open January 25, 2027.</p></body></html>""".encode()


def _discover(page, feed=FEED, second=FEED, names=None, today=TODAY):
    requests = []
    responses = {ISSUER_FEEDS[0]: feed, ISSUER_FEEDS[1]: second, URL: page}

    def fetch(url):
        requests.append(url)
        return responses[url]

    rows, meta = fetch_issuer_announcements(
        ["EXBK"], today=today, company_names={"EXBK": "Example Bank"} if names is None else names, fetch=fetch,
    )
    return rows, meta, requests


def test_duplicate_feeds_use_one_verified_article_and_ignore_call_snippet_and_page_chrome():
    rows, meta, requests = _discover(_page())
    assert rows == [{
        "symbol": "EXBK", "provider": "issuer_press_release", "official": True, "direct": True,
        "published_on": "2026-12-31", "date": "2027-01-25", "timing": "amc",
        "title": TITLE, "url": URL, "fiscal_q": "Q4", "fiscal_year": 2026,
    }]
    assert requests.count(URL) == 1
    assert meta["status"] == "ok" and meta["candidates"] == meta["articles"] == 1


def test_release_clock_can_precede_its_date():
    rows, _, _ = _discover(_page("Example Bank will report earnings at 7:15 a.m. Eastern Time on January 25, 2027."))
    assert [(row["date"], row["timing"]) for row in rows] == [("2027-01-25", "bmo")]


@pytest.mark.parametrize("release,day", [
    ("Example Bank will release fourth quarter and full year 2026 earnings results after the market closes "
     "on Tuesday, January 19, 2027, and host a conference call on Wednesday, January 20, 2027, "
     "at 10:00 a.m. CST.", "2027-01-19"),
    ("Example Bank will report its fourth quarter results after the U.S. trading session market close "
     "on Thursday, January 28, 2027. Management will host a conference call on Friday, "
     "January 29, 2027 at 9:00 a.m. ET.", "2027-01-28"),
])
def test_after_close_release_is_dated_separately_from_the_next_day_call(release, day):
    rows, _, _ = _discover(_page(release, lead="Example Bank (Nasdaq: EXBK) announced its schedule."))
    assert [(row["date"], row["timing"]) for row in rows] == [(day, "amc")]


@pytest.mark.parametrize("minute,second", [("12:01", "00"), ("12:00", "10")])
def test_future_publication_is_excluded_even_on_the_observation_day(minute, second):
    url = URL.replace("2026/12/31", "2027/01/02")
    feed = FEED.replace(URL.encode(), url.encode()).replace(
        b"Thu, 31 Dec 2026 18:30", f"Sat, 02 Jan 2027 {minute}".encode(),
    )
    pages = {**dict.fromkeys(ISSUER_FEEDS, feed),
             url: _page(url=url, datePublished=f"2027-01-02T{minute}:{second}Z")}
    rows, _ = fetch_issuer_announcements(
        ["EXBK"], today=TODAY, company_names={"EXBK": "Example Bank"}, fetch=pages.get,
    )
    assert not rows


def test_publication_day_is_not_a_forward_schedule():
    page = _page("Results will be released after the close on December 31, 2026.")
    assert _discover(page, today=date(2026, 12, 31))[0] == []


@pytest.mark.parametrize("release", [
    "", "Results will be released on January 25, 2027.",
    "Results will be released after the market closes.",
    "Results will be released before market open on December 31, 2026.",
    "Results will be released before market open on January 1, 2027.",
    "Results will be released after the market closes and management will host a call on January 26, 2027.",
    "Results will be released after the market closes, and host a conference call on January 26, 2027.",
    "Results will be released after the Canadian trading session market close on January 25, 2027.",
    "Results will be released January 25, 2027 after the market closes in Toronto.",
    "Results will be released after market close, with a January 26, 2027 conference call.",
    "The report will be discussed January 26, 2027 and results will be released after the close.",
    RELEASE + " The bank will report earnings before market open on January 27, 2027.",
])
def test_only_explicit_future_release_dates_with_their_own_session_qualify(release):
    assert _discover(_page(release))[0] == []


@pytest.mark.parametrize("page", [
    _page(url=URL + "?other"), _page(headline="Unrelated bank announcement"),
    _page(datePublished="2026-12-30T18:30:00Z"), _page(author={"name": "Other Bank"}),
    _page(dateModified="2027-01-02T12:01:00Z"),
    _page(publisher={"name": "Unrelated Publisher"}),
    _page().replace(b"EXBK", b"OTHER"), _page().split(b"</div>")[0],
    _page().replace(b"</body>", b'<div itemprop="articleBody">Another story</div></body>'),
])
def test_full_article_must_match_feed_identity_and_contain_one_complete_body(page):
    assert _discover(page)[0] == []


@pytest.mark.parametrize("feed", [
    FEED.replace(b"Nasdaq:EXBK", b"Nasdaq:OTHER"),
    FEED.replace(b"Nasdaq:EXBK", b"TSX:EXBK"),
    FEED.replace(b"<dc:identifier>", b'<category domain="https://www.globenewswire.com/rss/stock">'
                 b'NYSE:OTHER</category><dc:identifier>'),
    FEED.replace(b"Example Bank", b"Other Bank"),
    FEED.replace(b"31 Dec 2026", b"31 Dec 2027"),
    FEED.replace(b".com/news-release/", b".com.evil.example/news-release/"),
    FEED.replace(b".html", b".html?redirect=other"),
    FEED.replace(b"/en/", b"/en/../"),
])
def test_feed_identity_and_url_are_checked_before_fetching_an_article(feed):
    rows, _, requests = _discover(_page(), feed, feed)
    assert rows == [] and requests == list(ISSUER_FEEDS)


def test_ticker_tag_alone_does_not_identify_the_issuer():
    for names in ({}, {"EXBK": "Unrelated Bank"}):
        rows, _, requests = _discover(_page(), names=names)
        assert not rows and URL not in requests


@pytest.mark.parametrize("bad_feed", [None, b"<rss>", b"<html/>", b"<!DOCTYPE rss>" + FEED])
def test_unavailable_or_invalid_feeds_cannot_supply_evidence(bad_feed):
    rows, meta, _ = _discover(_page(), bad_feed, bad_feed)
    assert not rows and meta["status"] == "error"
    rows, meta, _ = _discover(_page(), bad_feed)
    assert len(rows) == 1 and meta["status"] == "partial"


def test_failed_full_article_cannot_fall_back_to_feed_description():
    rows, meta, _ = _discover(None)
    assert rows == [] and meta["status"] == "partial"


@pytest.mark.parametrize("statement", [
    "The company was scheduled to release earnings January 25, 2027 after market close.",
    RELEASE + " The release was withdrawn.",
    RELEASE + " The bank will report earnings before market open on January 25, 2027.",
])
def test_conflict_supplies_only_a_veto_with_its_publication_date(statement):
    rows, _, _ = _discover(_page(statement))
    assert len(rows) == 1
    assert rows[0]["published_on"] == "2026-12-31" and rows[0]["date"] is None
    assert rows[0]["timing_conflict"] and rows[0]["timing"] == "unknown"


def test_feed_counts_distinguish_empty_listings_from_failed_lookups():
    _, meta, _ = _discover(_page(), b"<rss><channel/></rss>", b"invalid")
    assert meta["feed_items"] == [0, None]
    assert meta["status"] == "partial"
    _, meta, _ = _discover(_page())
    assert meta["feed_items"] == [1, 1]
    assert meta["candidates"] == 1 and meta["articles"] == 1


def test_issuer_feed_benchmark_requires_no_credentials_or_vendor_calls():
    from pathlib import Path
    import yaml

    workflow = yaml.safe_load((Path(__file__).resolve().parents[2] /
                               ".github/workflows/earnings-provider-benchmark.yml").read_text())
    steps = workflow["jobs"]["benchmark"]["steps"]
    probe = next(s for s in steps if "python scripts/earnings_issuer.py" in s.get("run", ""))
    assert probe["if"] == "inputs.mode == 'issuer-feeds'" and "env" not in probe
    assert "provider_market_hours.py --run-shell" in probe["shell"]
    admit = next(s for s in steps if "--admit" in s.get("run", ""))
    assert "issuer-feeds" in admit["if"] and steps.index(admit) < steps.index(probe)
    for step in steps:
        if "secrets." in str(step):
            assert step["if"] in {"inputs.mode == 'providers'", "inputs.mode == 'reporting-gaps'"}
