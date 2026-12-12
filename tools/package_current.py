#!/usr/bin/env python3
"""Build and verify the exact committed Stable runtime without V0-V9 contracts.

The current tracked PHP entrypoints and application directories define the
runtime. No archived source, legacy V9 member inventory, old baseInfo template,
customer data, consolidated installer SQL, or private config is packaged.
A declared adjacent release-owned migration may be included.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = frozenset({
    "baseInfo.example.php", "bot.php", "botRuntime.php", "config.php", "health.php", "index.php"
})
RUNTIME_DIRS = ("src/", "pay/", "phpqrcode/", "settings/", "messages/", "update/")
IDENTITY_MEMBER = "update/identity.php"
# Canonical source inputs; the install ZIP carries just one legal file.
NOTICE_FILES = frozenset({
    "LICENSE", "THIRD-PARTY-NOTICES.md", "LICENSES/WizWiz-MIT.txt",
    "LICENSES/LGPL-3.0.txt", "LICENSES/GPL-3.0.txt",
})


def git(*arguments: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *arguments])


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def identity() -> tuple[str, str, tuple[int, int, int, int, int, int]]:
    head = git("rev-parse", "HEAD").decode().strip()
    tree = git("rev-parse", "HEAD^{tree}").decode().strip()
    if not re.fullmatch("[0-9a-f]{40}", head) or not re.fullmatch("[0-9a-f]{40}", tree):
        raise ValueError("Expected a Git SHA1 HEAD/tree")
    if git("status", "--porcelain"):
        raise RuntimeError("Only a clean committed checkout can produce a Stable runtime")
    epoch = int(git("show", "-s", "--format=%ct", head))
    dt = datetime.fromtimestamp(epoch, timezone.utc)
    if not 1980 <= dt.year <= 2107:
        raise ValueError("Commit time cannot be represented in a ZIP timestamp")
    stamp = (dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second // 2 * 2)
    return head, tree, stamp


def member_blobs(*, include_notices: bool = False) -> dict[str, str]:
    """Read runtime PHP and, when requested, distribution notices from Git."""
    entries = git("ls-tree", "-rz", "--full-tree", "HEAD").split(b"\0")
    names = {}
    for entry in entries:
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, blob = meta.split(b" ")
        if name.startswith(b"/") or b"\\" in name or b".." in name.split(b"/"):
            raise RuntimeError("Unsafe committed path")
        path = name.decode("utf-8")
        if (path in ROOT_FILES or (path.endswith(".php") and path.startswith(RUNTIME_DIRS))
                or (include_notices and path in NOTICE_FILES)):
            if mode != b"100644" and mode != b"100755" or kind != b"blob":
                raise RuntimeError("Runtime member is not a regular Git blob: " + path)
            if path == "baseInfo.php":
                raise RuntimeError("Private runtime config cannot be packaged")
            names[path] = blob.decode("ascii")
    if not ROOT_FILES.issubset(names):
        raise RuntimeError("Missing core Stable PHP entrypoint")
    if include_notices and not NOTICE_FILES.issubset(names):
        raise RuntimeError("Missing distribution license or copyright notice")
    if not any(n.startswith("messages/") for n in names):
        raise RuntimeError("Missing Stable user/admin language catalog")
    if not any(n.startswith("src/") for n in names):
        raise RuntimeError("Missing Stable application source")
    if IDENTITY_MEMBER in names:
        raise RuntimeError("Runtime identity is generated from the exact candidate, not tracked source")
    if (ROOT / "baseInfo.php").exists():
        raise RuntimeError("Private baseInfo.php is present in source checkout")
    if any((ROOT / name).is_symlink() or not (ROOT / name).is_file() for name in names):
        raise RuntimeError("Missing or symlinked runtime source file")
    return dict(sorted(names.items()))


def members() -> list[str]:
    """Executable runtime inventory, used by functional fixtures and PHP lint."""
    return list(member_blobs())


def package_members() -> list[str]:
    """Executable members and the single consolidated LICENSE."""
    return sorted([name for name in member_blobs(include_notices=True)
            if name == "LICENSE" or name not in NOTICE_FILES] + [IDENTITY_MEMBER])


def committed_bytes(name: str, blob: str) -> bytes:
    data = (ROOT / name).read_bytes()
    obj = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if obj != blob:
        raise RuntimeError("Uncommitted runtime or notice bytes: " + name)
    return data


def license_bundle(blobs: dict[str, str]) -> tuple[bytes, dict[str, str]]:
    """Preserve each original license verbatim; source LICENSE stays unchanged."""
    inputs = {name: blobs[name] for name in sorted(NOTICE_FILES)}
    data = committed_bytes("LICENSE", inputs["LICENSE"])
    data += (b"\n\n=== AChBot: separate third-party notices and license documents ===\n"
             b"Paths below refer to the corresponding source archive. "
             b"Each original document is reproduced verbatim.\n")
    for name, blob in inputs.items():
        if name != "LICENSE":
            data += b"\n\n=== " + name.encode("ascii") + b" ===\n"
            data += committed_bytes(name, blob)
    return data, inputs


def license_record(data: bytes, inputs: dict[str, str]) -> dict:
    return {"size": len(data), "sha256": sha256(data), "source_git_blobs": inputs}


def update_transition(files: dict) -> dict:
    """Release-owned adjacent transition; target commit/tree live in the manifest."""
    path = "update/transition.json"
    raw = committed_bytes(path, git("rev-parse", "HEAD:" + path).decode().strip())
    spec = json.loads(raw)
    if (not isinstance(spec, dict)
            or set(spec) != {"predecessor", "predecessor_schema_sha256",
                             "migration", "rollback_compatible"}
            or not isinstance(spec["predecessor"], str)
            or not re.fullmatch(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", spec["predecessor"])
            or not isinstance(spec["predecessor_schema_sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", spec["predecessor_schema_sha256"])
            or type(spec["rollback_compatible"]) is not bool):
        raise ValueError("Invalid adjacent release transition")
    schema = sha256(git("show", "HEAD:database/current-schema.sql"))
    migration = spec["migration"]
    if migration is None:
        if schema != spec["predecessor_schema_sha256"]:
            raise ValueError("Schema changed without an adjacent migration")
        if "update/migration.php" in files:
            raise ValueError("Undeclared migration payload")
    elif migration != "update/migration.php" or migration not in files:
        raise ValueError("Missing release-owned adjacent migration")
    return {"protocol": 1, **spec, "target_schema_sha256": schema}


def runtime_identity(candidate: str, tree: str) -> bytes:
    # One executable, deterministic identity marker, like the generated
    # distribution LICENSE. A real web request returns these compiled bytes,
    # never the candidate supplied by an operation or HTTP request.
    if not all(re.fullmatch("[0-9a-f]{40}", v) for v in (candidate, tree)):
        raise ValueError("Invalid runtime identity")
    return ("<?php\n"
            "if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}\n"
            "return ['candidate'=>'"+candidate+"','tree'=>'"+tree+"'];\n").encode("ascii")


def runtime_identity_record(candidate: str, tree: str) -> dict:
    data = runtime_identity(candidate, tree)
    return {"size": len(data), "sha256": sha256(data),
            "generated_from": {"candidate": candidate, "tree": tree}}


def build() -> tuple[bytes, dict]:
    head, tree, stamp = identity()
    files = {}
    binary = io.BytesIO()
    with zipfile.ZipFile(binary, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=9) as archive:
        blobs = member_blobs(include_notices=True)
        for name in sorted(set(blobs) | {IDENTITY_MEMBER}):
            actual = blobs.get(name)
            if name == IDENTITY_MEMBER:
                data = runtime_identity(head, tree)
                files[name] = runtime_identity_record(head, tree)
            elif name == "LICENSE":
                data, inputs = license_bundle(blobs)
                files[name] = license_record(data, inputs)
            elif name in NOTICE_FILES:
                continue
            else:
                data = committed_bytes(name, actual)
                files[name] = {"size": len(data), "sha256": sha256(data),
                               "git_blob_sha1": actual}
            info = zipfile.ZipInfo(name, stamp)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED,
                             compresslevel=9)
    zipped = binary.getvalue()
    report = {
        "name": "AChBot Stable current-source-only runtime",
        "candidate": head,
        "tree": tree,
        "zip_timestamp_utc": list(stamp),
        "file_count": len(files),
        "zip_sha256": sha256(zipped),
        "files": files,
        "private_config_included": False,
        "sql_data_included": False,
        "schema_migration_included": "update/migration.php" in files,
        "update": update_transition(files),
        "production_approved": False,
        "deploy_approved": False,
    }
    return zipped, report


def verify(path: Path, manifest_path: Path) -> dict:
    _, expected = build()
    actual = json.loads(manifest_path.read_text(encoding="utf-8"))
    if actual != expected:
        raise ValueError("Source manifest does not match exact committed Stable checkout")
    zipped = path.read_bytes()
    if sha256(zipped) != expected["zip_sha256"]:
        raise ValueError("Runtime ZIP content differs from committed manifest")
    with zipfile.ZipFile(io.BytesIO(zipped)) as archive:
        if archive.namelist() != list(expected["files"]):
            raise ValueError("Runtime ZIP has missing, extra, or unordered members")
        for member in archive.infolist():
            if member.is_dir() or member.date_time != tuple(expected["zip_timestamp_utc"]):
                raise ValueError("Runtime member type/timestamp mismatch")
            if sha256(archive.read(member.filename)) != expected["files"][member.filename]["sha256"]:
                raise ValueError("Runtime member digest mismatch: " + member.filename)
    return {"verified": True, "candidate": expected["candidate"],
            "file_count": expected["file_count"], "zip_sha256": sha256(zipped)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action", required=True)
    make = cmd.add_parser("create")
    make.add_argument("--output", type=Path, required=True)
    check = cmd.add_parser("verify")
    check.add_argument("--zip", type=Path, required=True)
    check.add_argument("--manifest", type=Path, required=True)
    show = cmd.add_parser("inventory")
    args = parser.parse_args()
    if args.action == "inventory":
        print(json.dumps({"files": package_members()}, ensure_ascii=False))
    elif args.action == "create":
        output = args.output.resolve()
        manifest = Path(str(output) + ".manifest.json")
        if (output.suffix != ".zip" or output.exists() or manifest.exists()
                or output == ROOT or ROOT in output.parents):
            raise ValueError("Create only a fresh ZIP outside the checkout")
        payload, info = build()
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as fp:
            fp.write(payload)
        with manifest.open("x", encoding="utf-8") as fp:
            json.dump(info, fp, ensure_ascii=False, indent=2)
            fp.write("\n")
        print(json.dumps({k: v for k, v in info.items() if k != "files"}))
    else:
        print(json.dumps(verify(args.zip, args.manifest)))


if __name__ == "__main__":
    main()
