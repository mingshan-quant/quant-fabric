"""Fixed inactive custody and fixture retirement, not an acceptance or activation."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shlex
import stat
import subprocess
import sys
import tarfile
import types

ROOT = Path('/opt/quant-fabric')
BASE = Path(__file__).resolve().parent
OUT = BASE / 'factory-integration-20261008-b/cloud-runtime-r3-native'
PARENT = ROOT / '04_reports/freqtrade-upgrade-capacity-20261007'
TARGET = PARENT / 'cost-source-namespace-r3'
ARCHIVE_SHA = 'b40a1c7f8a2b6ab55c84fef65a0e000617742d0373441afcdf43b26a4827ad24'
INSTALLER_SHA = '7e3e69924f894192c46ee4946a872580c23026a3b1f6dda771d26fc89c9b73d1'
MATERIALIZATION_SHA = '8d2b2dc99db31edbd6f79470e27d9f31b884350a28394e90add12cd324071b19'
DEFINITION_SHA = 'aa7946a288c47054a4293259ddaaf82cf71e368f2ae37f636d695bafdeb36880'
METADATA = 'fe52f1264d4b8005ea01457b4471393281d621d3'
PAYLOAD = 'bc9a3082d3035cc34027ab89472f67afbeaa0928'
MANIFEST_SHA = 'deff66b87edb907773428eb971d6ecad75061cd1bfa397a84399066fa89c50be'
sha = lambda raw: hashlib.sha256(raw).hexdigest()

def bound_live_path(value):
    relative = PurePosixPath(value)
    assert not relative.is_absolute() and value == relative.as_posix()
    assert relative.parts and not any(p in ('..', '.') for p in relative.parts)
    candidate = ROOT / value
    candidate.resolve(strict=True).relative_to(ROOT.resolve(strict=True))
    return candidate

def validate_documents(raw, definition_raw):
    assert sha(raw) == MATERIALIZATION_SHA and sha(definition_raw) == DEFINITION_SHA
    document, definition = json.loads(raw), json.loads(definition_raw)
    assert document['metadata'] == METADATA and document['payload'] == PAYLOAD
    assert document['manifest_sha256'] == MANIFEST_SHA
    assert document['definition_sha256'] == DEFINITION_SHA
    assert document['preconditions'] == definition['cas_preconditions']
    for key in ('active_root', 'base_migration', 'original_owner_scope', 'pointer'):
        bound_live_path(document['preconditions'][key]['path'])
    return document

def validate_profile(raw):
    values = dict(line.split('=', 1) for line in raw.splitlines() if '=' in line)
    assert values['ProtectSystem'] == 'strict'
    assert shlex.split(values['ReadOnlyPaths']) == [str(ROOT)]
    assert set(shlex.split(values['ReadWritePaths'])) == {str(PARENT), str(OUT)}
    assert len(shlex.split(values['ReadWritePaths'])) == 2
    assert values['PrivateNetwork'] == values['NoNewPrivileges'] == 'yes'
    assert values['CapabilityBoundingSet'] == '' and values['KillMode'] == 'control-group'
    assert values['RuntimeMaxUSec'] in ('45s', '45000000')
    return values

def write_new(name, doc):
    p = OUT / name
    with p.open('xb') as stream:
        stream.write((json.dumps(doc, indent=2) + '\n').encode())
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(OUT, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def identity(path):
    s = path.lstat()
    assert path.resolve(strict=True) == path and stat.S_ISDIR(s.st_mode)
    assert s.st_uid == 0 and not s.st_mode & 0o022
    return [s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid]

def prepare():
    assert os.geteuid() == 0 and not TARGET.exists()
    assert not (OUT / 'PARENT_PREPARATION.json').exists()
    reports_identity = identity(ROOT / '04_reports')
    assert not os.path.lexists(PARENT), 'parent_before_image_changed_reconcile'
    PARENT.mkdir(mode=0o700)
    fd = os.open(PARENT.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    doc = {'schema': 'qf_new_custody_parent_preparation/1',
           'utc': datetime.now(timezone.utc).isoformat(), 'parent': str(PARENT),
           'before': 'ABSENT', 'parent_identity': identity(PARENT),
           'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
           'host_network_namespace_inode': os.stat('/proc/self/ns/net').st_ino,
           'reports_identity': reports_identity, 'target_before': 'ABSENT',
           'owner_source_sha256': '4c71a9d9955853949c4a4d975442716445b033cd7610bc0530a2ed9a99784e71',
           'scope': 'One new noncontrol reports parent for exact inactive Cloud custody',
           'Root_or_registry_or_resource_changes': False}
    write_new('PARENT_PREPARATION.json', doc)
    print(json.dumps(doc))

def stage():
    assert not (OUT / 'NATIVE_STAGE.json').exists(), 'prior_run_reconcile_do_not_repeat'
    document = validate_documents((OUT / 'MATERIALIZATION.json').read_bytes(),
                                  (OUT / 'INSTALLATION_DEFINITION.json').read_bytes())
    qualification = json.loads((OUT / 'QUALIFICATION_LINK.json').read_bytes())
    assert qualification['qualified_for_create_only_stage'] is True
    assert qualification['metadata'] == document['metadata']
    assert qualification['manifest_sha256'] == document['manifest_sha256']
    assert sha((OUT / 'INDEPENDENT_RESULT.json').read_bytes()) == qualification['review_result_sha256']
    preparation = json.loads((OUT / 'PARENT_PREPARATION.json').read_bytes())
    expected = preparation['parent_identity']
    assert identity(PARENT) == expected and not os.path.lexists(TARGET)
    assert sha((OUT / 'runtime49.tar.gz').read_bytes()) == ARCHIVE_SHA == document['archive_sha256']
    members = {}
    with tarfile.open(OUT / 'runtime49.tar.gz', mode='r:gz') as tf:
        for item in tf:
            assert item.isfile() and item.name in document['pins'] and item.name not in members
            assert item.size <= 524288
            raw = tf.extractfile(item).read(524289)
            assert len(raw) == item.size and sha(raw) == document['pins'][item.name]
            members[item.name] = raw
    assert len(members) == 49 and set(members) == set(document['pins'])
    assert sha(members['namespace_installer.py']) == INSTALLER_SHA
    pins = document['pins']
    preimages = {}
    for key in ('active_root', 'base_migration', 'original_owner_scope', 'pointer'):
        bound = document['preconditions'][key]
        p = bound_live_path(bound['path'])
        s = p.lstat()
        assert p.resolve(strict=True) == p and stat.S_ISREG(s.st_mode) and s.st_nlink == 1
        raw = p.read_bytes()
        assert len(raw) <= 131072 and sha(raw) == bound['sha256'], 'live_preimage_changed:' + key
        preimages[key] = {'path': str(p), 'sha256': sha(raw), 'bytes': len(raw)}
    assert os.environ.get('QF_NATIVE_STAGE_UNIT') == 'qf-factory-runtime-r3-20261009'
    proc_status = dict(v.split(':', 1) for v in Path('/proc/self/status').read_text().splitlines() if ':' in v)
    assert int(proc_status['CapEff'].strip(), 16) == 0 and proc_status['NoNewPrivs'].strip() == '1'
    assert not os.access(ROOT / '14_ledgers', os.W_OK) and not os.access(ROOT / '09_configs', os.W_OK)
    assert os.access(PARENT, os.W_OK) and os.access(OUT, os.W_OK)
    assert not os.access('/root/.ssh', os.R_OK)
    assert Path('/proc/sys/kernel/random/boot_id').read_text().strip() == preparation['boot_id']
    assert os.stat('/proc/self/ns/net').st_ino != preparation['host_network_namespace_inode']
    profile = subprocess.run(['/usr/bin/systemctl', 'show', 'qf-factory-runtime-r3-20261009',
                              '--property=ProtectSystem,ReadOnlyPaths,ReadWritePaths,PrivateNetwork,NoNewPrivileges,CapabilityBoundingSet,KillMode,RuntimeMaxUSec,MainPID,ControlGroup,InvocationID'],
                             check=True, capture_output=True, text=True, timeout=4).stdout
    properties = validate_profile(profile)
    assert int(properties['MainPID']) == os.getpid() and properties['ControlGroup']
    actual_cgroups = Path('/proc/self/cgroup').read_text().splitlines()
    assert any(v.split(':', 2)[-1] == properties['ControlGroup'] for v in actual_cgroups)
    module = types.ModuleType('fixed_qualified_custody_installer')
    exec(compile(members['namespace_installer.py'], str(TARGET / 'namespace_installer.py'), 'exec'), module.__dict__)
    fixture = OUT / 'native-recovery-fixture'
    assert not fixture.exists()
    (fixture / module.PARENT).mkdir(parents=True, mode=0o700)
    (fixture / '09_configs').mkdir(mode=0o700)
    with (fixture / '09_configs/research_programs_v1.json').open('xb') as stream:
        stream.write(b'{"development_supply":{}}\n')
    fixture_identity = module.parent_identity(fixture / module.PARENT)
    staged_fixture = module.stage(fixture, members, pins, fixture_identity)
    retired_fixture = module.retire(fixture, staged_fixture['journal'])
    inspected_fixture = module.inspect(fixture, staged_fixture['journal'])
    assert retired_fixture == inspected_fixture and retired_fixture['state'] == 'RETIRED_CUSTODY_ONLY'
    assert not (fixture / module.PARENT / module.TARGET).exists()
    assert module.inventory(fixture / module.PARENT / staged_fixture['journal'] / 'retired', pins)
    receipt = module.stage(ROOT, members, pins, expected)
    inspection = module.inspect(ROOT, receipt['journal'])
    assert receipt == inspection and receipt['state'] == 'STAGED_NOT_ACCEPTED'
    for key, bound in preimages.items():
        assert sha(Path(bound['path']).read_bytes()) == bound['sha256'], 'live_preimage_after_changed:' + key
    doc = {'schema': 'qf_cloud_runtime_r3_native_custody/1',
           'utc': datetime.now(timezone.utc).isoformat(), 'metadata': document['metadata'],
           'manifest_sha256': document['manifest_sha256'], 'target': str(TARGET),
           'parent_identity': expected, 'native_interpreter': sys.executable,
           'native_version': sys.version, 'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
           'native_pid': os.getpid(), 'process_cgroups': actual_cgroups,
           'members': len(members), 'runtime_bytes': sum(map(len, members.values())),
           'actual_process_profile': {'systemctl': profile, 'effective_capabilities': proc_status['CapEff'].strip(),
                                      'no_new_privileges': proc_status['NoNewPrivs'].strip(),
                                      'ledger_and_configs_writable': False, 'named_outputs_writable': True,
                                      'SSH_directory_readable': False, 'separate_network_namespace': True,
                                      'entire_OS_sandbox_or_hostile_root_protection_claimed': False},
           'receipt': receipt, 'inspection': inspection, 'preimages_preserved': preimages,
           'recovery_fixture': {'root': str(fixture), 'stage': staged_fixture['state'],
                                'retirement': retired_fixture['state'], 'inspection': inspected_fixture['state'],
                                'same49_retired_inventory_verified': True, 'real_active_tree_rolled_back': False},
           'current_state': 'STAGED_NOT_ACCEPTED_INACTIVE',
           'activation': False, 'signature': False, 'Registry_acceptance': False,
           'paid_calls': 0, 'Worker_calls': 0, 'new_economic_results': 0,
           'advisory_lock_is_not_hostile_root_isolation': True}
    write_new('NATIVE_STAGE.json', doc)
    print(json.dumps({k: doc[k] for k in ('metadata', 'manifest_sha256', 'members', 'current_state', 'recovery_fixture')}))

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=('prepare', 'stage'))
    args = parser.parse_args()
    prepare() if args.phase == 'prepare' else stage()
