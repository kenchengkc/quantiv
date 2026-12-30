# Can one model improve earnings forecasts across 25 lead times?

**Keep the existing per-lead models.** Sharing one model across all 25 lead times produced nearly the same average error. A separate experiment that learned corrections to the calibrated baseline increased error. Both alternatives beat that baseline, but neither met the [planned criterion](earnings-experiments-plan.md) for a new independent test.

These are exploratory comparisons on development data. The [October benchmark](../PAIRED_BENCHMARKS.md) and its 4.62% relative error reduction cover a different period and model. The [registered one-day study](optionless-t1/README.md) remains separate.

Follow-up experiments tested [peer reactions](peer-reactions.md), [volatility-adjusted history](volatility-history.md), [as-filed company size and earnings unpredictability](sec-fundamentals.md), [preliminary earnings disclosures](preliminary-disclosures.md), [trading liquidity and overnight gaps](liquidity-gaps.md) and [financial leverage and short interest](leverage-short-interest.md) as separate inputs.

## Primary comparison

The [tuned run](earnings-experiments-tuned.json) covered earnings from January 1 through March 24, 2026. All four methods scored the same **49,624 forecasts across 3,026 reports**. We excluded 814 forecasts with missing benchmarks. Lower mean absolute error (MAE) is better. A 5% forecast against a 7% move incurs two percentage points of error.

| Method | MAE in percentage points | Reduction vs calibrated | Error saved vs reference |
| --- | ---: | ---: | ---: |
| Calibrated baseline | 5.2670 | — | — |
| Existing per-lead recipe | 4.9054 | 6.87% | — |
| One pooled model | 4.9056 | 6.86% | −0.0002 |
| Per-lead corrections | 4.9476 | 6.06% | −0.0422 |

For the 35,206 forecasts without usable options, the calibrated median scored 5.7629 points. The reference scored 5.2855, pooling scored 5.2857 and corrections scored 5.3450. We held the other 14,418 forecasts fixed. Giving every report equal weight also left the reference narrowly ahead of pooling.

### Is the difference reliable?

Subtract each candidate's absolute error from the reference's on every matched row. Positive values favor the change. To keep repeated forecasts together, we resampled whole companies 5,000 times and repeated the calculation separately for whole earnings weeks.

| Error saved in percentage points | 95% interval by company (3,019) | 95% interval by week (12) |
| --- | ---: | ---: |
| One pooled model | −0.0079 to +0.0076 | −0.0081 to +0.0070 |
| Per-lead corrections | −0.0682 to −0.0161 | −0.0627 to −0.0277 |

Both pooling intervals include zero. The comparison leaves room for a small benefit or loss and cannot establish equivalence. Both correction intervals favor the reference. We required both lower bounds to exceed zero and the earlier comparison to favor the same change.

## Earlier quarters

The [2025 stability check](earnings-experiments-stability.json) used four expanding training windows with fixed trainer defaults and early stopping. It covered 216,664 matched forecasts across 12,887 reports and excluded 4,424 missing benchmarks. These fits had a different tuning budget, so we keep the estimates separate.

| Error saved vs reference in percentage points | Q1 | Q2 | Q3 | Q4 | All 2025 |
| --- | ---: | ---: | ---: | ---: | ---: |
| One pooled model | +0.0131 | −0.0016 | +0.0085 | −0.0224 | −0.0009 |
| Per-lead corrections | −0.0278 | −0.0134 | −0.0296 | −0.0431 | −0.0287 |

The reference reduced MAE by 5.02% against calibration, pooling by 5.01% and corrections by 4.46%. Pooling changed direction across quarters. Corrections increased error in every quarter.

## What the comparison measures

Both experiments target forecasts without usable options. The reference trains one LightGBM model per lead time to predict the absolute move. The pooled model trains once across all leads and adds days to earnings as an input. The residual models keep the original 25 separate fits and predict how much to add to or subtract from a calibrated benchmark. The experiments share the reference, training population, six-month weighting and evaluation rows. Neither uses the other experiment's predictions.

For example, a calibrated forecast of 6% and a learned correction of −2 percentage points give a 4% forecast. Only the final move is clipped at zero. The benchmark itself is a past earnings median without usable options and a straddle estimate otherwise. The [calibration procedure](../PAIRED_BENCHMARKS.md#what-changed) fits a separate multiplier for each lead and group.

We train on both groups. At scoring time we keep the reference forecast whenever usable options exist. This lets us measure the change in overall error if we replace only the other forecasts. Each method gets the same matched rows, including zero medians. Missing benchmarks supply a zero training offset and exclude the row from all paired scores.

### How time is handled

The reference uses the [weekly point trainer](../../apps/ml/model_trainer.py), refit on historical inputs. A model deployed later could already have trained on the outcomes we want to predict. The primary comparison uses one training cutoff and 30 tuning trials per model. The pooled fit has one search across leads, while each per-lead fit gets its own search.

Each evaluation window starts with training labels available strictly before its first day minus 25 calendar days. All forecasts for one company report fall in the same evaluation window. Training uses an [inner chronological split](../../apps/ml/ml/training_split.py) for model selection. Only the earlier portion can set the multipliers for that split. After selection, we refit the multipliers and models using all eligible training examples. Earlier quarters can contribute to later training once their outcomes are available.

These periods have already informed development. The archive cannot prove every historical calendar revision or provider arrival time. The intervals describe variation across observed companies and weeks given the fitted models. They omit training uncertainty and adjustment for multiple experiments. Neither comparison evaluates the registered one-day hypothesis or changes model promotion.

## Reproduce

Use the [Python environment](../../CONTRIBUTING.md#data-and-forecasts) and a local copy of the historical admission directory named in the [archive instructions](../PAIRED_BENCHMARKS.md#what-the-replay-verifies). Only `receipt.json` and `development_T1.parquet` through `development_T25.parquet` are needed. The [runner](../../scripts/research/earnings_experiments.py) checks each file against the pinned digests. It reads no archived test predictions or prospective outcomes. It prints aggregate JSON and saves no models.

From the repository root on macOS or Linux, set `archive` to the local directory. These commands reproduce the worker and thread limits used for the two runs.

```bash
archive=/path/to/admission
export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned --workers 4 > tuned.json
LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability > stability.json
```

The runs used Python 3.11, LightGBM 4.7.0, Optuna 5.0.0 and seed 42. Thread counts and software versions can affect the fits. The JSON includes all 25 lead times, each quarter, the two options groups, equal-event scores, and both sets of uncertainty intervals.
