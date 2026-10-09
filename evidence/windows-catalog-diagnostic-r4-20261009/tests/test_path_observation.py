"""Bounded diagnostic successor only: synthetic native doubles, no Windows execution."""
import ast
import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fixtures'))
import catalog_helpers_r3 as helpers
g = helpers.g


class PathObservationTests(unittest.TestCase):
    def test_valid_path_observed_before_unchanged_trust_chain(self):
        h = helpers.Harness()
        bound, error, evidence = h.invoke()
        self.assertIsNone(error)
        observed = evidence['catalog']['catalog_path_observation']
        self.assertEqual(observed['raw_path'], helpers.CAT)
        self.assertTrue(observed['captured_before_validation'])
        self.assertTrue(all(observed['predicates'].values()))
        self.assertIsNone(observed['first_failed_predicate'])
        self.assertEqual(evidence['validation_basis'], 'CACHED_MICROSOFT_CATALOG_MEMBER')
        self.assertEqual(set(h.closed), set(h.handles))

    def test_refused_native_path_preserved_without_catalog_body_open_or_trust(self):
        h = helpers.Harness()
        h.catalog_path = helpers.CAT.replace('synthetic-os.cat', 'synthetic~os.cat')
        bound, error, evidence = h.invoke()
        self.assertIsInstance(error, g.CustodyError)
        self.assertEqual(str(error), 'system_executable_catalog_path_rejected')
        catalog = evidence['catalog']; observed = catalog['catalog_path_observation']
        self.assertEqual(observed['raw_path'], h.catalog_path)
        self.assertEqual(observed['characters'], len(h.catalog_path))
        self.assertEqual(observed['first_failed_predicate'], 'filename_matches_original_cat_rule')
        self.assertIsNone(catalog['catalog_path'])
        self.assertEqual(h.digest_calls, 0)
        self.assertFalse(observed['path_or_catalog_body_opened_by_observer'])
        self.assertTrue(catalog['catalog_context_released'])
        self.assertTrue(catalog['admin_released'])
        self.assertEqual(set(h.closed), set(h.handles))
        self.assertTrue(all(call[2] == 1 for call in h.calls if call[0] == 'trust'))
        self.assertNotIn(h.catalog_path, [record[0] for record in h.handles.values()])

    def test_specific_original_predicates_and_rejection_unchanged(self):
        parent = g.CATALOG_ROOT + '\\{' + g.CATALOG_SUBSYSTEM + '}'
        cases = [(None, 'is_string'), ('x' * 260, 'length_lt_260'),
            (parent + '\\a\x00.cat', 'no_nul'),
            (parent + '\\\\a.cat', 'canonical_spelling_unchanged'),
            (r'C:\Untrusted\a.cat', 'parent_is_exact_installed_subsystem'),
            (parent + '\\a~.cat', 'filename_matches_original_cat_rule'),
            (parent + '\\a..cat', 'filename_has_no_dot_dot')]
        for value, expected in cases:
            with self.subTest(predicate=expected):
                observed = g.catalog_path_diagnostic(value)
                self.assertEqual(observed['first_failed_predicate'], expected)
                with self.assertRaises(g.CustodyError): g.catalog_path(value)

    def test_diagnostic_is_bounded_and_utf16_identity_is_original(self):
        value = 'x' * 5000
        observed = g.catalog_path_diagnostic(value)
        self.assertEqual(len(observed['raw_path']), 1024)
        self.assertTrue(observed['raw_path_truncated'])
        self.assertIsNone(observed['representation_sha256_utf16le'])
        self.assertEqual(observed['first_failed_predicate'], 'length_lt_260')
        value = helpers.CAT.replace('synthetic', 'synthetic\U0001f600')
        observed = g.catalog_path_diagnostic(value)
        encoded = value.encode('utf-16le')
        self.assertEqual(observed['utf16_code_units'], len(encoded) // 2)
        self.assertEqual(observed['representation_sha256_utf16le'], hashlib.sha256(encoded).hexdigest())
        with self.assertRaises(g.CustodyError): g.catalog_path(value)

    def test_prior_info_failure_does_not_invent_returned_path(self):
        h = helpers.Harness(); h.info_ok = False
        _, error, evidence = h.invoke()
        self.assertIsInstance(error, g.CustodyError)
        self.assertIsNone(evidence['catalog']['catalog_path_observation'])
        self.assertEqual(set(h.closed), set(h.handles))

    def test_no_signature_or_publisher_bypass_added(self):
        h = helpers.Harness(); h.publisher = 'Untrusted Synthetic Publisher'
        _, error, evidence = h.invoke()
        self.assertIsInstance(error, g.CustodyError)
        self.assertEqual(set(h.closed), set(h.handles))
        h = helpers.Harness(); h.result[1] = -1
        _, error, evidence = h.invoke()
        self.assertIsInstance(error, g.CustodyError)
        self.assertIsNone(evidence.get('catalog'))

    def test_original_gate_ast_still_exact(self):
        fixed = (Path(__file__).resolve().parents[1] / 'fixtures/catalog_path_r3.py').read_text()
        current = (Path(g.__file__)).read_text()
        def gate(source):
            return ast.dump(next(n for n in ast.parse(source).body
                if isinstance(n, ast.FunctionDef) and n.name == 'catalog_path'), include_attributes=False)
        self.assertEqual(gate(fixed), gate(current))


if __name__ == '__main__': unittest.main(verbosity=2)
