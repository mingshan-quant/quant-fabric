"""Read-only fixed161 package verification; no native bootstrap or publisher call."""
import ast
import difflib
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import zipfile

HERE = Path(__file__).resolve().parent
RUN = HERE.parent
NEW = RUN / 'worker161-candidate'
OLD = RUN / 'worker160-candidate'
sha = lambda b: hashlib.sha256(b).hexdigest()


def constants(path):
    values = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try: values[node.targets[0].id] = ast.literal_eval(node.value)
            except (ValueError, TypeError): pass
    return values


index_raw = (NEW / 'DELIVERY_INDEX.json').read_bytes() if (NEW / 'DELIVERY_INDEX.json').exists() else b'{"files":[]}'
index = json.loads(index_raw)
for row in index['files']:
    rel = PurePosixPath(row['path'])
    assert not rel.is_absolute() and '..' not in rel.parts
    p = NEW / str(rel)
    assert p.is_file() and not p.is_symlink()
    raw = p.read_bytes()
    assert len(raw) == row['bytes'] and sha(raw) == row['sha256'], str(p)
build = json.loads((NEW / 'build.json').read_bytes())
assert build['builder_thread_id'] == '01a11dea-f0ee-7b30-b370-23d916676a2e'
assert build['cloud_payload_commit'] == 'f308c919b1bdff287ee274eeeb0ec4d7358b33be'
assert build['cloud_metadata_commit'] == '1e20c4d54fcab10ee9e9560729135fdbb9be8f81'
archives = {}
for version, directory, expected in [('160', OLD, build['baseline_package_sha256']), ('161', NEW, build['package_sha256'])]:
    p = directory / ('local-worker-client_windows_v1.1.23.' + version + '.zip')
    assert sha(p.read_bytes()) == expected
    with zipfile.ZipFile(p) as z:
        assert len(z.namelist()) == len(set(z.namelist())) == 72
        assert z.testzip() is None
        for info in z.infolist():
            assert not PurePosixPath(info.filename).is_absolute() and '..' not in PurePosixPath(info.filename).parts
            assert (info.external_attr >> 16) & 0o170000 != 0o120000
        archives[version] = {n: z.read(n) for n in z.namelist()}
old, new = archives['160'], archives['161']
assert set(new) == set(old)
changed = sorted(n for n in new if new[n] != old[n])
assert changed == ['local_worker_client.py', 'qf_system_executable_custody.py', 'qf_windows_private_maintenance.py']
assert new['local_worker_client.py'] == old['local_worker_client.py'].replace(b'1.1.23.160', b'1.1.23.161').replace(b'qf-windows-private-preflight-20261009-v7', b'qf-windows-private-preflight-20261009-v8')
assert new['qf_windows_private_maintenance.py'] == old['qf_windows_private_maintenance.py'].replace(b'qf-windows-private-preflight-20261009-v7', b'qf-windows-private-preflight-20261009-v8').replace(b'qf-ft-upgrade-capacity-20261007-windows-private-preflight-007', b'qf-ft-upgrade-capacity-20261007-windows-private-preflight-008')
assert new['qf_system_executable_custody.py'] == (HERE / 'inputs/runtime/worker/qf_system_executable_custody.py').read_bytes()
assert new['qf_windows_private_maintenance.py'] != (HERE / 'inputs/runtime/worker/qf_windows_private_maintenance.py').read_bytes()
manifest_raw = (NEW / 'local-worker-client_windows_v1.1.23.161_manifest.json').read_bytes()
m = json.loads(manifest_raw)
old_m = json.loads((OLD / 'local-worker-client_windows_v1.1.23.160_manifest.json').read_bytes())
manifest_changes = sorted(k for k in m.keys() | old_m.keys() if m.get(k) != old_m.get(k))
assert manifest_changes == ['current_worker_version', 'download_url', 'files', 'generated_at', 'package_hash', 'package_size_bytes', 'source_hash', 'windows_private_maintenance', 'worker_version', 'zip_sha256'], manifest_changes
assert m['windows_private_maintenance'] == dict(old_m['windows_private_maintenance'], contract='qf-windows-private-preflight-20261009-v8', task_id='qf-ft-upgrade-capacity-20261007-windows-private-preflight-008')
assert m['download_url'] == old_m['download_url'].replace('1.1.23.160', '1.1.23.161')
assert sha(manifest_raw) == build['manifest_sha256']
assert m['worker_version'] == m['current_worker_version'] == 'V1.1.23.161'
assert m['package_hash'] == m['zip_sha256'] == build['package_sha256']
assert m['source_hash'] == sha(new['local_worker_client.py']) == build['source_hash']
assert m['package_size_bytes'] == (NEW / 'local-worker-client_windows_v1.1.23.161.zip').stat().st_size
assert len(m['files']) == 72 and {r['path'] for r in m['files']} == set(new)
for row in m['files']:
    assert row['sha256'] == sha(new[row['path']]) and row['size_bytes'] == len(new[row['path']])
for name, digest in build['source_pins'].items():
    assert sha(new[name]) == digest
    assert new[name] == (NEW / 'runtime/worker' / name).read_bytes()
