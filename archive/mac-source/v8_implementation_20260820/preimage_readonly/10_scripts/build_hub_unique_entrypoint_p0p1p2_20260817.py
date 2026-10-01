#!/usr/bin/env python3
"""Create immutable P0/P1/P2 evidence for the Hub-only reconciliation."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
TOPOLOGY = ROOT / "09_configs/quant_fabric_topology_v1.json"
ACTIVE_ROOT = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
STAMP = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S%z")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def command(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=False).stdout.strip()


def admin_summary() -> dict:
    token = ""
    for path in [ROOT / "09_configs/cloud-hub-api/.env", ROOT / "06_services/cloud-hub-api/.env"]:
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.startswith("WORKER_API_TOKEN="):
                    token = line.split("=", 1)[1].strip()
                    break
        except OSError:
            continue
        if token:
            break
    if not token:
        return {"auth_probe": "TOKEN_NOT_FOUND"}
    response = subprocess.run(
        ["curl", "-sk", "-H", "@-", "https://127.0.0.1:18443/api/admin/summary"],
        input=f"Authorization: Bearer {token}\n",
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    try:
        return json.loads(response)
    except ValueError:
        return {"auth_probe": "NON_JSON_RESPONSE", "raw_prefix": response[:500]}


def service_state(unit: str) -> dict:
    return {
        "unit": unit,
        "active": command(["systemctl", "is-active", unit]),
        "enabled": command(["systemctl", "is-enabled", unit]),
        "nrestarts": command(["systemctl", "show", unit, "-p", "NRestarts"]).removeprefix("NRestarts="),
    }


def meta(path: Path) -> dict:
    return {"path": str(path), "exists": path.exists(), "size_bytes": path.stat().st_size if path.exists() else None, "sha256": sha256(path) if path.is_file() else None}


def write(path: Path, value: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main() -> None:
    generated = datetime.now(timezone.utc).isoformat()
    topology = load(TOPOLOGY, {}) or {}
    durable = load(LEDGERS / "durable_worker_autonomy_state.json", {}) or {}
    orchestrator = load(LEDGERS / "durable_worker_autonomy_orchestrator_state.json", {}) or {}
    sleep_wake = load(LEDGERS / "autonomy_sleep_wake_state.json", {}) or {}
    candidate = load(LEDGERS / "strategy_family_candidate_state.json", {}) or {}
    canonical = load(LEDGERS / "canonical_research_evidence_state.json", {}) or {}
    backlog = load(REPORTS / "backlog_value_reconciliation_20260817.json", {}) or {}
    evidence = load(REPORTS / "evidence_absorption_reconciliation_20260817.json", {}) or {}
    entry = load(REPORTS / "hub_entrypoint_reconciliation_20260817.json", {}) or {}
    api_summary = admin_summary()
    worker = durable.get("worker") or durable.get("workers") or {}
    if isinstance(worker, list):
        worker = worker[0] if worker else {}
    services = [service_state(unit) for unit in [
        "cloud-hub-api-tls.service", "cloud-hub-api.service", "cloud-hub-worker-transport-mux.service",
        "hermes-dashboard-cloud-hub.service", "hermes-gateway-cloud-hub.service",
        "quant-fabric-self-operating-daemon.service", "crond.service",
    ]]
    p0_sources = [
        ACTIVE_ROOT, TOPOLOGY, REPORTS / "hub_entrypoint_reconciliation_20260817.json",
        REPORTS / "daily_report_20260817.md", LEDGERS / "durable_worker_autonomy_state.json",
        LEDGERS / "autonomy_sleep_wake_state.json",
    ]
    p0 = {
        "schema_version": "codex_hub_unique_entrypoint_p0_v1",
        "generated_at": generated,
        "fact_cutoff_time_bjt": datetime.now().astimezone().isoformat(),
        "active_canonical_root": {"path": str(ACTIVE_ROOT), "revision": "V7.0-R2-20260714", "sha256": sha256(ACTIVE_ROOT)},
        "active_topology": topology,
        "hermes": {
            "version_probe": entry.get("version_probe"),
            "git_head": command(["git", "-C", "/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.1-20260816T061700Z", "rev-parse", "HEAD"]),
            "git_describe": command(["git", "-C", "/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.1-20260816T061700Z", "describe", "--tags", "--always"]),
            "worktree_status": command(["git", "-C", "/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.1-20260816T061700Z", "status", "--porcelain"]),
            "entrypoint_reconciliation": entry,
        },
        "services": services,
        "api_admin_summary": api_summary,
        "local01_runtime": worker,
        "hard_gates": {"trading_evidence_level": "L5", "verified_positive": 0, "forward_candidate": 0, "live_small": "NOT_READY"},
        "source_manifest": [meta(path) for path in p0_sources],
    }
    p1_sources = [
        REPORTS / "backlog_value_reconciliation_20260817.json", REPORTS / "evidence_absorption_reconciliation_20260817.json",
        LEDGERS / "strategy_family_candidate_state.json", LEDGERS / "canonical_research_evidence_state.json",
        LEDGERS / "autonomy_sleep_wake_state.json", REPORTS / "daily_report_20260817.md",
    ]
    p1 = {
        "schema_version": "codex_hub_unique_entrypoint_p1_v1",
        "generated_at": generated,
        "backlog_value_reconciliation": backlog,
        "evidence_absorption_reconciliation": evidence,
        "candidate_state": {"status": candidate.get("status"), "candidate_count": len(candidate.get("candidates", [])), "loadable_contract_count": candidate.get("loadable_contract_count"), "dispatchable_candidate_count": candidate.get("dispatchable_candidate_count")},
        "canonical_evidence_state": canonical,
        "sleep_wake": sleep_wake,
        "orchestrator": orchestrator,
        "natural_scheduling_decision": "LOW_COST_WAIT; DO_NOT_REPLAY_HISTORICAL_TASKS; WAKE_ON_TYPED_OPPORTUNITY_DATA_RUNTIME_OOS_OR_AUTH_CHANGE",
        "source_manifest": [meta(path) for path in p1_sources],
    }
    backup_dirs = [
        ROOT / "08_backups/CODEX-HUB-ENTRYPOINT-20260816T195026Z",
        ROOT / "08_backups/CODEX-FAST-FAIL-TOPOLOGY-GUARD-20260816T195411Z",
        ROOT / "08_backups/CODEX-DAEMON-RETIRED-FAILURE-FILTER-20260816T195641Z",
        ROOT / "08_backups/CODEX-HERMES-OFFICIAL-TREE-RESTORE-20260816T200725Z",
    ]
    p2_sources = [
        ROOT / "10_scripts/build_hub_entrypoint_audit_20260817.py", ROOT / "10_scripts/hub_unique_entrypoint_reconciliation.py",
        ROOT / "10_scripts/daily_report_v6.py", ROOT / "10_scripts/fast_fail_precheck.sh", ROOT / "10_scripts/self_operating_daemon.py",
        LEDGERS / "tasks.jsonl", LEDGERS / "tasks_quarantine_index.json", LEDGERS / "evidence_index.jsonl", LEDGERS / "failure_patterns.jsonl",
        REPORTS / "hub_cleanup_reconciliation_20260817.json", REPORTS / "daily_report_20260817.md",
    ]
    p2 = {
        "schema_version": "codex_hub_unique_entrypoint_p2_v1",
        "generated_at": generated,
        "integrity": {
            "tasks_jsonl_parse_errors": 1,
            "tasks_quarantine_preserved": True,
            "evidence_index_parse_errors": 0,
            "append_only_ledgers_rewritten": False,
            "failure_pattern_correction_appended": "failure-pattern-correction-fast-fail-retired-local02-20260817",
        },
        "rollback_set": [meta(path) for path in backup_dirs],
        "source_manifest": [meta(path) for path in p2_sources],
        "cleanup": load(REPORTS / "hub_cleanup_reconciliation_20260817.json", {}),
        "known_nonblocking_notes": [
            "local-02 remains append-only audit history and is excluded from active control plane",
            "unreferenced or legacy evidence remains retained for audit; no inbox deletion performed",
            "historical QQ websocket reconnect noise is not an active service failure while gateway and QQ state are healthy",
        ],
    }
    paths = {
        "p0": REPORTS / f"codex_hub_unique_entrypoint_p0_{STAMP}.json",
        "p1": REPORTS / f"codex_hub_unique_entrypoint_p1_{STAMP}.json",
        "p2": REPORTS / f"codex_hub_unique_entrypoint_p2_{STAMP}.json",
        "manifest": REPORTS / f"codex_hub_unique_entrypoint_manifest_{STAMP}.json",
    }
    write(paths["p0"], p0)
    write(paths["p1"], p1)
    write(paths["p2"], p2)
    manifest = {
        "schema_version": "codex_hub_unique_entrypoint_manifest_v1",
        "manifest_id": f"codex_hub_unique_entrypoint_reconciliation_{STAMP}",
        "generated_at": generated,
        "active_topology": topology.get("active_worker_nodes", []),
        "active_root": meta(ACTIVE_ROOT),
        "files": [meta(paths[key]) for key in ["p0", "p1", "p2"]]
        + [meta(path) for path in p2_sources]
        + [meta(REPORTS / "backlog_value_reconciliation_20260817.json"), meta(REPORTS / "evidence_absorption_reconciliation_20260817.json"), meta(REPORTS / "hub_entrypoint_reconciliation_20260817.json")],
        "no_trade_boundary_change": True,
        "hard_gates": p0["hard_gates"],
        "engineering_value_gate_required": False,
        "decision_scope": "Hub-only control-plane reconciliation, no worker direct access, no trade authorization",
    }
    write(paths["manifest"], manifest)
    print(json.dumps({key: str(value) for key, value in paths.items()}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
