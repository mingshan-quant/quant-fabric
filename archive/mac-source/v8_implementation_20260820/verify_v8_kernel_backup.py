#!/usr/bin/env python3
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
SOURCE = ROOT / "14_ledgers" / "v8_canonical_core.sqlite3"
BACKUP_DIR = ROOT / "08_backups" / "v8_root_implementation_20260820T052733Z"
BACKUP = BACKUP_DIR / "v8_canonical_core_online_backup.sqlite3"
RESTORE = BACKUP_DIR / "v8_canonical_core_restore_drill.sqlite3"
REPORT = BACKUP_DIR / "v8_kernel_backup_restore_proof.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot(connection: sqlite3.Connection) -> dict:
    counts = {
        name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        for name in ("commands", "commits", "outbox")
    }
    counts["pending_outbox"] = connection.execute(
        "SELECT COUNT(*) FROM outbox WHERE projected_at IS NULL"
    ).fetchone()[0]
    return {
        "integrity": connection.execute("PRAGMA integrity_check").fetchone()[0],
        "counts": counts,
        "schema_version": connection.execute(
            "SELECT value FROM kernel_meta WHERE key='schema_version'"
        ).fetchone()[0],
    }


def main() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    for target in (BACKUP, RESTORE):
        if target.exists():
            raise SystemExit(f"refuse_overwrite:{target}")

    source = sqlite3.connect(f"file:{SOURCE}?mode=ro", uri=True)
    source.execute("PRAGMA busy_timeout=5000")
    online = sqlite3.connect(BACKUP)
    source.backup(online)
    online.commit()
    source_state = snapshot(source)
    backup_state = snapshot(online)
    online.close()
    source.close()

    backup = sqlite3.connect(f"file:{BACKUP}?mode=ro", uri=True)
    restored = sqlite3.connect(RESTORE)
    backup.backup(restored)
    restored.commit()
    restore_state = snapshot(restored)
    restored.close()
    backup.close()

    passed = (
        source_state["integrity"] == "ok"
        and backup_state == source_state
        and restore_state == source_state
        and source_state["counts"]["pending_outbox"] == 0
    )
    report = {
        "schema_version": "v8-kernel-backup-restore-proof-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": str(SOURCE),
        "backup": str(BACKUP),
        "restore_drill": str(RESTORE),
        "source_state": source_state,
        "backup_state": backup_state,
        "restore_state": restore_state,
        "backup_sha256": sha256(BACKUP),
        "restore_sha256": sha256(RESTORE),
        "status": "PASS" if passed else "FAIL",
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
