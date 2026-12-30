# Do leverage and short interest improve earnings forecasts?

**Keep the existing model.** Leverage reduced average error in both periods, but added only 0.056 percentage points to the tuned improvement over calibration. Short interest added 0.015 points and increased error in 2025. Neither cleared the [planned 0.5-point threshold](leverage-short-interest-plan.md) or showed a reliable gain under either uncertainty check.

These are separate experiments on reused development data. We used no October test predictions or prospective outcomes. The [4.62% historical result](../PAIRED_BENCHMARKS.md), [one-day prospective study](optionless-t1/README.md) and [promotion checks](../INDEPENDENT_MODEL_EVALUATION.md) remain unchanged.

## All matched forecasts

Mean absolute error (MAE) is measured in percentage points of the absolute earnings move. Lower is better. Percentages in parentheses show the reduction in MAE relative to the calibrated baseline. The last column shows how much the new feature changed that reduction, using unrounded scores.

| Separate experiment | Calibrated MAE | Existing model | Candidate | Change in percentage points |
| --- | ---: | ---: | ---: | ---: |
| [Leverage, tuned](leverage-tuned.json) | 5.26701 | 4.90539 (6.8656%) | 4.90245 (6.9216%) | +0.0560 |
| [Short interest, tuned](short-interest-tuned.json) | 5.26701 | 4.90539 (6.8656%) | 4.90460 (6.8806%) | +0.0150 |
| [Leverage, 2025](leverage-stability.json) | 5.10513 | 4.84861 (5.0249%) | 4.84514 (5.0928%) | +0.0679 |
| [Short interest, 2025](short-interest-stability.json) | 5.10513 | 4.84861 (5.0249%) | 4.85121 (4.9738%) | −0.0510 |

The tuned window ran from January 1 through March 24, 2026, with 49,624 forecasts for 3,026 reports. The 2025 check covered 216,664 forecasts for 12,887 reports. We excluded 814 and 4,424 forecasts respectively because they lacked a benchmark. Both controls reproduced the [earlier comparison](sec-fundamentals.md) exactly at every lead, by quarter and by options group.

