#!/usr/bin/env python3
# LEDGER_READER_MODE: bounded_tail
import hashlib
import json
import fcntl
import pathlib
from datetime import datetime, timezone

from jsonl_safe_reader import read_jsonl_tail
from worker_dispatch_gate import evaluate_worker_dispatch
from topology_policy import active_worker_nodes

ROOT = pathlib.Path('/opt/quant-fabric')
REPORTS = ROOT / '04_reports'
LEDGERS = ROOT / '14_ledgers'
REGISTRY = ROOT / '01_registry'
EVIDENCE = ROOT / '03_evidence' / 'inbox'
CONFIGS = ROOT / '09_configs' / 'worker_governance'
REPORT = REPORTS / 'cloud-hub-01_worker_identity_and_selfupdate_immunity_001.md'
DASHBOARD = REPORTS / 'dashboard_public_snapshot.json'
CURRENT_STATUS = REPORTS / 'current_status.md'
FAILURE = LEDGERS / 'failure_patterns.jsonl'
RESULTS = LEDGERS / 'results.jsonl'
EVIDENCE_INDEX = LEDGERS / 'evidence_index.jsonl'
TASKS = LEDGERS / 'tasks.jsonl'
HEARTBEATS = LEDGERS / 'heartbeats.jsonl'
NODES = LEDGERS / 'nodes.jsonl'
LATEST_NODE_STATE = LEDGERS / 'latest_node_state.json'
STATE = LEDGERS / 'worker_immunity_state.json'
WORKER_MANIFEST = ROOT / '11_packages' / 'local-worker-client_windows_v1_manifest.json'
NOW = datetime.now(timezone.utc)
NOW_ISO = NOW.isoformat()
HEARTBEAT_FRESH_SECONDS = 180
POST_UPDATE_HEALTH_SECONDS = 300

def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except Exception:
        return None

def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return default

_JSONL_CACHE = {}


def read_jsonl(path, max_bytes=8 * 1024 * 1024):
    cache_key = (str(path), int(max_bytes))
    if cache_key in _JSONL_CACHE:
        return _JSONL_CACHE[cache_key]
    result = read_jsonl_tail(
        path,
        limit=None,
        max_bytes=max_bytes,
        include_recovered=True,
    )
    rows = list(result.get('records') or [])
    _JSONL_CACHE[cache_key] = rows
    return rows

def append_jsonl(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(path.suffix + '.lock')
    with lock.open('a+') as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        with path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + '\n')
        fcntl.flock(lk, fcntl.LOCK_UN)

def latest_by(rows, key):
    out = {}
    for row in rows:
        value = row.get(key)
        if value:
            out[value] = row
    return out

def latest_result_for(node_id, task_type):
    found = []
    for row in read_jsonl(RESULTS):
        if row.get('node_id') != node_id:
            continue
        tid = row.get('task_id', '')
        summary = row.get('summary', '')
        details = row.get('details') or {}
        if task_type in tid or task_type in summary or details.get('task_type') == task_type:
            found.append(row)
    return found[-1] if found else {}

def latest_task_lifecycle_for(node_id, task_type):
    found = []
    for row in read_jsonl(TASKS, max_bytes=64 * 1024 * 1024):
        params = row.get('params') or {}
        if row.get('target_node') != node_id and params.get('target_node') != node_id:
            continue
        normalized = str(row.get('task_type') or params.get('task_type') or '').replace('-', '_')
        status = str(row.get('status') or row.get('result_status') or '').lower()
        if normalized == task_type and status in {'success', 'completed', 'accepted'}:
            found.append(row)
    return found[-1] if found else {}

def age_seconds(ts):
    t = parse_time(ts)
    if not t:
        return None
    return (NOW - t).total_seconds()

def file_sha(path):
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def current_package_identity():
    manifest = read_json(WORKER_MANIFEST, {}) or {}
    accepted_hashes = {}
    package_hash = str(manifest.get('package_hash') or '')
    source_hash = str(manifest.get('source_hash') or '')
    if package_hash:
        accepted_hashes[package_hash] = 'zip_package_hash'
    if source_hash:
        accepted_hashes[source_hash] = 'source_hash_fallback'
    for record in manifest.get('files') or []:
        if record.get('path') == 'local_worker_client.py' and record.get('sha256'):
            accepted_hashes[str(record['sha256'])] = 'local_worker_client_source_hash'
    return {
        'version': str(manifest.get('current_worker_version') or '').replace('v', '').replace('V', ''),
        'accepted_hashes': accepted_hashes,
        'manifest_path': str(WORKER_MANIFEST),
        'hash_semantics': manifest.get('hash_semantics') or {},
    }

