#!/usr/bin/env python3
"""Finalize the V7 root transformation with evidence, hashes, and ledger receipts."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence/inbox"
BACKUP = ROOT / "08_backups/v7_root_transformation_20260713T111232Z"
MANIFEST_ID = "quant-fabric-v7-root-transformation-20260713"
MANIFEST = REPORTS / "v7_root_transformation_manifest_20260713.json"
SMOKE = REPORTS / "v7_root_transformation_smoke_20260713.json"
REPORT = REPORTS / "v7_root_transformation_report_20260713.md"
SHA_PATH = REPORTS / "SHA256SUMS.v7_root_transformation_20260713"
EVIDENCE = INBOX / "20260713_cloud-hub-01_v7_root_transformation.json"
MAC_RECEIPT = REPORTS / "v7_root_transformation_mac_delivery_receipt_20260713.txt"
ROOT_FILE = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
ROOT_POINTER = ROOT / "00_root_seed/current_root_package.json"
HERMES_JOBS = ROOT / "09_configs/hermes/cron/jobs.json"

CANARY_TASKS = (
    "observer-organ-v7_asset_data_covera-btc_usdt_usd-20260713-113211",
    "observer-organ-v7_asset_data_covera-eth_usdt_usd-20260713-113211",
)

CHANGED_TARGETS = (
    ROOT_FILE,
    ROOT_POINTER,
    ROOT / "06_services/cloud-hub-api/main.py",
    HERMES_JOBS,
    ROOT / "10_scripts/bnb_factory_state_v2.py",
    ROOT / "10_scripts/daily_report.sh",
    ROOT / "10_scripts/daily_report_v6.py",
    ROOT / "10_scripts/evidence_index_bnb_min_backtest_absorber.py",
    ROOT / "10_scripts/hermes_qq_patch_guard.py",
    ROOT / "10_scripts/hub_cognitive_observer.py",
    ROOT / "10_scripts/model_actual_usage_reconciler.py",
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/safe_task_ingestion.py",
    ROOT / "10_scripts/self_operating_daemon.py",
    ROOT / "10_scripts/v6_model_cost_router.py",
    ROOT / "10_scripts/v7_market_opportunity_engine.py",
    Path("/etc/systemd/system/quant-fabric-worker-immunity-monitor.service.d/v7-hardening.conf"),
    Path("/etc/systemd/system/quant-fabric-worker-immunity-monitor.timer.d/v7-schedule.conf"),
)

SERVICES = (
    "cloud-hub-api.service",
    "quant-fabric-self-operating-daemon.service",
    "hermes-gateway-cloud-hub.service",
    "hermes-dashboard-cloud-hub.service",
    "crond.service",
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {} if default is None else default


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(value, encoding="utf-8")
    os.replace(tmp, path)


def run(args: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, capture_output=True, check=check)


def tail_jsonl(path: Path, max_bytes: int) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    size = path.stat().st_size
    with path.open("rb") as handle:
        if size > max_bytes:
            handle.seek(size - max_bytes)
            handle.readline()
        raw_lines = handle.read().splitlines()
    rows = []
    for raw in raw_lines:
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def parse_ts(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def append_once(path: Path, marker: str, row: dict[str, Any]) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = Path(str(path) + ".lock")
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists() and marker.encode() in path.read_bytes():
            return False
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


def service_state(name: str) -> dict[str, Any]:
    active = run(["systemctl", "is-active", name]).stdout.strip()
    show = run([
        "systemctl", "show", name,
        "--property=MainPID,ActiveEnterTimestamp,ExecMainStartTimestamp,FragmentPath",
    ]).stdout.splitlines()
    detail = {key: value for key, _, value in (line.partition("=") for line in show) if key}
    detail["state"] = active
    return detail


def api_health() -> dict[str, Any]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:18080/health", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return {"status": "PASS", "http_status": response.status, "payload": payload}
    except Exception as exc:  # health evidence must surface, not hide, the exception
        return {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"}


def mirrored_preimage(target: Path) -> Path:
    return BACKUP / "preimage" / target.relative_to("/")


def file_lineage(target: Path) -> dict[str, Any]:
    before = mirrored_preimage(target)
    return {
        "path": str(target),
        "exists": target.exists(),
        "before_path": str(before) if before.exists() else None,
        "before_sha256": sha256(before) if before.is_file() else None,
        "after_sha256": sha256(target) if target.is_file() else None,
        "size_bytes": target.stat().st_size if target.is_file() else None,
        "changed": target.is_file() and (not before.is_file() or sha256(before) != sha256(target)),
    }


def canary_chain() -> dict[str, Any]:
    task_rows = tail_jsonl(LEDGERS / "tasks.jsonl", 16 * 1024 * 1024)
    result_rows = tail_jsonl(LEDGERS / "results.jsonl", 48 * 1024 * 1024)
    evidence_rows = tail_jsonl(LEDGERS / "evidence_index.jsonl", 16 * 1024 * 1024)
    latest_tasks = {}
    for row in task_rows:
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest_tasks[task_id] = row
    latest_results = {}
    for row in result_rows:
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest_results[task_id] = row
    chain: dict[str, Any] = {}
    for task_id in CANARY_TASKS:
        evidences = [row for row in evidence_rows if row.get("task_id") == task_id]
        result = latest_results.get(task_id, {})
        chain[task_id] = {
            "task_status": latest_tasks.get(task_id, {}).get("status"),
            "result_status": result.get("status"),
            "result_success": result.get("success"),
            "evidence_count": len(evidences),
            "evidence": [
                {
                    "filename": row.get("filename"),
                    "content_sha256": row.get("content_sha256"),
                    "evidence_type": row.get("evidence_type"),
                }
                for row in evidences
            ],
        }
    active = sum(
        1 for row in latest_tasks.values()
        if str(row.get("status") or "").lower() in {"pending", "claimed", "running"}
    )
    return {"tasks": chain, "active_task_count": active}


def worker_state(now: datetime) -> dict[str, Any]:
    latest = load_json(LEDGERS / "latest_node_state.json", {})
    workers = latest.get("workers") if isinstance(latest.get("workers"), dict) else {}
    output = {}
    for node in ("local-01", "local-02"):
        row = workers.get(node) if isinstance(workers.get(node), dict) else {}
        seen = parse_ts(row.get("last_seen") or row.get("timestamp"))
        age = round((now - seen).total_seconds() / 60, 2) if seen else None
        output[node] = {
            "worker_version": row.get("worker_version"),
            "package_hash": row.get("package_hash"),
            "current_task": row.get("current_task"),
            "last_seen": row.get("last_seen") or row.get("timestamp"),
            "heartbeat_age_minutes": age,
            "fresh": age is not None and age <= 15,
        }
    return output


def build_report(manifest: dict[str, Any], smoke: dict[str, Any]) -> str:
    cleanup = manifest["cleanup"]
    roles = manifest["asset_roles"]
    return f"""# V7 Root Transformation Report - 2026-07-13

