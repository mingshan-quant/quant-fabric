#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Non-destructive rollback completeness and restore-drill audit."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/stage5_network_closure_20260627T143417CST"
REPORT = ROOT / "04_reports/stage5_network_closure_rollback_audit_latest.json"
MARKDOWN = ROOT / "04_reports/STAGE5-NETWORK-CLOSURE-ROLLBACK-FULL-20260627.md"
MANIFEST = (
    ROOT
    / "04_reports/STAGE5-NETWORK-CLOSURE-ROLLBACK-MANIFEST-20260627.json"
)
PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"
MODIFIED = {
    "observer_candidate_bridge.py": ROOT / "10_scripts/observer_candidate_bridge.py",
    "evidence_index_parameter_matrix_absorber.py": ROOT
    / "10_scripts/evidence_index_parameter_matrix_absorber.py",
    "daily_report.sh": ROOT / "10_scripts/daily_report.sh",
    "daily_control_plane.py": ROOT / "10_scripts/daily_control_plane.py",
}
NEW_FILES = [
    ROOT / "10_scripts/bnb_capability_network_audit.py",
    ROOT / "10_scripts/ledger_reader_audit.py",
    ROOT / "09_configs/schemas/bnb_research_matrix_task_v1.schema.json",
]


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_command(command):
    result = subprocess.run(
        command, text=True, capture_output=True, check=False, timeout=30
    )
    return {
        "command": command,
        "returncode": result.returncode,
        "stdout_tail": result.stdout[-500:],
        "stderr_tail": result.stderr[-500:],
    }


inventory = []
for name, production in MODIFIED.items():
    backup = BACKUP / name
    inventory.append(
        {
            "role": "restore_source",
            "name": name,
            "backup_path": str(backup),
            "backup_exists": backup.is_file(),
            "backup_size": backup.stat().st_size if backup.is_file() else None,
            "backup_sha256": sha256(backup) if backup.is_file() else None,
            "production_path": str(production),
            "production_sha256": sha256(production)
            if production.is_file()
            else None,
            "distinct_from_production": (
                sha256(backup) != sha256(production)
                if backup.is_file() and production.is_file()
                else None
            ),
        }
    )

drills = []
with tempfile.TemporaryDirectory(prefix="qf-rollback-drill-") as tmp:
    stage = Path(tmp)
    for row in inventory:
        if not row["backup_exists"]:
            continue
        target = stage / row["name"]
        shutil.copy2(row["backup_path"], target)
        if target.suffix == ".py":
            drills.append(check_command([str(PYTHON), "-m", "py_compile", str(target)]))
        elif target.suffix == ".sh":
            drills.append(check_command(["bash", "-n", str(target)]))

remove_actions = [
    {
        "role": "remove_on_rollback",
        "path": str(path),
        "currently_exists": path.exists(),
        "content_backup_required": False,
        "reason": "file did not exist before this patch; rollback removes it",
    }
    for path in NEW_FILES
]
restore_ok = len(inventory) == 4 and all(
    row["backup_exists"] and row["backup_sha256"] for row in inventory
)
drill_ok = len(drills) == 4 and all(row["returncode"] == 0 for row in drills)
remove_plan_ok = all(row["currently_exists"] for row in remove_actions)
status = "FULL" if restore_ok and drill_ok and remove_plan_ok else "PARTIAL"
report = {
    "event": "rollback_integrity_audit",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "patch_id": "stage5_bnb_l02_network_closure_20260627",
    "status": status,
    "non_destructive": True,
    "production_files_overwritten": False,
    "restore_sources": inventory,
    "remove_actions": remove_actions,
    "restore_drills": drills,
    "stub_classification": {
        "path": str(BACKUP / "bnb_capability_network_audit.py"),
        "role": "reference_only_not_restore_source",
        "rollback_action": "remove production new file; do not restore stub",
    },
    "ledger_policy": "append-only records remain and are superseded, never deleted",
    "supersedes_manifest_id": "stage5_bnb_l02_network_closure_20260627_repair1",
}
REPORT.write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
manifest = dict(report)
manifest.update(
    {
        "event": "rollback_manifest",
        "manifest_id": "stage5_network_closure_rollback_full_20260627",
        "audit_report": str(REPORT),
        "restore_command_policy": "copy four restore sources to production paths, remove three new paths, compile, restart only affected services, smoke observer and daily report",
    }
)
MANIFEST.write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
lines = [
    "# Stage5 Network Closure Rollback Audit",
    "",
    "- Status: `%s`" % status,
    "- Non-destructive drill: `%s`" % drill_ok,
    "- Restore sources: `%s/4`" % sum(row["backup_exists"] for row in inventory),
    "- Remove-on-rollback files: `%s/3`" % sum(row["currently_exists"] for row in remove_actions),
    "- Production overwritten during drill: `false`",
    "- Ledger policy: append-only records are retained and superseded.",
    "",
    "The small `bnb_capability_network_audit.py` file in the backup directory is a reference stub, not a restore source. The production file is new in this patch, so the correct rollback action is removal.",
]
MARKDOWN.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False))
