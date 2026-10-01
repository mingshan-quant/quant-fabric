import collections
import datetime
import hashlib
import json
from pathlib import Path

root = Path("/opt/quant-fabric")
reports = root / "04_reports"
ledgers = root / "14_ledgers"
evidence_dir = root / "03_evidence" / "inbox"
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
report_path = reports / "cloud-hub-01_freshness_recovery_organ_v1121_001.md"

states = {}
for line in (ledgers / "tasks.jsonl").read_text(errors="ignore").splitlines():
    try:
        row = json.loads(line)
    except Exception:
        continue
    if isinstance(row, dict) and row.get("task_id"):
        states[row["task_id"]] = row
counts = dict(collections.Counter(row.get("status") for row in states.values()))

latest_hb = {}
for line in (ledgers / "heartbeats.jsonl").read_text(errors="ignore").splitlines():
    try:
        row = json.loads(line)
    except Exception:
        continue
    if row.get("node_id") in {"local-01", "local-02"}:
        latest_hb[row["node_id"]] = row

freshness = json.loads((reports / "freshness_alert.json").read_text())
manifest = json.loads((root / "11_packages/local-worker-client_windows_v1_manifest.json").read_text())

interesting = []
for task_id, row in states.items():
    serialized = json.dumps(row, ensure_ascii=False)
    if any(key in serialized for key in ["freshness", "worker_self_update", "orphan_worker_state_reset"]):
        interesting.append({
            "task_id": task_id,
            "status": row.get("status"),
            "result_status": row.get("result_status"),
            "target_node": row.get("target_node"),
            "task_type": row.get("task_type"),
            "timestamp": row.get("timestamp"),
        })
interesting = interesting[-20:]

engineering = {
    "event": "freshness_recovery_organ_v1121_engineering_evidence",
    "timestamp": now,
    "root_cause_layers": [
        "freshness only wrote DEGRADED alert; daemon did not convert it into worker evidence recovery tasks",
        "old unclaimable worker_state_reset pending row was counted as manual pending and suppressed daemon generation",
        "workers lacked a cheap freshness probe task_type, so recovery depended on heavier doctor/backtest tasks",
        "local-02 self_update returned success but did not emit post-update V1.1.21 heartbeat",
    ],
    "package_version": "1.1.21",
    "package_hash": manifest.get("package_hash"),
    "modified_files": [
        "/opt/quant-fabric/10_scripts/self_operating_daemon.py",
        "/opt/quant-fabric/06_services/cloud-hub-api/main.py",
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py",
        "/opt/quant-fabric/11_packages/local-worker-client_v1_1/local_worker_client.py",
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip",
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json",
        "/opt/quant-fabric/06_services/hermes/hermes-agent/check_freshness.py",
    ],
    "deployment": {
        "cloud_hub_api": "active",
        "self_operating_daemon": "active",
        "zip_path": "/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip",
    },
    "verification": {
        "freshness_status": freshness.get("status"),
        "aggregate_severity": freshness.get("aggregate_severity"),
        "local_01_heartbeat": {key: latest_hb.get("local-01", {}).get(key) for key in ["worker_version", "package_hash", "current_task", "timestamp", "status"]},
        "local_02_heartbeat": {key: latest_hb.get("local-02", {}).get(key) for key in ["worker_version", "package_hash", "current_task", "timestamp", "status"]},
        "local_01_probe_completed": any("freshness" in task_id and row.get("target_node") == "local-01" and row.get("status") == "completed" for task_id, row in states.items()),
        "local_02_probe_pending": any("freshness" in task_id and row.get("target_node") == "local-02" and row.get("status") == "pending" for task_id, row in states.items()),
        "task_counts": counts,
        "interesting_tasks": interesting,
    },
    "no_live_started": True,
    "no_trade_config_changed": True,
    "remaining_debt": [
        "local-02 post-self-update heartbeat did not return after V1.1.21; requires startup/post-update restart health organ follow-up or manual local worker start"
    ],
}

payload = json.dumps(engineering, ensure_ascii=False, indent=2, sort_keys=True).encode()
sha = hashlib.sha256(payload).hexdigest()
evidence_file = evidence_dir / (
    "cloud-hub-01_freshness_recovery_organ_v1121_"
    + datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    + ".json"
)
evidence_file.write_bytes(payload)


def append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


append_jsonl(ledgers / "evidence_index.jsonl", {
    "event": "evidence_index",
    "timestamp": now,
    "node_id": "cloud-hub-01",
    "task_id": "cloud-hub-01-freshness-recovery-organ-v1121-001",
    "evidence_type": "freshness_recovery_organ_v1121",
    "filename": evidence_file.name,
    "path": str(evidence_file),
    "size_bytes": len(payload),
    "content_sha256": sha,
})
append_jsonl(ledgers / "results.jsonl", {
    "event": "task_result",
    "timestamp": now,
    "node_id": "cloud-hub-01",
    "task_id": "cloud-hub-01-freshness-recovery-organ-v1121-001",
    "status": "partial",
    "summary": "V1.1.21 freshness recovery organ deployed; local-01 probe closed evidence freshness; local-02 self_update evidence fresh but heartbeat/restart remains debt",
    "details": engineering,
})
for pattern_name, root_cause, immunity_rule, status in [
    ("task_min_survival_orphan_reset_pending", "unclaimable worker_state_reset pending row was counted as manual pending and suppressed daemon task generation", "archive orphan reset tasks whose stale_event_id no longer matches worker_state before generation/claim", "resolved"),
    ("freshness_degraded_without_recovery_task", "freshness monitor wrote DEGRADED but daemon did not create worker-local evidence recovery tasks", "daemon creates worker_evidence_freshness_probe with min survival and upgrade path", "resolved"),
    ("local02_self_update_success_without_post_update_heartbeat_v1121", "local-02 self_update to V1.1.21 returned success but no post-update heartbeat arrived", "post-update health monitor/startup recovery remains required", "active_debt"),
]:
    append_jsonl(ledgers / "failure_patterns.jsonl", {
        "event": "failure_pattern_observed",
        "timestamp": now,
        "pattern_name": pattern_name,
        "root_cause": root_cause,
        "immunity_rule": immunity_rule,
        "status": status,
    })

