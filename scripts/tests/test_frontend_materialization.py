from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts.frontend_release import PUBLIC_MANIFEST, build_release, write_deployment_pointer


REPO_ROOT = Path(__file__).resolve().parents[2]
MATERIALIZER = REPO_ROOT / "scripts" / "materialize_frontend_release.sh"
FRONTEND_WORKSPACE = REPO_ROOT / "apps" / "frontend"


def _write(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)


def _file_identity(path: Path) -> dict:
    return {"bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


@dataclass
class Publication:
    public: Path
    pin: Path
    manifest: Path
    archive: Path
    env: dict[str, str]

    def run(self, **overrides: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(MATERIALIZER)],
            cwd=FRONTEND_WORKSPACE,  # npm workspace lifecycle cwd
            env={**self.env, **overrides},
            text=True, capture_output=True,
        )


@pytest.fixture
def publication(tmp_path: Path) -> Publication:
    public = tmp_path / "public"
    source = tmp_path / "source"
    objects = tmp_path / "r2" / "frontend"
    pin = tmp_path / "frontend-release.json"
    _write(source / "weekly.json", b'{"fresh":true}\n')
    _write(source / "symbols/AAPL.json", b'{"ticker":"AAPL"}\n')
    archive, manifest, _, _ = build_release(source, objects)
    write_deployment_pointer(objects, pin, source_revision="fixture-revision")
    _write(public / "brand/logo.webp", b"keep-brand")

    rclone = tmp_path / "rclone"
    rclone.write_text(
        '#!/bin/sh\nset -eu\n'
        'test "$1" = copyto\n'
        'echo "$2" >> "$FAKE_R2_LOG"\n'
        'cp "$FAKE_R2_ROOT/${2#fake:}" "$3"\n'
    )
    rclone.chmod(0o755)
    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith(("FRONTEND_RELEASE_", "R2_", "VERCEL_", "RCLONE_"))
        and key not in {"VERCEL", "ENVIRONMENT", "NODE_ENV"}
    }
    env.update({
        "PUBLIC_DIR": str(public), "PYTHON_BIN": sys.executable,
        "FRONTEND_DEPLOYMENT_POINTER": str(pin), "FRONTEND_R2_REMOTE": "fake:frontend",
        "RCLONE_BIN": str(rclone), "FAKE_R2_ROOT": str(objects.parent),
        "FAKE_R2_LOG": str(tmp_path / "requests"),
    })
    return Publication(public, pin, manifest, archive, env)


def _install_old_publication(public: Path) -> None:
    _write(public / "weekly.json", b'{"stale":true}\n')
    _write(public / "symbols/STALE.json", b"{}\n")
    _write(public / PUBLIC_MANIFEST, b"old attestation")


@pytest.mark.parametrize("existing_publication", [False, True])
def test_production_restores_only_pinned_objects_and_attests_last(
    publication: Publication, existing_publication: bool,
) -> None:
    p = publication
    if existing_publication:
        _install_old_publication(p.public)
    result = p.run(VERCEL_ENV="production")

    assert result.returncode == 0, result.stderr
    pin = json.loads(p.pin.read_text())
    assert pin["release_id"] in result.stdout
    assert Path(p.env["FAKE_R2_LOG"]).read_text().splitlines() == [
        f"fake:frontend/{pin['manifest']['path']}", f"fake:frontend/{pin['archive']['path']}",
    ]
    assert (p.public / "brand/logo.webp").read_bytes() == b"keep-brand"
    assert (p.public / "weekly.json").read_bytes() == b'{"fresh":true}\n'
    assert (p.public / "symbols/AAPL.json").is_file()
    assert not (p.public / "symbols/STALE.json").exists()
    assert (p.public / PUBLIC_MANIFEST).read_bytes() == p.manifest.read_bytes()


@pytest.mark.parametrize("prerequisite", ["pointer", "credentials", "python"])
@pytest.mark.parametrize(
    "env,allowed",
    [
        ({}, False), ({"CI": "true"}, False),
        ({"FRONTEND_RELEASE_ALLOW_LOCAL_FALLBACK": "1"}, True),
        ({"CI": "true", "FRONTEND_RELEASE_ALLOW_LOCAL_FALLBACK": "1"}, True),
        *[({"FRONTEND_RELEASE_ALLOW_LOCAL_FALLBACK": "1", key: value}, False)
          for key, value in (
              ("VERCEL_ENV", "production"), ("VERCEL_TARGET_ENV", "production"), ("VERCEL", "1"),
              ("NODE_ENV", "production"), ("ENVIRONMENT", "production"), ("FRONTEND_RELEASE_REQUIRED", "1"),
          )],
    ],
)
def test_missing_prerequisite_requires_explicit_offline_fixture(
    publication: Publication, prerequisite: str, env: dict[str, str], allowed: bool,
) -> None:
    p = publication
    _install_old_publication(p.public)
    if prerequisite == "pointer":
        p.pin.unlink()
    elif prerequisite == "python":
        p.env["PYTHON_BIN"] = "/missing/python"
    else:
        p.env.pop("RCLONE_BIN")
    result = p.run(**env)
    assert (result.returncode == 0) == allowed, result.stderr
    assert ("Using unverified local" in result.stderr) == allowed
    assert not (p.public / PUBLIC_MANIFEST).exists()
    assert (p.public / "weekly.json").read_bytes() == b'{"stale":true}\n'


