#!/usr/bin/env python3
"""Local review verification and optional read-only, stdout-only Hub projection."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def run(args, **kwargs):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, **kwargs).stdout


print(run([sys.executable, '-B', str(HERE/'build_proposals.py')]))
with tempfile.TemporaryDirectory(prefix='verify-', dir=HERE) as temporary:
    fixture = Path(temporary)
    output = run([sys.executable, '-B', str(HERE/'test_capacity.py')],
                 env=dict(os.environ, TMPDIR=temporary, PYTHONDONTWRITEBYTECODE='1'))
    (HERE/'tests.txt').write_text(output)
    print(output)
    (fixture/'10_scripts').mkdir()
    manifest = json.loads((HERE/'PATCH_MANIFEST.json').read_text())
    checks = []
    for row in manifest['patches']:
        name = Path(row['path']).name
        target = fixture/'10_scripts'/name
        if row['old_sha256']:
            shutil.copyfile(HERE/'live'/name, target)
            assert hashlib.sha256(target.read_bytes()).hexdigest() == row['old_sha256']
        patch_output = run(['patch', '--batch', '-p1', '-i', str(HERE/'diffs'/(name+'.patch'))], cwd=fixture)
        assert hashlib.sha256(target.read_bytes()).hexdigest() == row['new_sha256']
        checks.append({'path':row['path'], 'preimage_and_applied_hash':'PASS', 'patch_output':patch_output.strip()})
    (HERE/'patch-tests.json').write_text(json.dumps(checks, indent=2)+'\n')

if '--live-readonly' in sys.argv:
    remote = '''import ast, hashlib, json, socket, urllib.request
from pathlib import Path
identity = {'host':socket.gethostname()}
for key in ('instance-id','region-id','eipv4'):
    with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+key, timeout=3) as r:
        identity[key] = r.read(256).decode().strip()
assert identity == {'host':'cloud-hub-01','region-id':'cn-hongkong','instance-id':'i-j6c5p1lit9c8w4oq4wlr','eipv4':'47.239.19.85'}
namespace = {}
exec(compile(HELPER, '<read-only-staged-capacity-projection>', 'exec'), namespace)
root = Path('/opt/quant-fabric')
policies = {name:namespace['current_policy'](root, **budget) for name,budget in (
    ('unbounded',{}), ('small_100_kib',{'requested_bytes':100*1024,'requested_inodes':4}),
    ('frozen_program_132_mib',{'requested_bytes':132*1024**2,'requested_inodes':256}))}
checks = []
for entry in MANIFEST['patches']:
    p = Path(entry['path'])
    exists = p.exists() or p.is_symlink()
    digest = None
    if exists:
        assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 1024**2
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
    checks.append({'path':str(p),'exists':exists,'sha256':digest,
                   'cas_matches_captured_preimage':digest == entry['old_sha256'] and (exists or entry['old_sha256'] is None)})
p = root/'10_scripts/research_program_controller.py'
raw = p.read_bytes()
tree = ast.parse(raw)
signature = next(ast.unparse(n.args) for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='validate_registered_task')
print(json.dumps({'identity':identity,'policies':policies,'cas':checks,
    'controller_sha256':hashlib.sha256(raw).hexdigest(),'validate_registered_task_signature':signature,
    'remote_writes':False,'sampler_called':False}, indent=2, sort_keys=True))
'''
    remote = 'HELPER = '+repr((HERE/'capacity_guard.py').read_text())+'\nMANIFEST = '+repr(manifest)+'\n'+remote
    completed = subprocess.run(['ssh','-i',os.path.expanduser('~/.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes',
                  '-o','ConnectTimeout=15','root@47.239.19.85',
                  '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'], input=remote, timeout=60,
                  check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    capture = json.loads(completed.stdout)
    (HERE/'final-readonly.json').write_text(json.dumps(capture, indent=2, sort_keys=True)+'\n')
    print(json.dumps({'cas':capture['cas'],'signature':capture['validate_registered_task_signature'],
                      'current':capture['policies']['frozen_program_132_mib']}, indent=2))

files = [p for p in sorted(HERE.rglob('*')) if p.is_file() and p.name != 'SHA256SUMS']
(HERE/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+str(p.relative_to(HERE))+'\n' for p in files))
print('Review artifacts sealed; no live installation.')
