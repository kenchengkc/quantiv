import hashlib
import json
from zipfile import ZipFile

import pandas as pd
import pytest

from research import industry_peers as industry


DAY = pd.Timestamp("2025-03-10")


def test_sec_member_checksums_dates_and_leading_zeros(tmp_path, monkeypatch):
    files = {
        "2025q1_form345.zip": ("SUBMISSION.tsv", (
            "FILING_DATE\tISSUERCIK\tISSUERTRADINGSYMBOL\n04-MAR-2025\t0000042\t xyz \n"
        )),
        "2025q1.zip": ("sub.txt", (
            "filed\taccepted\tcik\tsic\n"
            "20250303\t2025-03-04 10:00:00.0\t42\t100\n"
            "20250305\t2025-03-04 18:00:00.0\t43\t9995\n"
        )),
    }
    manifest = tmp_path / "sources.json"
    hashes = {}
    for name, (member, text) in files.items():
        with ZipFile(tmp_path / name, "w") as archive:
            archive.writestr(member, text)
        hashes[name] = hashlib.sha256(text.encode()).hexdigest()
    manifest.write_text(json.dumps(hashes))
    monkeypatch.setattr(industry, "SOURCES", manifest)
    links, codes = industry.read_filings(tmp_path)
    assert links.iloc[0].tolist() == [pd.Timestamp("2025-03-04"), 42, "XYZ"]
    assert codes.day.tolist() == [pd.Timestamp("2025-03-04"), pd.Timestamp("2025-03-05")]
    assert codes.sic.iloc[0] == "0100" and pd.isna(codes.sic.iloc[1])
    with ZipFile(tmp_path / "2025q1.zip", "w") as archive:
        archive.writestr("sub.txt", b"revised")
    with pytest.raises(ValueError, match="digest"):
        industry.read_filings(tmp_path)


def test_snapshot_uses_only_recent_unambiguous_filings():
    def history(records, field):
        rows = pd.DataFrame(records, columns=["day", "cik", field])
        rows.day = DAY + pd.to_timedelta(rows.day, unit="D")
        return rows

    links = history([
        (-180, 1, "OK"), (-1, 1, "OK"), (-1, 2, "OLD"), (-181, 3, "STALE"),
        (-3, 4, "REUSED"), (-1, 5, "REUSED"), (-1, 6, "CLASSA"), (-2, 6, "CLASSB"),
        (-1, 7, "CONFLICT"), (0, 8, "NEW"), (-180, 9, "LIMIT"), (-2, 10, "MISSING"),
    ], "symbol")
    codes = history([
        (-9, 1, "1000"), (0, 1, "2000"), (-181, 2, "1000"), (-1, 3, "1000"),
        (-1, 4, "1000"), (-1, 5, "1000"), (-1, 6, "1000"), (-2, 7, "1000"),
        (-1, 7, "1000"), (-1, 7, "1001"), (-1, 8, "1000"), (-180, 9, "1000"),
        (-2, 10, "1000"), (-1, 10, None),
    ], "sic")
    frame = pd.DataFrame({"__snapshot_date": DAY, "__symbol": links.symbol.unique()})
    frame = frame.sample(frac=1, random_state=42)
    now = industry.classify(frame, links, codes)
    assert now.index.equals(frame.index)
    assert dict(zip(frame.__symbol, now.sic.fillna("-"))) == {
        "OK": "1000", "LIMIT": "1000", "NEW": "-", "REUSED": "-", "CONFLICT": "-",
        "OLD": "-", "STALE": "-", "CLASSA": "-", "CLASSB": "-", "MISSING": "-",
    }
    later = industry.classify(frame.assign(__snapshot_date=DAY + pd.Timedelta(days=1)), links, codes)
    assert later.sic[frame.__symbol == "OK"].item() == "2000"
    assert later.sic[frame.__symbol == "NEW"].item() == "1000"
    assert pd.isna(later.sic[frame.__symbol == "LIMIT"].item())


def test_sic_grouping_preserves_issuer_and_reaction_cutoffs():
    def report(ticker, day, target, lead=1):
        event = DAY + pd.Timedelta(days=day)
        return {
            "__symbol": ticker, "__earnings_date": event,
            "__snapshot_date": event - pd.Timedelta(days=lead),
            "__pre_price_date": event - pd.Timedelta(days=1), "__post_price_date": event,
            "__label_available_at": event, "target": target,
        }

    rows = pd.DataFrame([
        report("SELF", 7, .90, 7), report("A", -30, .01), report("B", -10, .02),
        report("C", -7, .03), report("D", -2, .04), report("E", -1, .05),
        report("E", -1, .05, 3), report("D_OLD", -20, .90), report("SELF_B", -4, .90),
        report("OTHER", -3, .90), report("SAME_DAY", 0, .90), report("OLD", -31, .90),
    ])
    ids = pd.DataFrame({"cik": [1, 2, 3, 4, 5, 6, 6, 5, 1, 7, 8, 9], "sic": "0102"})
    ids.loc[9, "sic"] = "0101"
    moves = industry.industry_moves(rows, ids)
    assert moves.loc[0] == pytest.approx(.03)
    # A sixth peer changes the median even on a previously covered forecast.
    assert industry.industry_moves(rows, ids, sic_digits=3).loc[0] == pytest.approx(.035)
    assert ids.loc[9, "sic"] == "0101"

    # The earlier lead of E has the right SIC, but its last pre-report snapshot does not.
    ids.loc[5, "sic"] = "0101"
    assert pd.isna(industry.industry_moves(rows, ids).loc[0])
    ids.loc[9, "sic"] = "0111"
    assert industry.industry_moves(rows, ids, sic_digits=3).loc[0] == pytest.approx(.03)
    ids.loc[5, "sic"] = "0111"
    assert pd.isna(industry.industry_moves(rows, ids, sic_digits=3).loc[0])
    with pytest.raises(ValueError, match="three or four"):
        industry.industry_moves(rows, ids, sic_digits=2)