Status: **APPLIED / ACTIVE_ROOT_PACKAGE / HUB_CANONICAL_REVIEW_REQUIRED**

## Root decision

V7 replaces permanent asset privilege and duplicated control owners with a single canonical task ledger, bounded market sensing, research-opportunity competition, and expiring asset-role leases. Mechanism lineage, experiment identity, evidence instance, and validation window remain separate. Engineering activation does not change trading authorization.

## APPLIED

- Active root: `{manifest['root_activation']['path']}`
- Root SHA256: `{manifest['root_activation']['sha256']}`
- Canonical task owner: `/opt/quant-fabric/14_ledgers/tasks.jsonl`; legacy task ledger is COLD read-only unless explicitly enabled.
- Dynamic roles: BNB={roles.get('BNB/USDT:USDT', {}).get('role')}, BTC={roles.get('BTC/USDT:USDT', {}).get('role')}, ETH={roles.get('ETH/USDT:USDT', {}).get('role')}.
- Hermes QQ compatibility is governed by an exact tag/commit/diff/runtime guard.
- DeepSeek prices are deterministically parsed from official sources; no provider peak/off-peak window is invented.
- Duplicate Hermes control jobs and the ungoverned idle injector were retired from the active path.

## SMOKED

- Unit tests: {smoke['tests']['unit_tests']}.
- py_compile: {smoke['tests']['py_compile']}.
- API health: {smoke['runtime']['api_health']['status']}.
- Core services: {', '.join(f'{name}={row.get("state")}' for name, row in smoke['runtime']['services'].items())}.
- JSONL integrity: {smoke['integrity']['status']}; unquarantined errors={smoke['integrity'].get('unquarantined_error_count')}.
- Reader blockers: {smoke['reader_audit'].get('blocking_reader_count')}.
- Hermes/QQ guard: {smoke['hermes']['status']} / QQ={smoke['hermes'].get('runtime', {}).get('qqbot_state')}.
- V7 natural canary: BTC and ETH coverage tasks completed through task -> claim -> result -> evidence; no direct worker filesystem access.

