"""Independent affected-only probes. No builder test imports or Hub operations."""
import ast
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

OWN = Path(__file__).resolve().parent
SNAP = OWN / 'snapshot'
spec = importlib.util.spec_from_file_location('independent_v3', SNAP / 'enable_v7.py')
e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)
POLICY = (SNAP / 'native-source/task_lifecycle_closure_audit.py').read_bytes()
ROWS = []


class Fixture:
    def __init__(self, name):
        self.root = OWN / 'cases' / name
        for directory in ('09_configs', '10_scripts', '14_ledgers', str(Path(e.OLD_PATH).parent), str(Path(e.NEW_PATH).parent)):
            (self.root / directory).mkdir(parents=True, exist_ok=False)
        self.old = b'{"independent_synthetic_old_program":true}\n'
        self.old_sha = e.sha(self.old)
        (self.root / e.OLD_PATH).write_bytes(self.old)
        self.original = e.encoded({'schema_version': 'governed_research_program_registry_v1',
            'preserved': 'sentinel', 'programs': [{'enabled': True, 'path': e.OLD_PATH, 'sha256': self.old_sha}]})
        (self.root / e.REGISTRY).write_bytes(self.original)
        self.program = {'program_id': e.NEW, 'budget': {'max_executions': 1},
            'trials': [{'trial_id': 'baseline', 'research_identity': {'fixture': True}}]}
        (self.root / e.NEW_PATH).write_bytes(e.encoded(self.program))
        (self.root / e.POLICY).write_bytes(POLICY)
        self.new_sha = e.sha(e.encoded(self.program))
        self.db = self.root / e.DB
        self.seq = 0
        connection = sqlite3.connect(self.db)
        connection.execute('CREATE TABLE outbox(commit_seq INTEGER, ordinal INTEGER, ledger_path TEXT, payload_json TEXT)')
        connection.commit()
        connection.close()
        for i, tid in enumerate(sorted(e.ORIGINALS)):
            self.add(tid, 'failed', 'claim-' + str(i), e.OLD)
        self.expected = {'version': '1.1.23.108', 'source_hash': '850948d90b455c4265bc182b7e5dc257e514f8f4a6a858f25ec68474c1eb1c44',
            'package_hash': '13932980864954c1ed680ca9daf8d69e4f83b5aabc72b87e824090dc2965a3fc',
            'manifest_identity_hash': 'cb4b2586fc28ee6952c0ec6a0de27f872179f5537665038ef0dbd7e22468f861'}
        self.task = {'task_id': 'independent-new-v7', 'task_type': 'freqtrade_min_backtest',
            'require_worker_version': 'V1.1.23.108', 'required_capabilities': [e.CAP],
            'params': {'research_program_id': e.NEW, 'research_semantic_sha256': 'new-synthetic-semantic',
                'require_native_execution_contract_v1': True, 'require_cashflow_worker_identity': self.expected}}
        self.identity = {'worker_version': 'V1.1.23.108', 'runtime_instance_id': 'fixture-generation',
            'runtime_source_hash': self.expected['source_hash'], 'package_hash': self.expected['package_hash'],
            'manifest_identity_hash': self.expected['manifest_identity_hash']}
        self.gate = {'dispatch_eligible': True, 'decision': 'ALLOW', 'blockers': [],
            'canonical_runtime_age_seconds': 1, 'canonical_identity': self.identity}
        self.second_gate = None
        self.gate_calls = 0
        self.fail_validation = False
        self.foreign_validation = False
        self.foreign = e.encoded({'foreign_writer': 'preserve-me'})
        def validate(task, root):
            raw = (root / e.REGISTRY).read_bytes()
            if raw == self.original:
                raise ValueError('program_admission_identity')
            if self.foreign_validation:
                (root / e.REGISTRY).write_bytes(self.foreign)
                raise ValueError('injected_foreign_after_enable')
            if self.fail_validation:
                raise ValueError('injected_primary_validation')
        def gate(task, root):
            self.gate_calls += 1
            if self.gate_calls == 2 and self.second_gate:
                self.second_gate()
            return copy.deepcopy(self.gate)
        self.api = SimpleNamespace(check_modules=lambda: None, policy_sha256=e.sha(POLICY),
            validate_program=lambda p: p, digest=lambda value: 'new-synthetic-semantic',
            build_task=lambda *args: copy.deepcopy(self.task),
            classify=lambda kind, params: 'RESEARCH_EXECUTION' if kind == 'freqtrade_min_backtest' else 'RECOVERY_SAFE',
            now=lambda: datetime.now(timezone.utc), worker_gate=gate,
            preview=lambda *args: None, validate_registered_task=validate)

    def add(self, tid, status, claim=None, program='unrelated', expiry=None):
        self.seq += 1
        row = {'task_id': tid, 'task_type': 'freqtrade_min_backtest', 'status': status,
            'claim_id': claim, 'lease_expires_at': expiry,
            'params': {'research_program_id': program, 'research_semantic_sha256': 'historical-fixture'}}
        connection = sqlite3.connect(self.db, timeout=0.05)
        try:
            connection.execute('INSERT INTO outbox VALUES(?,0,?,?)', (self.seq,
                str(self.root / '14_ledgers/tasks.jsonl'), json.dumps(row)))
            connection.commit()
        finally:
            connection.close()

    def outcome(self, operation):
        try:
            result, error = operation(), None
        except e.ActivationFailure as exc:
            result, error = exc.result, type(exc).__name__
        except Exception as exc:
            result, error = {'message': str(exc)}, type(exc).__name__
        raw = (self.root / e.REGISTRY).read_bytes()
        state = 'PREIMAGE' if raw == self.original else 'FOREIGN' if raw == self.foreign else 'CANDIDATE'
        records = {}
        for name in ('preview.json', 'intent.json', 'receipt.json', 'recovery-intent.json', 'failure.json'):
            path = self.root / 'report' / name
            if path.exists():
                value = json.loads(path.read_bytes())
                records[name] = {'status': value['status'], 'mutation_outcome': value.get('mutation_outcome')}
        return {'result': result, 'error': error, 'actual_registry_state': state, 'records': records}

    def run(self, enable=True, event=None):
        return self.outcome(lambda: e.run(self.root, e.sha(self.original), self.new_sha, self.api,
            self.root / 'report', self.root / 'observer.lock', enable=enable, old_sha=self.old_sha, io=e.FileIO(event)))


