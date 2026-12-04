"""Run the direct publication entry point against a real local Git remote."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from push_checked_main import read_run


SCRIPT = Path(__file__).resolve().parents[1] / "push_checked_main.py"


def git(cwd, *args):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


@pytest.fixture
def publication(tmp_path):
    remote, checkout = tmp_path / "origin.git", tmp_path / "checkout"
    git(tmp_path, "init", "--bare", "-q", "-b", "main", str(remote))
    git(tmp_path, "clone", "-q", str(remote), str(checkout))
    git(checkout, "config", "user.name", "Fixture")
    git(checkout, "config", "user.email", "fixture@example.com")
    for path in ("config", "pin", "unrelated"):
        (checkout / path).write_text("original")
    git(checkout, "add", ".")
    git(checkout, "-c", "commit.gpgsign=false", "commit", "-qm", "baseline")
    git(checkout, "push", "-q", "origin", "main")
    # This shim serves the two GitHub REST endpoints. An optional second writer
    # advances the real remote while the first candidate's checks are in flight.
    program = tmp_path / "gh"
    program.write_text("""#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path

def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()

log = Path(os.environ["RUN_LOG"])
runs = json.loads(log.read_text()) if log.exists() else []
if "POST" in sys.argv:
    branch = sys.argv[-1].removeprefix("ref=")
    head = git("ls-remote", "origin", "refs/heads/" + branch).split()[0]
    workflow = sys.argv[-3].split("/")[-2]
    runs.append({"id": len(runs)+1, "path": ".github/workflows/" + workflow, "head_branch": branch,
                 "head_sha": head, "event": "workflow_dispatch", "status": "completed", "conclusion": "success"})
    log.write_text(json.dumps(runs))
    print(json.dumps({"workflow_run_id": len(runs)}))
else:
    run = runs[int(sys.argv[-1].split("/")[-1])-1].copy()
    if os.getenv("DELAY_VISIBILITY") and run["id"] == 1:
        marker = log.with_suffix(".pending")
        if not marker.exists():
            marker.touch()
            sys.exit("gh: Not Found (HTTP 404)")
    if run["id"] == 2 and os.getenv("RACE_PATH"):
        os.chdir(os.environ["OTHER_CHECKOUT"])
        path = os.environ["RACE_PATH"]
        Path(path).write_text(os.getenv("RACE_CONTENT", "concurrent"))
        git("add", "--", path)
        git("-c", "user.name=Concurrent", "-c", "user.email=concurrent@example.com", "-c", "commit.gpgsign=false",
            "commit", "-qm", "concurrent writer")
        git("push", "origin", "main")
    if run["id"] == 2:
        if os.getenv("FAIL_CHECK"): run["conclusion"] = "failure"
        if os.getenv("WRONG_SHA"): run["head_sha"] = "a" * 40
    print(json.dumps(run))