We trained each candidate with one extra input across both options groups. The existing model supplied the prediction wherever options were usable or the new input was unavailable. The baseline uses the straddle for usable options and the historical median otherwise, with separate adjustments fit on training data. We kept [all 25 leads, the 25-day gap, chronological selection and six-month weighting](earnings-experiments.md#how-time-is-handled). Tuning used 30 trials per model and lead. The 2025 check used fixed defaults and four expanding quarterly windows.

## Forecasts without usable options

The three MAEs cover every matched forecast without usable options. The last column gives the savings over the existing model on just the rows with the new feature available.

| Experiment | Feature available | Calibrated median MAE | Existing MAE | Candidate MAE | MAE saved where available |
| --- | ---: | ---: | ---: | ---: | ---: |
| Leverage, tuned | 24,244 / 35,206 (68.86%) | 5.76289 | 5.28548 | 5.28132 | +0.00603 |
| Short interest, tuned | 35,022 / 35,206 (99.48%) | 5.76289 | 5.28548 | 5.28436 | +0.00112 |
| Leverage, 2025 | 106,961 / 154,937 (69.04%) | 5.47172 | 5.15025 | 5.14541 | +0.00702 |
| Short interest, 2025 | 141,853 / 154,937 (91.56%) | 5.47172 | 5.15025 | 5.15390 | −0.00398 |

**More coverage alone looks unlikely to close the gap.** At the observed coverage, leverage needed to save 0.05390 MAE points per eligible forecast in the tuned window. It saved 0.00603. Even with complete coverage of this group, meeting the threshold would require 0.03712 points per forecast. Short interest already covered nearly the entire group.

## How consistent were the gains?

We resampled paired differences in absolute error 5,000 times by whole ticker and separately by whole earnings week. The two-sided 97.5% intervals account for the two planned comparisons. Positive savings favor the candidate. All four tuned intervals include zero.

| Tuned MAE saved | By ticker (3,019) | By week (12) | Equal weight per earnings report |
| --- | ---: | ---: | ---: |
| Leverage | −0.00582 to +0.01119 | −0.00421 to +0.00770 | +0.00302 |
| Short interest | −0.00318 to +0.00470 | −0.00244 to +0.00460 | +0.00073 |

In 2025 leverage reduced MAE in three quarters and short interest in one. Giving every report equal weight preserved the direction of both 2025 results, with savings of +0.00360 for leverage and −0.00269 for short interest.

## What was observable at forecast time?

**Financial leverage** measures total liabilities divided by total assets. This captures obligations beyond borrowing. The [SEC calculation](../../scripts/research/sec_fundamentals.py) requires both figures on the same original 10-Q or 10-K, filed and accepted before the snapshot day. We use the [existing issuer and reporting-period rules](sec-fundamentals.md#how-the-inputs-were-built). Zero liabilities and ratios above one are valid. Missing or conflicting facts on the latest eligible statement leave the forecast unchanged.

**Short interest** measures days to cover. The [calculation](../../scripts/research/short_interest.py) divides current short shares by the same reporting cycle's positive average daily share volume. For instance, 50,000 shares short on 100,000 shares traded per day gives 0.5 days. [FINRA displays one day](https://www.finra.org/finra-data/browse-catalog/equity-short-interest/glossary) in this case. We require a unique exact listed symbol and exclude splits. The [revision flag](https://api.finra.org/metadata/group/otcmarket/name/consolidatedShortInterest) describes the previous cycle, whose quantities never enter the calculation.

The [manifest](short-interest-sources.json) pins 75 consolidated files by settlement date, scheduled publication, UTC `Last-Modified` timestamp and SHA-256 digest. Publication dates come from archived FINRA schedules for [2023](https://web.archive.org/web/20230127125058id_/https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest), [2024](https://web.archive.org/web/20240320044607id_/https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest), [2025](https://web.archive.org/web/20250114185543id_/https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest) and [2026](https://web.archive.org/web/20260323231235id_/https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest).

All 75 copies had modification dates after scheduled publication. We require both dates to precede the snapshot day. Of the eligible files, we choose the newest settlement within 45 calendar days before looking up any ticker. A missing ticker cannot revive an older position. Just 63 files qualified for at least one snapshot. [FINRA retains the most recent version](https://www.finra.org/finra-data/browse-catalog/equity-short-interest) after corrections. These timestamps help avoid backdating revisions, but they cannot prove exact delivery times or recover earlier versions. Later replacements can change reconstructed coverage.

For example, both March 2025 files were modified on April 24. The February 28 settlement was already too old on April 15. Across April 15–24, 12,280 matched forecasts without usable options had no eligible file. Another 804 forecasts in 2025 lacked a usable record in the selected file.

An independent reconstruction from the dated source files matched both inputs, including missing values, across all 668,954 development snapshots.

## Reproduce

Follow the [development archive and Python setup](earnings-experiments.md#reproduce) and download the [64 pinned SEC files](sec-fundamentals.md#reproduce) for leverage. For short interest, download the [consolidated files](https://www.finra.org/finra-data/browse-catalog/equity-short-interest/files) below. Run from the repository root. The [runner](../../scripts/research/earnings_experiments.py) verifies each input it uses and writes only aggregate scores. If FINRA replaces a selected file, reproduction requires a copy matching the pinned digest.

```bash
set -eo pipefail
archive=/path/to/admission
sec=/path/to/sec
finra=/path/to/finra
mkdir -p "$finra"
python -c 'import json; print(*(k.replace("-", "") for k in json.load(open("docs/research/short-interest-sources.json"))), sep="\n")' |
while read -r day; do
    curl --fail --location --retry 3 "https://cdn.finra.org/equity/otcmarket/biweekly/shrt$day.csv" -o "$finra/shrt$day.csv"
done

export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
for feature in leverage short-interest; do
    source_dir="$sec"
    if [[ "$feature" == "short-interest" ]]; then
        source_dir="$finra"
    fi
    LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned "--$feature" "$source_dir" --workers 4 > "$feature-tuned.json"
    LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability "--$feature" "$source_dir" --workers 2 > "$feature-stability.json"
done
```
