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


def test_archive_requires_digest_and_only_proposal_files():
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
    monkeypatch.setattr(candidate, "command", lambda *_args: b"[]")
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


def test_proposal_push_retry_and_stale_main(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    repo = tmp_path / "checkout"
    repo.mkdir()
    monkeypatch.chdir(repo)
    git("init", "--bare", "-b", "main", str(tmp_path / "origin"))
    git("init", "-b", "main")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.test")
    git("remote", "add", "origin", str(tmp_path / "origin"))
    pin = Path(candidate.PIN)
    pin.parent.mkdir(parents=True)
    pin.write_text(json.dumps({"release_id": "1" * 64}))
    git("add", ".")
    git("commit", "-m", "base")
    base = git("rev-parse", "HEAD")
    git("push", "origin", "main")
    branch = "automation/frontend-publication-123-2"
    proposal = {candidate.PIN: json.dumps({"release_id": "2" * 64, "source_revision": base}).encode()}

    git("checkout", "--detach", "main")
    assert candidate.prepare_branch(branch, base, base, {candidate.PIN: pin.read_bytes()}) is None
    head = candidate.prepare_branch(branch, base, base, proposal)
    assert git("ls-remote", "origin", f"refs/heads/{branch}").split()[0] == head
    assert git("ls-remote", "origin", "refs/heads/main").split()[0] == base

    git("checkout", "main")
    Path("unrelated").touch()
    git("add", ".")
    git("commit", "-m", "unrelated")
    assert candidate.prepare_branch(branch, base, base, proposal) == head

    git("reset", "--hard")
    git("checkout", "main")
    pin.write_text(json.dumps({"release_id": "3" * 64}))
    git("commit", "-am", "newer publication")
    with pytest.raises(ValueError, match="stale"):
        candidate.prepare_branch(branch, base, base, proposal)
