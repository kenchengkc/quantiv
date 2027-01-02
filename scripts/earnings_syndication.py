"""Read GlobeNewswire's public FinancialContent channel and verify syndicated releases."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
import re
from typing import NamedTuple

from earnings_issuer import read_article, verified_schedule
from earnings_press_releases import BASE_URL, _ReleaseHTML, _article_date, _schedules_release

_CHANNEL = BASE_URL + "/stocks/news/provider/gnwcq"
_PROVIDER = (_CHANNEL, "GlobeNewswire")
_STOCK = re.compile(re.escape(BASE_URL) + r"/stocks/quote\?Symbol=[0-9]+%3A[0-9]+")


class _Notice(NamedTuple):
    url: str
    title: str
    author: tuple[str, str]
    symbol: str
    day: date


def _listing(
    page: _ReleaseHTML, names: dict[str, str], today: date, *, requested_symbol: str | None = None,
) -> tuple[list[_Notice], int, set[str]] | None:
    from reconcile_earnings_calendar import headline_mentions_company, is_direct_earnings_announcement_title

    notices = []
    urls = {href for href, _ in page.links}
    articles = {url for url in urls if url.startswith(BASE_URL + "/stocks/article/gnwcq-") and _article_date(url)}
    if not articles:
        return None
    # Only a single-ticker search can omit the stock link.
    for i, (url, title) in enumerate(page.links):
        if url not in articles or i + 2 >= len(page.links):
            continue
        author, provider = page.links[i + 1:i + 3]
        symbol = requested_symbol
        if i + 3 < len(page.links) and _STOCK.fullmatch(page.links[i + 3][0]):
            symbol = page.links[i + 3][1]
            if i + 4 < len(page.links) and _STOCK.fullmatch(page.links[i + 4][0]):
                continue
        if not symbol:
            continue
        name = names.get(symbol)
        if (not name or provider != _PROVIDER
                or not author[0].startswith(BASE_URL + "/stocks/news/publisher/")
                or not headline_mentions_company(author[1], symbol, name)
                or not headline_mentions_company(title, symbol, name)
                or not is_direct_earnings_announcement_title(title) or not _schedules_release(title)):
            continue
        day = _article_date(url)
        if day and today - timedelta(days=120) <= day <= today:
            notices.append(_Notice(url, title, author, symbol, day))
    return notices, len(articles), urls


def ticker_schedule(
    listing: _ReleaseHTML, document: str, url: str, symbol: str, company_name: str, today: date,
) -> dict | None:
    """Check an already downloaded wire release without adding another vote."""
    result = _listing(listing, {symbol: company_name}, today, requested_symbol=symbol)
    if result:
        for notice in result[0]:
            if notice.url == url:
                body = _body(document.encode(), notice, today, datetime.now(timezone.utc))
                return _schedule(body, notice, today) if body else None
    return None


def _schedule(body: str, notice: _Notice, today: date) -> dict | None:
    return verified_schedule(
        provider="issuer_press_release", symbol=notice.symbol, title=notice.title, body=body,
        published=notice.day, today=today, url=notice.url, official=False,
    )


def _body(payload: bytes, notice: _Notice, today: date, now: datetime) -> str | None:
    from reconcile_earnings_calendar import DATE_RE, _candidate_date

    result = read_article(payload, title=notice.title, symbol=notice.symbol, today=today, now=now)
    if not result:
        return None
    page, metadata, published, body = result
    canonical = metadata.get("mainEntityOfPage")
    if (not isinstance(canonical, dict) or canonical.get("@id") != notice.url
            or published.astimezone(timezone.utc).date() != notice.day
            or [link for link in page.links if link[0].startswith(BASE_URL + "/stocks/news/publisher/")]
            != [notice.author] or page.links.count(_PROVIDER) != 1):
        return None
    # The publication timestamp and wire dateline must independently agree.
    dateline = DATE_RE.search(body[:200])
    if (not dateline or not dateline[3] or _candidate_date(dateline, notice.day) != notice.day
            or not re.match(r"\s*\(GLOBE NEWSWIRE\)\s*[-–—]+\s+", body[dateline.end():])):
        return None
    return body


def fetch_syndicated_announcements(
    symbols: list[str], *, today: date, company_names: dict[str, str], fetch: Callable[[str], bytes | None],
    seen_urls: set[str],
) -> tuple[list[dict], dict]:
    """Check linked channel pages once. Never retry a ticker-level lookup."""
    now = datetime.now(timezone.utc)
    names = {symbol: company_names[symbol] for symbol in symbols if company_names.get(symbol)}
    counts: list[int | None] = []
    candidates: dict[str, _Notice] = {}
    url = _CHANNEL
    while names and len(counts) < 8:
        payload = fetch(url)
        listing = _ReleaseHTML()
        try:
            listing.feed((payload or b"").decode("utf-8"))
            listing.close()
            page = _listing(listing, names, today)
        except (ValueError, AssertionError, RecursionError):
            page = None
        if page is None:
            counts.append(None)
            break
        notices, count, links = page
        counts.append(count)
        for notice in notices:
            if notice.url not in seen_urls:
                candidates[notice.url] = notice
        url = f"{_CHANNEL}?CurrentPage={len(counts)}"
        if url not in links:
            break

    articles = 0
    evidence = []
    for notice in candidates.values():
        payload = fetch(notice.url)
        body = _body(payload, notice, today, now) if payload else None
        if not body:
            continue
        articles += 1
        event = _schedule(body, notice, today)
        if event:
            evidence.append(event)
    status = "ok"
    if counts == [None]:
        status = "error"
    elif None in counts or articles != len(candidates):
        status = "partial"
    return evidence, {"status": status, "feed_items": counts, "candidates": len(candidates),
                      "articles": articles, "evidence": len(evidence)}
