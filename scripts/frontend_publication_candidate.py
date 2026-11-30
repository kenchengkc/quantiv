"""Validate one trusted producer attempt and push its proposed files to a review branch."""

import argparse
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import zipfile
from pathlib import Path

PRODUCERS = {
    ".github/workflows/data-refresh.yml",
    ".github/workflows/event-forecast-freeze.yml",
    ".github/workflows/historical-model-admission.yml",
    ".github/workflows/refresh-ticker-names.yml",
}
STAGE_STEP = "Stage verified frontend publication for review"
PIN = "apps/frontend/frontend-release.json"
BASE = "base-revision.txt"
PATHS = {PIN, "config/ticker_renames.json", "config/delisted_tickers.json", "apps/frontend/lib/popular.ts"}


def command(*args):
    return subprocess.check_output(args)


def api(path):
    return json.loads(command("gh", "api", path))


def verify_run(run, repository, requested_id, expected_attempt):
    if (run["id"] != requested_id or run["repository"]["full_name"] != repository
            or (run.get("head_repository") or {}).get("full_name") != repository
            or run["path"] not in PRODUCERS or run["head_branch"] != "main"
            or run["event"] not in {"schedule", "workflow_dispatch"}
            or run["status"] != "completed" or run["conclusion"] != "success"
            or not re.fullmatch("[0-9a-f]{40}", run["head_sha"])
            or run["run_attempt"] < 1
            or (expected_attempt is not None and run["run_attempt"] != expected_attempt)):
        raise ValueError("Expected a successful, current attempt of an approved main-branch producer")


def unpack(archive, digest):
    if digest != "sha256:" + hashlib.sha256(archive).hexdigest():
        raise ValueError("Candidate ZIP disagrees with its GitHub artifact digest")
    files = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as candidate:
        for entry in candidate.infolist():
            name = entry.filename
            if entry.is_dir() and any(path.startswith(name) for path in PATHS):
                continue
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if (name not in PATHS | {BASE} or name in files or mode not in (0, stat.S_IFREG)
                    or entry.file_size > 2_000_000):
                raise ValueError(f"Unexpected candidate file: {name!r}")
            files[name] = candidate.read(entry)
    if BASE not in files or PIN not in files:
        raise ValueError("Candidate requires a base revision and deployment pointer")
    base = files.pop(BASE).decode("ascii").strip()
    if not re.fullmatch("[0-9a-f]{40}", base):
        raise ValueError("Invalid candidate base revision")
    return base, files


def ancestor(older, newer):
    subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], check=True)


def prepare_branch(branch, producer_sha, base, files):
    """Start at current main, allow unrelated main advances, and reject stale inputs."""
    main = command("git", "rev-parse", "HEAD").decode().strip()
    ancestor(producer_sha, base)
    ancestor(base, main)
    pointer = json.loads(files[PIN])
    if not re.fullmatch("[0-9a-f]{64}", pointer["release_id"]):
        raise ValueError("Invalid frontend release ID")
    if files[PIN] != command("git", "show", f"{base}:{PIN}") and pointer.get("source_revision") != base:
        raise ValueError("Changed deployment pointer belongs to a different source revision")
    changed = False
    for path, content in files.items():
        if content != command("git", "show", f"{main}:{path}"):
            if command("git", "diff", base, main, "--", path):
                raise ValueError(f"Candidate is stale: {path} changed on main after the producer checkout")
            changed = True
    if not changed:
        return None

    ref = f"refs/heads/{branch}"
    existing = command("git", "ls-remote", "origin", ref).decode().split()
    parent = main
    if existing:
        # Reconstruct the expected tree on the original trusted parent. A retry
        # can reuse a branch only if its entire tree still matches that proposal.
        command("git", "fetch", "--no-tags", "origin", ref)
        parents = command("git", "rev-list", "--parents", "-n1", "FETCH_HEAD").decode().split()
        if len(parents) != 2 or parents[0] != existing[0]:
            raise ValueError("Unexpected existing publication branch")
        ancestor(base, parents[1])
        ancestor(parents[1], main)
        parent = parents[1]
    command("git", "checkout", "--detach", parent)

    for path, content in files.items():
        Path(path).write_bytes(content)
    command("git", "add", "--", *files)
    if existing:
        if command("git", "write-tree").strip() != command("git", "rev-parse", "FETCH_HEAD^{tree}").strip():
            raise ValueError("Existing publication branch differs from the candidate")
        return existing[0]
    command("git", "-c", "user.name=Quantiv publication bot", "-c", "user.email=action@github.com",
            "commit", "-m", f"Publish frontend release {pointer['release_id'][:12]}")
    command("git", "push", "origin", f"HEAD:{ref}")
    return command("git", "rev-parse", "HEAD").decode().strip()


def prepare(run_id, attempt):
    repository = os.environ["GITHUB_REPOSITORY"]
    endpoint = f"repos/{repository}/actions/runs/{run_id}"
    run = api(endpoint)
    verify_run(run, repository, run_id, attempt)
    attempt = run["run_attempt"]
    branch = f"automation/frontend-publication-{run_id}-{attempt}"
    output = Path(os.environ["GITHUB_OUTPUT"])
    merged = json.loads(command("gh", "pr", "list", "--head", branch, "--base", "main",
                                "--state", "merged", "--json", "isCrossRepository"))
    if any(not pr["isCrossRepository"] for pr in merged):
        with output.open("a") as handle:
            print(f"branch={branch}", file=handle)
        return

    name = f"frontend-publication-candidate-{attempt}"
    artifacts = api(f"{endpoint}/artifacts?name={name}")["artifacts"]
    if not artifacts:
        jobs = api(f"{endpoint}/attempts/{attempt}/jobs?per_page=100")
        if not jobs["jobs"] or len(jobs["jobs"]) != jobs["total_count"] or any(
            step["name"] == STAGE_STEP and step["conclusion"] != "skipped"
            for job in jobs["jobs"] for step in job.get("steps", [])
        ):
            raise ValueError("Producer staged a candidate but its artifact is missing")
        print("Producer did not stage a publication candidate.")
        return
    if len(artifacts) != 1 or artifacts[0]["name"] != name or artifacts[0]["expired"]:
        raise ValueError("Expected exactly one unexpired artifact for this attempt")
    artifact = artifacts[0]
    archive = command("gh", "api", f"repos/{repository}/actions/artifacts/{int(artifact['id'])}/zip")
    base, files = unpack(archive, artifact["digest"])
    head = prepare_branch(branch, run["head_sha"], base, files)
    with output.open("a") as handle:
        print(f"branch={branch}", f"head={head or ''}", sep="\n", file=handle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--attempt", type=int)
    args = parser.parse_args()
    prepare(args.run_id, args.attempt)
