#!/usr/bin/env bash
set -euo pipefail

ROOT="/opt/quant-fabric/08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/post_reboot_canary_generation_20260817T0118Z/cleanup_20260817"

python3 - "$ROOT" <<'PY'
import json
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1])
manifest = json.loads((root / "cleanup_manifest.json").read_text(encoding="utf-8"))
for item in manifest["items"]:
    if not item.get("archived_present"):
        continue
    source = Path(item["source"])
    archived = Path(item["archived"])
    source.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(archived, source)
    print(f"restored {source}")
PY
