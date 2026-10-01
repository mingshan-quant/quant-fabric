import ast
import hashlib
import json
from pathlib import Path
import types
import unittest

import legacy_terminal_guard as G


class HistoricalWrapperTests(unittest.TestCase):
    def setUp(self):
        self.root = Path('/opt/quant-fabric')
        self.intent = self.root / G.RELATIVE
        fixtures = Path(__file__).parent
        if not (fixtures / 'launch-intent.json').is_file():
            fixtures = self.intent.parent
        self.bodies = {name: (fixtures / name).read_bytes() for name in G.PINS}
        self.value = json.loads(self.bodies['launch-intent.json'])

    def read(self, path):
        return self.bodies[path.name]

    def test_original_bound_legacy_terminal(self):
        self.assertEqual(G.decode_unit(self.root, self.intent, self.value, self.read), G.UNIT)

    def test_explicit_unit_preserves_original_decoder(self):
        self.assertEqual(G.decode_unit(self.root, self.intent, {'unit': 'qf-native-x'}, self.read), 'qf-native-x')

    def test_missing_unknown_unit_fails(self):
        with self.assertRaises(ValueError):
            G.decode_unit(self.root, self.intent.parent / 'other.json', self.value, self.read)

    def test_each_historical_body_mutation_fails(self):
        for name in G.PINS:
            with self.subTest(name=name):
                previous = self.bodies[name]
                self.bodies[name] += b' '
                with self.assertRaises(ValueError):
                    G.decode_unit(self.root, self.intent, self.value, self.read)
                self.bodies[name] = previous

    def test_supplied_value_cannot_diverge_from_pinned_bytes(self):
        value = dict(self.value, argv=['systemd-run', '--unit=other'])
        with self.assertRaises(ValueError):
            G.decode_unit(self.root, self.intent, value, self.read)

    def test_original_guard_rest_retained(self):
        source = (Path(__file__).parent.parent / 'finite-migration-r8/deploy_accepted.py').read_bytes()
        module = types.SimpleNamespace(ROOT=self.root, raw=self.read)
        summary = G.install(source, module)
        self.assertTrue(summary['other_original_guard_ast_unchanged'])
        self.assertIn('native_terminal_unproven', module.require_receiver_quiescence.__code__.co_consts)
        self.assertIn('receiver_or_native_unit_in_flight', module.require_receiver_quiescence.__code__.co_consts)
        self.assertIn('receiver_or_native_queued_job', module.require_receiver_quiescence.__code__.co_consts)

    def test_no_anchor_no_compatibility(self):
        with self.assertRaises(ValueError):
            G.install(b'def require_receiver_quiescence():\n    return True\n', types.SimpleNamespace())


if __name__ == '__main__':
    unittest.main()
