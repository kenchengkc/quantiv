"""Point-in-time industry peers from dated SEC filings, for offline research only."""

import csv
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from research.peer_reactions import MIN_PEERS, _reports

SOURCES = Path(__file__).resolve().parents[2] / "docs/research/industry-peers-sources.json"
# Missing classifications, blank checks, depositary receipts, governments and non-operating entities.
EXCLUDED_SIC = {"0000", "6770", "8880", "8888", "9995", "9999"}


def read_filings(directory: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read issuer metadata only. The checksums cover uncompressed SEC tables."""
    symbols, industries = [], []
    for name, digest in json.loads(SOURCES.read_bytes()).items():
        insider = name.endswith("_form345.zip")
        member = "SUBMISSION.tsv" if insider else "sub.txt"
        columns = (["FILING_DATE", "ISSUERCIK", "ISSUERTRADINGSYMBOL"] if insider
                   else ["filed", "accepted", "cik", "sic"])
        with ZipFile(directory / name) as archive:
            data = archive.read(member)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"SEC digest mismatch for {name}/{member}")
        rows = pd.read_csv(io.BytesIO(data), sep="\t", quoting=csv.QUOTE_NONE,
                           dtype=str, na_filter=False, usecols=columns)
        if insider:
            symbols.append(issuer_links(rows))
        else:
            filed = pd.to_datetime(rows.filed, format="%Y%m%d")
            accepted = pd.to_datetime(rows.accepted.str[:10], format="%Y-%m-%d")
            code = rows.sic.where(rows.sic.str.fullmatch(r"[0-9]{1,4}")).str.zfill(4)
            industries.append(pd.DataFrame({
                "day": np.maximum(filed, accepted), "cik": rows.cik.astype(int),
                "sic": code.mask(code.isin(EXCLUDED_SIC)),
            }))
    return pd.concat(symbols, ignore_index=True), pd.concat(industries, ignore_index=True)


def issuer_links(rows):
    return pd.DataFrame({
        "day": pd.to_datetime(rows.FILING_DATE, format="%d-%b-%Y"),
        "cik": rows.ISSUERCIK.astype(int),
        "symbol": rows.ISSUERTRADINGSYMBOL.str.strip().str.upper(),
    })


def snapshot_issuers(frame, symbols):
    """Reject ambiguous names in either direction and never fill back from later filings."""
    links = symbols.drop_duplicates().set_index("day").sort_index()
    for day, tickers in frame.__symbol.groupby(frame.__snapshot_date):
        window = slice(day - pd.Timedelta(days=180), day - pd.Timedelta(days=1))
        pairs = links.loc[window].drop_duplicates()
        unique = ~pairs.symbol.duplicated(keep=False) & ~pairs.cik.duplicated(keep=False)
        yield window, tickers.map(pairs.loc[unique].set_index("symbol").cik)


def classify(frame, symbols, industries):
    codes = industries.drop_duplicates().sort_values("day")
    codes.loc[codes.duplicated(["day", "cik"], keep=False), "sic"] = None
    codes = codes.set_index("day")
    snapshots = []
    for window, issuers in snapshot_issuers(frame, symbols):
        latest = codes.loc[window].drop_duplicates("cik", keep="last").set_index("cik")
        snapshots.append(pd.DataFrame({"cik": issuers, "sic": issuers.map(latest.sic)}))
    return pd.concat(snapshots).reindex(frame.index)


def industry_moves(frame, identities, *, sic_digits=4):
    """Use the peer's last pre-report identity and the forecast ticker's snapshot identity."""
    rows = frame[[
        "__symbol", "__earnings_date", "__snapshot_date", "__label_available_at",
        "__pre_price_date", "__post_price_date", "target",
    ]].join(identities, validate="one_to_one")
    if sic_digits not in (3, 4):
        raise ValueError("SIC matching requires three or four digits")
    if sic_digits == 3:
        # Resolve conflicts on full codes before grouping by their common prefix.
        rows["sic"] = rows.sic.str[:3]
    reports = _reports(rows)
    result = pd.Series(np.nan, index=frame.index, name="__peer_move")
    for day, forecasts in rows.dropna(subset=["sic"]).groupby("__snapshot_date"):
        available = reports.__label_available_at.between(day - pd.Timedelta(days=30), day, inclusive="left")
        peers = reports.loc[available].drop_duplicates("__symbol", keep="last")
        peers = peers.drop_duplicates("cik", keep="last").dropna(subset=["sic"])
        focal = forecasts[["sic", "cik", "__symbol"]].assign(row=forecasts.index)
        pairs = focal.merge(peers[["sic", "cik", "__symbol", "target"]], on="sic", suffixes=("", "_peer"))
        other = pairs.loc[(pairs.cik != pairs.cik_peer) & (pairs.__symbol != pairs.__symbol_peer)]
        stats = other.groupby("row").target.agg(["size", "median"])
        result.loc[stats.index] = stats["median"].where(stats["size"] >= MIN_PEERS)
    return result
