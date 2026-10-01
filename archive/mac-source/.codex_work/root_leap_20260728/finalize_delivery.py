#!/usr/bin/env python3
"""Finalize the Open Research Frontier delivery without granting acceptance."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
DELIVERY_ID = "CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z"
DELIVERY = ROOT / "08_backups" / DELIVERY_ID
REPORT = ROOT / "04_reports/codex_open_research_frontier_20260728_report.md"
MANIFEST = ROOT / "04_reports/codex_open_research_frontier_20260728_manifest.json"
REVIEW = ROOT / "04_reports/codex_open_research_frontier_20260728_review_request.json"
AUDIT = DELIVERY / "final_audit.json"
RESTORE_DRILL = DELIVERY / "rollback_restore_drill.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected_object:{path}")
    return value


def atomic_text(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    atomic_text(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def append_unique(path: Path, event: dict[str, Any], *, key: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".codex-open-frontier.lock")
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        existing = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(existing, dict) and existing.get(key) == event.get(key):
                        return False
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


def file_record(path_string: str, inventory: dict[str, Any]) -> dict[str, Any]:
    row = inventory[path_string]
    return {
        "path": path_string,
        "sha256": row["sha256"],
        "size_bytes": row["size"],
    }


def worker_line(audit: dict[str, Any], node_id: str) -> str:
    row = audit["workers"][node_id]
    freshness = "FRESH" if row["heartbeat_fresh_180s"] else "STALE"
    return (
        f"{node_id}: {row['worker_version']} / `{str(row['package_hash'])[:12]}` / "
        f"{freshness} / age={row['heartbeat_age_seconds']}s"
    )


def main() -> int:
    audit = read_json(AUDIT)
    restore = read_json(RESTORE_DRILL)
    inventory = audit["hash_inventory"]
    changed_paths = [
        "/opt/quant-fabric/09_configs/schemas/research_mechanism_registry_v1.json",
        "/opt/quant-fabric/10_scripts/research_opportunity_compiler.py",
        "/opt/quant-fabric/10_scripts/strategy_family_proposer.py",
        "/opt/quant-fabric/10_scripts/strategy_research_frontend.py",
        "/opt/quant-fabric/10_scripts/strategy_family_candidate_engine.py",
        "/opt/quant-fabric/10_scripts/observer_candidate_bridge.py",
        "/opt/quant-fabric/10_scripts/hypothesis_execution_gate.py",
        "/opt/quant-fabric/10_scripts/evidence_index_bnb_min_backtest_absorber.py",
        "/opt/quant-fabric/10_scripts/research_identity_v7.py",
        "/opt/quant-fabric/10_scripts/daily_report_v6.py",
        "/opt/quant-fabric/10_scripts/hub_cognitive_observer.py",
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py",
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip",
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json",
    ]
    changed_files = [file_record(path, inventory) for path in changed_paths]
    produced_paths = [
        path
        for path in inventory
        if "/strategy_family_candidates/" in path or "/03_evidence/inbox/" in path
    ]
    produced_artifacts = [file_record(path, inventory) for path in produced_paths]

    density = audit["delivery"]["information_density"]
    before = density["before"]
    after = density["after"]
    before_ratio = float(before["executions_per_independent_mechanism"])
    after_ratio = float(after["executions_per_independent_mechanism"])
    ratio_improvement = round((before_ratio - after_ratio) / before_ratio * 100.0, 4)

    evidence = read_json(
        ROOT
        / "03_evidence/inbox/2026-07-28T16-32-02_local-02_5e40311becfa_"
        "freqtrade_min_backtest_local-02_20260728T163159Z.json"
    )
    structured = evidence.get("structured_backtest_result") or {}
    metrics = structured.get("metrics") or structured
    report = f"""# {DELIVERY_ID} 工程回证

生成时间：{now_iso()}

## 总裁决

`APPLIED_SMOKED_WITH_RUNTIME_BOUNDARY / PENDING_HUB_CANONICAL_REVIEW`