md = f"""# cloud-hub-01 freshness recovery organ V1.1.21 工程报告

**生成时间**: {now}

## 工程判断

- task_min_survival 的根因不在单一 worker poll，而在 Hub 组合链路: 旧 `worker_state_reset` pending 不可领取却被算作 manual pending，daemon 因 manual/experiment pending 优先而停止生成；freshness 只写 DEGRADED，不生成本机产证恢复任务；worker 侧没有 cheap freshness handler。
- V1.1.21 是合适的最小工程包: Hub 归档 orphan reset，daemon 将 freshness DEGRADED 转为恢复任务，worker 增加 `worker_evidence_freshness_probe`。

## 修改范围

- cloud-hub-api: claim/heartbeat 前归档 stale_event 不匹配的 orphan worker_state_reset。
- self_operating_daemon: 读取 freshness_alert，生成带 min survival 的 freshness recovery task，并修正 maintenance pending 归类。
- local_worker_client: V1.1.21 增加 `worker_evidence_freshness_probe` handler。
- check_freshness: OK 时也覆盖 freshness_alert.json，避免 dashboard/daemon 继续读旧 DEGRADED。

## 部署结果

- worker package: V1.1.21
- package_hash: `{manifest.get("package_hash")}`
- cloud-hub-api: active
- self_operating_daemon: active
- freshness_alert: {freshness.get("status")} / {freshness.get("aggregate_severity")}

## 验证

- local-01: V1.1.21 heartbeat 正常，freshness probe completed，evidence 入账。
- local-02: self_update V1.1.21 result/evidence 入账，freshness 已因 self_update evidence 变 fresh；但 post-update heartbeat 未恢复到 V1.1.21，freshness probe retry 仍 pending。
- 当前 task counts: {counts}

## 剩余工程债

- local-02 post-self-update heartbeat/restart 仍需补健康监控或本地重启闭环。该问题不阻塞 freshness evidence OK，但阻塞 local-02 后续自动 claim。

## 安全边界

- 未启动 live。
- 未改交易所密钥。
- 未改 dry-run/live 配置。
- 未停止 live-config dry-run、Hub spot BTC-only、freshness cron、日报 cron。
"""
report_path.write_text(md, encoding="utf-8")

(reports / "current_status.md").write_text(f"""# cloud-hub-01 当前状态

**更新时间**: {now}
**根包**: V2.0 五维进攻授权版
**本轮工程**: V1.1.21 freshness recovery organ 已部署

## 运行概览

| 项目 | 状态 |
|---|---|
| cloud-hub-api | active |
| self_operating_daemon | active |
| freshness | {freshness.get("status")} / {freshness.get("aggregate_severity")} |
| local-01 | {latest_hb.get("local-01", {}).get("worker_version")} / heartbeat {latest_hb.get("local-01", {}).get("timestamp")} |
| local-02 | {latest_hb.get("local-02", {}).get("worker_version")} / heartbeat {latest_hb.get("local-02", {}).get("timestamp")} |
| live | 未启动 |

## 当前卡点

- local-02 self_update V1.1.21 有 result/evidence，但 post-update heartbeat 未恢复；需下一步修 post-update health/startup recovery 或让 local-02 本地 worker 重启一次。
""", encoding="utf-8")
(reports / "next_actions.md").write_text(f"""# next_actions

**更新时间**: {now}

1. 修 local-02 post-self-update heartbeat/restart 闭环。
2. local-02 恢复 V1.1.21 heartbeat 后，领取 pending freshness probe。
3. 保持 freshness cron 与 daemon 联动，下一次 DEGRADED 自动生成 worker_evidence_freshness_probe。
4. 继续 backtest structured PnL / strategy money loop，不启动 live。
""", encoding="utf-8")
(reports / "project_continuity_pack_for_chat_latest.txt").write_text(f"""分布式量化协作组连续包 latest
更新时间: {now}
当前阶段: V2.0 自组织运营 + freshness recovery organ V1.1.21
cloud-hub-api: active
self_operating_daemon: active
freshness: {freshness.get("status")} / {freshness.get("aggregate_severity")}
local-01: V1.1.21 heartbeat ok, freshness probe evidence completed
local-02: self_update evidence fresh, heartbeat still V1.1.20/stale after V1.1.21 update
当前卡点: local-02 post-update restart/heartbeat
下一步: 修 post-update health/startup recovery; local-02 恢复后继续 pending freshness probe
报告: {report_path}
""", encoding="utf-8")
print(report_path)
