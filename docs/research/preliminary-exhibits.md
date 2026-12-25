# Do 8-K exhibits improve coverage and forecast accuracy?

**Coverage improved. The extra accuracy did not hold up across both windows.** The exhibits identified 13 additional reports in early 2026 and 25 in 2025. Compared with the primary filing alone, they improved the overall reduction in mean absolute error (MAE) against calibration by 0.0031 percentage points in the tuned window and reduced it by 0.0032 points in 2025.

**Keep the existing model.** Against that model, the expanded flag added 0.0603 percentage points of error reduction in the tuned window. The [plan](preliminary-exhibits-plan.md) required 0.5 points to justify a fresh independent test. Both uncertainty checks passed against the existing model, and 2025 MAE was slightly lower. The effect was too small.

A [follow-up comparison](preliminary-routing.md) preserves the primary-only prediction on earlier matches and uses the expanded model only where an exhibit adds coverage.

## All matched forecasts

MAE is measured in percentage points of the absolute earnings move. Lower is better. Each percentage in parentheses is the relative reduction in MAE against the calibrated baseline on the same forecasts. The baseline uses the median move over the previous four quarters when options are unavailable and the straddle price relative to the stock price when options are usable. Each gets a separate multiplier fitted on prior data.

| Window | Forecasts | Calibrated MAE | Existing model | Primary only | Including exhibits |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Jan 1–Mar 24, 2026, tuned](preliminary-exhibits-tuned.json) | 49,624 | 5.26701 | 4.90539 (6.866%) | 4.90238 (6.923%) | 4.90222 (6.926%) |
| [2025, fixed defaults](preliminary-exhibits-stability.json) | 216,664 | 5.10513 | 4.84861 (5.025%) | 4.84831 (5.031%) | 4.84848 (5.027%) |

The windows cover 3,026 and 12,887 reports, respectively. They exclude 814 and 4,424 forecasts missing a benchmark. The calibrated, existing and primary-only MAEs reproduced the [previous experiment](preliminary-disclosures.md) exactly at every lead, by quarter and in both options groups.

## What the exhibits added

