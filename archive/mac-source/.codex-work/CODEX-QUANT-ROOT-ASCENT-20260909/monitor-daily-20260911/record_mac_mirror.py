#!/usr/bin/env python3
"""Bind one externally observed Mac mirror receipt into the existing knowledge index."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re

ROOT = Path("/opt/quant-fabric")
BASE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
INDEX = BASE / "knowledge/delivery-checkpoint.json"
LOCK = BASE / "knowledge/runtime/delivery-checkpoint.lock"
RECORD = BASE / "knowledge-closure-20260911-monitor-daily/mac-reference.json"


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
    finally:
        if temp.exists():
            temp.unlink()


def main():
    if not RECORD.is_file():
        raise ValueError("MAC_RECORD_MISSING")
    record_sha = digest(RECORD)
    fd = os.open(str(LOCK), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        current = json.loads(INDEX.read_bytes())
        entries = {entry["role"]: entry for entry in current["entries"]}
        record = json.loads(RECORD.read_bytes())
        at = record["checked_at"]
        if record.get("hub_sync_verified") is not True or record.get("remote_revision", 0) < 162:
            raise ValueError("MAC_RECORD_BEFORE_CURRENT_DELIVERY")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?\+00:00", at):
            raise ValueError("MAC_RECORD_TIME")
        entries["mac_mirror"] = {
            "role": "mac_mirror",
            "path": "knowledge-closure-20260911-monitor-daily/mac-reference.json",
            "sha256": record_sha,
            "recorded_at": at,
        }
        order = ("native_approval", "mac_mirror", "source_record", "coordination", "google_upload")
        target = {"entries": [entries[role] for role in order if role in entries], "mission": current["mission"], "schema": current["schema"]}
        atomic_json(INDEX, target)
        receipt = {"status": "UPDATED", "index_sha256": digest(INDEX), "mac_reference_sha256": record_sha}
        atomic_json(BASE / "knowledge-closure-20260911-monitor-daily/mac-index-update-receipt.json", receipt)
        print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