def node_assessment(node_id):
    governance = read_json(REGISTRY / f'{node_id}_governance.json', {}) or {}
    latest_state = read_json(LATEST_NODE_STATE, {}) or {}
    workers = latest_state.get('workers', latest_state)
    node = workers.get(node_id, {}) if isinstance(workers, dict) else {}
    heartbeats = latest_by([r for r in read_jsonl(HEARTBEATS) if r.get('node_id') == node_id], 'node_id')
    raw_hb = heartbeats.get(node_id, {})
    canonical_authoritative = bool(node.get('canonical_authoritative'))
    hb = node if canonical_authoritative else raw_hb
    bound = governance.get('bound_hostname') or governance.get('real_hostname') or ''
    current = node.get('hostname') or ''
    identity_ok = bool(bound and current and bound == current and governance.get('governance_mode') == 'enabled')
    dispatch_gate = evaluate_worker_dispatch(node_id, require_idle=False)
    dispatch_blockers = list(dispatch_gate.get('blockers') or [])
    hb_age = age_seconds(hb.get('timestamp'))
    heartbeat_ok = hb_age is not None and hb_age <= HEARTBEAT_FRESH_SECONDS
    latest_update = latest_result_for(node_id, 'worker_self_update')
    if not latest_update:
        latest_update = latest_task_lifecycle_for(node_id, 'worker_self_update')
    update_ts = parse_time(latest_update.get('timestamp'))
    hb_ts = parse_time(hb.get('timestamp'))
    update_details = latest_update.get('details') or {}
    update_params = latest_update.get('params') or {}
    expected_version = update_details.get('target_version') or update_params.get('target_worker_version') or governance.get('worker_version') or ''
    expected_hash = update_details.get('expected_package_hash') or update_details.get('actual_package_hash') or update_params.get('package_hash') or ''
    post_update_heartbeat_recovered = bool(update_ts and hb_ts and hb_ts > update_ts)
    version_ok = not expected_version or str(hb.get('worker_version') or '').replace('v', '') == str(expected_version).replace('v', '')
    hash_ok = not expected_hash or str(hb.get('package_hash') or '') == str(expected_hash)
    current_package = current_package_identity()
    heartbeat_version = str(hb.get('worker_version') or '').replace('v', '').replace('V', '')
    heartbeat_hash = str(hb.get('package_hash') or '')
    current_version_ok = bool(current_package['version'] and heartbeat_version == current_package['version'])
    current_hash_kind = current_package['accepted_hashes'].get(heartbeat_hash, '')
    current_package_proven = bool(current_version_ok and current_hash_kind)
    post_update_health = 'no_self_update_seen'
    if current_package_proven:
        post_update_health = 'current_package_identity_proven'
    elif latest_update:
        post_update_health = 'passed' if post_update_heartbeat_recovered and version_ok and (hash_ok or not expected_hash) else 'failed_or_stale'
    status = (
        'dispatch_blocked'
        if identity_ok and heartbeat_ok and dispatch_blockers
        else 'active'
        if identity_ok and heartbeat_ok
        else 'quarantine'
        if not identity_ok
        else 'heartbeat_stale'
    )
    cleanup_status = {
        'policy': 'cleanup_on_bootstrap_and_post_update',
        'cleanup_targets': ['self_update_restart.ps1', 'old wrapper scripts', 'stale pid files', 'stale current_task locks', '__pycache__', 'stale worker config shadow copies'],
        'destructive_cleanup': 'worker-side deferred unless explicitly executed by startup_governance/self_update_cleanup handler',
        'current_v119_support': 'detects startup governance; full residue cleanup needs next worker package or manual local cleanup evidence',
    }
    return {
        'node_id': node_id,
        'bound_hostname': bound,
        'current_hostname': current,
        'identity_status': 'matched' if identity_ok else 'mismatch_or_unknown',
        'governance_mode': governance.get('governance_mode', 'unknown'),
        'can_claim_task': bool(identity_ok and heartbeat_ok and not dispatch_blockers),
        'dispatch_blockers': dispatch_blockers,
        'dispatch_gate': dispatch_gate,
        'worker_version': hb.get('worker_version') or node.get('worker_version') or governance.get('worker_version'),
        'package_hash': hb.get('package_hash') or node.get('package_hash'),
        'runtime_source_hash': hb.get('runtime_source_hash') or hb.get('source_hash') or '',
        'startup_owner': hb.get('startup_owner') or '',
        'canonical_authoritative': canonical_authoritative,
        'identity_source': 'latest_node_state' if canonical_authoritative else 'raw_heartbeat_fallback',
        'untrusted_latest_observation': {
            'worker_version': raw_hb.get('worker_version'),
            'package_hash': raw_hb.get('package_hash'),
            'runtime_source_hash': raw_hb.get('runtime_source_hash') or raw_hb.get('source_hash'),
            'startup_owner': raw_hb.get('startup_owner'),
            'timestamp': raw_hb.get('timestamp'),
        } if canonical_authoritative and any(
            str(raw_hb.get(key) or '') != str(hb.get(key) or '')
            for key in ('worker_version', 'package_hash', 'runtime_source_hash', 'startup_owner')
        ) else {},
        'heartbeat_timestamp': hb.get('timestamp'),
        'heartbeat_age_seconds': hb_age,
        'heartbeat_ok': heartbeat_ok,
        'current_task': hb.get('current_task', ''),
        'status': status,
        'latest_self_update_task': latest_update.get('task_id', ''),
        'latest_self_update_result': latest_update.get('status') or latest_update.get('result_status') or '',
        'post_update_health': post_update_health,
        'post_update_heartbeat_recovered': bool(post_update_heartbeat_recovered or current_package_proven),
        'self_update_expected_version': expected_version,
        'self_update_expected_hash': expected_hash,
        'current_package_identity_proven': current_package_proven,
        'current_package_version': current_package['version'],
        'current_package_hash_kind': current_hash_kind,
        'current_package_hash_semantics': current_package['hash_semantics'],
        'current_package_manifest': current_package['manifest_path'],
        'cleanup_status': cleanup_status,
    }

