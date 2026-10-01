#!/usr/bin/env python3
import json
import pathlib
import datetime
import hashlib
from collections import Counter

ROOT = pathlib.Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
EVIDENCE_DIR = ROOT / "03_evidence" / "inbox"
TASKS = LEDGERS / "tasks.jsonl"
RESULTS = LEDGERS / "results.jsonl"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
DASHBOARD = REPORTS / "dashboard_public_snapshot.json"
MANIFEST = ROOT / "11_packages" / "local-worker-client_windows_v1_manifest.json"
LIVE_SNAPSHOT = REPORTS / "live_snapshot.json"
REPORT = REPORTS / "cloud-hub-01_v1122_engineering_organ_001.md"
CURRENT_STATUS = REPORTS / "current_status.md"
NEXT_ACTIONS = REPORTS / "next_actions.json"
CONTINUITY = REPORTS / "project_continuity_pack_for_chat_latest.txt"


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def now_iso():
    return now().isoformat()


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path):
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def latest_tasks():
    out = {}
    for row in read_jsonl(TASKS):
        tid = row.get("task_id")
        if tid:
            out[tid] = row
    return out


def latest_hb():
    out = {}
    for row in read_jsonl(LEDGERS / "heartbeats.jsonl"):
        nid = row.get("node_id")
        if nid in {"local-01", "local-02"}:
            out[nid] = row
    return out


manifest = read_json(MANIFEST, {}) or {}
dashboard = read_json(DASHBOARD, {}) or {}
live_snapshot = read_json(LIVE_SNAPSHOT, {}) or {}
tasks = latest_tasks()
heartbeats = latest_hb()
tracked = [
    "worker-self-update-local-01-v1122-001",
    "worker-self-update-local-02-v1122-001",
    "v1122-local-01-dryrun-dependency-001",
    "v1122-local-01-dryrun-start-001",
    "v1122-local-02-futures-download-template-001",
]
task_status = {tid: {k: tasks.get(tid, {}).get(k) for k in ("status", "result_status", "claimed_by", "completed_by", "result_summary", "reason")} for tid in tracked}
counts = Counter((row.get("status") or "unknown") for row in tasks.values())

evidence = {
    "task_id": "cloud-hub-01-v1122-engineering-package-001",
    "node_id": "cloud-hub-01",
    "created_at": now_iso(),
    "worker_package_version": manifest.get("worker_version"),
    "package_hash": manifest.get("package_hash"),
    "engineering_judgement": {
        "p0_aiohttp_socks": "implemented_in_worker_package_not_runtime_verified_on_local01",
        "p1_memory_probe": "implemented_in_worker_package_not_runtime_verified_on_local01",
        "p1_process_tree_kill": "implemented_in_worker_package_not_runtime_verified",
        "p1_live_snapshot": "implemented_and_verified_on_cloud_hub",
        "p2_config_preserve": "implemented_in_worker_package_not_runtime_verified",
        "p2_l02_futures_template": "implemented_in_worker_package_validation_pending",
        "task_min_survival": "implemented_in_cloud_hub_api",
    },
    "modified_files": [
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py",
        "/opt/quant-fabric/11_packages/local-worker-client_v1_1/local_worker_client.py",
        "/opt/quant-fabric/10_scripts/self_operating_daemon.py",
        "/opt/quant-fabric/06_services/cloud-hub-api/main.py",
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json",
        "/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip",
    ],
    "task_status": task_status,
    "latest_heartbeats": {
        node: {k: hb.get(k) for k in ("timestamp", "worker_version", "status", "current_mode", "current_task", "memory_used_gb", "memory_available", "memory_probe_source", "package_hash")}
        for node, hb in heartbeats.items()
    },
    "live_snapshot": {
        "path": str(LIVE_SNAPSHOT),
        "generated_at": live_snapshot.get("generated_at"),
        "dry_run_database_count": len(live_snapshot.get("dry_run_databases") or []),
        "freqtrade_process_count": len(live_snapshot.get("freqtrade_processes") or []),
    },
    "runtime_validation": {
        "local_01_dry_run_running": False,
        "local_01_reason": "local-01 remains on V1.1.21 cooldown; old worker does not poll tasks in cooldown, so self_update cannot be delivered by Hub alone.",
        "local_02_reason": "local-02 self_update returned success but no V1.1.22 heartbeat recovered in validation window.",
        "load_async_markets_socks_verified": False,
        "mem_avail_verified": False,
        "zombie_taskkill_verified": False,
        "daily_report_live_snapshot_verified": bool(live_snapshot.get("generated_at")),
        "l02_futures_automation_verified": False,
    },
    "no_live_started": True,
    "no_exchange_key_changed": True,
}
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
evidence_file = EVIDENCE_DIR / f"{now().strftime('%Y-%m-%dT%H-%M-%S')}_cloud-hub-01_v1122_engineering_package.json"
evidence_file.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
sha = hashlib.sha256(evidence_file.read_bytes()).hexdigest()

