#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import py_compile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/codex_v7_research_supply_leap_20260719_preimage"
OUTPUT = BACKUP / "restore_drill.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    manifest = json.loads(
        (BACKUP / "preimage_manifest.json").read_text(encoding="utf-8")
    )
    results = []
    with tempfile.TemporaryDirectory(prefix="qf-v7-restore-drill-") as temporary:
        temporary_root = Path(temporary)
        for row in manifest["files"]:
            source = Path(row["backup"])
            relative = Path(row["path"]).relative_to(ROOT)
            restored = temporary_root / relative
            restored.parent.mkdir(parents=True, exist_ok=True)
            restored.write_bytes(source.read_bytes())
            hash_ok = sha256(restored) == row["sha256"]
            compile_ok = True
            error = ""
            try:
                py_compile.compile(str(restored), doraise=True)
            except Exception as exc:
                compile_ok = False
                error = str(exc)
            results.append(
                {
                    "path": row["path"],
                    "backup": row["backup"],
                    "expected_sha256": row["sha256"],
                    "restored_sha256": sha256(restored),
                    "hash_ok": hash_ok,
                    "compile_ok": compile_ok,
                    "error": error,
                }
            )
    payload = {
        "event": "codex_v7_research_supply_leap_restore_drill",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "mode": "isolated_temporary_restore",
        "production_files_changed": False,
        "file_count": len(results),
        "results": results,
        "result": (
            "PASS"
            if all(row["hash_ok"] and row["compile_ok"] for row in results)
            else "FAIL"
        ),
        "rollback_path": str(BACKUP / "rollback.sh"),
    }
    temporary = OUTPUT.with_name(f".{OUTPUT.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, OUTPUT)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if payload["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
