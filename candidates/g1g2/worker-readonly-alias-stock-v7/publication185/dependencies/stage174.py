"""Main-only exact create-only transport; never invokes publisher/caller/capture."""
import argparse
import ast
import base64
from collections import Counter
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shlex
import stat
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
RELEASE = HERE.parent / 'release174'
OLD = HERE.parent / 'release173'
REVIEW = HERE.parent.parent / 'windows-adoption-independent-review/final174/review'
TRANSPORT = HERE.parents[2] / 'factory-governance-sop219-20261009/budget100-continuation/adoption-handoff-20261010/stage_files.py'
TRANSPORT_SHA = '3e02d0816cfc45c856b31e27c97ab99f5d05253afefe416a04acb33e91b83532'
FINAL_SHA = 'b4f5fbf9e8834f87c1d7a5ab923e4b83084e48f816438f57b59e0b1cf41ca114'
OLD_FINAL_SHA = '8d3c57f19c3b35ba1cef84723358c6f55b7b868efbbff801f29154fdd1442f99'
TARGET = '/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release174'
REMOTE173 = TARGET[:-3] + '173'
PYTHON = '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'
PACKAGE = 'local-worker-client_windows_v1.1.23.174.zip'
REVIEWER = '01a1244f-472e-7a71-92da-6f32e85130cd'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda obj: (json.dumps(obj, sort_keys=True, indent=2) + '\n').encode()


def need(ok, code):
    if not ok:
        raise ValueError(code)


def relative(name):
    p = PurePosixPath(name)
    need(bool(p.parts) and not p.is_absolute() and '..' not in p.parts
         and str(p) == name and '\\' not in name, 'invalid_relative_path')
    return p


def read(path, limit=4 * 1024 * 1024):
    need(not any(p.is_symlink() for p in (path, *path.parents)), 'symlink_source')
    s = path.stat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_size <= limit, 'bounded_single_file:' + path.name)
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    need(len(raw) == s.st_size, 'source_size_changed')
    return raw


def exact(path, row):
    raw = read(path)
    need(len(raw) == row['bytes'] and sha(raw) == row['sha256'], 'source_drift:' + row['path'])
    return raw


def create(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)


def original_script():
    raw = read(TRANSPORT)
    need(sha(raw) == TRANSPORT_SHA, 'original_transport_changed')
    tree = ast.parse(raw)
    values = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == 'SCRIPT' for t in n.targets)]
    need(len(values) == 1 and isinstance(values[0], str), 'original_transport_SCRIPT')
    return values[0]


def source_path(row):
    return (REVIEW / row['path'][7:]) if row['path'].startswith('review/') else RELEASE / row['path']


