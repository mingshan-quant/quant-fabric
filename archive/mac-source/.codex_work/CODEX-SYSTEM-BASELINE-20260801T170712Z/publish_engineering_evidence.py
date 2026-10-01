#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
from __future__ import annotations

import fcntl
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
INDEX = ROOT / "14_ledgers/evidence_index.jsonl"


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--name",
        default="codex_system_baseline_autonomy_closure_20260801T193300Z.json",
    )
    args = parser.parse_args()
    name = Path(args.name).name
    source = ROOT / "04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z" / name
    target = ROOT / "03_evidence/inbox" / name
    payload = json.loads(source.read_text(encoding="utf-8"))
    source_hash = digest(source)
    if target.exists() and digest(target) != source_hash:
        raise SystemExit("existing evidence hash mismatch")
    if not target.exists():
        temporary = target.with_suffix(target.suffix + ".tmp")
        shutil.copyfile(source, temporary)
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    record = {
        "event": "evidence_index",
        "timestamp": payload["timestamp"],
        "node_id": payload["node_id"],
        "task_id": payload["task_id"],
        "evidence_type": payload["evidence_type"],
        "filename": name,
        "path": str(target),
        "size_bytes": target.stat().st_size,
        "content_sha256": source_hash,
        "canonical_acceptance": "PENDING_HUB_CANONICAL_REVIEW",
    }
    appended = False
    with INDEX.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        found = False
        for raw in handle:
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if row.get("content_sha256") == source_hash:
                found = True
                break
        if not found:
            handle.seek(0, os.SEEK_END)
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            appended = True
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    print(json.dumps({
        "status": "PASS",
        "evidence": str(target),
        "content_sha256": source_hash,
        "size_bytes": target.stat().st_size,
        "evidence_index_appended": appended,
    }, indent=2, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
