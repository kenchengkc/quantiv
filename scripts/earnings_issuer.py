"""Find explicitly scheduled issuer releases through GlobeNewswire's public feeds."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import re
from typing import Any, NamedTuple
from xml.etree import ElementTree

from earnings_press_releases import ISSUER_TICKER, _ReleaseHTML, _schedules_release


ISSUER_FEEDS = (
    "https://www.globenewswire.com/RssFeed/subjectcode/89-Conference%20Calls%202f%20Webcasts"
    "/feedTitle/GlobeNewswire%20-%20Conference%20Calls,%20Webcasts",
    "https://www.globenewswire.com/RssFeed/subjectcode/13-Earnings%20Releases%20and%20Operating%20Results"
    "/feedTitle/GlobeNewswire%20-%20Earnings%20Releases%20and%20Operating%20Results",
)
_DC = "{http://dublincore.org/documents/dcmi-namespace/}"
_ARTICLE_URL = re.compile(
    r"https://www\.globenewswire\.com/news-release/(20[0-9]{2}/[0-9]{2}/[0-9]{2})/"
    r"([0-9]+)/[0-9]+/en/[a-zA-Z0-9-]+\.html"
)


class _Listing(NamedTuple):
    symbol: str
    title: str
    issuer: str
    published: datetime
    url: str


def _feed_items(payload: bytes | None) -> list[ElementTree.Element] | None:
    if not payload or b"<!DOCTYPE" in payload or b"\0" in payload:
        return None
    try:
        root = ElementTree.fromstring(payload.decode("utf-8"))
    except (ElementTree.ParseError, UnicodeError):
        return None
    if root.tag != "rss" or len(root.findall("channel")) != 1:
        return None
    return root.findall("channel/item")


def _read_feeds(fetch: Callable[[str], bytes | None]) -> tuple[list[ElementTree.Element], list[int | None]]:
    items = []
    counts = []
    for url in ISSUER_FEEDS:
        feed = _feed_items(fetch(url))
        counts.append(len(feed) if feed is not None else None)
        if feed:
            items.extend(feed)
    return items, counts


def _listing(item: ElementTree.Element, names: dict[str, str], today: date) -> _Listing | None:
    from reconcile_earnings_calendar import headline_mentions_company, is_direct_earnings_announcement_title

    stocks = item.findall("category[@domain='https://www.globenewswire.com/rss/stock']")
    tickers = {match[1] for tag in stocks if (match := re.fullmatch(
        r"(?:Nasdaq|NYSE):([A-Z][A-Z0-9.-]{0,9})", tag.text or "",
    ))}
    if len(tickers) != 1:
        return None
    symbol = tickers.pop()
    name = names.get(symbol)
    title = " ".join(item.findtext("title", "").split())
    issuer = item.findtext(_DC + "contributor", "").strip()
    if (not name or not is_direct_earnings_announcement_title(title) or not _schedules_release(title)
            or not headline_mentions_company(issuer, symbol, name)
            or not headline_mentions_company(title, symbol, name)):
        return None
    url = item.findtext("link", "")
    match = _ARTICLE_URL.fullmatch(url)
    if not match or match[2] != item.findtext(_DC + "identifier"):
        return None
    try:
        published = parsedate_to_datetime(item.findtext("pubDate", ""))
        if published.tzinfo is None:
            return None
        published = published.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
    if published.strftime("%Y/%m/%d") != match[1] or not today - timedelta(days=120) <= published.date() <= today:
        return None
    return _Listing(symbol, title, issuer, published, url)


def read_article(
    payload: bytes, *, title: str, symbol: str, today: date, now: datetime,
) -> tuple[_ReleaseHTML, dict, datetime, str] | None:
    """Require a complete article, a matching issuer and a point-in-time publication."""
    page = _ReleaseHTML()
    try:
        page.feed(payload.decode("utf-8"))
        page.close()
    except (ValueError, AssertionError, RecursionError):
        return None
    articles = [node for node in page.metadata if node.get("@type") == "NewsArticle"]
    if len(articles) != 1 or page.body_count != 1 or page._body_depth is not None:
        return None
    article = articles[0]
    if article.get("headline") != title:
        return None
    try:
        published = datetime.fromisoformat(str(article.get("datePublished")))
        modified = datetime.fromisoformat(str(article.get("dateModified", article.get("datePublished"))))
    except ValueError:
        return None
    if (not published.tzinfo or not modified.tzinfo or not published <= modified <= now
            or modified.astimezone(timezone.utc).date() > today):
        return None
    body = " ".join("".join(page.body).split())
    if {ticker.upper() for ticker in ISSUER_TICKER.findall(body)} != {symbol}:
        return None
    return page, article, published, body


def _verified_body(payload: bytes, listing: _Listing, *, today: date, now: datetime) -> str | None:
    result = read_article(payload, title=listing.title, symbol=listing.symbol, today=today, now=now)
    if not result:
        return None
    _, article, published, body = result
    author, publisher = article.get("author"), article.get("publisher")
    if (not isinstance(author, dict) or author.get("name") != listing.issuer
            or not isinstance(publisher, dict) or publisher.get("name") != "GlobeNewswire"
            or article.get("url") != listing.url
            or published.replace(second=0, microsecond=0) != listing.published):
        return None
    return body


def _explicit_schedule(body: str, event: dict[str, Any], published: date) -> bool:
    from reconcile_earnings_calendar import DATE_RE, MONTH_PATTERN, WEEKDAY_PREFIX, extract_earnings_announcement

    # A dated call and an undated release in another sentence cannot establish
    # the release date. Require independent agreement within the release clause.
    schedules = set()
    for sentence in re.split(r"(?<!\b[ap]\.m)[.!?;]\s+(?=[A-Z])", body):
        clause = re.split(
            r"\band\s+(?:(?:management|it|the company)\s+)?(?:will\s+)?(?:host|hold|conduct)\b",
            sentence, maxsplit=1, flags=re.I,
        )[0]
        if not DATE_RE.search(clause) or re.search(r"\b(?:call|webcast|conference|discuss\w*)\b", clause, re.I):
            continue
        # A bare market boundary is conventional in US releases. A named
        # location or exchange must independently identify a US session.
        if re.search(
            r"\b(?:opens?|closes?|closed|markets?|trading|(?:opening|closing) bell) (?:in|on|at) "
            rf"(?!(?:the )?(?:U\.?S\.?A?|New York|NYSE|Nasdaq|{WEEKDAY_PREFIX}(?:{MONTH_PATTERN})|\d+)\b)",
            clause, re.I,
        ):
            continue
        schedule = extract_earnings_announcement(clause, published_on=published)
        if schedule and schedule["timing"] in {"bmo", "amc"}:
            schedules.add((schedule["date"], schedule["timing"]))
    return schedules == {(event["date"], event["timing"])}


def verified_schedule(*, provider: str, symbol: str, title: str, body: str, published: date,
                      today: date, url: str, official: bool = True) -> dict | None:
    """A verified withdrawal can veto older notices, never supply a session."""
    from reconcile_earnings_calendar import _announcement_from_article, is_direct_earnings_announcement_title

    if not is_direct_earnings_announcement_title(title):
        return None
    # Preserve both dates while separating a following conference call from
    # the release. Only the explicitly US trading-session phrase is equivalent.
    body = re.sub(r", and (?=host a conference call on\b)", ". And ", body, flags=re.I)
    body = re.sub(r"\bafter the U\.S\. trading session market close\b", "after the US market close", body, flags=re.I)
    event = _announcement_from_article(
        provider=provider, title=title, body=body, published_on=published, official=official, url=url,
    )
    withdrawn = any(
        re.search(r"\b(?:release|results|earnings|schedule|date|announcement)\b", sentence, re.I)
        and re.search(r"\b(?:postpone\w*|cancel\w*|withdrawn|retracted|no longer|"
                      r"(?:previously|originally|was|were) (?:planned|scheduled|expected))\b", sentence, re.I)
        for sentence in re.split(r"[.!?;]\s+(?=[A-Z])", f"{title}. {body}")
    )
    if withdrawn or (event and (event.get("timing_conflict") or event.get("supersedes_date"))):
        return {"symbol": symbol, "provider": provider, "title": title[:180], "url": url,
                "published_on": published.isoformat(), "official": official, "direct": True,
                "date": None, "timing": "unknown", "timing_conflict": True}
    if not event or event["timing"] not in {"bmo", "amc"}:
        return None
    day = date.fromisoformat(event["date"])
    if published < day and today <= day <= today + timedelta(days=120) and _explicit_schedule(body, event, published):
        return {"symbol": symbol, **event}
    return None


def fetch_issuer_announcements(
    symbols: list[str], *, today: date, company_names: dict[str, str], fetch: Callable[[str], bytes | None],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Use RSS only to locate articles. The caller owns transport and request limits."""
    now = datetime.now(timezone.utc)
    names = {symbol: company_names[symbol] for symbol in symbols if company_names.get(symbol)}
    candidates: dict[str, _Listing] = {}
    items, counts = _read_feeds(fetch) if names else ([], [])
    failures = counts.count(None)
    for item in items:
        listing = _listing(item, names, today)
        if listing and listing.published <= now:
            candidates[listing.url] = listing
    evidence = []
    articles = 0
    for listing in sorted(candidates.values(), key=lambda row: row.published, reverse=True):
        payload = fetch(listing.url)
        body = _verified_body(payload, listing, today=today, now=now) if payload else None
        if not body:
            failures += 1
            continue
        articles += 1
        event = verified_schedule(
            provider="issuer_press_release", symbol=listing.symbol, title=listing.title, body=body,
            published=listing.published.date(), today=today, url=listing.url,
        )
        if event:
            evidence.append(event)
    status = "error" if failures == len(ISSUER_FEEDS) + len(candidates) else "partial" if failures else "ok"
    return evidence, {"status": status, "feed_items": counts, "candidates": len(candidates),
                      "articles": articles, "evidence": len(evidence)}


def check_feeds() -> int:
    """Check the two public feeds on the runner without fetching articles or secrets."""
    from earnings_transport import BoundedFetch

    with BoundedFetch("issuer_press_release") as fetch:
        _, counts = _read_feeds(fetch)
    print(json.dumps({"feed_items": counts, **fetch.stats}))
    return int(None in counts)


if __name__ == "__main__":
    raise SystemExit(check_feeds())
