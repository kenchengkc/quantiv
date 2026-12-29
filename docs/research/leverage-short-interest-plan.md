# Do leverage and short interest improve forecasts of absolute earnings moves?

Two independent exploratory tests on [reused development periods](earnings-experiments.md). Fix the definitions before fitting. Use one input per model and no joint model or search over variants.

## Inputs known before the snapshot

**Financial leverage.** Debt and other obligations may magnify the equity response to earnings news. Use total liabilities divided by total assets on the latest [eligible original SEC statement](sec-fundamentals.md#how-the-inputs-were-built). Require both facts in the same filing and period, company-wide US GAAP amounts in USD, nonnegative liabilities and positive assets. Keep ratios above one. Neither a missing fact nor a conflicting value permits backfilling an older period. Retain the 180-day limits, unique historical issuer link and strict filing and acceptance cutoff.

**Short interest.** Crowded short positions may amplify a price move. Measure days to cover as current short shares divided by the same FINRA cycle's positive average daily share volume. Use the raw ratio, including fractions below one. Ignore prior-cycle shares, change fields and the displayed days-to-cover value.

- Use the [consolidated files](https://www.finra.org/finra-data/browse-catalog/equity-short-interest/files). Pin each file's digest, settlement date, scheduled publication date and the UTC modification timestamp of the available copy. Both the publication day and the modification day must strictly precede the forecast snapshot. No later correction can be backdated. These are reconstructed availability bounds and cannot recover every original vintage.
- Choose the newest settlement among eligible files, at most 45 calendar days before the snapshot. Select the file before looking up the ticker. A late replacement for an older settlement cannot supersede a newer cycle. Require a unique exact symbol, an exchange listing, nonnegative short shares, positive volume and no current-cycle split flag. Missing or unusable records stay missing. Do not substitute an older position or infer zero from absence.

## Comparison and decision

Use the [same historical comparison](liquidity-gaps-plan.md#evaluation). Train on both options groups. Replace the existing forecast only for rows without usable options and with the candidate input available. Retain every matched forecast for comparison with the existing model and the training-only calibrated baseline. Keep all 25 leads, six-month weighting, the 25-day training gap and chronological model selection.

Require all three conditions to recommend a fresh independent test.

1. Improve the overall relative reduction in mean absolute error (MAE) against calibration by at least 0.5 percentage points over the existing model from January 1 through March 24, 2026. Use 30 trials per model and lead.
2. Both lower bounds for paired MAE savings over the existing model must exceed zero. Use 5,000 bootstrap draws separately by whole ticker and whole earnings week with seeds 17 and 18. Use 97.5% two-sided intervals for these two experiments.
3. Reduce overall MAE in 2025 with fixed defaults over four expanding quarterly windows.

Publish both outcomes, coverage and equal-report sensitivity. Use no October test predictions or prospective outcomes. Leave the registered evaluation, production and promotion checks unchanged.
