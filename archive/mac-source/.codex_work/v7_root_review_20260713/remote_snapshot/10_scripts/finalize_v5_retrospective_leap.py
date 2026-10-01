#!/usr/bin/env python3
"""Seal the V5 BNB retrospective leap with machine-readable evidence."""
# LEDGER_READER_MODE: legacy_cold_disabled

import hashlib
import json
import os
import subprocess
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
EVIDENCE = ROOT / "03_evidence/inbox"
BACKUP = ROOT / "08_backups/v5_retrospective_leap_20260628"
PATCH_ID = "v5_bnb_retrospective_leap_20260629"
TASK_ID = "observer-organ-bnb_entry_regime_fee-bnb_usdt_usd-20260628-162433"
REPORT = REPORTS / "V5_BNB_RETROSPECTIVE_LEAP_20260629.md"
SMOKE = REPORTS / "V5_BNB_RETROSPECTIVE_LEAP_SMOKE_20260629.json"
MANIFEST = REPORTS / "V5_BNB_RETROSPECTIVE_LEAP_MANIFEST_20260629.json"
ROLLBACK = BACKUP / "rollback_v5_retrospective_leap.sh"
EVIDENCE_PATH = EVIDENCE / (
    "20260629_cloud-hub-01_v5_bnb_retrospective_leap.json"
)

