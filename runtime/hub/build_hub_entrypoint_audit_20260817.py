#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports/hub_entrypoint_reconciliation_20260817.json"
ENTRY = ROOT / "06_services/hermes/hermes-agent/hermes"
SYMLINK = ROOT / "06_services/hermes/hermes-agent"
TOPOLOGY = ROOT / "09_configs/quant_fabric_topology_v1.json"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def show(unit: str) -> dict:
    out = subprocess.run(["systemctl", "show", unit, "-p", "ExecStart", "-p", "FragmentPath", "-p", "NRestarts", "-p", "ActiveEnterTimestamp"], capture_output=True, text=True, check=False).stdout
    return {"unit": unit, "show": out.strip().splitlines(), "active": subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, check=False).stdout.strip()}


def main() -> None:
    topology = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
    units = [
        "cloud-hub-api-tls.service",
        "cloud-hub-api.service",
        "cloud-hub-worker-transport-mux.service",
        "hermes-dashboard-cloud-hub.service",
        "hermes-gateway-cloud-hub.service",
        "quant-fabric-self-operating-daemon.service",
        "crond.service",
    ]
    active_ref_files = []
    for root in [Path("/etc/systemd/system"), Path("/etc/cron.d"), Path("/etc/cron.daily"), Path("/etc/cron.hourly")]:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            try: text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError: continue
            if "hermes-agent/hermes" in text or "hermes-agent-v0.19.1" in text:
                active_ref_files.append(str(path))
    cli = SYMLINK / "venv/bin/hermes"
    version = subprocess.run([str(cli), "--version"], capture_output=True, text=True, check=False).stdout.strip()
    entry_is_symlink = ENTRY.is_symlink()
    entry_readlink = os.readlink(ENTRY) if entry_is_symlink else None
    entry_resolved = ENTRY.resolve()
    entry_kind = "venv_cli_symlink" if entry_is_symlink else "official_tracked_source_helper"
    current = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "canonical_owner": topology.get("canonical_owner"),
        "active_topology": topology.get("active_worker_nodes", []),
        "retired_topology": topology.get("retired_worker_nodes", []),
        "hermes_symlink": {"path": str(SYMLINK), "resolved": str(SYMLINK.resolve())},
        "top_level_entrypoint": {
            "path": str(ENTRY),
            "is_symlink": entry_is_symlink,
            "readlink": entry_readlink,
            "resolved": str(entry_resolved),
            "resolved_sha256": digest(entry_resolved),
            "entry_kind": entry_kind,
            "active_invocation": str(cli),
            "direct_invocation_policy": "USE_VENV_CLI; TOP_LEVEL_TRACKED_FILE_IS_NOT_AN_ACTIVE_SERVICE_ENTRYPOINT",
        },
        "version_probe": version,
        "active_service_refs_to_legacy_entry": active_ref_files,
        "active_service_health": [show(unit) for unit in units],
        "historical_legacy_refs": [
            str(ROOT / "09_configs/hermes/scripts/hermes_upgrade4.py"),
            str(ROOT / "09_configs/hermes/scripts/reconcile.py"),
            str(ROOT / "10_scripts/rollback_hub_topology_hermes_20260816.sh"),
        ],
        "decision": "UNIQUE_ACTIVE_HERMES_VENV_ENTRYPOINT; OFFICIAL_TRACKED_HELPER_RETAINED; HISTORICAL_REFS_RETAINED_FOR_AUDIT_ONLY",
        "legacy_active_path_closed": not active_ref_files,
    }
    REPORT.write_text(json.dumps(current, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(current, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
