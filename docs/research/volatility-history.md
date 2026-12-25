# Does volatility-adjusted earnings history improve forecasts?

**Keep the existing model.** Adjusting a company's past earnings moves for volatility improved the tuned model's error reduction against calibration by **0.059 percentage points**. The [plan](volatility-history-plan.md) required at least 0.5 points to justify a fresh independent test. Both uncertainty intervals included zero, and error rose slightly in 2025.

This exploratory result leaves the [October benchmark](../PAIRED_BENCHMARKS.md) of 4.62% unchanged. We used only historical development data. The [prospective study](optionless-t1/README.md) and [promotion checks](../INDEPENDENT_MODEL_EVALUATION.md) remain unchanged.

## Matched forecasts across 25 lead times

Mean absolute error (MAE) is measured in percentage points of the earnings move. Lower is better. Each percentage in the last two columns measures the reduction in MAE against the same calibrated baseline for that period.

| Period | Forecasts | Calibrated MAE | Existing MAE | Adjusted MAE | Existing reduction | Adjusted reduction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Jan 1–Mar 24, 2026, tuned](volatility-history-tuned.json) | 49,624 | 5.2670 | 4.9054 | 4.9023 | 6.866% | 6.925% |
| [2025, fixed defaults](volatility-history-stability.json) | 216,664 | 5.1051 | 4.8486 | 4.8491 | 5.025% | 5.014% |

The tuned comparison covered 3,026 reports and excluded 814 forecasts missing a benchmark. The 2025 check covered 12,887 reports and excluded 4,424. Giving each report equal weight preserved the direction in each period. Existing and adjusted MAE were 4.8894 and 4.8862 in the tuned run, then 4.8424 and 4.8429 in 2025.

### How much error did the adjustment save?

Positive savings favor the adjustment. We resampled paired errors 5,000 times by whole ticker and separately by whole earnings week to keep related forecasts together. The plan required both primary intervals to lie above zero and the 2025 comparison to favor the adjustment.

| MAE saved in percentage points | Estimate | 95% interval by ticker | 95% interval by week |
| --- | ---: | ---: | ---: |
| Tuned, 3,019 tickers and 12 weeks | +0.00310 | −0.00062 to +0.00670 | −0.00020 to +0.00564 |
| 2025, 3,654 tickers and 52 weeks | −0.00053 | −0.00260 to +0.00160 | −0.00278 to +0.00167 |

The planned 0.5-point improvement would have required saving 0.02634 points of MAE in the tuned run. Even the upper end of either interval falls short of that amount.

### Forecasts without usable options

The adjustment reached over 97% of these forecasts in both periods. The last column isolates the rows where the feature applied. All rows in this table remain in the overall scores above.

| Period | History available | Kept existing forecast | Calibrated median MAE | Existing MAE | Adjusted MAE | MAE saved where applied |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tuned | 34,261 of 35,206 (97.32%) | 945 | 5.7629 | 5.2855 | 5.2811 | +0.00450 |
| 2025 | 150,587 of 154,937 (97.19%) | 4,350 | 5.4717 | 5.1503 | 5.1510 | −0.00077 |

## What changed

The [new input](../../scripts/research/volatility_history.py) asks how large a company's earnings moves have been relative to its usual volatility. For example, if the median move was three times the daily volatility at past reports and current daily volatility is 2%, the input is 6%. The model learns how much weight to give this estimate.

For each ticker we use the four most recent distinct reports whose reactions were available strictly before the forecast date. We divide each absolute move by the 20-day Parkinson volatility estimated from daily highs and lows at the last snapshot before that report. We multiply the median ratio by volatility at the current snapshot. Both measures use the same annualization factor, which cancels out. Zero moves count. We require positive, finite volatility now and at two or more of the four reports.

Both models train on the same rows across both options groups. The calibrated baseline uses the historical median without usable options and the straddle estimate with them. Each lead and group gets its own multiplier fitted on training data. The candidate keeps the existing prediction for forecasts with usable options or insufficient history.

The [runner](../../scripts/research/earnings_experiments.py) refits one model per lead time for each method. The primary comparison uses 30 tuning trials per lead and model. The 2025 check uses fixed defaults with expanding quarterly training windows. Training labels must be available strictly before each window's start minus 25 days. Earlier reactions can inform later forecasts as they become available within a window.

These development periods have informed other experiments. Ticker history can be incomplete or affected by symbol reuse, and the archive cannot establish every provider arrival time. The intervals describe variation across observed tickers or weeks for the fitted models. They omit training uncertainty and selection across experiments.

## Reproduce

Follow the [archive and environment instructions](earnings-experiments.md#reproduce). The commands read the pinned receipt and 25 development files and write aggregate results only.

```bash
archive=/path/to/admission
export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned --volatility-history --workers 4 > volatility-history-tuned.json
LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability --volatility-history --workers 2 > volatility-history-stability.json
```
