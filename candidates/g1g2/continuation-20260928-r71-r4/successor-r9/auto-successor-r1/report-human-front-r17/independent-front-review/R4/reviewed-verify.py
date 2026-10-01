"""Offline display regression: no collection, publication or task dispatch."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE / '10_scripts'), str(SOURCE / 'preimage/10_scripts'), str(SOURCE)]
import operating_report as R
import test_human_front


class CompoundDisplay(unittest.TestCase):
    def test_independent_combination_matrix(self):
        inputs = sorted(path for directory in ('R2', 'R3')
                        for path in (SOURCE / 'independent-front-review' / directory).glob('*-input.json'))
        self.assertGreaterEqual(len(inputs), 40)
        for path in inputs:
            with self.subTest(name=path.name):
                data = json.loads(path.read_bytes())
                before = copy.deepcopy(data)
                with patch.object(R, '_publication_status_line', side_effect=AssertionError('EXTERNAL_READ')):
                    rendered = R.render_markdown(data)
                self.assertLessEqual(len(rendered), 3900)
                self.assertEqual(data, before)
                self.assertIn('完整入口', rendered)
                self.assertIn('状态事实时点 UNKNOWN', rendered)

    def test_compound_inputs_preserve_all_sections_and_snapshot(self):
        for name in ('one-result-bounded-pause-blocker', 'two-results-bounded-pause-blocker'):
            with self.subTest(name=name):
                data = json.loads((SOURCE / 'independent-front-review' / (name + '-input.json')).read_bytes())
                before = copy.deepcopy(data)
                with patch.object(R, '_publication_status_line', side_effect=AssertionError('EXTERNAL_READ')):
                    rendered = R.render_markdown(data)
                self.assertLessEqual(len(rendered), 3900)
                self.assertEqual(data, before)
                for title in ('经济结果与实盘', '改法采用与后效', '当前阻塞与后继',
                              'Jev与模型成本', '资源与本人动作', '知识覆盖与接受'):
                    self.assertIn('### ' + title, rendered)
                for text in ('恢复条件', '解除条件', 'Agent手动推进', '自然触发',
                             '七维经营简表', '完整入口', '最终接受/accepted_at UNKNOWN'):
                    self.assertIn(text, rendered)

    def test_only_rendering_functions_changed_from_live(self):
        def functions(path):
            tree = ast.parse(path.read_bytes())
            return {node.name: ast.dump(node, include_attributes=False)
                    for node in tree.body if isinstance(node, ast.FunctionDef)}
        before = functions(SOURCE / 'evidence/live-current-20261001.py')
        after = functions(HERE / '10_scripts/operating_report.py')
        self.assertEqual(set(before), set(after))
        self.assertEqual({key for key in before if before[key] != after[key]},
                         {'_owner_first_screen', '_compact_operating_markdown'})


if __name__ == '__main__':
    suite = unittest.TestSuite([
        unittest.defaultTestLoader.loadTestsFromModule(test_human_front),
        unittest.defaultTestLoader.loadTestsFromTestCase(CompoundDisplay),
    ])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(json.dumps({'candidate_sha256': hashlib.sha256((HERE / '10_scripts/operating_report.py').read_bytes()).hexdigest(),
                      'tests': result.testsRun, 'pass': result.wasSuccessful(),
                      'scope': 'OFFLINE_BUILDER_DISPLAY_ONLY'}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
