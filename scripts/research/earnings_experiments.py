"""Compare independent point forecast changes on archived development rows only."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import io
import json
import logging
from multiprocessing import get_context
from pathlib import Path

import lightgbm
import numpy as np
import optuna
import pandas as pd

from ml.training_split import chronological_train_val_split, half_life_weights, temporal_dates
from model_trainer import train_point_model, tune_hyperparameters
from research import market_features
from research.earnings_archive import BASELINES, _checked_bytes, fit_scale
from research.earnings_benchmark import EVIDENCE, read_evidence
from research.industry_peers import classify, industry_moves, read_filings
from research.peer_reactions import peer_moves
from research.preliminary_disclosures import preliminary_disclosures
from research.sec_fundamentals import fundamentals
from research.short_interest import short_interest
from research.volatility_history import volatility_history
from research.walk_forward import feature_target_split

EVENT = ["__symbol", "__earnings_date"]
LEADS = range(1, 26)
MODELS = ["reference", "pooled", "residual"]
SEC_FEATURES = ("total_assets", "earnings_unpredictability", "leverage")
MARKET_FEATURES = ("liquidity", "overnight_gap", "short_interest")
EXTRA_FEATURES = {
    "peers": "__peer_move",
    "volatility_history": "__volatility_history",
    "preliminary": "__preliminary",
    **{name: "__" + name for name in SEC_FEATURES + MARKET_FEATURES},
}


def load_development(directory: Path, *, overnight_prices: Path | None = None) -> pd.DataFrame:
    evidence = read_evidence(EVIDENCE)
    receipt = json.loads(_checked_bytes(directory / "receipt.json", evidence["receipt_sha256"]))
    hashes = {entry["path"]: entry["sha256"] for entry in receipt["evidence_files"]}
    parts = []
    for lead in LEADS:
        name = f"development_T{lead}.parquet"
        data = _checked_bytes(directory / name, hashes[name])
        parts.append(pd.read_parquet(io.BytesIO(data)).assign(__lead=lead))

    frame = pd.concat(parts, ignore_index=True)
    frame["__earnings_date"] = pd.to_datetime(frame["__earnings_date"])
    snapshots, labels, _ = temporal_dates(frame)
    if not (labels < pd.Timestamp(evidence["cutoff"])).all():
        raise ValueError("Development labels cross the archive boundary")
    if not (frame.__earnings_date - snapshots).eq(pd.to_timedelta(frame.__lead, unit="D")).all():
        raise ValueError("Lead time disagrees with the archived snapshot")
    if frame.__symbol.isna().any() or frame.duplicated([*EVENT, "__lead"]).any():
        raise ValueError("Missing or duplicate event identity within a lead")
    if not frame.__cohort.isin(BASELINES).all() or not (np.isfinite(frame.target) & frame.target.ge(0)).all():
        raise ValueError("Invalid development cohort or target")
    frame["__snapshot_date"] = snapshots
    frame["__label_available_at"] = labels
    if overnight_prices is not None:
        frame["__overnight_gap"] = market_features.overnight_gap(frame, overnight_prices, receipt)
    return frame.sort_values(["__earnings_date", "__symbol", "__lead"]).reset_index(drop=True)


def calibrate(training: pd.DataFrame, rows: pd.DataFrame) -> pd.Series:
    """Fit the two benchmark offsets using one lead's training labels only."""
    offsets = pd.Series(np.nan, index=rows.index)
    for cohort, column in BASELINES.items():
        sample = training.loc[training.__cohort == cohort]
        scale = fit_scale(sample[column].to_numpy(float), sample.target.to_numpy(float))
        valid = (rows.__cohort == cohort) & rows[column].ge(0) & np.isfinite(rows[column])
        offsets.loc[valid] = rows.loc[valid, column] * scale
    return offsets


def _weights(rows):
    dates = rows.__earnings_date
    return half_life_weights(dates, dates.max(), 0.5)


