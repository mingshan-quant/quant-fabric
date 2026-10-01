"""Collect narrow postconditions and stage only this drill's small evidence."""
import base64
import hashlib
import json
from pathlib import Path
import sys

import control

B = Path(__file__).resolve().parent
FILES = (
    'worker.py', 'supervisor.py', 'control.py', 'finalize.py', 'preflight.json',
    'INPUTS.json', 'launch.json', 'remote-evidence.json', 'final-readback.json',
    'README.md', 'result.json',
)


def validate():
    evidence = json.loads((B / 'remote-evidence.json').read_text())
    preflight = json.loads((B / 'preflight.json').read_text())
    result = evidence['result.json']
    assert evidence['status.json']['phase'] == 'PASS_CLEANED'
    assert not evidence['supervisor_alive'] and result['worker_exit'] == 0
    assert result['preimage_manifest_sha256'] == preflight['preimage_manifest_sha256']
    assert result['restoration']['rows_verified'] == result['archive_rows_reverified'] == preflight['rows']
    assert result['peak_scratch_allocated_bytes'] <= preflight['scratch_limit_bytes']
    assert result['available_before_cleanup'] > preflight['free_floor_bytes']
    assert result['scratch_allocated_after_cleanup'] == 0
    for name in ('native_synthetic_create_read_write_close_reopen', 'quick_check_before_after',
                 'original_preimage_readonly_and_unchanged', 'parent_mount_namespace_unchanged',
                 'live_home_inode_unchanged', 'scratch_removed_after_pass'):
        assert result[name] is True
    for name in ('production_rewind', 'model_calls', 'secret_contents_emitted',
                 'live_link_config_service_canonical_mutated'):
        assert result[name] is False
    for name, digest in json.loads((B / 'INPUTS.json').read_text()).items():
        assert hashlib.sha256((B / name).read_bytes()).hexdigest() == digest
    return evidence


def main():
    evidence = validate()
    action = sys.argv[1]
    if action == 'check':
        result = control.context.run('ROOT=' + repr(control.REMOTE) + '\nEXPECTED=' + repr(evidence) + r'''
import datetime,hashlib,json,os,subprocess
from pathlib import Path
B=Path(ROOT)
old=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
assert not (B/'scratch').exists()
assert json.loads((B/'status.json').read_text())['phase']=='PASS_CLEANED'
for name in ('result.json','worker-result.json','restoration-integrity.json'):
 assert json.loads((B/name).read_text())==EXPECTED[name]
def digest(path):
 with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
module=old/'hermes_state.py'
git_blob=subprocess.check_output(['git','-C',str(old),'show','939e45c91d751fadd94dcd1b873ac3cb44846213:hermes_state.py'],timeout=10)
source_hash=digest(module)
fs=os.statvfs(B)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'scratch_absent':True,'remote_receipts_match_local':True,
 'native_module':str(module),'native_module_sha256':source_hash,
 'native_module_matches_recorded_git_commit':source_hash==hashlib.sha256(git_blob).hexdigest(),
 'retained_helper_sha256':digest(B.parent/'retained_cutover_store.py'),
 'preimage_manifest_sha256':digest(B.parent/'main-upgrade-attempt1/preimage/manifest.private.json'),
 'available_bytes':fs.f_bavail*fs.f_frsize,
 'remote_receipt_sha256':{name:digest(B/name) for name in ('result.json','worker-result.json','restoration-integrity.json')},
 'scope':'own receipt/scratch metadata and exact old native module; no live HOME content read'}
print(json.dumps(out))
''', 30)
        assert result['preimage_manifest_sha256'] == evidence['result.json']['preimage_manifest_sha256']
        assert result['retained_helper_sha256'] == json.loads((B / 'preflight.json').read_text())['store_source_sha256']
        (B / 'final-readback.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'raw':
        payload = control.context.run('ROOT=' + repr(control.REMOTE) + r'''
import base64,hashlib,json
from pathlib import Path
B=Path(ROOT)
assert json.loads((B/'status.json').read_text())['phase']=='PASS_CLEANED'
raw=(B/'result.json').read_bytes()
assert len(raw)<100000
print(json.dumps({'base64':base64.b64encode(raw).decode(),'bytes':len(raw),
 'sha256':hashlib.sha256(raw).hexdigest()}))
''', 30)
        raw = base64.b64decode(payload.pop('base64'))
        assert len(raw) == payload['bytes'] and hashlib.sha256(raw).hexdigest() == payload['sha256']
        assert json.loads(raw) == evidence['result.json']
        assert payload['sha256'] == json.loads((B / 'final-readback.json').read_text())['remote_receipt_sha256']['result.json']
        path = B / 'result.json'
        if path.exists():
            assert path.read_bytes() == raw
        else:
            with path.open('xb') as stream:
                stream.write(raw)
        result = {'status': 'REMOTE_ORIGINAL_BYTES_PRESERVED', 'file': 'result.json', **payload}
    elif action == 'stage':
        files = {}
        manifest = {}
        for name in FILES:
            raw = (B / name).read_bytes()
            assert len(raw) < 100000
            manifest[name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
            files[name] = {'base64': base64.b64encode(raw).decode(), **manifest[name]}
        raw = (json.dumps(manifest, indent=2) + '\n').encode()
        (B / 'MANIFEST.json').write_bytes(raw)
        files['MANIFEST.json'] = {'base64': base64.b64encode(raw).decode(), 'bytes': len(raw),
                                  'sha256': hashlib.sha256(raw).hexdigest()}
        result = control.context.run('ROOT=' + repr(control.REMOTE) + '\nFILES=' + repr(files) + r'''
import base64,hashlib,json,os
from pathlib import Path
B=Path(ROOT);assert B.is_dir() and not B.is_symlink() and not (B/'scratch').exists()
assert json.loads((B/'status.json').read_text())['phase']=='PASS_CLEANED'
os.umask(0o077)
for name,row in FILES.items():
 assert Path(name).name==name
 raw=base64.b64decode(row['base64']);assert len(raw)==row['bytes']<100000
 assert hashlib.sha256(raw).hexdigest()==row['sha256']
 p=B/name
 if p.exists():assert p.is_file() and not p.is_symlink() and p.read_bytes()==raw
 else:
  with p.open('xb') as stream:stream.write(raw)
assert all(hashlib.sha256((B/name).read_bytes()).hexdigest()==row['sha256'] for name,row in FILES.items())
print(json.dumps({'status':'SMALL_ARTIFACTS_STAGED_AND_READBACK_VERIFIED','files':len(FILES),
 'bytes':sum(row['bytes'] for row in FILES.values()),'manifest_sha256':FILES['MANIFEST.json']['sha256'],
 'remote_directory':str(B),'scratch_absent':not (B/'scratch').exists()}))
''', 30)
        (B / 'stage-receipt.json').write_text(json.dumps(result, indent=2) + '\n')
    else:
        raise ValueError(action)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
