import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from research import earnings_benchmark as benchmark
from research.earnings_archive import fit_scale, validate_split


def test_offline_replay_uses_no_external_packages():
    result = subprocess.run(
        [sys.executable, "-S", "-m", "research.earnings_benchmark", "--json"],
        cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, check=True,
    )
    report = json.loads(result.stdout)
    combined = report["combined"]
    assert (combined["events"], combined["matched"], combined["available"]) == (7592, 130236, 141238)
    assert combined["raw_gain_pct"] == pytest.approx(17.703196, abs=1e-5)
    assert combined["calibrated_gain_pct"] == pytest.approx(4.616541, abs=1e-5)
    options = report["strict_options"]
    assert options["calibrated_gain_pct"] == pytest.approx(1.237747, abs=1e-5)
    assert options["advantage_ci95_pp"][0] < 0 < options["advantage_ci95_pp"][1]
    assert report["optionless"]["advantage_ci95_pp"][0] > 0
    assert report["optionless"]["calibrated_gain_pct"] == pytest.approx(5.508046, abs=1e-5)
    assert report["optionless"]["excluded"] == 11002
    assert len(options["horizons"]) == 25
    assert options["horizons"][0]["matched"] == 1776


def test_scale_minimizes_absolute_error_with_weights():
    # A median of unweighted ratios would predict 2 instead of 0.5.
    assert fit_scale(np.array([1., 1., 10., 0., np.nan]), np.array([2., 3., 5., 10., 2.])) == .5
    with pytest.raises(ValueError):
        fit_scale(np.array([0., np.nan]), np.array([1., 2.]))


def test_cutoff_and_event_identity():
    cutoff = pd.Timestamp("2026-03-26")
    labels = pd.Series([cutoff - pd.Timedelta(days=1)])
    forecasts = pd.DataFrame({"event_id": ["A"], "snapshot_date": [cutoff]})
    validate_split(labels, forecasts, cutoff)
    for invalid in (cutoff, pd.NaT):
        with pytest.raises(ValueError, match="label"):
            validate_split(pd.Series([invalid]), forecasts, cutoff)
    with pytest.raises(ValueError, match="snapshot"):
        validate_split(labels, forecasts.assign(snapshot_date=labels), cutoff)
    with pytest.raises(ValueError, match="event"):
        validate_split(labels, pd.concat([forecasts, forecasts]), cutoff)


def test_changed_aggregate_cannot_report_reference_results(tmp_path):
    path = tmp_path / "totals.json"
    path.write_bytes(benchmark.EVIDENCE.read_bytes() + b" ")
    with pytest.raises(ValueError, match="digest"):
        benchmark.read_evidence(path)
