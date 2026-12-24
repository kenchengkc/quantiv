# Two independent earnings forecast experiments

This is an exploratory development plan. Earlier analyses have used these periods. Neither the October evaluation rows nor the registered study supply new observations here.

## Questions

1. Does sharing one direct model across 25 lead times reduce error? Add calendar days to earnings as the only new input. Keep the original target.
2. Does predicting the signed error of a calibrated benchmark reduce error? Keep 25 separate models and the original inputs. Add the benchmark back before clipping the final move at zero.

Compare each change separately to the same direct per-lead reference and calibrated benchmarks. Use all cohorts for training, as in the existing trainer. Change only forecasts without usable options. Hold the reference prediction fixed when usable options exist. Never combine the two changes.

## Data and training

Use only the 25 development files pinned by the [October archive](earnings-2026-10.json). Require labels strictly before March 26, 2026. Each evaluation window groups all forecasts for a company report by earnings date. Use expanding history with labels strictly before the start of that window minus 25 days. Select tree counts and any hyperparameters on an inner chronological split, purged by label availability before the first validation snapshot. Refit on all eligible training rows. Use the same six-month half-life for every model.

- Primary comparison covers January 1 through March 24, 2026. Refit the weekly point recipe once at the cutoff with 30 tuning trials per model, including the reference. Replaying a later deployed bundle would expose earlier outcomes.
- Stability check covers each quarter of 2025 separately. Use the trainer's untuned defaults and inner early stopping for every model to limit cost. Keep these results separate from the tuned comparison.

Fit a nonnegative multiplier separately by lead and quote availability on the training portion of each split. Use the straddle with usable options and the median of up to four past absolute earnings moves otherwise. For residual learning, use the inner training fit to transform both inner training and validation targets. Recompute the multiplier on outer training for final fitting and evaluation. Missing benchmarks contribute a zero offset to training and are excluded from paired scores for every model. Zero medians remain valid.

## Analysis and decision

Primary measure is the decrease in mean absolute error (MAE) in percentage points versus the direct reference across all matched forecasts, weighted equally by forecast. Report relative reductions against the calibrated benchmark on the same rows, exclusions, results without options, by lead and window, and an equal-weight-per-event sensitivity check.

Resample whole issuers and separately whole earnings weeks, keeping paired errors together, with 5,000 draws each (seeds 17 and 18). Report percentile 95% intervals for each candidate's error savings. These exploratory intervals condition on fitted predictions and do not account for trying two changes. Only recommend a fresh independent test if both primary lower bounds exceed zero and the aggregate 2025 comparison favors the same change. Report both results regardless. No model publication, changes to promotion rules, prospective scoring or writes to the forecast ledger.