""")
    program.chmod(0o755)
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(remote), str(other))
    output, log = tmp_path / "output", tmp_path / "runs.json"

    def publish(**extra):
        output.write_text("")
        result = subprocess.run(
            [sys.executable, str(SCRIPT)], cwd=checkout, capture_output=True, text=True,
            env={**os.environ, "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ID": "42",
                 "GITHUB_RUN_ATTEMPT": "1", "GITHUB_REPOSITORY": "fixture/fixture", "COMMIT_MESSAGE": "Update",
                 "GITHUB_OUTPUT": str(output), "RUN_LOG": str(log), "OTHER_CHECKOUT": str(other),
                 "PATH": f"{tmp_path}:{os.environ['PATH']}", **extra},
        )
        assert not git(remote, "for-each-ref", "refs/heads/automation/verify-*")
        return result, output.read_text().strip(), json.loads(log.read_text()) if log.exists() else []

    return remote, checkout, publish


def test_noop_and_verified_push(publication):
    remote, checkout, publish = publication
    assert publish()[1:] == ("pushed=false", [])
    (checkout / "config").write_text("proposed")
    git(checkout, "add", "config")
    result, output, runs = publish()
    assert result.returncode == 0, result.stderr
    assert output == "pushed=true"
    assert [r["path"] for r in runs] == [".github/workflows/ci.yml", ".github/workflows/security.yml"]
    assert {r["head_sha"] for r in runs} == {git(remote, "rev-parse", "main")}
    assert git(remote, "show", "main:config") == "proposed"
    # The caller can retry the original staged index after the commit lands.
    assert publish()[1:] == ("pushed=false", runs)


def test_new_run_can_be_temporarily_missing_after_dispatch(publication):
    remote, checkout, publish = publication
    (checkout / "config").write_text("proposed")
    git(checkout, "add", "config")
    result, output, runs = publish(DELAY_VISIBILITY="1")
    assert result.returncode == 0, result.stderr
    assert output == "pushed=true"
    assert len(runs) == 2
    assert {run["head_sha"] for run in runs} == {git(remote, "rev-parse", "main")}


@pytest.mark.parametrize(("status", "first_poll", "attempts"), [
    (404, True, 7), (404, False, 1), (403, True, 1),
])
def test_run_lookup_fails_closed(monkeypatch, status, first_poll, attempts):
    calls = []

    def missing(command, **kwargs):
        calls.append(command)
        assert len(calls) <= attempts
        return subprocess.CompletedProcess(command, 1, stderr=f"gh: request failed (HTTP {status})")

    monkeypatch.setattr(subprocess, "run", missing)
    monkeypatch.setattr("push_checked_main.time.sleep", lambda _: None)
    with pytest.raises(RuntimeError, match=f"HTTP {status}"):
        read_run("actions", 42, first_poll=first_poll)
    assert calls == [["gh", "api", "actions/runs/42"]] * attempts


@pytest.mark.parametrize("problem", ["FAIL_CHECK", "WRONG_SHA"])
def test_failed_or_wrong_revision_is_never_pushed(publication, problem):
    remote, checkout, publish = publication
    base = git(remote, "rev-parse", "main")
    (checkout / "config").write_text("proposed")
    git(checkout, "add", "config")
    result, output, _ = publish(**{problem: "1"})
    assert result.returncode != 0 and not output
    assert git(remote, "rev-parse", "main") == base


def test_transient_main_push_reuses_the_verified_commit(publication):
    remote, checkout, publish = publication
    hook = remote / "hooks/pre-receive"
    hook.write_text("""#!/bin/sh
while read -r old new ref; do
    if [ "$ref" = refs/heads/main ] && [ ! -f rejected-once ]; then
        touch rejected-once
        exit 1
    fi
done
""")
    hook.chmod(0o755)
    (checkout / "config").write_text("proposed")
    git(checkout, "add", "config")
    result, output, runs = publish()
    assert result.returncode == 0, result.stderr
    assert output == "pushed=true" and (remote / "rejected-once").is_file()
    assert len(runs) == 2
    assert {r["head_sha"] for r in runs} == {git(remote, "rev-parse", "main")}


@pytest.mark.parametrize(("path", "content", "expected"), [
    ("unrelated", "concurrent", "pushed=true"), ("config", "proposed", "pushed=false"),
    ("config", "concurrent", ""), ("pin", "concurrent", ""),
])
def test_racing_main_update(publication, path, content, expected):
    remote, checkout, publish = publication
    (checkout / "config").write_text("proposed")
    git(checkout, "add", "config")
    result, output, runs = publish(GUARD_PATH="pin", RACE_PATH=path, RACE_CONTENT=content)
    assert (result.returncode == 0) == bool(expected), result.stderr
    assert output == expected
    assert git(remote, "show", f"main:{path}") == content
    if expected == "pushed=true":
        assert len(runs) == 4
        assert runs[0]["head_sha"] != runs[2]["head_sha"]
        assert {r["head_sha"] for r in runs[2:]} == {git(remote, "rev-parse", "main")}
        assert git(remote, "show", "main:config") == "proposed"
    else:
        assert len(runs) == 2
