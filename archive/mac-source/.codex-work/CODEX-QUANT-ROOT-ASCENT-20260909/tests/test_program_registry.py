import ast
import json
import os
import tempfile
import unittest
from typing import Any
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
TREE = ast.parse((BASE / 'candidate/hypothesis_execution_gate.py').read_text())


class RegistryTests(unittest.TestCase):
    def test_current_registry_content_identity_not_mtime_only(self):
        function = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'load_or_refresh')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            candidates = root / 'candidates'
            candidates.mkdir()
            source, worker = root / 'structured_backtest_results.jsonl', root / 'worker.py'
            source.write_text('')
            worker.write_text('source')
            ar, lr = root / 'artifacts.json', root / 'lineages.json'
            ar.write_text(json.dumps({'governed_program_identity': 'v1'}))
            lr.write_text('{}')
            for p in (ar, lr):
                os.utime(p, (2_000_000_000, 2_000_000_000))
            refreshed = []
            ns = {'json': json, 'Any': Any, 'LEDGERS': root, 'CANDIDATE_DIR': candidates,
                  'STRATEGY_REGISTRY': ar, 'LINEAGE_REGISTRY': lr, 'WORKER_SOURCE': worker,
                  'governed_program_identity': lambda: 'v1',
                  'build_registries': lambda write: refreshed.append(write) or ('fresh', 'fresh')}
            exec(compile(ast.Module(body=[function], type_ignores=[]), 'real-gate-function', 'exec'), ns)
            self.assertEqual(ns['load_or_refresh']()[0]['governed_program_identity'], 'v1')
            self.assertEqual(refreshed, [])
            ns['governed_program_identity'] = lambda: 'v2'
            self.assertEqual(ns['load_or_refresh'](), ('fresh', 'fresh'))
            self.assertEqual(refreshed, [True])
            ns['governed_program_identity'] = lambda: 'no-active-program'
            self.assertEqual(ns['load_or_refresh'](), ('fresh', 'fresh'))

    def test_same_class_selects_exact_program_contract(self):
        function = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'validate_task')
        assignment = next(n for n in function.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'artifact' for t in n.targets))
        rows = [{'strategy_class': 'Carry', 'candidate_id': 'old', 'contract_sha256': 'old-hash'},
                {'strategy_class': 'Carry', 'candidate_id': 'new', 'contract_sha256': 'new-hash'}]
        ns = {'artifacts': {'artifacts': rows}, 'strategy': 'Carry',
              'params': {'research_program_id': 'program', 'candidate_id': 'new', 'strategy_contract_sha256': 'new-hash'}}
        block = compile(ast.Module(body=[assignment], type_ignores=[]), 'real-gate-selection', 'exec')
        exec(block, ns)
        self.assertEqual(ns['artifact']['candidate_id'], 'new')
        ns['params']['strategy_contract_sha256'] = 'mutated'
        exec(block, ns)
        self.assertIsNone(ns['artifact'])
        ns['params'] = {}
        exec(block, ns)
        self.assertEqual(ns['artifact'], rows[0])


if __name__ == '__main__':
    unittest.main()
