"""Narrow r2 entry/preflight checks. Never run native, freeze or deploy helpers."""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parent
R18 = BASE.parent / 'rollout-r18/resource_runtime.py'
PIN = 'a59dc83a647163c8c6fbe98b9e1a5f8329476d8246765dcd46a5c4a5e49644ea'
NAMES = ['freeze_receiver34.py', 'freeze_receiver34_r2.py', 'qualify_receiver34.py',
         'qualify_receiver34_r2.py', 'deploy_receiver34.py', 'deploy_receiver34_r2.py',
         'bounded_receiver_resource34.py', 'bounded_receiver_resource34_r2.py',
         'receiver-freeze/manifest.json']
DATA = {name: (BASE / name).read_bytes() for name in NAMES}
RDATA = R18.read_bytes()
sha = lambda data: hashlib.sha256(data).hexdigest()
assert sha(RDATA) == PIN
assert sha(DATA['receiver-freeze/manifest.json']) == 'b7aca86b7b412714a307948738dce101e41efc02a19b987aa45d2d3fd6950b6f'
legacy_review_rows = [row for row in json.loads(DATA['receiver-freeze/manifest.json'])['files']
                      if '/independent-receiver-review-r38/' in row['path']]
legacy_review_bytes = {row['path']: (HERE / Path(row['path']).name).read_bytes()
                       for row in legacy_review_rows}
assert all(sha(legacy_review_bytes[row['path']]) == row['sha256'] for row in legacy_review_rows)


def module(path, data):
    value = types.ModuleType('r38_entry_boundary')
    value.__file__ = str(path)
    exec(compile(data, str(path), 'exec'), value.__dict__)
    return value


def error(fn):
    try:
        fn()
    except Exception as exc:
        return type(exc).__name__ + ':' + str(exc)
    raise AssertionError('expected refusal')


def functions(data):
    return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(data).body
            if isinstance(n, ast.FunctionDef)}


assert DATA['deploy_receiver34_r2.py'].decode().replace("OUT = HERE / 'receiver-freeze-r2'",
    "OUT = HERE / 'receiver-freeze'") == DATA['deploy_receiver34.py'].decode()
assert functions(DATA['deploy_receiver34_r2.py']) == functions(DATA['deploy_receiver34.py'])
reverse_freeze = DATA['freeze_receiver34_r2.py'].decode()
for new, old in (
    ("OUT = HERE / 'receiver-freeze-r2'", "OUT = HERE / 'receiver-freeze'"),
    ('resource-revisions/receiver-source-r34-r2/revision.json', 'resource-revisions/receiver-source-r34/revision.json'),
    ("ref(HERE / 'bounded_receiver_resource34_r2.py')", "ref(HERE / 'bounded_receiver_resource34.py')"),
    ("ref(HERE / 'freeze_receiver34_r2.py')", "ref(HERE / 'freeze_receiver34.py')"),
    ("ref(HERE / 'qualify_receiver34_r2.py'), ref(HERE / 'deploy_receiver34_r2.py'),\n        ref(HERE.parent / 'rollout-r18/resource_runtime.py'),",
     "ref(HERE / 'qualify_receiver34.py'), ref(HERE / 'deploy_receiver34.py'),"),
    ("        'independent-receiver-review-r38/FINAL_ENTRY_PATH_R2.md',\n", ''),
    ("manifest_id='g1g2-ascent-20260926-receiver-source-r34-r2'", "manifest_id='g1g2-ascent-20260926-receiver-source-r34'")):
    assert reverse_freeze.count(new) == 1
    reverse_freeze = reverse_freeze.replace(new, old)
assert reverse_freeze == DATA['freeze_receiver34.py'].decode()
new_scope = 'resource-revisions/receiver-source-r34-r2/revision.json'
old_scope = 'resource-revisions/receiver-source-r34/revision.json'
assert DATA['bounded_receiver_resource34_r2.py'].decode().count(new_scope) == 1
assert DATA['bounded_receiver_resource34_r2.py'].decode().replace(new_scope, old_scope) == DATA['bounded_receiver_resource34.py'].decode()
trees = {name: ast.parse(data) for name, data in DATA.items() if name.endswith('.py')}
producer = trees['freeze_receiver34_r2.py']
prepare = next(n for n in producer.body if isinstance(n, ast.FunctionDef) and n.name == 'prepare')
runtime = next(n.value for n in prepare.body if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == 'runtime_inputs' for t in n.targets))
runtime_paths = eval(compile(ast.Expression(runtime), '<actual-runtime-reference-expression>', 'eval'),
                     dict(ref=lambda p: dict(path=str(p)), refs={}, HERE=BASE,
                          OUT=BASE / 'receiver-freeze-r2'))
