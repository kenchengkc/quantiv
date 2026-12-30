import hashlib
import json

import pandas as pd
import pytest

from research import earnings_experiments as experiment
from research import short_interest as short


@pytest.fixture
def archive(tmp_path, monkeypatch):
    files = {}
    manifest = tmp_path / "sources.json"
    monkeypatch.setattr(short, "SOURCES", manifest)

    def save(day, published, modified, rows):
        path = tmp_path / f"shrt{day.replace('-', '')}.csv"
        raw = pd.DataFrame(rows, columns=["symbolCode", "currentShortPositionQuantity",
                                          "averageDailyVolumeQuantity", "marketClassCode", "stockSplitFlag"])
        raw["settlementDate"] = day
        raw["daysToCoverQuantity"] = 1
        raw["previousShortPositionQuantity"] = 999
        raw["revisionFlag"] = "R"
        raw.to_csv(path, sep="|", index=False)
        files[day] = {"published": published, "modified_utc": modified + "T23:00:00Z",
                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        manifest.write_text(json.dumps(files))
        return path

    return save


def test_exact_symbol_latest_eligible_file_and_both_date_cutoffs(tmp_path, archive):
    archive("2025-01-15", "2025-01-27", "2025-01-24", [("A", 50, 100, "NYSE", ""), ("B", 3, 1, "NNM", "")])
    archive("2025-01-31", "2025-02-11", "2025-02-17", [("A", 12, 4, "SC", "")])
    # On February 13 the December replacement is newer than the available January 15 file.
    archive("2024-12-31", "2025-01-10", "2025-02-12", [("A", 300, 1, "NYSE", "")])
    rows = pd.DataFrame({
        "__symbol": list("AAAABAAA"),
        "__snapshot_date": pd.to_datetime(["2025-02-18", "2025-01-27", "2025-01-28", "2025-02-17",
                                           "2025-02-18", "2025-03-17", "2025-03-18", "2025-02-13"]),
    }, index=[4, 8, 9, 3, 5, 1, 2, 6])
    result = short.short_interest(rows, tmp_path)
    assert result.index.equals(rows.index)
    assert result.dropna().to_dict() == {4: 3., 9: .5, 3: .5, 1: 3., 6: .5}


def test_mismatched_settlement_is_rejected(archive):
    path = archive("2025-01-15", "2025-01-27", "2025-01-28", [("A", 3, 1, "NYSE", "")])
    with pytest.raises(ValueError, match="settlement mismatch"):
        short._days_to_cover(path.read_bytes(), "2025-01-31")


def test_ambiguity_split_and_invalid_volume_stay_missing(tmp_path, archive):
    path = archive("2025-01-15", "2025-01-27", "2025-01-28", [
        ("A", 0, 10, "NYSE", ""), ("B", 2, 0, "NYSE", ""), ("C", -1, 1, "NNM", ""),
        ("D", 4, 1, "NNM", "S"), ("E", 1, 2, "OTC", ""), ("F", 2, 4, "SC", ""),
        ("F", 1, 2, "OTC", ""), ("NA", 20, 5, "AMEX", ""), ("H.B", 4, 5, "NYSE", ""),
    ])
    rows = pd.DataFrame({"__snapshot_date": pd.Timestamp("2025-02-04"),
                         "__symbol": [*list("ABCDEF"), "NA", "H-B"]})
    assert short.short_interest(rows, tmp_path).dropna().to_dict() == {0: 0., 6: 4.}
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        short.short_interest(rows, tmp_path)


def test_two_features_cannot_be_combined(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["runner", "data", "tuned", "--leverage", "sec", "--short-interest", "finra"])
    with pytest.raises(SystemExit) as exc:
        experiment.main()
    assert exc.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err
