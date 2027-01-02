"""Find issuer-dated earnings schedules filed as SEC release exhibits."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from itertools import islice
import json
import re
from zoneinfo import ZoneInfo

from earnings_issuer import verified_schedule
from earnings_press_releases import ISSUER_TICKER, _ReleaseHTML, _schedules_release

TICKERS = "https://www.sec.gov/files/company_tickers.json"
_DOCUMENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*\.html?", re.I)
Fetch = Callable[[str], bytes | None]


def _json(payload: bytes | None) -> dict:
    try:
        value = json.loads(payload or b"")
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _filings(submissions: dict, now: datetime, today: date) -> Iterator[tuple[str, date, str]]:
    filings = submissions.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    fields = ("form", "items", "filingDate", "acceptanceDateTime", "accessionNumber", "primaryDocument")
    if not isinstance(recent, dict) or not all(isinstance(recent.get(k), list) for k in fields):
        return
    for values in zip(*(recent[k] for k in fields)):
        if not all(isinstance(value, str) for value in values):
            continue
        form, items, filed, accepted, accession, primary = values
        if form != "6-K" and not (form == "8-K" and {"2.02", "7.01", "8.01"}.intersection(items.split(","))):
            continue
        try:
            day = date.fromisoformat(filed)
            timestamp = datetime.fromisoformat(accepted)
        except ValueError:
            continue
        if (not timestamp.tzinfo or timestamp > now or not today - timedelta(days=45) <= day <= today
                or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession)
                or not _DOCUMENT.fullmatch(primary)):
            continue
        yield f"{accession.replace('-', '')}/{primary}", day, accepted


def _exhibits(primary: bytes) -> list[str]:
    page = _ReleaseHTML()
    try:
        page.feed(primary.decode("utf-8"))
        page.close()
    except (ValueError, AssertionError, RecursionError):
        return []
    return list(dict.fromkeys(
        href for href, label in page.links if _DOCUMENT.fullmatch(href)
        and re.search(r"\b(?:(?:news|press) release|99(?:\.\d+)?)\b", label, re.I)
    ))[:2]


def _release(payload: bytes, *, symbol: str, name: str, url: str,
             filed: date, accepted: str, today: date) -> dict | None:
    from reconcile_earnings_calendar import (
        DATE_RE, _candidate_date, _clean_text, headline_mentions_company, is_direct_earnings_announcement_title,
    )

    if not re.match(rb"\s*<DOCUMENT>\s*<TYPE>EX-99(?:\.\d+)?\s", payload, re.I):
        return None
    parts = re.split(r"<body\b[^>]*>", payload.decode("utf-8", errors="replace"), flags=re.I)
    if len(parts) != 2:
        return None
    text = _clean_text(parts[1])
    # Keep the issuer's dateline distinct from both filing and event dates.
    match = DATE_RE.search(text[:500])
    if not match or not match[3]:
        return None
    published = _candidate_date(match, filed)
    if not published or not filed - timedelta(days=14) <= published <= filed:
        return None
    title = re.sub(r"^Exhibit\s+99(?:\.\d+)?\s+", "", text[:match.start()].strip(), flags=re.I)
    separator = re.match(r"\s*(\(GLOBE NEWSWIRE\))?\s*[-–—]+\s+", text[match.end():])
    tickers = {ticker.upper() for ticker in ISSUER_TICKER.findall(text)}
    if not separator or (tickers and tickers != {symbol}):
        return None
    body = text[match.end() + separator.end():]
    contacts = re.search(r"\bcontacts?\b", title, re.I)
    if (contacts or separator[1]) and not ISSUER_TICKER.search(body):
        return None
    if contacts:
        # The contact table can name the issuer even when the headline does not.
        headlines = []
        for block in re.split(r"</(?:div|p|td|h[1-6])\s*>", parts[1], flags=re.I):
            line = _clean_text(block)
            if DATE_RE.search(line):
                break
            if is_direct_earnings_announcement_title(line):
                headlines.append(line)
        if len(headlines) != 1 or headlines[0] not in title:
            return None
        title = headlines[0]
        if (not title.casefold().startswith(name.partition(" ")[0].casefold())
                or re.search(r"\bcontacts?\b|@|(?:\d[\s().-]*){7}", title, re.I)):
            return None
    if not headline_mentions_company(title, symbol, name) or not _schedules_release(title):
        return None
    event = verified_schedule(
        provider="sec_filing", symbol=symbol, title=title, body=body, published=published, today=today, url=url,
    )
    if event:
        return {**event, "observed_on": today.isoformat(), "filed_on": filed.isoformat(), "accepted_at": accepted}
    return None


def fetch_sec_announcements(symbols: list[str], *, now: datetime, fetch: Fetch) -> tuple[list[dict], dict]:
    """Resolve current registrants and search at most two recent filings each."""
    if not symbols:
        return [], {}
    today = now.astimezone(ZoneInfo("America/New_York")).date()
    issuers: dict[str, set[int]] = {}
    for entry in _json(fetch(TICKERS)).values():
        if isinstance(entry, dict) and isinstance(entry.get("ticker"), str):
            cik = entry.get("cik_str")
            if type(cik) is int and 0 < cik < 10**10:
                issuers.setdefault(entry["ticker"], set()).add(cik)
    results = []
    status = {}
    for symbol in symbols:
        if getattr(fetch, "stopped", False) or not issuers:
            break
        if len(issuers.get(symbol, ())) != 1:
            status[symbol] = {"status": "empty"}
            continue
        cik, = issuers[symbol]
        submissions = _json(fetch(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
        name = submissions.get("name")
        tickers = submissions.get("tickers")
        if (not isinstance(name, str) or not name or str(submissions.get("cik")) not in {str(cik), f"{cik:010d}"}
                or not isinstance(tickers, list) or symbol not in tickers):
            status[symbol] = {"status": "error"}
            continue
        releases = []
        partial = False
        for path, filed, accepted in islice(_filings(submissions, now, today), 2):
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{path}"
            primary = fetch(url)
            if not primary:
                partial = True
                continue
            for document in _exhibits(primary):
                exhibit = url.rsplit("/", 1)[0] + "/" + document
                payload = fetch(exhibit)
                if not payload:
                    partial = True
                    continue
                row = _release(payload, symbol=symbol, name=name, url=exhibit,
                               filed=filed, accepted=accepted, today=today)
                if row:
                    releases.append(row)
        if partial:
            status[symbol] = {"status": "partial"}
        else:
            results.extend(releases)
            status[symbol] = {"status": "ok" if releases else "empty"}
    return results, status