def _predict(train, test, lead, *, tune, offsets=None):
    """Fit an absolute move or a signed correction. Never clip a correction alone."""
    inner, stop, _ = chronological_train_val_split(train, horizon_days=lead)
    x, y, _ = feature_target_split(train)
    x_test = test[x.columns]
    y_select = y
    if offsets is not None:
        # The final fit may use the stop labels. Tree selection must not.
        y_select = y - calibrate(inner, train).fillna(0)
        y = y - offsets.loc[train.index].fillna(0)
    selection = (
        x.loc[inner.index], y_select.loc[inner.index],
        x.loc[stop.index], y_select.loc[stop.index],
    )
    weights = _weights(inner)
    params = tune_hyperparameters(*selection, lead, n_trials=30, sample_weight=weights) if tune else None
    selected, _ = train_point_model(*selection, lead, sample_weight=weights, params=params)
    recipe = selected.get_params()
    recipe["n_estimators"] = selected.booster_.num_trees()
    model = lightgbm.LGBMRegressor(**recipe)
    model.fit(x, y, sample_weight=_weights(train))
    for flag in ("preliminary", "with_exhibits"):
        if flag in x:
            splits = model.booster_.feature_importance("split")[x.columns.get_loc(flag)]
            logging.info("T-%d %s: %d training rows flagged, %d splits", lead, flag, x[flag].eq(1).sum(), splits)
    predictions = pd.Series(model.predict(x_test), index=test.index)
    if offsets is not None:
        predictions += offsets.loc[test.index].fillna(0)
    if not np.isfinite(predictions).all():
        raise ValueError("Non-finite model forecast")
    return predictions.clip(lower=0)


def _separate(lead, train, test, tune, candidate):
    offsets = calibrate(train, pd.concat([train, test]))
    scores = pd.DataFrame({
        "calibrated": offsets.loc[test.index],
        "reference": _predict(train, test, lead, tune=tune),
    })
    if candidate:
        # Only the candidate sees the feature. All __ sidecars are excluded by the trainer.
        inputs = {candidate: EXTRA_FEATURES[candidate]}
        if candidate == "preliminary" and "__with_exhibits" in train:
            inputs["with_exhibits"] = "__with_exhibits"
        for name, column in inputs.items():
            feature = {column: column.removeprefix("__")}
            scores[name] = _predict(train.rename(columns=feature), test.rename(columns=feature), lead, tune=tune)
    else:
        scores["residual"] = _predict(train, test, lead, tune=tune, offsets=offsets)
    return scores


def evaluate_window(frame, start, end, *, tune, pool):
    train = frame.loc[frame.__label_available_at < start - pd.Timedelta(days=max(LEADS))]
    test = frame.loc[frame.__earnings_date.between(start, end, inclusive="left")]
    if train.empty or test.empty or train.__label_available_at.max() >= test.__snapshot_date.min():
        raise ValueError("Empty window or training labels exposed at evaluation")
    candidate = next((name for name, col in EXTRA_FEATURES.items() if col in frame), None)
    jobs = [
        pool.submit(_separate, lead, group, test.loc[test.__lead == lead], tune, candidate)
        for lead, group in train.groupby("__lead")
    ]
    if not candidate:
        pooled = _predict(
            train.rename(columns={"__lead": "lead_days"}),
            test.rename(columns={"__lead": "lead_days"}),
            None, tune=tune,
        )
    scores = pd.concat(job.result() for job in jobs)
    if not scores.index.sort_values().equals(test.index.sort_values()):
        raise ValueError("Per-lead forecasts do not cover the evaluation window exactly")
    fixed = test.__cohort == "strict_options"
    if candidate:
        feature = test[EXTRA_FEATURES[candidate]]
        if candidate == "preliminary":
            # A zero is a training example, but only positives change the forecast.
            scores["observed"] = feature.notna()
            supported = feature.eq(1)
        else:
            supported = feature.notna()
        scores["supported"] = supported
        if "__classified" in test:
            scores["classified"] = test.__classified
        if "__sic4_supported" in test:
            scores["sic4_supported"] = test.__sic4_supported
        scores.loc[fixed | ~supported, candidate] = scores.reference
        if "with_exhibits" in scores:
            expanded = test.__with_exhibits.eq(1)
            scores["expanded"] = expanded
            eligible = ~fixed & expanded
            scores.loc[~eligible, "with_exhibits"] = scores.reference
            # Both fits are already available. Switch only on a new match at this snapshot.
            scores["primary_first"] = scores.preliminary.mask(eligible & feature.eq(0), scores.with_exhibits)
    else:
        scores["pooled"] = pooled
        for name in ("pooled", "residual"):
            scores.loc[fixed, name] = scores.loc[fixed, "reference"]
    return test[[*EVENT, "__lead", "__cohort", "target"]].join(scores, validate="one_to_one")


