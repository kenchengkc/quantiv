# Does matching on three SIC digits expand coverage and reduce error?

This exploratory follow-up changes one part of the [four-digit test](industry-peers-plan.md). Resolve the full dated Standard Industrial Classification (SIC) and issuer identity first, including all existing ambiguity, expiry and placeholder rules. Group the resulting four-character codes by their first three characters, preserving leading zeros. Recompute the median across all qualifying issuers in that group, including on rows that already had five exact matches.

## Coverage

Use matched forecasts without usable options as the denominator. Compare the fraction with at least five qualifying peer issuers under each rule on identical snapshots. Keep the 30-day reaction window, strict availability cutoff, self exclusion and one vote per other issuer. Verify no forecast loses coverage. Report newly covered forecasts separately from forecasts already covered by the four-digit rule. Neither coverage flag is a model input.

## Forecast quality

Use the same [pinned inputs](industry-peers-sources.json), per-lead training recipe, six-month weighting, chronological splits, calibrated benchmarks and fallback predictions as the four-digit experiment. Train only the reference and the candidate with the three-digit median as its one extra feature. Compare against the published four-digit run after verifying control scores and matched populations.

Score January 1 through March 24, 2026 with 30 tuning trials per model and lead. Check four earlier quarters of 2025 separately using fixed defaults. Measure mean absolute error (MAE) saved versus the reference over all matched forecasts and relative MAE reduction against calibration. Keep equal-event weighting and covered subsets as diagnostics. Resample whole tickers and separately whole earnings weeks with 5,000 draws each (seeds 17 and 18).

Only recommend a fresh independent test if both primary 95% lower bounds for MAE saved exceed zero and the combined 2025 change favors the candidate. Publish either result. This reuses development periods and has no role in promotion or the registered prospective study.
