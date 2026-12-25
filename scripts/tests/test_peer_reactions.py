from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest

from research import earnings_experiments as experiment
from research.peer_reactions import peer_moves


DAY = pd.Timestamp("2025-01-31")


def _report(symbol, day, move, *, delay=0, lead=1, volatility=.20, volume=300.):
    event = DAY + pd.Timedelta(days=day)
    close = event + pd.Timedelta(days=delay)
    return {
        "__symbol": symbol, "__earnings_date": event,
        "__snapshot_date": event - pd.Timedelta(days=lead),
        "__pre_price_date": close - pd.Timedelta(days=1), "__post_price_date": close,
        "__label_available_at": close, "target": move,
        "parkinson_rv_20d": volatility, "__dollar_volume": volume,
    }


def test_reaction_enters_only_after_the_available_close():
    rows = pd.DataFrame([
        _report("SELF", 7, .50, lead=7), _report("SELF", 7, .50, lead=6),
        _report("SELF", -7, .90), _report("OLD", -31, .90),
        _report("A", -20, .01), _report("B", -15, .02), _report("C", -10, .03),
        _report("D", -5, .04), _report("E", -3, .05),
        _report("LATE", -1, .90, delay=1), _report("FUTURE", 1, .90),
    ])
    moves = peer_moves(rows)
    assert moves.iloc[:2].tolist() == pytest.approx([.03, .035])

    # Change all outcomes unavailable on the first snapshot, including an earlier announcement.
    rows.loc[rows.__label_available_at >= DAY, "target"] = 0.
    changed = peer_moves(rows.sample(frac=1, random_state=42))
    assert changed.loc[[0, 1]].tolist() == pytest.approx([.03, .025])


def test_one_vote_per_other_ticker_and_last_pre_report_characteristics():
    rows = pd.DataFrame([
        _report("SELF", 7, .90, lead=7), _report("A", -30, .00, volatility=.25),
        _report("B", -12, .02, volume=100.), _report("C", -10, .03, volume=900.),
        _report("D", -8, .04, volatility=.16), _report("E", -3, .05),
        _report("A", -30, .00, lead=3, volatility=.8), _report("E", -3, .05, lead=2),
        _report("E", -21, .90), _report("HIGH", -1, .90, volume=901.),
        _report("LOW", -1, .90, volatility=.159), _report("BAD", -1, .90, volume=np.inf),
    ])
    assert peer_moves(rows).loc[0] == pytest.approx(.03)
    # A missing descriptor on the latest report cannot revive a superseded one.
    rows.loc[5, "__dollar_volume"] = 0.
    assert np.isnan(peer_moves(rows).loc[0])


def test_inconsistent_prices_or_cross_lead_reactions_fail_closed():
    rows = pd.DataFrame([_report("A", -1, .10), _report("A", -1, .11, lead=2)])
    with pytest.raises(ValueError, match="Conflicting"):
        peer_moves(rows)
    rows.loc[1, "__post_price_date"] = DAY
    with pytest.raises(ValueError, match="chronology"):
        peer_moves(rows)


@pytest.mark.parametrize("industry", [None, 4, 3])
def test_only_peer_model_gets_new_feature_and_no_rows_are_dropped(monkeypatch, industry):
    frame = pd.DataFrame([
        _report("A", -60, .04), _report("B", -55, .05), _report("C", 1, .02),
        _report("D", 4, .04), _report("E", 10, .05), _report("F", 18, .03),
    ]).assign(__lead=1, hist_move_med_4q=.1, straddle_pct=np.nan, __cohort="optionless",
             __peer_move=[np.nan, .05, .03, np.nan, .06, .02])
    frame.loc[[0, 4], ["__cohort", "straddle_pct"]] = ["strict_options", .08]
    frame.loc[5, "hist_move_med_4q"] = np.nan
    if industry:
        frame["__classified"] = True
    if industry == 3:
        frame["__sic4_supported"] = [False, True, False, False, True, True]
    calls = []

    def predict(train, test, lead, *, tune):
        x, _, _ = experiment.feature_target_split(train)
        calls.append(x.columns.tolist())
        assert lead == 1 and tune
        return pd.Series(.03 if "peer_move" in x else .05, index=test.index)

    monkeypatch.setattr(experiment, "_predict", predict)
    with ThreadPoolExecutor(max_workers=1) as pool:
        scores = experiment.evaluate_window(frame, DAY, DAY + pd.Timedelta(days=20), tune=True, pool=pool)
    assert len(calls) == 2
    assert calls[0] == ["parkinson_rv_20d", "hist_move_med_4q", "straddle_pct"]
    assert calls[1] == [*calls[0], "peer_move"]
    assert scores.peers.tolist() == pytest.approx([.03, .05, .05, .03])
    report = experiment.summarize(scores)
    assert (report["matched"], report["excluded"], report["matched_optionless_with_peers"]) == (3, 1, 1)
    assert report["saved_vs_reference_pp"] == pytest.approx({"peers": 2 / 3})
    assert report["by_cohort"]["strict_options"]["saved_vs_reference_pp"]["peers"] == 0
    if industry:
        assert report["peer_definition"] == f"sec_sic_{industry}"
        assert report["matched_optionless_classified"] == 2
        assert report["supported_optionless"]["matched"] == 1
        assert report["supported_optionless"]["saved_vs_reference_pp"]["peers"] == pytest.approx(2.)
    else:
        assert "matched_optionless_classified" not in report
    if industry == 3:
        assert report["newly_supported_optionless"] == report["supported_optionless"]
        assert report["previously_supported_optionless"] is None
        # Restoring the missing baseline should score the fourth eligible row separately.
        scores.loc[5, "calibrated"] = .03
        split = experiment.summarize(scores)
        assert split["previously_supported_optionless"]["matched"] == 1
        assert split["newly_supported_optionless"] == report["newly_supported_optionless"]
    else:
        assert "newly_supported_optionless" not in report