def test_offline_opt_in_requires_a_local_publication(publication: Publication) -> None:
    result = publication.run(RCLONE_BIN="", FRONTEND_RELEASE_ALLOW_LOCAL_FALLBACK="1")
    assert result.returncode != 0
    assert "R2 read credentials" in result.stderr


@pytest.mark.parametrize("field,value,diagnostic", [
    ("schema", "unknown", "unsupported frontend deployment pointer schema"),
    ("release_id", "wrong", "invalid frontend release_id"),
    ("manifest.path", "manifests/other.json", "manifest path does not match release_id"),
    ("archive.path", "releases/other.tar.gz", "archive path does not match release_id"),
    ("manifest.bytes", False, "invalid manifest byte count"),
    ("archive.bytes", 0, "invalid archive byte count"),
    ("manifest.sha256", "wrong", "invalid manifest SHA-256"),
    ("archive.sha256", "wrong", "invalid archive SHA-256"),
])
def test_invalid_deployment_pointer_fails_before_remote_read(
    publication: Publication, field: str, value: object, diagnostic: str,
) -> None:
    p = publication
    _install_old_publication(p.public)
    pin = json.loads(p.pin.read_text())
    if "." in field:
        label, key = field.split(".")
        pin[label][key] = value
    else:
        pin[field] = value
    p.pin.write_text(json.dumps(pin))
    result = p.run(VERCEL_ENV="production")
    assert result.returncode != 0
    assert diagnostic in result.stderr
    assert not Path(p.env["FAKE_R2_LOG"]).exists()
    assert not (p.public / PUBLIC_MANIFEST).exists()


@pytest.mark.parametrize("object_name", ["manifest", "archive"])
@pytest.mark.parametrize("failure", ["missing", "length", "digest"])
def test_production_requires_both_exact_remote_objects(
    publication: Publication, object_name: str, failure: str,
) -> None:
    p = publication
    _install_old_publication(p.public)
    obj = getattr(p, object_name)
    data = obj.read_bytes()
    if failure == "missing":
        obj.unlink()
    elif failure == "length":
        obj.write_bytes(data + b"x")
    else:
        obj.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    result = p.run(VERCEL_ENV="production", FRONTEND_RELEASE_ALLOW_LOCAL_FALLBACK="1")
    assert result.returncode != 0
    diagnostic = {"missing": obj.name, "length": "byte count mismatch", "digest": "SHA-256 mismatch"}
    assert diagnostic[failure] in result.stderr
    assert not (p.public / PUBLIC_MANIFEST).exists()
    assert (p.public / "weekly.json").read_bytes() == b'{"stale":true}\n'


@pytest.mark.parametrize("failure,diagnostic", [
    ("schema", "manifest schema is unsupported"),
    ("inventory_identity", "pointer/manifest identity mismatch"),
    ("other_release", "pointer/manifest identity mismatch"),
    ("archive_path", "manifest archive path does not match release_id"),
    ("member", "frontend archive SHA-256 mismatch: weekly.json"),
])
def test_even_digest_pinned_objects_must_identify_and_contain_the_expected_release(
    publication: Publication, tmp_path: Path, failure: str, diagnostic: str,
) -> None:
    p = publication
    _install_old_publication(p.public)
    pin = json.loads(p.pin.read_bytes())
    manifest = json.loads(p.manifest.read_bytes())
    if failure == "schema":
        manifest["schema"] = "unknown"
    elif failure == "inventory_identity":
        manifest["files"][0]["sha256"] = "0" * 64
    elif failure == "other_release":
        manifest["release_id"] = "0" * 64
    elif failure == "archive_path":
        manifest["archive"]["path"] = "releases/other.tar.gz"
    else:
        source = tmp_path / "source"
        (source / "weekly.json").write_bytes(b'{"fresh":null}\n')
        other_archive, _, _, _ = build_release(source, tmp_path / "other")
        shutil.copyfile(other_archive, p.archive)
        pin["archive"].update(_file_identity(p.archive))
        manifest["archive"].update(_file_identity(p.archive))
    p.manifest.write_text(json.dumps(manifest))
    pin["manifest"].update(_file_identity(p.manifest))
    p.pin.write_text(json.dumps(pin))
    result = p.run(VERCEL_ENV="production")
    assert result.returncode != 0
    assert diagnostic in result.stderr
    assert not (p.public / PUBLIC_MANIFEST).exists()
    assert (p.public / "weekly.json").read_bytes() == b'{"stale":true}\n'


