import json
import sys

import pandas as pd
import pytest

from research import walk_forward


@pytest.fixture
def report():
    fold = {
        "validation_start": "2026-04-16",
        "validation_end": "2026-06-14",
        "rows_train": 3000,
        "rows_validation": 125,
        "model_mae": 0.055,
        "baseline_straddle_mae": 0.05,
    }
    return {
        "schema": "quantiv.walk-forward-validation.v1",
        "status": "failed",
        "horizons": {
            "7": {
                "metric_scope": "fixed_recipe_training_procedure_walk_forward",
                "baseline_name": "cohort_matched_straddle_or_historical_median",
                "assessment_scope": "supported_serving_cohorts",
                "status": "failed",
                "folds": [fold],
                "all_source_diagnostics": {"folds": [{**fold, "model_mae": 0.02}]},
            }
        },
    }


def test_replay_reports_serving_folds_in_percentage_points(report, tmp_path, monkeypatch, capsys):
    path = tmp_path / "validation" / "retrain_walk_forward.json"
    path.parent.mkdir()
    path.write_text(json.dumps(report))
    csv = tmp_path / "folds.csv"
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["walk_forward.py", "--csv", str(csv)])
    walk_forward.main()

    row = pd.read_csv(csv).iloc[0]
    assert row["matched_rows"] == 125
    assert row["model_mae_pp"] == pytest.approx(5.5)
    assert row["matched_baseline_mae_pp"] == pytest.approx(5.0)
    assert row["validation_start"] == "2026-04-16"
    assert row["validation_end"] == "2026-06-14"
    assert row["horizon_status"] == "failed"
    assert row["report_status"] == "failed"
    assert row["assessment_scope"] == "supported_serving_cohorts"
    output = capsys.readouterr().out
    assert "fixed_recipe_training_procedure_walk_forward" in output
    assert "supported_serving_cohorts" in output


def test_replay_rejects_missing_horizon_or_unknown_baseline(report):
    with pytest.raises(ValueError, match="T-1"):
        walk_forward.fold_table(report, 1)
    report["horizons"]["7"]["baseline_name"] = "unmatched"
    with pytest.raises(ValueError, match="baseline"):
        walk_forward.fold_table(report, 7)


def test_replay_rejects_empty_or_nonfinite_fold_results(report):
    folds = report["horizons"]["7"]["folds"]
    folds[0]["model_mae"] = float("nan")
    with pytest.raises(ValueError, match="MAE"):
        walk_forward.fold_table(report, 7)
    folds[0].update(model_mae=0.05, rows_validation=0)
    with pytest.raises(ValueError, match="matched row count"):
        walk_forward.fold_table(report, 7)
    folds.clear()
    with pytest.raises(ValueError, match="folds"):
        walk_forward.fold_table(report, 7)