def record(name, callback):
    try:
        met, detail = callback()
        row = {'name': name, 'met': bool(met), 'detail': detail}
    except Exception as exc:
        row = {'name': name, 'met': False, 'harness_or_unexpected_error': type(exc).__name__ + ':' + str(exc)}
    ROWS.append(row)
    print(json.dumps({'name': name, 'met': row['met'], 'error': row.get('harness_or_unexpected_error')}))


def receipt_case(kind):
    f = Fixture(kind)
    if kind.startswith('rollback') or kind == 'all_evidence_failed':
        f.fail_validation = True
    labels = {
        'final_receipt_before': {'receipt_final:before_write'},
        'final_receipt_after': {'receipt_final:after_replace'},
        'rollback_before': {'registry_rollback:before_write'},
        'rollback_after': {'registry_rollback:after_replace'},
        'all_evidence_failed': {'registry_rollback:before_write', 'failure_evidence:before_write', 'receipt_failure:before_write'},
    }[kind]
    def event(label):
        if label in labels:
            raise OSError('injected_' + label.replace(':', '_'))
    out = f.run(event=event)
    result = out['result']
    met = out['error'] == 'ActivationFailure' and out['records']['intent.json']['mutation_outcome'] == 'UNRESOLVED'
    if kind.startswith('final_receipt'):
        met &= out['actual_registry_state'] == 'PREIMAGE' and result['status'] == 'ROLLED_BACK'
    else:
        met &= result['primary_error']['code'] == 'injected_primary_validation' and bool(result.get('recovery_error'))
        met &= result['mutation_outcome'] == 'UNRESOLVED'
        met &= out['actual_registry_state'] == ('PREIMAGE' if kind == 'rollback_after' else 'CANDIDATE')
    met &= out['records']['receipt.json']['status'] != 'PREVIEW_PASS_NOT_ENABLED'
    if kind == 'all_evidence_failed':
        met &= len(result['evidence_write_errors']) == 2 and out['records']['receipt.json']['mutation_outcome'] == 'UNRESOLVED'
    return met, out