def prepare():
    final_raw = read(RELEASE / 'FINAL_REVIEW_MANIFEST.json')
    need(sha(final_raw) == FINAL_SHA, 'frozen174_manifest')
    fixed = {r['path']: r for r in json.loads(final_raw)['files']}
    identity_raw = exact(RELEASE / 'RELEASE_IDENTITY.json', fixed['RELEASE_IDENTITY.json'])
    identity = json.loads(identity_raw)
    binding_raw = exact(RELEASE / 'binding-delta-MANIFEST.json', fixed['binding-delta-MANIFEST.json'])
    need(sha(binding_raw) == identity['binding_delta_manifest_sha256'], 'binding_identity')
    rows = json.loads(binding_raw)['files']
    need(len(rows) == 152, 'fixed_binding_file_count')
    for row in rows:
        need(fixed.get(row['path']) == row, 'binding_vs_frozen_manifest')
    rows = rows + [fixed[n] for n in ('RELEASE_IDENTITY.json', 'binding-delta-MANIFEST.json')]
    rows.append({'path': 'FINAL_REVIEW_MANIFEST.json', 'bytes': len(final_raw), 'sha256': FINAL_SHA})
    review_raw, source_raw = read(REVIEW / 'results.json'), read(REVIEW / 'source-results.json')
    review = json.loads(review_raw)
    need(review.get('verdict') == 'QUALIFIED_WORKER174_PARENT_DIAGNOSTIC_ONLY'
         and review.get('reviewer_thread_id') == REVIEWER and review.get('blocking_findings') == [],
         'actual_composite_GO_required')
    for key in ('package_sha256', 'manifest_sha256', 'source_hash', 'manifest_identity_hash',
                'binding_delta_manifest_sha256', 'publisher_sha256', 'scope'):
        need(review.get(key) == identity[key], 'composite_review_identity:' + key)
    need(review.get('source_review_sha256') == sha(source_raw), 'actual_source_review_hash')
    for name, raw in (('results.json', review_raw), ('source-results.json', source_raw)):
        rows.append({'path': 'review/' + name, 'bytes': len(raw), 'sha256': sha(raw)})
    old_raw = read(OLD / 'FINAL_REVIEW_MANIFEST.json')
    need(sha(old_raw) == OLD_FINAL_SHA, 'frozen173_manifest')
    old_index = {r['path']: r for r in json.loads(old_raw)['files']}
    old_index['FINAL_REVIEW_MANIFEST.json'] = {'bytes': len(old_raw), 'sha256': OLD_FINAL_SHA}
    by_hash = {}
    for name, row in sorted(old_index.items()):
        by_hash.setdefault((row['sha256'], row['bytes']), name)
    by_hash[(OLD_FINAL_SHA, len(old_raw))] = 'FINAL_REVIEW_MANIFEST.json'
    package_raw = exact(RELEASE / PACKAGE, fixed[PACKAGE])
    archive = zipfile.ZipFile(io.BytesIO(package_raw))
    need(len(archive.namelist()) == len(set(archive.namelist())) == 103, 'fixed103_archive')
    inventory = []
    for row in sorted(rows, key=lambda r: r['path']):
        relative(row['path'])
        raw = exact(source_path(row), row)
        item = dict(row)
        if row['path'].startswith('runtime/'):
            member = row['path'][8:]
            need(archive.read(member) == raw, 'archive_member_identity')
            item['material'] = {'kind': 'package_member', 'member': member}
        elif row['path'].startswith('provenance/parent-diagnostic-r1/candidate/'):
            member = row['path'].split('/')[-1]
            need(archive.read(member) == raw, 'overlay_archive_identity')
            item['material'] = {'kind': 'package_member', 'member': member}
        elif (row['sha256'], row['bytes']) in by_hash and not row['path'].startswith('review/'):
            old_name = by_hash[(row['sha256'], row['bytes'])]
            exact(OLD / old_name, dict(row, path=old_name))
            item['material'] = {'kind': 'existing173', 'path': old_name}
        else:
            item['material'] = {'kind': 'upload'}
        inventory.append(item)
    need(len(inventory) == len({r['path'] for r in inventory}) == 157, 'minimal_closed_inventory')
    value = {'schema': 'fixed174_minimal_transport_inventory_v1', 'target': TARGET,
        'final_review_manifest_sha256': FINAL_SHA, 'publication_review_sha256': sha(review_raw),
        'source_review_sha256': sha(source_raw), 'original_transport_sha256': TRANSPORT_SHA,
        'original_SCRIPT_sha256': sha(original_script().encode()), 'files': inventory,
        'mandatory_binding_files': 152, 'physical_bytes': sum(r['bytes'] for r in inventory),
        'upload_bytes': sum(r['bytes'] for r in inventory if r['material']['kind'] == 'upload'),
        'counts': dict(Counter(r['material']['kind'] for r in inventory)),
        'archive_rebuilt': False, 'publication_or_dispatch_authorized_by_transport': False}
    create(HERE / 'INVENTORY.json', encode(value))
    print(json.dumps({k: value[k] for k in ('counts', 'physical_bytes', 'upload_bytes', 'publication_review_sha256')},
                     sort_keys=True))
    print('inventory_sha256=' + sha(encode(value)))


