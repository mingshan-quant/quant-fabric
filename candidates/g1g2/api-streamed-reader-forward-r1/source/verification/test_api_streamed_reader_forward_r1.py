"""Exact API method bodies and qualified canonical import; scratch sources only."""
import ast, copy, fcntl, hashlib, importlib.util, json, re, sqlite3, sys, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True
R = Path(__file__).resolve().parents[1]
A = R / 'metadata/d-api-streamed-reader-forward-r1/assembly'
PROFILE = json.loads((A / 'profile.json').read_bytes())
D = A / PROFILE['source_directory']
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value
reader = load('forward_reader_exact', D / 'deterministic_preengine_snapshot.py')
loader = load('forward_profile_exact', D / 'research_run_profile.py')
API_RAW = (R / 'candidate/api/main.py').read_bytes()
API_TREE = ast.parse(API_RAW)
NAMES = ('deterministic_preengine_check', 'canonical_d_task_inventory')
BODIES = [copy.deepcopy(n) for n in API_TREE.body if isinstance(n, ast.FunctionDef) and n.name in NAMES]
assert len(BODIES) == 2

class Cases(unittest.TestCase):
    def fixture(self, root, large=False, pending=False):
        ledger = root / '14_ledgers'
        ledger.mkdir()
        (root / '02_tasks').mkdir()
        for n in ('task_claim.lock', 'v8_canonical_core.project.lock'):
            (ledger / n).touch()
        db = ledger / 'v8_canonical_core.sqlite3'
        conn = sqlite3.connect(db)
        conn.executescript('CREATE TABLE outbox(projected_at TEXT,ledger_path TEXT);CREATE INDEX outbox_pending_idx ON outbox(projected_at,ledger_path);')
        if pending:
            conn.execute('INSERT INTO outbox VALUES(NULL,?)', (str(ledger / 'tasks.jsonl'),))
            conn.commit()
        conn.close()
        (root / '02_tasks/tasks.jsonl').write_bytes(b'{"task_id":"a","status":"running","target_node":"local-01","task_type":"freqtrade_backtest","params":{}}\n')
        final = dict(task_id='a', status='pending', target_node='local-01', task_type='freqtrade_backtest', params={})
        with (ledger / 'tasks.jsonl').open('wb') as f:
            if large:
                row = json.dumps(dict(task_id='a', status='running', padding='x' * 130000)).encode() + b'\n'
                for _ in range(442):
                    f.write(row)
            f.write(json.dumps(final).encode() + b'\n')
        for n in ('nodes.jsonl', 'heartbeats.jsonl'):
            (ledger / n).write_bytes(b'{}\n')
        node = dict(canonical_authoritative=True, credential_scope='node_bound', runtime_instance_id='synthetic-generation',
            runtime_source_hash='b' * 64, timestamp=datetime.now(timezone.utc).isoformat())
        (ledger / 'latest_node_state.json').write_text(json.dumps({'workers':{'local-01':node}}))
        env = dict(Path=Path, fcntl=fcntl, hashlib=hashlib, json=json, time=time, re=re, sqlite3=sqlite3,
            datetime=datetime, timezone=timezone, PROJECT_ROOT=root, TASK_CLAIM_LOCK=ledger / 'task_claim.lock',
            READ_LEGACY_TASKS=True, API_LOADED_SOURCE_SHA256=hashlib.sha256(API_RAW).hexdigest())
        exec(compile(ast.fix_missing_locations(ast.Module(body=copy.deepcopy(BODIES), type_ignores=[])),
            str(R / 'candidate/api/main.py'), 'exec'), env)
        body = SimpleNamespace(node_id='local-01', worker_generation='synthetic-generation',
            runtime_source_hash='b' * 64, retained_task_ids=[], current_task='no-grant-task',
            current_claim_id='', runtime_instance_id='synthetic-generation', lease_token='', params_sha256='c'*64)
        return env, body, db

    def test_two_source_identity_forward_only(self):
        base = json.loads((R / 'metadata/RUN-multiprocessing-alias-r3/profile.json').read_bytes())
        changed = []
        for role, pins in base['profiles'].items():
            self.assertEqual(set(pins), set(PROFILE['profiles'][role]))
            changed += [n for n,p in pins.items() if PROFILE['profiles'][role][n] != p]
        self.assertEqual(sorted(changed), ['deterministic_preengine_snapshot.py','deterministic_snapshot_query.py'])
        self.assertEqual(base['dependencies'], PROFILE['dependencies'])
        self.assertEqual(base['profiles']['control']['research_deterministic_grant.py'], PROFILE['profiles']['control']['research_deterministic_grant.py'])
        loader.verify(A.resolve(), PROFILE, PROFILE['profiles']['control'], loaded=False)

    def test_real_original_loader_imports_canonical_reader(self):
        saved = sys.modules.pop('deterministic_preengine_snapshot', None)
        before = list(sys.meta_path)
        try:
            loader.install(A.resolve(), PROFILE, PROFILE['profiles']['control'])
            import deterministic_preengine_snapshot as imported
            self.assertEqual(Path(imported.__file__), D.resolve() / 'deterministic_preengine_snapshot.py')
            self.assertEqual(imported._QF_VERIFIED_SOURCE_SHA, PROFILE['profiles']['control']['deterministic_preengine_snapshot.py'])
            self.assertEqual(imported._HELPER_PINS['deterministic_snapshot_query.py'], PROFILE['profiles']['control']['deterministic_snapshot_query.py'])
        finally:
            sys.meta_path[:] = before
            sys.modules.pop('deterministic_preengine_snapshot', None)
            if saved is not None:
                sys.modules['deterministic_preengine_snapshot'] = saved

    def test_exact_API_inventory_reads_57mib_and_preserves_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            env, body, db = self.fixture(root, large=True)
            self.assertGreater((root / '14_ledgers/tasks.jsonl').stat().st_size, 57428236)
            before = db.read_bytes()
            with patch.dict(sys.modules, {'deterministic_preengine_snapshot':reader}):
                result = env['canonical_d_task_inventory'](body)
            self.assertTrue(result['complete'])
            self.assertEqual(len(result['rows']), 1)
            self.assertEqual(result['rows'][0]['status'], 'pending')
            self.assertIsNone(result['rows'][0]['D_storage_request'])
            self.assertEqual(result['unknown_storage_bound_task_ids'], ['a'])
            self.assertFalse(result['all_storage_bounds_known'])
            self.assertFalse(result['full_external_pending_coverage'])
            self.assertFalse(result['execution_eligible'])
            self.assertEqual(db.read_bytes(), before)

    def test_exact_preengine_reaches_claim_fence_after_real_reader(self):
        # Inert grant import exports only names needed before the original claim
        # fence. No real grant, signing, Registry or claim_guard is invoked.
        grant = ModuleType('research_deterministic_grant')
        calls = []
        for name in ('claim_guard', 'digest', 'obj', 'validate_policy'):
            setattr(grant, name, lambda *a, **k: calls.append('FORBIDDEN'))
        with tempfile.TemporaryDirectory() as d:
            env, body, _ = self.fixture(Path(d), large=True)
            with patch.dict(sys.modules, {'deterministic_preengine_snapshot':reader, 'research_deterministic_grant':grant}):
                result = env['deterministic_preengine_check'](body)
            self.assertEqual(result, {'allowed':False,'reason':'original_claim_or_input_fence'})
            self.assertEqual(calls, [])

    def test_unprojected_SQL_still_unknown_in_real_API(self):
        with tempfile.TemporaryDirectory() as d:
            env, body, _ = self.fixture(Path(d), pending=True)
            with patch.dict(sys.modules, {'deterministic_preengine_snapshot':reader}):
                result = env['canonical_d_task_inventory'](body)
            self.assertFalse(result['complete'])
            self.assertIsNone(result['rows'])

    def test_truncated_ledger_still_unknown_in_real_API(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            env, body, _ = self.fixture(root)
            with (root / '14_ledgers/tasks.jsonl').open('ab') as f:
                f.write(b'{"task_id":"partial"}')
            with patch.dict(sys.modules, {'deterministic_preengine_snapshot':reader}):
                result = env['canonical_d_task_inventory'](body)
            self.assertFalse(result['complete'])
            self.assertIsNone(result['rows'])

    def test_wrong_runtime_generation_still_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            env, body, _ = self.fixture(Path(d))
            body.worker_generation = 'different-generation'
            with patch.dict(sys.modules, {'deterministic_preengine_snapshot':reader}):
                result = env['canonical_d_task_inventory'](body)
            self.assertFalse(result['complete'])
            self.assertFalse(result['execution_eligible'])

    def test_old_primary_pins_reject_new_profile(self):
        old = json.loads((R / 'metadata/RUN-multiprocessing-alias-r3/profile.json').read_bytes())
        with self.assertRaisesRegex(ValueError, 'primary_binding'):
            loader.contract(PROFILE, old['profiles']['control'])

if __name__ == '__main__':
    unittest.main()
