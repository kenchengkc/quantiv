"""Historical earnings moves of other tickers with similar risk and liquidity."""

import numpy as np
import pandas as pd

VOLATILITY = "parkinson_rv_20d"
VOLUME = "__dollar_volume"
MIN_PEERS = 5


def _reports(rows: pd.DataFrame) -> pd.DataFrame:
    """Collapse forecast leads to one observation at the last pre-report snapshot."""
    keys = ["__symbol", "__earnings_date"]
    reaction = ["__pre_price_date", "__post_price_date", "__label_available_at", "target"]
    pre = pd.to_datetime(rows.__pre_price_date)
    post = pd.to_datetime(rows.__post_price_date)
    valid = (
        (rows.__snapshot_date < rows.__earnings_date)
        & (rows.__earnings_date <= post)
        & (pre < post)
        & (post <= rows.__label_available_at)
    )
    if not valid.all():
        raise ValueError("Invalid peer snapshot or reaction chronology")
    if rows.drop_duplicates(keys + reaction).duplicated(keys).any():
        raise ValueError("Conflicting peer reactions across leads")
    return (rows.sort_values("__snapshot_date").drop_duplicates(keys, keep="last")
            .sort_values(["__earnings_date", "__symbol"]))


def peer_moves(frame: pd.DataFrame) -> pd.Series:
    """Compute a single as-of feature without using profile data or full-period ranks."""
    rows = frame[[
        "__symbol", "__earnings_date", "__snapshot_date", "__label_available_at",
        "__pre_price_date", "__post_price_date", "target", VOLATILITY, VOLUME,
    ]].copy()
    for column in (VOLATILITY, VOLUME):
        rows[column] = rows[column].where(np.isfinite(rows[column]) & rows[column].gt(0))
    reports = _reports(rows)
    result = pd.Series(np.nan, index=rows.index, name="__peer_move")
    for day, forecasts in rows.groupby("__snapshot_date"):
        available = reports.__label_available_at.between(day - pd.Timedelta(days=30), day, inclusive="left")
        peers = reports.loc[available].drop_duplicates("__symbol", keep="last")
        if len(peers) < MIN_PEERS:
            continue

        # One row per forecast, one column per distinct recently reporting ticker.
        matches = forecasts.__symbol.to_numpy()[:, None] != peers.__symbol.to_numpy()
        for column, factor in ((VOLATILITY, 1.25), (VOLUME, 3)):
            focal = forecasts[column].to_numpy()[:, None]
            other = peers[column].to_numpy()
            matches &= (other <= focal * factor) & (focal <= other * factor)
        supported = matches.sum(axis=1) >= MIN_PEERS
        values = np.where(matches[supported], peers.target.to_numpy(), np.nan)
        result.loc[forecasts.index[supported]] = np.nanmedian(values, axis=1)
    return result
