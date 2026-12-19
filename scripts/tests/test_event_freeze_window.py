from datetime import date
from pathlib import Path
import tomllib

import duckdb
import pytest

import check_event_freeze_window as gate


def test_worker_schedules_all_six_utc_slots_with_two_shared_triggers():
    config = Path(__file__).resolve().parents[2] / "workers/daily-refresh-scheduler/wrangler.toml"
    crons = tomllib.loads(config.read_text())["triggers"]["crons"]
    assert len(crons) == 2
    slots = []
    for cron in crons:
        minutes, hours, *days = cron.split()
        assert days == ["*", "*", "*"]
        slots.extend((int(h), int(m)) for h in hours.split(",") for m in minutes.split(","))
    assert sorted(slots) == [(1, 30), (2, 30), (6, 0), (6, 10), (7, 0), (7, 10)]


@pytest.mark.parametrize(
    ("now", "run", "session"),
    [
        ("2027-03-13T02:30:00Z", "true", "2027-03-12"),
        ("2027-03-16T01:30:00Z", "true", "2027-03-15"),
        ("2027-03-16T06:30:00Z", "false", "2027-03-16"),  # queued past midnight ET
        ("2027-01-19T02:30:00Z", "false", None),  # market holiday
    ],
)
def test_evening_dispatch_checks_runner_time_in_new_york(tmp_path, monkeypatch, now, run, session):
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr("sys.argv", ["freeze", "--phase", "schedule", "--now", now])
    assert gate.main() == 0
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert values["run"] == run
    assert values.get("session_date") == session


@pytest.mark.parametrize(
    ("ohlcv_date", "options_date", "ready", "reason"),
    [
        (date(2026, 10, 2), date(2026, 10, 2), "true", "current_session_inputs"),
        (date(2026, 10, 2), date(2026, 10, 1), "false", "source_lag_ohlcv_2026-10-02_options_2026-10-01"),
        (date(2026, 10, 1), date(2026, 10, 2), "false", "source_lag_ohlcv_2026-10-01_options_2026-10-02"),
        (date(2026, 10, 2), None, "false", "source_lag_ohlcv_2026-10-02_options_None"),
        (None, date(2026, 10, 2), "false", "source_lag_ohlcv_None_options_2026-10-02"),
    ],
)
def test_data_gate_uses_canonical_market_views(
    tmp_path, monkeypatch, ohlcv_date, options_date, ready, reason
):
    db = tmp_path / "market.duckdb"
    with duckdb.connect(str(db)) as connection:
        # setup_duckdb_from_parquet publishes these views with a DATE column.
        # The collector must consume that contract, including empty feeds.
        for name, source_date in (("v_ohlcv", ohlcv_date), ("v_options", options_date)):
            connection.execute(f"CREATE TABLE source_{name} (date DATE)")
            if source_date is not None:
                connection.execute(f"INSERT INTO source_{name} VALUES (?)", [source_date])
            connection.execute(f"CREATE VIEW {name} AS SELECT * FROM source_{name}")
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(
        "sys.argv",
        ["freeze", "--phase", "data", "--db", str(db), "--now", "2026-10-02T21:30:00-04:00"],
    )

    assert gate.main() == 0
    assert output.read_text().splitlines() == [
        f"ready={ready}", f"reason={reason}", "session_date=2026-10-02"
    ]


@pytest.mark.parametrize(
    ("now", "reason"),
    [
        ("2026-10-03T21:30:00-04:00", "not_market_session"),
        ("2026-11-27T12:59:00-05:00", "market_session_not_closed"),
        ("2026-10-02T21:30:00-04:00", "missing_duckdb"),
    ],
)
def test_data_gate_remains_closed_before_inputs_are_eligible(tmp_path, monkeypatch, now, reason):
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(
        "sys.argv", ["freeze", "--phase", "data", "--db", str(tmp_path / "missing.duckdb"), "--now", now]
    )

    assert gate.main() == 0
    assert output.read_text().splitlines() == ["ready=false", f"reason={reason}"]
