"""Actual original Kernel/ingestion body on owned tempFS, no Root authority.

Normalization/admission/capacity are explicit fixtures here. This slice proves
the original commit/interruption/dedup protocol, not production eligibility.
"""
import ast
import builtins
import hashlib
import importlib.util
import json
import sqlite3
import sys
import symtable
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

D = Path(__file__).resolve().parent
U = D.parent/'combined-k-published-recovery-Source-preparation-r2/prepared-RUN101/11_packages/research_supply/run-source-51788370f91bd93a8aa464787e331574fe01937cf34bd19588adc999b933906d/runtime'
spec = importlib.util.spec_from_file_location('owned_temp_original_kernel', U/'v8_canonical_kernel.py')
kernel = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = kernel
spec.loader.exec_module(kernel)
tree = ast.parse((U/'safe_task_ingestion.py').read_bytes())
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_ingest_tasks_locked')


class OriginalKernelIngestion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); kernel.initialize(self.root)
        self.tasks = self.root/'14_ledgers/tasks.jsonl'
        self.calls = 0; self.fail_after_commit = False; self.allowed = True
        def rows():
            return [json.loads(s) for s in self.tasks.read_text().splitlines()] if self.tasks.exists() else []
        def submit(*args, **kwargs):
            self.calls += 1
            result = kernel.submit_command(*args, **kwargs)
            if self.fail_after_commit: raise OSError('explicit local AFTER canonical commit interruption')
            return result
        def append(path, value):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a') as f: f.write(json.dumps(value)+'\n')
        self.rows = rows
        self.ns = {'json': json, 'datetime': datetime, 'timezone': timezone, 'ROOT': self.root, 'TASKS': self.tasks,
            'MANIFEST': self.root/'14_ledgers/ingestion-test-audit.jsonl',
            'EVID': self.root/'03_evidence/local-test-only',
            'latest_status_by_id': lambda: {r['task_id']: r.get('status') for r in rows()},
            'normalize_task': lambda raw, *args: dict(raw),
            'sha_obj': lambda v: hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest(),
            'v8_submit_command': submit,
            'post_write_confirm': lambda ids: [{'task_id': tid, 'ok': any(r['task_id'] == tid for r in rows())} for tid in ids],
            'append_jsonl': append, 'now': lambda: datetime.now(timezone.utc).isoformat()}
        table = symtable.symtable(ast.unparse(ast.Module(body=[fn], type_ignores=[])), '<actual original ingestion>', 'exec')
        needed = set()
        def walk(t):
            needed.update(s.get_name() for s in t.get_symbols() if s.is_referenced() and s.is_global())
            for child in t.get_children(): walk(child)
        walk(table)
        self.assertEqual(needed-set(self.ns)-set(dir(builtins)), set())
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(U/'safe_task_ingestion.py'), 'exec'), self.ns)
        cap = types.ModuleType('capacity_guard')
        cap.current_policy = lambda *a, **k: {'admission_allowed': self.allowed, 'blockers': []}
        p = patch.dict(sys.modules, {'capacity_guard': cap}); p.start(); self.addCleanup(p.stop)
        self.task = {'task_id': 'local-owned-kernel-test-only', 'status': 'pending', 'priority': 96,
                     'target_node': 'local-01', 'params': {'research_only': True}}

    def invoke(self):
        return self.ns['_ingest_tasks_locked']([self.task], source='observer_candidate_bridge_v2',
            protect_hot=True, payload_label='observer_candidate_bridge_in_process',
            capacity_budget={'requested_bytes': 132*1024**2, 'requested_inodes': 256})

    def count(self):
        with sqlite3.connect(self.root/'14_ledgers/v8_canonical_core.sqlite3') as db:
            return db.execute('SELECT COUNT(*) FROM commits').fetchone()[0]

    def test_actual_commit_then_repeat_one_canonical_task(self):
        first = self.invoke(); size = self.tasks.stat().st_size
        second = self.invoke()
        self.assertEqual(self.calls, 1); self.assertEqual(self.count(), 1)
        self.assertEqual(len(self.rows()), 1); self.assertEqual(self.tasks.stat().st_size, size)
        self.assertEqual(first['manifest']['ingested'][0]['task_id'], self.task['task_id'])
        self.assertEqual(second['manifest']['skipped'][0]['reason'], 'task_id_seen')

    def test_actual_after_commit_interruption_is_not_replayed(self):
        self.fail_after_commit = True
        with self.assertRaises(OSError): self.invoke()
        self.assertEqual(self.count(), 1); self.assertEqual(len(self.rows()), 1)
        size = self.tasks.stat().st_size
        self.fail_after_commit = False
        resumed = self.invoke()
        self.assertEqual(self.calls, 1); self.assertEqual(self.count(), 1)
        self.assertEqual(self.tasks.stat().st_size, size)
        self.assertEqual(resumed['manifest']['skipped'][0]['reason'], 'task_id_seen')

    def test_original_capacity_block_prevents_kernel_commit(self):
        self.allowed = False
        result = self.invoke()
        self.assertEqual(self.calls, 0); self.assertEqual(self.count(), 0)
        self.assertEqual(result['manifest']['ingested'], [])
        self.assertEqual(result['manifest']['errors'][0]['error'], 'capacity_admission_blocked')


if __name__ == '__main__': unittest.main(verbosity=2)
