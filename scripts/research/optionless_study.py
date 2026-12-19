"""Verify the registered study and produce a single aggregate report after its checkpoint."""

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

from research.earnings_benchmark import EVIDENCE, EVIDENCE_SHA256, read_evidence

STUDY = EVIDENCE.parent / "optionless-t1"
PROTOCOL = STUDY / "protocol.json"
RESULTS = STUDY / "results.md"
REGISTRATION = "c0761f9ca924342603ddf256ea3b9475bab4e45241bd348c0b23d75c2cf9aa2d"
NOTICE = "8d2052314ec69385d074b7268b0b50923b5d83b4bbe7081718a8831901dc9180"


def read_protocol(path: Path = PROTOCOL) -> dict:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != REGISTRATION:
        raise ValueError("Study registration changed")
    protocol = json.loads(data)
    evidence = read_evidence(EVIDENCE)
    original = evidence["cohorts"][protocol["cohort"]]["horizons"][0]
    if (original["days"] != protocol["horizon_calendar_days"]
            or original["scale"] != protocol["multiplier"]
            or EVIDENCE_SHA256 != protocol["calibration_evidence_sha256"]):
        raise ValueError("Calibration differs from registration")
    return protocol


def status(protocol: dict, now: datetime, path: Path = RESULTS) -> str:
    if hashlib.sha256(path.read_bytes()).hexdigest() != NOTICE:
        return "closed"
    return "due" if now >= datetime.fromisoformat(protocol["checkpoint_utc"]) else "waiting"


def verified_ledger(data_dir: Path, protocol: dict):
    import pandas as pd
    from ml.model_bundle import verify_bundle_dir, verify_monitor_receipt
    from ml.model_control import selection_exposure_end

    models = data_dir / "models"
    bundle = models / "bundles" / protocol["bundle_id"]
    manifest = verify_bundle_dir(bundle)
    metadata = json.loads((bundle / "metadata_T1.json").read_text())
    exposed = selection_exposure_end(metadata)
    first_snapshot = pd.Timestamp(protocol["first_event"]) - pd.Timedelta(days=1)
    if (manifest["bundle_id"] != protocol["bundle_id"] or exposed is None or exposed >= first_snapshot
            or protocol["cohort"] not in manifest["serving_capabilities"]["1"]
            or any(metadata[k] != protocol[k] for k in ("feature_protocol", "target_protocol"))):
        raise ValueError("Frozen bundle is incompatible with the study")
    monitoring = models / "monitoring"
    path = monitoring / "prediction_ledger.parquet"
    receipt = verify_monitor_receipt(
        json.loads((monitoring / "latest_monitoring.receipt.json").read_bytes()),
        ledger_path=path, report_path=monitoring / "latest_monitoring.json",
    )
    return pd.read_parquet(path), receipt


def verify_window(data_dir: Path, protocol: dict, actions: dict) -> None:
    """A new release pointer can refer to older prices after an options-only refresh."""
    import duckdb
    from ml.causal_features import reaction_sessions

    last = reaction_sessions(date.fromisoformat(protocol["last_event"]), "amc")
    if last is None:
        raise ValueError("Missing final reaction session")
    through = last[1]
    if (actions["query_start"] > protocol["first_event"]
            or actions["query_end"] < through.isoformat()
            or actions["source_options_date"] < through.isoformat()):
        raise ValueError("Corporate actions do not cover the study window")
    prices = data_dir / "parquet/ohlcv/year=*/month=*/*.parquet"
    with duckdb.connect() as conn:
        covered = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM read_parquet(?) WHERE date = ? AND close > 0)",
            [str(prices), through],
        ).fetchone()[0]
    if not covered:
        raise ValueError("Prices missing for the final reaction session")


def final_analysis(data_dir: Path, protocol: dict, now: datetime, ledger, receipt: dict):
    from prospective_outcomes import read_verified_labels
    from research.optionless_evaluation import evaluate

    checkpoint = datetime.fromisoformat(protocol["checkpoint_utc"])
    pointer = json.loads((data_dir / "control/current_data_release.json").read_bytes())
    for stamp in (receipt["created_at"], pointer["promoted_at"]):
        if not checkpoint <= datetime.fromisoformat(stamp) <= now:
            raise ValueError("Awaiting a verified post-checkpoint ledger and market data release")

    # Check timing disagreements across the full ledger before selecting this bundle.
    labels, source = read_verified_labels(data_dir, ledger)
    if source["release_id"] != pointer["release_id"]:
        raise ValueError("Market release changed during evaluation")
    verify_window(data_dir, protocol, source["corporate_actions"])
    result = evaluate(ledger, labels, protocol, now)
    return render(result, receipt, source, now)


def render(result: dict, receipt: dict, source: dict, now: datetime) -> str:
    def metric(value):
        return "Unavailable" if value is None else f"{value:.5f}"

    lines = [
        "# One-day earnings forecasts without usable options",
        "",
        f"**Final verdict — {result['verdict']}.** January 1 through June 30, 2027.",
        "",
        f"Of {result['screened']:,} T1 records for the frozen bundle, {result['matched']:,} matched "
        f"events across {result['issuers']:,} issuers and {result['weeks']} earnings weeks qualified.",
        "",
        "| Mean absolute error | Percentage points |",
        "| --- | ---: |",
        f"| Quantiv | {metric(result['model_mae'])} |",
        f"| Calibrated historical median | {metric(result['baseline_mae'])} |",
        f"| Baseline minus Quantiv | {metric(result['advantage'])} |",
        "",
        "Positive differences favor Quantiv. Both errors use the same events.",
        "",
    ]
    if result["intervals"]:
        lines += ["| Paired 95% interval | Lower | Upper |", "| --- | ---: | ---: |"]
        for key, (lo, hi) in result["intervals"].items():
            lines.append(f"| By {key} | {lo:+.6f} | {hi:+.6f} |")
    else:
        lines.append("The sample missed a registered minimum. No directional conclusion is warranted.")
    lines += ["", "## Excluded records", ""]
    lines.extend(f"- {label.capitalize()} — {n:,}" for label, n in result["excluded"].items())
    lines += [
        "", "## Evidence", "",
        "[Registration](protocol.json) · [Method and decision rules](README.md)",
        "",
        f"- Evaluated at {now.isoformat()}",
        f"- Protocol SHA-256 `{REGISTRATION}`",
        f"- Signed ledger SHA-256 `{receipt['ledger']['sha256']}`",
        f"- Verified release `{source['release_id']}`",
        f"- Calendar SHA-256 `{source['calendar_source']['sha256']}`",
        f"- Corporate actions receipt `{source['corporate_actions']['receipt_id']}`",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--status", action="store_true", help="Check the publication window without data access")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    protocol = read_protocol()
    state = status(protocol, now)
    if args.status or state == "closed":
        print(state)
        return
    ledger, receipt = verified_ledger(args.data_dir, protocol)
    if state == "waiting":
        print("Verified frozen bundle and signed forecast ledger. No outcomes scored before the checkpoint.")
        return
    report = final_analysis(args.data_dir, protocol, now, ledger, receipt)
    output = args.data_dir / "validation/optionless-t1.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report)
    print(report)


if __name__ == "__main__":
    main()
