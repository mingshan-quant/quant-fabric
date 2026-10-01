#!/usr/bin/env python3
"""Emit a read-only V8 toolchain and runtime value audit on cloud-hub-01."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
EVIDENCE = ROOT / "03_evidence" / "inbox"
LEDGERS = ROOT / "14_ledgers"


def load(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def sha(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def cmd(args: list[str], timeout: int = 30) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or r.stderr).strip()
    except Exception as exc:
        return f"ERROR:{type(exc).__name__}"


def service_states(names: list[str]) -> dict[str, str]:
    return {name: cmd(["systemctl", "is-active", name]) for name in names}


def find_values(obj: Any, needles: tuple[str, ...], found: list[dict[str, Any]], path: str = "$") -> None:
    if len(found) >= 30:
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            key_path = f"{path}.{key}"
            if any(n in str(key).lower() for n in needles):
                if isinstance(value, (str, int, float, bool)) or value is None:
                    found.append({"path": key_path, "value": value})
            find_values(value, needles, found, key_path)
    elif isinstance(obj, list):
        for idx, value in enumerate(obj[:200]):
            find_values(value, needles, found, f"{path}[{idx}]")


def main() -> int:
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    root_pointer = ROOT / "00_root_seed" / "current_root_package.json"
    root_text = ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v8.txt"
    node_state_path = LEDGERS / "latest_node_state.json"
    node_state = load(node_state_path, {}) or {}
    live_worker = ((node_state.get("workers") or {}).get("local-01") or {})
    root = load(root_pointer, {}) or {}
    frontend = load(REPORTS / "strategy_research_frontend_latest.json", {}) or {}
    compiler = load(REPORTS / "research_opportunity_compiler_latest.json", {}) or {}
    gates = load(LEDGERS / "level_gate_v2.json", {}) or {}
    next_actions = load(REPORTS / "next_actions.json", {}) or {}
    usage = load(REPORTS / "model_actual_usage_reconcile_latest.json", {}) or {}
    durable = load(LEDGERS / "durable_worker_autonomy_state.json", {}) or {}

    hermes_link = ROOT / "06_services" / "hermes" / "hermes-agent"
    hermes_target = Path(os.path.realpath(hermes_link))
    hermes_release = {
        "official_repo": "https://github.com/NousResearch/hermes-agent",
        "official_release_url": "https://github.com/NousResearch/hermes-agent/releases/tag/v2026.8.19",
        "official_tag": "v2026.8.19",
        "official_version": "0.20.5",
        "official_commit": "fcbd1076a93841fa88855acce810e342a5b78101",
        "hub_target": str(hermes_target),
        "hub_git_head": cmd(["git", "-C", str(hermes_target), "rev-parse", "HEAD"]),
        "hub_git_describe": cmd(["git", "-C", str(hermes_target), "describe", "--tags", "--always"]),
        "runtime_version": cmd(["grep", "^version =", str(hermes_target / "pyproject.toml")]),
        "gateway_process": cmd(["bash", "-lc", "PID=$(systemctl show -p MainPID --value hermes-gateway-cloud-hub.service); tr '\\0' ' ' </proc/$PID/cmdline"]),
    }
    freqtrade_hub = cmd([str(ROOT / "06_services/freqtrade/venv-2026.7-20260801T170712Z/bin/freqtrade"), "--version"])
    local_evidence = sorted(EVIDENCE.glob("*local-01*"), key=lambda p: p.stat().st_mtime, reverse=True)
    deepseek_evidence = next((p for p in local_evidence if "deepseek_harness_real_research" in p.name), None)
    deepseek_doc = load(deepseek_evidence, {}) if deepseek_evidence else {}
    deepseek_obs: list[dict[str, Any]] = []
    find_values(deepseek_doc, ("usage", "token", "cost", "artifact", "lineage", "research", "abstain"), deepseek_obs)

    report: dict[str, Any] = {
        "event": "v8_toolchain_global_optimum_audit",
        "schema_version": "v8-toolchain-audit-v1",
        "fact_cutoff_utc": now.isoformat(),
        "active_root": {
            "version": root.get("version"),
            "revision": root.get("revision"),
            "pointer_path": str(root_pointer),
            "pointer_sha256": sha(root_pointer),
            "root_text_path": str(root_text),
            "root_text_sha256": sha(root_text),
            "active_topology": root.get("active_topology"),
            "canonical_owner": root.get("canonical_owner"),
            "root_snapshot_worker_identity": root.get("worker_identity"),
            "live_worker_identity_source": str(node_state_path),
        },
        "live_worker": {
            "node_id": "local-01",
            "worker_version": live_worker.get("worker_version"),
            "package_hash": live_worker.get("package_hash"),
            "source_hash": live_worker.get("source_hash"),
            "runtime_source_hash": live_worker.get("runtime_source_hash"),
            "manifest_identity_hash": live_worker.get("manifest_identity_hash"),
            "runtime_instance_id": live_worker.get("runtime_instance_id"),
            "startup_owner": live_worker.get("startup_owner"),
            "canonical_authoritative": live_worker.get("canonical_authoritative"),
            "capability_count": len(live_worker.get("capabilities") or []),
            "deepseek_capabilities": [c for c in live_worker.get("capabilities") or [] if "deepseek" in c],
            "current_task": live_worker.get("current_task"),
            "heartbeat_timestamp": live_worker.get("timestamp"),
            "latest_transport_observation": node_state.get("workers", {}).get("local-01", {}).get("latest_transport_observation"),
        },
        "official_toolchain": {
            "hermes": hermes_release,
            "freqtrade": {
                "official_release_url": "https://github.com/freqtrade/freqtrade/releases/tag/2026.7",
                "official_tag": "2026.7",
                "official_commit": "52bc96f",
                "hub_runtime": freqtrade_hub.splitlines()[-1] if freqtrade_hub else "",
                "decision": "RETAIN_NO_UPGRADE",
            },
            "deepseek_harness": {
                "official_repo": "https://github.com/deepseek-ai/deepseek-harness",
                "official_release_url": "https://github.com/deepseek-ai/deepseek-harness/releases",
                "latest_official_release": "v0.1.1-rc.2",
                "latest_release_commit": "b150a55",
                "release_channel": "PRE_RELEASE",
                "hub_direct_install": False,
                "decision": "RETAIN_AS_LOCAL01_FORMAL_CAPABILITY_NO_HUB_INSTALL",
                "latest_formal_evidence": str(deepseek_evidence) if deepseek_evidence else None,
                "observed_fields": deepseek_obs[:20],
            },
            "codex": {
                "decision": "CONTROL_PLANE_ONLY_NO_REMOTE_RUNTIME_DEPENDENCY",
            },
        },
        "architecture_decision": {
            "decision": "KEEP_MINIMAL_TWO_NODE_STACK",
            "hub": ["canonical transaction core", "scheduler/governor", "evidence absorption", "risk and trading gates", "light control-plane observability"],
            "local01": ["formal worker", "Freqtrade heavy data/backtest", "DeepSeek Harness research capability"],
            "new_frameworks_added": [],
            "candidate_frameworks_not_added": ["VectorBT", "Polars", "DuckDB", "Qlib", "RD-Agent", "NautilusTrader", "OpenTelemetry", "SLSA", "second database owner"],
            "reason": "Current binding constraints are external futures egress and research input eligibility, not Hub compute or missing backtest framework; adding a second fact plane would increase cost and proof burden without independent evidence gain.",
        },
        "research_state": {
            "frontend_generated_at": frontend.get("generated_at"),
            "frontend_status": frontend.get("status"),
            "frontend_wait_reason": frontend.get("wait_reason"),
            "compiler_generated_at": compiler.get("generated_at"),
            "compiler_status": compiler.get("status"),
            "compiler_selected_count": sum(1 for c in compiler.get("cards", []) if c.get("selected")),
            "canonical_next_action_posture": next_actions.get("next_action"),
            "canonical_next_action_posture_reason": next_actions.get("reason"),
            "execution_blocker": "local01_binance_futures_egress_timeout",
            "next_action_semantics": "posture and execution blocker are separate layers; do not collapse them into a false single cause",
        },
        "trading_gates": {
            "level": gates.get("current_level"),
            "next_gate": gates.get("next_gate"),
            "verified_positive": gates.get("verified_positive"),
            "forward_candidate": gates.get("forward_candidate"),
            "live_small": gates.get("live_small_readiness"),
            "independent_oos_verdict": gates.get("independent_oos_evidence"),
        },
        "resource_state": {
            "disk": cmd(["df", "-h", "/"]),
            "memory": cmd(["free", "-h"]),
            "load": cmd(["uptime"]),
            "hermes_trees": cmd(["bash", "-lc", "du -sh /opt/quant-fabric/06_services/hermes/hermes-agent-v* 2>/dev/null"]),
            "hermes_state_db_bytes": (ROOT / "09_configs/hermes/state.db").stat().st_size if (ROOT / "09_configs/hermes/state.db").exists() else None,
        },
        "upgrade_and_rollback": {
            "upgrade_report": "/opt/quant-fabric/04_reports/hermes_official_patch_upgrade_20260822T045623Z.json",
            "upgrade_report_sha256": sha(REPORTS / "hermes_official_patch_upgrade_20260822T045623Z.json"),
            "preimage_backup": "/opt/quant-fabric/08_backups/hermes_v0205_upgrade_20260822T045623Z",
            "rollback_tree": "/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.4-20260818T143500Z",
            "cleanup_correction": "/opt/quant-fabric/08_backups/hermes_upgrade_cleanup_20260822T050000Z/correction.json",
            "cleanup_correction_sha256": sha(Path("/opt/quant-fabric/08_backups/hermes_upgrade_cleanup_20260822T050000Z/correction.json")),
        },
        "service_health": service_states([
            "cloud-hub-api.service",
            "cloud-hub-api-tls.service",
            "cloud-hub-worker-transport-mux.service",
            "hermes-gateway-cloud-hub.service",
            "hermes-dashboard-cloud-hub.service",
            "quant-fabric-self-operating-daemon.service",
        ]),
        "canonical_boundary": {
            "active_root_changed": False,
            "trading_gates_changed": False,
            "local01_changed_directly": False,
            "canonical_acceptance_required": True,
            "report_is_evidence_not_self_acceptance": True,
        },
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    report_path = REPORTS / f"v8_toolchain_global_optimum_audit_{stamp}.json"
    evidence_path = EVIDENCE / f"{stamp}_cloud-hub-01_v8_toolchain_global_optimum_audit.json"
    report_path.write_text(payload)
    evidence_path.write_text(payload)
    print(json.dumps({"report": str(report_path), "evidence": str(evidence_path), "sha256": sha(report_path), "bytes": len(payload.encode())}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
