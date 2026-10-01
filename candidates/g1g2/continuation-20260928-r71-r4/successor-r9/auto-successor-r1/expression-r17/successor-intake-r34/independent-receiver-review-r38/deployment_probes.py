"""Test only actual file primitives and stop-cleanup AST in R38 scratch."""
import ast
from contextlib import ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'deploy_receiver34.py'
DATA = SOURCE.read_bytes()
sys.dont_write_bytecode = True
D = types.ModuleType('independent_deployment_primitives')
D.__file__ = str(SOURCE)
exec(compile(DATA, str(SOURCE), 'exec'), D.__dict__)


def deny(*a, **k):
    raise AssertionError('NO_DEPLOYMENT_COMMAND_OR_SIGNER')


def refusal(fn, reason):
    try:
        fn()
    except ValueError as exc:
        assert reason in str(exc), str(exc)
        return str(exc)
    raise AssertionError('expected refusal')


probes = []
with tempfile.TemporaryDirectory(prefix='deploy-scratch-', dir=HERE) as tmp:
    root = Path(tmp)
    config, relay, db = root / 'config.json', root / 'relay.py', root / 'database.marker'
    before = {config: b'OLD_CONFIG\n', relay: b'OLD_RELAY\n'}
    after = {config: b'NEW_CONFIG\n', relay: b'NEW_RELAY\n'}
    modes = {config: 0o600, relay: 0o644}
    db.write_bytes(b'DATABASE_MUST_NOT_CHANGE\n')
    db_sha = hashlib.sha256(db.read_bytes()).hexdigest()
    atomic = D.atomic

    def reset(values):
        for p, data in values.items():
            atomic(p, data, modes[p])

    with patch.object(D.subprocess, 'run', deny):
        reset(after)
        D.restore_owned(before, after, modes)
        assert all(p.read_bytes() == value for p, value in before.items())
        assert hashlib.sha256(db.read_bytes()).hexdigest() == db_sha
        probes.append(dict(name='ordinary_two_file_rollback_preserves_db', confirmed=True))

        reset(after)
        relay.write_bytes(b'ALREADY_LATER_WRITER\n')
        reason = refusal(lambda: D.restore_owned(before, after, modes), 'rollback_no_later_writer')
        assert config.read_bytes() == after[config] and relay.read_bytes() == b'ALREADY_LATER_WRITER\n'
        probes.append(dict(name='preexisting_later_writer_refused_before_any_restore', confirmed=True, reason=reason))

        reset(after)
        later = b'LATER_WRITER_AFTER_CAS_CHECK\n'
        touched = []

        def interleave(path, data, mode):
            # Both files have already passed restore_owned's preflight. Another
            # writer updates the second file immediately before first replace.
            if not touched:
                relay.write_bytes(later)
            touched.append(str(path))
            return atomic(path, data, mode)

        with patch.object(D, 'atomic', interleave):
            D.restore_owned(before, after, modes)
        assert relay.read_bytes() == before[relay] != later
        probes.append(dict(name='uncooperative_writer_after_preflight_not_fenced_by_restore_primitive',
                          limitation_reproduced=True, later_writer_overwritten=True,
                          reason='primitive is hash preflight plus replace, not atomic CAS; requires writers to honor original locks'))

    reset(before)
    # A real local interpreter executes only the exact atomic primitive, then
    # exits91 at the first-file boundary. Never run deploy main or systemctl.
    child = """import os,sys,types
from pathlib import Path
data=Path(sys.argv[1]).read_bytes()
module=types.ModuleType('scratch_atomic')
module.__file__=sys.argv[1]
exec(compile(data,sys.argv[1],'exec'),module.__dict__)
module.atomic(Path(sys.argv[2]),b'NEW_RELAY\\n',0o644)
os._exit(91)
"""
    proc = subprocess.run([sys.executable, '-B', '-c', child, str(SOURCE), str(relay)],
                          capture_output=True, text=True, timeout=10)
    assert proc.returncode == 91, (proc.returncode, proc.stderr)
    assert relay.read_bytes() == after[relay] and config.read_bytes() == before[config]
    reason = refusal(lambda: D.require(all(D.raw(p) == v for p, v in before.items()), 'original_two_file_CAS'),
                     'original_two_file_CAS')
    probes.append(dict(name='actual_atomic_crash_first_file_half_commit_no_rerun_admission',
                      defect_reproduced=True, real_child_exit=91, reason=reason,
                      recovered_by_current_entry=False))
    assert hashlib.sha256(db.read_bytes()).hexdigest() == db_sha

    tree = ast.parse(DATA)
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
    stop_index = next(i for i, n in enumerate(main.body) if isinstance(n, ast.Expr)
                      and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name)
                      and n.value.func.id == 'command' and any(isinstance(a, ast.Constant)
                      and a.value == 'stop' for a in n.value.args))
    tail = ast.FunctionDef(name='unchanged_stop_cleanup_tail', args=main.args,
                          body=main.body[stop_index:], decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[tail], type_ignores=[]))
    calls = []

    def failing_stop(*args):
        calls.append(args)
        raise OSError('simulated systemctl stop outcome unknown')

    ns = dict(command=failing_stop, DAEMON=D.DAEMON)
    exec(compile(module, '<unchanged-stop-cleanup-AST>', 'exec'), ns)
    try:
        ns['unchanged_stop_cleanup_tail']()
    except OSError:
        pass
    else:
        raise AssertionError('expected stop failure')
    assert calls == [('systemctl', 'stop', D.DAEMON)]
    probes.append(dict(name='stop_failure_occurs_before_cleanup_try', defect_reproduced=True,
                      commands=calls, start_or_active_check_after_failure=False))

    outer_try = main.body[stop_index + 2]
    assert isinstance(outer_try, ast.Try)
    lock_with = next(n for n in outer_try.body if isinstance(n, ast.With))
    inner_try = next(n for n in lock_with.body if isinstance(n, ast.Try))
    rollback = next(n for n in ast.walk(inner_try.handlers[0]) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name) and n.func.id == 'restore_owned')
    probes.append(dict(name='latest_rollback_handler_inside_original_lock_exitstack', confirmed=True,
                      restore_line=rollback.lineno))

    for relative in ('14_ledgers', '09_configs/research_settlement_receiver_state', '04_reports/frozen'):
        (root / relative).mkdir(parents=True, exist_ok=True)
    observer_lock = root / 'observer.lock'
    lock_paths = [observer_lock, root / '14_ledgers/.research_development_supply.lock',
                  root / '14_ledgers/.research_program_admission.lock',
                  root / '09_configs/research_settlement_receiver_state/.lock']

    def lock_observations():
        held = []
        for path in lock_paths:
            with path.open('a') as stream:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    held.append(True)
                else:
                    held.append(False)
                    fcntl.flock(stream, fcntl.LOCK_UN)
        return held

    def failure_case(stop_failure=False, start_failure=False):
        reset(before)
        calls = []
        restore_calls = []
        ctx = dict(revision=dict(manifest={'offline': 'NOT_ACCEPTANCE'}))
        sig, event = 'OFFLINE_BOUNDARY_STUB_NOT_SIGNATURE', b'{"event_id":"offline"}'

        def command(*args):
            calls.append(dict(argv=args, config=config.read_bytes().decode(), relay=relay.read_bytes().decode()))
            if args[1] == 'stop' and len([c for c in calls if c['argv'][1] == 'stop']) == 2 and stop_failure:
                raise OSError('stop-during-rollback-failed')
            if args[1] == 'start' and len([c for c in calls if c['argv'][1] == 'start']) == 1 and start_failure:
                raise OSError('new-service-start-failed')

        def restore(*args):
            restore_calls.append(lock_observations())
            return D.restore_owned(*args)

        def receiving_authority(*args):
            if not start_failure:
                raise ValueError('injected-installed-identity-failure')

        # Execute only the unchanged stop/lock/CAS/error-cleanup tail in scratch.
        # Signature/source gates are external and are NOT qualified by this test.
        ns = dict(command=command, DAEMON=D.DAEMON, ROOT=root, ExitStack=ExitStack, fcntl=fcntl,
            Path=lambda p: observer_lock if str(p) == '/run/lock/quant-fabric-research-observer.lock' else Path(p),
            guard=types.SimpleNamespace(validate=lambda *a: ctx, actor=lambda *a: (sig, event), quiet=lambda *a: None),
            config=dict(operating_resource_revision={'offline': 'NOT_AUTHORITY'}), signature=sig, event=event,
            require=D.require, raw=D.raw, before=before, after=after, modes=modes, started=False,
            relay_path=relay, config_path=config, atomic=D.atomic, restore_owned=restore,
            load=lambda *a: types.SimpleNamespace(receiving_authority=receiving_authority))
        exec(compile(module, '<unchanged-stop-lock-CAS-tail>', 'exec'), ns)
        try:
            ns['unchanged_stop_cleanup_tail']()
        except (OSError, ValueError) as exc:
            error = type(exc).__name__ + ':' + str(exc)
        else:
            raise AssertionError('failure injection did not fire')
        return dict(error=error, commands=calls, restore_lock_observations=restore_calls,
                    final_config=config.read_bytes().decode(), final_relay=relay.read_bytes().decode())

    normal_failure = failure_case()
    assert normal_failure['restore_lock_observations'] == [[True] * 4]
    assert config.read_bytes() == before[config] and relay.read_bytes() == before[relay]
    probes.append(dict(name='latest_identity_failure_restores_with_all_four_locks_held', confirmed=True,
                      detail=normal_failure))
    start_failure = failure_case(start_failure=True)
    assert start_failure['restore_lock_observations'] == [[True] * 4]
    assert config.read_bytes() == before[config] and relay.read_bytes() == before[relay]
    probes.append(dict(name='latest_new_service_start_failure_restores_old_bytes', confirmed=True, detail=start_failure))
    rollback_stop_failure = failure_case(stop_failure=True)
    assert not rollback_stop_failure['restore_lock_observations']
    assert config.read_bytes() == after[config] and relay.read_bytes() == after[relay]
    assert rollback_stop_failure['commands'][-2]['argv'][1] == 'start'
    probes.append(dict(name='rollback_stop_failure_skips_restore_then_finally_restarts_rejected_candidate',
                      defect_reproduced=True, detail=rollback_stop_failure))

evidence = dict(status='PARTIAL_INDEPENDENT_TECHNICAL_REVIEW_NOT_ACCEPTANCE',
    source=dict(path=str(SOURCE), sha256=hashlib.sha256(DATA).hexdigest()),
    input_drift=SOURCE.read_bytes() != DATA, probes=probes,
    line_proof=DATA.decode().splitlines()[106:158],
    limits='Actual atomic/restore primitives and unchanged stop/lock/CAS/error-tail AST only; external authority stubs are not acceptance. No deploy main, real daemon, SSH or signer execution.')
(HERE / 'deployment-evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
print(json.dumps(evidence, indent=2))
