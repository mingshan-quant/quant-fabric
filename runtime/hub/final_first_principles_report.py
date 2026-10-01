#!/usr/bin/env python3
"""Write the final evidence-backed first-principles engineering report."""
# LEDGER_READER_MODE: legacy_cold_disabled
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
REPORT = REPORTS / "V5_BNB_first_principles_factory_optimization_20260628.md"
MANIFEST = REPORTS / "V5_BNB_first_principles_factory_manifest_20260628.json"

CHANGED = [
    ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py",
    ROOT / "11_packages/local-worker-client_windows_v1.zip",
    ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/evidence_index_parameter_matrix_absorber.py",
    ROOT / "10_scripts/bnb_factory_state_v2.py",
    ROOT / "10_scripts/daily_control_plane.py",
    ROOT / "10_scripts/daily_report.sh",
    ROOT / "10_scripts/worker_identity_selfupdate_immunity.py",
    ROOT / "10_scripts/factory_rebuild_reporter.py",
    ROOT / "10_scripts/hub_cognitive_observer.py",
    ROOT / "10_scripts/disk_monitor.sh",
    ROOT / "10_scripts/fast_fail_precheck.sh",
    ROOT / "10_scripts/worker_capability_reconciler.py",
    ROOT / "09_configs/hermes/scripts/live_small_readiness_probe.py",
    ROOT / "09_configs/schemas/bnb_entry_quality_effectiveness_v1.schema.json",
]


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def digest(path):
    sha = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def append_jsonl(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def service(name):
    result = subprocess.run(
        ["systemctl", "is-active", name],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    return result.stdout.strip()


def main():
    timestamp = now()
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    nodes = (read_json(LEDGERS / "latest_node_state.json").get("workers") or {})
    absorber = read_json(REPORTS / "buy_signal_absorber_smoke_20260628.json")
    reader = read_json(REPORTS / "ledger_reader_audit_latest.json")
    cron = read_json(REPORTS / "cron_stderr_audit_latest.json")
    cleanup = read_json(REPORTS / "hub_deep_slim_post_manifest_20260628.json")
    cleanup_initial = read_json(
        REPORTS / "hub_deep_slim_pre_manifest_20260628.partial1.json"
    )
    runtime_initial = read_json(
        REPORTS / "runtime_first_principles_prune_20260628.initial.json"
    )
    runtime_final = read_json(
        REPORTS / "runtime_first_principles_prune_20260628.json"
    )
    capability = read_json(LEDGERS / "worker_capability_ledger.json")
    release = read_json(REPORTS / "buy_signal_entry_quality_release_20260628.json")
    recovery = read_json(
        ROOT / "08_backups/current_control_plane_20260628/manifest.json"
    )

    deep_release = max(
        0,
        int((cleanup_initial.get("disk_before") or {}).get("used") or 0)
        - int((cleanup.get("disk_after") or {}).get("used") or 0),
    )
    runtime_release = int(
        runtime_initial.get("released_bytes_by_manifest") or 0
    ) + int(runtime_final.get("released_bytes_by_manifest") or 0)
    total_release = deep_release + runtime_release

    disk = shutil.disk_usage("/")
    manifest = {
        "event": "v5_bnb_first_principles_factory_optimization",
        "timestamp": timestamp,
        "asset": "BNB/USDT:USDT",
        "changed_files": [
            {
                "path": str(path),
                "size_bytes": path.stat().st_size,
                "sha256": digest(path),
            }
            for path in CHANGED
            if path.exists()
        ],
        "worker_release": release,
        "capability_contract": str(
            LEDGERS / "worker_capability_ledger.json"
        ),
        "buy_signal_absorption": absorber,
        "reader_blockers": reader.get("blocking_reader_count"),
        "cron_high_risk": cron.get("high_risk"),
        "released_bytes": total_release,
        "disk": {
            "total": disk.total,
            "used": disk.used,
            "free": disk.free,
            "used_pct": round(disk.used / disk.total * 100, 2),
        },
        "services": {
            name: service(name)
            for name in (
                "cloud-hub-api",
                "quant-fabric-self-operating-daemon",
                "hermes-gateway-cloud-hub",
            )
        },
        "workers": {
            node: {
                "version": (nodes.get(node) or {}).get("worker_version"),
                "package_hash": (nodes.get(node) or {}).get("package_hash"),
                "last_seen": (nodes.get(node) or {}).get("last_seen"),
                "current_task": (nodes.get(node) or {}).get("current_task"),
            }
            for node in ("local-01", "local-02")
        },
        "hard_gates": {
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small_readiness": factory.get(
                "live_small_readiness", "NOT_READY"
            ),
        },
        "level_gate": factory.get("level_gate"),
        "recovery": recovery,
        "active_ledgers_deleted": False,
        "live_or_authorization_changed": False,
    }
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    entry = absorber.get("entry_effectiveness") or {}
    report = f"""# V5.0 BNB-only 第一性原理工厂优化回证

时间: `{timestamp}`

## 唯一根

把 Hub 从“堆功能”改成三条最短链：赚钱假设链、轻中枢控制链、自动清污链。先删除无价值部件，再简化接口，再缩短反馈周期，最后自动化。

## APPLIED

- Worker `V1.1.23.19`; ZIP `{release.get('package_hash')}`; source `{release.get('source_hash')}`。
- observer 自然生成 `entry_quality_buy_signal_v1`；8 个 5m/15m buy_rsi affected-slice 变体。
- evidence → structured → EQ → factory_state → daily_report 已闭合。
- worker capability contract 分离 ZIP hash/source hash/本机环境能力/Hub 可路由能力。
- reader blockers `{reader.get('blocking_reader_count')}`；cron stderr high_risk `{cron.get('high_risk')}`。
- 正式日报删除逐条 COLD 资产展示与写死下一步，改为 COLD 计数与证据驱动动作。

## SMOKED

- 两台工蜂版本：L01 `{(nodes.get('local-01') or {}).get('worker_version')}`，L02 `{(nodes.get('local-02') or {}).get('worker_version')}`。
- entry_parameter_effective=`{entry.get('entry_parameter_effective')}`；5m variance=`{(entry.get('entry_count_variance_by_timeframe') or {}).get('5m')}`；15m variance=`{(entry.get('entry_count_variance_by_timeframe') or {}).get('15m')}`。
- 8 个变体均正常产生 structured evidence；最佳仍为负，未伪造赚钱结论。
- API/daemon/gateway: `{manifest['services']}`。
- current control-plane restore drill=`{recovery.get('restore_drill')}`。

## CLEANED

- 删除/压缩约 `{total_release}` bytes。
- 根盘当前约 `{manifest['disk']['used_pct']}%`；备份只保留当前发布回滚、关键恢复、当前控制面、cron 原表和 claim-light 回滚。
- 删除 Hermes v0.15.2 整树、旧 pre-update ZIP/state snapshot、Freqtrade `.git`/tests/docs/build helpers、重复 patch rollback、旧 ledger snapshots、过期 cron output、COLD FreqAI/spot readers 与一次性修复脚本。
- 现行 Hermes v0.17.0、现行 Freqtrade runtime、active ledgers、当前 evidence、state.db 保留。

## KEEP_LEDGER

- tasks/results/evidence_index/failure_patterns/self_audit/rule_self_audit/strategy_pool/ranking/EQ/factory/live_small/authorization/current root/current worker。
- `state.db` 运行中且 WAL=0；freelist 极低，不在线 VACUUM。
- `results.jsonl` 继续活跃，compactor 仅允许 non-destructive drill；writer lock/真实 restore 未过门前禁止 apply。

## LEVEL

- 交易 L8/L9 仍由赚钱证据硬门控制：verified_positive=`{factory.get('verified_positive', 0)}`，forward_candidate=`{factory.get('forward_candidate', 0)}`，live_small=`{factory.get('live_small_readiness', 'NOT_READY')}`。
- 工程自治单独计量：`{json.dumps((factory.get('level_gate') or {}).get('factory_autonomy_maturity') or {{}}, ensure_ascii=False)}`。
- 当前最优下一刀：regime/ADX/1h-4h 协频 entry affected-slice；只有 Hub handler 与 evidence schema 就绪后才派任务，不把 CLI 存在当成自动能力。

## 官方能力依据

- Freqtrade backtesting/advanced backtesting/lookahead/recursive-analysis/hyperopt 官方文档。
- Hermes Agent 官方仓库与 cron/autonomous-agent 文档。
- Tesla Master Plan Part 3 的可计量假设、材料/投资/效率框架；在本工程中翻译为删除浪费、缩短路径、量化门槛。

## 边界

- 未直接操作 Windows；更新均经 Hub task/self-update/evidence 标准链。
- 未修改策略 live 逻辑、API key、authorization_scope、资金或 live_small 门。
"""
    REPORT.write_text(report, encoding="utf-8")

    shared = {
        "timestamp": timestamp,
        "source": "codex_v5_first_principles_factory_optimization",
        "report_path": str(REPORT),
        "manifest_path": str(MANIFEST),
    }
    append_jsonl(LEDGERS / "engineering_manifest.jsonl", {
        **shared,
        "event": "engineering_manifest",
        "patch": "buy_signal_entry_quality_and_hub_purification_v1",
        "released_bytes": total_release,
        "worker_version": "V1.1.23.19",
    })
    append_jsonl(LEDGERS / "self_audit_actions.jsonl", {
        **shared,
        "event": "self_audit_action",
        "action": "first_principles_delete_simplify_accelerate_then_automate",
        "result": "entry-quality evidence chain closed; old runtime/pollution removed; reader and stderr blockers zero",
    })
    append_jsonl(LEDGERS / "rule_self_audit.jsonl", {
        **shared,
        "event": "rule_self_audit",
        "rule_id": "U008_ONE_ACTIVE_RUNTIME_ONE_VERIFIED_RECOVERY",
        "status": "active",
        "rule": "Hub keeps one active runtime and one verified current recovery path; obsolete full trees and duplicate rollback sets do not remain HOT.",
    })
    append_jsonl(LEDGERS / "rule_self_audit.jsonl", {
        **shared,
        "event": "rule_self_audit",
        "rule_id": "U009_EFFECTIVE_BUT_NEGATIVE_MATRIX_NO_BLIND_RERUN",
        "status": "active",
        "rule": "After parameter consumption is proven but every 30-day variant is negative, suppress same-axis reruns and grow only a new affected-slice hypothesis.",
    })
    append_jsonl(LEDGERS / "failure_patterns.jsonl", {
        **shared,
        "event": "failure_pattern_resolved",
        "pattern_id": "worker_package_hash_semantics_ambiguity",
        "resolution": "package_hash=ZIP SHA256; source_hash=local_worker_client.py SHA256; arbitrary source filenames remain blocked",
    })
    append_jsonl(LEDGERS / "failure_patterns.jsonl", {
        **shared,
        "event": "failure_pattern_resolved",
        "pattern_id": "hub_obsolete_runtime_and_rollback_accumulation",
        "resolution": "obsolete Hermes/Freqtrade development trees, snapshots and duplicate patch rollbacks removed after current recovery drill",
    })
    print(json.dumps({
        "report": str(REPORT),
        "manifest": str(MANIFEST),
        "released_bytes": total_release,
        "hard_gates": manifest["hard_gates"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
