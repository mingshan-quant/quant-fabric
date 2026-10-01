#!/usr/bin/env python3
"""Replace the scoped mission knowledge references under one locked transaction."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

ROOT = Path("/opt/quant-fabric")
BASE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
INDEX = BASE / "knowledge/delivery-checkpoint.json"
LOCK = BASE / "knowledge/runtime/delivery-checkpoint.lock"
SOURCE_DIR = BASE / "knowledge-closure-20260911-monitor-daily"
ROLES = {"source_record", "coordination", "google_upload", "mac_mirror", "native_approval"}
SAFE_PREFIXES = ("knowledge-closure-", "approval-")
SHA = re.compile(r"[0-9a-f]{64}")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_json(path, value):
    data = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("ascii")
    temp = path.with_name(path.name + ".tmp-" + str(os.getpid()))
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        directory = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if temp.exists():
            temp.unlink()


def validate_entry(entry):
    if set(entry) != {"role", "path", "sha256", "recorded_at"}:
        raise ValueError("ENTRY_SHAPE")
    if entry["role"] not in ROLES or not SHA.fullmatch(entry["sha256"]):
        raise ValueError("ENTRY_IDENTITY")
    rel = Path(entry["path"])
    if rel.is_absolute() or ".." in rel.parts or not rel.parts or not rel.parts[0].startswith(SAFE_PREFIXES):
        raise ValueError("ENTRY_PATH")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)", entry["recorded_at"]):
        raise ValueError("ENTRY_TIME")
    target = BASE / rel
    if target.resolve() != target or not target.is_file() or digest(target) != entry["sha256"]:
        raise ValueError("ENTRY_HASH")


def main():
    LOCK.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(str(LOCK), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        before = INDEX.read_bytes()
        current = json.loads(before)
        if current.get("schema") != "mission-knowledge-index/v1" or current.get("mission") != "CODEX-QUANT-ROOT-ASCENT-20260909":
            raise ValueError("INDEX_BOUNDARY")
        existing = {entry["role"]: entry for entry in current["entries"]}
        now = datetime.now(timezone.utc).isoformat()
        replacements = {
            "source_record": "knowledge-closure-20260911-monitor-daily/source-reference.json",
            "coordination": "knowledge-closure-20260911-monitor-daily/coordination.json",
            "google_upload": "knowledge-closure-20260911-monitor-daily/cloud-reference.json",
        }
        for role, rel in replacements.items():
            existing[role] = {"role": role, "path": rel, "sha256": digest(BASE / rel), "recorded_at": now}
        entries = [existing[role] for role in ("native_approval", "mac_mirror", "source_record", "coordination", "google_upload") if role in existing]
        if len({entry["role"] for entry in entries}) != len(entries) or len(entries) > 8:
            raise ValueError("ROLE_DUPLICATE")
        for entry in entries:
            validate_entry(entry)
        preimage = SOURCE_DIR / "delivery-checkpoint.preimage.json"
        if not preimage.exists():
            preimage.write_bytes(before)
        atomic_json(INDEX, {"entries": entries, "mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "schema": "mission-knowledge-index/v1"})
        output = {
            "status": "UPDATED",
            "before_sha256": hashlib.sha256(before).hexdigest(),
            "after_sha256": digest(INDEX),
            "preimage_sha256": digest(preimage),
            "roles": [entry["role"] for entry in entries],
        }
        atomic_json(SOURCE_DIR / "knowledge-index-update-receipt.json", output)
        print(json.dumps(output, sort_keys=True))


if __name__ == "__main__":
    main()
