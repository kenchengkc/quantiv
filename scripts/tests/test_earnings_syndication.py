"""Exercise the FinancialContent GlobeNewswire listing and syndicated release together."""

from datetime import date
import json

import pytest

from earnings_syndication import fetch_syndicated_announcements


BASE = "https://markets.financialcontent.com/stocks"
FEED = BASE + "/news/provider/gnwcq"
URL = BASE + "/article/gnwcq-2026-12-30-example-bank-announces-earnings-release"
TITLE = "Example Bank Announces Fourth Quarter 2026 Earnings Release"
AUTHOR = f'<a href="{BASE}/news/publisher/example%20bank" itemprop="author">Example Bank</a>'
WIRE = f'<a href="{FEED}" itemprop="publisher">GlobeNewswire</a>'
STOCK = f'<a href="{BASE}/quote?Symbol=537%3A1841467">EXBK</a>'
LISTING = (f'<a href="{URL}">{TITLE}</a><div itemprop="datePublished">December 30, 2026</div>'
           f'{AUTHOR}{WIRE}{STOCK}')
RELEASE = ("Example Bank (NASDAQ Capital Market: EXBK) will release fourth quarter financial results "
           "before the market opens on Thursday, January 21, 2027.")
CALL = "Management will host a conference call on Friday, January 22, 2027 at 9:00 a.m. ET."


def article(statement=RELEASE, **metadata):
    node = {"@type": "NewsArticle", "headline": TITLE, "datePublished": "2026-12-30T13:30:00.000Z",
            "dateModified": "2026-12-30T13:30:00.000Z", "mainEntityOfPage": {"@type": "WebPage", "@id": URL}}
    return (f'<script type="application/ld+json">{json.dumps({**node, **metadata})}</script>'
            f'{AUTHOR} via {WIRE}<div itemprop="articleBody"><article><p>'
            f'DENVER, Dec. 30, 2026 (GLOBE NEWSWIRE) -- {statement} {CALL}</p></article></div>'
            f'<aside>{RELEASE}</aside>')


def discover(pages, seen=()):
    calls = []

    def fetch(url):
        calls.append(url)
        document = pages[url]
        return document.encode() if document is not None else None

    rows, meta = fetch_syndicated_announcements(
        ["EXBK"], today=date(2027, 1, 2), company_names={"EXBK": "Example Bank"},
        fetch=fetch, seen_urls=set(seen),
    )
    return rows, meta, calls


def test_syndicated_release_is_one_direct_notice_even_across_pages():
    next_page = FEED + "?CurrentPage=1"
    rows, meta, calls = discover({
        FEED: f'<a href="{next_page}">Next &gt;</a>' + LISTING, next_page: LISTING, URL: article(),
    })
    assert calls.count(URL) == 1 and calls[0] == FEED and next_page in calls
    assert len(rows) == 1
    assert {key: rows[0][key] for key in ("provider", "symbol", "url", "official", "direct", "date", "timing")} == {
        "provider": "issuer_press_release", "symbol": "EXBK", "url": URL,
        "official": False, "direct": True, "date": "2027-01-21", "timing": "bmo",
    }
    assert meta["feed_items"] == [1, 1] and meta["status"] == "ok"
    assert meta["candidates"] == meta["articles"] == meta["evidence"] == 1
    assert CALL not in json.dumps([rows, meta])


def test_seen_articles_and_arbitrary_pagination_are_never_fetched():
    links = [FEED + "?CurrentPage=2", FEED + "?CurrentPage=1&x=2", "https://other.example/?CurrentPage=1"]
    listing = LISTING + "".join(f'<a href="{link}">Next &gt;</a>' for link in links)
    rows, _, calls = discover({FEED: listing}, seen=[URL])
    assert not rows and calls == [FEED]


def test_pagination_is_bounded_even_when_more_pages_are_advertised():
    pages = {}
    for index in range(8):
        link = FEED + f"?CurrentPage={index + 1}"
        pages[FEED + (f"?CurrentPage={index}" if index else "")] = LISTING + f'<a href="{link}">Next &gt;</a>'
    _, _, calls = discover(pages, seen=[URL])
    assert calls == list(pages)


def test_missing_feed_is_distinct_from_an_empty_search():
    rows, meta, calls = discover({FEED: None})
    assert not rows and calls == [FEED]
    assert meta["feed_items"] == [None] and meta["status"] == "error"


@pytest.mark.parametrize("listing", [
    LISTING.replace(URL, "https://other.example/stocks/article/gnwcq-2026-12-30-example"),
    LISTING.replace(URL, URL + "?next=1"), LISTING.replace(URL, URL.replace("gnwcq", "bizwire")),
    LISTING.replace(AUTHOR, AUTHOR.replace("Example Bank", "Other Company")),
    LISTING.replace(WIRE, WIRE.replace("GlobeNewswire", "Other Wire")),
    LISTING.replace(STOCK, STOCK.replace("EXBK", "OTHER")),
    LISTING + STOCK.replace("1841467", "12345").replace("EXBK", "OTHER"),
    LISTING.replace(TITLE, TITLE.replace("Example Bank", "Other Company")),
])
def test_only_attributed_listings_can_trigger_a_request(listing):
    rows, _, calls = discover({FEED: listing})
    assert not rows and calls == [FEED]


@pytest.mark.parametrize("body", [
    article().replace(AUTHOR, AUTHOR.replace("Example Bank", "Other Company")),
    article().replace(WIRE, WIRE.replace(FEED, "https://other.example")),
    article(mainEntityOfPage={"@id": URL + "-other", "@type": "WebPage"}),
    article(headline=TITLE + " (correction)"), article(datePublished="2026-12-29T13:30:00Z"),
    article().replace("Dec. 30, 2026", "Dec. 29, 2026"),
    article() + '<div itemprop="articleBody">Another release</div>',
    article(RELEASE.replace("EXBK", "OTHER")), article(RELEASE + " Other Company (NYSE: OTHER)."),
    article("Example Bank (NASDAQ: EXBK) will discuss financial results on January 22, 2027."),
    article("Example Bank (NASDAQ: EXBK) will pay a dividend after the market closes on January 21, 2027."),
])
def test_unverified_or_unrelated_content_cannot_supply_a_session(body):
    rows, _, calls = discover({FEED: LISTING, URL: body})
    assert not rows and calls == [FEED, URL]


@pytest.mark.parametrize(("listing", "expected"), [
    (LISTING, "amc"), (LISTING.replace(STOCK, ""), "amc"),
    (LISTING.replace(AUTHOR, AUTHOR.replace("Example Bank", "Other Company")), "unknown"),
    (LISTING.replace(STOCK, STOCK.replace("EXBK", "OTHER")), "unknown"),
])
def test_ticker_search_resolves_the_wire_session_without_a_second_request_or_vote(monkeypatch, listing, expected):
    import earnings_press_releases as public

    calls = []

    def fetch(url):
        calls.append(url)
        body = RELEASE.replace("before the market opens", "after the U.S. trading session market close")
        return 200, article(body) if url == URL else listing, None

    monkeypatch.setattr(public, "_fetch_html", fetch)
    known, meta = public.fetch_public_announcements(
        "EXBK", today=date(2027, 1, 2), company_name="Example Bank",
    )
    extra, _, _ = discover({FEED: LISTING}, seen=meta["article_urls"])
    assert calls.count(URL) == 1 and extra == []
    assert [(row["timing"], row["official"]) for row in known] == [(expected, False)]