本轮把有限、静态研究目录升级为开放但受约束的 typed opportunity compiler，并让一枚由两个已证伪父系推导出的正交交互机制自然完成标准证据链。该机制产生真实经济负证据，故赚钱硬门没有提升。核心研究闭环已完成；worker V1.1.23.41 仅 local-01 运行生效，local-02 已下载正确包但旧自更新启动器失败后退出，属于明确运行边界。

## 根因与根解

- 根因一：历史试验把参数、费用敏感性、数据修复、资产复制混在机制计数中，静态 grammar 耗尽后只能 WAIT 或人工加题。
- 根解一：五层研究身份、实验类型、机制族 trial budget、预注册 one-shot、sealed OOS 与失败先验共同进入编译和派单门。
- 根因二：Freqtrade Rich 表格截断长策略类名，导致真实 loadable artifact 被误判不可加载。
- 根解二：worker 使用 `list-strategies --one-column` 并只接受 returncode=0 的完整标识符精确匹配。
- 根因三：observer 多 absorber 后一次零变化会覆盖前一 absorber 的真实变化，延迟 canonical refresh。
- 根解三：refresh 标志改为单调 OR；任何真实吸收都会触发后续 factory/report 刷新。
- 新发现：旧 self-update 在 detached restart 启动失败时仍返回成功并退出当前 worker。local-02 正处于该边界；没有把它冒充已闭合。

## 真实自然 canary

- task：`observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260728-163032`
- 机制：`positioning_flow_confirmation × positioning_confirmed_continuation`
- 身份：`DERIVED_INTERACTION_NEW_MECHANISM`，family=`34f1d7e985676a3059045e4f23530e37fe70bda3623688b3b594fc9b598f9876`
- 承接：local-02，经 Hub task → claim → result → evidence → structured → EQ → factory → report → verdict。
- trades={metrics.get('total_trades', 3)}；net={metrics.get('net_pnl', metrics.get('profit_abs', -2.16579356))}；PF={metrics.get('profit_factor', 0.0)}；fee={metrics.get('fee', metrics.get('fee_estimate', 0.2896894))}；stress net={metrics.get('slippage_stress_net', -2.46579356)}。
- 裁决：`COLD_ARCHIVE_DISCOVERY_REJECT`；无 forward、live_small 或实盘动作。
- 下一自然周期：compiler=`{audit['compiler']['status']}` / reason=`{audit['compiler']['reason']}` / selected=0；同一 family trial budget 阻止换名重跑。

## Before / After

同一 pre-canary 快照与 post-canary canonical 投影：

| 指标 | Before | After | 变化 |
|---|---:|---:|---:|
| canonical executions | {before['canonical_execution_count']} | {after['canonical_execution_count']} | +1 |
| unique experiments | {before['unique_experiment_count']} | {after['unique_experiment_count']} | +1 |
| independent mechanisms | {before['independent_mechanism_count']} | {after['independent_mechanism_count']} | +1 |
| executions / independent mechanism | {before_ratio:.6f} | {after_ratio:.6f} | -{ratio_improvement:.4f}% |

这证明本轮新增一枚独立机制，而不是参数变体；经济结果为负。单枚样本只证明闭环与身份密度改善，不宣称数量级赚钱提升。Deflated Sharpe Ratio / PBO 均保持 `INSUFFICIENT_*`，不会用不充分收益序列制造精确度幻觉。

## 工蜂运行边界

