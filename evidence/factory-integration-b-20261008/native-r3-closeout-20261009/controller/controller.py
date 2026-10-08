"""Run one fixed native inactive stage; preserve terminal and cleanup separately."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

BASE = Path(__file__).resolve().parent
OUT = BASE / 'factory-integration-20261008-b/cloud-runtime-r3-native'
PARENT = Path('/opt/quant-fabric/04_reports/freqtrade-upgrade-capacity-20261007')
UNIT = 'qf-factory-runtime-r3-20261009'

def command(argv, timeout=4):
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    return {'returncode': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr}

def cgroup_directory(cgroup):
    matches = []
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        left, right = line.split(' - ', 1)
        mount, fs = left.split(), right.split()
        if fs[0] == 'cgroup2' or (fs[0] == 'cgroup' and 'name=systemd' in fs[2].split(',')):
            if mount[3] == '/':
                matches.append(Path(mount[4]) / cgroup.lstrip('/'))
    assert len(matches) == 1, 'owned_cgroup_mount_mapping_ambiguous'
    return matches[0]

def main():
    record = OUT / 'NATIVE_STAGE_EXECUTION.json'
    assert not record.exists(), 'existing_execution_reconcile_do_not_repeat'
    initial = command(['/usr/bin/systemctl', 'show', UNIT, '--property=LoadState,ActiveState'])
    assert 'LoadState=not-found' in initial['stdout']
    helper = BASE / 'stage_cloud_runtime_r3_onsite.py'
    helper_sha = hashlib.sha256(helper.read_bytes()).hexdigest()
    boot = ('import hashlib;from pathlib import Path;p=Path('+repr(str(helper))+');b=p.read_bytes();'
            'assert hashlib.sha256(b).hexdigest()=='+repr(helper_sha)+';'
            'g={"__name__":"__main__","__file__":str(p)};exec(compile(b,str(p),"exec"),g)')
    argv = ['/usr/bin/systemd-run', '--system', '--pipe', '--wait', '--collect', '--quiet',
            '--no-ask-password', '--unit='+UNIT, '--service-type=simple',
            '--property=ProtectSystem=strict', '--property=ReadOnlyPaths=/opt/quant-fabric',
            '--property=ReadWritePaths='+str(PARENT)+' '+str(OUT),
            '--property=PrivateNetwork=yes', '--property=NoNewPrivileges=yes',
            '--property=CapabilityBoundingSet=', '--property=InaccessiblePaths=/root/.ssh',
            '--property=KillMode=control-group', '--property=Restart=no',
            '--property=RuntimeMaxSec=45s', '--property=TimeoutStopSec=1s',
            '--property=MemoryMax=256M', '--property=UMask=0077',
            '--setenv=PYTHONDONTWRITEBYTECODE=1', '--setenv=QF_NATIVE_STAGE_UNIT='+UNIT,
            '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python', '-B', '-c', boot, 'stage']
    doc = {'schema': 'qf_fixed_native_stage_execution/1',
           'started_utc': datetime.now(timezone.utc).isoformat(),
           'unit': UNIT, 'helper_sha256': helper_sha, 'argv': argv, 'cleanup_errors': []}
    process = None
    with (OUT / 'NATIVE_STAGE_STDOUT.txt').open('xb') as stdout, (OUT / 'NATIVE_STAGE_STDERR.txt').open('xb') as stderr:
        try:
            process = subprocess.Popen(argv, stdout=stdout, stderr=stderr)
            for _ in range(30):
                observation = command(['/usr/bin/systemctl', 'show', UNIT,
                                       '--property=MainPID,ControlGroup,InvocationID,ActiveState'])
                values = dict(v.split('=', 1) for v in observation['stdout'].splitlines() if '=' in v)
                if values.get('MainPID', '0') != '0' and values.get('ControlGroup'):
                    doc['running_observation'] = observation
                    doc['owned_cgroup'] = values['ControlGroup']
                    break
                if process.poll() is not None:
                    break
                time.sleep(.02)
            try:
                doc['native_client_returncode'] = process.wait(timeout=55)
            except subprocess.TimeoutExpired:
                doc['failure'] = 'CLIENT_TIMEOUT_NOT_NATIVE_SUCCESS'
        except BaseException as error:
            doc['failure'] = 'CONTROLLER_EXCEPTION_NOT_NATIVE_SUCCESS'
            doc['primary_error'] = {'type': type(error).__name__, 'message': str(error)[:512]}
        finally:
            try:
                doc['stop'] = command(['/usr/bin/systemctl', 'stop', UNIT])
            except Exception as error:
                doc['cleanup_errors'].append('stop:'+type(error).__name__)
            if process is not None:
                try:
                    if process.poll() is None:
                        process.kill()
                    doc['client_reaped_returncode'] = process.wait(timeout=4)
                except Exception as error:
                    doc['cleanup_errors'].append('client_reap:'+type(error).__name__)
            try:
                doc['after'] = command(['/usr/bin/systemctl', 'show', UNIT,
                                        '--property=LoadState,ActiveState,MainPID,ControlGroup,Result,ExecMainCode,ExecMainStatus'])
                values = dict(v.split('=', 1) for v in doc['after']['stdout'].splitlines() if '=' in v)
                if not doc.get('owned_cgroup') and (OUT / 'NATIVE_STAGE.json').exists():
                    receipt = json.loads((OUT / 'NATIVE_STAGE.json').read_bytes())
                    profile = receipt['actual_process_profile']['systemctl']
                    doc['owned_cgroup'] = dict(v.split('=', 1) for v in profile.splitlines() if '=' in v)['ControlGroup']
                group = cgroup_directory(doc['owned_cgroup'])
                doc['actual_cgroup_directory'] = str(group)
                doc['actual_cgroup_exists_after'] = group.exists()
                doc['actual_cgroup_processes_after'] = (group / 'cgroup.procs').read_text() if group.exists() else None
                doc['cleanup_verified'] = (values.get('MainPID') == '0'
                    and values.get('ActiveState') in ('inactive', 'failed')
                    and not group.exists())
            except Exception as error:
                doc['cleanup_errors'].append('postcheck:'+type(error).__name__)
    doc['finished_utc'] = datetime.now(timezone.utc).isoformat()
    doc['native_stage_record_present'] = (OUT / 'NATIVE_STAGE.json').exists()
    doc['evidence_success'] = (doc.get('native_client_returncode') == 0
        and doc.get('cleanup_verified') is True and not doc['cleanup_errors']
        and doc['native_stage_record_present'])
    with record.open('xb') as stream:
        stream.write((json.dumps(doc, indent=2)+'\n').encode())
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps(doc))
    if not doc['evidence_success']:
        raise SystemExit(1)

if __name__ == '__main__':
    main()
