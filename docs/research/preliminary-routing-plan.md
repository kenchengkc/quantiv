# Can we preserve the original forecasts and use exhibits only for new matches?

This is an exploratory follow-up to the [exhibit comparison](preliminary-exhibits.md). We have already seen the subgroup errors. They suggest that retaining primary-only predictions could avoid the cost of refitting on previously covered reports. Those errors also imply the overall point estimates for this rule. Replaying the same development windows can verify the implementation and measure paired uncertainty, but cannot provide independent confirmation.

## Rule fixed before replay

For each forecast snapshot, choose a prediction using only information available at that snapshot.

1. Keep the existing model when options are usable.
2. Without usable options, keep the primary-only model for every original positive, even if the expanded detector also flags it.
3. Use the expanded model only when the primary flag is zero and the expanded flag is positive. Keep the existing prediction for unknown or unflagged forecasts.

Use the [same detectors and three fits](preliminary-exhibits-plan.md) without changing training, calibration or tuning. No fourth fit, blending, outcome-dependent selection or use of other lead times to choose a forecast.

## Checks

Repeat all 25 leads for January 1 through March 24, 2026 with 30 trials per fit and the four quarterly windows of 2025 with fixed defaults. Verify the prior matched controls and reconcile each overall MAE against the prior primary-only MAE plus the count-weighted change on newly covered rows. Report reductions against calibration and paired savings against the existing model and both flag models. Resample whole tickers and whole earnings weeks separately with 5,000 draws and seeds 17 and 18.

Retain the earlier requirements for considering a fresh independent test. The tuned reduction in MAE against calibration must exceed the existing model's reduction by at least 0.5 percentage points. Both tuned 95% lower bounds on savings versus the existing model must exceed zero and overall 2025 MAE must fall. Report both periods regardless of the result. Keep the October test predictions, prospective evaluation, production and promotion checks outside this experiment.
