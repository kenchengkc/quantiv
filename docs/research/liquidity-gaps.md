# Do trading liquidity and overnight gaps improve earnings forecasts?

**Keep the existing model.** Each input covered more than 99% of matched forecasts without usable options. Each improved the tuned reduction in error against calibration by about 0.075 percentage points, well below the [planned 0.5-point threshold](liquidity-gaps-plan.md). Neither passed both uncertainty checks, and both increased overall error in 2025.

These are independent experiments on reused development windows. Neither used the October test predictions or prospective outcomes. The [4.62% historical benchmark](../PAIRED_BENCHMARKS.md), [one-day forward study](optionless-t1/README.md) and [promotion checks](../INDEPENDENT_MODEL_EVALUATION.md) remain unchanged.

## All matched forecasts

Mean absolute error (MAE) is measured in percentage points of the absolute earnings move. Lower is better. Percentages in parentheses are relative reductions in MAE against calibration. The last column gives the change in that reduction compared with the existing model.

| Separate experiment | Calibrated MAE | Existing model | Candidate | Change in percentage points |
| --- | ---: | ---: | ---: | ---: |
| [Liquidity, tuned](liquidity-tuned.json) | 5.26701 | 4.90539 (6.8656%) | 4.90142 (6.9411%) | +0.0755 |
| [Overnight gaps, tuned](overnight-gap-tuned.json) | 5.26701 | 4.90539 (6.8656%) | 4.90143 (6.9408%) | +0.0752 |
| [Liquidity, 2025](liquidity-stability.json) | 5.10513 | 4.84861 (5.0249%) | 4.85064 (4.9850%) | −0.0398 |
| [Overnight gaps, 2025](overnight-gap-stability.json) | 5.10513 | 4.84861 (5.0249%) | 4.84878 (5.0215%) | −0.0034 |

The tuned window covered 49,624 forecasts for 3,026 reports from January 1 through March 24, 2026. The 2025 check covered 216,664 forecasts for 12,887 reports. The comparison excluded 814 and 4,424 forecasts missing a benchmark, respectively. Both controls reproduced the [prior experiment](sec-fundamentals.md) exactly at each lead, in each quarter and in each options group.

## Forecasts without usable options

The three MAEs include all matched forecasts in this group. The last column measures savings over the existing model on just the rows where the feature was available.

| Experiment | Feature available | Calibrated median MAE | Existing MAE | Candidate MAE | MAE saved where available |
| --- | ---: | ---: | ---: | ---: | ---: |
| Liquidity, tuned | 35,206 / 35,206 (100%) | 5.76289 | 5.28548 | 5.27987 | +0.00560 |
| Overnight gaps, tuned | 35,051 / 35,206 (99.56%) | 5.76289 | 5.28548 | 5.27990 | +0.00561 |
| Liquidity, 2025 | 154,937 / 154,937 (100%) | 5.47172 | 5.15025 | 5.15310 | −0.00284 |
| Overnight gaps, 2025 | 154,522 / 154,937 (99.73%) | 5.47172 | 5.15025 | 5.15050 | −0.00024 |

**The limiting factor was the size of the improvement per forecast.** At the observed coverage, liquidity needed to save 0.03712 MAE points per eligible forecast and gaps needed 0.03728 to clear the overall threshold. Each saved about 15% of what was needed. In 2025, overnight gaps helped in three quarters, but the loss in Q3 outweighed those gains. Liquidity helped only in Q4.

## Paired uncertainty

Positive savings favor the candidate. We resampled paired errors 5,000 times by whole ticker and separately by whole earnings week. The 97.5% intervals adjust for testing two inputs. The last column gives each report equal weight across its forecasts.

| MAE saved | Estimate | Interval by ticker | Interval by week | Equal report weights |
| --- | ---: | ---: | ---: | ---: |
| Liquidity, tuned | +0.00398 | −0.00191 to +0.00984 | −0.00065 to +0.00843 | +0.00403 |
| Overnight gaps, tuned | +0.00396 | −0.00015 to +0.00803 | +0.00037 to +0.00774 | +0.00396 |
| Liquidity, 2025 | −0.00203 | −0.00810 to +0.00377 | −0.00976 to +0.00405 | −0.00218 |
| Overnight gaps, 2025 | −0.00017 | −0.00329 to +0.00293 | −0.00334 to +0.00301 | −0.00024 |

Only the tuned week interval for overnight gaps excludes zero. The tuned comparison spans 12 earnings weeks. The intervals condition on the fitted models and omit uncertainty from retraining and earlier experiment selection.

## What changed in each model

**Trading liquidity.** The model already sees volume relative to recent trading. The new input measures the scale of that trading. Divide the archived dollar volume by the [20-session volume ratio](../../scripts/setup_duckdb_from_parquet.py) and take the natural log. Before the log, this equals the snapshot closing price times trailing mean share volume. It approximates typical dollar turnover. Short histories and share splits can affect the proxy.

**Overnight gap volatility.** For each of the last 60 exchange sessions including the snapshot, compute the absolute percentage change from the previous session's close to the open. Use the median of at least 50 valid gaps. An absent price breaks the pair. The [feature code](../../scripts/research/market_features.py) checks corporate-action coverage at both endpoints and omits transitions containing splits or dividends. It skips the affected opening for a known earnings time and both possible openings for uncertain timing. A blocked opening leaves earlier eligible gaps available.

An independent reconstruction from daily bars matched both feature columns, including missing values, for all 668,954 development snapshots. The pinned release fixes the inputs used for the replay. It cannot establish every historical calendar revision or provider delivery time.

Each fit uses both options groups and exactly one new input. The existing model supplies the prediction wherever options are usable or the candidate input is missing. Calibration fits the straddle and historical median multipliers separately using only training rows. All 25 lead times use the same 25-day gap, chronological selection and six-month weighting [as before](earnings-experiments.md#how-time-is-handled). The tuned window uses 30 trials per lead and model. The 2025 check uses four expanding quarterly windows with fixed defaults.

## Reproduce

Start with the [development archive and Python environment](earnings-experiments.md#reproduce). Liquidity needs only the pinned receipt and 25 development files. For overnight gaps, mirror the following paths from the original data store under a separate directory. The [runner](../../scripts/research/earnings_experiments.py) verifies the release identity and required file hashes using the pinned receipt.

- In `receipt.json`, use `source_admission.report.release_id` to locate `control/releases/<release_id>.json`. Copy its 739 daily `parquet/ohlcv/` entries through the final development snapshot on March 24, 2026.
- Copy the two partitions named by `source_admission.report.corporate_actions.datasets` for splits and dividends.
- Copy `models/candidates/<bundle_id>/inputs/earnings_calendar.parquet` from the same admission. Only symbol, report date and timing enter the computation.

Run these commands from the repository root. They print aggregate scores and save no models.

```bash
archive=/path/to/admission
prices=/path/to/market-data
export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
for feature in liquidity overnight-gap; do
    args=(--liquidity)
    if [[ "$feature" == "overnight-gap" ]]; then
        args=(--overnight-gap "$prices")
    fi
    LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned --workers 4 "${args[@]}" > "$feature-tuned.json"
    LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability --workers 2 "${args[@]}" > "$feature-stability.json"
done
```
