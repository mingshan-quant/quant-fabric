#!/usr/bin/env python3
"""Bounded committed engineering packet; verification is custody, not acceptance.

No network connection, deployment, task claiming, or business-module import.
Transfer only after independently checking the Hub identity and approved scope.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

REPOSITORY = "aba415319ming/quant-fabric"
REPOSITORY_ID = 1400728485
SCHEMA = "quant-fabric/cloud-engineering-packet/1"
PATHS = (
    "deploy/cloud/install.sh",
    "deploy/cloud/check.py",
    "tools/cloud_delivery.py",
    "tests/test_cloud_delivery.py",
    "docs/CLOUD_ENGINEERING.md",
)
MAX_FILE_BYTES = 2_000_000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def task_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value),
            "INVALID_TASK_ID")
    return value


def pin(value, length):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{" + str(length) + r"}", value),
            "INVALID_CONTENT_PIN")
    return value


def no_symlinks(path):
    require(not any(p.is_symlink() for p in (path, *path.parents)), "SYMLINK_PATH")


def bounded_file(path):
    no_symlinks(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        before = os.fstat(handle.fileno())
        require(stat.S_ISREG(before.st_mode), "NOT_REGULAR_FILE")
        raw = handle.read(MAX_FILE_BYTES + 1)
        after = os.fstat(handle.fileno())
        require(len(raw) <= MAX_FILE_BYTES, "FILE_SIZE_LIMIT")
        require((before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                (after.st_size, after.st_mtime_ns, after.st_ctime_ns), "FILE_CHANGED")
        return raw


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL)


def pack(repo, commit, task, out):
    task = task_id(task)
    repo = Path(repo).resolve()
    out = Path(out).absolute()
    workspace = repo.parent / ".work"
    no_symlinks(out)
    require(out.is_relative_to(workspace) and out != workspace, "OUTPUT_OUTSIDE_WORKSPACE")
    require(not out.exists(), "OUTPUT_ALREADY_EXISTS")
    commit = git(repo, "rev-parse", "--verify", "--end-of-options", commit + "^{commit}").decode().strip()
    pin(commit, 40)
    tree = git(repo, "rev-parse", commit + "^{tree}").decode().strip()
    files = {}
    for name in PATHS:
        meta = git(repo, "ls-tree", commit, "--", name).decode().split()
        require(len(meta) == 4 and meta[0] in {"100644", "100755"} and meta[1] == "blob",
                "COMMITTED_FILE_MISSING_OR_UNSAFE")
        raw = git(repo, "show", commit + ":" + name)
        require(len(raw) <= MAX_FILE_BYTES, "FILE_SIZE_LIMIT")
        files[name] = raw
    document = {"schema": SCHEMA, "repository": REPOSITORY, "repository_id": REPOSITORY_ID,
                "task_id": task, "commit": commit, "tree": pin(tree, 40),
                "scope": "engineering_custody_only", "production_execution": False,
                "files": [{"path": name, "sha256": sha(raw), "size_bytes": len(raw)}
                          for name, raw in files.items()]}
    manifest = (json.dumps(document, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode()
    out.mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(raw)
    with (out / "manifest.json").open("xb") as handle:
        handle.write(manifest)
    return verify(out, task, commit, sha(manifest))


def verify(packet, task, commit, manifest_sha256):
    # Expected pins must come from the sender's committed receipt/trusted route.
    # A manifest inside the same untrusted packet is insufficient provenance.
    task_id(task)
    pin(commit, 40)
    pin(manifest_sha256, 64)
    packet = Path(packet).absolute()
    raw = bounded_file(packet / "manifest.json")
    require(sha(raw) == manifest_sha256, "MANIFEST_HASH_MISMATCH")
    doc = json.loads(raw)
    require(isinstance(doc, dict) and doc.get("schema") == SCHEMA, "INVALID_SCHEMA")
    require(doc.get("repository") == REPOSITORY and type(doc.get("repository_id")) is int
            and doc["repository_id"] == REPOSITORY_ID, "REPOSITORY_MISMATCH")
    require(doc.get("task_id") == task, "TASK_MISMATCH")
    require(doc.get("commit") == commit, "COMMIT_MISMATCH")
    pin(doc.get("tree"), 40)
    require(doc.get("scope") == "engineering_custody_only" and
            doc.get("production_execution") is False, "SCOPE_MISMATCH")
    entries = doc.get("files")
    require(isinstance(entries, list) and len(entries) == len(PATHS), "FILE_SET_MISMATCH")
    require(all(isinstance(e, dict) for e in entries) and
            [e.get("path") for e in entries] == list(PATHS), "FILE_SET_MISMATCH")
    for entry in entries:
        require(type(entry.get("size_bytes")) is int and
                0 <= entry["size_bytes"] <= MAX_FILE_BYTES, "INVALID_FILE_SIZE")
        pin(entry.get("sha256"), 64)
        body = bounded_file(packet / entry["path"])
        require(len(body) == entry["size_bytes"] and sha(body) == entry["sha256"],
                "FILE_HASH_MISMATCH")
    actual = set()
    for root, dirs, names in os.walk(packet, followlinks=False):
        for name in dirs:
            no_symlinks(Path(root) / name)
        for name in names:
            path = Path(root) / name
            no_symlinks(path)
            actual.add(path.relative_to(packet).as_posix())
    require(actual == set(PATHS) | {"manifest.json"}, "UNEXPECTED_PACKET_FILES")
    return {"status": "VERIFIED_LOCAL_BYTES", "task_id": task, "commit": commit,
            "manifest_sha256": manifest_sha256, "verified_files": len(entries),
            "production_execution": False, "hub_receipt": False,
            "independent_acceptance": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    build = sub.add_parser("pack")
    build.add_argument("--repo", required=True)
    build.add_argument("--out", required=True)
    build.add_argument("--commit", required=True)
    build.add_argument("--task", required=True)
    check = sub.add_parser("verify")
    check.add_argument("--packet", required=True)
    check.add_argument("--commit", required=True)
    check.add_argument("--task", required=True)
    check.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "pack":
            result = pack(args.repo, args.commit, args.task, args.out)
        else:
            result = verify(args.packet, args.task, args.commit, args.manifest_sha256)
    except (OSError, ValueError, subprocess.SubprocessError):
        # Do not echo untrusted packet strings or credential-bearing error text.
        print(json.dumps({"status": "FAILED", "action": args.action}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
