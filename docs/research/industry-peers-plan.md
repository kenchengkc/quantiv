# Can recent earnings moves in the same industry reduce forecast error?

**Hypothesis.** Adding the median reaction of recent reporters in the same four-digit Standard Industrial Classification (SIC) reduces mean absolute error (MAE) against the existing per-lead model. This is a single exploratory comparison on previously studied development data.

## Freeze the industry rule

Use the [SEC financial statement submissions](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets) for dated SIC assignments and the [SEC insider filing submissions](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets) for dated ticker and issuer identifiers (CIKs). Use only public filing metadata. Pin the two tables for each quarter from 2022 Q4 through 2026 Q1.

1. On each snapshot date, look back 180 calendar days, excluding that date. Require a unique ticker-to-CIK link in both directions over that window. Match exact tickers after trimming and uppercasing. Give no credit for a current profile or a future filing.
2. Use the most recent SIC filing in the same window, dated by the later of filing and acceptance. Treat missing, conflicting or placeholder codes as unknown. The forecast company uses its own snapshot date. A peer uses its last pre-report snapshot.
3. Use the preceding 30 calendar days of available reactions, excluding the forecast day. Collapse repeated forecast leads to one report. Keep at most one report per other issuer, excluding the focal ticker and CIK. Require five distinct other issuers with the exact same SIC. Use the median absolute adjusted move. No volatility or liquidity filters, alternative industry definitions or window search.

## Comparison and decision

Repeat the [peer experiment](peer-reactions-plan.md) with this feature alone. Use the same pinned development rows, per-lead calibrated benchmarks, chronological training cutoffs, six-month half-life and inner splits. Fit the weekly point recipe with 30 tuning trials per model and lead for January 1 through March 24, 2026. Separately test four expanding quarterly splits in 2025 with fixed defaults. Keep reference predictions for usable options, unknown classifications or insufficient peers. Keep these rows in all matched totals.

Primary outcome is the reduction in MAE versus the reference across all matched forecasts. Report relative gains against the calibrated baseline, classification and peer coverage without usable options, the supported subset as a diagnostic, and an equal-event sensitivity check. Resample issuers (by ticker, as in the earlier comparison) and earnings weeks separately, 5,000 draws each with seeds 17 and 18. Recommend fresh independent evaluation only if both primary 95% lower bounds exceed zero and the aggregate 2025 comparison favors the change. Report either outcome. Leave the prospective study, production models and promotion checks untouched.
