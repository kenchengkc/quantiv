# Do trading liquidity and overnight gaps help forecast earnings moves?

Freeze two separate tests before fitting. These are [reused development periods](earnings-experiments.md). The archive already established that the liquidity inputs are present on every matched forecast without usable options in both windows.

## Features at the end of the snapshot session

1. **Absolute trading liquidity.** A given amount of new information may move a thinly traded stock further. Use the natural log of archived dollar volume divided by the archived 20-session volume ratio, taking the log after division. This equals the snapshot close times the trailing average share volume, in log dollars. Require finite positive inputs and quotient. Keep the original rolling window, including any short histories or changes in share units.
2. **Overnight gap volatility.** Stocks that routinely gap overnight may react more to news outside market hours. Take the median of `abs(open / previous_close - 1)` over the 60 exchange sessions ending at the snapshot. Require at least 50 valid gaps in that fixed window. Retain zero gaps. Require finite positive prices for consecutive exchange sessions, with both endpoints covered for corporate actions. Omit transitions with a split or cash dividend. Never bridge a missing session.

Use the October admission's price release, original earnings calendar and corporate-action partitions. Exclude openings affected by earnings using only calendar dates and timing. For before-open reports exclude that session. For after-close reports exclude the next session. For unclear timing exclude both possible openings. No forecast can depend on a later report or price. The pinned vintage does not prove when every historical correction was available.

## Evaluation

Repeat the [paired comparison](sec-fundamentals-plan.md#comparison-and-decision) independently. Train on both options groups, adding one feature to the existing model. Use candidate predictions only on forecasts without usable options and with that feature available. Keep the reference prediction everywhere else. Score the same matched rows against the reference and the training-only calibrated baseline at all 25 leads. Keep the 25-day training gap, six-month weighting, chronological selection and existing hyperparameter budget.

Require all three conditions before recommending a fresh independent test for a candidate.

- From January 1 through March 24, 2026, with 30 trials per lead and model, increase the overall relative reduction in mean absolute error (MAE) against calibration by at least 0.5 percentage points over the reference.
- Both tuned lower bounds for paired MAE savings over the reference must exceed zero. Resample whole tickers and separately whole earnings weeks, using 5,000 draws and seeds 17 and 18. Use two-sided 97.5% intervals to adjust for these two tests.
- Lower overall MAE in 2025 across four expanding quarterly windows with fixed defaults.

Publish both outcomes with coverage and equal-report sensitivity. No combined model, search over definitions or use of October test predictions or prospective results. Keep production, the registered study and promotion checks unchanged.
