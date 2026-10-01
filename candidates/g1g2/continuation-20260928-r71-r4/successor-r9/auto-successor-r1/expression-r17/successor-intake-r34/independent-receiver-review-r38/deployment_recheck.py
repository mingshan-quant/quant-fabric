"""Actual deployment control flow in R38 scratch; external authority is NOT tested."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import types
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'deploy_receiver34.py'
GUARD = HERE.parent / 'bounded_receiver_resource34.py'
DATA, GDATA = SOURCE.read_bytes(), GUARD.read_bytes()


def module(data, path):
    value = types.ModuleType('independent_scratch')
    value.__file__ = str(path)
    exec(compile(data, str(path), 'exec'), value.__dict__)
    return value


G = module(GDATA, GUARD)
probes = []


def scenario(kind):
    with tempfile.TemporaryDirectory(prefix='deploy-recheck-', dir=HERE) as tmp:
        root = Path(tmp)
        local = root / '04_reports/review'
        out = local / 'receiver-freeze'
        for path in (out, root / '09_configs/research_settlement_receiver_state',
                     root / '10_scripts', root / '14_ledgers'):
            path.mkdir(parents=True, exist_ok=True)
        helper, guard_path = local / 'deploy.py', local / 'guard.py'
        helper.write_bytes(DATA)
        guard_path.write_bytes(GDATA)
        D = module(DATA, helper)
        D.ROOT, D.HERE, D.OUT = root, local, out
        observer = root / 'observer.lock'
        config_path = root / '09_configs/research_settlement_receiver.json'
        relay_path = root / '10_scripts/research_settlement_relay.py'
        old_config, old_relay = local / 'old-config.json', local / 'old-relay.py'
        candidate = local / 'candidate.py'
        old_config.write_bytes(b'OLD_CONFIG\n')
        old_relay.write_bytes(b'OLD_RELAY\n')
        candidate.write_bytes(b'NEW_RELAY\n')
        config = dict(operating_resource_guard=D.ref(guard_path),
                      operating_resource_revision={'offline': 'NOT_AUTHORITY'}, relay=D.ref(candidate))
        proposed = D.encode(config)
        (out / 'receiver-config.proposed.json').write_bytes(proposed)
        before = {config_path: old_config.read_bytes(), relay_path: old_relay.read_bytes()}
        after = {config_path: proposed, relay_path: candidate.read_bytes()}
        for path, value in before.items():
            path.write_bytes(value)
        sentinels = [root / '14_ledgers/paid-intent.marker',
                     root / '09_configs/research_settlement_receiver_state/old-event.marker',
                     root / 'database.marker']
        for path in sentinels:
            path.write_bytes(b'UNCHANGED_CUSTODY\n')
        baseline = {str(p): p.read_bytes() for p in sentinels}
        signature, event = 'OFFLINE_NOT_SIGNATURE', b'{"event_id":"offline"}'
        context = dict(revision=dict(upper_config=D.ref(old_config), manifest={'offline': 'NOT_ACCEPTED'}),
            manifest=dict(candidate_deployed=False, resource_grant=False,
                files=[D.ref(helper)], receiver_runtime_installation=dict(relay=dict(
                    destination=str(relay_path.relative_to(root)), source=config['relay'],
                    preimage=D.ref(old_relay), sha256=D.sha(after[relay_path])))))
        calls, restores, writes, output = [], [], [], []
        authority_calls = []
        replaying = False
        guard = types.SimpleNamespace(validate=lambda *a: context,
            actor=lambda *a: (signature, event), quiet=lambda *a: None, freeze=G.freeze)
        actual_atomic, actual_restore, actual_fsync = D.atomic, D.restore_owned, os.fsync
        locks = [observer, root / '14_ledgers/.research_development_supply.lock',
                 root / '14_ledgers/.research_program_admission.lock',
                 root / '09_configs/research_settlement_receiver_state/.lock']

        def lock_state():
            held = []
            for path in locks:
                with path.open('a') as stream:
                    try:
                        D.fcntl.flock(stream, D.fcntl.LOCK_EX | D.fcntl.LOCK_NB)
                    except BlockingIOError:
                        held.append(True)
                    else:
                        held.append(False)
                        D.fcntl.flock(stream, D.fcntl.LOCK_UN)
            return held

        def command(*args):
            calls.append(dict(argv=args, before=all(p.read_bytes() == v for p, v in before.items()),
                              after=all(p.read_bytes() == v for p, v in after.items())))
            stops = sum(row['argv'][1] == 'stop' for row in calls)
            if args[1] == 'stop':
                assert (out / 'deployment-intent.json').is_file()
                if kind == 'initial_stop_failure' and stops == 1:
                    raise OSError('initial-stop-failure')
                if kind in ('rollback_stop_failure', 'rollback_stop_and_logging_failure') and stops == 2:
                    raise OSError('rollback-stop-failure')
            if args[1] == 'start' and kind == 'start_failure' and not calls[-1]['before']:
                raise OSError('candidate-start-failure')

        def receiving_authority(*args):
            authority_calls.append(dict(replaying=replaying))
            if kind in ('identity_failure', 'rollback_stop_failure', 'rollback_stop_and_logging_failure'):
                raise ValueError('installed-identity-failure')
            if replaying and kind == 'completed_live_authority_failure':
                raise ValueError('replay-installed-authority-failure')

        def restore(*args):
            restores.append(lock_state())
            return actual_restore(*args)

        def fsync_directory_failure(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError('receipt-directory-fsync-failure-after-replace')
            return actual_fsync(fd)

        def atomic(path, value, mode):
            writes.append(str(path.relative_to(root)))
            if (path == out / 'deployment.json' and kind in ('receipt_fsync_failure', 'receipt_and_restore_fsync_failure')) or (
                    path == config_path and value == before[config_path] and kind == 'receipt_and_restore_fsync_failure'):
                with patch.object(D.os, 'fsync', fsync_directory_failure):
                    return actual_atomic(path, value, mode)
            return actual_atomic(path, value, mode)

        if kind == 'rollback_stop_and_logging_failure':
            def freeze(path, value):
                if path.name == 'rollback-service-stop-failure.json':
                    raise OSError('logging-failure')
                return G.freeze(path, value)
            guard.freeze = freeze

        def status(*args, **kwargs):
            assert args[0] == ['systemctl', 'is-active', D.DAEMON], args
            inactive = kind in ('crash_recovery', 'fresh_inactive') or (
                kind == 'receipt_and_restore_fsync_failure' and bool(restores))
            return types.SimpleNamespace(returncode=3 if inactive else 0)

        def run():
            try:
                text = io.StringIO()
                with redirect_stdout(text):
                    D.main()
            except Exception as exc:
                return type(exc).__name__ + ':' + str(exc)
            output.append(json.loads(text.getvalue()))
            return None

        path_type = Path
        with patch.object(D.os, 'geteuid', lambda: 0), \
             patch.object(D.os, 'statvfs', lambda *a: types.SimpleNamespace(f_bavail=2**22, f_frsize=4096)), \
             patch.object(D, 'Path', lambda p: observer if str(p) == '/run/lock/quant-fabric-research-observer.lock' else path_type(p)), \
             patch.object(D, 'load', lambda p: guard if p == guard_path else types.SimpleNamespace(receiving_authority=receiving_authority)), \
             patch.object(D, 'command', command), patch.object(D.subprocess, 'run', status), \
             patch.object(D, 'atomic', atomic), patch.object(D, 'restore_owned', restore):
            if kind in ('crash_recovery', 'wrong_intent', 'later_writer', 'mixed_without_intent'):
                if kind != 'mixed_without_intent':
                    intent = dict(schema_version='receiver_two_file_deployment_intent_v1',
                        manifest=context['revision']['manifest'], signature=signature,
                        before={str(p.relative_to(root)): D.sha(v) for p, v in before.items()},
                        after={str(p.relative_to(root)): D.sha(v) for p, v in after.items()},
                        helper=D.ref(helper), database_restored=False, paid_call=False)
                    if kind == 'wrong_intent':
                        intent['signature'] = 'WRONG'
                    G.freeze(out / 'deployment-intent.json', intent)
                actual_atomic(relay_path, after[relay_path], 0o644)
                if kind == 'later_writer':
                    relay_path.write_bytes(b'LATER_WRITER\n')
            error = run()
            initial_state = dict(before=all(p.read_bytes() == v for p, v in before.items()),
                                 after=all(p.read_bytes() == v for p, v in after.items()), commands=list(calls))
            if kind in ('success', 'completed_record_identity_failure', 'completed_live_authority_failure'):
                assert error is None, error
                replaying = True
                calls.clear()
                writes.clear()
                if kind == 'completed_record_identity_failure':
                    record = json.loads((out / 'deployment.json').read_bytes())
                    record['after'][str(relay_path.relative_to(root))] = '0' * 64
                    (out / 'deployment.json').write_bytes(D.encode(record))
                error = run()
                if kind == 'success':
                    assert error is None and [r['argv'][1] for r in calls] == ['is-active'] and not writes
                    assert len(authority_calls) == 2
                else:
                    assert error is not None and not calls and not writes
            if kind == 'receipt_fsync_failure':
                assert (out / 'deployment.json').exists()
                assert all(p.read_bytes() == v for p, v in before.items())
                historical = (out / 'deployment.json').read_bytes()
                misleading = out / 'deployment-recovery-99999999999999999999999.json'
                misleading.write_bytes(b'HISTORICAL_NAME_IS_NOT_AUTHORITY\n')
                recovery_error = run()
                assert recovery_error is None, recovery_error
                assert (out / 'deployment.json').read_bytes() == historical
                assert misleading.read_bytes() == b'HISTORICAL_NAME_IS_NOT_AUTHORITY\n'
                selected = root / output[-1]['deployment']['path']
                assert selected != misleading and selected != out / 'deployment.json'
                assert selected.name.startswith('deployment-recovery-')
                value = json.loads(selected.read_bytes())
                assert value['historical_observation_only'] is True and value['requires_current_readback'] is True
                assert output[-1]['deployment'] == D.ref(selected)
            elif kind == 'receipt_and_restore_fsync_failure':
                assert not initial_state['before'] and not initial_state['after']
                assert initial_state['commands'][-1]['argv'][1] == 'stop'
                assert not any(r['argv'][1] == 'start' and not r['before'] and not r['after']
                               for r in initial_state['commands'])
                recovery_error = run()
                assert recovery_error is None, recovery_error
            else:
                recovery_error = None
        assert baseline == {str(p): p.read_bytes() for p in sentinels}
        return dict(name=kind, error=error, initial_state=initial_state, recovery_error=recovery_error,
            selected_output=output, commands=calls, installed_authority_calls=authority_calls,
            restore_locks=restores, writes=writes,
            final_before=all(p.read_bytes() == v for p, v in before.items()),
            final_after=all(p.read_bytes() == v for p, v in after.items()),
            database_admission_paid_custody_unchanged=True,
            completed_record_exists=(out / 'deployment.json').exists())


for kind in ('success', 'identity_failure', 'start_failure', 'initial_stop_failure',
             'rollback_stop_failure', 'rollback_stop_and_logging_failure', 'crash_recovery',
             'fresh_inactive', 'wrong_intent', 'later_writer', 'mixed_without_intent', 'receipt_fsync_failure',
             'receipt_and_restore_fsync_failure', 'completed_record_identity_failure',
             'completed_live_authority_failure'):
    result = scenario(kind)
    if kind in ('identity_failure', 'start_failure', 'rollback_stop_failure', 'rollback_stop_and_logging_failure'):
        assert result['final_before'] and result['restore_locks'] == [[True] * 4], result
    if kind in ('rollback_stop_failure', 'rollback_stop_and_logging_failure'):
        assert not any(row['argv'][1] == 'start' for row in result['commands']), result
    if kind == 'initial_stop_failure':
        assert [row['argv'][1] for row in result['commands']] == ['stop', 'start', 'is-active'], result
    if kind == 'crash_recovery':
        assert result['error'] is None and result['final_after'], result
    if kind in ('fresh_inactive', 'wrong_intent', 'later_writer', 'mixed_without_intent'):
        assert result['error'] is not None and not result['commands'] and not result['writes'], result
    if kind == 'receipt_and_restore_fsync_failure':
        assert result['final_after'] and result['recovery_error'] is None, result
    probes.append(result)

evidence = dict(status='PARTIAL_NOT_PRODUCTION_OR_HERMES_ACCEPTANCE',
    inputs={str(SOURCE): hashlib.sha256(DATA).hexdigest(), str(GUARD): hashlib.sha256(GDATA).hexdigest()},
    input_drift=SOURCE.read_bytes() != DATA or GUARD.read_bytes() != GDATA,
    probes=probes, line_proof=DATA.decode().splitlines()[107:209],
    limits='Actual deploy main in isolated R38 scratch, actual guard.freeze and atomic/restore. Authority and service calls substituted; no live deploy, signer, SSH or model. Crash fixture is owned mixed bytes plus inactive=3, not a power-loss test.')
(HERE / 'deployment-final-recheck-evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
print(json.dumps(evidence, indent=2))
