# Does volatility-adjusted earnings history improve forecasts?

**Hypothesis.** A company's past earnings moves relative to its own volatility at the time help predict its next absolute move. This is one exploratory test on previously studied development data. An earlier check established feature availability only.

## One additional input

Use only the [pinned development rows](earnings-2026-10.json). For each forecast snapshot, take the four most recent distinct reports for that ticker whose adjusted reactions were available strictly before the snapshot date. Use the last snapshot before each historical report for its 20-day Parkinson volatility, estimated from daily high and low prices. Count each report once across all 25 lead times.

Divide each prior absolute move by its corresponding volatility. Require at least two valid ratios among those four reports. Zero moves count. Ignore missing, nonpositive or nonfinite volatility without reaching further back. Multiply the median ratio by the current snapshot's positive, finite volatility in the same units. This one input is the only change to the candidate. Do not try other estimators, windows or thresholds.

## Comparison

Repeat the [paired development evaluation](earnings-experiments-plan.md). Train on both options groups using the existing per-lead point recipe, six-month weighting, chronological splits and training-only calibration. Use reference forecasts for usable options or unavailable history. Keep these rows in the common matched sample. Report coverage, unsupported counts, equal-event sensitivity, results without options, and results where the feature applied.

The primary run scores January 1 through March 24, 2026 with 30 tuning trials per lead and model. The separate stability check uses fixed defaults over four expanding quarterly splits in 2025. Each window uses training labels strictly before its first day minus 25 days. Prior reactions can enter later features once observable, with no refit during a window.

## Decision

Measure mean absolute error (MAE) saved against the reference across all matched forecasts. Report each model's relative error reduction against the calibrated baseline. Recommend a fresh independent test only if all three conditions hold.

- Primary gain over calibration improves by at least **0.5 percentage points**, computed as 100 × (reference MAE − candidate MAE) / calibrated MAE.
- Both primary 95% lower bounds for MAE saved exceed zero. Resample paired errors by ticker and separately by earnings week, with 5,000 draws each and seeds 17 and 18.
- Overall 2025 MAE is lower than the reference.

Publish the result either way. Do not use archived October test predictions or prospective outcomes. Leave the registered study, production forecasts and promotion checks unchanged.
