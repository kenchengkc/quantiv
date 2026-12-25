"""Scale each ticker's past earnings reactions to the volatility at forecast time."""

import duckdb
import numpy as np
import pandas as pd

from research.peer_reactions import VOLATILITY, _reports


def volatility_history(frame: pd.DataFrame) -> pd.Series:
    """Use up to four mature reports, counting each event once across forecast leads."""
    reports = _reports(frame[[
        "__symbol", "__earnings_date", "__snapshot_date", "__label_available_at",
        "__pre_price_date", "__post_price_date", "target", VOLATILITY,
    ]])
    forecasts = frame[["__symbol", "__snapshot_date"]].assign(row_id=np.arange(len(frame)))
    with duckdb.connect() as db:
        db.register("forecasts", forecasts)
        db.register("reports", reports)
        # Select the four reports before filtering invalid volatility. A fifth report
        # cannot fill a missing observation in the window.
        ratios = db.sql("""
            WITH recent AS (
                SELECT f.row_id, r.target, r.parkinson_rv_20d AS vol
                FROM forecasts f JOIN reports r ON f.__symbol = r.__symbol
                    AND r.__label_available_at < f.__snapshot_date
                QUALIFY row_number() OVER (
                    PARTITION BY f.row_id ORDER BY r.__earnings_date DESC
                ) <= 4
            )
            SELECT row_id, median(target / vol) AS ratio
            FROM recent
            WHERE isfinite(vol) AND vol > 0
            GROUP BY row_id HAVING count(*) >= 2
        """).df().set_index("row_id").ratio

    # Both volatilities have the same annualization factor, which cancels.
    current = frame[VOLATILITY]
    scaled = current * ratios.reindex(range(len(frame))).to_numpy()
    return scaled.where(current.gt(0) & np.isfinite(scaled))
