#!/usr/bin/env python3
"""Read only exact Hub publication/auth shape; materialize only sanitized bytes."""
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
KNOWLEDGE = HERE.parent
sys.path.insert(0, str(KNOWLEDGE))
from publication_contract import bounded_read, digest, load_projection, write_json, atomic_write

SSH = ['/usr/bin/ssh', '-F', '/dev/null', '-i', '/Users/dengmingshan/.ssh/aliyun_cloud_hub_01',
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ClearAllForwardings=yes',
       '-o', 'ConnectTimeout=8', '-o', 'LogLevel=ERROR', 'root@47.239.19.85',
       '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -']

PROBE = r'''
import datetime, hashlib, importlib.util, os, signal, socket, stat, urllib.request, subprocess, re
signal.alarm(25)
identity()
root = Path('/opt/quant-fabric')
base = root / '04_reports' / MISSION / 'knowledge'
manifest_bytes = bounded_read(base / 'publication.json')
manifest, docs = load_projection(base / 'publication.json')
if len(docs) != 1 or docs[0]['name'] != 'latest_handoff.md' or docs[0]['key'] != 'latest_handoff':
    raise ContractError('EXACT_HANDOFF_ONLY')
body = docs[0]['content']
if bounded_read(base / 'publication.json') != manifest_bytes or bounded_read(base / 'latest_handoff.md') != body:
    raise ContractError('SOURCE_CHANGED_RETRY')
pins = {}
for relative in [
    '10_scripts/observer_knowledge_projection.py',
    '10_scripts/qf_knowledge_publication/native_backend.py',
    '10_scripts/qf_knowledge_publication/publisher.py',
    '10_scripts/canonical_delivery_registry.py', '10_scripts/hub_canonical_accept.py',
    '10_scripts/observer_candidate_bridge.py', '10_scripts/hermes_review_once.py',
    '10_scripts/research_governance_consumer.py', '10_scripts/governance_observer_receiver.py',
    '09_configs/research_governance_consumer_v1.json',
    '04_reports/' + MISSION + '/governance-consumer/hermes_review_once.py',
    '00_root_seed/current_root_package.json',
    '09_configs/v9_r2_compatibility_contract.json',
    '04_reports/v9_r2_compatibility_repair_criteria_20260825.json']:
    p = root / relative
    pins[relative] = digest(bounded_read(p, 1048576)) if p.is_file() else None
home = root / '09_configs/hermes'
auth = {}
for name in ['google_token.json', 'google_client_secret.json']:
    p = home / name
    auth[name] = {'present': p.exists(), 'symlink': p.is_symlink()}
    # No credential contents, hashes, environment or credential discovery scans.
runtime = root / '06_services/hermes/hermes-agent'
for relative in ['venv/bin/hermes', 'hermes_cli/_parser.py',
                 'skills/productivity/google-workspace/scripts/google_api.py']:
    p = runtime / relative
    pins['hermes/' + relative] = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
deps = {}
for name in ['googleapiclient', 'google.auth', 'google_auth_httplib2', 'httplib2']:
    try: deps[name] = importlib.util.find_spec(name) is not None
    except ImportError: deps[name] = False
jobs_raw = bounded_read(home / 'cron/jobs.json', 2097152)
jobs_obj = json.loads(jobs_raw)
jobs = jobs_obj.get('jobs', []) if isinstance(jobs_obj, dict) else jobs_obj
if isinstance(jobs, dict): jobs = list(jobs.values())
job_summary = []
for job in jobs:
    name = job.get('name', '')
    if re.search(r'knowledge|google|drive|semantic-review|delivery-observer|canonical.*accept', name, re.I):
        job_summary.append({k: job.get(k) for k in ['id','name','enabled','paused','no_agent','script']})
units = subprocess.run(['systemctl','list-unit-files','--no-pager','--no-legend'],
    capture_output=True, text=True, timeout=5)
matching_units = [line.split()[0] for line in units.stdout.splitlines()
    if re.search(r'google|drive|knowledge', line.split()[0], re.I)]
cron_mentions = []
for directory in [root / '09_configs/hermes/scripts', Path('/etc/cron.d')]:
    files = sorted(directory.iterdir())
    if len(files) > 300: raise ContractError('CRON_INVENTORY_LIMIT')
    for p in files:
        if not p.is_file() or p.is_symlink() or p.stat().st_size > 262144: continue
        content = bounded_read(p,262144)
        if any(token in content for token in [b'qf_knowledge_publication',b'projection_publisher',b'google_api.py',b'google_token.json']):
            cron_mentions.append(str(p))
print(json.dumps({'checked_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'host_identity_verified': True, 'hub_writes': 0, 'manifest_path': str(base / 'publication.json'),
    'body_path': str(base / 'latest_handoff.md'), 'manifest_text': manifest_bytes.decode(),
    'body_text': body.decode(), 'manifest_sha256': digest(manifest_bytes),
    'body_sha256': digest(body), 'revision': manifest['revision'], 'source_pins': pins,
    'native_auth': {'credential_path_shape': auth, 'dependencies': deps,
      'background_auth_verified': False, 'refresh_attempted': False,
      'probe_interpreter': sys.executable,
      'status': 'EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT' if not auth['google_token.json']['present']
         else 'PRESENT_NOT_AUTHENTICATED'}, 'runtime_directory': runtime.resolve().name,
    'scheduler_inventory': {'jobs_sha256': digest(jobs_raw), 'matching_jobs': job_summary,
        'unit_inventory_ok': units.returncode == 0, 'matching_unit_names': matching_units,
        'native_publisher_cron_references': cron_mentions,
        'scope': 'system unit names, exact Hermes jobs, direct Hermes scripts and /etc/cron.d only'}}))
'''