def _intervals(savings, clusters, seed):
    """Resample paired error sums and row counts together, including repeated leads."""
    grouped = savings.groupby(clusters)
    counts = grouped.size().to_numpy()
    totals = grouped.sum().to_numpy()
    if len(counts) < 2:
        raise ValueError("At least two clusters required")
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(50):
        indices = rng.integers(len(counts), size=(100, len(counts)))
        draws.append(totals[indices].sum(axis=1) / counts[indices].sum(axis=1)[:, None])
    # Each predeclared pair of experiments shares a 5% error budget.
    adjusted = any(name in SEC_FEATURES + MARKET_FEATURES for name in savings.columns)
    tail = 0.0125 if adjusted else 0.025
    bounds = np.quantile(np.concatenate(draws), [tail, 1 - tail], axis=0)
    key = "saved_pp_97.5" if adjusted else "saved_pp_95"
    return {"clusters": len(counts), key: dict(zip(savings.columns, bounds.T.tolist()))}


def _metrics(errors, models):
    mae = errors[["calibrated", *models]].mean()
    metrics = {
        "matched": len(errors),
        "mae_pp": mae.to_dict(),
        "gain_vs_calibrated_pct": (100 * (1 - mae[models] / mae.calibrated)).to_dict(),
        "saved_vs_reference_pp": {k: mae.reference - mae[k] for k in models[1:]},
    }
    if "with_exhibits" in models:
        metrics["saved_vs_primary_pp"] = mae.preliminary - mae.with_exhibits
        metrics["primary_first_vs_primary_pp"] = mae.preliminary - mae.primary_first
        metrics["primary_first_vs_exhibits_pp"] = mae.with_exhibits - mae.primary_first
    return metrics


