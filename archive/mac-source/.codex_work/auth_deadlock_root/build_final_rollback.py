#!/usr/bin/env python3
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


FINAL = Path(sys.argv[1])
ROOT = Path("/opt/quant-fabric")
FINAL.mkdir(parents=True, exist_ok=True)

source_targets = {
    "main.py": ROOT / "06_services/cloud-hub-api/main.py",
    "daily_report_v6.py": ROOT / "10_scripts/daily_report_v6.py",
    "worker_identity_selfupdate_immunity.py": ROOT / "10_scripts/worker_identity_selfupdate_immunity.py",
}
preimages = {
    "main.py": ROOT / "08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/followup_topology_truth_20260816T152525Z/main.py.before",
    "daily_report_v6.py": ROOT / "08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/followup_report_truth_20260816T153040Z/daily_report_v6.py.before",
    "worker_identity_selfupdate_immunity.py": ROOT / "08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/followup_topology_identity_20260816T153624Z/worker_identity_selfupdate_immunity.py.before",
}


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


for name, path in preimages.items():
    shutil.copy2(path, FINAL / f"{name}.before")

created = datetime.now(timezone.utc).isoformat()
manifest = {
    "schema_version": "codex_dual_node_control_plane_rollback_v1",
    "created_at_utc": created,
    "scope": "topology truth, daily runtime report truth, retired-node identity governance",
    "current_targets": {
        name: {"path": str(path), "sha256": sha(path)}
        for name, path in source_targets.items()
    },
    "preimages": {
        name: {"path": str(FINAL / f"{name}.before"), "sha256": sha(FINAL / f"{name}.before")}
        for name in source_targets
    },
    "does_not_restore": [
        "append-only ledgers",
        "worker credentials",
        "package artifacts",
        "active topology policy",
        "trading gates",
    ],
    "recovery": "restore three source preimages with rollback.sh, restart API/TLS, allow daemon and report generator to rebuild snapshots",
}
(FINAL / "rollback_manifest.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

guards = "\n".join(
    f'check "$ROOT/{path.relative_to(ROOT)}" "{sha(path)}"'
    for path in source_targets.values()
)
rollback = f'''#!/bin/bash
set -eu
ROOT=/opt/quant-fabric
FINAL=/opt/quant-fabric/08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/final_dual_node_control_plane_20260816
check() {{ test "$(sha256sum "$1" | awk '{{print $1}}')" = "$2"; }}
{guards}
install -m 0644 "$FINAL/main.py.before" "$ROOT/06_services/cloud-hub-api/main.py.new"
install -m 0755 "$FINAL/daily_report_v6.py.before" "$ROOT/10_scripts/daily_report_v6.py.new"
install -m 0755 "$FINAL/worker_identity_selfupdate_immunity.py.before" "$ROOT/10_scripts/worker_identity_selfupdate_immunity.py.new"
mv -f "$ROOT/06_services/cloud-hub-api/main.py.new" "$ROOT/06_services/cloud-hub-api/main.py"
mv -f "$ROOT/10_scripts/daily_report_v6.py.new" "$ROOT/10_scripts/daily_report_v6.py"
mv -f "$ROOT/10_scripts/worker_identity_selfupdate_immunity.py.new" "$ROOT/10_scripts/worker_identity_selfupdate_immunity.py"
systemctl restart cloud-hub-api.service cloud-hub-api-tls.service
printf 'rollback=PASS\\n'
'''
(FINAL / "rollback.sh").write_text(rollback, encoding="utf-8")
os.chmod(FINAL / "rollback.sh", 0o750)
(FINAL / "DRY_RUN.json").write_text(
    json.dumps(
        {
            "kind": "DRY_RUN",
            "scope": manifest["scope"],
            "created_at_utc": created,
            "targets": list(manifest["current_targets"]),
            "preimages": list(manifest["preimages"]),
            "action": "restore only source preimages and restart API/TLS",
            "guard": "rollback refuses to overwrite if any target SHA differs from the published current hash",
            "trade_boundary": "no trading, forward dry-run, live_small, funds, or API keys",
        },
        ensure_ascii=False,
        indent=2,
    )
    + "\n",
    encoding="utf-8",
)
for path in sorted(FINAL.iterdir()):
    if path.name == "SHA256SUMS":
        continue
with (FINAL / "SHA256SUMS").open("w", encoding="utf-8") as handle:
    for path in sorted(FINAL.iterdir()):
        if path.name != "SHA256SUMS":
            handle.write(f"{sha(path)}  {path.name}\n")
print(json.dumps(manifest, ensure_ascii=False, indent=2))
