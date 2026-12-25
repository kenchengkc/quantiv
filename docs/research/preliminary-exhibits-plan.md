# Do 8-K exhibits extend coverage of preliminary results?

**Hypothesis.** Some companies disclose the precise fiscal period in a press release attached to an 8-K. Including those releases may identify additional earnings reports and lower forecast error. This is one exploratory extension of the [primary filing experiment](preliminary-disclosures-plan.md). Freeze the comparison before fitting, with no tuning of text rules against outcomes.

## Change only the documents searched

- Use the [same pinned files](preliminary-disclosures-sources.json), snapshot issuer links, publication cutoffs and fiscal period checks. Keep the original 8-K detector as a separate control. Require an eligible, readable primary Item 2.02 section. Only try attachments when the original detector finds no qualifying period.
- Use EX-99 and numbered EX-99 exhibits from the same original 8-K accession, issuer and filing date. Look in the first 2,500 normalized characters of each exhibit to focus on the headline and opening paragraphs. Apply the existing affirmative preliminary results and explicit recent period-end rule to each document separately. Do not join text across files or use a later amendment or final result for confirmation.
- Count identical period ends once per filing. Require one unambiguous qualifying date across the exhibits. Otherwise keep the original classification. Preserve all primary positives and missing values. Use the latest filing in the preceding 60 days, strictly before the snapshot, even if that filing clears an earlier flag.
- Check newly detected filings before scoring without viewing outcomes. Report incremental coverage among matched forecasts without usable options. Distinguish additional forecast rows from entirely new company reports.

## Comparison

Refit the existing model, the primary-only flag and the expanded flag on the same training rows. Each flag model sees exactly one additional binary input. Retain the existing prediction on every row with usable options and wherever that model's flag is zero or unknown. Score against the same training-only calibrated baseline across all 25 leads. Report paired differences against both the existing model and the primary-only version. On newly covered rows the primary-only version uses the existing prediction. Report the change on those rows separately from the effect of retraining on previously covered rows.

Repeat the [paired development procedure](preliminary-disclosures-plan.md#paired-evaluation). The tuned window covers January 1 through March 24, 2026, with 30 trials per lead and model. The 2025 check uses fixed defaults and four expanding quarterly windows. Keep the 25-day training gap and six-month weighting.

Retain the same three requirements for recommending a fresh independent test. Increase the overall reduction against calibration by at least 0.5 percentage points relative to the existing model, require both primary 95% lower bounds for paired MAE saved to exceed zero and lower overall 2025 MAE. Resample whole tickers and whole earnings weeks separately, 5,000 draws with seeds 17 and 18. The primary-only comparison and subsets describe where any change comes from.

Publish both windows regardless of the outcome. Keep the October test predictions and prospective outcomes out of the experiment. Leave production, the prospective study and promotion checks unchanged.