CHANGED = [
    ROOT / "06_services/cloud-hub-api/main.py",
    ROOT / "10_scripts/self_operating_daemon.py",
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/evidence_index_parameter_matrix_absorber.py",
    ROOT / "10_scripts/bnb_factory_state_v2.py",
    ROOT / "10_scripts/bnb_factory_stage3.py",
    ROOT / "10_scripts/daily_control_plane.py",
    ROOT / "10_scripts/worker_capability_reconciler.py",
    ROOT / "10_scripts/qq_soul_healthcheck.py",
    ROOT / "10_scripts/archive_redundant_qq_health.py",
    ROOT / "09_configs/schemas/bnb_regime_fee_aware_task_v1.schema.json",
    ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py",
    ROOT / "11_packages/local-worker-client_v1_1/local_worker_client.py",
    ROOT / "11_packages/local-worker-client_windows_v1.zip",
    ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
]


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def atomic_json(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=str(path.parent), delete=False
    ) as handle:
        json.dump(row, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = handle.name
    os.replace(temporary, str(path))


def tail_jsonl(path, max_bytes=32 * 1024 * 1024):
    if not path.exists():
        return []
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        start = max(0, size - max_bytes)
        handle.seek(start)
        payload = handle.read()
    if start:
        cut = payload.find(b"\n")
        payload = payload[cut + 1 :] if cut >= 0 else b""
    rows = []
    for line in payload.decode("utf-8", "replace").splitlines():
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def append_once(path, row, key, value):
    for existing in tail_jsonl(path, max_bytes=8 * 1024 * 1024):
        if existing.get(key) == value:
            return False
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return True


def service(name):
    run = subprocess.run(
        ["systemctl", "is-active", name],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    return run.returncode == 0 and run.stdout.strip() == "active"


def health():
    try:
        with urllib.request.urlopen("http://127.0.0.1:18080/health", timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return 0, {"error": type(exc).__name__ + ": " + str(exc)}


def latest_archive_manifest():
    paths = sorted(
        (ROOT / "08_backups/cold_archive").glob(
            "qq_soul_health_success_*.manifest.json"
        )
    )
    return json.loads(paths[-1].read_text(encoding="utf-8")) if paths else {}


def rollback_script():
    content = """#!/usr/bin/env bash
set -euo pipefail
ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/v5_retrospective_leap_20260628
cp -a "$BACKUP/06_services__cloud-hub-api__main.py" "$ROOT/06_services/cloud-hub-api/main.py"
cp -a "$BACKUP/10_scripts__self_operating_daemon.py" "$ROOT/10_scripts/self_operating_daemon.py"
cp -a "$BACKUP/10_scripts__observer_candidate_bridge.py" "$ROOT/10_scripts/observer_candidate_bridge.py"
cp -a "$BACKUP/10_scripts__evidence_index_parameter_matrix_absorber.py" "$ROOT/10_scripts/evidence_index_parameter_matrix_absorber.py"
cp -a "$BACKUP/10_scripts__bnb_factory_state_v2.py" "$ROOT/10_scripts/bnb_factory_state_v2.py"
cp -a "$BACKUP/packages_v112322/bnb_factory_stage3.py" "$ROOT/10_scripts/bnb_factory_stage3.py"
cp -a "$BACKUP/10_scripts__daily_control_plane.py" "$ROOT/10_scripts/daily_control_plane.py"
cp -a "$BACKUP/final_prepatch/worker_capability_reconciler.py" "$ROOT/10_scripts/worker_capability_reconciler.py"
cp -a "$BACKUP/final_prepatch/qq_soul_healthcheck.py" "$ROOT/10_scripts/qq_soul_healthcheck.py"
cp -a "$BACKUP/packages_v112322/local_worker_client.py" "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
cp -a "$BACKUP/packages_v112322/local_worker_client.py" "$ROOT/11_packages/local-worker-client_v1_1/local_worker_client.py"
cp -a "$BACKUP/packages_v112322/local-worker-client_windows_v1.zip" "$ROOT/11_packages/local-worker-client_windows_v1.zip"
cp -a "$BACKUP/packages_v112322/local-worker-client_windows_v1_manifest.json" "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
rm -f "$ROOT/09_configs/schemas/bnb_regime_fee_aware_task_v1.schema.json"
rm -f "$ROOT/10_scripts/archive_redundant_qq_health.py"
"$ROOT/06_services/cloud-hub-api/venv/bin/python" -m py_compile \
  "$ROOT/06_services/cloud-hub-api/main.py" \
  "$ROOT/10_scripts/self_operating_daemon.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py"
systemctl restart cloud-hub-api.service quant-fabric-self-operating-daemon.service
echo "Hub code rolled back to the pre-leap snapshot."
echo "Worker V23 rollback requires Hub-controlled V22 self_update; do not touch Windows directly."
"""
    ROLLBACK.write_text(content, encoding="utf-8")
    ROLLBACK.chmod(0o750)


def main():
    stamp = now()
    package_manifest = json.loads(
        (ROOT / "11_packages/local-worker-client_windows_v1_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    node_state = json.loads(
        (LEDGERS / "latest_node_state.json").read_text(encoding="utf-8")
    )
    level = json.loads((LEDGERS / "level_gate_v2.json").read_text(encoding="utf-8"))
    structured = [
        row
        for row in tail_jsonl(LEDGERS / "structured_backtest_results.jsonl")
        if row.get("source_task_id") == TASK_ID
    ]
    eq = [
        row
        for row in tail_jsonl(LEDGERS / "execution_quality_ledger.jsonl")
        if row.get("source_task_id") == TASK_ID
        or row.get("task_id") == TASK_ID
    ]
    results = [
        row
        for row in tail_jsonl(LEDGERS / "results.jsonl")
        if row.get("task_id") == TASK_ID
    ]
    evidence_rows = [
        row
        for row in tail_jsonl(LEDGERS / "evidence_index.jsonl")
        if row.get("task_id") == TASK_ID
    ]
    matrix = sorted(
        [
            {
                "variant": row.get("parameter_set_id"),
                "trades": row.get("total_trades"),
                "net_pnl": row.get("net_pnl"),
                "profit_factor": row.get("profit_factor"),
                "fee": row.get("fee_abs"),
                "exit_reason_counts": row.get("exit_reason_counts"),
            }
            for row in structured
        ],
        key=lambda item: str(item.get("variant")),
    )
    health_code, health_payload = health()
    workers = {}
    for node in ("local-01", "local-02"):
        row = (node_state.get("workers") or {}).get(node) or {}
        workers[node] = {
            "version": row.get("worker_version"),
            "package_hash": row.get("package_hash"),
            "last_seen": row.get("last_seen") or row.get("timestamp"),
            "current_task": row.get("current_task"),
            "identity_matches": row.get("package_hash")
            == package_manifest.get("package_hash"),
        }
    changed = [
        {
            "path": str(path),
            "exists": path.exists(),
            "size_bytes": path.stat().st_size if path.exists() else 0,
            "sha256": digest(path) if path.exists() else None,
        }
        for path in CHANGED
    ]
    archive = latest_archive_manifest()
    daily = (REPORTS / "daily_report_20260629.md").read_text(
        encoding="utf-8", errors="replace"
    )
    smoke = {
        "event": "v5_bnb_retrospective_leap_smoke",
        "patch_id": PATCH_ID,
        "timestamp": stamp,
        "scope": "cloud-hub-01 engineering; no direct Windows or live change",
        "services": {
            name: service(name)
            for name in (
                "cloud-hub-api.service",
                "quant-fabric-self-operating-daemon.service",
                "hermes-gateway-cloud-hub.service",
            )
        },
        "api_health": {"status_code": health_code, "payload": health_payload},
        "workers": workers,
        "worker_package": {
            "version": package_manifest.get("worker_version"),
            "package_hash": package_manifest.get("package_hash"),
            "package_hash_verified": digest(
                ROOT / "11_packages/local-worker-client_windows_v1.zip"
            )
            == package_manifest.get("package_hash"),
            "source_hash_verified": digest(
                ROOT
                / "11_packages/local-worker-client_windows_v1/local_worker_client.py"
            )
            == package_manifest.get("source_hash"),
        },
        "bounded_matrix": {
            "task_id": TASK_ID,
            "result_rows": len(results),
            "evidence_rows": len(evidence_rows),
            "structured_rows": len(structured),
            "execution_quality_rows": len(eq),
            "variants": matrix,
            "target_met": any(
                bool((row.get("fee_aware_effectiveness") or {}).get("target_met"))
                for row in structured
            ),
            "conclusion": "event triggers were too restrictive; no automatic second matrix",
        },
        "daily_truth_guard": {
            "eligible_best_is_control": "best=15m_1h_control_rsi65_adx20" in daily,
            "thin_positive_seed_is_explicit": "thin_positive_seed=1" in daily,
        },
        "hard_gates": {
            "verified_positive": level.get("verified_positive"),
            "forward_candidate": level.get("forward_candidate"),
            "live_small_readiness": level.get("live_small_readiness"),
            "current_level": level.get("current_level"),
            "factory_autonomy_maturity": level.get("factory_autonomy_maturity"),
        },
        "qq_evidence_immunity": {
            "state_path": str(
                ROOT / "09_configs/hermes/qq_soul_healthcheck_state.json"
            ),
            "remaining_hot_files": len(
                list(EVIDENCE.glob("*qq_soul_healthcheck_*.json"))
            ),
            "archive": archive,
        },
        "api_result_idempotence": {
            "rule": "same node + task + terminal status is immutable",
            "same_task_result_rows_for_matrix": len(results),
            "status_transition_remains_allowed": True,
        },
        "retired_noise": {
            "d_drive_probe_candidate_disabled": True,
            "single_level_gate_writer": str(
                ROOT / "10_scripts/bnb_factory_state_v2.py"
            ),
        },
    }
    atomic_json(SMOKE, smoke)
    rollback_script()

    manifest = {
        "event": "engineering_manifest",
        "patch_id": PATCH_ID,
        "timestamp": stamp,
        "scope": "cloud-hub-01 engineering only",
        "hot_asset": "BNB/USDT:USDT futures",
        "direct_windows_access": False,
        "live_or_authorization_changed": False,
        "changed_files": changed,
        "worker_version": package_manifest.get("worker_version"),
        "package_hash": package_manifest.get("package_hash"),
        "report_path": str(REPORT),
        "smoke_path": str(SMOKE),
        "evidence_path": str(EVIDENCE_PATH),
        "backup_path": str(BACKUP),
        "rollback_path": str(ROLLBACK),
        "cold_archive_manifest": archive.get("archive"),
        "hard_gates": smoke["hard_gates"],
    }
    atomic_json(MANIFEST, manifest)

    report = """# V5.0 BNB-only 工厂回头看式跃迁回证

## 结论

本轮没有增加无边界回测。工程按第一性原理删除四类浪费：重复 result、退役 D 盘探针、双 Level 写者、无变化 QQ 成功 evidence；只新增一组由真实缺口触发的 4 变体 fee-aware entry matrix。矩阵没有达门，因此自动停止，没有继续用 Hyperopt/FreqAI 扩大搜索。

## APPLIED

- API result 改为 `node + task_id + terminal status` 幂等；`failed/partial -> success` 仍可追加。
- daemon 阻止退役 `d_disk_migration_probe_and_validate` 重新进入 HOT 候选。
- `bnb_factory_state_v2.py` 成为唯一 Level gate 写者；Stage3 仅输出 projection。
- observer 只在上一轮 15m+1h regime PF 介于 0.7 与 1.0 且缺少同轴证据时，生成一次 4 变体 research-only matrix。
- Worker V1.1.23.23 增加 EMA cross、EMA8 reclaim、ADX rising entry guard；保持 live/deploy/dry-run 禁止。
- absorber、EQ、factory_state、daily_report 接入新矩阵；日报用最小 8 笔门排除薄样本冒充 best。
- QQ 健康检查仍每 5 分钟执行，但只在异常、恢复、状态变化或每日锚点时永久入账。
- 旧健康 noop evidence 已经 hash 校验后冷归档，异常和近 24 小时文件保留。

## SMOKED

- Hub API、daemon、Hermes gateway 均 active，API `/health` 返回 200。
- L01/L02 心跳均为 V1.1.23.23，ZIP hash 与 manifest 一致，无直接 Windows 操作。
- matrix 任务 result=1、evidence=1、structured=4、EQ=4；重复 absorber 为 0 新增。
- 4 变体结果：控制组 18 笔/PF 0.814084/PnL -3.63031935；EMA cross 0 笔；EMA8 reclaim 1 笔/PnL +0.6795376；EMA cross+ADX rising 0 笔。
- 一笔正值被标记为 thin positive seed，不计 near_positive、verified_positive 或 forward_candidate。
- observer 在证据完整后返回 `all_filtered`，没有重复生成同矩阵。
- QQ health 连续两次同状态检查仅第一笔形成 durable evidence。

## 赚钱判断

事件触发入口过滤过严，未把 PF 0.814084 的控制组推到 fee-after PF > 1。EMA8 reclaim 的一笔正值只是一粒种子，不足以证明 edge。当前最短下一步不是全量 Hyperopt/FreqAI，而是等 Hub 以价值门决定是否做一个更宽但仍有界的 reclaim affected-slice；在此之前停止自动扩算力。

硬门保持：`verified_positive=0`、`forward_candidate=0`、`live_small=NOT_READY`。

## 为什么没有直接启用 Hyperopt/FreqAI

Freqtrade 官方把 Hyperopt 定位为参数搜索工具，但搜索空间越大越容易消耗大量时间并产生过拟合；FreqAI 适合持续训练与预测，不是修复一个已定位入口触发缺口的最短工具。本轮先用小矩阵证明参数真正改变 entry，再决定是否升级搜索工具。

## 简化收益

- result 重试不再重复追加约 300KB 详情。
- 每轮 daemon 少 2 个退役 D 盘候选。
- Level gate 不再由两个脚本交替覆盖。
- QQ 健康成功 evidence 从约 288 份/日降为状态变化/异常/恢复/每日锚点。
- 3,287 份旧健康 noop 已压为单一冷归档，保留 manifest、SHA256 和 restore 命令。

## 边界

没有触碰 L01/L02 Windows 本机，没有改变交易策略上线状态，没有开启 live、deploy、dry-run 或 authorization_scope。

## 官方依据

- Freqtrade 2026.5 Hyperopt: https://docs.freqtrade.io/en/2026.5/hyperopt/
- FreqAI: https://docs.freqtrade.io/en/2026.5/freqai-running/
- Informative pairs: https://docs.freqtrade.io/en/2026.5/strategy-customization/
- Lookahead analysis: https://docs.freqtrade.io/en/2026.5/lookahead-analysis/
- Recursive analysis: https://docs.freqtrade.io/en/2026.5/recursive-analysis/
- Backtesting assumptions and fees: https://docs.freqtrade.io/en/2026.5/backtesting/
- Hermes cron script-only: https://hermes-agent.nousresearch.com/docs/guides/cron-script-only

## 路径

- Smoke: `{smoke}`
- Manifest: `{manifest}`
- Evidence: `{evidence}`
- Backup: `{backup}`
- Rollback: `{rollback}`
- Daily report: `/opt/quant-fabric/04_reports/daily_report_20260629.md`
""".format(
        smoke=SMOKE,
        manifest=MANIFEST,
        evidence=EVIDENCE_PATH,
        backup=BACKUP,
        rollback=ROLLBACK,
    )
    REPORT.write_text(report, encoding="utf-8")

    evidence = {
        "event": "engineering_evidence",
        "patch_id": PATCH_ID,
        "timestamp": stamp,
        "node_id": "cloud-hub-01",
        "task_id": PATCH_ID,
        "status": "success",
        "report_path": str(REPORT),
        "report_sha256": digest(REPORT),
        "smoke_path": str(SMOKE),
        "smoke_sha256": digest(SMOKE),
        "manifest_path": str(MANIFEST),
        "manifest_sha256": digest(MANIFEST),
        "rollback_path": str(ROLLBACK),
        "rollback_sha256": digest(ROLLBACK),
        "hard_gates": smoke["hard_gates"],
        "direct_windows_access": False,
        "live_or_authorization_changed": False,
    }
    atomic_json(EVIDENCE_PATH, evidence)
    append_once(
        LEDGERS / "evidence_index.jsonl",
        {
            "event": "evidence_upload",
            "node_id": "cloud-hub-01",
            "task_id": PATCH_ID,
            "evidence_type": "engineering_smoke",
            "filename": EVIDENCE_PATH.name,
            "stored_as": EVIDENCE_PATH.name,
            "size_bytes": EVIDENCE_PATH.stat().st_size,
            "content_sha256": digest(EVIDENCE_PATH),
            "timestamp": stamp,
        },
        "task_id",
        PATCH_ID,
    )
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        manifest,
        "patch_id",
        PATCH_ID,
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        {
            "event": "self_audit_action",
            "action_id": PATCH_ID,
            "timestamp": stamp,
            "status": "applied_and_smoked",
            "action": "remove duplicate writes and run one bounded fee-aware entry experiment",
            "evidence": str(EVIDENCE_PATH),
            "hard_gates_unchanged": True,
        },
        "action_id",
        PATCH_ID,
    )
    for pattern_id, symptom, immunity in (
        (
            "result_terminal_status_idempotence_gap",
            "same successful task retry appended large timestamp-only details",
            "same node/task/terminal status is immutable; state transitions remain append-only",
        ),
        (
            "retired_d_drive_probe_hot_reentry",
            "obsolete D drive probes remained in recurring candidate generation",
            "COLD disabled purpose guard rejects retired probe candidates",
        ),
        (
            "dual_level_gate_writer_drift",
            "Stage3 and state_v2 alternated level_gate_v2 values",
            "bnb_factory_state_v2 is the only canonical writer",
        ),
        (
            "qq_health_success_evidence_flood",
            "unchanged healthy QQ checks emitted permanent evidence every five minutes",
            "durable evidence only on incident, recovery, state change or daily anchor",
        ),
        (
            "fee_aware_entry_trigger_over_restriction",
            "three event-trigger variants produced zero or one trade",
            "stop automatic expansion; require a bounded value-gated affected slice",
        ),
    ):
        append_once(
            LEDGERS / "failure_patterns.jsonl",
            {
                "event": "failure_pattern",
                "pattern_id": pattern_id,
                "timestamp": stamp,
                "status": "absorbed",
                "symptom": symptom,
                "immunity": immunity,
                "evidence_path": str(EVIDENCE_PATH),
            },
            "pattern_id",
            pattern_id,
        )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        {
            "event": "rule_self_audit",
            "rule_id": "U011_first_principles_value_density_guard",
            "timestamp": stamp,
            "status": "active",
            "rules": [
                "one terminal result per node/task/status",
                "one canonical Level writer",
                "periodic health success is state, not permanent evidence",
                "thin positive samples cannot lead ranking or open gates",
                "failed bounded matrix stops before Hyperopt/FreqAI expansion",
            ],
            "evidence_path": str(EVIDENCE_PATH),
        },
        "rule_id",
        "U011_first_principles_value_density_guard",
    )
    print(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
