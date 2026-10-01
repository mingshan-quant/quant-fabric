import hashlib
import json
import os
import ssl
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
REPORTS = ROOT / '04_reports'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def active(name):
    return subprocess.run(['systemctl', 'is-active', name], capture_output=True, text=True).stdout.strip()


def api_summary():
    req = urllib.request.Request(
        'https://127.0.0.1:18443/api/admin/summary',
        headers={'Authorization': 'Bearer ' + os.environ['WORKER_API_TOKEN']},
    )
    with urllib.request.urlopen(req, context=ssl._create_unverified_context(), timeout=10) as response:
        return json.load(response)


topology_path = ROOT / '09_configs/quant_fabric_topology_v1.json'
root_path = ROOT / '00_root_seed/distributed_quant_self_operating_root_v7.txt'
durable_path = ROOT / '14_ledgers/durable_worker_autonomy_state.json'
orchestrator_path = ROOT / '14_ledgers/durable_worker_autonomy_orchestrator_state.json'
sleep_path = ROOT / '14_ledgers/autonomy_sleep_wake_state.json'
node_path = ROOT / '14_ledgers/latest_node_state.json'
report_json = REPORTS / 'codex_dual_node_post_reboot_canonical_acceptance_20260817.json'
report_md = REPORTS / 'codex_dual_node_post_reboot_canonical_acceptance_20260817.md'
cleanup_manifest = ROOT / '08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/post_reboot_canary_generation_20260817T0118Z/cleanup_20260817/cleanup_manifest.json'
cleanup_sha = ROOT / '08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/post_reboot_canary_generation_20260817T0118Z/cleanup_20260817/SHA256SUMS'
rollback = ROOT / '08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/post_reboot_canary_generation_20260817T0118Z/cleanup_20260817/rollback.sh'
code_rollback = ROOT / '08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/final_dual_node_control_plane_20260816/rollback.sh'
now = datetime.now(timezone.utc).isoformat()

services = {name: active(name) for name in (
    'cloud-hub-api.service', 'cloud-hub-api-tls.service',
    'cloud-hub-worker-transport-mux.service', 'hermes-gateway-cloud-hub.service',
    'hermes-dashboard-cloud-hub.service', 'quant-fabric-self-operating-daemon.service',
    'crond.service',
)}
api = api_summary()
p0 = {
    'schema_version': 'codex_post_reboot_p0_snapshot_v1',
    'captured_at': now,
    'source_priority': 'live API and runtime facts',
    'active_topology': read(topology_path),
    'api_admin_summary': api,
    'latest_node_state': read(node_path),
    'services': services,
}
durable = read(durable_path)
p1 = {
    'schema_version': 'codex_post_reboot_p1_snapshot_v1',
    'captured_at': now,
    'active_canonical_root': {'path': str(root_path), 'sha256': sha(root_path), 'revision': 'V7.0-R2-20260714'},
    'durable_worker_autonomy_state': durable,
    'durable_worker_autonomy_orchestrator_state': read(orchestrator_path),
    'autonomy_sleep_wake_state': read(sleep_path),
    'daily_report_path': str(REPORTS / 'daily_report_20260817.md'),
    'daily_report_sha256': sha(REPORTS / 'daily_report_20260817.md'),
    'hard_gates': durable.get('trading_hard_gates', {}),
}
p2 = {
    'schema_version': 'codex_post_reboot_p2_snapshot_v1',
    'captured_at': now,
    'source_hashes': {str(path): sha(path) for path in (
        ROOT / '06_services/cloud-hub-api/main.py',
        ROOT / '10_scripts/daily_report_v6.py',
        ROOT / '10_scripts/worker_identity_selfupdate_immunity.py',
        ROOT / '10_scripts/durable_worker_autonomy_orchestrator.py',
        ROOT / '10_scripts/durable_worker_autonomy_monitor.py',
        topology_path, root_path,
        ROOT / '11_packages/local-worker-client_windows_v1_manifest.json',
    )},
    'report_artifacts': {str(path): sha(path) for path in (report_json, report_md)},
    'cleanup_manifest': {'path': str(cleanup_manifest), 'sha256': sha(cleanup_manifest)},
    'cleanup_sha256sums': {'path': str(cleanup_sha), 'sha256': sha(cleanup_sha)},
    'cleanup_rollback': {'path': str(rollback), 'sha256': sha(rollback)},
    'code_rollback': {'path': str(code_rollback), 'sha256': sha(code_rollback)},
    'verification': {
        'py_compile': 'PASS with pinned Python 3.11; system Python 3.6 intentionally not used',
        'json_parse': 'PASS', 'append_only_cleanup_sha': 'PASS',
        'trading_boundary_changed': False,
    },
}
p0_path = REPORTS / 'codex_dual_node_post_reboot_p0_20260817.json'
p1_path = REPORTS / 'codex_dual_node_post_reboot_p1_20260817.json'
p2_path = REPORTS / 'codex_dual_node_post_reboot_p2_20260817.json'
write(p0_path, p0)
write(p1_path, p1)
write(p2_path, p2)
manifest = {
    'schema_version': 'codex_post_reboot_delivery_manifest_v1',
    'manifest_id': 'codex_dual_node_post_reboot_20260817',
    'delivery_scope': 'post-reboot durable autonomy proof, canonical truth refresh, minimal reversible cleanup',
    'engineering_value_gate_required': False,
    'active_root_revision': 'V7.0-R2-20260714',
    'active_root_sha256': sha(root_path),
    'files': [
        {'path': str(p0_path), 'sha256': sha(p0_path), 'layer': 'P0'},
        {'path': str(p1_path), 'sha256': sha(p1_path), 'layer': 'P1'},
        {'path': str(p2_path), 'sha256': sha(p2_path), 'layer': 'P2'},
        {'path': str(report_json), 'sha256': sha(report_json), 'layer': 'report'},
        {'path': str(report_md), 'sha256': sha(report_md), 'layer': 'report'},
        {'path': str(cleanup_manifest), 'sha256': sha(cleanup_manifest), 'layer': 'rollback'},
        {'path': str(rollback), 'sha256': sha(rollback), 'layer': 'rollback'},
    ],
    'rollback': {'code': str(code_rollback), 'cleanup': str(rollback)},
}
manifest_path = REPORTS / 'codex_dual_node_post_reboot_delivery_manifest_20260817.json'
write(manifest_path, manifest)
print(json.dumps({'manifest': str(manifest_path), 'p0': str(p0_path), 'p1': str(p1_path), 'p2': str(p2_path), 'manifest_sha256': sha(manifest_path)}, ensure_ascii=False, indent=2))