producer_pinned = str(BASE / 'freeze_receiver34_r2.py') in {r['path'] for r in runtime_paths}
assert producer_pinned
qual_main = next(n for n in trees['qualify_receiver34_r2.py'].body
                 if isinstance(n, ast.FunctionDef) and n.name == 'main')
branch = next(n for n in qual_main.body if isinstance(n, ast.If) and isinstance(n.test, ast.Name)
              and n.test.id == 'preflight_only')
assert isinstance(branch.body[-1], ast.Return)
assert all(not isinstance(n, ast.Call) or not isinstance(n.func, ast.Subscript)
           for n in ast.walk(branch))
preflight_line = branch.lineno
write_lines = [n.lineno for n in ast.walk(qual_main) if isinstance(n, ast.Call) and (
    isinstance(n.func, ast.Attribute) and n.func.attr == 'freeze' or
    isinstance(n.func, ast.Subscript) and isinstance(n.func.slice, ast.Constant)
    and n.func.slice.value in ('native', 'protected'))]
assert write_lines and all(n > branch.end_lineno for n in write_lines)
probes = []

with tempfile.TemporaryDirectory(prefix='r2-entry-', dir=HERE) as tmp:
    root = Path(tmp)
    state = root / '09_configs/research_settlement_receiver_state'
    state.mkdir(parents=True, mode=0o700)
    guard = module(BASE / 'bounded_receiver_resource34_r2.py', DATA['bounded_receiver_resource34_r2.py'])
    guard.ROOT = root
    checked_calls = []

    def stop_before_authority(root_arg, revision):
        checked_calls.append(revision)
        raise ValueError('SCRATCH_CHECKED_BOUNDARY_NOT_LIVE_ACCEPTANCE')

    with patch.object(guard, 'checked', stop_before_authority):
        for scope in (new_scope, old_scope, 'resource-revisions/OTHER/revision.json'):
            checked_calls.clear()
            reason = error(lambda: guard.validate(root, dict(path=str(guard.STATE / scope), sha256='0' * 64)))
            assert ('SCRATCH_CHECKED_BOUNDARY' in reason and len(checked_calls) == 1) if scope == new_scope else ('revision_scope' in reason and not checked_calls)
            probes.append(dict(name='actual_r2_guard_revision_scope', path=scope, finding=None,
                               reason=reason, reached_checked=bool(checked_calls),
                               source_guard_sha256=sha(DATA['bounded_receiver_resource34_r2.py'])))
probes.append(dict(name='r2_producer_runtime_self_pin', finding=None if producer_pinned else 'P1',
                   r2_producer_pinned=producer_pinned, actual_runtime_paths=runtime_paths))


