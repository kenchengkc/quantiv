"""Replay the October 2026 earnings benchmark from aggregate absolute errors."""

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import quantiles

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/research/earnings-2026-10.json"
EVIDENCE_SHA256 = "cbd506c082063b48ec83a4a822a294c4313005ed1ec657a22d78314c4b5d0ee7"
LOSSES = ("raw", "calibrated", "model")


def read_evidence(path: Path) -> dict:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != EVIDENCE_SHA256:
        raise ValueError("Benchmark evidence digest mismatch")
    return json.loads(data)


def _totals(rows: list[dict]) -> dict:
    return {
        "matched": sum(row["matched"] for row in rows),
        **{key: math.fsum(row[key] for row in rows) for key in LOSSES},
    }


def _metrics(rows: list[dict]) -> dict:
    totals = _totals(rows)
    n = totals["matched"]
    available = sum(row["available"] for row in rows)
    return {
        "available": available, "matched": n, "excluded": available - n,
        **{f"{key}_mae_pp": totals[key] / n for key in LOSSES},
        "raw_gain_pct": 100 * (1 - totals["model"] / totals["raw"]),
        "calibrated_gain_pct": 100 * (1 - totals["model"] / totals["calibrated"]),
        "advantage_pp": (totals["calibrated"] - totals["model"]) / n,
    }


def _week_interval(weeks: list[dict]) -> list[float]:
    """Resample whole weeks, keeping forecasts for the same event together."""
    rng = random.Random(18)
    pairs = [(w["calibrated"] - w["model"], w["matched"]) for w in weeks]
    samples = []
    for _ in range(5000):
        errors, counts = zip(*rng.choices(pairs, k=len(pairs)))
        samples.append(math.fsum(errors) / sum(counts))
    cuts = quantiles(samples, n=40, method="inclusive")
    return [cuts[0], cuts[-1]]


def _summary(cohorts: list[dict], events: int) -> dict:
    horizons = [row for cohort in cohorts for row in cohort["horizons"]]
    # The combined comparison must sample the same week in both cohorts.
    by_week = defaultdict(list)
    for cohort in cohorts:
        for row in cohort["weeks"]:
            by_week[row["monday"]].append(row)
    weeks = [_totals(by_week[key]) for key in sorted(by_week)]
    weekly, by_lead = _totals(weeks), _totals(horizons)
    if any(not math.isclose(weekly[key], by_lead[key], rel_tol=0, abs_tol=1e-7) for key in weekly):
        raise ValueError("Weekly and horizon loss totals disagree")
    return {
        "events": events, "weeks": len(weeks), **_metrics(horizons),
        "advantage_ci95_pp": _week_interval(weeks),
    }


def replay(evidence: dict) -> dict:
    cohorts = evidence["cohorts"]
    report = {"combined": _summary(list(cohorts.values()), evidence["events"])}
    for name, cohort in cohorts.items():
        report[name] = {
            **_summary([cohort], cohort["events"]),
            "horizons": [
                {"days": row["days"], "scale": row["scale"], **_metrics([row])}
                for row in cohort["horizons"]
            ],
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Include all per-horizon results")
    parser.add_argument("--verify-archive", type=Path, metavar="DIR",
                        help="Refit calibration and check totals using the original local archive")
    args = parser.parse_args()
    evidence = read_evidence(EVIDENCE)
    if args.verify_archive:
        from research.earnings_archive import rebuild

        if rebuild(args.verify_archive, evidence["receipt_sha256"]) != evidence:
            raise ValueError("Archive replay differs from the published benchmark")
    report = replay(evidence)
    if args.json:
        print(json.dumps({
            "admission_id": evidence["admission_id"], "evidence_sha256": EVIDENCE_SHA256,
            "archive_verified": bool(args.verify_archive), **report,
        }, indent=2, allow_nan=False))
        return

    print("Quantiv earnings benchmark | October 2026 | Exploratory historical replay")
    print("Verified", "archive and aggregate totals" if args.verify_archive else "aggregate totals only")
    combined = report["combined"]
    print(f"{combined['events']:,} distinct matched events, {combined['matched']:,} matched forecasts, "
          f"{combined['excluded']:,} excluded for missing baselines")
    print("\nMean absolute error in percentage points (lower is better)")
    print("Cohort             Matched      Raw   Calibrated    Model   Gain vs raw   vs calibrated")
    for name, row in report.items():
        print(f"{name:16} {row['matched']:9,} {row['raw_mae_pp']:8.3f} {row['calibrated_mae_pp']:12.3f}"
              f" {row['model_mae_pp']:8.3f} {row['raw_gain_pct']:12.2f}% {row['calibrated_gain_pct']:14.2f}%")
    print("\nCalibrated error minus model error, paired 95% intervals by earnings week")
    for name, row in report.items():
        low, high = row["advantage_ci95_pp"]
        print(f"{name:16} {row['advantage_pp']:+.3f} [{low:+.3f}, {high:+.3f}] pp")


if __name__ == "__main__":
    main()
