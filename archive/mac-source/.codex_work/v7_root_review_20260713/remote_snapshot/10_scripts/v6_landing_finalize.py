#!/usr/bin/env python3
"""Write V6 source manifest, migration report, smoke evidence and audit entries."""
# LEDGER_READER_MODE: legacy_cold_disabled

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence" / "inbox"
BACKUP = ROOT / "08_backups" / "v6_root_landing_20260702"
ROOT_FILE = ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v6.txt"
POINTER = ROOT / "00_root_seed" / "current_root_package.json"

SOURCE_MANIFEST = REPORTS / "cloud-hub-01_root_v6_source_manifest_20260702.json"
SHA_PATH = REPORTS / "cloud-hub-01_root_v6_SHA256SUMS_20260702.txt"
VALIDATION = REPORTS / "cloud-hub-01_root_v6_validation_20260702.json"
LANDING_REPORT = REPORTS / "cloud-hub-01_root_v6_landing_20260702.md"
MIGRATION_REPORT = REPORTS / "cloud-hub-01_root_v5_to_v6_migration_20260702.md"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def atomic_write(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def file_record(path: Path, role: str) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "role": role, "status": "MISSING"}
    stat = path.stat()
    return {
        "path": str(path),
        "role": role,
        "status": "PRESENT",
        "size": stat.st_size,
        "mtime": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        "sha256": sha256(path),
    }


def service_state(name: str) -> str:
    run = subprocess.run(
        ["systemctl", "is-active", name],
        check=False,
        capture_output=True,
        text=True,
    )
    return run.stdout.strip() or f"rc={run.returncode}"


