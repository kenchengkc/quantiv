#!/usr/bin/env python3
"""Build, verify, publish, pin, and materialize immutable frontend releases.

The release contains generated browser-safe files beneath ``apps/frontend/public``
except ``brand/``, which is source-controlled static design material. A logical
release ID is the SHA-256 of the sorted file inventory, not a timestamp. The
archive is deterministic, immutable, and safe to reproduce from any checkout.

``current.json`` is the mutable R2 discovery pointer. The source-controlled
``apps/frontend/frontend-release.json`` is a separate deployment pointer: it
pins an exact immutable manifest/archive pair (including SHA-256 digests) so a
Git revision cannot silently resolve to different frontend bytes later.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import filecmp
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PUBLIC_DIR = REPO_ROOT / "apps" / "frontend" / "public"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "data" / "frontend_publication"
DEFAULT_DEPLOYMENT_POINTER = REPO_ROOT / "apps" / "frontend" / "frontend-release.json"
RELEASE_SCHEMA = "quantiv.frontend-release.v1"
POINTER_SCHEMA = "quantiv.current-frontend-release.v1"
DEPLOYMENT_POINTER_SCHEMA = "quantiv.frontend-deployment.v1"
SOURCE_CONTROLLED_PREFIXES = ("brand/",)
PUBLIC_MANIFEST = "frontend-release-manifest.json"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_id(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def _is_generated(relative: str) -> bool:
    # The deployment attestation describes the inventory; including it in that
    # inventory would recursively change release identity on every rebuild.
    return relative != PUBLIC_MANIFEST and not any(
        relative == prefix.rstrip("/") or relative.startswith(prefix)
        for prefix in SOURCE_CONTROLLED_PREFIXES
    )


def _inventory(public_dir: Path) -> list[dict[str, Any]]:
    if not public_dir.is_dir():
        raise RuntimeError(f"frontend public directory does not exist: {public_dir}")
    files: list[dict[str, Any]] = []
    for path in sorted(public_dir.rglob("*")):
        if path.is_symlink():
            raise RuntimeError(f"symlinks are not allowed in frontend releases: {path}")
        if not path.is_file():
            continue
        relative = path.relative_to(public_dir).as_posix()
        if not _is_generated(relative):
            continue
        files.append(
            {
                "path": relative,
                "bytes": path.stat().st_size,
                "sha256": _sha256_file(path),
            }
        )
    if not files:
        raise RuntimeError(f"no generated frontend publication files found in {public_dir}")
    return files


def _write_deterministic_archive(
    public_dir: Path, files: list[dict[str, Any]], archive_path: Path
) -> None:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = archive_path.with_name(f".{archive_path.name}.{os.getpid()}.tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for item in files:
                    relative = str(item["path"])
                    source = public_dir / relative
                    data = source.read_bytes()
                    info = tarfile.TarInfo(name=relative)
                    info.size = len(data)
                    info.mtime = 0
                    info.uid = 0
                    info.gid = 0
                    info.uname = ""
                    info.gname = ""
                    info.mode = 0o644
                    tar.addfile(info, io.BytesIO(data))
    os.replace(temporary, archive_path)


def build_release(
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    *,
    source_revision: str | None = None,
) -> tuple[Path, Path, Path, dict[str, Any]]:
    files = _inventory(public_dir)
    core = {
        "schema": RELEASE_SCHEMA,
        "files": files,
        "file_count": len(files),
        "total_bytes": sum(int(item["bytes"]) for item in files),
    }
    release_id = _canonical_id(core)
    archive_rel = f"releases/{release_id}.tar.gz"
    archive_path = output_dir / archive_rel
    if not archive_path.exists():
        _write_deterministic_archive(public_dir, files, archive_path)
    archive_sha = _sha256_file(archive_path)

    manifest_rel = f"manifests/{release_id}.json"
    manifest_path = output_dir / manifest_rel
    manifest = {
        "release_id": release_id,
        **core,
        "archive": {
            "path": archive_rel,
            "bytes": archive_path.stat().st_size,
            "sha256": archive_sha,
        },
    }
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text())
        if existing != manifest:
            raise RuntimeError(
                f"frontend release manifest collision at {manifest_path}; refusing overwrite"
            )
    else:
        _atomic_json(manifest_path, manifest)

    pointer = {
        "schema": POINTER_SCHEMA,
        "release_id": release_id,
        "manifest": manifest_rel,
        "promoted_at": datetime.now(timezone.utc).isoformat(),
    }
    if source_revision:
        pointer["source_revision"] = source_revision
    pointer_path = output_dir / "current.json"
    _atomic_json(pointer_path, pointer)
    return archive_path, manifest_path, pointer_path, manifest


def _load_release(
    output_dir: Path, pointer_path: Path | None = None
) -> tuple[dict, dict, Path]:
    pointer_path = pointer_path or output_dir / "current.json"
    pointer = json.loads(pointer_path.read_text())
    if pointer.get("schema") != POINTER_SCHEMA:
        raise RuntimeError("frontend release pointer schema is unsupported")
    manifest_path = output_dir / str(pointer.get("manifest"))
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("schema") != RELEASE_SCHEMA:
        raise RuntimeError("frontend release manifest schema is unsupported")
    identity = {
        "schema": manifest.get("schema"),
        "files": [
            {key: item[key] for key in ("path", "bytes", "sha256")}
            for item in manifest.get("files") or []
        ],
        "file_count": manifest.get("file_count"),
        "total_bytes": manifest.get("total_bytes"),
    }
    calculated = _canonical_id(identity)
    if calculated != pointer.get("release_id") or calculated != manifest.get("release_id"):
        raise RuntimeError("frontend release pointer/manifest identity mismatch")
    if manifest["archive"]["path"] != f"releases/{calculated}.tar.gz":
        raise RuntimeError("frontend manifest archive path does not match release_id")
    archive_path = output_dir / manifest["archive"]["path"]
    return pointer, manifest, archive_path


def write_deployment_pointer(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    deployment_pointer: Path = DEFAULT_DEPLOYMENT_POINTER,
    *,
    source_revision: str | None = None,
) -> dict[str, Any]:
    """Verify and pin the immutable release for deterministic deployment."""
    pinned = _verified_deployment_pointer(output_dir, source_revision)
    _atomic_json(deployment_pointer, pinned)
    return pinned


def _verified_deployment_pointer(output_dir: Path, source_revision: str | None) -> dict:
    # ``pin`` is a standalone control-plane primitive as well as a publisher
    # sub-step. Keep it fail-closed even when a caller bypasses r2_push_frontend.sh.
    verify_release(output_dir)
    pointer, manifest, archive_path = _load_release(output_dir)
    manifest_path = output_dir / str(pointer["manifest"])
    if not manifest_path.is_file() or not archive_path.is_file():
        raise RuntimeError("frontend release must be fully materialized before it can be pinned")

    resolved_source_revision = source_revision or pointer.get("source_revision")
    pinned: dict[str, Any] = {
        "schema": DEPLOYMENT_POINTER_SCHEMA,
        "release_id": pointer["release_id"],
        "manifest": {
            "path": str(pointer["manifest"]),
            "bytes": manifest_path.stat().st_size,
            "sha256": _sha256_file(manifest_path),
        },
        "archive": {
            "path": str(manifest["archive"]["path"]),
            "bytes": int(manifest["archive"]["bytes"]),
            "sha256": str(manifest["archive"]["sha256"]),
        },
        "file_count": int(manifest["file_count"]),
        "total_bytes": int(manifest["total_bytes"]),
    }
    if resolved_source_revision:
        pinned["source_revision"] = str(resolved_source_revision)
    return pinned


def _download_object(remote: str, target: Path, *, allow_missing: bool = False) -> bool:
    # Force a fresh download even on a retry with matching size or mtime.
    target.unlink(missing_ok=True)
    # An absent member is expected for a new release. Preserve diagnostics for
    # permission and transfer failures without logging expected misses as errors.
    result = subprocess.run(
        ["rclone", "copyto", remote, str(target)], text=True,
        stderr=subprocess.PIPE if allow_missing else None,
    )
    if allow_missing and result.returncode in (3, 4):  # directory/file not found
        return False
    if result.stderr:
        sys.stderr.write(result.stderr)
    result.check_returncode()
    # S3 may list an absent key as an empty prefix and exit successfully
    # without creating the destination. A mandatory readback must produce a file.
    if allow_missing and not target.exists():
        return False
    if not target.is_file():
        raise RuntimeError(f"rclone did not download the expected object: {remote}")
    return True


def _check_readback(expected: Path, downloaded: Path) -> None:
    if not filecmp.cmp(expected, downloaded, shallow=False):
        raise RuntimeError(f"remote frontend object differs from verified bytes: {expected.name}")


def _upload_verified(source: Path, destination: str, readback: Path, *, immutable: bool) -> None:
    flag = "--immutable" if immutable else "--ignore-times"
    subprocess.run(["rclone", "copyto", str(source), destination, flag], check=True)
    _download_object(destination, readback)
    _check_readback(source, readback)


def _matching_discovery(path: Path, current: dict, *, revision_pinned: bool) -> dict | None:
    try:
        previous = json.loads(path.read_bytes())
        promoted_at = datetime.fromisoformat(previous["promoted_at"])
    except (ValueError, TypeError, KeyError):
        return None
    if promoted_at.utcoffset() is None:
        return None

    expected = {**current, "promoted_at": previous["promoted_at"]}
    revision = previous.get("source_revision")
    if not revision_pinned and isinstance(revision, str) and revision.strip():
        # R2 may have been promoted before a previous runner could push its Git pin.
        expected["source_revision"] = revision
    return previous if previous == expected else None


def _promote_discovery(current_path: Path, current: dict, remote: str, readback: Path,
                       *, revision_pinned: bool) -> dict | None:
    destination = f"{remote}/current.json"
    if _download_object(destination, readback, allow_missing=True):
        previous = _matching_discovery(readback, current, revision_pinned=revision_pinned)
        if previous is not None:
            shutil.copyfile(readback, current_path)
            return previous
    _atomic_json(current_path, current)
    _upload_verified(current_path, destination, readback, immutable=False)
    return None


def promote_pinned_release(deployment_pointer: Path, remote: str) -> str:
    """Advance discovery only when the stored objects reproduce the entire merged Git pin."""
    pin = json.loads(deployment_pointer.read_text())
    release_id = pin["release_id"]
    if not isinstance(release_id, str) or not re.fullmatch(r"[a-f0-9]{64}", release_id):
        raise ValueError("invalid frontend release_id")
    manifest_path = f"manifests/{release_id}.json"
    current = {
        "schema": POINTER_SCHEMA,
        "release_id": release_id,
        "manifest": manifest_path,
        "promoted_at": datetime.now(timezone.utc).isoformat(),
    }
    if "source_revision" in pin:
        current["source_revision"] = pin["source_revision"]

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for member in (manifest_path, f"releases/{release_id}.tar.gz"):
            local = root / member
            local.parent.mkdir()
            _download_object(f"{remote}/{member}", local)
        pointer_path = root / "current.json"
        _atomic_json(pointer_path, current)
        if _verified_deployment_pointer(root, current.get("source_revision")) != pin:
            raise RuntimeError("merged frontend deployment pointer disagrees with verified R2 objects")
        previous = _promote_discovery(pointer_path, current, remote, root / "readback",
                                      revision_pinned=True)
        return "unchanged" if previous is not None else "promoted"


def publish_release(
    output_dir: Path, deployment_pointer: Path, remote: str, *, candidate_only: bool = False
) -> str:
    """Read back immutable objects before proposing a pin or promoting discovery."""
    current_path = output_dir / "current.json"
    current = json.loads(current_path.read_text())
    candidate = _verified_deployment_pointer(output_dir, current.get("source_revision"))
    pinned = json.loads(deployment_pointer.read_text()) if deployment_pointer.exists() else {}
    same_release = pinned.get("release_id") == candidate["release_id"]
    if same_release:
        # An immutable release ID must still resolve to the exact pinned digests.
        # Keep the source revision that first published those bytes.
        candidate.pop("source_revision", None)
        current.pop("source_revision", None)
        if "source_revision" in pinned:
            candidate["source_revision"] = pinned["source_revision"]
            current["source_revision"] = pinned["source_revision"]
        if pinned != candidate:
            raise RuntimeError("frontend deployment pointer disagrees with verified immutable release")

    members = [candidate["archive"]["path"], candidate["manifest"]["path"]]
    with tempfile.TemporaryDirectory() as directory:
        readback = Path(directory) / "readback"
        to_upload = []
        for member in members:
            if _download_object(f"{remote}/{member}", readback, allow_missing=True):
                _check_readback(output_dir / member, readback)
            else:
                to_upload.append(member)

        for member in to_upload:
            _upload_verified(output_dir / member, f"{remote}/{member}", readback, immutable=True)

        if candidate_only:
            if same_release:
                return "repaired" if to_upload else "unchanged"
            _atomic_json(deployment_pointer, candidate)
            return "staged"

        previous = _promote_discovery(current_path, current, remote, readback,
                                      revision_pinned=same_release)
        if previous and "source_revision" in previous:
            candidate["source_revision"] = previous["source_revision"]

    if same_release:
        return "repaired" if to_upload or previous is None else "unchanged"
    _atomic_json(deployment_pointer, candidate)
    return "published"


def _safe_member_name(name: str) -> str:
    pure = PurePosixPath(name)
    if pure.is_absolute() or ".." in pure.parts or not pure.parts:
        raise RuntimeError(f"unsafe frontend archive member: {name!r}")
    normalized = pure.as_posix()
    if not _is_generated(normalized):
        raise RuntimeError(f"source-controlled path present in frontend archive: {normalized}")
    return normalized


def verify_release(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    pointer_path: Path | None = None,
) -> dict[str, Any]:
    pointer, manifest, archive_path = _load_release(output_dir, pointer_path)
    archive = manifest["archive"]
    if not archive_path.is_file():
        raise RuntimeError(f"frontend release archive missing: {archive_path}")
    if archive_path.stat().st_size != int(archive["bytes"]):
        raise RuntimeError("frontend release archive size mismatch")
    if _sha256_file(archive_path) != archive["sha256"]:
        raise RuntimeError("frontend release archive SHA-256 mismatch")

    expected = {str(item["path"]): item for item in manifest.get("files") or []}
    if (len(expected) != len(manifest["files"]) or len(expected) != manifest["file_count"]
            or sum(item["bytes"] for item in expected.values()) != manifest["total_bytes"]):
        raise RuntimeError("frontend manifest inventory count or total byte count mismatch")
    seen: set[str] = set()
    with tarfile.open(archive_path, mode="r:gz") as tar:
        for member in tar:
            name = _safe_member_name(member.name)
            if not member.isfile():
                raise RuntimeError(f"non-file member in frontend archive: {name}")
            if name in seen:
                raise RuntimeError(f"duplicate member in frontend archive: {name}")
            seen.add(name)
            item = expected.get(name)
            if item is None:
                raise RuntimeError(f"unexpected member in frontend archive: {name}")
            handle = tar.extractfile(member)
            if handle is None:
                raise RuntimeError(f"unable to read frontend archive member: {name}")
            data = handle.read()
            if len(data) != int(item["bytes"]):
                raise RuntimeError(f"frontend archive size mismatch: {name}")
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                raise RuntimeError(f"frontend archive SHA-256 mismatch: {name}")
    missing = sorted(set(expected) - seen)
    if missing:
        raise RuntimeError(f"frontend archive is missing {len(missing)} files: {missing[:10]}")
    return {
        "status": "passed",
        "release_id": pointer["release_id"],
        "files": int(manifest["file_count"]),
        "bytes": int(manifest["total_bytes"]),
        "archive_bytes": int(archive["bytes"]),
    }


def materialize_release(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    pointer_path: Path | None = None,
) -> dict[str, Any]:
    (public_dir / PUBLIC_MANIFEST).unlink(missing_ok=True)
    result = verify_release(output_dir, pointer_path)
    _, manifest, archive_path = _load_release(output_dir, pointer_path)
    expected = {str(item["path"]) for item in manifest.get("files") or []}
    if PUBLIC_MANIFEST in expected:
        raise RuntimeError("frontend archive contains reserved deployment manifest")
    public_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="quantiv-frontend-release-") as tmp:
        temp_root = Path(tmp)
        with tarfile.open(archive_path, mode="r:gz") as tar:
            for member in tar:
                name = _safe_member_name(member.name)
                handle = tar.extractfile(member)
                if handle is None:
                    raise RuntimeError(f"unable to extract frontend archive member: {name}")
                target = temp_root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(handle.read())

        # Remove only generated publication state. Static source-controlled brand
        # assets remain untouched throughout materialization.
        for path in sorted(public_dir.rglob("*"), reverse=True):
            if path.is_file() and _is_generated(path.relative_to(public_dir).as_posix()):
                path.unlink()
        for source in sorted(temp_root.rglob("*")):
            if not source.is_file():
                continue
            relative = source.relative_to(temp_root)
            target = public_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

    materialized = {
        path.relative_to(public_dir).as_posix()
        for path in public_dir.rglob("*")
        if path.is_file() and _is_generated(path.relative_to(public_dir).as_posix())
    }
    if materialized != expected:
        raise RuntimeError("materialized frontend publication does not match release inventory")
    # Publish the exact verified manifest bytes last. The Git deployment pointer
    # pins their digest, so production smoke can detect an old or mixed release.
    pointer, _, _ = _load_release(output_dir, pointer_path)
    manifest_bytes = (output_dir / str(pointer["manifest"])).read_bytes()
    marker = public_dir / PUBLIC_MANIFEST
    temporary = marker.with_name(f".{marker.name}.{os.getpid()}.tmp")
    temporary.write_bytes(manifest_bytes)
    os.replace(temporary, marker)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "materialize", "pin", "publish", "promote"))
    parser.add_argument("--public-dir", type=Path, default=DEFAULT_PUBLIC_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--pointer", type=Path, default=None)
    parser.add_argument("--deployment-pointer", type=Path, default=DEFAULT_DEPLOYMENT_POINTER)
    parser.add_argument("--source-revision", default=os.getenv("FRONTEND_SOURCE_REVISION"))
    parser.add_argument("--remote", help="rclone destination for the frontend release namespace")
    parser.add_argument("--candidate-only", action="store_true",
                        help="publish immutable objects and write a proposed pin, leaving R2 discovery alone")
    args = parser.parse_args()

    if args.command == "build":
        archive, manifest, pointer, release = build_release(
            args.public_dir,
            args.output_dir,
            source_revision=args.source_revision,
        )
        print(
            f"Frontend release {release['release_id']}: {release['file_count']:,} files, "
            f"{release['total_bytes']:,} bytes"
        )
        print(f"Archive: {archive}")
        print(f"Manifest: {manifest}")
        print(f"Pending pointer: {pointer}")
    elif args.command == "verify":
        result = verify_release(args.output_dir, args.pointer)
        print(
            f"Verified frontend release {result['release_id']}: "
            f"{result['files']:,} files, {result['bytes']:,} bytes"
        )
    elif args.command == "promote":
        if not args.remote:
            parser.error("promote requires --remote")
        print(promote_pinned_release(args.deployment_pointer, args.remote))
    elif args.command == "publish":
        if not args.remote:
            parser.error("publish requires --remote")
        print(publish_release(args.output_dir, args.deployment_pointer, args.remote,
                              candidate_only=args.candidate_only))
    elif args.command == "pin":
        result = write_deployment_pointer(
            args.output_dir,
            args.deployment_pointer,
            source_revision=args.source_revision,
        )
        print(
            f"Pinned frontend release {result['release_id']} -> {args.deployment_pointer}"
        )
    else:
        result = materialize_release(args.output_dir, args.public_dir, args.pointer)
        print(
            f"Materialized frontend release {result['release_id']}: "
            f"{result['files']:,} files"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
