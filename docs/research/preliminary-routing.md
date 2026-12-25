# What if exhibits only fill gaps in the primary filing?

**Keep the existing model.** Preserving primary-only predictions and using the exhibit model on new matches produced the lowest error in early 2026. In 2025, primary only still did slightly better. The new rule improved the tuned reduction in error against calibration by **0.077 percentage points** over the existing model, below the [0.5-point requirement](preliminary-routing-plan.md) for considering a fresh independent test.

The [earlier subgroup results](preliminary-exhibits.md#why-more-coverage-made-little-difference) suggested this rule and already implied its average errors. This replay checks the actual forecast choices and estimates uncertainty on those same development periods. It offers no independent confirmation.

## All matched forecasts

Mean absolute error (MAE) is in percentage points of the absolute earnings move. Lower is better. Percentages in parentheses show the relative reduction in MAE against calibration. The baseline uses the median move over the previous four quarters without usable options and the relative straddle price with usable options. Each is calibrated on training rows only.

| Window | Forecasts | Calibrated MAE | Existing | Primary only | Expanded | Primary first |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Jan 1–Mar 24, 2026, tuned](preliminary-routing-tuned.json) | 49,624 | 5.26701 | 4.90539 (6.866%) | 4.90238 (6.923%) | 4.90222 (6.926%) | 4.90132 (6.943%) |
| [2025, fixed defaults](preliminary-routing-stability.json) | 216,664 | 5.10513 | 4.84861 (5.025%) | 4.84831 (5.031%) | 4.84848 (5.027%) | 4.84839 (5.029%) |

## Which prediction was used?

The [runner](../../scripts/research/earnings_experiments.py) selects one of three existing predictions per snapshot. A later filing cannot change the selection for an earlier lead time. The expanded model is still trained on all the same training rows. Only its use at prediction time changes.

| Prediction source | Condition at forecast time | Tuned | 2025 |
| --- | --- | ---: | ---: |
| Primary only | No usable options and a qualifying primary filing | 1,237 | 1,692 |
| Expanded | No usable options, primary flag zero and an exhibit match | 201 | 354 |
| Existing | Usable options, no match or unknown disclosure status | 48,186 | 214,618 |

The new matches covered just 13 reports in the tuned window and 25 in 2025. On those rows, MAE fell from 5.78309 to 5.52091 in early 2026 and rose from 5.78077 to 5.82999 in 2025. All other predictions were identical to the primary-only strategy.

**Coverage limits the possible gain.** Holding every other prediction fixed, even perfect predictions on the 201 new rows would increase the overall tuned reduction against calibration by only 0.502 percentage points over the existing model. To reach 0.5 points, MAE on those rows would have to fall to about 0.025. Further work on this narrow subset alone has little chance of clearing that bar.

## Paired uncertainty

Positive savings favor primary first. We resampled whole tickers and whole earnings weeks separately, 5,000 times each. Giving every report equal weight preserves the direction of all six comparisons.

| MAE saved by primary first | Estimate | 95% interval by ticker | 95% interval by week |
| --- | ---: | ---: | ---: |
| Tuned vs existing | +0.00407 | +0.00152 to +0.00677 | +0.00151 to +0.00647 |
| Tuned vs primary only | +0.00106 | +0.00039 to +0.00188 | +0.00062 to +0.00163 |
| Tuned vs expanded | +0.00090 | −0.00041 to +0.00219 | +0.00012 to +0.00156 |
| 2025 vs existing | +0.00021 | −0.00037 to +0.00077 | −0.00025 to +0.00061 |
| 2025 vs primary only | −0.00008 | −0.00033 to +0.00014 | −0.00036 to +0.00014 |
| 2025 vs expanded | +0.00008 | −0.00006 to +0.00023 | −0.00003 to +0.00025 |

Both tuned lower bounds against the existing model exceeded zero and overall 2025 error fell. All 2025 intervals include zero. These intervals condition on the fitted models and omit uncertainty from training and choosing the rule after seeing the previous results.

## Verification and reproduction

We checked the selected prediction on all 271,526 evaluation rows before excluding 814 and 4,424 forecasts missing a benchmark. All prior control errors reproduced across the 25 leads, quarters and options groups. The overall MAEs also matched an independent calculation using the previous results. Start with primary-only MAE and add the change in error on newly covered rows multiplied by their fraction of matched forecasts.

Run the [same exhibit commands and pinned inputs](preliminary-exhibits.md#scope-and-reproduction) with `--include-exhibits`. The JSON now includes `primary_first` alongside the three controls, with no fourth fit. The 25-day gap, six-month weighting, 30 trials per tuned fit and four expanding quarterly checks in 2025 are unchanged. This uses only development data and leaves the [October benchmark](../PAIRED_BENCHMARKS.md), [prospective evaluation](optionless-t1/README.md) and [promotion checks](../INDEPENDENT_MODEL_EVALUATION.md) unchanged.
