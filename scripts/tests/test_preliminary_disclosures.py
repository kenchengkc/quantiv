from concurrent.futures import ThreadPoolExecutor
from datetime import date

import duckdb
import numpy as np
import pandas as pd
import pytest

from research import earnings_experiments as experiment
from research import preliminary_disclosures as disclosure


DATE = date(2025, 1, 14)
END = date(2024, 12, 31)
PERIOD = "for the fourth quarter and fiscal year ended December 31, 2024."
RELEASE = "The company issued a press release announcing its preliminary, unaudited financial results " + PERIOD


@pytest.mark.parametrize("sentence", [
    RELEASE,
    "We reported preliminary net sales for the three months ending Dec. 31, 2024.",
    "The company provided preliminary revenue for its fiscal year ended on December 31, 2024.",
])
def test_explicit_completed_period(sentence):
    section = disclosure.results_section("Item | 2.02. Results of Operations. " + sentence)
    assert disclosure.preliminary_period(section, DATE) == END


@pytest.mark.parametrize("sentence", [
    "The company released results " + PERIOD,
    "The company has not released preliminary results " + PERIOD,
    "The company announced it would release preliminary earnings " + PERIOD,
    "We reported preliminary clinical results " + PERIOD,
    "We issued preliminary results. Today we released final results " + PERIOD,
    "The company will announce preliminary earnings " + PERIOD,
    "We previously reported preliminary sales " + PERIOD,
    "We announced a conference call to discuss preliminary results " + PERIOD,
    "We reported our unaudited financial results " + PERIOD + " These estimates are preliminary.",
    "We announced preliminary results for the quarter ending March 31, 2025.",
    "We announced preliminary results for the quarter ended September 30, 2024.",
    "We announced preliminary earnings for the quarter ended December 40, 2024.",
    "We reported preliminary earnings for the upcoming quarter.",
    "Final results. Item 9.01. " + RELEASE,
])
def test_ordinary_anticipated_stale_or_unrelated_results_do_not_qualify(sentence):
    section = disclosure.results_section("Item 2.02. " + sentence)
    assert disclosure.preliminary_period(section, DATE) is None


def test_index_requires_the_correct_primary_text_and_known_publication():
    # The synthetic text stands in for decoded body tokens.
    filings = pd.DataFrame({
        "accession_no": list("abcdefghi"), "form": ["8-K"] * 8 + ["8-K/A"],
        "filing_date": DATE, "accepted_at_et": pd.Timestamp("2025-01-15 01:00"),
        "cik": "42", "items_raw": ["2.02,9.01"] * 6 + ["7.01", "2.02", "2.02"],
        "co_registrant_count": [0] * 7 + [1, 0], "knowledge_estimated": [False] * 5 + [True] + [False] * 3,
    })
    docs = pd.DataFrame({
        "accession": list("abcdeefghi"), "document_type": "8-K", "form": "8-K",
        "filing_date": DATE, "ciks": [["42"]] * 10, "tokens": "Item 2.02. " + RELEASE,
    })
    docs.at[1, "ciks"] = ["99"]
    docs.at[2, "document_type"] = "EX-99.1"
    docs.at[3, "tokens"] = "Item 2.02. Ordinary results."
    with duckdb.connect() as db:
        db.register("filings", filings)
        db.register("documents", docs)
        index = disclosure._filing_index(db, lambda text, **kw: text).set_index("accession")
    assert set(index.index[index.known]) == {"a", "d"}
    assert index.loc["a", "published"] == pd.Timestamp("2025-01-15")
    assert index.loc["a", "disclosed"].date() == END
    assert pd.isna(index.loc["d", "disclosed"])
    assert "g" not in index.index
    assert not index.loc[["f", "h", "i"], "eligible"].any()


def test_snapshot_does_not_see_same_day_or_stale_disclosures():
    filings = pd.DataFrame({
        "cik": [1, 1, 2, 2, 3, 3, 4, 5, 6],
        "published": pd.to_datetime(["2025-01-14", "2025-01-18", "2025-01-10", "2025-01-16",
                                     "2025-01-14", "2025-01-14", "2025-01-01", "2025-01-01", "2025-01-01"]),
        "known": [True, True, True, False, True, True, True, True, True],
        "disclosed": pd.to_datetime([END, None, END, None, END, END, END, END, END]),
    })
    submissions = pd.DataFrame({
        "cik": [1, 2, 3, 4, 5, 6, 6], "period": ["20240930"] * 3 + ["20241031", "20240930", "20240930", "20241231"],
        "form": "10-Q", "filed": ["20241115"] * 6 + ["20250110"],
        "accepted": ["2024-11-15"] * 6 + ["2025-01-13"],
    })
    snapshots = pd.DataFrame({
        "row_id": range(12), "cik": [1, 1, 1, 1, 2, 2, 3, 4, 5, 5, 6, 6],
        "day": pd.to_datetime(["2025-01-14", "2025-01-15", "2025-01-18", "2025-01-19",
                               "2025-01-16", "2025-01-17", "2025-01-16", "2025-01-16",
                               "2025-03-02", "2025-03-03", "2025-01-13", "2025-01-14"]),
    })
    with duckdb.connect() as db:
        db.register("submissions", submissions)
        flags = disclosure._flags(db, snapshots, filings)
    np.testing.assert_allclose(flags.sort_index(), [0, 1, 1, 0, 1, np.nan, np.nan, 0, 1, 0, 1, 0])


def test_only_positive_optionless_predictions_change(monkeypatch):
    dates = pd.to_datetime(["2024-01-01", "2024-01-02", "2025-01-02", "2025-01-02", "2025-01-08", "2025-01-09"])
    frame = pd.DataFrame({
        "__earnings_date": dates, "__symbol": list("ABCDEF"), "__lead": 1,
        "__snapshot_date": dates - pd.Timedelta(days=1), "__label_available_at": dates,
        "__cohort": ["strict_options"] + ["optionless"] * 4 + ["strict_options"],
        "__preliminary": [0., 1., 1., 0., np.nan, 1.], "target": .04, "hist_move_med_4q": .1, "straddle_pct": .09,
    })
    inputs = []

    def predict(train, test, lead, *, tune):
        x, _, _ = experiment.feature_target_split(train)
        inputs.append(set(x.columns))
        return pd.Series(.04 if "preliminary" in x else .05, index=test.index)

    monkeypatch.setattr(experiment, "_predict", predict)
    with ThreadPoolExecutor(max_workers=1) as pool:
        scores = experiment.evaluate_window(frame, pd.Timestamp("2025-01-01"), pd.Timestamp("2025-02-01"),
                                            tune=False, pool=pool)
    assert inputs == [{"straddle_pct", "hist_move_med_4q"}, {"straddle_pct", "hist_move_med_4q", "preliminary"}]
    assert scores.preliminary.tolist() == pytest.approx([.04, .05, .05, .05])
    report = experiment.summarize(scores)
    assert report["matched"] == 4
    assert report["observed_optionless"] == 2
    assert report["matched_optionless_with_preliminary"] == report["flagged_optionless_events"] == 1
    assert report["saved_vs_reference_pp"]["preliminary"] == pytest.approx(.25)
    without_flags = experiment.summarize(scores.loc[~scores.supported | scores.__cohort.eq("strict_options")])
    assert without_flags["supported_optionless"] is None
    assert without_flags["saved_vs_reference_pp"]["preliminary"] == 0
