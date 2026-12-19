"""Matched, prospective point-error analysis. No training or model-control writes."""

from datetime import datetime

import numpy as np
import pandas as pd

from market_sessions import latest_completed_us_market_session
from ml.model_control import prospective_event_mask, prospective_snapshot_mask
from research.paired_benchmark import _bootstrap_mean_difference

KEY = ["act_symbol", "earnings_date"]


def _eligible(ledger, protocol):
    dates = pd.to_datetime(ledger["earnings_date"])
    rows = ledger.loc[
        ledger["bundle_id"].eq(protocol["bundle_id"])
        & ledger["model_horizon"].eq(protocol["horizon_calendar_days"])
        & dates.between(protocol["first_event"], protocol["last_event"])
    ].copy()
    rows["earnings_date"] = dates.loc[rows.index]
    rows["snapshot_date"] = pd.to_datetime(rows["snapshot_date"])
    if rows.duplicated(KEY).any():
        # The signed ledger already keeps the first record. Never choose among conflicting copies.
        raise ValueError("Duplicate T1 prediction for a study event")
    if rows.empty:
        return rows, {}

    exclusions = {}
    straddle = pd.to_numeric(rows["em_math_pct"], errors="raise")
    optionless = rows["__cohort"].eq(protocol["cohort"]) & (straddle.isna() | straddle.eq(0))
    exclusions["other cohort"] = int((~optionless.fillna(False)).sum())
    rows = rows.loc[optionless].copy()
    if rows.empty:
        return rows, exclusions

    snapshot = rows["snapshot_date"]
    day = pd.Timedelta(days=protocol["horizon_calendar_days"])
    valid = (
        rows["earnings_date"].eq(snapshot + day)
        & rows["feature_protocol"].eq(protocol["feature_protocol"])
        & rows["target_protocol"].eq(protocol["target_protocol"])
        & rows["timing"].isin(["bmo", "amc"])
        & rows["act_symbol"].notna() & rows["act_symbol"].ne("")
    )
    # UTC midnight can fall on the prior New York evening. Check the local date
    # of both timestamps even for after-close events that permit same-day scores.
    times = []
    for field in ("feature_snapshot_at", "scored_at", "recorded_at"):
        stamp = pd.to_datetime(rows[field], format="mixed", utc=True, errors="coerce")
        valid &= stamp.dt.tz_convert(protocol["timezone"]).dt.date.eq(snapshot.dt.date)
        times.append(stamp)
    valid &= (times[0] <= times[1]) & (times[1] <= times[2])
    screened = len(rows)
    rows = rows.loc[valid]
    if not rows.empty:
        rows = rows.loc[prospective_snapshot_mask(rows) & prospective_event_mask(rows)]
    exclusions["protocol, timing or freshness"] = screened - len(rows)
    return rows, exclusions


def _paired(rows, labels, protocol, now, exclusions):
    outcomes = labels.rename(columns={"__symbol": "act_symbol", "__earnings_date": "earnings_date"}).copy()
    outcomes["earnings_date"] = pd.to_datetime(outcomes["earnings_date"])
    rows = rows.merge(outcomes, how="left", on=KEY, validate="one_to_one")
    baseline = pd.to_numeric(rows[protocol["baseline"]], errors="coerce")
    rows["calibrated"] = baseline * protocol["multiplier"]
    for field, reason in (("calibrated", "missing or invalid median"), ("prediction", "invalid prediction")):
        values = pd.to_numeric(rows[field], errors="coerce")
        valid = np.isfinite(values) & (values >= 0)
        exclusions[reason] = len(rows) - int(valid.sum())
        rows = rows.loc[valid].copy()
        rows[field] = values.loc[valid]

    # Label availability is a session date, not an instant at midnight UTC.
    available = pd.to_datetime(rows["__label_available_at"], errors="coerce")
    target = pd.to_numeric(rows["target"], errors="coerce")
    mature = (
        rows["__target_protocol"].eq(protocol["target_protocol"])
        & (available >= rows["earnings_date"])
        & (available <= pd.Timestamp(latest_completed_us_market_session(now)))
        & np.isfinite(target) & (target >= 0)
    )
    exclusions["unmatched or immature outcome"] = len(rows) - int(mature.sum())
    return rows.loc[mature].assign(target=target.loc[mature]).sort_values(KEY)


def evaluate(ledger: pd.DataFrame, labels: pd.DataFrame, protocol: dict, now: datetime) -> dict:
    """Use exactly one event set for both errors and both cluster resamples."""
    if now < datetime.fromisoformat(protocol["checkpoint_utc"]):
        raise ValueError("Study checkpoint has not been reached")
    observations, excluded = _eligible(ledger, protocol)
    pairs = _paired(observations, labels, protocol, now, excluded)
    issuers = pairs["act_symbol"]
    weeks = pairs["earnings_date"].dt.to_period("W-SUN")
    result = {
        "verdict": "insufficient", "screened": len(pairs) + sum(excluded.values()),
        "excluded": excluded, "matched": len(pairs), "issuers": issuers.nunique(),
        "weeks": weeks.nunique(), "model_mae": None, "baseline_mae": None,
        "advantage": None, "intervals": {},
    }
    if pairs.empty:
        return result

    model = 100 * (pairs["prediction"] - pairs["target"]).abs()
    baseline = 100 * (pairs["calibrated"] - pairs["target"]).abs()
    difference = (baseline - model).to_numpy()
    result.update(model_mae=model.mean(), baseline_mae=baseline.mean(), advantage=difference.mean())
    if (len(pairs) < protocol["minimum_events"] or issuers.nunique() < protocol["minimum_issuers"]
            or weeks.nunique() < protocol["minimum_earnings_weeks"]):
        return result

    bootstrap = protocol["bootstrap"]
    intervals = result["intervals"]
    for name, clusters in (("issuer", issuers), ("week", weeks)):
        lo, hi, _ = _bootstrap_mean_difference(
            difference, clusters=clusters.astype(str).to_numpy(), draws=bootstrap["draws"],
            seed=bootstrap[f"{name}_seed"],
        )
        intervals[name] = (lo, hi)
    low = min(bounds[0] for bounds in intervals.values())
    high = max(bounds[1] for bounds in intervals.values())
    result["verdict"] = "win" if low > 0 else "loss" if high < 0 else "inconclusive"
    return result