def test_ci_can_verify_only_the_cached_immutable_objects(publication: Publication, tmp_path: Path) -> None:
    p = publication
    saved = tmp_path / "saved"
    result = p.run(FRONTEND_RELEASE_REQUIRED="1", FRONTEND_RELEASE_SAVE_OBJECTS_DIR=str(saved))
    assert result.returncode == 0, result.stderr
    pin = json.loads(p.pin.read_bytes())
    assert {f.relative_to(saved).as_posix() for f in saved.rglob("*") if f.is_file()} == {
        pin["manifest"]["path"], pin["archive"]["path"]
    }
    shutil.rmtree(p.public)
    p.env.update(RCLONE_BIN="", FRONTEND_RELEASE_OBJECTS_DIR=str(saved))
    result = p.run()
    assert result.returncode == 0, result.stderr
    assert (p.public / PUBLIC_MANIFEST).read_bytes() == p.manifest.read_bytes()

    result = p.run(VERCEL_ENV="production", FRONTEND_RELEASE_ALLOW_LOCAL_FALLBACK="1")
    assert result.returncode != 0
    assert "R2 read credentials" in result.stderr
    assert not (p.public / PUBLIC_MANIFEST).exists()

    (saved / pin["archive"]["path"]).write_bytes(b"damaged")
    result = p.run(FRONTEND_RELEASE_ALLOW_LOCAL_FALLBACK="1")
    assert result.returncode != 0
    assert "archive byte count mismatch" in result.stderr
    assert not (p.public / PUBLIC_MANIFEST).exists()


@pytest.mark.parametrize("pinned_history", [False, True])
def test_npm_lifecycle_preserves_pinned_bytes_and_supports_legacy_preview(
    publication: Publication, tmp_path: Path, pinned_history: bool,
) -> None:
    p = publication
    # Run the real hooks in a clean miniature checkout, using their default
    # public/pointer paths. A pinned preview must survive byte for byte.
    pinned_preview = b'{"schema":"quantiv.historical-event-universe.preview.v1","events":[]}\n'
    if pinned_history:
        _write(tmp_path / "source" / "research-history.json", pinned_preview)
        objects = tmp_path / "r2" / "frontend"
        _, p.manifest, _, _ = build_release(tmp_path / "source", objects)
        write_deployment_pointer(objects, p.pin)
    frontend = tmp_path / "checkout" / "apps" / "frontend"
    scripts = tmp_path / "checkout" / "scripts"
    frontend.mkdir(parents=True)
    scripts.mkdir()
    shutil.copyfile(FRONTEND_WORKSPACE / "package.json", frontend / "package.json")
    shutil.copyfile(p.pin, frontend / "frontend-release.json")
    shutil.copyfile(MATERIALIZER, scripts / MATERIALIZER.name)
    shutil.copyfile(MATERIALIZER.with_name("frontend_release.py"), scripts / "frontend_release.py")
    shutil.copytree(FRONTEND_WORKSPACE / "scripts", frontend / "scripts")
    env = {k: v for k, v in p.env.items() if k not in {"PUBLIC_DIR", "FRONTEND_DEPLOYMENT_POINTER"}}
    for hook in ("predev", "prebuild"):
        result = subprocess.run(
            ["npm", "run", hook], cwd=frontend, env=env, text=True, capture_output=True,
        )
        assert result.returncode == 0, result.stderr
        public = frontend / "public"
        for member in json.loads(p.manifest.read_bytes())["files"]:
            assert _file_identity(public / member["path"])["sha256"] == member["sha256"]
        assert (public / PUBLIC_MANIFEST).read_bytes() == p.manifest.read_bytes()
        history = (public / "research-history.json").read_bytes()
        if pinned_history:
            assert history == pinned_preview
        else:
            preview = json.loads(history)
            assert preview["schema"] == "quantiv.historical-event-universe.preview.v1"
            assert preview["source"]["symbol_payloads"] == 1



@pytest.mark.parametrize("field", ["file_count", "total_bytes"])
def test_mismatched_git_inventory_totals_cannot_attest(publication, field):
    p = publication
    pin = json.loads(p.pin.read_bytes())
    pin[field] += 1
    p.pin.write_text(json.dumps(pin))
    _install_old_publication(p.public)
    result = p.run(VERCEL_ENV="production")
    assert result.returncode != 0
    assert "inventory totals" in result.stderr
    assert not (p.public / PUBLIC_MANIFEST).exists()
