import ast
import json
from pathlib import Path
import unittest

import common

B = Path(__file__).resolve().parent


class ContractTests(unittest.TestCase):
    def test_only_two_release_targets(self):
        self.assertEqual(len(common.EXPECTED), 2)
        self.assertTrue(all('v0.21.0-' in k or 'v0.21.1-' in k for k in common.EXPECTED))

    def test_no_protected_tree_static_scan(self):
        paths = json.loads((B / 'scope.json').read_text())['static_paths']
        self.assertFalse(any('hermes-agent-v0.21.2-' in p or 'hermes-agent-v0.20.6-' in p for p in paths))

    def test_all_scripts_parse(self):
        for path in B.glob('*.py'):
            ast.parse(path.read_bytes(), filename=str(path))

    def test_only_regenerable_scratch_removal(self):
        tree = ast.parse((B / 'archive_worker.py').read_text())
        removals = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and
                    isinstance(n.func, ast.Attribute) and n.func.attr in ('rmtree', 'unlink', 'rmdir')]
        self.assertEqual(len(removals), 1)
        self.assertEqual(ast.unparse(removals[0]), 'shutil.rmtree(SCRATCH)')

    def test_no_shell_commands(self):
        for path in B.glob('*.py'):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.keyword) and node.arg == 'shell':
                    self.assertIsInstance(node.value, ast.Constant)
                    self.assertFalse(node.value.value)

    def test_local_admission_worst_case(self):
        data = json.loads((B / 'initial-preflight.json').read_text())
        for row in data.values():
            c, gate = row['counters'], row['admission']
            self.assertEqual(gate['worst_additional_bytes'], c['gzip_upper_bytes'] + c['extraction_upper_bytes'] + common.HEADROOM)
            self.assertGreater(gate['free_after_worst'], common.FLOOR)
            self.assertTrue(row['consumers']['clear'])

    def test_deletion_set_excludes_outside_links(self):
        row = json.loads((B / 'link-accounting.json').read_text())
        self.assertTrue(row['source_metadata_two_pass_stable'])
        self.assertEqual(row['deletion_set_unique_allocated_bytes'],
                         row['estimated_exclusive_freeable_upper_bytes'] + row['outside_link_retained_bytes_EXCLUDED_from_reclaim'])
        self.assertEqual(row['prospective_net_vs_archives_bytes'],
                         row['estimated_exclusive_freeable_upper_bytes'] - row['retained_archives_allocated_bytes'])
        self.assertEqual(row['actual_source_deletion_bytes'], 0)

    def test_byte_original_receipts(self):
        for name in common.EXPECTED:
            import hashlib
            case = B / name
            seal = json.loads((case / 'COLLECTED.json').read_text())
            for filename in ('result.json', 'custody.json', 'completion.json'):
                self.assertEqual(hashlib.sha256((case / filename).read_bytes()).hexdigest(), seal[filename])


if __name__ == '__main__':
    unittest.main()
