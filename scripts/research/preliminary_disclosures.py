"""Detect explicit preliminary results in historical Item 2.02 filings."""

from collections import defaultdict
from datetime import date, timedelta
from itertools import islice
import json
from pathlib import Path
import re

import duckdb
import pandas as pd

from research.earnings_archive import _checked_bytes
from research.sec_fundamentals import checked_paths, filing_snapshots

SOURCES = Path(__file__).resolve().parents[2] / "docs/research/preliminary-disclosures-sources.json"

ITEM = re.compile(r"\bitem\s*2\s*\.\s*02\b")
NEXT_ITEM = re.compile(r"\bitem\s*\d\.\d\d\b")
ANNOUNCEMENT = re.compile(
    r"\b(?:announc(?:e[ds]|ing)|report(?:s|ed|ing)|releas(?:e[ds]|ing)|"
    r"disclos(?:e[ds]|ing)|provid(?:e[ds]|ing)|issu(?:e[ds]|ing)|publish(?:es|ed|ing))\b"
    r"[^.;!?]{0,105}?\bpreliminary\b"
    r"(?:[ ,()-]+(?:unaudited|financial|operating|performance|estimate[ds]?|of|its|"
    r"condition|and|consolidated|selected|net|total|product|adjusted|non-gaap|gaap)){0,8}"
    r"[ ,()-]+(?:results|revenues?|sales|earnings|net (?:income|loss)|eps|ebitda)\b"
)
EXCLUDE = re.compile(
    r"\b(?:not|never|would|could|might|will|expects?|plans?|planning|intends?|scheduled?|"
    r"anticipates?|upcoming|previously|prior|"
    r"earlier|reiterat\w*|restate\w*|guidance|conference call|caution\w*)\b"
)
PERIOD = re.compile(
    r"\b(?:quarter|(?:three|3) months|(?:fiscal |full[- ])?year)\b[^.;!?]{0,62}?"
    r"\bend(?:ed|ing)\s+(?:on\s+)?"
    r"(?P<end>(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.? \d{1,2},? 20\d\d)\b"
)


def _normalize(text: str) -> str:
    return re.sub(r"[\s|*_#\u200b]+", " ", text.lower())


def results_section(text: str) -> str | None:
    """Ignore later items and forward-looking boilerplate elsewhere in the filing."""
    text = _normalize(text)
    heading = ITEM.search(text)
    if heading:
        return NEXT_ITEM.split(text[heading.end():], maxsplit=1)[0].strip() or None
    return None


def _periods(section: str, published: date, *, first_only: bool):
    for announcement in ANNOUNCEMENT.finditer(section):
        start, end = announcement.span()
        prefix = section[max(0, start - 80):start].rsplit(".", 1)[-1]
        if EXCLUDE.search(prefix + section[start:end]):
            continue
        periods = PERIOD.finditer(section, end, end + 165)
        # The original primary detector tests only the first period per announcement.
        for period in islice(periods, 1) if first_only else periods:
            if re.search(r"[.;!?]", section[end:period.start()]) or EXCLUDE.search(section[end:period.end()]):
                break
            end = period.end()
            try:
                reported = pd.Timestamp(period["end"]).date()
            except ValueError:
                continue
            if published - timedelta(days=60) <= reported <= published:
                yield reported


def preliminary_period(section: str, published: date) -> date | None:
    return next(_periods(section, published, first_only=True), None)


def _filing_index(db, decode):
    filings = db.sql("""
        SELECT accession_no AS accession, cik, filing_date,
               greatest(filing_date, accepted_at_et::DATE) AS published,
               form = '8-K' AND co_registrant_count = 0 AND NOT knowledge_estimated
                 AND accepted_at_et IS NOT NULL AS eligible
        FROM filings
        WHERE form IN ('8-K', '8-K/A') AND list_contains(string_split(items_raw, ','), '2.02')
          AND filing_date BETWEEN '2023-01-01' AND '2026-03-24'
    """).df()
    db.register("headers", filings)
    # Keep unsearchable filings in the index. They supersede earlier positives.
    rows = db.execute("""
        SELECT h.accession, h.published, d.tokens
        FROM documents d JOIN headers h USING (accession)
        WHERE h.eligible AND d.document_type = '8-K' AND d.form = '8-K'
          AND d.filing_date = h.filing_date AND list_contains(d.ciks, h.cik)
        QUALIFY count(*) OVER (PARTITION BY h.accession) = 1
    """)
    periods = {}
    while batch := rows.fetchmany(128):
        for accession, published, tokens in batch:
            section = results_section(decode(tokens, skip_special_tokens=False))
            if section:
                periods[accession] = preliminary_period(section, published.date())
    filings["known"] = filings.accession.isin(periods)
    filings["disclosed"] = pd.to_datetime(filings.accession.map(periods))
    return filings


