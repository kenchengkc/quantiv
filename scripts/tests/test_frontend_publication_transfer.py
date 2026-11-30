"""Run the publication entry point against an isolated, file-backed R2 stand-in."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def publication(tmp_path):
    (tmp_path / "scripts").symlink_to(ROOT / "scripts", target_is_directory=True)
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "align_forecast_context.py").symlink_to(ROOT / "tools/align_forecast_context.py")
    # Contract fixtures are exercised in the contract suite. Here the marker
    # lets us assert the gate still runs even when the content hasn't changed.
    (tools / "validate_public_contracts.py").write_text(
        'from pathlib import Path\nPath("validated").touch()\n'
    )
    public = tmp_path / "public"
    public.mkdir()
    (public / "weekly.json").write_text('{"week":1}')
    remote = tmp_path / "r2" / "frontend"
    pin = tmp_path / "pin.json"
    writes = tmp_path / "writes"
    rclone = tmp_path / "rclone"
    rclone.write_text("""#!/usr/bin/env python3
import os
from pathlib import Path
import shutil
import sys

cmd, src, dst, *flags = sys.argv[1:]
assert cmd == "copyto"
def resolve(name):
    if name.startswith("test:"):
        return Path("r2") / name.removeprefix("test:").lstrip("/")
    return Path(name)
if src.startswith("test:") and os.getenv("DENY_READ") == "1":
    sys.exit(5)
source, target = resolve(src), resolve(dst)
if not source.is_file():
    # Object stores can treat an absent key as an empty directory prefix.
    if src.startswith("test:") and os.getenv("EMPTY_PREFIX") == "1":
        sys.exit(0)
    sys.exit(4)
if dst.startswith("test:"):
    with open("writes", "a") as log:
        print(dst, file=log)
    # A same-size discovery pointer with indistinguishable storage timestamps
    # may be skipped by a metadata-based transfer.
    if os.getenv("METADATA_TIE") == "1" and target.exists() and "--ignore-times" not in flags:
        sys.exit(0)
    if "--immutable" in flags and target.exists() and source.read_bytes() != target.read_bytes():
        sys.exit(9)
target.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(source, target)
if dst.startswith("test:") and dst.endswith(os.getenv("CORRUPT_UPLOAD", "unused")):
    target.write_bytes(b"bad transfer")
