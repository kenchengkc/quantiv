# Do company size or historical earnings unpredictability improve forecasts?

**Keep the existing model.** Earnings unpredictability improved the reduction in error against calibration by 0.029 percentage points in the tuned comparison and 0.027 points in 2025. Total assets helped slightly in 2025 and increased error in the tuned comparison. Neither input reached the [planned threshold](sec-fundamentals-plan.md) of 0.5 points or cleared the uncertainty checks.

These exploratory tests used historical development files only. The [October benchmark](../PAIRED_BENCHMARKS.md) of 4.62%, [registered one-day study](optionless-t1/README.md) and [promotion checks](../INDEPENDENT_MODEL_EVALUATION.md) remain unchanged.

## Two independent comparisons

Each candidate added one input to the existing model. Both comparisons reproduced the previous calibrated baseline and reference errors exactly at every lead time, in each quarter and in both options groups. We scored the same matched forecasts across all 25 leads, giving each forecast equal weight.

Mean absolute error (MAE) is in percentage points of the earnings move. Lower is better. The two reductions compare each model with the calibrated baseline. The last column subtracts the existing reduction from the candidate's reduction in percentage points (pp).

| Experiment | Calibrated MAE | Existing MAE | Candidate MAE | Existing reduction | Candidate reduction | Change (pp) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Total assets, tuned](total-assets-tuned.json) | 5.26701 | 4.90539 | 4.90637 | 6.866% | 6.847% | −0.019 |
| [Earnings unpredictability, tuned](earnings-unpredictability-tuned.json) | 5.26701 | 4.90539 | 4.90387 | 6.866% | 6.895% | +0.029 |
| [Total assets, 2025](total-assets-stability.json) | 5.10513 | 4.84861 | 4.84695 | 5.025% | 5.057% | +0.032 |
| [Earnings unpredictability, 2025](earnings-unpredictability-stability.json) | 5.10513 | 4.84861 | 4.84723 | 5.025% | 5.052% | +0.027 |

- **Tuned, January 1 through March 24, 2026.** We scored 49,624 forecasts across 3,026 reports, excluding 814 missing benchmarks. Each per-lead model received 30 tuning trials.
- **Stability, 2025.** We scored 216,664 forecasts across 12,887 reports, excluding 4,424 missing benchmarks. We used fixed defaults in four expanding quarterly windows. Both inputs reduced error in Q1, Q2 and Q4 and increased it in Q3.

Training and calibration used only labels available strictly before each window's first day minus 25 days. The [original recipe](earnings-experiments.md#how-time-is-handled) sets the chronological training splits and six-month weighting. Newly available financial statements can update a forecast within a window while the fitted models remain fixed.

## How large could the gain be?

Positive values mean less error than the existing model. We resampled paired errors 5,000 times by whole ticker and separately by earnings week. The **97.5% intervals** account for testing two inputs with a Bonferroni correction. The final column gives each company report equal weight across its forecasts.

| Experiment | MAE saved | By ticker | By earnings week | Saved with equal report weights |
| --- | ---: | ---: | ---: | ---: |
| Total assets, tuned | −0.00098 | −0.00911 to +0.00691 | −0.00609 to +0.00613 | −0.00098 |
| Earnings unpredictability, tuned | +0.00153 | −0.00411 to +0.00743 | −0.00571 to +0.00767 | +0.00156 |
| Total assets, 2025 | +0.00165 | −0.00300 to +0.00608 | −0.00414 to +0.00822 | +0.00173 |
| Earnings unpredictability, 2025 | +0.00138 | −0.00215 to +0.00499 | −0.00307 to +0.00656 | +0.00138 |

The primary comparison required both lower bounds above zero, an improvement in 2025 and at least 0.02634 points of MAE saved in the tuned window. Even the upper bounds were below that threshold. The tuned window contained only 12 earnings weeks. The intervals describe variation in the fitted forecasts and omit training uncertainty and earlier experiments on these periods.

## Forecasts without usable options

We kept the original prediction for every forecast with usable options. The table below covers all matched forecasts without usable options, including those that kept the original prediction because the input was unavailable. The final column isolates the rows where the candidate applied.