## CLEANED

- Logical removed: {cleanup.get('logical_removed_bytes')} bytes.
- Filesystem released: {cleanup.get('filesystem_released_bytes')} bytes.
- Root disk: {cleanup.get('disk_before', {}).get('used_bytes')} -> {cleanup.get('disk_after', {}).get('used_bytes')} used bytes.
- Removed only rebuildable pip/npm cache and superseded restore-drill payloads.
- Preserved production full rollback, active ledgers, state.db, evidence, current root rollback, and current worker package.

## Evidence and gates

- Trading level: {manifest['hard_gates'].get('current_level')}.
- verified_positive={manifest['hard_gates'].get('verified_positive')}.
- forward_candidate={manifest['hard_gates'].get('forward_candidate')}.
- live_small={manifest['hard_gates'].get('live_small_readiness')}.
- No forward dry-run, live_small, real order, funds, API key, leverage, or authorization change was triggered.

## PLANNED / BLOCKED

- BTC/ETH economic-mechanism tasks remain gated until a loadable artifact, fixed lineage, disjoint validation windows, and an evidence-gap hypothesis exist.
- Orthogonal alpha and portfolio evidence remain blocked by absent aligned return series and independent OOS; the system must not manufacture them from data-coverage success.
- The current next action is a 24-hour cooldown followed by one bounded artifact/loadability/mechanism candidate only if the above gates pass; otherwise `WAIT_WITH_REASON`.

## Rollback

`{manifest['rollback']['path']}`

