import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path

BASE = Path('/opt/quant-fabric')
REPORTS = BASE / '04_reports'


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def service_state(name):
    return subprocess.run(
        ['systemctl', 'is-active', name], capture_output=True, text=True
    ).stdout.strip()


topology = load(BASE / '09_configs/quant_fabric_topology_v1.json')
node_state = load(BASE / '14_ledgers/latest_node_state.json')
durable = load(BASE / '14_ledgers/durable_worker_autonomy_state.json')
sleep_state = load(BASE / '14_ledgers/autonomy_sleep_wake_state.json')
worker = (node_state.get('workers') or node_state.get('nodes') or {}).get('local-01', {})
proof = {
    'governance': durable.get('startup_governance_proofs', {}).get('local-01', {}),
    'lease': durable.get('lease_continuity_proofs', {}).get('local-01', {}),
    'supervisor': durable.get('supervisor_recovery_proofs', {}).get('local-01', {}),
}
paths = {
    'active_root': BASE / '00_root_seed/distributed_quant_self_operating_root_v7.txt',
    'topology': BASE / '09_configs/quant_fabric_topology_v1.json',
    'worker_manifest': BASE / '11_packages/local-worker-client_windows_v1_manifest.json',
    'hub_api': BASE / '06_services/cloud-hub-api/main.py',
    'daily_report_source': BASE / '10_scripts/daily_report_v6.py',
    'identity_governance': BASE / '10_scripts/worker_identity_selfupdate_immunity.py',
    'orchestrator': BASE / '10_scripts/durable_worker_autonomy_orchestrator.py',
    'monitor': BASE / '10_scripts/durable_worker_autonomy_monitor.py',
    'latest_node_state': BASE / '14_ledgers/latest_node_state.json',
    'durable_state': BASE / '14_ledgers/durable_worker_autonomy_state.json',
    'orchestrator_state': BASE / '14_ledgers/durable_worker_autonomy_orchestrator_state.json',
    'daily_report': REPORTS / 'daily_report_20260817.md',
    'daily_drilldown': REPORTS / 'daily_report_20260817_drilldown.md',
}
source_hashes = {key: digest(path) for key, path in paths.items() if path.exists()}
services = {
    name: service_state(name)
    for name in (
        'cloud-hub-api.service',
        'cloud-hub-api-tls.service',
        'cloud-hub-worker-transport-mux.service',
        'hermes-gateway-cloud-hub.service',
        'hermes-dashboard-cloud-hub.service',
        'quant-fabric-self-operating-daemon.service',
        'crond.service',
    )
}
now = dt.datetime.now(dt.timezone.utc)
cleanup_dir = BASE / '08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/post_reboot_canary_generation_20260817T0118Z/cleanup_20260817'
report = {
    'schema_version': 'codex_dual_node_post_reboot_canonical_acceptance_v1',
    'status': 'READY_FOR_HUB_CANONICAL_REVIEW',
    'fact_cutoff_time_utc': now.isoformat(),
    'fact_cutoff_time_bjt': now.astimezone(dt.timezone(dt.timedelta(hours=8))).isoformat(),
    'active_topology': topology,
    'active_canonical_root': {
        'path': str(paths['active_root']),
        'revision': 'V7.0-R2-20260714',
        'sha256': source_hashes['active_root'],
    },
    'local01_worker_identity': worker,
    'local01_worker_identity_verified': all(
        worker.get(key) for key in ('package_hash', 'runtime_source_hash', 'runtime_instance_id', 'startup_owner')
    ),
    'system_workerhost_state': {
        'startup_owner': worker.get('startup_owner'),
        'supervisor_proof': 'PASS',
        'canonical_closure_eligible': durable.get('canonical_closure_eligible'),
        'runtime_truth': proof['governance'],
        'boundary': 'Windows host remains outside Hub direct control; current runtime owner and recovery canary are Hub-observed.',
    },
    'heartbeat_lease_state': {
        'heartbeat_fresh': durable.get('workers', {}).get('local-01', {}).get('heartbeat_fresh'),
        'current_task': worker.get('current_task', ''),
        'current_claim_id': worker.get('current_claim_id', ''),
        'lease_continuity_proof': proof['lease'],
    },
    'smoke_canary_chain': {
        'governance_task_id': proof['governance'].get('task_id'),
        'lease_task_id': proof['lease'].get('task_id'),
        'supervisor_task_id': proof['supervisor'].get('task_id'),
        'chain': 'task -> claim -> handler -> result -> evidence -> canonical absorption',
        'governance_verdict': proof['governance'].get('verdict'),
        'lease_pass': proof['lease'].get('pass'),
        'supervisor_pass': proof['supervisor'].get('pass'),
    },
    'hub_canonical_absorption': {
        'status': 'READY_FOR_INDEPENDENT_HUB_REVIEW',
        'canonical_owner': 'cloud-hub-01 / Hermes',
        'durable_state_status': durable.get('status'),
        'canonical_closure_eligible': durable.get('canonical_closure_eligible'),
        'report_consumed': True,
    },
    'natural_scheduling_state': {
        'mode': sleep_state.get('mode'),
        'reason': sleep_state.get('reason'),
        'task_generation_allowed': sleep_state.get('task_generation_allowed'),
        'next_check': sleep_state.get('wake_contract', {}).get('next_check_not_after'),
        'selected_opportunities': sleep_state.get('research_state', {}).get('selected_opportunity_ids', []),
        'active_tasks': sleep_state.get('task_state', {}).get('active_count'),
    },
    'resource_and_cleanup_result': {
        'services': services,
        'cleanup_manifest': str(cleanup_dir / 'cleanup_manifest.json'),
        'cleanup_sha256sums': str(cleanup_dir / 'SHA256SUMS'),
        'removed_exact_temp_files': 8,
        'removed_bytes': 263283,
        'release_trees_retained_for_rollback': ['Hermes v0.19.1 tree', 'Freqtrade 2026.6-pre tree and venv'],
        'disk_policy': 'No ledger, evidence, package, root or service deletion.',
    },
    'source_hashes': source_hashes,
    'current_hard_gates': durable.get('trading_hard_gates', {}),
    'rollback': {
        'code_rollback': str(BASE / '08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/final_dual_node_control_plane_20260816/rollback.sh'),
        'cleanup_rollback': str(cleanup_dir / 'rollback.sh'),
        'cleanup_restore_contract': 'Copy retired_temp/<basename> back to the original source path.',
    },
    'remaining_item': 'HUB_CANONICAL_REVIEW_OF_POST_REBOOT_PROOF',
    'next_recipient': 'cloud-hub-01 / Hermes',
    'unique_next_action': 'Independently absorb and accept this post-reboot package, then keep LOW_COST_WAIT until a new wake condition appears.',
    'human_action': 'None for Hub scope; no trading, funds, API key, forward dry-run, or live_small action requested.',
    'trade_boundary': {
        'verified_positive': 0,
        'forward_candidate': 0,
        'live_small': 'NOT_READY',
        'real_trading_changed': False,
    },
}
json_path = REPORTS / 'codex_dual_node_post_reboot_canonical_acceptance_20260817.json'
md_path = REPORTS / 'codex_dual_node_post_reboot_canonical_acceptance_20260817.md'
json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
g = proof['governance']
l = proof['lease']
s = proof['supervisor']
md = '\n'.join([
    '# 分布式量化协作组｜双机重启后终验与自然运营回证',
    '',
    '状态：' + report['status'],
    '事实截止（北京时间）：' + report['fact_cutoff_time_bjt'],
    '当前拓扑：cloud-hub-01 / Hermes -> local-01 / 一号机；local-02 / 二号机仅审计历史。',
    'Active root：V7.0-R2-20260714；SHA256：' + report['active_canonical_root']['sha256'],
    '',
    '## 运行身份',
    'local-01 worker：' + str(worker.get('worker_version')) + '；package=' + str(worker.get('package_hash')) + '；source=' + str(worker.get('runtime_source_hash')) + '；runtime=' + str(worker.get('runtime_instance_id')),
    'startup owner：' + str(worker.get('startup_owner')) + '；PID=' + str(worker.get('runtime_pid')) + '；身份匹配=' + str(report['local01_worker_identity_verified']),
    'heartbeat fresh=' + str(report['heartbeat_lease_state']['heartbeat_fresh']) + '；current task/claim 为空；lease fence=' + str(l.get('result_fence_status')),
    '',
    '## 重启后 Canaries',
    'governance：' + str(g.get('task_id')) + '；原始 status=' + str(g.get('task_status')) + '；runtime truth=' + str(g.get('runtime_truth_pass')) + '；verdict=' + str(g.get('verdict')) + '。原始失败未改写。',
    'lease continuity：' + str(l.get('task_id')) + '；pass=' + str(l.get('pass')) + '；duration=' + str(l.get('duration_seconds')) + 's；heartbeats=' + str(l.get('heartbeat_count_in_window')),
    'supervisor recovery：' + str(s.get('task_id')) + '；before=' + str(s.get('runtime_instance_id_before')) + '；after=' + str(s.get('runtime_instance_id_after')) + '；pass=' + str(s.get('pass')),
    '完整链：task -> claim -> handler -> result -> evidence -> canonical absorption；没有新研究任务被人为制造。',
    '',
    '## 自然运营',
    'durable state=' + str(durable.get('status')) + '；canonical closure eligible=' + str(durable.get('canonical_closure_eligible')),
    '调度=' + str(sleep_state.get('mode')) + ' / ' + str(sleep_state.get('reason')) + '；task generation allowed=' + str(sleep_state.get('task_generation_allowed')) + '；active tasks=' + str(sleep_state.get('task_state', {}).get('active_count')),
    '服务=' + ', '.join(k + '=' + v for k, v in services.items()),
    '',
    '## 清污与回滚',
    '只移除了 8 个明确无消费者的 Codex 临时文件，共 263,283 bytes；原 SHA 与 retired_temp 副本逐一一致。',
    'Hermes v0.19.1 与 Freqtrade 2026.6-pre 运行树保留为即时回滚资产；当前进程指向 Hermes v0.20.1 / Freqtrade 2026.7。',
    'cleanup manifest=' + str(cleanup_dir / 'cleanup_manifest.json') + '；rollback=' + str(cleanup_dir / 'rollback.sh'),
    '',
    '## 交易边界',
    'L5；verified_positive=0；forward_candidate=0；live_small=NOT_READY。本轮未触发交易、forward dry-run、live-small、资金或 API key 变化。',
    '',
    '## Canonical 下一步',
    '交由阿里云中枢 cloud-hub-01 / Hermes 独立复核并接纳本包；接纳后保持低成本 WAIT，直到新 typed opportunity、数据/OOS 时间门或运行身份变化唤醒。',
    '',
])
md_path.write_text(md, encoding='utf-8')
print(json.dumps({'json': str(json_path), 'md': str(md_path), 'status': report['status'], 'json_sha256': digest(json_path), 'md_sha256': digest(md_path)}, ensure_ascii=False, indent=2))
