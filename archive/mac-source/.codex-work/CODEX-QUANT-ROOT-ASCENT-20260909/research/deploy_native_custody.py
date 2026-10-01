"""Publish the strict future-result reader, preserving current recovery behavior."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
sys.path.insert(0, str(D/'research'))
from deploy_recovered_scope import atomic, digest, probe, require_new

SOURCES = {
    'qf_native_execution_contract.py':'worker-v108/qf_native_execution_contract.py',
    'qf_native_execution_artifact.py':'worker-v108/qf_native_execution_artifact.py',
    'native_execution_result_custody.py':'candidate/native_execution_result_custody.py',
    'research_program_controller.py':'candidate/research_program_controller.py',
}
BEFORE = {name:None for name in SOURCES}
BEFORE['research_program_controller.py'] = 'f3e5b9e2139412727288aa576c6bd0d4e47e45bc642974da07e10429fbef6adc'
ROOT_SHA = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
NATIVE_PROBE = '''
import sys,json
sys.path[:0] = [sys.argv[1], '/opt/quant-fabric/10_scripts']
from native_execution_result_custody import recompute_received,CLOCK_SKEW_SECONDS
from qf_native_execution_artifact import ARCHIVE_TYPE,SCHEMA,CAPSULE_LIMIT
assert CLOCK_SKEW_SECONDS == 2
try:
    recompute_received({}, {}, [], {}, {}, '/nonexistent')
except ValueError as e:
    assert str(e) == 'native_execution_custody:not_requested'
else:
    raise AssertionError('unrequested_native_check_accepted')
print(json.dumps({'unrequested_rejected':True,'schema':SCHEMA,'evidence_type':ARCHIVE_TYPE,'capsule_max':CAPSULE_LIMIT}))
'''


def native_probe(directory):
    child = subprocess.run([sys.executable,'-B','-c',NATIVE_PROBE,str(directory)],
                            capture_output=True,text=True,timeout=40)
    if child.returncode:
        raise RuntimeError('native_import_probe_failed:'+child.stderr[-1500:])
    return json.loads(child.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pins',type=Path,required=True)
    parser.add_argument('--pins-sha256',required=True)
    parser.add_argument('--apply',action='store_true')
    args = parser.parse_args()
    assert os.uname().nodename == 'cloud-hub-01'
    assert digest(args.pins) == args.pins_sha256, 'pins_changed'
    pins = json.loads(args.pins.read_bytes())
    assert set(pins) == set(SOURCES), 'incomplete_pin_set'
    live = R/'10_scripts'
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        assert digest(R/'00_root_seed/current_root_package.json') == ROOT_SHA
        for name,path in SOURCES.items():
            assert digest(live/name) == BEFORE[name], 'live_CAS:'+name
            assert digest(D/path) == pins[name], 'candidate_CAS:'+name
            compile((D/path).read_bytes(),path,'exec')
        receipt = {'role':'BUILDER','task_dispatch':False,'canonical_acceptance':False,
                   'root_sha256':ROOT_SHA,'before':probe(live),'target_hashes':pins}
        require_new(receipt['before'])
        if not args.apply:
            print(json.dumps(dict(receipt,status='PLAN_VALIDATED_NO_DEPLOYMENT')))
            return
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        pre = D/'research'/('preimage-native-custody-'+stamp)
        pre.mkdir(exist_ok=False)
        stage = pre/'isolated-behavior'
        stage.mkdir()
        for name,path in SOURCES.items():
            if BEFORE[name]:
                (pre/name).write_bytes((live/name).read_bytes())
            (stage/name).write_bytes((D/path).read_bytes())
        (pre/'manifest.json').write_text(json.dumps({name:{'before':BEFORE[name],'after':pins[name]}
            for name in SOURCES},indent=2)+'\n')
        receipt['candidate_behavior'] = probe(stage)
        require_new(receipt['candidate_behavior'])
        receipt['native_import_failure_smoke'] = native_probe(stage)
        for name in SOURCES:
            if BEFORE[name]:
                (stage/name).write_bytes((pre/name).read_bytes())
            else:
                (stage/name).unlink()
        receipt['isolated_restored_behavior'] = probe(stage)
        assert receipt['isolated_restored_behavior'] == receipt['before'], 'restored_behavior_changed'
        changed = []
        try:
            for name,path in SOURCES.items():
                atomic(live/name,(D/path).read_bytes())
                changed.append(name)
            receipt['after'] = probe(live)
            require_new(receipt['after'])
            receipt['live_native_smoke'] = native_probe(live)
            assert digest(R/'00_root_seed/current_root_package.json') == ROOT_SHA
            receipt['status'] = 'DEPLOYED_STRICT_FUTURE_RESULT_CUSTODY'
        except BaseException as exc:
            for name in reversed(changed):
                if BEFORE[name]:
                    atomic(live/name,(pre/name).read_bytes())
                else:
                    (live/name).unlink()
            receipt['restored_after_failure'] = probe(live)
            assert receipt['restored_after_failure'] == receipt['before']
            receipt.update(status='FAILED_RESTORED',error_type=type(exc).__name__)
            raise
        finally:
            receipt.update(preimage=str(pre),preimage_manifest_sha256=digest(pre/'manifest.json'))
            path = D/'research'/('native-custody-deployment-'+stamp+'.json')
            with path.open('x') as out:
                json.dump(receipt,out,indent=2)
            print(json.dumps({'status':receipt.get('status'),'receipt':str(path),'sha256':digest(path)}))


if __name__ == '__main__':
    main()