append_jsonl(EVIDENCE_INDEX, {
    "event": "evidence_upload",
    "node_id": "cloud-hub-01",
    "task_id": evidence["task_id"],
    "evidence_type": "v1122_engineering_package",
    "filename": evidence_file.name,
    "stored_as": str(evidence_file),
    "size_bytes": evidence_file.stat().st_size,
    "content_sha256": sha,
    "timestamp": now_iso(),
})
append_jsonl(RESULTS, {
    "event": "result_submit",
    "task_id": evidence["task_id"],
    "node_id": "cloud-hub-01",
    "status": "partial",
    "summary": "V1.1.22 code/package deployed; cloud live_snapshot verified; worker runtime validation blocked by old-worker self_update/cooldown delivery.",
    "details": evidence,
    "timestamp": now_iso(),
})

for pattern in [
    {
        "pattern_name": "load_valve_cooldown_blocks_self_update_delivery",
        "root_cause": "V1.1.21 worker skips task polling while in cooldown, so Hub cannot deliver self_update to local-01 until the process is restarted or bootstrap path pulls latest package.",
        "immunity_rule": "V1.1.22 memory probe prevents false cooldown after update; remaining closure requires bootstrap/self_update watchdog that can run outside worker task polling.",
        "status": "active_debt",
        "node_id": "local-01",
    },
    {
        "pattern_name": "self_update_success_without_v1122_heartbeat",
        "root_cause": "local-02 self_update reported success, but detached restart did not produce a V1.1.22 heartbeat within validation window.",
        "immunity_rule": "post-self-update health monitor must treat success as pending_health until heartbeat version/hash matches.",
        "status": "active_debt",
        "node_id": "local-02",
    },
    {
        "pattern_name": "daily_report_realtime_snapshot_source",
        "root_cause": "cron report may read stale values if it queries runtime directly from a low-permission environment.",
        "immunity_rule": "daemon writes live_snapshot.json every 60s; reports read the small snapshot instead of shelling into sqlite/ps/curl.",
        "status": "resolved",
        "node_id": "cloud-hub-01",
    },
]:
    rec = {"event": "failure_pattern_observed", "timestamp": now_iso(), **pattern}
    append_jsonl(FAILURE_PATTERNS, rec)

dashboard["codex_v1122_engineering_status"] = {
    "status": "deployed_partial_runtime_blocked",
    "worker_version": manifest.get("worker_version"),
    "package_hash": manifest.get("package_hash"),
    "local_01": "pending self_update; blocked by V1.1.21 cooldown no-poll behavior",
    "local_02": "self_update result success; V1.1.22 heartbeat not recovered",
    "live_snapshot": "verified" if live_snapshot.get("generated_at") else "missing",
    "report": str(REPORT),
}
dashboard["live_snapshot_generated_at"] = live_snapshot.get("generated_at", dashboard.get("live_snapshot_generated_at", ""))
dashboard["daily_report_realtime_source"] = "live_snapshot.json"
DASHBOARD.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")

current = f"""# cloud-hub-01 当前状态

**更新时间**: {now_iso()}
**根包**: V2.0 五维进攻授权版
**V1.1.22 工程包**: 已部署到 cloud-hub-01 与 Windows worker zip；运行验收为 partial。
**worker package**: {manifest.get('worker_version')} / `{manifest.get('package_hash')}`
**live_snapshot**: {live_snapshot.get('generated_at') or 'missing'} / `/opt/quant-fabric/04_reports/live_snapshot.json`

## Worker 状态

| 节点 | 当前版本 | 状态 | 说明 |
|---|---|---|---|
| local-01 | {heartbeats.get('local-01', {}).get('worker_version', 'N/A')} | {heartbeats.get('local-01', {}).get('status', 'N/A')} | V1.1.21 cooldown，不 poll task，V1.1.22 self_update pending |
| local-02 | {heartbeats.get('local-02', {}).get('worker_version', 'N/A')} | heartbeat stale after self_update | V1.1.22 self_update result success，但未恢复 V1.1.22 heartbeat |

## 当前卡点

- local-01 dry-run 尚未恢复 RUNNING；`_load_async_markets` SOCKS5 通过尚未被本机 evidence 验证。
- local-01 mem_avail 修复已在 V1.1.22 代码中，但旧 worker cooldown 阻断 self_update 领取。
- local-02 futures 自动化代码已入包，但 validation task 等待 V1.1.22 heartbeat 恢复。
- daemon live_snapshot 已落地，日报可读小 JSON 快照。
"""
CURRENT_STATUS.write_text(current, encoding="utf-8")

