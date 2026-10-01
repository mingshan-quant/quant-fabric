"""Seal Builder-only custody without editing any historical owner record."""
import base64
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import control
from common import EXPECTED, FLOOR

B = Path(__file__).resolve().parent


def main():
    cases = []
    for name in EXPECTED:
        case = B / name
        result = json.loads((case / 'result.json').read_text())
        assert result['status'] == 'PASS_CLEANED'
        assert json.loads((case / 'completion.json').read_text())['exit'] == 0
        assert result['minimum_sampled_free_bytes'] > FLOOR
        assert result['scratch_removed'] and result['source_original_retained']
        assert result['old_install_reclaimed_bytes'] == 0
        assert result['native']['status'] == 'SYNTHETIC_RESTORED_RUNTIME_PASS'
        for filename, digest in json.loads((case / 'COLLECTED.json').read_text()).items():
            assert hashlib.sha256((case / filename).read_bytes()).hexdigest() == digest
        custody_raw = (case / 'custody.json').read_bytes()
        assert hashlib.sha256(custody_raw).hexdigest() == result['custody_sha256']
        cases.append({'name': name, 'result': result, 'custody': json.loads(custody_raw),
                      'result_sha256': hashlib.sha256((case / 'result.json').read_bytes()).hexdigest()})
    tests = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', 'test_archive_index_check',
                            'test_cold_archive'], cwd=B, text=True, capture_output=True)
    assert tests.returncode == 0
    (B / 'local-tests.json').write_text(json.dumps({'exit': tests.returncode, 'output': tests.stdout + tests.stderr}, indent=2) + '\n')
    accounting = json.loads((B / 'link-accounting.json').read_text())
    assert accounting['source_metadata_two_pass_stable']
    assert accounting['retained_archives_allocated_bytes'] == sum(c['result']['archive']['allocated_bytes'] for c in cases)
    summary = {'status': 'BOTH_COLD_ARCHIVES_VERIFIED_NO_SOURCE_DELETION',
               'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'original_installs_retained': True, 'old_install_reclaimed_bytes': 0,
               'main_independent_acceptance_and_registry_adoption': 'PENDING', 'cases': cases,
               'deletion_set_accounting': accounting,
               'no_current_deletion_recommendation': True}
    (B / 'CUSTODY.json').write_text(json.dumps(summary, indent=2) + '\n')
    manifest = {}
    files = {}
    for path in sorted(B.rglob('*')):
        if not path.is_file() or '__pycache__' in path.parts or path.name in ('MANIFEST.json', 'final-stage.json'):
            continue
        raw = path.read_bytes()
        assert len(raw) < 500000
        rel = str(path.relative_to(B))
        manifest[rel] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        files[rel] = {'base64': base64.b64encode(raw).decode(), **manifest[rel]}
    raw = (json.dumps(manifest, indent=2) + '\n').encode()
    (B / 'MANIFEST.json').write_bytes(raw)
    files['MANIFEST.json'] = {'base64': base64.b64encode(raw).decode(), 'bytes': len(raw),
                            'sha256': hashlib.sha256(raw).hexdigest()}
    # Existing remote originals are compared, never reserialized or overwritten.
    result = control.context.run('DEST=' + repr(control.REMOTE) + '\nFILES=' + repr(files) + '\nCASES=' + repr(list(EXPECTED)) + r'''
import base64,hashlib,json,os
from pathlib import Path
B=Path(DEST);os.umask(0o077)
for name in CASES:
 case=B/name
 assert json.loads((case/'status.json').read_text())['phase']=='PASS_CLEANED'
 assert json.loads((case/'completion.json').read_text())['exit']==0
 assert not (case/'scratch').exists()
for rel,row in FILES.items():
 p=B/rel;assert p.resolve().is_relative_to(B) and not p.is_symlink()
 raw=base64.b64decode(row['base64']);assert len(raw)==row['bytes']<500000
 assert hashlib.sha256(raw).hexdigest()==row['sha256']
 if p.exists():assert p.read_bytes()==raw
 else:
  assert p.parent.is_dir()
  with p.open('xb') as stream:stream.write(raw)
for name in CASES:
 case=B/name
 for filename in ('release.tar.gz','source-index.private.json.gz','custody.json'):
  (case/filename).chmod(0o400)
assert all(hashlib.sha256((B/rel).read_bytes()).hexdigest()==row['sha256'] for rel,row in FILES.items())
out={'status':'SEALED_AND_REMOTE_READBACK_VERIFIED','files':len(FILES),
 'small_artifact_bytes':sum(row['bytes'] for row in FILES.values()),
 'manifest_sha256':FILES['MANIFEST.json']['sha256'],
 'custody_sha256':FILES['CUSTODY.json']['sha256'],'original_install_deletions':0,
 'scratch_absent_for_both':True,'archives':{}}
for name in CASES:
 case=B/name;source=Path('/opt/quant-fabric/06_services/hermes')/name
 p=case/'release.tar.gz'
 out['archives'][name]={'archive_bytes':p.stat().st_size,'archive_allocated_bytes':p.stat().st_blocks*512,
  'mode':oct(p.stat().st_mode&0o7777),'source_still_exists':source.is_dir(),
  'source_index_bytes':(case/'source-index.private.json.gz').stat().st_size,
  'case_retained_allocated_bytes':int(__import__('subprocess').check_output(['du','-sxB1',str(case)],text=True).split()[0])}
account=json.loads((B/'link-accounting.json').read_text())
out['economics']={'exclusive_freeable_upper_bytes':account['estimated_exclusive_freeable_upper_bytes'],
 'outside_link_bytes_excluded':account['outside_link_retained_bytes_EXCLUDED_from_reclaim'],
 'retained_archives_allocated_bytes':sum(v['archive_allocated_bytes'] for v in out['archives'].values()),
 'actual_original_reclaimed_bytes':0,'estimate_not_actual_reclamation':True,
 'reflink_extent_sharing_not_measured':'Inode/link accounting is an upper bound, not physical-block deletion proof'}
(B/'final-stage.json').write_text(json.dumps(out,indent=2)+'\n')
for _ in range(3):
 allocated=int(__import__('subprocess').check_output(['du','-sxB1',str(B)],text=True).split()[0])
 fs=os.statvfs(B);free=fs.f_bavail*fs.f_frsize
 out['economics'].update(actual_current_own_retained_allocated_bytes=allocated,
  prospective_net_after_all_current_retained_bytes=account['estimated_exclusive_freeable_upper_bytes']-allocated,
  available_bytes=free,observed_free_change_since_first_admission=free-json.loads((B/CASES[0]/'admission.json').read_text())['free_bytes'])
 (B/'final-stage.json').write_text(json.dumps(out,indent=2)+'\n')
 if int(__import__('subprocess').check_output(['du','-sxB1',str(B)],text=True).split()[0])==allocated:break
else:raise AssertionError('OWN_RETAINED_ALLOCATION_NOT_STABLE')
print(json.dumps(out))
''', 90)
    (B / 'final-stage.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