# Hydrate exact rows in memory, then run the original create-only SCRIPT unchanged.
HYDRATE = r"""
import base64,hashlib,io,json,pathlib,stat,sys,zipfile
def need(ok,code):
 if not ok: raise ValueError(code)
def rel(name):
 p=pathlib.PurePosixPath(name)
 need(bool(p.parts) and not p.is_absolute() and '..' not in p.parts and str(p)==name and '\\' not in name,'bad_relative_path')
 return p
def disk(p,bound):
 need(not any(x.is_symlink() for x in (p,*p.parents)),'symlink_reuse')
 s=p.stat();need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size<=bound,'single_file_reuse_bound')
 with p.open('rb') as f: raw=f.read(bound+1)
 need(len(raw)==s.st_size,'reuse_size_changed');return raw
def preflight_targets(root,rows):
 checked=set()
 for r in rows:
  p=root/rel(r['name'])
  for ancestor in reversed(p.parents):
   if ancestor in checked: continue
   try: s=ancestor.lstat()
   except FileNotFoundError: continue
   need(stat.S_ISDIR(s.st_mode),'target_ancestor_not_plain_directory')
   checked.add(ancestor)
  try: s=p.lstat()
  except FileNotFoundError: continue
  need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,'target_not_single_regular_file')
  content=disk(p,4*1024*1024)
  need(hashlib.sha256(content).hexdigest()==r['sha256'],'existing_target_content_drift')
 if root.exists(): need(not root.lstat().st_mode&0o077,'target_permissions')
raw=sys.stdin.buffer.read(8*1024*1024+1);need(len(raw)<=8*1024*1024,'packet_bound')
packet=json.loads(raw);inv=packet['inventory'];rows=inv['files']
encoded=(json.dumps(inv,sort_keys=True,indent=2)+'\n').encode()
need(hashlib.sha256(encoded).hexdigest()==EXPECTED_INVENTORY,'inventory_hash')
need(inv['target']==TARGET and len(rows)==157 and sum(r['bytes'] for r in rows)<=10*1024*1024,'fixed_transport_bound')
need(len({r['path'] for r in rows})==len(rows),'duplicate_target')
uploads=packet['uploads']
need(set(uploads)=={r['path'] for r in rows if r['material']['kind']=='upload'},'exact_upload_set')
package=base64.b64decode(uploads[PACKAGE],validate=True)
prow=next(r for r in rows if r['path']==PACKAGE)
need(len(package)==prow['bytes'] and hashlib.sha256(package).hexdigest()==prow['sha256'],'package_hash')
archive=zipfile.ZipFile(io.BytesIO(package))
need(len(archive.namelist())==len(set(archive.namelist()))==103,'fixed_archive_inventory')
materialized=[]
for r in rows:
 rel(r['path']);need(type(r['bytes']) is int and 0<=r['bytes']<=4*1024*1024,'row_bound')
 m=r['material']
 if m['kind']=='upload': content=base64.b64decode(uploads[r['path']],validate=True)
 elif m['kind']=='existing173': content=disk(pathlib.Path(REMOTE173)/rel(m['path']),r['bytes'])
 elif m['kind']=='package_member':
  member=str(rel(m['member']));info=archive.getinfo(member)
  need(info.file_size==r['bytes'] and not info.is_dir(),'member_size')
  content=archive.read(member)
 else: raise ValueError('unknown_material')
 need(len(content)==r['bytes'] and hashlib.sha256(content).hexdigest()==r['sha256'],'material_hash:'+r['path'])
 materialized.append({'name':r['path'],'sha256':r['sha256'],'base64':base64.b64encode(content).decode()})
# Check every destination before the original SCRIPT can mkdir or create any file.
preflight_targets(pathlib.Path(TARGET),materialized)
sys.stdin=io.StringIO(json.dumps(materialized));sys.argv=['stage174',TARGET]
exec(compile(ORIGINAL_SCRIPT,'original_stage_files.SCRIPT','exec'))
"""