NEXT_ACTIONS.write_text(json.dumps({
    "updated_at": now_iso(),
    "actions": [
        {
            "pri": 0,
            "action": "人工或 bootstrap 拉起 local-01 worker 一次，使其领取 V1.1.22 self_update",
            "node": "local-01",
            "status": "required_once",
            "reason": "旧 V1.1.21 cooldown 不 poll task，Hub 无法单独投递 self_update",
        },
        {
            "pri": 1,
            "action": "恢复 local-02 worker heartbeat，确认 V1.1.22 package_hash 后执行 futures validation",
            "node": "local-02",
            "status": "post_update_heartbeat_missing",
        },
        {
            "pri": 2,
            "action": "local-01 V1.1.22 后执行 aiohttp_socks dependency + dry-run start validation",
            "node": "local-01",
            "status": "queued",
        },
        {
            "pri": 3,
            "action": "日报读取 live_snapshot.json",
            "node": "cloud-hub-01",
            "status": "ready",
        },
        {
            "pri": 4,
            "action": "V1.1.23 候选：worker bootstrap updater outside task poll + post-self-update pending_health watchdog",
            "node": "Codex",
            "status": "candidate",
        },
    ],
}, ensure_ascii=False, indent=2), encoding="utf-8")

CONTINUITY.write_text(f"""当前阶段: V1.1.22 工程包已部署，cloud-hub daemon/API/worker zip 已更新，live_snapshot 已生成。
当前卡点: local-01 旧 cooldown 不 poll，local-02 self_update 后无新 heartbeat，worker 侧运行验收尚未闭合。
下一步: 一次性拉起 local-01/local-02 worker 到 V1.1.22 后，队列中的 dependency/dry-run/futures validation 自动执行。
报告: {REPORT}
""", encoding="utf-8")

report = f"""# cloud-hub-01 V1.1.22 工程器官报告

**生成时间**: {now_iso()}

## 工程判断

V1.1.22 应进入最小施工包，但不能把所有 P0-P3 都视为已运行闭合。本轮已完成代码与中枢部署；worker 运行验收被旧 worker 自更新链路卡住。

根因层级:

1. P0/P1/P2/P6 的代码修复成立: aiohttp-socks 依赖器官、可靠内存探针、进程树 taskkill、config preserve、futures URL/config、task_min_survival、daemon live_snapshot。
2. local-01 的真阻塞不是 Hub 不派发，而是旧 V1.1.21 进入 cooldown 后不 poll task，导致 self_update 也领不到。
3. local-02 self_update 返回 success，但未产生 V1.1.22 heartbeat，说明 post-self-update pending_health 仍是工程债。

## 修改文件

{chr(10).join('- ' + x for x in evidence['modified_files'])}

## 部署 / 打包

- worker version: {manifest.get('worker_version')}
- package_hash: `{manifest.get('package_hash')}`
- cloud-hub-api: active
- self_operating_daemon: active
- live_snapshot: `{live_snapshot.get('generated_at')}`

## 验收结果

| 项 | 状态 |
|---|---|
| local-01 dry-run RUNNING | 未恢复 |
| `_load_async_markets` SOCKS5 通过 | 未验证，等待 local-01 V1.1.22 |
| worker mem_avail 真实值 | 未验证，local-01 仍 V1.1.21 cooldown |
| Freqtrade 进程树终止 | 代码已改 taskkill /F /T，未做 Windows 3x restart 验证 |
| daily_report live_snapshot | 已验证生成 `/opt/quant-fabric/04_reports/live_snapshot.json` |
| L02 futures handler | 代码已修，validation pending |

## 任务状态

```json
{json.dumps(task_status, ensure_ascii=False, indent=2)}
```

## 剩余工程债 / V1.1.23 候选

- worker bootstrap updater outside task polling: 解决 cooldown 状态下无法 self_update。
- post-self-update pending_health watchdog: self_update result success 后必须等 heartbeat version/hash 匹配才算完成。
- daily report 脚本显式改读 live_snapshot.json。

## 安全边界

- 未启动 live。
- 未改真实交易 API。
- 未停止 hub spot dry-run / live-config dry-run / freshness cron / 日报 cron。
"""
REPORT.write_text(report, encoding="utf-8")
print(str(REPORT))
