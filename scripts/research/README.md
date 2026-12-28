# Research commands

Run these commands from the repository root. The [benchmark replay](../../docs/PAIRED_BENCHMARKS.md) uses published aggregates. The checks below take your own inputs. Keep local outputs under [data/research/](../../data/README.md).

```bash
python3 -m research.earnings_benchmark --json
```

## Pin the inputs

[Build and verify a manifest](research_manifest.py) with each input’s relative path, byte length and SHA-256, the Git revision and the research cutoff. Verification rejects a modified manifest, a missing or changed file, or a path outside the repository. Include the manifest ID with exported results.

```bash
python scripts/research/research_manifest.py build \
  data/processed/events.parquet data/processed/options.parquet \
  --as-of 2026-09-02T20:00:00Z --out data/research/manifest.json
python scripts/research/research_manifest.py verify data/research/manifest.json
```

## Audit feature availability

[Check one CSV row per observation](lookahead_audit.py). Missing timestamps and features arriving after the decision fail the check. The report lists affected rows, time differences and counts by feature. The result depends on the supplied timestamps.

```bash
python scripts/research/lookahead_audit.py data/research/feature_timestamps.csv \
  --decision-column decision_at --available-column available_at \
  --feature-column feature --id-column event_id --out data/research/lookahead-audit.json
```

## Estimate uncertainty in earnings moves

[Compare realized and priced moves](event_study_inference.py) in chronological order. A circular moving-block bootstrap preserves short-range dependence. The two-sided sign-flip test assumes a symmetric null around zero. Report the sample definition alongside the results. The comparison omits spreads, liquidity, selection effects and post-event volatility changes.

```bash
python scripts/research/event_study_inference.py data/research/events.csv \
  --realized-column realized_abs_move --priced-column straddle_pct \
  --block-size 4 --out data/research/event-study-inference.json
```

## Check forecast ranges

[Evaluate holdout or walk-forward forecasts](quantile_calibration.py) for coverage, calibration error, pinball loss and crossed quantiles. With the columns below, the report also gives P10–P90 and P25–P75 coverage and mean width.

```bash
python scripts/research/quantile_calibration.py data/research/forecast_holdout.csv \
  --target realized_abs_move --quantile p10=0.10 --quantile p25=0.25 \
  --quantile p50=0.50 --quantile p75=0.75 --quantile p90=0.90 \
  --out data/research/quantile-calibration.json
```

## Correct for multiple comparisons

[Adjust the full family of hypotheses](multiple_testing.py) declared before reviewing results. Choose Benjamini–Hochberg to control the false discovery rate or Holm to control family-wise error. Output preserves row order and adds `adjusted_p_value` and `reject_null`.

```bash
python scripts/research/multiple_testing.py data/research/signal-tests.csv \
  --p-value-column p_value --method benjamini-hochberg --alpha 0.05 \
  --out data/research/signal-tests-adjusted.csv
```