def summarize(scores):
    candidate = next((name for name in EXTRA_FEATURES if name in scores), None)
    models = ["reference", candidate] if candidate else MODELS
    if "with_exhibits" in scores:
        models.extend(["with_exhibits", "primary_first"])
    if scores.duplicated([*EVENT, "__lead"]).any() or not np.isfinite(scores[models]).all().all():
        raise ValueError("Duplicate or incomplete model forecasts")
    errors = scores.loc[scores.calibrated.notna()].copy()
    for name in ["calibrated", *models]:
        errors[name] = 100 * (errors[name] - errors.target).abs()
    events = errors.groupby(EVENT)[["calibrated", *models]].mean()
    savings = errors[models[1:]].rsub(errors.reference, axis=0)
    if "with_exhibits" in models:
        savings["increment_vs_primary"] = errors.preliminary - errors.with_exhibits
        savings["primary_first_vs_primary"] = errors.preliminary - errors.primary_first
        savings["primary_first_vs_exhibits"] = errors.with_exhibits - errors.primary_first
    report = {
        "available": len(scores), "excluded": len(scores) - len(errors), "events": len(events),
        **_metrics(errors, models),
        "equal_event_mae_pp": events.mean().to_dict(),
        "issuer": _intervals(savings, errors.__symbol, 17),
        "week": _intervals(savings, errors.__earnings_date.dt.to_period("W-SUN"), 18),
        "by_cohort": {k: _metrics(g, models) for k, g in errors.groupby("__cohort")},
        "by_quarter": {str(k): _metrics(g, models) for k, g in errors.groupby(errors.__earnings_date.dt.to_period("Q"))},
        "by_lead": {str(k): _metrics(g, models) for k, g in errors.groupby("__lead")},
    }
    if candidate:
        optionless = errors.loc[errors.__cohort == "optionless"]
        supported = optionless.loc[optionless.supported]
        report[f"matched_optionless_with_{candidate}"] = len(supported)
        if candidate != "peers" or "classified" in optionless:
            report["supported_optionless"] = _metrics(supported, models) if len(supported) else None
        if candidate == "preliminary":
            report["observed_optionless"] = int(optionless.observed.sum())
            report["flagged_optionless_events"] = len(supported.drop_duplicates(EVENT))
            report["flagged_optionless_tickers"] = supported.__symbol.nunique()
            if "with_exhibits" in models:
                expanded = optionless.loc[optionless.expanded]
                new = expanded.loc[~expanded.supported]
                report["expanded_optionless"] = _metrics(expanded, models) if len(expanded) else None
                report["newly_flagged_optionless"] = _metrics(new, models) if len(new) else None
                report["expanded_optionless_events"] = len(expanded.drop_duplicates(EVENT))
                report["events_with_new_forecasts"] = len(new.drop_duplicates(EVENT))
        if "classified" in optionless:
            report["peer_definition"] = "sec_sic_3" if "sic4_supported" in optionless else "sec_sic_4"
            report["matched_optionless_classified"] = int(optionless.classified.sum())
            if "sic4_supported" in supported:
                for label, mask in (("previously", supported.sic4_supported), ("newly", ~supported.sic4_supported)):
                    subset = supported.loc[mask]
                    report[f"{label}_supported_optionless"] = _metrics(subset, models) if len(subset) else None
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Local October receipt and development files")
    parser.add_argument("comparison", choices=["tuned", "stability"])
    parser.add_argument("--workers", type=int, default=1, help="Workers for per-lead fits")
    experiments = parser.add_mutually_exclusive_group()
    experiments.add_argument("--leverage", type=Path, metavar="SEC_DIR", help="Add as-filed liabilities over assets")
    experiments.add_argument("--short-interest", type=Path, metavar="FINRA_DIR", help="Add historical days to cover")
    experiments.add_argument("--liquidity", action="store_true", help="Add log typical daily trading value")
    experiments.add_argument("--overnight-gap", type=Path, metavar="PRICE_DIR",
                             help="Add median absolute overnight gaps outside earnings")
    experiments.add_argument("--preliminary-disclosures", type=Path, metavar="SEC_DIR",
                             help="Test an explicit preliminary results announcement on Form 8-K")
    experiments.add_argument("--total-assets", type=Path, metavar="SEC_DIR", help="Add log assets from prior filings")
    experiments.add_argument("--earnings-unpredictability", type=Path, metavar="SEC_DIR",
                             help="Add variability of year-over-year earnings changes from prior filings")
    experiments.add_argument("--volatility-history", action="store_true",
                             help="Rescale prior earnings moves by each ticker's pre-report volatility")
    experiments.add_argument("--peers", action="store_true", help="Compare risk and liquidity peers")
    experiments.add_argument("--industry", type=Path, metavar="SEC_DIR", help="Compare industry peers using local SEC ZIPs")
    parser.add_argument("--include-exhibits", action="store_true",
                        help="Compare primary-only, expanded EX-99 and primary-first disclosure forecasts")
    parser.add_argument("--sic-digits", type=int, choices=(3, 4), help="Industry match length (default 4)")
    args = parser.parse_args()
    if args.sic_digits is not None and not args.industry:
        parser.error("--sic-digits requires --industry")
    if args.include_exhibits and not args.preliminary_disclosures:
        parser.error("--include-exhibits requires --preliminary-disclosures")
    frame = load_development(args.archive, overnight_prices=args.overnight_gap)
    sec = next((name for name in SEC_FEATURES if getattr(args, name)), None)
    if args.liquidity:
        frame["__liquidity"] = market_features.liquidity(frame)
    elif args.short_interest:
        frame["__short_interest"] = short_interest(frame, args.short_interest)
    elif args.preliminary_disclosures:
        flags = preliminary_disclosures(frame, args.preliminary_disclosures, include_exhibits=args.include_exhibits)
        frame = frame.join(flags, validate="one_to_one")
    elif sec:
        frame[EXTRA_FEATURES[sec]] = fundamentals(frame, getattr(args, sec))[sec]
    elif args.volatility_history:
        frame["__volatility_history"] = volatility_history(frame)
    elif args.industry:
        identities = classify(frame, *read_filings(args.industry))
        frame["__classified"] = identities.sic.notna()
        frame["__peer_move"] = industry_moves(frame, identities, sic_digits=args.sic_digits or 4)
        if args.sic_digits == 3:
            frame["__sic4_supported"] = industry_moves(frame, identities).notna()
            if (frame.__sic4_supported & frame.__peer_move.isna()).any():
                raise ValueError("Three-digit grouping lost an exact industry match")
    elif args.peers:
        frame["__peer_move"] = peer_moves(frame)
    tune = args.comparison == "tuned"
    edges = (pd.DatetimeIndex(["2026-01-01", "2026-03-25"]) if tune
             else pd.date_range("2025-01-01", "2026-01-01", freq="QS"))
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=get_context("spawn")) as pool:
        windows = [
            evaluate_window(frame, start, end, tune=tune, pool=pool)
            for start, end in zip(edges, edges[1:])
        ]
    print(json.dumps({
        "comparison": args.comparison, "lightgbm": lightgbm.__version__, "optuna": optuna.__version__,
        **summarize(pd.concat(windows, ignore_index=True)),
    }, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
