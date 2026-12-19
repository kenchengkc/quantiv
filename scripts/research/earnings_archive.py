"""Rebuild the public error totals from the pinned historical admission archive."""

import hashlib
import io
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

BASELINES = {"strict_options": "straddle_pct", "optionless": "hist_move_med_4q"}


def fit_scale(baseline: np.ndarray, actual: np.ndarray) -> float:
    """Minimize absolute error with a single nonnegative multiplier."""
    if not np.isfinite(actual).all() or (actual < 0).any():
        raise ValueError("Invalid development labels")
    # |y - a*x| = x * |y/x - a| for positive x. Zeros contribute constant loss.
    valid = np.isfinite(baseline) & (baseline > 0)
    if not valid.any():
        raise ValueError("No positive development baselines")
    ratios = actual[valid] / baseline[valid]
    order = np.argsort(ratios)
    weights = baseline[valid][order].cumsum()
    return float(ratios[order[np.searchsorted(weights, weights[-1] / 2)]])


def validate_split(labels: pd.Series, forecasts: pd.DataFrame, cutoff: pd.Timestamp) -> None:
    if not (pd.to_datetime(labels) < cutoff).all():
        raise ValueError("Development label missing or exposed at the test boundary")
    if not (pd.to_datetime(forecasts.snapshot_date) >= cutoff).all():
        raise ValueError("Missing or premature prediction snapshot")
    if forecasts.event_id.isna().any() or forecasts.event_id.duplicated().any():
        raise ValueError("Missing or duplicate event within a horizon")


def _checked_bytes(path: Path, digest: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Archive digest mismatch for {path.name}")
    return data


def _losses(frame: pd.DataFrame) -> dict:
    return {"matched": len(frame), **{
        name: round(math.fsum(frame[name]), 9) for name in ("raw", "calibrated", "model")
    }}


def rebuild(directory: Path, receipt_sha256: str) -> dict:
    """Fit only on development rows. Pair all three methods on the same test rows."""
    receipt = json.loads(_checked_bytes(directory / "receipt.json", receipt_sha256))
    hashes = {entry["path"]: entry["sha256"] for entry in receipt["evidence_files"]}
    cutoff = pd.Timestamp(receipt["global_temporal_boundary"]["first_test_snapshot"])
    cohorts = {name: {"horizons": []} for name in BASELINES}
    parts = []

    def load(name: str, columns=None) -> pd.DataFrame:
        return pd.read_parquet(io.BytesIO(_checked_bytes(directory / name, hashes[name])), columns=columns)

    for horizon in range(1, 26):
        dev = load(f"development_T{horizon}.parquet", [
            "__label_available_at", "__cohort", "target", *BASELINES.values(),
        ])
        test = load(f"predictions_T{horizon}.parquet")
        validate_split(dev["__label_available_at"], test, cutoff)
        if not test.cohort.isin(BASELINES).all() or not dev["__cohort"].isin(BASELINES).all():
            raise ValueError(f"Unknown cohort at T{horizon}")
        values = test[["actual", "point"]].to_numpy(dtype=float)
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError(f"Invalid outcome or forecast at T{horizon}")
        for name, column in BASELINES.items():
            training = dev.loc[dev["__cohort"].eq(name)]
            scale = fit_scale(training[column].to_numpy(float), training.target.to_numpy(float))
            candidates = test.loc[test.cohort.eq(name)]
            paired = candidates.loc[np.isfinite(candidates.baseline) & (candidates.baseline >= 0)]
            errors = paired[["event_id", "earnings_date", "cohort"]].assign(
                raw=100 * (paired.baseline - paired.actual).abs(),
                calibrated=100 * (scale * paired.baseline - paired.actual).abs(),
                model=100 * (paired.point - paired.actual).abs(),
            )
            saved = receipt["horizons"][str(horizon)]["cohorts"][name]
            if (len(candidates) != saved["rows"] or len(paired) != saved["baseline_rows"]
                    or not math.isclose(errors.raw.mean(), 100 * saved["baseline_mae"])
                    or not math.isclose(errors.model.mean(), 100 * saved["model_mae"])):
                raise ValueError(f"Original scores do not reproduce at T{horizon} {name}")
            cohorts[name]["horizons"].append({
                "days": horizon, "scale": round(scale, 12), "available": len(candidates), **_losses(errors),
            })
            parts.append(errors)

    matched = pd.concat(parts, ignore_index=True)
    matched["week"] = pd.to_datetime(matched.earnings_date).dt.to_period("W-SUN").dt.start_time
    for name, frame in matched.groupby("cohort"):
        cohorts[name]["events"] = frame.event_id.nunique()
        cohorts[name]["weeks"] = [
            {"monday": week.date().isoformat(), **_losses(group)}
            for week, group in frame.groupby("week")
        ]
    return {
        "receipt_sha256": receipt_sha256, "bundle_id": receipt["bundle_id"],
        "admission_id": receipt["admission_id"], "cutoff": cutoff.date().isoformat(),
        "events": matched.event_id.nunique(), "cohorts": cohorts,
    }
