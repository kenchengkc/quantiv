# Can as-filed financial statements improve earnings move forecasts?

This is a two-hypothesis exploratory comparison on [previously used development data](earnings-experiments.md). Freeze both tests before fitting. Each candidate adds exactly one input to the existing per-lead model. Do not combine them or search over definitions.

1. **Company size.** Smaller businesses may have larger earnings reactions. Use the natural logarithm of positive total assets in dollars at the latest available fiscal period.
2. **Earnings unpredictability.** Companies with unstable earnings may have larger reactions. For quarter q, subtract net income four quarters earlier from that quarter's net income and divide by positive total assets four quarters earlier. Take the sample standard deviation of these signed changes over the latest four fiscal quarter slots. Require three or four valid changes. Keep zero and negative earnings. Never reach back to replace missing slots.

## Information available at each snapshot

- Use the SEC [financial statements](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets) from 2020 Q1 through 2026 Q1 and [insider filing headers](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets) from 2022 Q4 through 2026 Q1. Pin the [Parquet mirror](https://huggingface.co/datasets/syncster-data/economic-data/tree/10990903244941e14a354db9882057f32968a2a7/sec) by file digest.
- Require a one-to-one ticker and issuer match in the preceding 180 calendar days, excluding the snapshot date. No industry requirement or current company profiles. Only use filings whose filing and acceptance dates both precede the snapshot. Use the most recent reporting period, at most 180 days old. Missing inputs for that period stay missing.
- Use the first original 10-Q or 10-K per issuer and period. Ignore amendments, flags that a filing was later amended, and comparative figures from later filings. Require unambiguous, company-wide US GAAP facts in USD for the filing's own period. Use Assets for the balance sheet and NetIncomeLoss for income.
- Use standalone quarters for Q1–Q3. Derive Q4 from annual income minus the same fiscal year's first nine months in the Q3 filing. Require the corresponding fiscal year and quarter and exact three-month spacing in the SEC's rounded period ends. Only use components available by the snapshot.

## Comparison and decision

Repeat the [paired evaluation](volatility-history-plan.md#comparison) separately for each input. Keep all 25 leads and the same training rows, calibration, six-month weighting, purge and tuning budget. Use existing predictions for usable options or missing inputs. Include those forecasts in the overall score. Report coverage, eligible-row results, equal-report sensitivity and both controls.

For each candidate, recommend a new independent test only if all three checks pass.

- On January 1 through March 24, 2026 with 30 tuning trials per lead and model, improve relative error reduction against calibration by at least **0.5 percentage points**. Compute 100 × (existing MAE − candidate MAE) / calibrated MAE across all matched forecasts.
- Both lower bounds for paired mean absolute error (MAE) saved must exceed zero. Use 5,000 draws by ticker and separately by earnings week with seeds 17 and 18. Report two-sided **97.5% intervals** for each candidate, applying a Bonferroni correction for these two hypotheses. This does not account for earlier exploration on these windows.
- Reduce overall MAE in the separate 2025 stability comparison with four expanding quarterly training windows and fixed defaults.

Publish both results regardless of outcome. Do not access October test predictions or prospective results. Keep production forecasts, the registered study and promotion checks unchanged.