def append_once(path: Path, signature: str, row: dict[str, Any]) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open(encoding="utf-8", errors="ignore") as handle:
                for line in handle:
                    if signature in line:
                        return False
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-manifest-only", action="store_true")
    args = parser.parse_args()
    ts = now_iso()
    date = datetime.now().strftime("%Y%m%d")
    daily = REPORTS / f"daily_report_{date}.md"
    drilldown = REPORTS / f"daily_report_{date}_drilldown.md"
    sources = [
        file_record(ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v5.txt", "previous_active_root"),
        file_record(BACKUP / "sources" / "分布式量化协作组_自组织运营根包_V6.0_草案版_20260702.txt", "v6_draft"),
        file_record(BACKUP / "sources" / "分布式量化协作组_V6.0_升级摘要_20260702.txt", "v6_upgrade_summary"),
        file_record(LEDGERS / "bnb_factory_state.json", "canonical_factory_state"),
        file_record(LEDGERS / "strategy_scheduler.json", "canonical_scheduler"),
        file_record(LEDGERS / "execution_quality_ledger.jsonl", "execution_quality"),
        file_record(LEDGERS / "evidence_index.jsonl", "evidence_index"),
        file_record(REPORTS / "codex_v5_operational_unblock_20260701.md", "codex_operational_unblock"),
        file_record(REPORTS / "codex_temporal_regime_selector_20260702.md", "temporal_regime_selector_delivery"),
    ]
    official = [
        {"name": "Hermes Agent", "url": "https://github.com/NousResearch/hermes-agent"},
        {"name": "Freqtrade callbacks", "url": "https://www.freqtrade.io/en/stable/strategy-callbacks/"},
        {"name": "Freqtrade Hyperopt", "url": "https://www.freqtrade.io/en/stable/hyperopt/"},
        {"name": "DeepSeek pricing", "url": "https://api-docs.deepseek.com/quick_start/pricing"},
        {"name": "DeepSeek updates", "url": "https://api-docs.deepseek.com/updates/"},
        {"name": "DeepSeek V4 release", "url": "https://api-docs.deepseek.com/news/news260424"},
    ]
    manifest = {
        "event": "root_v6_source_manifest",
        "generated_at": ts,
        "project": "分布式量化协作组",
        "target_version": "V6.0",
        "sources": sources,
        "official_sources": official,
        "truth_rule": "runtime evidence and canonical ledgers outrank drafts and narrative text",
    }
    atomic_write(SOURCE_MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    artifact_paths = [
        ROOT_FILE,
        POINTER,
        SOURCE_MANIFEST,
        VALIDATION,
        LANDING_REPORT,
        MIGRATION_REPORT,
        ROOT / "10_scripts" / "self_operating_daemon.py",
        ROOT / "10_scripts" / "daily_report.sh",
        ROOT / "10_scripts" / "daily_report_v5_drilldown.sh",
        ROOT / "10_scripts" / "daily_report_v6.py",
        ROOT / "10_scripts" / "daily_evolution_organ.py",
        ROOT / "10_scripts" / "v6_evolution_shadow.py",
        ROOT / "10_scripts" / "v6_model_cost_router.py",
        ROOT / "10_scripts" / "model_actual_usage_reconciler.py",
        ROOT / "10_scripts" / "v6_root_transaction.py",
        ROOT / "10_scripts" / "v6_landing_finalize.py",
        ROOT / "09_configs" / "hermes" / "scripts" / "daily_report_deliver_existing.sh",
        ROOT / "09_configs" / "hermes" / "scripts" / "model_routing_v6_hourly.sh",
        BACKUP / "rollback_v6_to_v5.sh",
        LEDGERS / "v6_evolution_shadow_state.json",
        LEDGERS / "model_routing_policy_v6.json",
        LEDGERS / "deepseek_pricing_snapshot_v6.json",
        LEDGERS / "model_value_trace.jsonl",
        REPORTS / "v6_model_cost_routing_state.json",
        REPORTS / "model_actual_usage_reconcile_latest.json",
        daily,
        drilldown,
    ]
    sha_lines = [
        f"{sha256(path)}  {path}" for path in artifact_paths if path.exists() and path.is_file()
    ]
    atomic_write(SHA_PATH, "\n".join(sha_lines) + "\n")
    if args.refresh_manifest_only:
        print(json.dumps({
            "source_manifest": str(SOURCE_MANIFEST),
            "sha256s": str(SHA_PATH),
            "artifacts_hashed": len(sha_lines),
        }, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    pointer = read_json(POINTER)
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    nodes = read_json(LEDGERS / "latest_node_state.json")
    workers = nodes.get("workers") or {}
    shadow = read_json(LEDGERS / "v6_evolution_shadow_state.json")
    pricing = read_json(LEDGERS / "deepseek_pricing_snapshot_v6.json")
    root_hash_ok = bool(ROOT_FILE.exists() and pointer.get("sha256") == sha256(ROOT_FILE))
    checks = {
        "root_pointer_v6": pointer.get("current_root_package_version") == "V6.0",
        "root_hash_match": root_hash_ok,
        "root_boundary_present": "根包不构成交易授权" in ROOT_FILE.read_text(encoding="utf-8"),
        "api_active": service_state("cloud-hub-api.service") == "active",
        "daemon_active": service_state("quant-fabric-self-operating-daemon.service") == "active",
        "gateway_active": service_state("hermes-gateway-cloud-hub.service") == "active",
        "l01_heartbeat_present": bool((workers.get("local-01") or {}).get("timestamp")),
        "l02_heartbeat_present": bool((workers.get("local-02") or {}).get("timestamp")),
        "v6_shadow_no_dispatch": shadow.get("mode") == "SHADOW_NO_DISPATCH",
        "daily_main_exists": daily.exists() and daily.stat().st_size > 0,
        "daily_drilldown_exists": drilldown.exists() and drilldown.stat().st_size > 0,
        "deepseek_no_fake_offpeak": pricing.get("official_time_discount_status")
        == "NO_OFFICIAL_TIME_WINDOW_CONFIRMED",
        "verified_positive_unchanged": factory.get("verified_positive", 0) == 0,
        "forward_candidate_unchanged": factory.get("forward_candidate", 0) == 0,
        "live_small_not_ready": factory.get("live_small_readiness") == "NOT_READY",
    }
    validation = {
        "event": "root_v6_landing_validation",
        "generated_at": ts,
        "checks": checks,
        "passed": all(checks.values()),
        "hard_gates": {
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small_readiness": factory.get("live_small_readiness", "NOT_READY"),
        },
        "root_pointer": str(POINTER),
        "root_file": str(ROOT_FILE),
        "rollback": str(BACKUP / "rollback_v6_to_v5.sh"),
    }
    atomic_write(VALIDATION, json.dumps(validation, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    migration = f"""# 分布式量化协作组 V5.0 → V6.0 迁移报告

生成时间: {ts}

## 事务

- previous: V5.0
- active: {pointer.get('current_root_package_version')}
- pointer commit: `{POINTER}`
- root hash match: {root_hash_ok}
- rollback: `{BACKUP / 'rollback_v6_to_v5.sh'}`

## 结构变化

- 证据透明体 → 赚钱证据自治进化工厂。
- 单等级 → 交易证据 L1-L9 / 工程自治 F1-F9 双轴。
- 失败终止 → failure_cluster → hypothesis → affected-slice → next_action。
- 双日报生成 owner → system cron 06:00 单写入 + Hermes 06:05 只读投递。
- 路由建议即用量 → routing decision / actual usage / value outcome 三层事实。
- V5 大报保留为 drilldown，V6 主报只展示硬门、三机、赚钱证据和下一刀。

## 安全边界

- 未修改 authorization_scope、API key、交易策略逻辑或工蜂本机。
- 未触发 forward、live_small 或实盘。
- V6 shadow 器官不写 tasks，不派发 worker。
"""
    atomic_write(MIGRATION_REPORT, migration)

    landing = f"""# cloud-hub-01 Root V6.0 Landing

生成时间: {ts}

- root: `{ROOT_FILE}`
- sha256: `{sha256(ROOT_FILE)}`
- pointer: `{POINTER}`
- source manifest: `{SOURCE_MANIFEST}`
- SHA256SUMS: `{SHA_PATH}`
- validation: `{VALIDATION}`
- migration: `{MIGRATION_REPORT}`
- backup: `{BACKUP}`
- rollback: `{BACKUP / 'rollback_v6_to_v5.sh'}`
- daily main: `{daily}`
- daily drilldown: `{drilldown}`
- smoke: `{'PASS' if validation['passed'] else 'FAIL'}`
- hard gates: `{json.dumps(validation['hard_gates'], ensure_ascii=False)}`
"""
    atomic_write(LANDING_REPORT, landing)

    evidence_path = INBOX / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        + "_cloud-hub-01_root_v6_landing.json"
    )
    evidence = {
        **validation,
        "event": "root_v6_landing_evidence",
        "evidence_path": str(evidence_path),
        "source_manifest": str(SOURCE_MANIFEST),
        "sha256s": str(SHA_PATH),
        "landing_report": str(LANDING_REPORT),
        "migration_report": str(MIGRATION_REPORT),
    }
    atomic_write(evidence_path, json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    signature = "root_v6_landing_20260702"
    append_once(
        LEDGERS / "evidence_index.jsonl",
        signature,
        {
            "event": "evidence_index_entry",
            "timestamp": ts,
            "signature": signature,
            "asset": "BNB/USDT:USDT",
            "evidence_type": "root_package_landing",
            "evidence_ref": str(evidence_path),
            "sha256": sha256(evidence_path),
            "status": "verified" if validation["passed"] else "failed",
            "live_forbidden": True,
        },
    )
    audit_row = {
        "event": "self_audit_action",
        "timestamp": ts,
        "signature": signature,
        "action_type": "root_v6_transactional_landing",
        "verdict": "PASS" if validation["passed"] else "FAIL",
        "root_version": "V6.0",
        "evidence_path": str(evidence_path),
        "rollback": str(BACKUP / "rollback_v6_to_v5.sh"),
        "live_forbidden": True,
    }
    append_once(LEDGERS / "self_audit_actions.jsonl", signature, audit_row)
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        signature,
        {
            **audit_row,
            "event": "engineering_manifest",
            "files": [str(path) for path in artifact_paths if path.exists()],
            "sha256s": str(SHA_PATH),
        },
    )
    print(json.dumps(validation, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if validation["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