def stage_packet(expected):
    raw = read(HERE / 'INVENTORY.json')
    need(sha(raw) == expected, 'fixed_inventory_hash')
    inv = json.loads(raw)
    need(inv['target'] == TARGET and inv['final_review_manifest_sha256'] == FINAL_SHA, 'fixed_inventory_scope')
    need(inv['original_SCRIPT_sha256'] == sha(original_script().encode()), 'original_SCRIPT_identity')
    uploads = {}
    for row in inv['files']:
        relative(row['path'])
        raw = exact(source_path(row), row)
        if row['material']['kind'] == 'upload':
            uploads[row['path']] = base64.b64encode(raw).decode()
    return inv, encode({'inventory': inv, 'uploads': uploads})


def remote_code(expected):
    return '\n'.join(name + '=' + repr(value) for name, value in {
        'TARGET': TARGET, 'REMOTE173': REMOTE173, 'PACKAGE': PACKAGE,
        'EXPECTED_INVENTORY': expected, 'ORIGINAL_SCRIPT': original_script()}.items()) + '\n' + HYDRATE


def stage(expected, execute):
    inv, packet = stage_packet(expected)
    need(len(packet) <= 8 * 1024 * 1024, 'packet_limit')
    if not execute:
        print(json.dumps({'status': 'LOCAL_PLAN_ONLY', 'files': len(inv['files']),
            'wire_packet_bytes': len(packet), 'inventory_sha256': expected,
            'publication_review_sha256': inv['publication_review_sha256'], 'network_calls': 0}))
        return
    # Main deliberately opts into transfer only. No command can publish or ingest here.
    receipt = HERE / 'MAIN_STAGE_RECEIPT.json'
    need(not any((HERE / name).exists() for name in
         ('MAIN_STAGE_RECEIPT.json', 'MAIN_STAGE.stdout', 'MAIN_STAGE.stderr')),
         'existing_attempt_preserve_and_reconcile')
    command = PYTHON + ' -I -B -c ' + shlex.quote(remote_code(expected))
    run = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
        '-p', '443', 'cloud-hub-01', command], input=packet, capture_output=True, timeout=90)
    create(HERE / 'MAIN_STAGE.stdout', run.stdout)
    create(HERE / 'MAIN_STAGE.stderr', run.stderr)
    need(run.returncode == 0 and len(run.stdout) <= 128 * 1024, 'stage_failed_preserve_outputs_no_automatic_retry')
    observed = json.loads(run.stdout)
    need(len(observed) == len(inv['files']), 'readback_count')
    for wanted, got in zip(inv['files'], observed):
        need(got == {'path': TARGET + '/' + wanted['path'], 'sha256': wanted['sha256'],
                     'bytes': wanted['bytes']}, 'readback_identity')
    value = {'state': 'EXACT_CREATE_ONLY_CUSTODY_NOT_PUBLISHED', 'inventory_sha256': expected,
        'publication_review_sha256': inv['publication_review_sha256'],
        'files': observed, 'stdout_sha256': sha(run.stdout), 'stderr_sha256': sha(run.stderr),
        'publisher_invoked': False, 'Worker_dispatched': False}
    create(receipt, encode(value))
    print(json.dumps({'state': value['state'], 'files': len(observed), 'receipt_sha256': sha(encode(value))}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare', action='store_true')
    p.add_argument('--inventory-sha256')
    p.add_argument('--execute-main-transfer-only', action='store_true')
    args = p.parse_args()
    if args.prepare:
        need(not args.inventory_sha256 and not args.execute_main_transfer_only, 'prepare_is_local_only')
        prepare()
    else:
        need(args.inventory_sha256, 'exact_inventory_required')
        stage(args.inventory_sha256, args.execute_main_transfer_only)


if __name__ == '__main__':
    main()
