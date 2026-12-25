from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest

from research import earnings_experiments as experiment
from research.volatility_history import volatility_history


DAY = pd.Timestamp("2025-01-10")


def _report(day, move, vol, *, lead=1, lag=0, ticker="A"):
    event = DAY + pd.Timedelta(days=day)
    close = event + pd.Timedelta(days=lag)
    return {
        "__symbol": ticker, "__earnings_date": event, "__lead": lead,
        "__snapshot_date": event - pd.Timedelta(days=lead),
        "__pre_price_date": close - pd.Timedelta(days=1), "__post_price_date": close,
        "__label_available_at": close, "target": move, "parkinson_rv_20d": vol,
    }


def test_one_ratio_per_report_at_the_last_pre_report_snapshot():
    frame = pd.DataFrame([
        _report(-360, .02, .20), _report(-270, .08, .40),
        _report(-180, .09, .30), _report(-90, .04, .10),
        _report(-90, .04, .80, lead=3), _report(-7, .50, .10, ticker="B"),
        _report(-1, .09, .10, lag=1), _report(7, .10, .20, lead=7), _report(7, .10, .20, lead=6),
    ]).sample(frac=1, random_state=42)
    result = volatility_history(frame)
    assert result.index.equals(frame.index)
    # Ratios .1, .2, .3, .4. The close available on DAY enters the following day.
    assert result.loc[[7, 8]].tolist() == pytest.approx([.05, .07])
    frame.loc[frame.__label_available_at >= DAY, "target"] = 0.
    changed = volatility_history(frame)
    assert changed.loc[[7, 8]].tolist() == pytest.approx([.05, .05])


def test_missing_volatility_cannot_extend_the_window_and_zero_moves_count():
    frame = pd.DataFrame([
        _report(-500, .10, .20), _report(-400, .00, .20), _report(-300, .15, 0.),
        _report(-200, .15, np.inf), _report(-100, .20, np.nan), _report(1, .50, .20),
    ])
    assert pd.isna(volatility_history(frame).loc[5])
    frame.loc[4, "parkinson_rv_20d"] = .50
    assert volatility_history(frame).loc[5] == pytest.approx(.04)
    frame.loc[5, "parkinson_rv_20d"] = 0.
    assert pd.isna(volatility_history(frame).loc[5])


def test_history_is_an_isolated_candidate_and_preserves_fallbacks(monkeypatch):
    frame = pd.DataFrame([
        _report(-300, .05, .2), _report(-150, .06, .3),
        _report(1, .02, .1), _report(8, .03, .2, ticker="B"), _report(15, .05, .2),
    ]).assign(hist_move_med_4q=.1, straddle_pct=np.nan, __cohort="optionless")
    frame.loc[[0, 4], ["__cohort", "straddle_pct"]] = ["strict_options", .08]
    frame["__volatility_history"] = volatility_history(frame)
    inputs = []

    def predict(train, test, lead, *, tune):
        x, _, _ = experiment.feature_target_split(train)
        inputs.append(x.columns.tolist())
        return pd.Series(.03 if "volatility_history" in x else .05, index=test.index)

    monkeypatch.setattr(experiment, "_predict", predict)
    with ThreadPoolExecutor(max_workers=1) as pool:
        scores = experiment.evaluate_window(frame, DAY, DAY + pd.Timedelta(days=20), tune=True, pool=pool)
    assert inputs[0] == ["parkinson_rv_20d", "hist_move_med_4q", "straddle_pct"]
    assert inputs[1] == [*inputs[0], "volatility_history"]
    assert scores.volatility_history.tolist() == pytest.approx([.03, .05, .05])
    report = experiment.summarize(scores)
    assert report["matched"] == 3
    assert report["matched_optionless_with_volatility_history"] == 1
    assert report["supported_optionless"]["matched"] == 1
    assert report["saved_vs_reference_pp"] == pytest.approx({"volatility_history": 2 / 3})
    assert "peer_definition" not in report
