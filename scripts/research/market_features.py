"""Snapshot liquidity and non-earnings overnight moves for offline experiments."""

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from ml.causal_features import _session_calendar
from ml.data_reconciliation import _canonical_id
from research.earnings_archive import _checked_bytes


def liquidity(frame: pd.DataFrame) -> pd.Series:
    """Log of snapshot close times trailing mean share volume."""
    dollars = frame.__dollar_volume
    ratio = frame.volume_ratio_20d
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        value = dollars / ratio
    return np.log(value.where(dollars.gt(0) & ratio.gt(0) & value.gt(0) & np.isfinite(value)))


def _gap_inputs(db, directory, receipt, through):
    """Read just the required partitions from the release bound to the admission."""
    report = receipt["source_admission"]["report"]
    release = report["release_id"]
    manifest = json.loads((directory / "control/releases" / f"{release}.json").read_bytes())
    if manifest.pop("release_id") != release or _canonical_id(manifest) != f"sha256:{release}":
        raise ValueError("Price release identity mismatch")

    def verified(path, digest):
        _checked_bytes(directory / path, digest)
        return str(directory / path)

    paths = [
        verified(item["path"], item["sha256"]) for item in manifest["files"]
        if item["path"].startswith("parquet/ohlcv/") and Path(item["path"]).stem <= through.isoformat()
    ]
    db.read_parquet(paths).create_view("bars")
    calendar = report["calendar_source"]
    path = Path("models/candidates") / receipt["bundle_id"] / "inputs" / calendar["path"]
    db.read_parquet(verified(path, calendar["sha256"])).create_view("earnings")
    actions = report["corporate_actions"]
    for name in ("splits", "dividends"):
        dataset = actions["datasets"][name]
        db.read_parquet(verified(dataset["partition"], dataset["partition_sha256"])).create_view(name)
    symbols = actions["covered_symbols"]
    db.register("coverage", pd.DataFrame({
        "act_symbol": symbols,
        "first_day": pd.Timestamp(actions["query_start"]),
        "last_day": pd.to_datetime([actions["symbol_window_ends"][symbol] for symbol in symbols]),
    }))


def overnight_gap(frame: pd.DataFrame, directory: Path, receipt: dict) -> pd.Series:
    """Median absolute non-earnings opening gap in a fixed 60-session window."""
    holidays, first, last = _session_calendar()
    through = frame.__snapshot_date.max().date()
    if through > last or frame.__snapshot_date.min().date() < first:
        raise ValueError("Snapshot outside verified market calendar")
    days = pd.bdate_range(first, through).difference(pd.to_datetime(list(holidays)))
    with duckdb.connect() as db:
        _gap_inputs(db, directory, receipt, through)
        db.register("sessions", pd.DataFrame({"day": days, "seq": np.arange(len(days))}))
        db.register("snapshots", pd.DataFrame({
            "row_id": np.arange(len(frame)), "act_symbol": frame.__symbol, "day": frame.__snapshot_date,
        }))
        # Map after-close reports and non-trading ex-dates to the next opening.
        result = db.sql("""
            WITH excluded AS (
                SELECT act_symbol, ex_date::DATE AS cutoff FROM splits
                UNION ALL SELECT act_symbol, ex_date::DATE FROM dividends
                UNION ALL SELECT act_symbol, date::DATE FROM earnings WHERE timing IS DISTINCT FROM 'amc'
                UNION ALL SELECT act_symbol, date::DATE + 1 FROM earnings WHERE timing IS DISTINCT FROM 'bmo'
            ), blocked AS (
                SELECT DISTINCT e.act_symbol, s.day FROM excluded e ASOF JOIN sessions s ON e.cutoff <= s.day
            ), prices AS (
                SELECT b.act_symbol, s.day, s.seq, b.open, lag(b.close) OVER w AS prior_close,
                       s.seq - lag(s.seq) OVER w AS distance
                FROM bars b JOIN sessions s ON b.date = s.day
                JOIN coverage c ON b.act_symbol = c.act_symbol AND s.day BETWEEN c.first_day AND c.last_day
                WHERE b.act_symbol IN (SELECT act_symbol FROM snapshots)
                WINDOW w AS (PARTITION BY b.act_symbol ORDER BY s.seq)
            ), gaps AS (
                SELECT p.act_symbol, p.day, p.seq,
                       CASE WHEN p.distance = 0 THEN error('Duplicate daily price')
                            WHEN b.day IS NULL AND p.distance = 1 AND p.open > 0 AND p.prior_close > 0
                                 AND isfinite(p.open / p.prior_close) AND isfinite(p.prior_close)
                            THEN abs(p.open / p.prior_close - 1) END AS gap
                FROM prices p LEFT JOIN blocked b USING (act_symbol, day)
            ), history AS (
                SELECT act_symbol, day, CASE WHEN count(gap) OVER w >= 50
                                             THEN median(gap) OVER w END AS typical_gap
                FROM gaps
                WINDOW w AS (PARTITION BY act_symbol ORDER BY seq RANGE BETWEEN 59 PRECEDING AND CURRENT ROW)
            )
            SELECT f.row_id, h.typical_gap
            FROM snapshots f JOIN history h USING (act_symbol, day)
        """).df().set_index("row_id").typical_gap
    return result.reindex(range(len(frame))).set_axis(frame.index)