""")
    rclone.chmod(0o755)

    def run(revision, *, candidate=False, success=True, deny_read=False, metadata_tie=False, corrupt_upload="unused", empty_prefix=False):
        writes.write_text("")
        (tmp_path / "validated").unlink(missing_ok=True)
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/r2_push_frontend.sh"), *(["--candidate-only"] if candidate else [])],
            cwd=tmp_path,
            env={
                **os.environ,
                "PATH": f"{tmp_path}:{os.environ['PATH']}",
                "PUBLIC_DIR": str(public),
                "FRONTEND_RELEASE_DIR": str(tmp_path / "stage"),
                "FRONTEND_DEPLOYMENT_POINTER": str(pin),
                "FRONTEND_SOURCE_REVISION": revision,
                "PYTHON_BIN": sys.executable,
                "R2_REMOTE": "test:",
                "DENY_READ": str(int(deny_read)),
                "EMPTY_PREFIX": str(int(empty_prefix)),
                "METADATA_TIE": str(int(metadata_tie)),
                "CORRUPT_UPLOAD": corrupt_upload,
            },
            text=True,
            capture_output=True,
        )
        assert (result.returncode == 0) == success, result.stdout + result.stderr
        assert (tmp_path / "validated").is_file()
        return writes.read_text().splitlines()

    return run, public, remote, pin


def test_publication_skips_only_identical_verified_content(publication, tmp_path):
    run, public, remote, pin = publication
    first_writes = run("first")
    assert first_writes[-1].endswith("/current.json")
    original_pin = pin.read_bytes()
    original_remote_pointer = (remote / "current.json").read_bytes()

    assert run("docs-only") == []
    assert pin.read_bytes() == original_pin
    assert (remote / "current.json").read_bytes() == original_remote_pointer
    assert (tmp_path / "stage/current.json").read_bytes() == original_remote_pointer
    attempt = json.loads((tmp_path / "stage/attempt.json").read_text())
    assert attempt["source_revision"] == "docs-only"
    assert attempt["outcome"] == "unchanged"

    (public / "weekly.json").write_text('{"week":2}')
    assert run("changed")[-1].endswith("/current.json")
    assert json.loads(pin.read_text())["source_revision"] == "changed"
    assert json.loads(pin.read_text())["release_id"] != json.loads(original_pin)["release_id"]
    assert json.loads((tmp_path / "stage/attempt.json").read_text())["outcome"] == "published"


@pytest.mark.parametrize("damage", ["missing pointer", "stale pointer", "stale provenance", "invalid promotion time", "missing archive", "missing manifest"])
def test_publication_repairs_remote_state_and_preserves_provenance(publication, tmp_path, damage):
    run, _, remote, pin = publication
    run("original")
    original_pin = pin.read_bytes()
    pointer = remote / "current.json"
    original_pointer = json.loads(pointer.read_text())
    if damage == "missing pointer":
        pointer.unlink()
    elif damage == "stale pointer":
        pointer.write_text(json.dumps({**original_pointer, "release_id": "0" * 64}))
    elif damage == "invalid promotion time":
        pointer.write_text(json.dumps({**original_pointer, "promoted_at": "invalid"}))
    elif damage == "stale provenance":
        pointer.write_text(json.dumps({**original_pointer, "source_revision": "outdated"}))
    else:
        member = "archive" if damage == "missing archive" else "manifest"
        (remote / json.loads(original_pin)[member]["path"]).unlink()

    assert run("retry", metadata_tie=damage == "stale pointer")
    assert pin.read_bytes() == original_pin
    repaired = json.loads(pointer.read_text())
    assert repaired["source_revision"] == "original"
    assert repaired["release_id"] == original_pointer["release_id"]
    assert json.loads((tmp_path / "stage/attempt.json").read_text())["outcome"] == "repaired"
    assert run("retry-again") == []


@pytest.mark.parametrize("failure", ["archive collision", "manifest collision", "unreadable remote"])
def test_publication_fails_closed_on_unverifiable_state(publication, tmp_path, failure):
    run, _, remote, pin = publication
    run("original")
    original_pin = pin.read_bytes()
    original_pointer = (remote / "current.json").read_bytes()
    if failure != "unreadable remote":
        member = failure.split()[0]
        (remote / json.loads(original_pin)[member]["path"]).write_bytes(b"corrupt")
    assert run("retry", success=False, deny_read=failure == "unreadable remote") == []
    assert pin.read_bytes() == original_pin
    assert (remote / "current.json").read_bytes() == original_pointer
    attempt = json.loads((tmp_path / "stage/attempt.json").read_text())
    assert attempt["outcome"] == "failed"
    assert attempt["source_revision"] == "retry"


@pytest.mark.parametrize("corrupt_upload", [".tar.gz", "/current.json"])
def test_failed_readback_keeps_previous_deployment_pin(publication, tmp_path, corrupt_upload):
    run, public, _, pin = publication
    run("original")
    original_pin = pin.read_bytes()
    (public / "weekly.json").write_text('{"week":3}')
    writes = run("new", success=False, corrupt_upload=corrupt_upload)
    if corrupt_upload == ".tar.gz":
        assert not any(path.endswith("/current.json") for path in writes)
    assert pin.read_bytes() == original_pin
    assert json.loads((tmp_path / "stage/attempt.json").read_text())["outcome"] == "failed"

@pytest.mark.parametrize("old_pin", ["missing", "previous release"])
def test_fresh_retry_pins_an_already_promoted_release_without_remote_writes(publication, tmp_path, old_pin):
    run, public, remote, pin = publication
    run("old")
    previous_pin = pin.read_bytes()
    (public / "weekly.json").write_text('{"week":2}')
    run("first-promotion")
    published = pin.read_bytes()
    discovery = (remote / "current.json").read_bytes()
    # R2 promotion completed, then the workflow failed to commit/push the Git pin.
    if old_pin == "missing":
        pin.unlink()
    else:
        pin.write_bytes(previous_pin)
    shutil.rmtree(tmp_path / "stage")

    assert run("retry-checkout") == []
    assert pin.read_bytes() == published
    assert (remote / "current.json").read_bytes() == discovery
    assert (tmp_path / "stage/current.json").read_bytes() == discovery
    assert json.loads((tmp_path / "stage/attempt.json").read_text())["source_revision"] == "retry-checkout"


@pytest.mark.parametrize("corrupt_archive", [False, True])
def test_rollback_checks_historical_objects_before_repromoting(publication, tmp_path, corrupt_archive):
    run, public, remote, pin = publication
    run("original")
    first = json.loads(pin.read_text())
    (public / "weekly.json").write_text('{"week":2}')
    run("newer")
    newer_pin = pin.read_bytes()
    newer_pointer = (remote / "current.json").read_bytes()
    # Restore the old corpus with a fresh runner. Its immutable objects already exist.
    (public / "weekly.json").write_text('{"week":1}')
    shutil.rmtree(tmp_path / "stage")
    if corrupt_archive:
        (remote / first["archive"]["path"]).write_bytes(b"corrupt")
        assert run("rollback", success=False) == []
        assert pin.read_bytes() == newer_pin
        assert (remote / "current.json").read_bytes() == newer_pointer
    else:
        assert run("rollback") == ["test:/frontend/current.json"]
        assert json.loads(pin.read_text())["release_id"] == first["release_id"]
        assert json.loads((remote / "current.json").read_text())["source_revision"] == "rollback"

def test_absent_s3_keys_may_return_success_without_downloading_a_file(publication):
    run, _, remote, pin = publication
    assert run("first-release", empty_prefix=True)[-1].endswith("/current.json")
    assert json.loads(pin.read_text())["release_id"] == json.loads((remote / "current.json").read_text())["release_id"]


def test_candidate_handoff_never_advances_discovery(publication):
    run, public, remote, pin = publication
    run("deployed")
    previous_pointer = (remote / "current.json").read_bytes()
    deployed_pin = pin.read_bytes()
    (public / "weekly.json").write_text('{"week":2}')

    writes = run("producer", candidate=True)
    proposed = json.loads(pin.read_text())
    assert proposed["source_revision"] == "producer"
    assert writes == [f"test:/frontend/{proposed[name]['path']}" for name in ("archive", "manifest")]
    assert (remote / "current.json").read_bytes() == previous_pointer

    pin.write_bytes(deployed_pin)
    assert run("producer", candidate=True) == []
    assert json.loads(pin.read_text()) == proposed
    assert (remote / "current.json").read_bytes() == previous_pointer

    pin.write_bytes(deployed_pin)
    (remote / proposed["archive"]["path"]).write_bytes(b"bad archive")
    run("retry", candidate=True, success=False)
    assert pin.read_bytes() == deployed_pin
    assert (remote / "current.json").read_bytes() == previous_pointer


@pytest.mark.parametrize("damage", [None, "missing archive", "modified manifest", "wrong pin"])
def test_promote_only_uses_verified_remote_objects(publication, tmp_path, damage):
    run, public, remote, pin = publication
    run("original")
    original_discovery = (remote / "current.json").read_bytes()
    (public / "weekly.json").write_text('{"week":2}')
    run("next", candidate=True)
    candidate = json.loads(pin.read_bytes())
    if damage == "missing archive":
        (remote / candidate["archive"]["path"]).unlink()
    elif damage == "modified manifest":
        with (remote / candidate["manifest"]["path"]).open("a") as manifest:
            manifest.write(" ")
    elif damage == "wrong pin":
        pin.write_text(json.dumps({**candidate, "total_bytes": 0}))

    def promote():
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts/frontend_release.py"), "promote",
             "--remote", "test:/frontend", "--deployment-pointer", str(pin)],
            cwd=tmp_path, env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
            capture_output=True, text=True,
        )

    (tmp_path / "writes").write_text("")
    result = promote()
    if damage is not None:
        assert result.returncode != 0
        assert (remote / "current.json").read_bytes() == original_discovery
        assert not (tmp_path / "writes").read_text()
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "promoted"
        assert json.loads((remote / "current.json").read_text())["release_id"] == candidate["release_id"]
        assert promote().stdout.strip() == "unchanged"
        assert (tmp_path / "writes").read_text().splitlines() == ["test:/frontend/current.json"]
