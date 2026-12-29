import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from research import earnings_experiments as experiment
from research import sec_fundamentals as sec


@pytest.fixture
def filings(tmp_path, monkeypatch):
    """June fiscal year end, with standalone losses and zero net income."""
    headers, facts = [], []
    for i, (end, income) in enumerate(zip(
        pd.date_range("2021-09-30", periods=8, freq="QE"), [10, -20, 0, 30, 20, -20, -30, 90],
    )):
        q = i % 4 + 1
        published = end + pd.Timedelta(days=18)
        headers.append(dict(adsh=str(i), cik="42", period=end.strftime("%Y%m%d"),
                            filed=published.strftime("%Y%m%d"), accepted=str(published),
                            form="10-K" if q == 4 else "10-Q", fy=str(2022 + i // 4),
                            fp="FY" if q == 4 else f"Q{q}"))
        common = dict(adsh=str(i), ddate=end.strftime("%Y%m%d"), version="us-gaap/2022",
                      segments="", coreg="", uom="USD")
        facts.append(dict(common, tag="Assets", qtrs="0", value=str(100 * (i + 1))))
        facts.append(dict(common, tag="NetIncomeLoss", qtrs="4" if q == 4 else "1", value=str(income)))
        if q == 3:
            facts.append(dict(common, tag="NetIncomeLoss", qtrs="3", value="-10" if i == 2 else "-30"))
    links = pd.DataFrame({
        "FILING_DATE": ["01-JUL-2023", "22-JUL-2023", "01-DEC-2023"],
        "ISSUERCIK": ["42", "43", "42"], "ISSUERTRADINGSYMBOL": ["A", "A", "B"],
    })
    monkeypatch.setattr(sec, "SOURCES", tmp_path / "sources.json")

    def load():
        pins = {}
        for name, table in [("financial_statements/sub", headers), ("financial_statements/num", facts),
                            ("insider_transactions/submission", links)]:
            path = tmp_path / name / "test.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(table).to_parquet(path, index=False)
            pins[str(path.relative_to(tmp_path))] = hashlib.sha256(path.read_bytes()).hexdigest()
        sec.SOURCES.write_text(json.dumps(pins))
        frame = pd.DataFrame({
            "__snapshot_date": pd.to_datetime(["2023-07-19", "2023-07-20", "2023-07-23", "2024-01-20"]),
            "__symbol": ["A", "A", "A", "B"],
        }, index=[3, 9, 4, 1])
        result = sec.fundamentals(frame, tmp_path)
        assert result.index.equals(frame.index)
        return result

    return headers, facts, load


@pytest.mark.parametrize("field,late", [("accepted", "2023-07-19 10:00:00"), ("filed", "20230719")])
def test_only_original_known_company_wide_facts_at_snapshot(filings, field, late):
    headers, facts, load = filings
    headers[-1][field] = late
    headers.append(dict(headers[-1], form="10-K/A", adsh="amended"))
    original = facts[-2]
    for override in [{"adsh": "amended"}, {"ddate": "20220630"}, {"uom": "EUR"},
                     {"segments": "division"}, {"coreg": "7"}, {"version": "custom"}]:
        facts.append(dict(original, value="999", **override))
    result = load()
    assert result.total_assets.loc[[3, 9]].tolist() == pytest.approx(np.log([700, 800]))
    # Q4 incomes are 30 - (-10) and 90 - (-30). Each change uses last year's assets.
    assert result.earnings_unpredictability.loc[9] == pytest.approx(np.std([.1, 0, -.1, .2], ddof=1))
    assert result.earnings_unpredictability.loc[3] == pytest.approx(.1)
    assert result.loc[[4, 1]].isna().all().all()  # Conflicting issuer, then stale period.


def test_late_prior_q3_cannot_supply_q4_or_fill_from_the_future(filings):
    headers, _, load = filings
    headers[2]["filed"] = "20230719"
    result = load()
    assert pd.isna(result.loc[3, "earnings_unpredictability"])
    assert pd.notna(result.loc[9, "earnings_unpredictability"])
    assert result.loc[3, "total_assets"] == pytest.approx(np.log(800))


def test_missing_or_conflicting_facts_and_misaligned_periods(filings, tmp_path):
    headers, facts, load = filings
    facts[0]["value"] = "0"
    facts.append(dict(facts[-2], value="810"))
    result = load()
    assert pd.isna(result.loc[9, "total_assets"])
    assert result.loc[9, "earnings_unpredictability"] == pytest.approx(np.std([0, -.1, .2], ddof=1))
    headers[1]["fy"] = "2020"
    assert pd.isna(load().loc[9, "earnings_unpredictability"])
    (tmp_path / "financial_statements/num/test.parquet").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        sec.fundamentals(pd.DataFrame(), tmp_path)


def test_zero_variability_is_valid_and_unchanged_by_future_reports(filings):
    headers, facts, load = filings
    for fact in facts:
        if fact["tag"] == "NetIncomeLoss":
            fact["value"] = "0"
    assert load().loc[9, "earnings_unpredictability"] == 0
    headers.append(dict(headers[4], adsh="next", period="20230930", fy="2024",
                        filed="20231020", accepted="2023-10-20 12:00:00"))
    # A later filing cannot affect a July forecast.
    assert load().loc[9, "earnings_unpredictability"] == 0


def test_sec_candidates_cannot_be_combined(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["runner", "data", "tuned", "--total-assets", "sec",
                                    "--earnings-unpredictability", "sec"])
    with pytest.raises(SystemExit) as error:
        experiment.main()
    assert error.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err
