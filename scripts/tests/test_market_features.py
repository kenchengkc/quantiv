import hashlib
import json

import duckdb
import numpy as np
import pandas as pd
import pytest

from ml.data_reconciliation import _canonical_id
from research import earnings_experiments as experiment
from research import market_features as market


def test_liquidity_uses_positive_snapshot_inputs_only():
    rows = pd.DataFrame({
        "__dollar_volume": [100., 0., np.inf, 1., 1., 10., 1e308],
        "volume_ratio_20d": [.5, 1., 1., -1., np.nan, 0., .01],
    }, index=range(8, 15))
    assert market.liquidity(rows).dropna().to_dict() == {8: pytest.approx(np.log(200.))}


def test_market_features_cannot_be_combined(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["runner", "data", "tuned", "--liquidity", "--overnight-gap", "prices"])
    with pytest.raises(SystemExit) as exc:
        experiment.main()
    assert exc.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


@pytest.fixture
def history(tmp_path):
    days = pd.bdate_range("2025-04-21", "2025-08-01").difference(pd.to_datetime([
        "2025-05-26", "2025-06-19", "2025-07-04",
    ]))
    bars = pd.DataFrame({"act_symbol": "A", "date": days, "open": 100., "close": 100.})

    def compute(prices, *, events=(), dividends=(), splits=(), end=days[-1], corrupt=None):
        def save(path, rows):
            file = tmp_path / path
            file.parent.mkdir(parents=True, exist_ok=True)
            rows.to_parquet(file, index=False)
            return hashlib.sha256(file.read_bytes()).hexdigest()

        src = "parquet/ohlcv/year=2025/month=04/2025-04-21.parquet"
        manifest = {"files": [{"path": src, "sha256": save(src, prices)}]}
        release = _canonical_id(manifest).removeprefix("sha256:")
        dest = tmp_path / "control/releases" / (release + ".json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(dict(manifest, release_id=release)))
        calendar = pd.DataFrame(events, columns=["date", "timing"]).assign(act_symbol="A")
        cal_hash = save("models/candidates/test/inputs/calendar.parquet", calendar)
        datasets = {}
        for name, dates in [("dividends", dividends), ("splits", splits)]:
            path = name + ".parquet"
            digest = save(path, pd.DataFrame({"ex_date": pd.to_datetime(dates), "act_symbol": "A"}))
            datasets[name] = {"partition": path, "partition_sha256": digest}
        actions = {"query_start": "2025-04-21", "symbol_window_ends": {"A": str(end.date())},
                   "datasets": datasets, "covered_symbols": ["A"]}
        report = {"calendar_source": {"path": "calendar.parquet", "sha256": cal_hash},
                  "release_id": release, "corporate_actions": actions}
        receipt = {"bundle_id": "test", "source_admission": {"report": report}}
        frame = pd.DataFrame({"__symbol": "A", "__snapshot_date": days}, index=range(10, len(days) + 10))
        if corrupt == "manifest":
            dest.write_text(json.dumps({"files": [], "release_id": release}))
        if corrupt == "bars":
            (tmp_path / src).write_bytes(b"changed")
        return market.overnight_gap(frame, tmp_path, receipt)

    return bars, compute


def test_gap_uses_only_consecutive_sessions_and_the_snapshot_open(history):
    bars, compute = history
    bars["open"] = 103.
    bars.loc[26:50, "open"] = 99.
    gaps = compute(bars)
    assert gaps.index[0] == 10
    assert gaps.iloc[:50].isna().all()
    assert gaps.iloc[50] == pytest.approx(.02)
    bars.loc[51:, "open"] = 150.
    assert compute(bars).iloc[50] == gaps.iloc[50]
    # Missing a bar removes both its opening and the next day's usable prior close.
    missing = compute(bars.drop(index=20))
    assert pd.isna(missing.iloc[51])
    assert missing.iloc[52] == pytest.approx(.02)


def test_gap_excludes_actions_and_earnings_without_extending_window(history):
    bars, compute = history
    days = bars.date
    # A Friday after-close announcement disqualifies the following Monday.
    friday = days[days.dt.weekday.eq(4)].iloc[3]
    bars.loc[[days[days.eq(friday)].index[0] + 1, 26, 30, 31, 38, 42], "open"] = 150.
    gaps = compute(bars, events=[(friday, "amc"), (days[26], "bmo"), (days[30], "unknown")],
                   dividends=[days[38]], splits=[days[42]], end=days[60])
    assert pd.isna(gaps.iloc[55])
    assert gaps.iloc[56] == 0
    assert pd.isna(gaps.iloc[61])
    # An action today removes one gap, not the rest of the usable history.
    assert compute(bars, dividends=[days[60]], splits=[days[60]]).iloc[60] == 0
    bars.loc[15:25, "open"] = 0
    assert pd.isna(compute(bars).iloc[66])


def test_gap_rejects_ambiguous_prices(history):
    bars, compute = history
    with pytest.raises(duckdb.InvalidInputException, match="Duplicate daily price"):
        compute(pd.concat([bars, bars.iloc[[34]]]))


@pytest.mark.parametrize("corrupt", ["manifest", "bars"])
def test_gap_requires_the_original_release(history, corrupt):
    bars, compute = history
    with pytest.raises(ValueError, match="mismatch"):
        compute(bars, corrupt=corrupt)
