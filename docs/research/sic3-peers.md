# Do broader industry groups help earnings forecasts?

**Three-digit SIC groups covered 3,203 more forecasts in the primary window.** They lowered average error slightly compared with four-digit peers. The existing model still had the lowest error in that window, and the newly covered forecasts had slightly higher error than the existing model in both periods. Keep the existing model.

## Coverage

We counted a forecast as covered if at least five other issuers in the same group had a reaction available in the preceding 30 days. The denominator is all matched forecasts without usable options, including those missing an industry code.

| Development window | Without usable options | Four-digit coverage | Three-digit coverage | Additional forecasts |
| --- | ---: | ---: | ---: | ---: |
| [Jan 1–Mar 24, 2026, tuned](sic3-peers-tuned.json) | 35,206 | 9,359 (26.58%) | 12,562 (35.68%) | 3,203 (+9.10 percentage points) |
| [Four quarters of 2025, fixed defaults](sic3-peers-stability.json) | 154,937 | 32,675 (21.09%) | 46,050 (29.72%) | 13,375 (+8.63 percentage points) |

All forecasts with five exact peers retained coverage. The number with an identifiable industry stayed fixed at 26,335 in 2026 and 117,213 in 2025. Broader groups can help when too few peers have reported, but a missing industry still prevents matching.

## Error on the same forecasts

Mean absolute error (MAE) is in percentage points of the earnings move. Lower is better. We scored every matched forecast, retaining the reference prediction for usable options or insufficient peers.

| Method | 2026 MAE · 49,624 forecasts | Reduction vs calibration | 2025 MAE · 216,664 forecasts | Reduction vs calibration |
| --- | ---: | ---: | ---: | ---: |
| Calibrated baseline | 5.26701 | — | 5.10513 | — |
| Existing per-lead recipe | 4.90539 | 6.87% | 4.84861 | 5.02% |
| [Four-digit peers](industry-peers.md) | 4.90631 | 6.85% | 4.84589 | 5.08% |
| Three-digit peers | 4.90584 | 6.86% | 4.84514 | 5.09% |

The comparison uses the published four-digit results. We verified that matched counts and both control scores reproduced at every lead, in each quarter and for both options groups. Giving each earnings event equal weight left the direction of the three-digit comparison against the reference unchanged.

### Where the difference came from

Subtract three-digit model error from reference error on each forecast. Positive numbers favor three-digit peers. The last two columns split covered forecasts into two disjoint groups. The all-forecast column also includes unchanged forecasts.

| MAE saved in percentage points | All forecasts | Already covered by four digits | Newly covered |
| --- | ---: | ---: | ---: |
| 2026 tuned | −0.00044 | −0.00115 | −0.00348 |
| 2025 fixed defaults | +0.00346 | +0.02623 | −0.00795 |

The 2025 model improved in all four quarters overall. Its gain came from forecasts that already had enough peers. On the newly covered forecasts the four-digit method used the reference prediction, so their last-column difference also measures the effect of switching from four to three digits. These subgroup estimates are descriptive.

| 95% intervals for MAE saved across all forecasts | Resampling tickers | Resampling earnings weeks |
| --- | ---: | ---: |
| 2026 tuned | −0.00458 to +0.00355 | −0.00588 to +0.00415 |
| 2025 fixed defaults | +0.00078 to +0.00611 | +0.00084 to +0.00652 |

Both primary intervals include zero, so the feature missed the [planned threshold](sic3-peers-plan.md) for an independent test. The primary window contains only 12 earnings weeks. The intervals condition on fitted forecasts and omit the effect of trying multiple changes on these development periods.

## Reproduce

Use the [same dated SEC inputs and historical development files](industry-peers.md#reproduce). We resolve the complete Standard Industrial Classification (SIC) first, including ambiguous or stale ticker and issuer links. Only then do we group by the first three characters of the four-digit code. Leading zeros count. For example, 0101 and 0102 share the prefix 010. We recompute the median for every eligible forecast, including those with five exact peers. The exact-match coverage indicator is used only for reporting.

The [runner](../../scripts/research/earnings_experiments.py) uses four digits by default. These commands run the broader grouping with the same cutoffs, calibration and fitting budgets as the earlier test.

```bash
archive=/path/to/admission
sec=/path/to/sec-zips
export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned --industry "$sec" --sic-digits 3 --workers 4 > sic3-peers-tuned.json
LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability --industry "$sec" --sic-digits 3 --workers 2 > sic3-peers-stability.json
```

This offline comparison does not read prospective outcomes, write a forecast ledger, or affect [model promotion](../INDEPENDENT_MODEL_EVALUATION.md) or the [registered one-day study](optionless-t1/README.md).
