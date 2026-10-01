#!/usr/bin/env python3
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
out = ROOT / "08_backups" / f"CODEX-OFFICIAL-CLEANUP-{stamp}"
(out / "preimage").mkdir(parents=True, exist_ok=False)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run(args: list[str]) -> dict:
    result = subprocess.run(args, text=True, capture_output=True, check=False)
    return {
        "args": args,
        "returncode": result.returncode,
        "stdout": result.stdout.strip()[-4000:],
        "stderr": result.stderr.strip()[-2000:],
    }


paths = [
    ROOT / "06_services/hermes/hermes-agent",
    ROOT / "06_services/hermes/hermes-agent-v0.20.2-20260817T042800Z",
    ROOT / "06_services/hermes/hermes-agent-v0.20.1-20260816T061700Z",
    ROOT / "06_services/freqtrade/venv",
    ROOT / "06_services/freqtrade/venv-2026.7-20260801T170712Z",
    ROOT / "06_services/freqtrade/venv-2026.6-pre20260801T170712Z",
    ROOT / "09_configs/hermes/config.yaml",
    ROOT / "09_configs/hermes/state.db",
    ROOT / "11_packages/local-worker-client_windows_v1.zip",
    ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
]
items = []
for path in paths:
    item = {
        "path": str(path),
        "exists": path.exists(),
        "is_symlink": path.is_symlink(),
        "target": os.readlink(path) if path.is_symlink() else None,
    }
    if path.exists() and path.is_file() and not path.is_symlink():
        item.update({"size_bytes": path.stat().st_size, "sha256": sha(path)})
    items.append(item)

dry_run = {
    "event": "DRY_RUN",
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "scope": "official_hermes_v0204_freqtrade_2027_path_reconciliation_and_safe_cleanup",
    "targets": [
        str(ROOT / "06_services/hermes/hermes-agent"),
        str(ROOT / "06_services/freqtrade/venv"),
    ],
    "planned_actions": [
        "stage official NousResearch/hermes-agent tag v2026.8.18 at commit e624e9fde561e1add9388384012b295fde669ade",
        "create isolated Hermes runtime and run version/help/doctor/gateway compatibility smoke before switch",
        "atomically switch hermes-agent symlink only after staged smoke",
        "restart Hermes dashboard/gateway in a controlled window and verify QuantFabric consumers",
        "create Freqtrade venv symlink to already-installed official 2026.7 only if no active venv exists",
        "refresh DeepSeek v7 pricing snapshot from official source and run no-model-call router smoke",
        "retain v0.20.2, Freqtrade 2026.6 and active rollback points until post-switch acceptance",
    ],
    "abort_conditions": [
        "official tag/commit/source hash mismatch",
        "staged Hermes version/help/doctor smoke failure",
        "service restart or gateway health regression",
        "active worker identity, task ledger, evidence chain or trading gates change",
        "Freqtrade 2026.7 read-only smoke failure",
        "DeepSeek official pricing schema parse failure",
    ],
    "safety": {
        "trade": False,
        "forward": False,
        "live_small": False,
        "real_trade": False,
        "api_keys": False,
        "active_root_change": False,
    },
    "preimage_items": items,
    "disk_before": run(["df", "-h", str(ROOT)]),
    "inode_before": run(["df", "-i", str(ROOT)]),
    "service_before": run([
        "systemctl", "is-active", "cloud-hub-api", "cloud-hub-api-tls",
        "cloud-hub-worker-transport-mux", "quant-fabric-self-operating-daemon",
        "hermes-gateway-cloud-hub", "hermes-dashboard-cloud-hub",
    ]),
    "hermes_before": run([str(ROOT / "06_services/hermes/hermes-agent/venv/bin/hermes"), "version"]),
    "freqtrade_2027_before": run([
        str(ROOT / "06_services/freqtrade/venv-2026.7-20260801T170712Z/bin/python"),
        "-c", "import freqtrade,ccxt; print(freqtrade.__version__,ccxt.__version__)",
    ]),
}
(out / "preimage/DRY_RUN.json").write_text(
    json.dumps(dry_run, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
(out / "preimage/SHA256SUMS.before").write_text(
    "\n".join(
        f"{item['sha256']}  {item['path']}"
        for item in items
        if item.get("sha256")
    ) + "\n",
    encoding="utf-8",
)
print(json.dumps({
    "preimage_dir": str(out),
    "dry_run": str(out / "preimage/DRY_RUN.json"),
    "hermes_before": dry_run["hermes_before"],
    "freqtrade_2027_before": dry_run["freqtrade_2027_before"],
}, ensure_ascii=False, sort_keys=True))
