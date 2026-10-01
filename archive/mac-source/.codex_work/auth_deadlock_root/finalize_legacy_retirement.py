#!/usr/bin/env python3
"""Close the rollback evidence for moved legacy auth assets."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


BASE = Path("/opt/quant-fabric/08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/legacy_retirement")
RETIRED = BASE / "retired"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, data: bytes, mode: int) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(data)
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def main() -> int:
    rows = []
    for source in sorted(RETIRED.rglob("*")):
        if not source.is_file():
            continue
        destination = Path("/") / source.relative_to(RETIRED)
        rows.append({
            "source": str(source),
            "destination": str(destination),
            "sha256": sha256(source),
            "mode": oct(source.stat().st_mode & 0o777),
            "size": source.stat().st_size,
        })
    lines = ["#!/bin/bash", "set -euo pipefail", "# Restores only assets moved by the retirement; refuses to overwrite active paths."]
    for row in rows:
        source = row["source"]
        destination = row["destination"]
        mode = row["mode"].replace("0o", "")
        lines.extend([
            f'if [ -e "{destination}" ]; then echo "refusing existing destination: {destination}" >&2; exit 1; fi',
            f'install -D -m {mode} "{source}" "{destination}"',
        ])
    rollback = BASE / "rollback_moved_assets.sh"
    atomic_write(rollback, ("\n".join(lines) + "\n").encode(), 0o700)
    checksums = "".join(f"{row['sha256']}  {row['source']}\n" for row in rows)
    atomic_write(BASE / "SHA256SUMS.retired", checksums.encode(), 0o600)
    manifest = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "moved_assets": rows,
        "moved_assets_rollback": str(rollback),
        "moved_assets_rollback_scope": "FULL_IF_DESTINATIONS_ABSENT",
        "skill_contract": {
            "current_files": [
                "/opt/quant-fabric/09_configs/hermes/skills/devops/hub-credential-recovery/SKILL.md",
                "/opt/quant-fabric/09_configs/hermes/skills/devops/hub-incident-recovery/SKILL.md",
                "/opt/quant-fabric/09_configs/hermes/skills/devops/quant-fabric-worker-recovery/SKILL.md",
            ],
            "historical_preimage": "NOT_FOUND_RETROSPECTIVELY",
            "policy": "current managed runtime contract retained; no synthetic historical source created",
        },
    }
    atomic_write(BASE / "retirement_manifest.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(), 0o600)
    print(json.dumps({"status": "RETIREMENT_ROLLBACK_CLOSED", "assets": len(rows), "bytes": sum(row["size"] for row in rows), "rollback": str(rollback), "skill_preimage": manifest["skill_contract"]["historical_preimage"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
