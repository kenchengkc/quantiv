"""Check the exact proposed Git commit before fast-forwarding main to it."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4


MAIN = "refs/heads/main"
CHECKS = ("ci.yml", "security.yml")


def git(*args, **options):
    return subprocess.check_output(["git", *args], **options).decode().strip()


def fetch_main():
    git("fetch", "--no-tags", "origin", MAIN)
    return git("rev-parse", "FETCH_HEAD")


def read_run(api, run_id, *, first_poll):
    # A dispatch can return an ID before GitHub serves the corresponding run.
    delays = iter((1, 2, 4, 8, 16, 30) if first_poll else ())
    while True:
        response = subprocess.run(["gh", "api", f"{api}/runs/{run_id}"], capture_output=True, text=True)
        if response.returncode == 0:
            return json.loads(response.stdout)
        delay = next(delays, None)
        if delay is None or "(HTTP 404)" not in response.stderr:
            raise RuntimeError(f"Could not read run {run_id}: {response.stderr.strip()}")
        print(f"Dispatched run {run_id} is not visible yet. Retrying in {delay}s.", flush=True)
        time.sleep(delay)


def verify_commit(branch, commit):
    api = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions"
    pending = {}
    failures = []
    for workflow in CHECKS:
        response = subprocess.check_output([
            "gh", "api", "--method", "POST", "-H", "X-GitHub-Api-Version: 2026-03-10",
            f"{api}/workflows/{workflow}/dispatches", "-f", f"ref={branch}",
        ])
        run_id = json.loads(response)["workflow_run_id"]
        if type(run_id) is not int or run_id < 1 or run_id in pending:
            raise ValueError(f"Invalid workflow run ID for {workflow}")
        pending[run_id] = workflow
        print(f"Dispatched {workflow} run {run_id} for {commit}", flush=True)

    first_poll = True
    while pending:
        for run_id, workflow in list(pending.items()):
            run = read_run(api, run_id, first_poll=first_poll)
            if (run["id"] != run_id or run["head_sha"] != commit or run["head_branch"] != branch
                    or run["event"] != "workflow_dispatch" or run["path"].split("@")[0] != f".github/workflows/{workflow}"):
                raise ValueError(f"Run {run_id} disagrees with the requested {workflow} revision")
            if run["status"] == "completed":
                if run["conclusion"] != "success":
                    failures.append(f"{workflow} run {run_id} ended with {run['conclusion']}")
                del pending[run_id]
        first_poll = False
        if pending:
            time.sleep(30)
    if failures:
        raise RuntimeError(", ".join(failures))


def proposed_tree(base, parent, staged, guard):
    subprocess.run(["git", "merge-base", "--is-ancestor", base, parent], check=True)
    if guard:
        for reference in (base, staged):
            result = subprocess.run(["git", "--literal-pathspecs", "diff", "--quiet", reference, parent, "--", guard])
            if result.returncode == 0:
                break
            if result.returncode != 1:
                result.check_returncode()
        else:
            raise ValueError(f"Concurrent change to guarded path {guard}")
    # Merge whole Git entries against the original input. Two different edits
    # to the same file leave unresolved stages, and write-tree refuses them.
    with tempfile.TemporaryDirectory() as temporary:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(temporary) / "index")}
        git("read-tree", "-i", "-m", "--aggressive", base, parent, staged, env=env)
        return git("write-tree", env=env)


def push_checked_main(message, guard=""):
    if os.environ["GITHUB_REF"] != MAIN:
        raise ValueError("Checked pushes require the main workflow ref")
    base = git("rev-parse", "HEAD")
    staged = git("write-tree")
    if staged == git("rev-parse", f"{base}^{{tree}}"):
        return False

    parent = fetch_main()
    for _ in range(3):
        tree = proposed_tree(base, parent, staged, guard)
        if tree == git("rev-parse", f"{parent}^{{tree}}"):
            return False
        candidate = git("-c", "user.name=Quantiv publication bot", "-c", "user.email=action@github.com",
                        "commit-tree", tree, "-p", parent, "-m", message)
        branch = (f"automation/verify-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
                  f"-{parent[:12]}-{uuid4().hex[:12]}")
        ref = f"refs/heads/{branch}"
        git("push", f"--force-with-lease={ref}:", "origin", f"{candidate}:{ref}")
        try:
            verify_commit(branch, candidate)
            for _ in range(3):
                # A normal push refuses a competing main update after verification.
                push = subprocess.run(["git", "push", "origin", f"{candidate}:{MAIN}"])
                if push.returncode == 0:
                    return True
                latest = fetch_main()
                if subprocess.run(["git", "merge-base", "--is-ancestor", candidate, latest]).returncode == 0:
                    return True  # The server accepted the push before the connection failed.
                if latest != parent:
                    parent = latest
                    break
            else:
                push.check_returncode()
        finally:
            # The lease also protects a ref that another writer has moved.
            cleanup = subprocess.run(["git", "push", f"--force-with-lease={ref}:{candidate}", "origin", f":{ref}"])
            if cleanup.returncode:
                print(f"::warning::Could not remove validation ref {branch}", flush=True)
    raise RuntimeError("Main kept advancing during validation; retry with fresh inputs")


if __name__ == "__main__":
    pushed = push_checked_main(os.environ["COMMIT_MESSAGE"], os.getenv("GUARD_PATH", ""))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        print(f"pushed={str(pushed).lower()}", file=output)
