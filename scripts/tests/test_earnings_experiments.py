from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from research import earnings_experiments as experiment


def _rows(lead):
    dates = pd.date_range("2023-01-01", periods=120, freq="7D")
    options = np.arange(len(dates)) % 2 == 0
    return pd.DataFrame({
        "__symbol": np.where(options, "A", "B"),
        "__earnings_date": dates,
        "__snapshot_date": dates - pd.Timedelta(days=lead),
        "__label_available_at": dates + pd.Timedelta(days=1),
        "__cohort": np.where(options, "strict_options", "optionless"),
        "straddle_pct": np.where(options, .08, np.nan),
        "hist_move_med_4q": .10,
        "target": np.where(options, .04, .06),
    })


def test_only_verified_development_rows_are_loaded(tmp_path, monkeypatch):
    monkeypatch.setattr(experiment, "LEADS", [1])
    path = tmp_path / "development_T1.parquet"
    rows = _rows(1)
    rows.to_parquet(path)
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps({"evidence_files": [
        {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()},
    ]}))
    evidence = {"receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(), "cutoff": "2026-03-26"}
    monkeypatch.setattr(experiment, "read_evidence", lambda _: evidence)
    loaded = experiment.load_development(tmp_path)
    assert len(loaded) == len(rows)
    evidence["cutoff"] = rows.__label_available_at.max()
    with pytest.raises(ValueError, match="boundary"):
        experiment.load_development(tmp_path)
    path.write_bytes(b"untrusted")
    with pytest.raises(ValueError, match="digest"):
        experiment.load_development(tmp_path)


def test_selection_calibration_excludes_stop_labels_and_residuals_are_signed(monkeypatch):
    rows = _rows(1)
    train, test = rows.iloc[:100].copy(), rows.iloc[100:].copy()
    # Late observations dominate the full calibration, but cannot influence the inner fit.
    late = (train.index >= 75) & train.__cohort.eq("optionless")
    train.loc[late, ["hist_move_med_4q", "target"]] = [1., .8]
    test.loc[101, "hist_move_med_4q"] = 0.
    test.loc[103, "hist_move_med_4q"] = np.nan
    offsets = experiment.calibrate(train, pd.concat([train, test]))
    assert offsets.loc[100] == pytest.approx(.04)
    assert offsets.loc[101] == 0
    assert np.isnan(offsets.loc[103])
    assert offsets.loc[105] == pytest.approx(.08)

    def select(x, y, x_stop, y_stop, lead, **kwargs):
        assert set(x.columns) == {"straddle_pct", "hist_move_med_4q"}
        assert np.allclose(y, 0.)
        assert y_stop.loc[75] == pytest.approx(.8 - .6)
        assert train.loc[x.index, "__label_available_at"].max() < train.loc[x_stop.index, "__snapshot_date"].min()
        return SimpleNamespace(get_params=dict, booster_=SimpleNamespace(num_trees=lambda: 7)), {}

    class Correction:
        def __init__(self, n_estimators):
            assert n_estimators == 7

        def fit(self, x, y, sample_weight):
            assert y.loc[1] == pytest.approx(.06 - .08)
            assert y.loc[75] == pytest.approx(0.)

        def predict(self, x):
            return np.full(len(x), -.03)

    monkeypatch.setattr(experiment, "train_point_model", select)
    monkeypatch.setattr(experiment.lightgbm, "LGBMRegressor", Correction)
    prediction = experiment._predict(train, test, 1, tune=False, offsets=offsets)
    assert prediction.loc[105] == pytest.approx(.05)
    assert prediction.loc[101] == 0.


def test_independent_arms_keep_options_fixed_and_purge_at_the_earliest_snapshot(monkeypatch):
    frame = pd.concat([_rows(h).assign(__lead=h) for h in (1, 25)], ignore_index=True)
    start = pd.Timestamp("2025-01-01")
    end = pd.Timestamp("2025-04-01")
    cutoff = start - pd.Timedelta(days=25)
    boundary = frame.index[frame.__earnings_date.eq("2024-12-01")]
    frame.loc[boundary, "__label_available_at"] = cutoff
    calls = []

    def predict(train, test, lead, *, tune, offsets=None):
        assert train.__label_available_at.max() < cutoff
        assert test.__earnings_date.between(start, end, inclusive="left").all()
        assert tune
        if lead is None:
            assert offsets is None
            assert set(train.lead_days) == {1, 25}
            assert train.index.is_unique
        else:
            assert "lead_days" not in train
            assert set(train.__lead) == {lead}
        calls.append((lead, offsets is not None))
        value = .04 if offsets is None else .05
        return pd.Series(.07 if lead is None else value, index=test.index)

    monkeypatch.setattr(experiment, "_predict", predict)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = experiment.evaluate_window(frame, start, end, tune=True, pool=pool)
    assert len(calls) == 5
    assert set(calls) == {(None, False), (1, False), (1, True), (25, False), (25, True)}
    assert first.groupby(experiment.EVENT).size().eq(2).all()
    assert first.loc[first.__cohort == "strict_options", experiment.MODELS].eq(.04).all().all()
    other = first.loc[first.__cohort == "optionless"]
    assert other.pooled.eq(.07).all() and other.residual.eq(.05).all()


def test_changing_evaluation_labels_cannot_change_any_forecast():
    frame = pd.concat([_rows(h).assign(__lead=h) for h in (1, 25)], ignore_index=True)
    frame["hist_move_med_4q"] += (frame.index % 5) / 100
    start = pd.Timestamp("2025-01-01")
    end = pd.Timestamp("2025-04-01")
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = experiment.evaluate_window(frame, start, end, tune=False, pool=pool)
        frame.loc[frame.__earnings_date >= start, "target"] = .9
        second = experiment.evaluate_window(frame, start, end, tune=False, pool=pool)
    assert (first.target != second.target).all()
    pd.testing.assert_frame_equal(first.drop(columns="target"), second.drop(columns="target"))


def test_common_pairs_and_repeated_event_weighting():
    data = _rows(1).iloc[:3].assign(__lead=1, calibrated=[.04, 0, np.nan],
                                  reference=.02, pooled=.04, residual=.01)
    scores = pd.concat([data, data.iloc[[0]].assign(__lead=2)], ignore_index=True)
    result = experiment.summarize(scores)
    assert (result["matched"], result["events"], result["excluded"]) == (3, 2, 1)
    assert result["mae_pp"]["calibrated"] == pytest.approx(2.)
    assert result["mae_pp"]["reference"] == pytest.approx(8 / 3)
    assert result["equal_event_mae_pp"]["reference"] == pytest.approx(3.)
    assert result["saved_vs_reference_pp"] == pytest.approx({"pooled": 2., "residual": -1.})
    assert result["issuer"]["saved_pp_95"]["pooled"] == pytest.approx([2., 2.])
    assert result["week"]["clusters"] == 2
    with pytest.raises(ValueError, match="Duplicate"):
        experiment.summarize(pd.concat([scores, scores]))
    scores.loc[0, "pooled"] = np.nan
    with pytest.raises(ValueError, match="incomplete"):
        experiment.summarize(scores)


@pytest.mark.parametrize("candidate", [
    "total_assets", "earnings_unpredictability", "liquidity", "overnight_gap", "leverage", "short_interest",
])
def test_single_input_keeps_both_controls_and_fallback_rows(monkeypatch, candidate):
    frame = pd.DataFrame({
        "__earnings_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2025-01-01", "2025-01-02", "2025-01-10"]),
        "__symbol": list("ABCDE"), "__lead": 1, "target": .04, "hist_move_med_4q": .1,
        "__cohort": ["strict_options"] + ["optionless"] * 3 + ["strict_options"], "straddle_pct": .09,
        "__dollar_volume": 200., "__" + candidate: [1., 3., 0., np.nan, 2.],
    })
    frame["__label_available_at"] = frame.__earnings_date
    frame["__snapshot_date"] = frame.__earnings_date - pd.Timedelta(days=1)
    inputs = []

    def predict(train, test, lead, *, tune):
        x, _, _ = experiment.feature_target_split(train)
        inputs.append(set(x.columns))
        return pd.Series(.04 if candidate in x else .05, index=test.index)

    monkeypatch.setattr(experiment, "_predict", predict)
    with ThreadPoolExecutor(max_workers=1) as pool:
        scores = experiment.evaluate_window(frame, pd.Timestamp("2025-01-01"), pd.Timestamp("2025-02-01"),
                                            tune=False, pool=pool)
    assert inputs == [{"straddle_pct", "hist_move_med_4q"}, {"straddle_pct", "hist_move_med_4q", candidate}]
    assert scores[candidate].tolist() == pytest.approx([.04, .05, .05])
    assert scores.calibrated.tolist() == pytest.approx([.04] * 3)
    report = experiment.summarize(scores)
    assert report["matched"] == 3
    assert report["supported_optionless"]["matched"] == 1
    assert set(report["mae_pp"]) == {"reference", "calibrated", candidate}
    assert candidate in report["issuer"]["saved_pp_97.5"]
