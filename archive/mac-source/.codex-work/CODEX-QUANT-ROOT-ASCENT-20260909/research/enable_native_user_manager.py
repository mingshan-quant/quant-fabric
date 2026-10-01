"""Persist the existing gateway user's bus; no source or approval change."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
REPORT = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
sys.path.insert(0, str(REPORT / 'research'))
from deploy_api_pin_guard import host_identity, frozen, record


def run(*args, env=None):
    r = subprocess.run(args, capture_output=True, text=True, timeout=12, env=env)
    if r.returncode:
        raise RuntimeError('native_command_failed:' + args[0] + ':' + str(r.returncode))
    return r.stdout.strip()


def props(*args):
    return dict(line.split('=', 1) for line in run(*args).splitlines() if '=' in line)


def gateway():
    return props('systemctl', 'show', 'hermes-gateway-cloud-hub.service',
                 '-p', 'MainPID', '-p', 'User', '-p', 'ActiveState', '-p', 'SubState')


def snapshot():
    return {'user':props('loginctl','show-user','root','-p','Linger','-p','State','-p','RuntimePath'),
            'gateway':gateway(), 'user_manager':props('systemctl','show','user@0.service','-p','MainPID','-p','ActiveState'),
            'linger_marker_exists':Path('/var/lib/systemd/linger/root').exists()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--apply', action='store_true')
    args = p.parse_args()
    identity = host_identity()
    before = snapshot()
    assert before['gateway']['User'] == 'root' and before['gateway']['ActiveState'] == 'active'
    assert before['user']['RuntimePath'] == '/run/user/0'
    env = dict(os.environ, XDG_RUNTIME_DIR='/run/user/0')
    enabled = run('systemctl','--user','list-unit-files','--state=enabled','--no-pager','--no-legend',env=env)
    assert not enabled, 'unexpected_enabled_user_units_review_required'
    # This keeps the existing user manager's lifecycle independent of SSH. It
    # does not bypass Hermes's scope, secret scrub, approvals, or acceptance.
    native = ROOT / '06_services/hermes/hermes-agent/tools/process_registry.py'
    source_hash = hashlib.sha256(native.read_bytes()).hexdigest()
    assert source_hash == 'ba97a9d2834c20142a9d7ea800defe9a383df09ac70e7c93f3ee6b83f9e0dba3'
    if before['user']['Linger'] == 'yes':
        print(json.dumps({'status':'CURRENT_NO_MUTATION','snapshot':before}))
        return
    assert before['user']['Linger'] == 'no' and not before['linger_marker_exists']
    if not args.apply:
        print(json.dumps({'status':'PREVIEW','before':before,'enabled_user_units':[], 'host':identity}))
        return
    out = REPORT / 'research/hermes-user-manager' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out.mkdir(parents=True, exist_ok=False)
    record(out/'intent.json', {'host':identity,'before':before,'enabled_user_units':[],
        'source_sha256':source_hash,'change':'loginctl enable-linger root',
        'rollback':'loginctl disable-linger root under an active administrative login after confirming no in-flight user scopes are endangered',
        'source_changed':False,'approval_changed':False,'restart_requested':False})
    evidence = {'observed_at':datetime.now(timezone.utc).isoformat(),'before':before,
                'canonical_acceptance':False,'job_invocations':0,'code_patches':0,'approval_changes':0}
    try:
        run('loginctl','enable-linger','root')
        first = snapshot()
        assert first['user']['Linger'] == 'yes' and first['linger_marker_exists']
        assert first['gateway'] == before['gateway']
        # Restore the exact prior persistence state while the administrative
        # session still holds the user manager, then reapply the accepted HOW.
        run('loginctl','disable-linger','root')
        restored = snapshot()
        assert restored['user']['Linger'] == 'no' and not restored['linger_marker_exists']
        assert restored['gateway'] == before['gateway'] and restored['user_manager']['ActiveState'] == 'active'
        run('loginctl','enable-linger','root')
        after = snapshot()
        assert after['user']['Linger'] == 'yes' and after['linger_marker_exists']
        assert after['gateway'] == before['gateway']
        evidence.update(status='PERSISTENT_USER_MANAGER_ENABLED',after=after,rollback_state_roundtrip=restored,
                        session_free_runtime_validation='PENDING_NATURAL_WINDOW',
                        user_manager_rollback_did_not_interrupt_gateway=True)
        record(out/'receipt.json', evidence)
    except BaseException as error:
        evidence.update(status='TRANSITION_FAILED', error_class=type(error).__name__,current=snapshot())
        record(out/'failure.json', evidence)
        raise
    print(json.dumps({'status':evidence['status'],'receipt':str(out/'receipt.json'),
                      'sha256':hashlib.sha256((out/'receipt.json').read_bytes()).hexdigest(),
                      'gateway_pid_unchanged':before['gateway']['MainPID']}))


if __name__ == '__main__':
    main()