for kind in ('final_receipt_before', 'final_receipt_after', 'rollback_before', 'rollback_after', 'all_evidence_failed'):
    record(kind, lambda k=kind: receipt_case(k))


def policy_case(kind):
    f = Fixture('policy_' + kind)
    f.add('root-ascent-expired', 'stale_claim', 'extra', expiry='2000-01-01T00:00:00Z')
    if kind == 'second_claim':
        f.add(sorted(e.ORIGINALS)[0], 'stale_claim', 'second', e.OLD, '2000-01-01T00:00:00Z')
    if kind == 'future':
        f.add('root-ascent-expired', 'stale_claim', 'extra', expiry='2099-01-01T00:00:00Z')
    if kind == 'pending':
        f.add('root-ascent-expired', 'pending', 'new')
    out = f.run(False)
    if kind == 'second_claim':
        met = out['error'] is None and out['result']['canonical_recount']['consumed_attempts'] == 5
    else:
        met = out['error'] == 'ValueError' and ('expiry_unproven' if kind == 'future' else 'competing_economic_attempt') in out['result']['message']
    return met and out['actual_registry_state'] == 'PREIMAGE', out

for kind in ('second_claim', 'future', 'pending'):
    record('policy_' + kind, lambda k=kind: policy_case(k))


def race_case(kind):
    f = Fixture(kind)
    diagnostics = {}
    def write():
        try:
            f.add('competing-task', 'pending')
            diagnostics['writer'] = 'unexpectedly_committed'
        except sqlite3.OperationalError as exc:
            diagnostics['writer'] = str(exc)
    if kind == 'sqlite_fence':
        f.second_gate = write
    else:
        f.second_gate = lambda: (f.root / e.POLICY).write_bytes(POLICY + b'\n# changed\n')
    out = f.run()
    if kind == 'sqlite_fence':
        met = diagnostics.get('writer') == 'database is locked' and out['result']['status'] == 'ENABLED_NO_ENQUEUE'
    else:
        met = out['actual_registry_state'] == 'PREIMAGE' and out['error'] == 'ValueError' and out['result']['message'] == 'CAS:task_lifecycle_closure_audit.py'
    return met, dict(out, diagnostics=diagnostics)

for kind in ('sqlite_fence', 'policy_second_worker_check'):
    record(kind, lambda k=kind: race_case(k))


def foreign_case():
    f = Fixture('foreign_registry')
    f.foreign_validation = True
    out = f.run()
    return out['actual_registry_state'] == 'FOREIGN' and out['result']['status'] == 'FOREIGN_WRITE_PRESERVED', out
record('foreign_registry_preserved', foreign_case)


def restore_case(failing=False):
    f = Fixture('restore_receipt_fail' if failing else 'restore_control')
    enabled = f.run()
    intent = f.root / 'report/intent.json'
    def event(label):
        if failing and label == 'receipt_final:before_write':
            raise OSError('injected_restore_receipt')
    out = f.outcome(lambda: e.restore(f.root, intent, e.sha(intent.read_bytes()), e.sha(f.original),
        f.api, f.root / 'observer.lock', io=e.FileIO(event)))
    expected = 'RESTORED_WITH_RECEIPT_ERROR' if failing else 'RESTORED'
    return enabled['result']['status'] == 'ENABLED_NO_ENQUEUE' and out['actual_registry_state'] == 'PREIMAGE' and out['result']['status'] == expected, out
record('exact_restore_control', restore_case)
record('restore_receipt_failure_never_reenables', lambda: restore_case(True))


