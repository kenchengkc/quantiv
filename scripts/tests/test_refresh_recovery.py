import hashlib
import json
from pathlib import Path

import pytest

from ml.data_reconciliation import _canonical_id
from scripts.data_release import build_release
from scripts.verify_refresh_recovery import (
    RecoveryVerificationError,
    verify_recovery,
)


def _write_recovery_evidence(
    data_dir: Path, *, state: str = "accepted", bad_digest: bool = False, quote_date: str = "2026-09-25"
) -> tuple[str, str]:
    parquet = data_dir / "parquet/options_chain/year=2026/month=09/2026-09-25.parquet"
    parquet.parent.mkdir(parents=True, exist_ok=True)
    parquet.write_bytes(b"immutable-test-parquet")
    _, _, manifest = build_release(data_dir)
    release_id = manifest["release_id"]

    validation = data_dir / "validation"
    validation.mkdir(parents=True, exist_ok=True)
    reconciliation = {
        "schema": "quantiv.data-reconciliation.v2",
        "source_reconciliation": {
            "source_date": "2026-09-25",
            "partition_sha256": "0" * 64 if bad_digest else hashlib.sha256(parquet.read_bytes()).hexdigest(),
        },
        "quote_quality": {"source_date": quote_date},
        "quality": {
            "status": "passed",
            "decision_safe": True,
            "critical_exceptions": 0,
            "warnings": 0,
        },
        "exceptions": [],
    }
    manifest_id = _canonical_id(reconciliation)
    reconciliation.update(manifest_id=manifest_id, generated_at="2026-09-26T04:00:00Z")
    (validation / "data_reconciliation.json").write_text(json.dumps(reconciliation))

    accepted = state == "accepted"
    options = {
        "schema": "quantiv.options-snapshot-status.v1",
        "state": state,
        "generated_at": "2026-09-26T04:01:00Z",
        "active_source_date": "2026-09-25",
        "candidate_source_date": "2026-09-25",
        "candidate_manifest_id": manifest_id,
        "critical_codes": [],
        "policy": {
            "scoring_allowed": accepted,
            "strict_options_candidate_accepted": accepted,
            "refresh_scoring_allowed": state in {"accepted", "fallback"},
            "fallback_mode": "last_published_snapshot" if state == "fallback" else None,
        },
    }
    if state == "fallback":
        options.update(candidate_source_date="2026-09-26", candidate_manifest_id="sha256:rejected",
                       fallback_manifest_id=manifest_id, fallback_verified_at="2026-09-26T04:02:00Z")
    (validation / "options_snapshot_status.json").write_text(json.dumps(options))
    return release_id, manifest_id


def test_recovery_accepts_exact_verified_release(tmp_path):
    release_id, manifest_id = _write_recovery_evidence(tmp_path)
    result = verify_recovery(
        tmp_path,
        expected_release_id=release_id,
        expected_manifest_id=manifest_id,
    )
    assert result["release_id"] == release_id
    assert result["options_state"] == "accepted"
    assert result["active_source_date"] == "2026-09-25"


def test_recovery_refuses_different_release_id(tmp_path):
    _, manifest_id = _write_recovery_evidence(tmp_path)
    with pytest.raises(RecoveryVerificationError, match="release mismatch"):
        verify_recovery(
            tmp_path,
            expected_release_id="sha256:not-the-release",
            expected_manifest_id=manifest_id,
        )


def test_recovery_refuses_blocked_options_state(tmp_path):
    release_id, manifest_id = _write_recovery_evidence(tmp_path, state="blocked")
    with pytest.raises(RecoveryVerificationError, match="not recoverable"):
        verify_recovery(
            tmp_path,
            expected_release_id=release_id,
            expected_manifest_id=manifest_id,
        )


def test_recovery_requires_release_pin(tmp_path):
    _, manifest_id = _write_recovery_evidence(tmp_path)
    with pytest.raises(RecoveryVerificationError, match="exact promoted data release id"):
        verify_recovery(
            tmp_path,
            expected_release_id="",
            expected_manifest_id=manifest_id,
        )


def test_recovery_refuses_different_reconciliation_manifest(tmp_path):
    release_id, _ = _write_recovery_evidence(tmp_path)
    with pytest.raises(RecoveryVerificationError, match="reconciliation mismatch"):
        verify_recovery(
            tmp_path,
            expected_release_id=release_id,
            expected_manifest_id="sha256:wrong-manifest",
        )

@pytest.mark.parametrize("field, value", [
    ("active_source_date", "2026-09-24"),
    ("candidate_source_date", "2026-09-24"),
    ("generated_at", "2026-09-26T03:59:00Z"),
    ("strict_options_candidate_accepted", False),
    ("scoring_allowed", False),
    ("fallback_mode", "last_published_snapshot"),
])
def test_recovery_rejects_inconsistent_acceptance(tmp_path, field, value):
    release, manifest = _write_recovery_evidence(tmp_path)
    path = tmp_path / "validation/options_snapshot_status.json"
    options = json.loads(path.read_text())
    target = options["policy"] if field in options["policy"] else options
    target[field] = value
    path.write_text(json.dumps(options))
    with pytest.raises(RecoveryVerificationError):
        verify_recovery(tmp_path, expected_release_id=release, expected_manifest_id=manifest)


@pytest.mark.parametrize("mismatch", [{"bad_digest": True}, {"quote_date": "2026-09-24"}])
def test_recovery_binds_reconciliation_to_partition_bytes_and_date(tmp_path, mismatch):
    release, manifest = _write_recovery_evidence(tmp_path, **mismatch)
    with pytest.raises(RecoveryVerificationError, match="partition"):
        verify_recovery(tmp_path, expected_release_id=release, expected_manifest_id=manifest)


def test_recovery_verifies_the_restored_fallback_instead_of_the_rejected_candidate(tmp_path):
    release, manifest = _write_recovery_evidence(tmp_path, state="fallback")
    restored = verify_recovery(tmp_path, expected_release_id=release, expected_manifest_id=manifest)
    assert restored["options_state"] == "fallback"
    path = tmp_path / "validation/options_snapshot_status.json"
    options = json.loads(path.read_text())
    options["fallback_manifest_id"] = options["candidate_manifest_id"]
    path.write_text(json.dumps(options))
    with pytest.raises(RecoveryVerificationError, match="fallback"):
        verify_recovery(tmp_path, expected_release_id=release, expected_manifest_id=manifest)


def test_recovery_rejects_changed_report_with_original_id(tmp_path):
    release, manifest = _write_recovery_evidence(tmp_path)
    path = tmp_path / "validation/data_reconciliation.json"
    report = json.loads(path.read_text())
    report["quality"]["status"] = "changed"
    path.write_text(json.dumps(report))
    with pytest.raises(RecoveryVerificationError, match="identity"):
        verify_recovery(tmp_path, expected_release_id=release, expected_manifest_id=manifest)