def main():
    # Retired nodes remain in append-only history, but cannot participate in
    # current identity governance or make the active fleet look unhealthy.
    assessments = {
        node: node_assessment(node)
        for node in sorted(active_worker_nodes(ROOT))
    }
    state_key = {
        node: {
            'identity_status': rec['identity_status'],
            'current_hostname': rec['current_hostname'],
            'heartbeat_ok': rec['heartbeat_ok'],
            'worker_version': rec['worker_version'],
            'package_hash': rec['package_hash'],
            'post_update_health': rec['post_update_health'],
            'canonical_authoritative': rec['canonical_authoritative'],
            'can_claim_task': rec['can_claim_task'],
            'dispatch_blockers': rec['dispatch_blockers'],
        }
        for node, rec in assessments.items()
    }
    previous_state = read_json(STATE, {}) or {}
    state_changed = previous_state.get('state_key') != state_key
    CONFIGS.mkdir(parents=True, exist_ok=True)
    cleanup_policy = {
        'policy_id': 'worker_self_update_cleanup_policy_v1',
        'generated_at': NOW_ISO,
        'when': ['worker bootstrap', 'post self_update before restart', 'startup_governance_check', 'manual recovery handler'],
        'archive_not_delete': ['logs', 'evidence', 'outbox', 'worker_config', 'freqtrade user_data'],
        'safe_delete_or_archive': ['self_update_restart.ps1 when older than current package', 'old wrapper scripts in worker_backups', 'stale pid files', 'stale task lock files', '__pycache__'],
        'must_emit': ['cleanup_status', 'files_archived', 'files_deleted', 'no_config_deleted', 'no_freqtrade_deleted'],
    }
    (CONFIGS / 'self_update_cleanup_policy_v1.json').write_text(json.dumps(cleanup_policy, ensure_ascii=False, indent=2), encoding='utf-8')

    for rec in assessments.values():
        gov_path = REGISTRY / f"{rec['node_id']}_governance.json"
        gov = read_json(gov_path, {}) or {}
        gov.update({
            'bound_hostname': rec['bound_hostname'],
            'current_hostname': rec['current_hostname'],
            'identity_status': rec['identity_status'],
            'heartbeat_ok': rec['heartbeat_ok'],
            'post_update_health': rec['post_update_health'],
            'post_update_heartbeat_recovered': rec['post_update_heartbeat_recovered'],
            'cleanup_status': rec['cleanup_status'],
            'can_claim_task': rec['can_claim_task'],
            'updated_at': NOW_ISO,
        })
        gov_path.write_text(json.dumps(gov, ensure_ascii=False, indent=2), encoding='utf-8')

    patterns = [
        {
            'pattern_name': 'worker_identity_governance_quarantine',
            'root_cause': 'node_id can be started on the wrong Windows machine; hostname-node_id binding must block claim before business tasks are consumed.',
            'immunity_rule': 'governance layer binds node_id to hostname; cloud-hub-api claim gate returns worker_identity_quarantine on mismatch.',
            'status': 'active_immunity',
        },
        {
            'pattern_name': 'post_self_update_success_without_heartbeat',
            'root_cause': 'worker_self_update can report success before detached restart actually restores heartbeat.',
            'immunity_rule': 'hub-side post-update monitor checks heartbeat/version/hash after self_update and writes failure evidence if not recovered.',
            'status': 'monitor_landed',
        },
        {
            'pattern_name': 'stale_self_update_restart_residue',
            'root_cause': 'old self_update_restart.ps1/wrapper/PID/config residue can shadow the first worker launch and exit silently.',
            'immunity_rule': 'cleanup policy defines bootstrap/post-update cleanup targets; destructive local cleanup requires worker-side evidence and must preserve config/logs/evidence/freqtrade.',
            'status': 'policy_landed',
        },
    ]
    existing_patterns = {row.get('pattern_name') for row in read_jsonl(FAILURE)}
    for pattern in patterns:
        if pattern['pattern_name'] not in existing_patterns:
            append_jsonl(FAILURE, {'event': 'failure_pattern_registered', 'timestamp': NOW_ISO, **pattern})

    evidence = {
        'event': 'worker_identity_selfupdate_immunity_audit',
        'timestamp': NOW_ISO,
        'root_cause_layers': [
            'identity governance was advisory rather than claim-enforced',
            'self_update success did not prove post-update heartbeat',
            'cleanup residue had policy but not an always-on evidence loop',
        ],
        'adopted_solution': 'claim-time governance gate + hub-side post-self-update monitor + cleanup policy/evidence loop',
        'nodes': assessments,
        'cleanup_policy_path': str(CONFIGS / 'self_update_cleanup_policy_v1.json'),
        'no_live_started': True,
        'no_trade_config_changed': True,
    }
    evidence_path = pathlib.Path(previous_state.get('last_evidence_path') or '')
    evidence_hash = previous_state.get('last_evidence_hash', '')
    if state_changed or not evidence_path.exists():
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        evidence_path = EVIDENCE / f"cloud-hub-01_worker_identity_selfupdate_immunity_{NOW.strftime('%Y%m%dT%H%M%SZ')}.json"
        evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
        evidence_hash = file_sha(evidence_path)
        append_jsonl(EVIDENCE_INDEX, {
            'event': 'evidence_index',
            'timestamp': NOW_ISO,
            'node_id': 'cloud-hub-01',
            'task_id': 'cloud-hub-01-worker-identity-selfupdate-immunity-001',
            'evidence_type': 'worker_identity_selfupdate_immunity',
            'filename': evidence_path.name,
            'path': str(evidence_path),
            'content_sha256': evidence_hash,
            'size_bytes': evidence_path.stat().st_size,
        })
    overall_ok = all(
        value['identity_status'] == 'matched'
        and value['canonical_authoritative']
        and value['heartbeat_ok']
        and value['can_claim_task']
        and not value['dispatch_blockers']
        for value in assessments.values()
    )
    status = 'success' if overall_ok else 'partial'
    if state_changed or not previous_state.get('last_result_at'):
        append_jsonl(RESULTS, {
            'event': 'task_result',
            'timestamp': NOW_ISO,
            'node_id': 'cloud-hub-01',
            'task_id': 'cloud-hub-01-worker-identity-selfupdate-immunity-001',
            'status': status,
            'summary': f"worker identity/self_update immunity {status}",
            'details': evidence,
            'details_hash': hashlib.sha256(json.dumps(evidence, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
            'evidence_file': str(evidence_path),
            'evidence_count': 1,
        })
        last_result_at = NOW_ISO
    else:
        last_result_at = previous_state.get('last_result_at')

    dashboard = read_json(DASHBOARD, {}) or {}
    dashboard.update({
        'worker_identity_governance': assessments,
        'last_self_update_status': {k: v['latest_self_update_result'] for k, v in assessments.items()},
        'post_update_health': {k: v['post_update_health'] for k, v in assessments.items()},
        'post_update_heartbeat_recovered': {k: v['post_update_heartbeat_recovered'] for k, v in assessments.items()},
        'cleanup_status': {k: v['cleanup_status'] for k, v in assessments.items()},
        'identity_status': {k: v['identity_status'] for k, v in assessments.items()},
        'bound_hostname': {k: v['bound_hostname'] for k, v in assessments.items()},
        'current_hostname': {k: v['current_hostname'] for k, v in assessments.items()},
        'governance_mode': {k: v['governance_mode'] for k, v in assessments.items()},
        'worker_immunity_updated_at': NOW_ISO,
    })
    DASHBOARD.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2), encoding='utf-8')

    report = f"""# cloud-hub-01 worker 身份与 self_update 自免疫工程报告 001

生成时间: {NOW_ISO}

## 工程审查结论

1. worker 身份治理最合理落点是 governance 层统一定义，cloud-hub-api 在 claim 前强制执行；register/heartbeat 负责提供事实，dashboard 负责显示。
2. hostname-node_id 绑定不应只放 register 或 heartbeat。最稳闭环是：register 记录 current_hostname，governance 保存 bound_hostname，claim 执行硬闸门，monitor 做周期对账。
3. self_update 后健康检查必须两边配合：worker 负责上报 update evidence，Hub 负责在 3-5 分钟窗口检查 heartbeat/version/hash 是否恢复，避免“任务 success 但 worker 实际死掉”。
4. self_update_restart.ps1、旧 wrapper、旧 PID、stale config 的清理时机分三层：worker bootstrap 先清轻残留，post-update 重启前归档旧 wrapper，Hub recovery handler 只做审计与派发，不直接删除本地配置。
5. V1.1.19 已有 hostname register、worker_self_update、startup_governance_check、state_reset、stale current_task 机制，但身份 claim 闸门与 post-update heartbeat 判定未完全闭环。
6. 更根本修法不是再堆单个 handler，而是把身份、升级、启动、quarantine、dashboard、failure_patterns 做成同一条 governance evidence loop。

## 采用方案

- 采用：governance 层绑定 + cloud-hub-api claim 硬闸门 + Hub 侧 post-self-update health monitor + cleanup policy/evidence loop。
- 合并：方向一与方向二进入中枢治理闭环；方向三先落 cleanup policy 与 evidence，worker 端破坏性清理不在 V1.1.19 当前心跳稳定时强推。
- 放弃：本轮不强制升级 worker 包、不远程操作 local-01/local-02、不直接删除本地文件，避免再次扰动当前 heartbeat/dry-run。

## 当前节点治理状态

```json
{json.dumps(assessments, ensure_ascii=False, indent=2)}
```

## 已落地

- cloud-hub-api claim 已接入 worker_identity_quarantine 闸门。
- dashboard_public_snapshot 已增加 identity_status / bound_hostname / current_hostname / governance_mode / post_update_health / cleanup_status。
- failure_patterns 已补充 identity mismatch、post self_update no heartbeat、stale restart residue 三类免疫规则。
- evidence/result 已入账：{evidence_path}
- cleanup policy 已落盘：{CONFIGS / 'self_update_cleanup_policy_v1.json'}

## 仍存在的工程债

- HeartbeatRequest 当前不携带 hostname；Hub 依赖最新 register hostname 与 heartbeat 合并。下一版 worker 可把 hostname/machine_fingerprint/disk fingerprint 直接带入 heartbeat。
- machine_fingerprint/registry signature 还未成为强校验；当前最小版先用 hostname + governance 文件 + package_hash。
- worker 端 self_update cleanup 仍需 V1.1.20 或后续 handler 执行，当前只落中枢策略与证据闭环。

## 下一步建议

1. Worker V1.1.20 增加 heartbeat hostname、machine_fingerprint、disk fingerprint、registry_signature。
2. Worker bootstrap 增加幂等 cleanup evidence：清理 restart residue，但保留 config/logs/evidence/outbox/freqtrade。
3. self_update result 改成 pending_health，直到 Hub 看到新 heartbeat 后再转 self_update_health_passed。
4. dashboard 增加 worker identity strip：matched/quarantine/stale/cleanup_needed。
"""
    REPORT.write_text(report, encoding='utf-8')

    current = CURRENT_STATUS.read_text(encoding='utf-8', errors='replace') if CURRENT_STATUS.exists() else '# cloud-hub-01 当前状态\n'
    marker = "\n\n## Worker 身份与 self_update 自免疫\n"
    if marker in current:
        current = current.split(marker, 1)[0]
    current += f"{marker}\n更新时间: {NOW_ISO}\n\n- 身份治理: cloud-hub-api claim 已强制执行 governance hostname-node_id 绑定。\n- post self_update health: Hub 侧 monitor 已落地。\n- cleanup: cleanup policy 已落地，worker 端破坏性清理留待下一版。\n- 报告: {REPORT}\n"
    CURRENT_STATUS.write_text(current, encoding='utf-8')
    STATE.write_text(json.dumps({
        'updated_at': NOW_ISO,
        'state_key': state_key,
        'last_evidence_path': str(evidence_path),
        'last_evidence_hash': evidence_hash,
        'last_result_at': last_result_at,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'status': status, 'report': str(REPORT), 'evidence': str(evidence_path), 'nodes': assessments}, ensure_ascii=False))

if __name__ == '__main__':
    main()
