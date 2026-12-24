# Do recent earnings moves of similar companies help?

**Keep the existing model.** Adding a peer reaction increased mean absolute error (MAE) by 0.00073 percentage points in the primary comparison. It saved 0.00050 points in the earlier quarters. Both estimates were small enough that either direction remained plausible. The feature missed the [planned criterion for an independent test](peer-reactions-plan.md).

This is an exploratory experiment on historical development data. The [October benchmark](../PAIRED_BENCHMARKS.md), [registered one-day study](optionless-t1/README.md) and promotion policy are unchanged.

## Primary comparison

The [tuned run](peer-reactions-tuned.json) covered January 1 through March 24, 2026. We scored the same 49,624 forecasts for 3,026 reports with all three methods. We excluded 814 forecasts without a benchmark. Lower MAE is better.

| Method | MAE in percentage points | Reduction vs calibrated baseline |
| --- | ---: | ---: |
| Calibrated baseline | 5.26701 | — |
| Existing per-lead model | 4.90539 | 6.87% |
| Same recipe with peer reactions | 4.90612 | 6.85% |

Of 35,206 matched forecasts without usable options, 29,119 (82.7%) had at least five peers. We kept the reference forecast on the other 6,087 and on all 14,418 forecasts with usable options. Across the full group without options, the calibrated median scored 5.76289 points, the reference 5.28548 and the peer model 5.28651. Giving each company report equal weight also left the reference slightly ahead.

## Stability and uncertainty

The [2025 check](peer-reactions-stability.json) covered 216,664 matched forecasts for 12,887 reports across four expanding quarterly splits. It excluded 4,424 missing benchmarks. Peer coverage was 120,966 of 154,937 matched forecasts without options (78.1%). The peer model improved on the reference in three quarters and lost in Q1. It reduced error by 5.03% against the calibrated baseline, compared with 5.02% for the reference.

We subtract peer-model absolute error from reference error on each matched forecast. Positive values favor the peer feature. We resample all rows of a company together and separately all rows of an earnings week together, using 5,000 draws each.

| MAE saved in percentage points | Estimate | 95% interval by company | 95% interval by week |
| --- | ---: | ---: | ---: |
| 2026 tuned comparison | −0.00073 | −0.00480 to +0.00321 | −0.00236 to +0.00225 |
| 2025 fixed defaults | +0.00050 | −0.00130 to +0.00231 | −0.00149 to +0.00230 |

The primary comparison had only 12 earnings weeks. These intervals condition on fitted models and omit uncertainty from prior exploration. We required both primary lower bounds to exceed zero and a positive 2025 estimate.

## When a peer becomes eligible

The archive has no dated industry classifications. We matched tickers by trading characteristics. A [separate industry experiment](industry-peers.md) uses dated SEC filings to identify peers with the same industry code.

For a forecast on a Friday, a company that reported after Thursday's close needs Friday's close to measure its reaction. That move becomes eligible on a later snapshot. A reaction already available on Thursday may contribute on Friday.

The [feature builder](../../scripts/research/peer_reactions.py) uses the prior 30 calendar days of completed reactions. It keeps each other ticker's latest eligible report once across all lead times. It compares the forecast ticker's snapshot with the peer's last pre-report snapshot. The larger 20-day high-low volatility must be within 1.25 times the smaller, and daily dollar volume within a factor of three. The feature is the median absolute adjusted move of at least five qualifying tickers. The model never receives the count or the undated profile fields.

Earlier reports in a scoring period may inform later forecasts once their outcomes become observable. Model weights and calibration stay fixed throughout each window. The archive records market session dates and cannot establish the exact time a provider delivered a quote or revised a calendar entry. Tickers can represent different share classes of one company.

## Reproduce

Follow the [existing environment and development archive instructions](earnings-experiments.md#reproduce). The [runner](../../scripts/research/earnings_experiments.py) refits the existing point recipe with and without the single extra feature. Both runs reproduced the earlier reference and calibration scores for every lead, quarter and quote group. The primary comparison uses 30 tuning trials per model and lead. The earlier quarters use fixed defaults and early stopping. No model or ledger is written.

```bash
archive=/path/to/admission
export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned --peers --workers 4 > peer-reactions-tuned.json
LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability --peers --workers 2 > peer-reactions-stability.json
```