def combined_gates():
    f = Fixture('combined_gates')
    node = {}
    ns = {'latest_node_record': lambda node_id: node,
        'normalize_worker_version': lambda text: str(text).strip().lstrip('Vv')}
    for name in ('parse_worker_version', 'task_worker_version_state', 'task_capability_state', 'worker_at_target_package'):
        exec(compile((SNAP / 'claim-source' / (name + '.py')).read_text(), name, 'exec'), ns)
    rows = []
    for version, package, caps, expected in [
        ('1.1.23.106', 'old-package', [], False),
        ('1.1.23.106', f.expected['package_hash'], [e.CAP], False),
        ('1.1.23.108', 'old-package', [e.CAP], False),
        ('1.1.23.108', f.expected['package_hash'], [], False),
        ('1.1.23.108', f.expected['package_hash'], [e.CAP], True),
    ]:
        node.update(worker_version=version, package_hash=package, capabilities=caps,
                    supported_task_types=['freqtrade_min_backtest'])
        task = copy.deepcopy(f.task)
        task['require_worker_version'] = '1.1.23.108'
        version_ok = ns['task_worker_version_state'](task, 'local-01')[0]
        cap_ok = ns['task_capability_state'](task, 'local-01')[0]
        package_ok = ns['worker_at_target_package']('local-01', '1.1.23.108', f.expected['package_hash'])[0]
        rows.append({'version': version, 'version_ok': version_ok, 'cap_ok': cap_ok,
            'package_ok': package_ok, 'combined': version_ok and cap_ok and package_ok, 'expected': expected})
    f.identity['worker_version'] = 'V1.1.23.106'
    strict = f.run(False)
    return all(row['combined'] == row['expected'] for row in rows) and strict['result']['message'] == 'worker_version_or_generation', {
        'matrix': rows, 'strict_helper_106': strict,
        'limits': 'Component conjunction only; desired identity is explicitly 108. No authenticated receiver execution. Normalizer supplied for already normalized inputs.'}
record('combined_108_package_capability_not_truncated_version_alone', combined_gates)


def process_scope():
    raw = (SNAP / 'enable_v7.py').read_text()
    names = {node.id for node in ast.walk(ast.parse(raw)) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
    try:
        e.NativeAPI(OWN, {}, e.sha(POLICY))
        refusal = None
    except ValueError as exc:
        refusal = str(exc)
    method = next(node for cls in ast.parse(raw).body if isinstance(cls, ast.ClassDef) and cls.name == 'NativeAPI'
        for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'preview')
    namespace = dict(vars(e), __name__='__main__')
    exec(compile(ast.Module(body=[method], type_ignores=[]), 'unchanged_NativeAPI_preview', 'exec'), namespace)
    original = lambda path: {'old': True}
    controller = SimpleNamespace(load=original)
    def fail(task):
        raise ValueError('injected_preemit')
    instance = SimpleNamespace(controller=controller, preview_active=False,
        modules={'hypothesis_execution_gate.py': SimpleNamespace(annotate_task=fail)})
    try:
        namespace['preview'](instance, {}, OWN, {'candidate': True})
    except ValueError as exc:
        assert str(exc) == 'injected_preemit'
    met = 'TERMINAL' not in names and 'unittest.mock' not in raw and refusal == 'native_adapter_cli_only'
    met &= controller.load is original and instance.preview_active is False
    return met, {'no_global_TERMINAL_assignment': 'TERMINAL' not in names,
        'embedding_refused': refusal, 'load_restored_on_exception': controller.load is original,
        'scope': 'Unchanged AST-extracted preview method with synthetic controller; no full NativeAPI construction or Hub import.'}
record('no_global_terminal_and_preview_exception_cleanup', process_scope)

report = {'cases': ROWS, 'total': len(ROWS), 'met': sum(row['met'] for row in ROWS),
    'Hub_access': False, 'production_writes': False, 'economic_access': False,
    'builder_tests_imported': False, 'native_policy_source_sha256': e.sha(POLICY)}
with (OWN / 'RESULTS.json').open('x') as handle:
    json.dump(report, handle, indent=2)
print(json.dumps({k: v for k, v in report.items() if k != 'cases'}))