| Experiment | Input available | Kept existing forecast | Calibrated MAE | Existing MAE | Candidate MAE | MAE saved where applied |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Total assets, tuned | 26,794 of 35,206 (76.11%) | 8,412 | 5.76289 | 5.28548 | 5.28685 | −0.00181 |
| Earnings unpredictability, tuned | 22,919 of 35,206 (65.10%) | 12,287 | 5.76289 | 5.28548 | 5.28333 | +0.00331 |
| Total assets, 2025 | 119,045 of 154,937 (76.83%) | 35,892 | 5.47172 | 5.15025 | 5.14795 | +0.00300 |
| Earnings unpredictability, 2025 | 101,424 of 154,937 (65.46%) | 53,513 | 5.47172 | 5.15025 | 5.14832 | +0.00295 |

At its observed coverage, earnings unpredictability would have needed to save 0.05702 points of MAE per affected forecast to meet the overall threshold. It saved 0.00331. The improvement was small even where the data was available.

## How the inputs were built

**Size** is the natural logarithm of the latest reported positive total assets in US dollars. The model already sees share price. Total assets measure the scale of the business independently of the number of shares.

**Earnings unpredictability** measures how much a company's year-over-year earnings changes vary. For each quarter, subtract net income a year earlier and divide by that earlier quarter's assets. For example, income rising from $10 million to $16 million on $300 million in prior assets gives a change of +2%. Compute the sample standard deviation of those signed changes across the latest four quarters, requiring at least three. Zero variability is valid.

The [feature code](../../scripts/research/sec_fundamentals.py) uses the first original 10-Q or 10-K for each issuer and period. We use company-wide US GAAP facts for the filing's own period, excluding amendments and comparative figures from later reports. Q4 income comes from the annual total less the first nine months in the Q3 filing. All components must have been filed and accepted before the snapshot date. A late Q3 filing can delay the use of Q4 earnings.

We use the latest reporting period no more than 180 days old. An ambiguous or missing value stays missing. We reuse the [ticker matching rule](../../scripts/research/industry_peers.py) on insider filing headers from the preceding 180 days without requiring an industry code. Only unambiguous ticker and issuer pairs qualify. No transaction amounts or current company profiles enter either model.

These are reconstructions from dated filings. The SEC can reprocess historical extracts and its [period ends are rounded to month-end](https://www.sec.gov/files/financial-statement-data-sets.pdf#page=6). Ticker changes, incomplete filing histories and nonstandard accounting tags can limit coverage. The archive cannot prove exact historical delivery times.

## Reproduce

Follow the [Python and development archive setup](earnings-experiments.md#reproduce). Use the [pinned mirror](https://huggingface.co/datasets/syncster-data/economic-data/tree/10990903244941e14a354db9882057f32968a2a7/sec) of SEC financial statements and insider filing headers listed in the [plan](sec-fundamentals-plan.md). The [manifest](sec-fundamentals-sources.json) pins the 64 Parquet files. Reconstructing the 28 overlapping filing and issuer tables as tab-separated text reproduced all [previous checksums](industry-peers-sources.json). The numeric tables are pinned separately.

Run from the repository root. The [runner](../../scripts/research/earnings_experiments.py) verifies local files and emits only aggregate JSON. It never writes model weights or live predictions.

```bash
set -eo pipefail
archive=/path/to/admission
sec=/path/to/sec
base=https://huggingface.co/datasets/syncster-data/economic-data/resolve/10990903244941e14a354db9882057f32968a2a7/sec
python -c 'import json; print(*json.load(open("docs/research/sec-fundamentals-sources.json")), sep="\n")' |
while read -r file; do
  curl --fail --location --retry 2 --create-dirs "$base/$file" -o "$sec/$file"
done

export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
for feature in total-assets earnings-unpredictability; do
  LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned "--$feature" "$sec" --workers 4 > "$feature-tuned.json"
  LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability "--$feature" "$sec" --workers 2 > "$feature-stability.json"
done
```