def scenario(kind):
    with tempfile.TemporaryDirectory(prefix='r2-preflight-', dir=HERE) as tmp:
        root = Path(tmp)
        target = root / '04_reports/expression-r17/successor-intake-r34'
        out = target / 'receiver-freeze-r2'
        transport = target.parent / 'rollout-r18/resource_runtime.py'
        transport.parent.mkdir(parents=True)
        transport.write_bytes(RDATA)
        state = root / '09_configs/research_settlement_receiver_state'
        resource = state / 'resource-revisions/receiver-source-r34-r2/revision.json'
        resource.parent.mkdir(parents=True)
        control = state / 'qualification/repairs/receiver-source-r34-qualification'
        intent = control / 'native-attempts/acceptor/launch-intent.json'
        out.mkdir(parents=True)
        guard_path = target / 'fixture_guard.py'
        guard_path.write_bytes(b'OFFLINE_AUTHORITY_STUB_NOT_ACCEPTANCE\n')
        encode = lambda value: (json.dumps(value, sort_keys=True) + '\n').encode()
        ref = lambda path: dict(path=str(path.relative_to(root)), sha256=sha(path.read_bytes()))
        source = {'path': '04_reports/accepted-source35-identity-only.json', 'sha256': 'OFFLINE_NOT_ACCEPTANCE'}
        revision = dict(manifest={'path': '04_reports/r2-manifest.json', 'sha256': 'OFFLINE_NOT_ACCEPTANCE'},
            purposes={'qualification': dict(control=str(control.relative_to(root)))}, source_manifest=source)
        resource.write_bytes(encode(revision))
        config = dict(operating_resource_revision=ref(resource), operating_resource_guard=ref(guard_path))
        if kind == 'wrong_resource':
            config['operating_resource_revision'] = dict(path='OLD_R1_REVISION', sha256='0' * 64)
        (out / 'receiver-config.proposed.json').write_bytes(encode(config))
        if kind == 'existing_intent':
            intent.parent.mkdir(parents=True)
            intent.write_bytes(b'PRESERVE_EXISTING_CHARGED_INTENT\n')
        if kind == 'wrong_hash':
            transport.write_bytes(b'raise AssertionError("DRIFT_MODULE_MUST_NOT_EXECUTE")\n')
        if kind == 'missing_actual_entry':
            transport.unlink()
        if kind == 'wrong_guard':
            guard_path.write_bytes(b'CHANGED_GUARD\n')
        before = {str(p): sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
        q = module(target / 'qualify_receiver34_r2.py', DATA['qualify_receiver34_r2.py'])
        q.ROOT, q.HERE, q.OUT, q.RESOURCE = root, target, out, resource
        calls = []

        def deny(*args, **kwargs):
            raise AssertionError('NO_CONTROL_WRITE_NATIVE_DEBIT_SIGNER_OR_PROCESS')

        def retained():
            calls.append('retained')
            return object(), None

        def migration(entry, actual_source):
            calls.append('retained_after_migration')
            assert actual_source == source
            if kind == 'migration_refusal':
                raise ValueError('accepted_migration_gate_refused')
            return dict(native=deny, protected=deny, R=types.SimpleNamespace(freeze=deny),
                        check_native_window=deny), None

        def validate(*args):
            calls.append('guard.validate')
            return dict(inventory=['OFFLINE_OLD_INTENT'] * 52)

        def quiet(*args):
            calls.append('guard.quiet')
            if kind == 'quiet_refusal':
                raise ValueError('existing_parallel_guard_refused')

        actual_load = q.load

        def load(path, name):
            calls.append('load:' + name)
            if path == transport:
                r = actual_load(path, name)
                assert sha(path.read_bytes()) == PIN
                r.ROOT = root
                r.retained, r.retained_after_migration = retained, migration
                r.freeze = deny
                return r
            assert path == guard_path
            return types.SimpleNamespace(validate=validate, quiet=quiet, reserve=deny, submission_window=deny)

        result = None
        stream = io.StringIO()
        with patch.object(q, 'load', load), redirect_stdout(stream):
            if kind == 'success':
                q.main(preflight_only=True)
                result = json.loads(stream.getvalue())
                assert result['paid_call'] is False and result['control_created'] is False
                assert result['historical_debits'] == 52 and not control.exists()
                assert calls[-3:] == ['retained', 'retained_after_migration', 'guard.quiet']
                failure = None
            else:
                failure = error(lambda: q.main(preflight_only=True))
        after = {str(p): sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
        assert before == after, kind
        if kind in ('wrong_hash', 'missing_actual_entry'):
            assert not calls
        if kind in ('wrong_resource', 'wrong_guard', 'existing_intent'):
            assert 'retained_after_migration' not in calls
        if kind == 'migration_refusal':
            assert 'guard.quiet' not in calls
        return dict(name=kind, calls=calls, refusal=failure, output=result,
                    all_scratch_file_bytes_unchanged=True, no_native_or_signer=True,
                    live_source_authority_tested=False)


for kind in ('success', 'wrong_hash', 'missing_actual_entry', 'wrong_resource', 'wrong_guard',
             'existing_intent', 'migration_refusal', 'quiet_refusal'):
    probes.append(scenario(kind))
evidence = dict(scope='NARROW_R2_ENTRY_PREFLIGHT_ONLY',
    inputs={str(BASE / name): sha(data) for name, data in DATA.items()} | {str(R18): sha(RDATA)},
    source_drift=[name for name, data in DATA.items() if (BASE / name).read_bytes() != data],
    original_R18_drift=R18.read_bytes() != RDATA,
    legacy_frozen_review_refs_verified=[dict(path=row['path'], sha256=row['sha256'], unchanged=
        (HERE / Path(row['path']).name).read_bytes() == legacy_review_bytes[row['path']])
        for row in legacy_review_rows],
    reviewer_script_sha256=sha(Path(__file__).read_bytes()),
    accepted_R18_pin=PIN, preflight_before_native_writes=dict(branch_line=preflight_line, native_write_lines=write_lines),
    deploy_only_OUT_delta=True, freeze_exact_reverse_declared_deltas=True,
    guard_exact_one_path_delta=True, current_P1_findings=[], probes=probes,
    limits='No r2 producer/deployer or qualification/native run. Actual unchanged R18 loads in scratch; retained/source/guard authority boundaries are explicit stubs. Actual r2 guard scope reaches a deliberately trapped checked() boundary only for r2, not full live authority validation. No SSH/model/sign/HMAC creation. All writes under R38; r1 manifest/helpers read only.')
(HERE / 'entry-path-r2-evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
print(json.dumps(evidence, indent=2))
