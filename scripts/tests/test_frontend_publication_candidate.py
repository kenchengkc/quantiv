"""Publication candidates are bound to a producer attempt and a Git base."""

import hashlib
import io
import json
import subprocess
import zipfile
from pathlib import Path

import pytest

from scripts import frontend_publication_candidate as candidate


def run_data():
    return {
        "id": 123, "repository": {"full_name": "owner/repo"}, "head_repository": {"full_name": "owner/repo"},
        "path": ".github/workflows/data-refresh.yml", "head_branch": "main",
        "event": "schedule", "status": "completed", "conclusion": "success",
        "run_attempt": 2, "head_sha": "f" * 40,
    }


@pytest.mark.parametrize("override", [
    {"id": 456}, {"path": ".github/workflows/ci.yml"}, {"event": "pull_request"},
    {"head_branch": "feature"}, {"conclusion": "failure"}, {"run_attempt": 1},
    {"head_repository": {"full_name": "contributor/repo"}},
])
def test_verifies_dedicated_producer_main_repo_and_exact_attempt(override):
    run = run_data()
    candidate.verify_run(run, "owner/repo", 123, 2)
    with pytest.raises(ValueError):
        candidate.verify_run({**run, **override}, "owner/repo", 123, 2)


def test_archive_requires_digest_and_only_candidate_files():
    base = "f" * 40
    def archive(extra=None):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as output:
            output.writestr(candidate.BASE, base + "\n")
            output.writestr(candidate.PIN, "{}")
            if extra:
                output.writestr(extra, "unrelated")
        content = data.getvalue()
        return content, "sha256:" + hashlib.sha256(content).hexdigest()

    data, digest = archive()
    assert candidate.unpack(data, digest) == (base, {candidate.PIN: b"{}"})
    with pytest.raises(ValueError, match="digest"):
        candidate.unpack(data, "sha256:" + "1" * 64)
    with pytest.raises(ValueError, match="Unexpected"):
        candidate.unpack(*archive("README.md"))


@pytest.mark.parametrize("stage", ["skipped", "success"])
def test_missing_artifact_distinguishes_noop_from_failed_handoff(monkeypatch, tmp_path, stage):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    answers = iter([run_data(), {"artifacts": []}, {"total_count": 1, "jobs": [{
        "steps": [{"name": candidate.STAGE_STEP, "conclusion": stage}],
    }]}])
    monkeypatch.setattr(candidate, "api", lambda _path: next(answers))
    if stage == "success":
        with pytest.raises(ValueError, match="artifact is missing"):
            candidate.prepare(123, 2)
    else:
        candidate.prepare(123, 2)
    assert not (tmp_path / "output").exists()


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


@pytest.fixture
def main_checkout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-b", "main")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.test")
    pin = Path(candidate.PIN)
    pin.parent.mkdir(parents=True)
    pin.write_text(json.dumps({"release_id": "1" * 64}))
    metadata = Path("config/ticker_renames.json")
    metadata.parent.mkdir()
    metadata.write_text("{}")
    git("add", ".")
    git("commit", "-m", "base")
    return git("rev-parse", "HEAD"), pin, metadata


def test_verified_candidate_stages_only_changed_files_and_retries_as_noop(main_checkout):
    base, pin, metadata = main_checkout
    Path("unrelated").touch()
    git("add", "unrelated")
    git("commit", "-m", "unrelated advance")
    head = git("rev-parse", "HEAD")
    Path("unrelated").write_text("working copy")
    files = {
        candidate.PIN: json.dumps({"release_id": "2" * 64, "source_revision": base}).encode(),
        str(metadata): metadata.read_bytes(),
    }

    assert candidate.stage_candidate(base, base, files)
    assert git("diff", "--cached", "--name-only") == candidate.PIN
    assert pin.read_bytes() == files[candidate.PIN]
    assert git("rev-parse", "HEAD") == head

    git("commit", "-m", "published")
    assert not candidate.stage_candidate(base, base, files)
    assert git("diff", "--cached", "--name-only") == ""


def test_metadata_only_candidate_preserves_the_pin(main_checkout):
    base, pin, metadata = main_checkout
    files = {candidate.PIN: pin.read_bytes(), str(metadata): b'{"renames": {}}'}
    assert candidate.stage_candidate(base, base, files)
    assert git("diff", "--cached", "--name-only") == str(metadata)


def test_stale_pin_rejects_metadata_changes_before_any_write(main_checkout):
    base, pin, metadata = main_checkout
    files = {str(metadata): b'{"renames": {}}', candidate.PIN: pin.read_bytes()}
    pin.write_text(json.dumps({"release_id": "3" * 64}))
    git("commit", "-am", "newer publication")
    with pytest.raises(ValueError, match="stale"):
        candidate.stage_candidate(base, base, files)
    assert metadata.read_bytes() == b"{}"
    assert git("diff", "--cached", "--name-only") == ""


def test_changed_pin_must_name_the_verified_producer_base(main_checkout):
    base, _, _ = main_checkout
    files = {candidate.PIN: json.dumps({"release_id": "2" * 64, "source_revision": "e" * 40}).encode()}
    with pytest.raises(ValueError, match="source revision"):
        candidate.stage_candidate(base, base, files)


def test_trusted_attempt_signals_the_shared_push_action(main_checkout, monkeypatch, tmp_path):
    base, pin, metadata = main_checkout
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as output:
        output.writestr(candidate.BASE, base)
        output.writestr(candidate.PIN, pin.read_bytes())
        output.writestr(str(metadata), '{"renames": {}}')
    archive = data.getvalue()
    endpoint = "repos/owner/repo/actions/runs/123"
    artifact = {
        "id": 456, "name": "frontend-publication-candidate-2", "expired": False,
        "digest": "sha256:" + hashlib.sha256(archive).hexdigest(),
    }
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    outputs = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(outputs))
    answers = {endpoint: {**run_data(), "head_sha": base},
               f"{endpoint}/artifacts?name={artifact['name']}": {"artifacts": [artifact]}}
    monkeypatch.setattr(candidate, "api", answers.__getitem__)
    command = candidate.command

    def github_zip_or_git(*args):
        if args[0] == "git":
            return command(*args)
        assert args == ("gh", "api", "repos/owner/repo/actions/artifacts/456/zip")
        return archive

    monkeypatch.setattr(candidate, "command", github_zip_or_git)
    candidate.prepare(123, 2)
    assert outputs.read_text() == "changed=true\n"
    assert git("diff", "--cached", "--name-only") == str(metadata)