oldc = constants(OLD / 'maintenance007_common.py')
newc = constants(NEW / 'maintenance008_common.py')
assert oldc['PINS'] == newc['PINS']
assert newc['BUILDER'] == build['builder_thread_id']
assert newc['PACKAGE_SHA'] == build['package_sha256'] and newc['MANIFEST_SHA'] == build['manifest_sha256']
assert newc['PUBLISHER_SHA'] == sha((NEW / 'publish_worker161.py').read_bytes()) == build['publisher_sha256']
input_path = NEW / (newc['TASK'] + '.json')
payload = json.loads(input_path.read_bytes())
assert sha(input_path.read_bytes()) == newc['INPUT_SHA'] == build['payload']['sha256']
assert payload == {'task_id': newc['TASK'], 'task_type': 'worker_system_observability', 'target_node': 'local-01', 'priority': 30, 'require_worker_version': '1.1.23.161', 'params': {'maintenance_contract': newc['CONTRACT'], 'read_only': True, 'no_model_call': True, 'research_only': True, 'trading_forbidden': True, 'live_forbidden': True, 'deploy_forbidden': True}}
assert type(payload['priority']) is int
assert all(type(v) is bool and v is True for k, v in payload['params'].items() if k != 'maintenance_contract')
assert newc['TASK'].endswith('-008') and newc['CONTRACT'].endswith('-v8')
assert len(list(NEW.glob('*preflight-*.json'))) == 1


def equivalent(oldpath, newpath, publisher=False):
    a, b = oldpath.read_text(), newpath.read_text()
    ca, cb = constants(oldpath), constants(newpath)
    names = ('NEW_ZIP', 'NEW_MANIFEST', 'NEW_SOURCE', 'OLD_ZIP', 'OLD_MANIFEST', 'OLD_SOURCE') if publisher else ('INPUT_SHA', 'PACKAGE_SHA', 'MANIFEST_SHA', 'SOURCE_SHA', 'PUBLISHER_SHA', 'BUILDER')
    mapping = {ca[n]: cb[n] for n in names if n in ca and isinstance(ca[n], str)}
    # Protect every original hash against incidental digits in identity renaming.
    mapping.update({v: v for v in re.findall(r'[0-9a-f]{64}', a) if v not in mapping})
    if publisher:
        mapping.update({'1.1.23.159': '1.1.23.160', '1.1.23.160': '1.1.23.161', 'worker159-preimage': 'worker160-preimage', 'qf160-r1-next': 'qf161-r1-next', 'read-only160': 'read-only161', 'worker_not_fresh_idle159': 'worker_not_fresh_idle160', 'fixed_zero_model_readonly_private007_catalog_tilde_compat_only_snapshot003_and003_to006_preserved_no_redispatch': 'fixed_zero_model_readonly_private008_held_acl_diagnostic_only_snapshot003_and003_to007_preserved_no_redispatch'})
    else:
        mapping.update({'worker160': 'worker161', '160': '161', '007': '008', '-v7': '-v8'})
    mapping['20261007'] = '20261007'
    a = re.sub('|'.join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)), lambda match: mapping[match[0]], a)
    same = ast.dump(ast.parse(a), include_attributes=False) == ast.dump(ast.parse(b), include_attributes=False)
    if not same:
        (HERE / (newpath.name + '.normalized.diff')).write_text(''.join(difflib.unified_diff(a.splitlines(True), b.splitlines(True))))
    return same


equivalence = {
    'publisher': equivalent(OLD / 'publish_worker160.py', NEW / 'publish_worker161.py', True),
    'common': equivalent(OLD / 'maintenance007_common.py', NEW / 'maintenance008_common.py'),
    'runner': equivalent(OLD / 'run_maintenance007.py', NEW / 'run_maintenance008.py'),
    'collector': equivalent(OLD / 'collect_maintenance007_r2.py', NEW / 'collect_maintenance008_r2.py'),
}
assert all(equivalence.values()), equivalence
dest = HERE / 'package008-inputs'
dest.mkdir(exist_ok=True)
for name in ['maintenance008_common.py', 'run_maintenance008.py', 'collect_maintenance008_r2.py', 'test_maintenance008.py', 'publish_worker161.py', input_path.name]:
    raw = (NEW / name).read_bytes()
    if (dest / name).exists(): assert (dest / name).read_bytes() == raw
    else:
        with (dest / name).open('xb') as out: out.write(raw)
assert not (NEW / 'DELIVERY_INDEX.json').exists() or (NEW / 'DELIVERY_INDEX.json').read_bytes() == index_raw
out = {'success': True, 'delivery_index_sha256': sha(index_raw), 'indexed_files': len(index['files']), 'package': build, 'zip_members': 72, 'unchanged_members': 69, 'changed_members': changed, 'manifest_changed_fields': manifest_changes, 'identity_normalized_ast_equivalence': equivalence, 'four_pins': newc['PINS'], 'unique_input_sha256': newc['INPUT_SHA'], 'raw_manifest_sha256': sha(manifest_raw), 'canonical_manifest_sha256': sha(json.dumps(m, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()), 'source_frozen_index_sha256': sha((HERE / 'INPUT_VERIFICATION.json').read_bytes()), 'native_execution': False}
(HERE / 'PACKAGE_INPUT_VERIFICATION.json').write_text(json.dumps(out, indent=2) + '\n')
print(json.dumps({'success': True, 'equivalence': equivalence, 'package_sha256': build['package_sha256'], 'input_sha256': newc['INPUT_SHA']}))