def capture():
    contract = bounded_read(KNOWLEDGE / 'publication_contract.py').decode()
    reader = bounded_read(KNOWLEDGE / 'remote_handoff_reader.py').decode()
    code = "import sys,types,json\nsys.dont_write_bytecode=True\n"
    code += "m=types.ModuleType('publication_contract');sys.modules[m.__name__]=m\n"
    code += 'exec(' + repr(contract) + ',m.__dict__)\n'
    code += 'from publication_contract import *\n'
    code += 'r={"__name__":"readonly_reader"}\nexec(' + repr(reader) + ',r)\nidentity=r["identity"]\n'
    p = subprocess.run(SSH, input=code + PROBE, text=True, capture_output=True, timeout=40)
    if p.returncode or len(p.stdout.encode()) > 200000:
        raise ValueError('BOUNDED_HUB_READ_FAILED')
    result = json.loads(p.stdout)
    if result['hub_writes'] != 0 or result['host_identity_verified'] is not True:
        raise ValueError('IDENTITY_REQUIRED')
    for key in ['manifest', 'body']:
        if digest(result[key + '_text'].encode()) != result[key + '_sha256']:
            raise ValueError('TRANSPORT_HASH_MISMATCH')
    atomic_write(HERE / 'latest_handoff.md', result['body_text'].encode())
    atomic_write(HERE / 'publication.json', result['manifest_text'].encode())
    load_projection(HERE / 'publication.json')
    result.pop('body_text')
    result.pop('manifest_text')
    entry = Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md')
    try:
        note = bounded_read(entry, 66560)
        source = note.split(b'\n\n', 1)[1]
        result['native_project_readback'] = {'entry': str(entry), 'body_sha256': digest(source),
            'matches_captured_hub': digest(source) == result['body_sha256'], 'entry_written': False}
    except (OSError, ValueError, IndexError):
        result['native_project_readback'] = {'status': 'READBACK_UNAVAILABLE', 'entry_written': False}
    write_json(HERE / 'hub_snapshot.json', result)
    return result

if __name__ == '__main__':
    try:
        print(json.dumps(capture(), indent=2))
    except Exception as exc:
        print(json.dumps({'status': 'READ_ONLY_CAPTURE_FAILED', 'error_type': type(exc).__name__, 'hub_writes': 0}))
        raise SystemExit(3)
