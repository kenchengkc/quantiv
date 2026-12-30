"""Historical FINRA days to cover using only dated, pinned file versions."""

import csv
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.earnings_archive import _checked_bytes

SOURCES = Path(__file__).resolve().parents[2] / "docs/research/short-interest-sources.json"


def _cycles(days, files):
    """Choose the newest eligible settlement for the whole market, before looking up a ticker."""
    dates = pd.DatetimeIndex(days.unique())
    chosen = pd.Series(index=dates, dtype=object)
    for settlement, info in sorted(files.items()):
        settled = pd.Timestamp(settlement)
        published = pd.Timestamp(info["published"])
        modified = pd.Timestamp(info["modified_utc"]).tz_convert("UTC").tz_localize(None).normalize()
        if published <= settled:
            raise ValueError(f"Invalid FINRA publication date for {settlement}")
        eligible = (dates > max(published, modified)) & (dates <= settled + pd.Timedelta(days=45))
        chosen.loc[eligible] = settlement
    return days.map(chosen)


def _days_to_cover(data, settlement):
    # The revision flag refers to the prior cycle. Use only current shares and volume.
    rows = pd.read_csv(io.BytesIO(data), sep="|", quoting=csv.QUOTE_NONE, na_filter=False, dtype=str,
                       usecols=["symbolCode", "settlementDate", "currentShortPositionQuantity",
                                "averageDailyVolumeQuantity", "marketClassCode", "stockSplitFlag"])
    if rows.empty or not rows.settlementDate.eq(settlement).all():
        raise ValueError(f"FINRA settlement mismatch for {settlement}")
    rows = rows.loc[~rows.symbolCode.duplicated(keep=False)].set_index("symbolCode")
    shares = pd.to_numeric(rows.currentShortPositionQuantity)
    volume = pd.to_numeric(rows.averageDailyVolumeQuantity)
    valid = (
        rows.marketClassCode.isin(["NYSE", "NNM", "SC", "AMEX", "ARCA", "BZX"])
        & rows.stockSplitFlag.eq("")
        & shares.ge(0) & np.isfinite(shares)
        & volume.gt(0) & np.isfinite(volume)
    )
    return shares[valid] / volume[valid]


def short_interest(frame: pd.DataFrame, directory: Path) -> pd.Series:
    files = json.loads(SOURCES.read_bytes())
    cycles = _cycles(frame.__snapshot_date, files)
    result = pd.Series(np.nan, index=frame.index)
    for settlement, symbols in frame.__symbol.groupby(cycles):
        path = directory / ("shrt" + settlement.replace("-", "") + ".csv")
        data = _checked_bytes(path, files[settlement]["sha256"])
        result.loc[symbols.index] = symbols.map(_days_to_cover(data, settlement))
    return result
