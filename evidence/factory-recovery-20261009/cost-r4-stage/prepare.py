"""Build a fixed inactive custody closure from authenticated Git originals."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import subprocess
import tarfile

META = 'ba9ec7fe6f63db5d75ae4611fca1f20b634ba129'
PAYLOAD = '786acccb4cf7b735d39c4dc265798f57ffeacb62'
PREFIX = 'evidence/cost-program-seam-r1-20261009'
MANIFEST_SHA = 'a542856fb1e03bd0b60640d20ebb96aa54abf7c463c7d504febc1f3f0eb7c290'
OLD_ARCHIVE_SHA = 'b40a1c7f8a2b6ab55c84fef65a0e000617742d0373441afcdf43b26a4827ad24'
OLD_INSTALLER_SHA = '7e3e69924f894192c46ee4946a872580c23026a3b1f6dda771d26fc89c9b73d1'
PARENT = '/opt/quant-fabric/04_reports/freqtrade-upgrade-capacity-20261007'
GROUP_FILES = {
    'cost-consumer-entry-r2': ('cost_entry.py', 'cost_binding.json', 'owner_scope.json',
                              'cost_activation.py', 'activation_plan.json'),
    'cost-program-seam-r1': ('cost_program_child.py', 'cost_program_bridge.py', 'program_owner_scope.json'),
}
sha = lambda value: hashlib.sha256(value).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--old-archive', type=Path, required=True)
    args = parser.parse_args()
    out = Path(__file__).resolve().parent

    def git(commit, name):
        p = PurePosixPath(name)
        assert len(commit) == 40 and all(c in '0123456789abcdef' for c in commit)
        assert not p.is_absolute() and '..' not in p.parts and str(p) == name
        return subprocess.run(['git', 'show', commit+':'+name], cwd=args.repo,
                              capture_output=True, check=True, timeout=10).stdout

    manifest_raw = git(META, PREFIX+'/manifest.json')
    assert sha(manifest_raw) == MANIFEST_SHA
    mapping_raw = git(PAYLOAD, PREFIX+'/MATERIALIZATION.json')
    plan_raw = git(PAYLOAD, PREFIX+'/activation_plan.json')
    mapping, plan = json.loads(mapping_raw), json.loads(plan_raw)
    old = args.old_archive.read_bytes()
    assert sha(old) == OLD_ARCHIVE_SHA
    with tarfile.open(fileobj=io.BytesIO(old), mode='r:gz') as archive:
        installer = archive.extractfile('namespace_installer.py').read()
        descriptor = archive.extractfile('source-control/consumer_version.json').read()
    assert sha(installer) == OLD_INSTALLER_SHA
    descriptor_ref = plan['source_namespace']['replacement_descriptors']['consumer_version']
    assert sha(descriptor) == descriptor_ref['sha256']
    groups = {'cost-source-namespace-r4': {}}
    origins = {}
    for row in mapping['source_files']:
        source = ({'commit': PAYLOAD, 'path': PREFIX+'/'+row['delivery_member']}
                  if 'delivery_member' in row else row['original_source'])
        raw = git(source['commit'], source['path'])
        rel = row['materialize_relative']
        assert row['physical_target'] == PARENT+'/cost-source-namespace-r4/'+rel
        assert sha(raw) == row['sha256'] and rel not in groups['cost-source-namespace-r4']
        groups['cost-source-namespace-r4'][rel] = raw
        origins['cost-source-namespace-r4/'+rel] = source
    assert len(groups['cost-source-namespace-r4']) == 42
    groups['cost-source-namespace-r4']['source-control/consumer_version.json'] = descriptor
    origins['cost-source-namespace-r4/source-control/consumer_version.json'] = {
        'archive_sha256': OLD_ARCHIVE_SHA, 'member': 'source-control/consumer_version.json'}
    for group, names in GROUP_FILES.items():
        groups[group] = {}
        for name in names:
            raw = git(PAYLOAD, PREFIX+'/'+name)
            groups[group][name] = raw
            origins[group+'/'+name] = {'commit': PAYLOAD, 'path': PREFIX+'/'+name}
    rows, pins = [], {}
    for group, members in groups.items():
        pins[group] = {}
        for name, raw in members.items():
            assert len(raw) <= 524288
            if name.endswith('.py'):
                compile(raw, group+'/'+name, 'exec')
            pins[group][name] = sha(raw)
            rows.append({'group': group, 'path': name, 'sha256': sha(raw),
                         'bytes': len(raw), 'origin': origins[group+'/'+name]})
    assert len(rows) == 51 and sum(row['bytes'] for row in rows) < 8*1024**2
    with (out/'custody51.tar.gz').open('xb') as stream:
        with tarfile.open(fileobj=stream, mode='w:gz') as archive:
            for group, members in sorted(groups.items()):
                for name, raw in sorted(members.items()):
                    item = tarfile.TarInfo(group+'/'+name)
                    item.size, item.mode, item.mtime = len(raw), 0o600, 0
                    archive.addfile(item, io.BytesIO(raw))
    with (out/'original_r3_installer.py').open('xb') as stream:
        stream.write(installer)
    record = {'schema': 'qf_fixed_r4_three_group_custody_v1', 'metadata': META,
              'payload': PAYLOAD, 'manifest_sha256': MANIFEST_SHA,
              'mapping_sha256': sha(mapping_raw), 'plan_sha256': sha(plan_raw),
              'installer_sha256': OLD_INSTALLER_SHA, 'old_archive_sha256': OLD_ARCHIVE_SHA,
              'archive_sha256': sha((out/'custody51.tar.gz').read_bytes()),
              'groups': pins, 'rows': rows, 'activation': False, 'acceptance': False,
              'paid_calls': 0, 'production_pointer_written': False}
    with (out/'MATERIALIZATION.json').open('xb') as stream:
        stream.write((json.dumps(record, indent=2)+'\n').encode())
    print(json.dumps({'groups': {g: len(m) for g, m in groups.items()},
                      'bytes': sum(row['bytes'] for row in rows),
                      'archive_sha256': record['archive_sha256']}))


if __name__ == '__main__':
    main()
