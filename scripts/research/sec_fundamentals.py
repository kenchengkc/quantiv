"""As-filed balance sheet and earnings features for historical research only."""

import hashlib
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from research.industry_peers import issuer_links, snapshot_issuers

SOURCES = Path(__file__).resolve().parents[2] / "docs/research/sec-fundamentals-sources.json"


def _statements(db):
    """One original per issuer and period. Ignore later comparatives and amendments."""
    return db.sql("""
        WITH originals AS (
            SELECT adsh, cik::BIGINT AS cik, period,
                   strptime(period, '%Y%m%d') AS period_end,
                   greatest(strptime(filed, '%Y%m%d'), date_trunc('day', accepted::TIMESTAMP)) AS published,
                   CASE WHEN form = '10-Q' AND fp IN ('Q1', 'Q2', 'Q3') THEN right(fp, 1)::INT
                        WHEN form = '10-K' AND fp = 'FY' THEN 4 END AS quarter,
                   nullif(fy, '')::INT * 4 + quarter AS slot
            FROM submissions WHERE form IN ('10-Q', '10-K') AND filed IS NOT NULL AND accepted IS NOT NULL
        ), first_filing AS (
            SELECT *, count(*) OVER (PARTITION BY cik, period, published) = 1 AS unambiguous
            FROM originals
            QUALIFY row_number() OVER (PARTITION BY cik, period ORDER BY published, adsh) = 1
        ), amounts AS (
            SELECT adsh, ddate, tag, qtrs,
                   CASE WHEN count(DISTINCT value::DOUBLE) = 1 THEN min(value::DOUBLE) END AS amount
            FROM numbers
            WHERE tag IN ('Assets', 'Liabilities', 'NetIncomeLoss') AND version LIKE 'us-gaap/%'
              AND uom = 'USD' AND coreg = '' AND segments = '' AND value <> ''
            GROUP BY adsh, ddate, tag, qtrs
        )
        SELECT cik, period_end, published, quarter, slot,
               max(amount) FILTER (tag = 'Assets' AND qtrs = '0' AND amount > 0) AS assets,
               max(amount) FILTER (tag = 'Liabilities' AND qtrs = '0' AND amount >= 0) AS liabilities,
               max(amount) FILTER (tag = 'NetIncomeLoss' AND qtrs = '1') AS income,
               max(amount) FILTER (tag = 'NetIncomeLoss' AND qtrs = '3') AS nine_months,
               max(amount) FILTER (tag = 'NetIncomeLoss' AND qtrs = '4') AS annual
        FROM first_filing f LEFT JOIN amounts a
          ON f.unambiguous AND f.adsh = a.adsh AND f.period = a.ddate AND isfinite(a.amount)
        GROUP BY ALL
    """).df()


def _features(db, snapshots, statements):
    db.register("snapshots", snapshots)
    db.register("statements", statements)
    return db.sql("""
        WITH quarters AS (
            SELECT s.cik, s.slot, s.period_end, s.assets,
                   CASE WHEN s.quarter = 4 THEN s.annual - q3.nine_months ELSE s.income END AS earnings,
                   greatest(s.published, q3.published) AS available
            FROM statements s LEFT JOIN statements q3
              ON s.quarter = 4 AND q3.cik = s.cik AND q3.slot = s.slot - 1
             AND date_diff('month', q3.period_end, s.period_end) = 3
        ), changes AS (
            SELECT q.cik, q.slot, q.period_end, greatest(q.available, prior.available) AS available,
                   (q.earnings - prior.earnings) / prior.assets AS change
            FROM quarters q JOIN quarters prior
              ON q.cik = prior.cik AND q.slot = prior.slot + 4
             AND date_diff('month', prior.period_end, q.period_end) = 12
        ), latest AS (
            SELECT f.row_id, f.day, s.cik, s.slot, s.period_end, s.assets, s.liabilities
            FROM snapshots f JOIN statements s ON f.cik = s.cik AND s.published < f.day
              AND s.period_end BETWEEN f.day - INTERVAL 180 DAY AND f.day
            QUALIFY row_number() OVER (PARTITION BY f.row_id ORDER BY s.period_end DESC) = 1
        )
        SELECT f.row_id, ln(f.assets) AS total_assets, f.liabilities / f.assets AS leverage,
               CASE WHEN count(c.change) >= 3 THEN stddev_samp(c.change ORDER BY c.slot) END AS earnings_unpredictability
        FROM latest f LEFT JOIN changes c
          ON f.cik = c.cik AND c.available < f.day AND c.slot BETWEEN f.slot - 3 AND f.slot
         AND date_diff('month', c.period_end, f.period_end) = (f.slot - c.slot) * 3
        GROUP BY f.row_id, f.assets, f.liabilities
    """).df().set_index("row_id")


def checked_paths(directory, files, folder):
    paths = []
    for name, digest in files.items():
        if not name.startswith(folder + "/"):
            continue
        path = directory / name
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise ValueError(f"SEC digest mismatch for {name}")
        paths.append(str(path))
    return paths


def filing_snapshots(db, frame, directory):
    """Attach historical issuer IDs and register original filing headers for as-of queries."""
    files = json.loads(SOURCES.read_bytes())
    db.read_parquet(checked_paths(directory, files, "financial_statements/sub")).create_view("submissions")
    db.read_parquet(checked_paths(directory, files, "insider_transactions/submission")).create_view("insiders")
    links = issuer_links(db.sql("SELECT FILING_DATE, ISSUERCIK, ISSUERTRADINGSYMBOL FROM insiders").df())
    issuers = pd.concat(values for _, values in snapshot_issuers(frame, links))
    return pd.DataFrame({
        "row_id": np.arange(len(frame)), "day": frame.__snapshot_date, "cik": issuers.reindex(frame.index),
    })


def fundamentals(frame: pd.DataFrame, directory: Path) -> pd.DataFrame:
    with duckdb.connect() as db:
        files = json.loads(SOURCES.read_bytes())
        db.read_parquet(checked_paths(directory, files, "financial_statements/num")).create_view("numbers")
        snapshots = filing_snapshots(db, frame, directory)
        data = _features(db, snapshots, _statements(db))
    return data.reindex(range(len(frame))).set_axis(frame.index)
