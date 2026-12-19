#!/usr/bin/env python3
"""Plot the fixed-recipe folds saved by scripts/validate_walk_forward.py.

Download the retrain-walk-forward-validation artifact from a model retrain, then run
python scripts/research/walk_forward.py --report retrain_walk_forward.json --horizon 7
"""

from __future__ import annotations

import argparse
import json
import os
from math import isfinite
from pathlib import Path
from typing import Any

import pandas as pd

# Shared defaults for the exploratory experiment scripts.
DEFAULT_PARAMS: dict[str, Any] = {
    "n_estimators": 2000,
    "learning_rate": 0.03,
    "max_depth": 7,
    "num_leaves": 63,
    "subsample": 0.8,
    "colsample_bytree": 0.7,
    "reg_alpha": 0.05,
    "reg_lambda": 0.1,
}


_REPO = Path(__file__).resolve().parents[2]  # scripts/research/ → repo root


def get_data_dir() -> Path:
    return Path(os.getenv("DATA_DIR", str(_REPO / "data")))


def load_training_frame(ml_dir: Path, horizon: int) -> pd.DataFrame:
    path = ml_dir / f"training_T{horizon}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"Missing {path} — run apps/ml/feature_engineering.py first.")
    df = pd.read_parquet(path)
    if "__earnings_date" not in df.columns:
        raise ValueError("Parquet must include __earnings_date for calendar splits.")
    df = df.copy()
    df["__earnings_date"] = pd.to_datetime(df["__earnings_date"])
    df = df.sort_values("__earnings_date").reset_index(drop=True)
    return df


def feature_target_split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    target_col = "target"
    meta_cols = [c for c in df.columns if c.startswith("__")]
    feature_cols = [c for c in df.columns if c != target_col and c not in meta_cols]
    X = df[feature_cols]
    y = df[target_col]
    ed = df["__earnings_date"]
    return X, y, ed


def fold_table(report: dict[str, Any], horizon: int) -> pd.DataFrame:
    if not isinstance(report, dict) or report.get("schema") != "quantiv.walk-forward-validation.v1":
        raise ValueError("Expected a walk-forward validation report")
    horizons = report.get("horizons")
    result = horizons.get(str(horizon)) if isinstance(horizons, dict) else None
    if not isinstance(result, dict) or not result.get("folds"):
        raise ValueError(f"No validation folds recorded for T-{horizon}")
    if result.get("metric_scope") != "fixed_recipe_training_procedure_walk_forward":
        raise ValueError("Expected fixed-recipe walk-forward metrics")
    if result.get("baseline_name") != "cohort_matched_straddle_or_historical_median":
        raise ValueError("Expected the cohort-matched baseline")

    rows = []
    for fold in result["folds"]:
        # The gate retains this field name for both straddle and historical median errors.
        baseline = fold["baseline_straddle_mae"]
        model = fold["model_mae"]
        if not all(type(value) in (float, int) and isfinite(value) and value >= 0 for value in (model, baseline)):
            raise ValueError("Fold MAE must be finite and nonnegative")
        if type(fold["rows_validation"]) is not int or fold["rows_validation"] <= 0:
            raise ValueError("Expected a positive matched row count")
        rows.append({
            "horizon": horizon,
            "horizon_status": result["status"],
            "validation_start": fold["validation_start"],
            "validation_end": fold["validation_end"],
            "rows_train": fold["rows_train"],
            "matched_rows": fold["rows_validation"],
            "model_mae_pp": 100 * model,
            "matched_baseline_mae_pp": 100 * baseline,
            "report_status": report["status"],
            "metric_scope": result["metric_scope"],
            "assessment_scope": result["assessment_scope"],
        })
    return pd.DataFrame(rows)


def plot_mae(results: pd.DataFrame, out_path: Path, title: str) -> None:
    import matplotlib.pyplot as plt

    labels = results["validation_end"]
    fig, ax = plt.subplots(figsize=(10, 4.5), layout="constrained")
    ax.plot(labels, results["model_mae_pp"], marker="o", label="Model")
    ax.plot(labels, results["matched_baseline_mae_pp"], marker="x", linestyle="--",
            label="Matched straddle or historical median")
    ax.set_xlabel("Validation window end")
    ax.set_ylabel("Mean absolute error (percentage points)")
    ax.set_title(title)
    ax.legend()
    ax.grid(True, alpha=0.3)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    data_dir = get_data_dir()
    parser.add_argument("--report", type=Path, default=data_dir / "validation" / "retrain_walk_forward.json")
    parser.add_argument("--horizon", type=int, default=7, help="Days until earnings (default 7).")
    parser.add_argument("--output", type=Path, help="PNG path (requires matplotlib).")
    parser.add_argument("--csv", type=Path, help="Optional CSV path for the fold table.")
    args = parser.parse_args()

    try:
        report = json.loads(args.report.read_text())
        results = fold_table(report, args.horizon)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(f"Cannot read {args.report}: {exc}")

    result = report["horizons"][str(args.horizon)]
    print(f"Report {report['status']} | {result['metric_scope']} | {result['assessment_scope']}")
    print(results.drop(columns=["report_status", "metric_scope", "assessment_scope"]).to_string(index=False))
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        results.to_csv(args.csv, index=False)
        print(f"Wrote CSV: {args.csv}")

    out_png = args.output or data_dir / "ml_training" / f"walk_forward_mae_T{args.horizon}.png"
    title = f"Fixed-recipe walk-forward | T-{args.horizon} | Horizon gate {result['status']}"
    try:
        plot_mae(results, out_png, title)
    except ModuleNotFoundError as exc:
        if exc.name != "matplotlib":
            raise
        if args.output:
            parser.error("Install matplotlib to use --output")
        print("Skipped plot because matplotlib is unavailable.")
    else:
        print(f"Wrote plot: {out_png}")


if __name__ == "__main__":
    main()
