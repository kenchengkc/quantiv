# Can recent earnings reactions of comparable companies reduce forecast error?

**Hypothesis.** Adding the median absolute earnings reaction of recent peers reduces mean absolute error (MAE) versus Quantiv's existing per-lead model. This exploratory test reuses historical development periods. It has no role in promotion or the registered one-day evaluation.

## Freeze one peer definition

Use only the [pinned development files](earnings-2026-10.json). The archive has dated trading observations but no dated industry classifications. Define peers by similar price volatility and trading activity. Use no profile data, cross-period ranks or future membership lists.

1. Combine all 25 lead times into one reaction per ticker and report date. Require agreement on the reaction and its price and availability dates. Use the last snapshot strictly before that report for its trading characteristics.
2. For each forecast, consider reactions available in the preceding 30 calendar days, excluding the snapshot date. Keep only the latest eligible report per other ticker. A reaction must have both closing prices by its availability date. An earlier report in the evaluation period can inform a later forecast only after its reaction becomes available.
3. Compare each ticker's 20-day volatility estimated from daily highs and lows and its daily dollar volume with the forecast ticker's values on the snapshot date. Both measures must be positive and finite. Require the larger volatility to be at most 1.25 times the smaller, and the larger dollar volume at most three times the smaller. These fixed tolerances allow more variation in one day's trading activity than in a 20-day estimate.
4. Use the median absolute adjusted move across at least five distinct peers. Otherwise leave the feature missing. The count is for diagnostics only. No search over windows, matching tolerances or aggregations.

## Paired comparison

Repeat the [existing development comparison](earnings-experiments-plan.md) with the same calendar boundaries, training population, six-month half-life, inner chronological selection, final refits and per-lead calibrated benchmarks. Add only the peer feature to the candidate. Train on both quote groups. Use the reference forecast for usable options or insufficient peer coverage. Keep every matched forecast in scoring. Report coverage separately.

The primary run uses the weekly point recipe with 30 tuning trials per model on each lead and scores January 1 through March 24, 2026. The stability check uses the trainer's untuned defaults for four expanding quarterly splits in 2025. Never train on evaluation outcomes within a split. Compute each feature as of its own snapshot, including on training rows.

Measure MAE saved against the reference, weighted equally by matched forecast, and relative MAE reduction against the calibrated baseline. Report the comparison without usable options and equal-event sensitivity. Resample companies and earnings weeks separately, keeping paired errors together, with 5,000 draws each and seeds 17 and 18. Recommend a fresh independent test only if both primary 95% lower bounds exceed zero and the aggregate 2025 comparison favors the candidate. Publish either outcome.
