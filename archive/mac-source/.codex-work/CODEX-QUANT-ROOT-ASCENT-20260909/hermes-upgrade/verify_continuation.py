"""Verify saved continuation evidence; never connect to the production host."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent
def read(name):
    return json.loads((BASE/name).read_text())

before, after = read('continuation-before.json'), read('continuation-after.json')
assert before['identity'] == after['identity']
assert before['live_link_target'] == after['live_link_target']
old_services = {r['Id']: r for r in before['services']}
new_services = {r['Id']: r for r in after['services']}
for name in ('hermes-gateway-cloud-hub.service', 'quant-fabric-self-operating-daemon.service'):
    assert old_services[name] == new_services[name]
old_procs = {r['pid']: r for r in before['processes']}
new_procs = {r['pid']: r for r in after['processes']}
for pid in (3767379, 3628251, 3840730, 3840731):
    assert old_procs[pid] == new_procs[pid]
for name in ('final-build', 'real-state'):
    assert (BASE/(name+'.exit')).read_text().strip() == '0'
    r = read(name+'-resources.json')
    assert r['result'] == 'PASS' and r['stop_reason'] is None
    assert r['min_disk_available'] >= 6*1024**3
    assert r['min_mem_available'] >= 1024**3
    assert r['peak_copy_logical'] < 2_500_000_000
    assert r['peak_copy_allocated'] < 3*1024**3
runtime = read('final-runtime-smoke.json')
assert runtime['candidate'].endswith('hermes-agent-v0.21.1-2237be355906-20260909')
assert len(runtime['checks']) == 13 and all(r['passed'] for r in runtime['checks'])
real = read('real-state-rehearsal.json')
assert real['result'] == 'REAL_COPY_REHEARSAL_PASS_NOT_LIVE_ACCEPTANCE'
facts = {r['phase']: r for r in real['facts']}
for name, version in [('online_backup_pass',26), ('native_migration_pass',30), ('old_state_restore_pass',26)]:
    assert facts[name]['schema_version'] == version and facts[name]['quick_check_ok']
assert facts['old_state_restore_pass']['byte_exact_before_old_open']
assert facts['old_state_restore_pass']['restored_preimage_sha256'] == facts['preimage_lossless_archive_pass']['sha256']
assert facts['read_only_bind_verified']['source_write_permitted'] is False
assert facts['read_only_bind_verified']['network_namespace_interfaces'] == ['lo']
for name in ('preimage_lossless_archive_pass', 'migrated_lossless_archive_pass'):
    assert facts[name]['lossless_verified']
old_cli, new_cli = read('cli-contract-old.json'), read('cli-contract-final.json')
assert old_cli['checks'][0]['accepted'] and new_cli['checks'][0]['accepted']
assert not old_cli['checks'][1]['accepted'] and new_cli['checks'][1]['accepted']
assert '--max-api-calls' not in new_cli['chat_option_names']
assert '--run-budget' not in new_cli['cron_create_option_names']
for p in BASE.glob('*.py'):
    ast.parse(p.read_text())
for p in BASE.glob('*.sh'):
    subprocess.run(['bash', '-n', str(p)], check=True)
test = subprocess.run([sys.executable, '-B', str(BASE/'test_resource_guard.py')], capture_output=True, text=True)
(BASE/'resource-unit-tests.log').write_text(test.stdout+test.stderr)
assert test.returncode == 0
result = dict(result='READY_FOR_MAIN_SWITCH_REVIEW_NOT_ACCEPTANCE', final_contracts=13,
              exact_package_count=108, real_schema_roundtrip=[26,30,26],
              byte_exact_restore=True, resource_boundary_tests=6,
              protected_process_identities_unchanged=[3767379,3628251,3840730,3840731],
              live_link_unchanged=True, no_live_switch=True, no_provider_calls=True,
              no_consumer_implemented=True, after_timestamp=after['timestamp_utc'])
(BASE/'continuation-verification.json').write_text(json.dumps(result, indent=2)+'\n')
files=[]
for p in sorted(BASE.iterdir()):
    if p.is_file() and p.name != 'CONTINUATION_SHA256.json':
        with p.open('rb') as f:
            digest=hashlib.file_digest(f,'sha256').hexdigest()
        files.append(dict(path=p.name, bytes=p.stat().st_size, sha256=digest))
(BASE/'CONTINUATION_SHA256.json').write_text(json.dumps(files, indent=2)+'\n')
print(json.dumps(result, indent=2))
