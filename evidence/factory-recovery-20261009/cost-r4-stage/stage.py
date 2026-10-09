"""Fixed three-group inactive custody; never load the research candidate."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import tarfile
import types

ROOT = Path('/opt/quant-fabric')
BASE = Path(__file__).resolve().parent
PARENT = ROOT/'04_reports/freqtrade-upgrade-capacity-20261007'
UNIT = 'qf-cost-r4-custody-20261009'
INSTALLER_SHA = '7e3e69924f894192c46ee4946a872580c23026a3b1f6dda771d26fc89c9b73d1'
ARCHIVE_SHA = 'e6f38962acff4f8a814fae288081ba3bd810d205519cd5f90edf323a3b940f25'
GROUPS = {
    'cost-source-namespace-r4': (43, set()),
    'cost-consumer-entry-r2': (5, {'cost_entry.py', 'cost_binding.json', 'owner_scope.json',
                                 'cost_activation.py', 'activation_plan.json'}),
    'cost-program-seam-r1': (3, {'cost_program_child.py', 'cost_program_bridge.py', 'program_owner_scope.json'}),
}
CONTROL = ('00_root_seed/current_root_package.json', '09_configs/research_programs_v1.json',
           '10_scripts/research_program_controller.py')
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def installer(group):
    raw = (BASE/'original_r3_installer.py').read_bytes()
    assert sha(raw) == INSTALLER_SHA and group in GROUPS
    module = types.ModuleType('fixed_r4_custody_adapter')
    exec(compile(raw, str(BASE/'original_r3_installer.py'), 'exec'), module.__dict__)
    # Only fixed destination/member names differ. Keep the existing shared lock.
    module.TARGET, module.TOP_FILES = group, GROUPS[group][1]
    return module


def save(name, value):
    helper = installer('cost-source-namespace-r4')
    helper.durable(BASE/name, helper.encoded(value))


def controls():
    helper = installer('cost-source-namespace-r4')
    result = {}
    for name in CONTROL:
        raw, state = helper.plain(ROOT/name)
        result[name] = {'sha256': sha(raw), 'bytes': len(raw)}
    return result


def capture():
    helper = installer('cost-source-namespace-r4')
    assert all(not os.path.lexists(PARENT/g) for g in GROUPS), 'existing_target_reconcile'
    save('PREIMAGE.json', {'utc': datetime.now(timezone.utc).isoformat(),
                          'parent_identity': helper.parent_identity(PARENT),
                          'controls': controls(), 'host_net_inode': os.stat('/proc/self/ns/net').st_ino,
                          'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip()})


def payloads():
    assert sha((BASE/'custody51.tar.gz').read_bytes()) == ARCHIVE_SHA
    description = json.loads((BASE/'MATERIALIZATION.json').read_bytes())
    assert description['metadata'] == 'ba9ec7fe6f63db5d75ae4611fca1f20b634ba129'
    assert description['archive_sha256'] == ARCHIVE_SHA
    pins = description['groups']
    assert set(pins) == set(GROUPS)
    result = {g: {} for g in GROUPS}
    with tarfile.open(BASE/'custody51.tar.gz', 'r:gz') as archive:
        for item in archive:
            group, separator, name = item.name.partition('/')
            assert separator and group in GROUPS and name in pins[group] and name not in result[group]
            assert item.isfile() and item.size <= 524288
            raw = archive.extractfile(item).read(524289)
            assert len(raw) == item.size and sha(raw) == pins[group][name]
            result[group][name] = raw
    for group, members in result.items():
        assert set(members) == set(pins[group]) and len(members) == GROUPS[group][0]
    return result, pins


def stage():
    assert not (BASE/'NATIVE_STAGE.json').exists(), 'existing_receipt_reconcile'
    preimage = json.loads((BASE/'PREIMAGE.json').read_bytes())
    qualification_raw = (BASE/'review/RESULTS.json').read_bytes()
    qualification = json.loads(qualification_raw)
    assert qualification['decision'] == 'LIMITED_FIXED_R4_STAGE_GO'
    assert qualification['stage_sha256'] == sha(Path(__file__).read_bytes())
    assert qualification['materialization_sha256'] == sha((BASE/'MATERIALIZATION.json').read_bytes())
    assert qualification['production_activation_allowed'] is False
    assert controls() == preimage['controls']
    assert Path('/proc/sys/kernel/random/boot_id').read_text().strip() == preimage['boot_id']
    assert os.stat('/proc/self/ns/net').st_ino != preimage['host_net_inode']
    status = dict(v.split(':', 1) for v in Path('/proc/self/status').read_text().splitlines() if ':' in v)
    assert int(status['CapEff'].strip(), 16) == 0 and status['NoNewPrivs'].strip() == '1'
    assert not os.access(ROOT/'09_configs', os.W_OK) and not os.access(ROOT/'14_ledgers', os.W_OK)
    assert not os.access('/root/.ssh', os.R_OK)
    profile = subprocess.check_output(['/usr/bin/systemctl', 'show', UNIT,
        '--property=ProtectSystem,ReadOnlyPaths,ReadWritePaths,PrivateNetwork,NoNewPrivileges,CapabilityBoundingSet,KillMode,RuntimeMaxUSec,MainPID,ControlGroup,InvocationID'],
        text=True, timeout=4)
    values = dict(v.split('=', 1) for v in profile.splitlines() if '=' in v)
    assert values['ProtectSystem'] == 'strict' and values['PrivateNetwork'] == values['NoNewPrivileges'] == 'yes'
    assert values['CapabilityBoundingSet'] == '' and values['KillMode'] == 'control-group'
    assert values['RuntimeMaxUSec'] in ('45s', '45000000')
    assert shlex.split(values['ReadOnlyPaths']) == [str(ROOT)]
    assert set(shlex.split(values['ReadWritePaths'])) == {str(PARENT), str(BASE)}
    assert int(values['MainPID']) == os.getpid()
    assert any(line.split(':', 2)[-1] == values['ControlGroup'] for line in Path('/proc/self/cgroup').read_text().splitlines())
    members, pins = payloads()
    helper = installer('cost-source-namespace-r4')
    assert helper.parent_identity(PARENT) == preimage['parent_identity']
    assert all(not os.path.lexists(PARENT/g) for g in GROUPS), 'existing_group_no_retry'
    fixture = BASE/'native-fixture'
    assert not fixture.exists()
    (fixture/helper.PARENT).mkdir(parents=True, mode=0o700)
    (fixture/'09_configs').mkdir(mode=0o700)
    helper.durable(fixture/'09_configs/research_programs_v1.json', b'{"development_supply":{}}\n')
    fixture_result = {}
    for group in GROUPS:
        module = installer(group)
        identity = module.parent_identity(fixture/module.PARENT)
        receipt = module.stage(fixture, members[group], pins[group], identity)
        try:
            module.stage(fixture, members[group], pins[group], identity)
        except ValueError as error:
            assert str(error) == 'namespace_install:target_not_absent'
        else:
            raise AssertionError('existing_target_overwritten')
        assert module.inspect(fixture, receipt['journal']) == receipt
        retired = module.retire(fixture, receipt['journal'])
        assert retired == module.inspect(fixture, receipt['journal'])
        assert retired['state'] == 'RETIRED_CUSTODY_ONLY'
        fixture_result[group] = {'created': len(members[group]), 'retired': retired, 'duplicate_rejected': True}
    save('FIXTURE.json', fixture_result)
    receipts = {}
    for group in GROUPS:
        assert controls() == preimage['controls'], 'control_drift_before_group'
        module = installer(group)
        receipt = module.stage(ROOT, members[group], pins[group], preimage['parent_identity'])
        assert not os.path.lexists(PARENT/receipt['journal']/'HELD.json'), 'unknown_journal'
        assert module.inspect(ROOT, receipt['journal']) == receipt
        receipts[group] = receipt
        save('GROUP_'+group+'.json', receipt)
    assert controls() == preimage['controls'], 'control_drift_after'
    save('NATIVE_STAGE.json', {'utc': datetime.now(timezone.utc).isoformat(), 'state': 'STAGED_NOT_ACCEPTED_INACTIVE',
         'actual_profile': profile, 'pid': os.getpid(), 'interpreter': os.readlink('/proc/self/exe'),
         'qualified_review_sha256': sha(qualification_raw), 'controls_preserved': preimage['controls'],
         'receipts': receipts, 'fixture': fixture_result, 'candidate_modules_imported': False,
         'activation': False, 'signature': False, 'paid_calls': 0, 'economic_dispatches': 0})
    print(json.dumps({'state': 'STAGED_NOT_ACCEPTED_INACTIVE', 'members': 51, 'groups': list(receipts)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=('capture', 'stage'))
    args = parser.parse_args()
    capture() if args.phase == 'capture' else stage()