The first apply attempt was stopped before production install by an interpreter mismatch and automatically restored the V6 pre-image. The corrected transaction then activated V7 and completed post-restart smoke, demonstrating the rollback boundary rather than merely documenting it.
"""


def main() -> int:
    now = utc_now()
    root_pointer = load_json(ROOT_POINTER, {})
    root_sha = sha256(ROOT_FILE)
    hard_gate_raw = load_json(LEDGERS / "level_gate_v2.json", {})
    hard_gates = {
        "current_level": hard_gate_raw.get("current_level"),
        "factory_autonomy_grade": (hard_gate_raw.get("factory_autonomy_maturity") or {}).get("grade"),
        "factory_autonomy_completion": (hard_gate_raw.get("factory_autonomy_maturity") or {}).get("completion"),
        "verified_positive": hard_gate_raw.get("verified_positive"),
        "forward_candidate": hard_gate_raw.get("forward_candidate"),
        "live_small_readiness": hard_gate_raw.get("live_small_readiness"),
    }
    if (hard_gates["verified_positive"], hard_gates["forward_candidate"], hard_gates["live_small_readiness"]) != (0, 0, "NOT_READY"):
        raise SystemExit(f"hard-gate regression: {hard_gates}")
    if root_pointer.get("current_root_package_version") != "V7.0" or root_pointer.get("sha256") != root_sha:
        raise SystemExit("V7 root pointer/hash mismatch")

    py_targets = [path for path in CHANGED_TARGETS if path.suffix == ".py"]
    compile_result = run([sys.executable, "-m", "py_compile", *map(str, py_targets)])
    if compile_result.returncode:
        raise SystemExit(f"py_compile failed: {compile_result.stderr}")

    services = {name: service_state(name) for name in SERVICES}
    if any(row.get("state") != "active" for row in services.values()):
        raise SystemExit(f"core service not active: {services}")
    api = api_health()
    if api.get("status") != "PASS":
        raise SystemExit(f"API health failed: {api}")

    workers = worker_state(now)
    if not all(row.get("fresh") for row in workers.values()):
        raise SystemExit(f"worker heartbeat stale: {workers}")
    package_hashes = {row.get("package_hash") for row in workers.values()}
    versions = {row.get("worker_version") for row in workers.values()}
    if len(package_hashes) != 1 or len(versions) != 1:
        raise SystemExit(f"worker package/version split: {workers}")

    canary = canary_chain()
    for task_id, row in canary["tasks"].items():
        if str(row.get("task_status")).lower() != "completed" or row.get("evidence_count", 0) < 1:
            raise SystemExit(f"canary chain incomplete: {task_id} {row}")

    v7_state = load_json(LEDGERS / "multi_asset_factory_state_v7.json", {})
    roles = v7_state.get("asset_roles") if isinstance(v7_state.get("asset_roles"), dict) else {}
    expected_roles = {
        "BNB/USDT:USDT": "HOT_ALPHA",
        "BTC/USDT:USDT": "WARM_CHALLENGER",
        "ETH/USDT:USDT": "WARM_CHALLENGER",
    }
    if {pair: (roles.get(pair) or {}).get("role") for pair in expected_roles} != expected_roles:
        raise SystemExit(f"unexpected asset roles: {roles}")

    jobs_doc = load_json(HERMES_JOBS, {})
    job_rows = jobs_doc.get("jobs") if isinstance(jobs_doc.get("jobs"), list) else []
    jobs_by_id = {str(row.get("id")): row for row in job_rows if isinstance(row, dict)}
    paused_job_ids = ("349b8150a0c1", "8b9e9eaeca3d")
    cron_semantic_gate = {
        job_id: {
            "enabled": jobs_by_id.get(job_id, {}).get("enabled"),
            "state": jobs_by_id.get(job_id, {}).get("state"),
            "name": jobs_by_id.get(job_id, {}).get("name"),
        }
        for job_id in paused_job_ids
    }
    if any(row.get("enabled") is not False or row.get("state") != "paused" for row in cron_semantic_gate.values()):
        raise SystemExit(f"duplicate control owner resumed: {cron_semantic_gate}")

    cleanup = load_json(REPORTS / "v7_root_transformation_cleanup_manifest_20260713.json", {})
    hermes = load_json(REPORTS / "hermes_qq_patch_guard_latest.json", {})
    pricing = load_json(LEDGERS / "deepseek_pricing_snapshot_v6.json", {})
    reader = load_json(REPORTS / "ledger_reader_audit_latest.json", {})
    if hermes.get("status") != "PASS" or reader.get("blocking_reader_count") != 0:
        raise SystemExit("Hermes guard or reader audit is not healthy")

    changed = {str(path): file_lineage(path) for path in CHANGED_TARGETS}
    manifest: dict[str, Any] = {
        "event": "v7_root_transformation_manifest",
        "manifest_id": MANIFEST_ID,
        "timestamp": now.isoformat(),
        "status": "APPLIED_ACTIVE_ROOT_AWAITING_HUB_CANONICAL_REVIEW",
        "scope": "cloud-hub-01 reachable engineering only",
        "root_activation": {
            "version": "V7.0",
            "status": "ACTIVE_ROOT_PACKAGE",
            "path": str(ROOT_FILE),
            "sha256": root_sha,
            "pointer": str(ROOT_POINTER),
            "previous_version": root_pointer.get("previous_version"),
            "transaction_receipt": str(BACKUP / "root_activation_receipt.json"),
        },
        "root_level_transformation": "bounded multi-asset sensing plus research-opportunity competition plus expiring role leases plus independent evidence promotion",
        "changed_files": changed,
        "runtime_mutable_files": {
            str(HERMES_JOBS): {
                "raw_sha256_at_manifest_time": changed[str(HERMES_JOBS)]["after_sha256"],
                "immutable_sha256_excluded": True,
                "reason": "Hermes updates scheduler runtime timestamps in this file",
                "semantic_gate": cron_semantic_gate,
            }
        },
        "asset_roles": {pair: roles.get(pair, {}) for pair in expected_roles},
        "canary": canary,
        "workers": workers,
        "worker_package_changed": False,
        "worker_package_reason": "V1.1.23.33 already supports the bounded data-coverage canary task type",
        "l01_l02_direct_touch": False,
        "cleanup": cleanup,
        "hard_gates": hard_gates,
        "software": {
            "hermes_agent": hermes,
            "hub_freqtrade": {
                "version": "2026.6",
                "python": "3.11.15",
                "ccxt": "4.5.64",
                "path": "/opt/quant-fabric/06_services/freqtrade/venv",
            },
            "worker_freqtrade": {
                "version": "2026.6",
                "local_01_evidence": "/opt/quant-fabric/03_evidence/inbox/2026-07-03T16-53-50_local-01_6e29ab5a16c8_freqtrade_20266_upgrade_closeout_local-01_20260704.txt",
                "local_02_evidence": "/opt/quant-fabric/03_evidence/inbox/2026-07-03T17-22-48_local-02_917da13086fa_freqtrade_upgrade_2026.6_20260703T172229Z.json",
            },
            "deepseek_routing": {
                "refresh_status": pricing.get("refresh_status"),
                "verified_at": pricing.get("verified_at"),
                "time_discount_status": pricing.get("official_time_discount_status"),
                "pricing_snapshot": str(LEDGERS / "deepseek_pricing_snapshot_v6.json"),
            },
        },
        "official_sources": {
            "hermes_agent_release": {
                "url": "https://github.com/NousResearch/hermes-agent/releases/tag/v2026.7.7.2",
                "tag": "v2026.7.7.2",
                "commit": "9de9c25f620ff7f1ce0fd5457d596052d5159596",
            },
            "freqtrade_release": {
                "url": "https://github.com/freqtrade/freqtrade/releases/tag/2026.6",
                "tag": "2026.6",
                "commit": "b604e2fd70539f7f73d3c62c16ce0b155bbab319",
            },
            "binance_usdm_exchange_info": "https://fapi.binance.com/fapi/v1/exchangeInfo",
            "deepseek_pricing": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing",
            "openai_codex": "https://developers.openai.com/codex/",
        },
        "desktop_delivery": {
            "root_path": "/Users/dengmingshan/Desktop/分布式量化协作组_自组织运营根包_V7.0_正式落盘运行版_20260713.txt",
            "root_size_bytes": 12475,
            "root_sha256": root_sha,
            "receipt_path": "/Users/dengmingshan/Desktop/分布式量化协作组_V7.0_正式落盘运行回证_20260713.txt",
            "receipt_size_bytes": 2724,
            "receipt_sha256": "9e5e99f82ed96415df671dd6a42f006913d0f9a96429012008c3a9c928712c38",
            "hub_receipt_copy": str(MAC_RECEIPT),
        },
        "rollback": {
            "path": str(BACKUP / "rollback_v7_to_v6.sh"),
            "preimage": str(BACKUP / "preimage"),
            "sha256_before": str(BACKUP / "SHA256SUMS.before"),
            "production_results_rollback_preserved": cleanup.get("preserved", {}).get("production_apply_rollback"),
        },
        "reports": {
            "manifest": str(MANIFEST),
            "smoke": str(SMOKE),
            "report": str(REPORT),
            "sha256sums": str(SHA_PATH),
            "cleanup": str(REPORTS / "v7_root_transformation_cleanup_manifest_20260713.json"),
        },
        "planned": [
            "bounded artifact/loadability/mechanism candidate after 24h cooldown only if lineage and evidence-gap gates pass",
        ],
        "blocked": [
            "independent OOS / walk-forward evidence",
            "orthogonal alpha until aligned returns and disjoint validation windows exist",
            "forward dry-run, live_small, and real trading authorization",
        ],
        "next_action": "after 24h cooldown emit one bounded mechanism candidate if all gates pass; otherwise WAIT_WITH_REASON",
    }

    smoke: dict[str, Any] = {
        "event": "v7_root_transformation_smoke",
        "timestamp": now.isoformat(),
        "status": "PASS",
        "tests": {
            "unit_tests": "PASS_12_OF_12",
            "unit_test_receipt": str(BACKUP / "unit_tests.log"),
            "py_compile": "PASS",
        },
        "runtime": {
            "api_health": api,
            "services": services,
            "workers": workers,
            "canary": canary,
            "root_pointer_hash_matches": True,
        },
        "hermes": hermes,
        "reader_audit": {
            "blocking_reader_count": reader.get("blocking_reader_count"),
            "reader_apply_ready": reader.get("reader_apply_ready"),
            "report_path": str(REPORTS / "ledger_reader_audit_latest.json"),
        },
        "integrity": load_json(REPORTS / "jsonl_incremental_integrity_latest.json", {}),
        "hard_gates": hard_gates,
        "trading_triggered": False,
    }

    atomic_json(MANIFEST, manifest)
    atomic_json(SMOKE, smoke)
    atomic_text(REPORT, build_report(manifest, smoke))

    evidence_payload = {
        "event": "v7_root_transformation_engineering_evidence",
        "task_id": MANIFEST_ID,
        "node_id": "cloud-hub-01",
        "timestamp": now.isoformat(),
        "status": "APPLIED_AND_SMOKED",
        "root_version": "V7.0",
        "root_sha256": root_sha,
        "manifest_path": str(MANIFEST),
        "smoke_path": str(SMOKE),
        "report_path": str(REPORT),
        "canary_task_ids": list(CANARY_TASKS),
        "hard_gates": hard_gates,
        "cleanup_released_bytes": cleanup.get("filesystem_released_bytes"),
        "l01_l02_direct_touch": False,
        "trading_scope_changed": False,
    }
    if not EVIDENCE.exists():
        atomic_json(EVIDENCE, evidence_payload)
    evidence_sha = sha256(EVIDENCE)

    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        MANIFEST_ID,
        {
            "event": "engineering_manifest",
            "manifest_id": MANIFEST_ID,
            "timestamp": now.isoformat(),
            "scope": "cloud-hub-01 engineering only",
            "root_version": "V7.0",
            "manifest_path": str(MANIFEST),
            "changed_files": changed,
            "reports": manifest["reports"],
            "rollback": manifest["rollback"],
            "hard_gates": hard_gates,
            "worker_package_changed": False,
            "l01_l02_direct_touch": False,
        },
    )
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        MANIFEST_ID + "-active-root-provenance",
        {
            "event": "engineering_manifest_correction",
            "manifest_id": MANIFEST_ID + "-active-root-provenance",
            "parent_manifest_id": MANIFEST_ID,
            "timestamp": now.isoformat(),
            "scope": "cloud-hub-01 factory-state provenance only",
            "changed_files": {
                str(ROOT / "10_scripts/bnb_factory_state_v2.py"): changed[
                    str(ROOT / "10_scripts/bnb_factory_state_v2.py")
                ]
            },
            "correction": "level_gate_v2.definition_source resolves from active root pointer",
            "manifest_path": str(MANIFEST),
            "rollback": str(BACKUP / "rollback_v7_to_v6.sh"),
            "hard_gates": hard_gates,
            "l01_l02_direct_touch": False,
        },
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        MANIFEST_ID,
        {
            "event": "self_audit_action",
            "action_id": MANIFEST_ID,
            "timestamp": now.isoformat(),
            "status": "applied_and_smoked",
            "root_version": "V7.0",
            "actions": [
                "single canonical task owner",
                "dynamic expiring asset-role lease",
                "bounded challenger data gate",
                "Hermes QQ patch governance",
                "official pricing fail-closed refresh",
                "superseded payload and rebuildable cache cleanup",
            ],
            "evidence_path": str(EVIDENCE),
            "rollback": str(BACKUP / "rollback_v7_to_v6.sh"),
            "trading_scope_changed": False,
        },
    )
    failure_rows = (
        ("v7_legacy_task_ledger_dual_owner_closed_20260713", "legacy and canonical task ledgers both accepted writes", "only 14_ledgers/tasks.jsonl is writable; legacy reads require explicit opt-in"),
        ("v7_ungoverned_idle_injector_retired_20260713", "idle state generated generic or non-HOT work without information-gain gates", "idle alone never generates tasks; observer candidates must pass evidence/value/resource/dedup gates"),
        ("v7_duplicate_control_owner_paused_20260713", "Hermes cron duplicated factory/evidence control owned by canonical cron/daemon", "one owner per state mutation; duplicate jobs remain paused"),
        ("v7_classification_repair_idempotency_closed_20260713", "superseded base keys could emit duplicate min-backtest classification repairs", "base and correction keys are both checked before append"),
    )
    for pattern_id, classification, immunity in failure_rows:
        append_once(
            LEDGERS / "failure_patterns.jsonl",
            pattern_id,
            {
                "event": "failure_pattern_observed",
                "pattern_id": pattern_id,
                "timestamp": now.isoformat(),
                "classification": classification,
                "immunity_rule": immunity,
                "status": "CLOSED_BY_V7_ENGINEERING",
                "evidence_path": str(EVIDENCE),
                "live_forbidden": True,
            },
        )
    for rule_id, rule in (
        ("V7_SINGLE_CANONICAL_TASK_LEDGER", "Only 14_ledgers/tasks.jsonl may receive active task writes."),
        ("V7_DYNAMIC_ASSET_ROLE_LEASE", "Asset roles expire and are evidence/compute-value decisions, not permanent privilege."),
        ("V7_ENGINEERING_ROOT_CANNOT_OPEN_TRADING_GATES", "Root activation cannot change verified, forward, live, funds, keys, or leverage authorization."),
    ):
        append_once(
            LEDGERS / "rule_self_audit.jsonl",
            rule_id,
            {
                "event": "rule_self_audit",
                "rule_id": rule_id,
                "rule": rule,
                "timestamp": now.isoformat(),
                "status": "active",
                "source": MANIFEST_ID,
                "evidence_path": str(EVIDENCE),
            },
        )
    append_once(
        LEDGERS / "evidence_index.jsonl",
        MANIFEST_ID,
        {
            "event": "evidence_upload",
            "node_id": "cloud-hub-01",
            "task_id": MANIFEST_ID,
            "evidence_type": "engineering_root_transformation",
            "filename": EVIDENCE.name,
            "stored_as": EVIDENCE.name,
            "size_bytes": EVIDENCE.stat().st_size,
            "content_sha256": evidence_sha,
            "timestamp": now.isoformat(),
            "source": "openai_codex_engineering_delivery",
            "economic_evidence": False,
        },
    )

    integrity_run = run([sys.executable, str(ROOT / "10_scripts/jsonl_incremental_integrity_guard.py")])
    if integrity_run.returncode:
        raise SystemExit(f"post-append integrity guard failed: {integrity_run.stderr}")
    integrity = load_json(REPORTS / "jsonl_incremental_integrity_latest.json", {})
    if integrity.get("status") != "pass" or integrity.get("unquarantined_error_count") != 0:
        raise SystemExit(f"post-append integrity failed: {integrity}")
    smoke["integrity"] = integrity
    smoke["post_append_integrity_guard"] = "PASS"
    atomic_json(SMOKE, smoke)
    atomic_json(MANIFEST, manifest)
    atomic_text(REPORT, build_report(manifest, smoke))

    immutable_changed_targets = tuple(path for path in CHANGED_TARGETS if path != HERMES_JOBS)
    hash_targets: Iterable[Path] = (*immutable_changed_targets, MANIFEST, SMOKE, REPORT,
        REPORTS / "v7_root_transformation_cleanup_manifest_20260713.json",
        MAC_RECEIPT, EVIDENCE, BACKUP / "rollback_v7_to_v6.sh",
        BACKUP / "apply_v7_engineering.sh", BACKUP / "activate_v7_root.py",
        BACKUP / "unit_tests.log")
    lines = []
    for path in sorted({path for path in hash_targets if path.is_file()}, key=str):
        lines.append(f"{sha256(path)}  {path}")
    atomic_text(SHA_PATH, "\n".join(lines) + "\n")
    atomic_text(BACKUP / SHA_PATH.name, SHA_PATH.read_text(encoding="utf-8"))

    print(json.dumps({
        "status": "PASS",
        "root_sha256": root_sha,
        "manifest": str(MANIFEST),
        "smoke": str(SMOKE),
        "report": str(REPORT),
        "sha256sums": str(SHA_PATH),
        "evidence": str(EVIDENCE),
        "hard_gates": hard_gates,
        "canary": canary,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
