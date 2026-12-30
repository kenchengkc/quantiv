#!/usr/bin/env python3
"""Verify that a provider-free recovery is pinned to a publishable R2 data release."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from data_release import _canonical_id, _sha256_file, verify_release
import options_snapshot_resilience as snapshots


class RecoveryVerificationError(RuntimeError):
    pass


def _read_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RecoveryVerificationError(f"required recovery evidence is missing: {path}")
    try:
        payload = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise RecoveryVerificationError(f"invalid JSON recovery evidence: {path}") from exc
    if not isinstance(payload, dict):
        raise RecoveryVerificationError(f"recovery evidence must be an object: {path}")
    return payload


def verify_recovery(
    data_dir: Path,
    *,
    expected_release_id: str,
    expected_manifest_id: str,
) -> dict[str, Any]:
    if not expected_release_id:
        raise RecoveryVerificationError(
            "provider-free recovery requires the exact promoted data release id"
        )
    if not expected_manifest_id:
        raise RecoveryVerificationError(
            "provider-free recovery requires the exact reconciliation manifest id"
        )

    verified = verify_release(data_dir)
    actual_release_id = str(verified["release_id"])
    if actual_release_id != expected_release_id:
        raise RecoveryVerificationError(
            f"recovery release mismatch: expected {expected_release_id}, "
            f"materialized {actual_release_id}"
        )

    pointer = _read_object(data_dir / "control" / "current_data_release.json")
    try:
        promoted_at = datetime.fromisoformat(str(pointer["promoted_at"]).replace("Z", "+00:00"))
    except (KeyError, ValueError) as exc:
        raise RecoveryVerificationError("data-release pointer has invalid promoted_at") from exc
    if promoted_at.tzinfo is None or promoted_at.utcoffset() is None:
        raise RecoveryVerificationError("data-release promoted_at must be timezone-aware")

    try:
        reconciliation = snapshots._validated_manifest(data_dir / "validation/data_reconciliation.json", None)
    except RuntimeError as exc:
        raise RecoveryVerificationError(str(exc)) from exc
    options_status = _read_object(data_dir / "validation" / "options_snapshot_status.json")

    actual_manifest_id = str(reconciliation.get("manifest_id") or "")
    if actual_manifest_id != expected_manifest_id:
        raise RecoveryVerificationError(
            f"recovery reconciliation mismatch: expected {expected_manifest_id}, "
            f"restored {actual_manifest_id or '<missing>'}"
        )

    core = {k: v for k, v in reconciliation.items() if k not in {"manifest_id", "generated_at"}}
    if actual_manifest_id != f"sha256:{_canonical_id(core)}":
        raise RecoveryVerificationError("reconciliation identity does not match its contents")

    _verify_options(data_dir, reconciliation, options_status)
    return {
        "release_id": actual_release_id,
        "release_files": int(verified["files"]),
        "release_bytes": int(verified["bytes"]),
        "promoted_at": promoted_at.isoformat(),
        "options_state": options_status["state"],
        "active_source_date": str(options_status["active_source_date"]),
        "reconciliation_manifest_id": str(reconciliation.get("manifest_id") or ""),
    }


def _verify_options(data_dir: Path, report: dict[str, Any], status: dict[str, Any]) -> None:
    if status.get("schema") != "quantiv.options-snapshot-status.v1":
        raise RecoveryVerificationError("unsupported options snapshot status schema")
    state = status.get("state")
    if state not in {"accepted", "fallback"}:
        raise RecoveryVerificationError(f"options snapshot is not recoverable from saved data: state={state!r}")

    # Catch-up can start from an older release. Bind to its own latest partition.
    active = snapshots._published_options_date(data_dir)
    partitions = snapshots._option_partitions(data_dir)
    if (not active or status.get("active_source_date") != active
            or max(partitions, default=None) != active):
        raise RecoveryVerificationError("active options date differs from the published partition")
    try:
        snapshots._require_source_date(report, active)
    except RuntimeError as exc:
        raise RecoveryVerificationError(str(exc)) from exc
    if report["source_reconciliation"].get("partition_sha256") != _sha256_file(partitions[active]):
        raise RecoveryVerificationError("reconciliation does not match the saved options partition")

    accepted = state == "accepted"
    policy = status.get("policy")
    if (not isinstance(policy, dict) or policy.get("refresh_scoring_allowed") is not True
            or policy.get("strict_options_candidate_accepted") is not accepted
            or policy.get("scoring_allowed") is not accepted
            or policy.get("fallback_mode") != (None if accepted else "last_published_snapshot")):
        raise RecoveryVerificationError(f"inconsistent {state} options policy")

    if accepted:
        if (not report["quality"]["decision_safe"] or status.get("critical_codes") != []
                or status.get("candidate_source_date") != active
                or status.get("candidate_manifest_id") != report["manifest_id"]):
            raise RecoveryVerificationError("accepted options decision contradicts the saved reconciliation")
        decision = status.get("generated_at")
    else:
        # The candidate ID refers to the rejected source, not the verified fallback.
        if (status.get("fallback_manifest_id") != report["manifest_id"]
                or set(snapshots._critical_codes(report)) - snapshots.SOFT_FALLBACK_CRITICAL_CODES):
            raise RecoveryVerificationError("fallback verification does not match the saved reconciliation")
        decision = status.get("fallback_verified_at")
    try:
        generated = datetime.fromisoformat(str(report.get("generated_at")))
        verified = datetime.fromisoformat(str(decision))
        if not generated <= verified <= datetime.now(timezone.utc):
            raise ValueError("decision outside the evidence interval")
    except (TypeError, ValueError) as exc:
        raise RecoveryVerificationError("invalid recovery evidence timestamps") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--expected-release-id", required=True)
    parser.add_argument("--expected-manifest-id", required=True)
    args = parser.parse_args()

    if os.getenv("PROVIDER_FREE_RECOVERY") != "1":
        raise SystemExit(
            "verify_refresh_recovery.py may only run with PROVIDER_FREE_RECOVERY=1"
        )

    try:
        result = verify_recovery(
            args.data_dir,
            expected_release_id=args.expected_release_id,
            expected_manifest_id=args.expected_manifest_id,
        )
    except (RecoveryVerificationError, RuntimeError) as exc:
        raise SystemExit(f"Provider-free recovery refused: {exc}") from exc

    print(
        "Provider-free recovery verified: "
        f"release={result['release_id']} · options={result['options_state']} "
        f"({result['active_source_date']}) · manifest={result['reconciliation_manifest_id']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