def _with_exhibits(db, filings, decode):
    """Fill only unflagged, readable filings. A filing can supply at most one date."""
    db.register("unflagged", filings.loc[filings.known & filings.disclosed.isna()])
    rows = db.sql("""
        SELECT h.accession, h.published, d.tokens
        FROM documents d JOIN unflagged h USING (accession)
        WHERE h.eligible AND d.form = '8-K' AND regexp_full_match(d.document_type, 'EX-99([.][0-9]+)?')
          AND d.filing_date = h.filing_date AND list_contains(d.ciks, h.cik)
    """)
    periods = defaultdict(set)
    while batch := rows.fetchmany(32):
        for accession, published, tokens in batch:
            lead = _normalize(decode(tokens, skip_special_tokens=False)).strip()[:2500]
            periods[accession].update(_periods(lead, published.date(), first_only=False))
    unique = {key: next(iter(dates)) for key, dates in periods.items() if len(dates) == 1}
    extra = pd.to_datetime(filings.accession.map(unique))
    return filings.assign(disclosed=filings.disclosed.fillna(extra))


def _flags(db, snapshots, filings):
    db.register("snapshots", snapshots)
    db.register("disclosures", filings)
    return db.sql("""
        WITH periods AS (
            SELECT cik::BIGINT AS cik, strptime(period, '%Y%m%d') AS period_end,
                   greatest(strptime(filed, '%Y%m%d'), accepted::TIMESTAMP) AS published
            FROM submissions WHERE form IN ('10-Q', '10-K')
        ), current_period AS (
            SELECT f.row_id, f.cik, f.day, max(s.period_end) AS period_end
            FROM snapshots f JOIN periods s ON f.cik = s.cik AND s.published < f.day
              AND s.period_end BETWEEN f.day - INTERVAL 180 DAY AND f.day
            GROUP BY f.row_id, f.cik, f.day
        ), daily AS (
            SELECT cik::BIGINT AS cik, published, count(*) = 1 AND bool_and(known) AS known,
                   max(disclosed) AS disclosed
            FROM disclosures GROUP BY cik::BIGINT, published
        )
        SELECT f.row_id,
               CASE WHEN d.published IS NULL OR d.published < f.day - INTERVAL 60 DAY THEN 0
                    WHEN NOT d.known THEN NULL
                    WHEN abs(date_diff('day', d.disclosed, last_day(f.period_end + INTERVAL 3 MONTH))) <= 10 THEN 1
                    ELSE 0 END AS flag
        FROM current_period f ASOF LEFT JOIN daily d ON f.cik = d.cik AND f.day > d.published
    """).df().set_index("row_id").flag.astype(float)


def preliminary_disclosures(frame: pd.DataFrame, directory: Path, *, include_exhibits=False) -> pd.DataFrame:
    from tokenizers import Tokenizer

    files = json.loads(SOURCES.read_bytes())
    tokenizer = Tokenizer.from_str(_checked_bytes(directory / "tokenizer.json", files["tokenizer.json"]).decode())
    with duckdb.connect() as db:
        db.read_parquet(checked_paths(directory, files, "filings")).create_view("filings")
        db.read_parquet(checked_paths(directory, files, "docs")).create_view("documents")
        filings = _filing_index(db, tokenizer.decode)
        snapshots = filing_snapshots(db, frame, directory)
        flags = _flags(db, snapshots, filings).to_frame("__preliminary")
        if include_exhibits:
            expanded = _with_exhibits(db, filings, tokenizer.decode)
            flags["__with_exhibits"] = _flags(db, snapshots, expanded)
            if (flags.__preliminary.eq(1) & ~flags.__with_exhibits.eq(1)).any() or not (
                flags.__preliminary.isna().equals(flags.__with_exhibits.isna())
            ):
                raise ValueError("Exhibits changed a primary match or its availability")
    return flags.reindex(range(len(frame))).set_axis(frame.index)
