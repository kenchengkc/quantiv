"""Numeric inputs shared by training and realized-outcome reports."""

import numpy as np
import pandas as pd


def numeric_column(frame: pd.DataFrame, name: str) -> pd.Series:
    """Keep missing observations as NaN so NumPy comparisons yield boolean masks."""
    values = frame[name] if name in frame else pd.Series(np.nan, index=frame.index)
    return pd.to_numeric(values, errors="coerce").astype(float)
