"""Use captured real report code in an isolated upgrade/recovery directory."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone

base = Path(sys.argv[1]).resolve()
originals = Path(sys.argv[2]).resolve()
output = Path(sys.argv[3]).resolve()
output.mkdir(exist_ok=False)
isolation = {'net_namespace': os.readlink('/proc/self/ns/net'), 'probes': {}}
try:
    socket.socket(socket.AF_INET, socket.SOCK_STREAM)
except OSError as exc:
    isolation['probes']['inet_socket'] = {'blocked': True, 'errno': exc.errno}
else:
    raise RuntimeError('QUALIFICATION_INET_SOCKET_NOT_BLOCKED')
probe = Path('/run/qf-r13-write-probe-' + str(os.getpid()))
try:
    probe.write_text('probe')
except OSError as exc:
    isolation['probes']['external_write'] = {'blocked': True, 'errno': exc.errno}
else:
    probe.unlink()
    raise RuntimeError('QUALIFICATION_EXTERNAL_WRITE_NOT_BLOCKED')
sys.path.insert(0, str(base / 'upgrade'))
import closure_upgrade as upgrade

live = output / 'lab/10_scripts'
shutil.copytree(originals / '10_scripts', live)
(live.parent / '14_ledgers').mkdir()
original_descriptor = next((live / '.qf-report-closure').glob('*/descriptor.json'))
descriptor = json.loads(original_descriptor.read_bytes())
lock = live / '.qf-report-closure/entry.lock'
lock.touch()
descriptor['target_lock_identity'] = {
    'entry': 'operating_report.py', 'live_directory_device': live.stat().st_dev,
    'live_directory_inode': live.stat().st_ino,
    'lock_device': lock.stat().st_dev, 'lock_inode': lock.stat().st_ino,
}
original_descriptor.chmod(0o600)
original_descriptor.write_bytes(upgrade.p.raw_json(descriptor))
before = upgrade.capture_current(live)
input_raw = (base / 'candidate/operating_report_inputs.json').read_bytes()
input_doc = json.loads(input_raw)
production_root = Path('/opt/quant-fabric')
copied = set()
def copy_ref(ref):
    relative = ref['path']
    if relative in copied:
        return
    raw = (production_root / relative).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == ref['sha256']
    destination = live.parent / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(raw)
    copied.add(relative)
    return json.loads(raw)
source_index = copy_ref(input_doc['source_bindings'])
for row in source_index['records']:
    copy_ref(row['source'])
    if 'witness' in row:
        copy_ref(row['witness'])
spec = {
    'schema': 'quant-fabric/report-closure-upgrade/1',
    'task_id': 'daily-r14-with-inputs-isolated-recovery-20261007',
    'scope': 'SYNTHETIC_OFFLINE_NO_ACCEPTANCE', 'current': before,
    'new': {name: upgrade.pin((base / 'candidate' / name).read_bytes()) for name in upgrade.p.NAMES},
    'inputs': {'target': '14_ledgers/operating_report_inputs.json',
               'old': None, 'new': upgrade.pin(input_raw)},
}
child = r'''
import sys,json,os
from pathlib import Path
def audit(event,args):
    if event.startswith('socket.') or event in {'subprocess.Popen','os.system','os.fork','os.posix_spawn'}:
        raise PermissionError('QUALIFICATION_NO_NETWORK_OR_SUBPROCESS')
    if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
        mode,flags=args[1:3]
        if isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
            raise PermissionError('QUALIFICATION_READONLY_CHILD')
sys.addaudithook(audit)
p=Path(sys.argv[1]);sys.argv=[str(p),'--closure-identity']
exec(compile(p.read_bytes(),str(p),'exec'),{'__name__':'__main__','__file__':str(p)})
'''

def load_identity():
    run = subprocess.run([sys.executable, '-I', '-B', '-c', child, str(live / 'operating_report.py')],
                         capture_output=True, text=True, timeout=15)
    if run.returncode:
        raise RuntimeError(run.stderr[-2000:])
    return json.loads(run.stdout)

old_loaded = load_identity()
published = upgrade.publish(live, base / 'candidate', spec)
new_loaded = load_identity()
assert new_loaded['files'] == spec['new'] and new_loaded['generation'] == 'new'
assert (live.parent / spec['inputs']['target']).read_bytes() == input_raw
recovered = upgrade.recover(live, spec)
restored = load_identity()
assert restored['files'] == old_loaded['files'] == before['closure']
assert restored['generation'] == 'old'
assert not (live.parent / spec['inputs']['target']).exists()
result = {
    'schema': 'quant-fabric/r14-captured-real-code-recovery/1',
    'status': 'PASS_LOADED_OLD_NEW_RECOVERED_OLD',
    'at_utc': datetime.now(timezone.utc).isoformat(),
    'interpreter': sys.executable, 'pid': os.getpid(),
    'isolation': isolation,
    'scope': 'ISOLATED_TEMPORARY_COPY_REAL_CODE_NOT_PRODUCTION',
    'lock_descriptor_rebound_to_isolated_directory': True,
    'source_pins_unchanged': True, 'old': old_loaded, 'publish': published,
    'new': new_loaded, 'recover': recovered, 'restored': restored,
    'production_write': False, 'send_or_generate': False, 'paid_calls': 0,
    'source_references': sorted(copied),
    'input_pointer_installed_and_recovered_to_absent': True,
    'original_report_replay_result_is_separate': True,
}
(output / 'RECOVERY_RESULT.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'status': result['status'], 'pid': result['pid'], 'interpreter': sys.executable,
                  'old_spec': old_loaded['spec_id'], 'new_spec': new_loaded['spec_id'],
                  'restored_files_match': True, 'result_sha256': hashlib.sha256((output / 'RECOVERY_RESULT.json').read_bytes()).hexdigest()}))
