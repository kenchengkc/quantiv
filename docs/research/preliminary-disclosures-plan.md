# Does an early earnings disclosure change the expected move?

**Hypothesis.** An explicit preliminary results announcement can reveal information before the scheduled earnings event. Adding one flag for that disclosure may reduce mean absolute error (MAE) on forecasts without usable options. Freeze this single exploratory comparison before training. Use no sign constraint, text embeddings or searches over windows, phrases or thresholds against outcomes.

## Identify a recent preliminary announcement

1. Use original SEC Form 8-K filings declaring [Item 2.02](https://www.sec.gov/files/form8-k.pdf#page=14). The item alone also covers ordinary results. Require an affirmative announcement of preliminary financial results or a preliminary earnings, sales or revenue measure in the primary filing, tied to a recently completed quarter or year with an explicit end date. Exclude future announcements, references to earlier disclosures and generic warnings. Look only in the primary filing, so disclosures confined to attachments can be missed.
2. Use the later of filing and Eastern acceptance dates, strictly before each forecast snapshot. Use only the latest Item 2.02 in the preceding 60 calendar days. An amendment, ambiguous issuer, uncertain timestamp, missing primary text or multiple filings on the latest day cannot establish a signal. Do not confirm a preliminary disclosure using subsequent results.
3. Reuse the [dated, one-to-one issuer mapping](../../scripts/research/industry_peers.py) and require the latest original 10-Q or 10-K period to be at most 180 days old. Its filing and acceptance dates must precede the snapshot. The disclosure must concern the next quarter, within 10 days of the expected month-end three months later. The end date must be no more than 60 days before disclosure. This is an inference from filings because the archive lacks a fiscal period identifier.
4. Encode a match as one and no detected announcement as zero. Keep missing inputs distinct from zero. For example, a January 13 filing about the quarter ended December 31 can first affect a January 14 snapshot if the last known statement covers September. A later ordinary results filing supersedes it for subsequent snapshots.

Use [ZipLime filing metadata](https://huggingface.co/datasets/ZipLime/sec-8k-events/tree/a300b760e774c827bd1a90c697dfbdb6d959e124) and [KL3M document text](https://huggingface.co/datasets/alea-institute/kl3m-data-edgar-8-k/tree/c31d725cb91b3d484b58af84d530fa39a41a4d81) for January 2023 through March 24, 2026. Pin input digests. Audit detected filings before scoring, without consulting outcomes. This reconstruction cannot recover all historical corrections or exact vendor delivery times.

## Paired evaluation

Repeat the [development comparison](volatility-history-plan.md#comparison) with one additional input. Train each per-lead model on both options groups. Substitute candidate predictions **only on flagged rows without usable options**. Retain the existing model everywhere else, including missing data, to isolate the contribution on exposed forecasts. Compare all methods on identical matched rows. Report flag counts, distinct reports, conditional errors and equal-report sensitivity alongside the overall score.

The primary comparison spans January 1 through March 24, 2026, with 30 tuning trials per lead and model. Separately test four expanding quarterly windows in 2025 with fixed defaults. Retain training-only calibration, the 25-day gap and six-month weighting. Require all three checks for a new independent evaluation.

- Improve reduction in MAE against calibration by at least **0.5 percentage points** across all matched primary forecasts, computed as 100 × (existing MAE − candidate MAE) / calibrated MAE.
- Both primary 95% lower bounds on paired MAE saved must exceed zero. Resample whole tickers and separately whole earnings weeks, using 5,000 draws each and seeds 17 and 18.
- Lower overall 2025 MAE relative to the existing model.

Publish even sparse, inconclusive or negative findings. Do not access October test predictions or prospective outcomes. Leave the registered study, production forecasts and promotion checks unchanged.