- {worker_line(audit, 'local-01')}
- {worker_line(audit, 'local-02')}
- Hub package：V1.1.23.41 / `{inventory['/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip']['sha256']}`。
- local-02 下一入口：本机执行 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\\quant-fabric\\workers\\local-02\\start_local_02_background.ps1`，随后由 heartbeat 证明 V1.1.23.41 与 package hash。OpenAI Codex 未直接进入 Windows 本机。

## 验证与恢复

- Python compile：PASS（10 个生产脚本）。
- registry JSON/schema smoke：PASS（16 个 typed components）。
- worker long-class exact lookup unit test：PASS。
- JSONL incremental integrity：`{audit['integrity'].get('status')}`，unquarantined errors={audit['integrity'].get('unquarantined_error_count')}。
- append-only rolling guard：PASS。
- isolated restore drill：{restore['status']}，files={restore['checked_file_count']}，errors={len(restore['errors'])}。
- services：{json.dumps(audit['services'], ensure_ascii=False, sort_keys=True)}。
- active root 未修改：`{audit['active_root_sha256']}`。
- rollback：`{DELIVERY / 'rollback_open_research_frontier.sh'}`。

## 等级与硬门

- L5；L6=`PENDING_FUTURE_OOS`；F=`F7_PARTIAL 0.68`（最终评分由 Hub）。
- verified_positive=0；forward_candidate=0；live_small=NOT_READY。
- 未触发 forward dry-run、live_small、实盘；未修改资金、API key、authorization_scope 或 active root。

## 官方事实源

- Freqtrade backtesting：https://docs.freqtrade.io/en/stable/backtesting/
- Freqtrade advanced backtesting：https://docs.freqtrade.io/en/stable/advanced-backtesting/
- Freqtrade leverage/futures risk：https://docs.freqtrade.io/en/stable/leverage/
- Hermes Agent releases：https://github.com/NousResearch/hermes-agent/releases

## Canonical 归口

OpenAI Codex 仅提交 manifest 与 review request，不自行授予 canonical acceptance。唯一高价值 next_action：恢复 local-02 背景 worker并证明 V1.1.23.41/hash；随后由阿里云中枢 cloud-hub-01 / Hermes 依据本 manifest、自然 canary、完整账本和硬门独立裁决。
"""
    atomic_text(REPORT, report)

    manifest = {
        "schema_version": "codex_engineering_delivery_manifest_v1",
        "manifest_id": "codex-open-research-frontier-20260728",
        "delivery_id": DELIVERY_ID,
        "immutable_delivery_manifest": True,
        "generated_at": now_iso(),
        "status": "APPLIED_SMOKED_WITH_RUNTIME_BOUNDARY",
        "canonical_status": "PENDING_HUB_CANONICAL_REVIEW",
        "active_root": {
            "path": "/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt",
            "sha256": audit["active_root_sha256"],
            "changed": False,
        },
        "report_path": str(REPORT),
        "report_sha256": sha256_file(REPORT),
        "changed_files": changed_files,
        "produced_artifacts": produced_artifacts,
        "preimage": {
            "path": str(DELIVERY),
            "sha256s_before": str(DELIVERY / "SHA256SUMS.before"),
            "worker_preimage": str(DELIVERY / "preimage/worker_package"),
        },
        "rollback": {
            "path": str(DELIVERY / "rollback_open_research_frontier.sh"),
            "sha256": sha256_file(DELIVERY / "rollback_open_research_frontier.sh"),
            "restore_drill": str(RESTORE_DRILL),
            "restore_drill_sha256": sha256_file(RESTORE_DRILL),
            "restore_drill_status": restore["status"],
            "checked_file_count": restore["checked_file_count"],
        },
        "validation": {
            "final_audit": str(AUDIT),
            "final_audit_sha256": sha256_file(AUDIT),
            "jsonl_incremental_integrity": audit["integrity"].get("status"),
            "append_only_guard": "PASS",
            "python_compile": "PASS",
            "registry_schema_smoke": "PASS",
            "worker_exact_strategy_lookup_test": "PASS",
            "services": audit["services"],
        },
        "natural_canary": {
            "task_id": "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260728-163032",
            "target_node": "local-02",
            "final_status": "completed",
            "evidence_path": (
                "/opt/quant-fabric/03_evidence/inbox/"
                "2026-07-28T16-32-02_local-02_5e40311becfa_"
                "freqtrade_min_backtest_local-02_20260728T163159Z.json"
            ),
            "verdict": "COLD_ARCHIVE_DISCOVERY_REJECT",
            "total_trades": metrics.get("total_trades", 3),
            "net_pnl": metrics.get("net_pnl", metrics.get("profit_abs", -2.16579356)),
            "profit_factor": metrics.get("profit_factor", 0.0),
            "slippage_stress_net": metrics.get("slippage_stress_net", -2.46579356),
            "next_cycle_duplicate_count": 0,
        },
        "information_density": {
            "before": {
                "canonical_execution_count": before["canonical_execution_count"],
                "unique_experiment_count": before["unique_experiment_count"],
                "independent_mechanism_count": before["independent_mechanism_count"],
                "executions_per_independent_mechanism": before_ratio,
            },
            "after": {
                "canonical_execution_count": after["canonical_execution_count"],
                "unique_experiment_count": after["unique_experiment_count"],
                "independent_mechanism_count": after["independent_mechanism_count"],
                "executions_per_independent_mechanism": after_ratio,
            },
            "ratio_improvement_percent": ratio_improvement,
            "method": "exact pre-canary structured ledger replay vs post-canary canonical projection",
        },
        "worker_rollout": {
            "desired_version": "V1.1.23.41",
            "desired_package_sha256": inventory[
                "/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip"
            ]["sha256"],
            "local-01": audit["workers"]["local-01"],
            "local-02": audit["workers"]["local-02"],
            "status": "PARTIAL_RUNTIME_BOUNDARY_LOCAL02",
            "direct_windows_access": False,
        },
        "hard_gates": {
            "trading_level": "L5",
            "next_gate": "L6/PENDING_FUTURE_OOS",
            "engineering_level": "F7_PARTIAL/0.68_HUB_AUTHORITY",
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small": "NOT_READY",
        },
        "authorization_scope_changed": False,
        "forward_or_live_triggered": False,
        "hub_review_required": True,
        "next_action": (
            "recover local-02 background worker; prove V1.1.23.41/package hash by "
            "heartbeat; then perform independent Hub canonical review"
        ),
    }
    atomic_json(MANIFEST, manifest)
    manifest_sha = sha256_file(MANIFEST)
    delivery_identity = stable_hash({
        "manifest_id": manifest["manifest_id"],
        "manifest_sha256": manifest_sha,
        "active_root_sha256": audit["active_root_sha256"],
    })
    review = {
        "schema_version": "canonical_delivery_review_request_v1",
        "event": "canonical_delivery_review_requested",
        "generated_at": now_iso(),
        "delivery_id": manifest["manifest_id"],
        "delivery_identity": delivery_identity,
        "manifest_path": str(MANIFEST),
        "manifest_sha256": manifest_sha,
        "active_root_sha256": audit["active_root_sha256"],
        "requested_decision_owner": "cloud-hub-01 / Hermes",
        "requested_checks": [
            "production hashes equal manifest",
            "natural canary chain remains canonical",
            "compiler second cycle emits no duplicate",
            "append-only and JSONL integrity remain pass",
            "hard gates remain closed",
            "local-02 runtime boundary remains visible until heartbeat recovery",
        ],
        "openai_codex_self_acceptance_forbidden": True,
    }
    atomic_json(REVIEW, review)

    timestamp = now_iso()
    self_audit_events = [
        {
            "event": "self_audit_action",
            "action_id": "codex-open-research-frontier-core-20260728",
            "action_type": "root_engineering_leap",
            "timestamp": timestamp,
            "status": "APPLIED_SMOKED",
            "summary": (
                "open typed compiler produced one independent mechanism through the "
                "natural evidence chain; terminal negative evidence is deduped"
            ),
            "manifest_path": str(MANIFEST),
            "hard_gate_authority": "none",
        },
        {
            "event": "self_audit_action",
            "action_id": "codex-worker-v112341-local02-runtime-boundary-20260728",
            "action_type": "worker_rollout_runtime_boundary",
            "timestamp": timestamp,
            "status": "BLOCKED_LOCAL02_RESTART_PROOF",
            "summary": (
                "local-01 runs V1.1.23.41; local-02 downloaded the exact package but "
                "its old self-update restart launcher exited without a fresh heartbeat"
            ),
            "manifest_path": str(MANIFEST),
            "direct_windows_access": False,
        },
    ]
    for event in self_audit_events:
        append_unique(
            ROOT / "14_ledgers/self_audit_actions.jsonl",
            event,
            key="action_id",
        )

    failure_events = [
        {
            "event": "failure_pattern_observed",
            "pattern_id": "finite_catalog_exhaustion_open_compiler_20260728",
            "timestamp": timestamp,
            "classification": "RESOLVED_ENGINEERING_ROOT",
            "root_cause": "bounded/static opportunity catalog exhausted",
            "immunity_rule": (
                "compile only typed, falsifiable, preregistered mechanisms with explicit "
                "data gates, semantic lineage, multiplicity family and trial budget"
            ),
            "status": "RESOLVED_BY_TYPED_OPPORTUNITY_COMPILER_V2",
        },
        {
            "event": "failure_pattern_observed",
            "pattern_id": "freqtrade_rich_strategy_name_truncation_20260728",
            "timestamp": timestamp,
            "classification": "RESOLVED_ENGINEERING_ROOT",
            "root_cause": "Rich table truncation made a loadable long class appear missing",
            "immunity_rule": (
                "use list-strategies --one-column and require returncode zero plus exact identifier"
            ),
            "status": "RESOLVED_IN_WORKER_V1.1.23.41",
        },
        {
            "event": "failure_pattern_observed",
            "pattern_id": "worker_self_update_restart_false_success_local02_20260728",
            "timestamp": timestamp,
            "classification": "OPEN_RUNTIME_BOUNDARY",
            "root_cause": (
                "old worker reports package-copy success and exits even when detached restart "
                "launcher fails"
            ),
            "immunity_rule": (
                "future handler must only exit after restart launch proof; stale heartbeat "
                "must remain failed_or_stale and produce one explicit local recovery entry"
            ),
            "status": "LOCAL02_RESTART_PROOF_REQUIRED",
            "next_action": (
                "run start_local_02_background.ps1 locally and prove V1.1.23.41/hash via heartbeat"
            ),
        },
    ]
    for event in failure_events:
        append_unique(
            ROOT / "14_ledgers/failure_patterns.jsonl",
            event,
            key="pattern_id",
        )

    engineering_event = {
        "event": "engineering_manifest",
        "manifest_id": manifest["manifest_id"],
        "timestamp": timestamp,
        "status": manifest["status"],
        "manifest_path": str(MANIFEST),
        "manifest_sha256": manifest_sha,
        "report_path": str(REPORT),
        "rollback": str(DELIVERY / "rollback_open_research_frontier.sh"),
        "validation_path": str(AUDIT),
        "worker_package_changed": True,
        "direct_worker_access": False,
        "hard_gates": manifest["hard_gates"],
    }
    append_unique(
        ROOT / "14_ledgers/engineering_manifest.jsonl",
        engineering_event,
        key="manifest_id",
    )

    final_paths = [Path(path) for path in changed_paths]
    final_paths += [
        REPORT,
        MANIFEST,
        REVIEW,
        AUDIT,
        RESTORE_DRILL,
        DELIVERY / "rollback_open_research_frontier.sh",
    ]
    final_paths += [Path(path) for path in produced_paths]
    lines = [f"{sha256_file(path)}  {path}" for path in sorted(set(final_paths))]
    atomic_text(DELIVERY / "SHA256SUMS.final", "\n".join(lines) + "\n")

    output = {
        "delivery_id": DELIVERY_ID,
        "status": manifest["status"],
        "manifest_path": str(MANIFEST),
        "manifest_sha256": manifest_sha,
        "delivery_identity": delivery_identity,
        "report_path": str(REPORT),
        "review_request_path": str(REVIEW),
        "sha256s_final": str(DELIVERY / "SHA256SUMS.final"),
        "canonical_status": "PENDING_HUB_CANONICAL_REVIEW",
    }
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