The [primary-only detector](preliminary-disclosures.md#what-counts-as-a-preliminary-disclosure) needs an affirmative announcement of preliminary results and the end date of a completed quarter or year. DICK’S Sporting Goods illustrates the gap. Its [8-K](https://www.sec.gov/Archives/edgar/data/1089063/000119312525120243/d830209d8k.htm) names the first quarter of 2025. [Exhibit 99.1](https://www.sec.gov/Archives/edgar/data/1089063/000119312525120243/d830209dex991.htm) specifies May 3. Recovering a date is only the first step. A forecast also needs a matching issuer, an eligible snapshot and no usable options for the new prediction to apply.

The [parser](../../scripts/research/preliminary_disclosures.py) checks EX-99 and numbered EX-99 attachments only when the original 8-K has a readable Item 2.02 without a qualifying date. It matches the filing identifier, issuer and filing date, reads the first 2,500 normalized characters of each exhibit separately and requires a single qualifying period end across those exhibits. Repeated dates count once. A conflicting date leaves the filing unflagged.

Both versions use the latest Item 2.02 in the preceding 60 days. The filing date and acceptance date must both precede the snapshot. The period end must agree within ten days with the quarter expected from a previously available 10-Q or 10-K. A newer filing can clear an earlier signal. No subsequent confirmation enters the flag.

Of 56,940 filings, 53,220 had a readable eligible section. The exhibits raised detections from 1,082 to 1,307. Before scoring, we inspected the matching passages for **all 38 filings** that newly qualified in the two evaluation windows. All announced preliminary financial figures with a completed period. An independent calculation using the same extracted dates reproduced both flags, including missing values, for all 668,954 development snapshots.

| Window | Forecasts without usable options | Primary only | Including exhibits | Additional forecasts | Distinct reports before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Jan 1–Mar 24, 2026 | 35,206 | 1,237 (3.51%) | 1,438 (4.08%) | 201 | 82 → 95 |
| 2025 | 154,937 | 1,692 (1.09%) | 2,046 (1.32%) | 354 | 132 → 157 |

Every additional forecast was for a report the original detector missed entirely. The 201 added forecasts in 2026 represent 13 reports across eight earnings weeks. The 354 in 2025 represent 25 reports across 14 weeks. The numbers of forecasts without a usable signal because of missing data stayed at 8,433 and 37,086, respectively.

## Why more coverage made little difference

Newly covered forecasts accounted for just 0.41% of the tuned comparison and 0.16% of 2025. On the new rows, the primary-only model used the existing prediction. On rows already covered, refitting with the broader flag also changed the learned forecasts. Positive savings favor including exhibits.

| Forecasts without usable options | Count | Calibrated MAE | Existing MAE | Primary only | Including exhibits | MAE saved vs primary only |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tuned, newly covered | 201 | 5.63074 | 5.78309 | 5.78309 | 5.52091 | +0.26218 |
| Tuned, previously covered | 1,237 | 6.54147 | 5.92067 | 5.79986 | 5.83588 | −0.03602 |
| 2025, newly covered | 354 | 6.77890 | 5.78077 | 5.78077 | 5.82999 | −0.04921 |
| 2025, previously covered | 1,692 | 6.29109 | 5.87520 | 5.83754 | 5.84828 | −0.01074 |

In the tuned window, higher error on previously covered forecasts offset about **85%** of the savings on newly covered forecasts. In 2025, both groups got worse relative to primary only. The remaining 48,186 and 214,618 matched forecasts kept the existing prediction.

## Paired uncertainty

We resampled the paired differences for all matched forecasts 5,000 times by whole ticker and separately by whole earnings week. Both intervals for the incremental value of exhibits include zero in both windows. Giving each report equal weight also leaves the direction of each comparison unchanged.

| MAE saved by including exhibits | Estimate | 95% interval by ticker | 95% interval by week |
| --- | ---: | ---: | ---: |
| Tuned vs existing | +0.00318 | +0.00163 to +0.00482 | +0.00119 to +0.00500 |
| Tuned vs primary only | +0.00016 | −0.00129 to +0.00166 | −0.00053 to +0.00109 |
| 2025 vs existing | +0.00013 | −0.00044 to +0.00071 | −0.00035 to +0.00051 |
| 2025 vs primary only | −0.00016 | −0.00046 to +0.00010 | −0.00048 to +0.00009 |

The intervals condition on the fitted models and omit variation from retraining and earlier experiment selection. Inspecting the matches cannot measure missed disclosures. The opening-text rule can miss dates in tables or later paragraphs, and a company may describe ordinary results as preliminary. Archived filings may reflect corrections and cannot establish exact delivery times.

## Scope and reproduction

The [plan](preliminary-exhibits-plan.md) fixes the comparison before fitting. Each of the 25 lead times has three separate fits. The existing model sees no disclosure flag. Each alternative sees exactly one flag and learns from both options groups. A flag model replaces the existing prediction only on a positive row without usable options. This isolates the two definitions while allowing each refit to change predictions for previously flagged reports.

Each evaluation window has a 25-day training gap and a six-month weighting half-life. The 2026 comparison uses 30 trials per fit. The 2025 check uses fixed defaults and four expanding quarterly windows. These are reused development periods. The [October benchmark](../PAIRED_BENCHMARKS.md), [prospective study](optionless-t1/README.md) and [promotion checks](../INDEPENDENT_MODEL_EVALUATION.md) are unchanged.

The [same pinned inputs and setup](preliminary-disclosures.md#reproduce) suffice. Use the development archive, SEC header files, filing index and [KL3M 8-K documents](https://huggingface.co/datasets/alea-institute/kl3m-data-edgar-8-k/tree/c31d725cb91b3d484b58af84d530fa39a41a4d81) from the KL3M Data Project ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). This extension also decodes and normalizes exhibit openings to extract periods. Only aggregate results are published. From the repository root, use these two commands in place of the original fits.

```bash
export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned --preliminary-disclosures "$SEC_DIR" --include-exhibits --workers 4 > preliminary-exhibits-tuned.json
LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability --preliminary-disclosures "$SEC_DIR" --include-exhibits --workers 2 > preliminary-exhibits-stability.json
```
