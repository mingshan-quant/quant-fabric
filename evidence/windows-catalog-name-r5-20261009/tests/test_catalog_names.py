"""Native catalog doubles only; no Windows DLL, EXE, query or network."""
import ast
import ctypes as C
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'fixtures'))
import catalog_helpers_r3 as helpers
g = helpers.g
ORIGINAL = json.loads((BASE / 'fixtures/native006_path.json').read_text())
ACTUAL = ORIGINAL['original_observation']['raw_path']


class CatalogNames(unittest.TestCase):
    def test_exact_native006_path_and_diagnostic(self):
        self.assertEqual(len(ACTUAL), 152)
        self.assertEqual(g.catalog_path(ACTUAL), ACTUAL)
        d = g.catalog_path_diagnostic(ACTUAL)
        self.assertEqual(d['schema'], 'qf_catalog_info_path_observation_v2')
        self.assertTrue(all(d['predicates'].values()))
        self.assertIsNone(d['first_failed_predicate'])
        self.assertEqual(d['representation_sha256_utf16le'], ORIGINAL['original_observation']['representation_sha256_utf16le'])
        self.assertFalse(d['path_or_catalog_body_opened_by_observer'])

    def test_original_rule_reproduces_native_refusal(self):
        namespace = {k: getattr(g, k) for k in ('need', 'CATALOG_ROOT', 'CATALOG_SUBSYSTEM', 'PureWindowsPath', 're')}
        exec((BASE / 'fixtures/catalog_path_r3.py').read_text(), namespace)
        with self.assertRaises(g.CustodyError): namespace['catalog_path'](ACTUAL)

    def test_real_native_chain_with_synthetic_native006_name(self):
        with patch.object(helpers, 'CAT', ACTUAL):
            h = helpers.Harness()
            bound, error, evidence = h.invoke(lambda b: b.check())
            self.assertIsNone(error)
            self.assertEqual(evidence['validation_basis'], 'CACHED_MICROSOFT_CATALOG_MEMBER')
            self.assertTrue(evidence['catalog']['native_checks_returned_zero'])
            self.assertEqual(evidence['catalog']['member_hash'], evidence['catalog']['member_hash_after'])
            self.assertTrue(bound.evidence['handles_closed'])
            self.assertEqual(set(h.closed), set(h.handles))
            self.assertEqual([x for x in h.calls if x[0] == 'trust'],
                [('trust', 1, 1), ('trust', 2, 1), ('trust', 1, 1), ('trust', 2, 1), ('trust', 1, 2), ('trust', 2, 2)])

    def test_tilde_never_substitutes_for_trust_publisher_acl_or_member(self):
        cases = ('publisher', 'catalog_trust', 'member_trust', 'member_drift', 'catalog_drift', 'acl')
        with patch.object(helpers, 'CAT', ACTUAL):
            for case in cases:
                with self.subTest(case=case):
                    h = helpers.Harness()
                    if case == 'publisher': h.publisher = 'Untrusted Synthetic Publisher'
                    if case == 'catalog_trust': h.result[2] = -1
                    if case == 'member_trust': h.result[3] = -1
                    if case == 'member_drift': h.changed_hash = True
                    if case == 'catalog_drift': h.changed_catalog = True
                    if case == 'acl':
                        original_acl = h.native.acl
                        def acl(handle):
                            if h.handles[handle][0] == ACTUAL:
                                g.validate_acl('S-1-5-18', [(0, 0, 2, 'S-1-1-0')])
                            return original_acl(handle)
                        h.native.acl = acl
                    _, error, evidence = h.invoke()
                    self.assertIsInstance(error, g.CustodyError)
                    self.assertEqual(set(h.closed), set(h.handles))
                    self.assertTrue(evidence['catalog']['admin_released'])
                    self.assertTrue(evidence['catalog']['catalog_context_released'])

    def test_only_bounded_single_component_under_exact_store(self):
        root = g.CATALOG_ROOT + '\\{' + g.CATALOG_SUBSYSTEM + '}'
        invalid = [None, '', root+'\\a+~.cat', root+'\\a:~.cat', root+'\\a ~.cat',
            root+'\\a?~.cat', root+'\\a..~.cat', root+'\\a~.cat.', root+'\\a~.cat:stream',
            root+'\\..\\a~.cat', root+'\\sub\\a~.cat', root+'\\\\a~.cat',
            root+'\\a\x00~.cat', root+'\\'+('a'*125)+'~.cat', root+'\\a~.exe',
            root+'\\a\U0001f600~.cat', 'C:\\Untrusted\\a~.cat', ACTUAL.replace('\\', '/'),
            '\\\\?\\'+ACTUAL]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(g.CustodyError): g.catalog_path(value)
                self.assertIsNotNone(g.catalog_path_diagnostic(value)['first_failed_predicate'])
        for name in ('a.cat', 'synthetic-os.cat', 'a~b~~1.2.cat', 'a'+('~'*123)+'.cat'):
            self.assertEqual(g.catalog_path(root+'\\'+name), root+'\\'+name)

    def test_invalid_tilde_path_refused_before_body_or_catalog_trust(self):
        h = helpers.Harness(); h.catalog_path = ACTUAL.replace('Package~', 'Package+~')
        _, error, evidence = h.invoke()
        self.assertIsInstance(error, g.CustodyError)
        d = evidence['catalog']['catalog_path_observation']
        self.assertEqual(d['first_failed_predicate'], 'filename_matches_cat_rule')
        self.assertEqual(h.digest_calls, 0)
        self.assertNotIn(('trust', 1, 2), h.calls)
        self.assertEqual(set(h.closed), set(h.handles))

    def test_cleanup_preserves_primary_after_name_pass(self):
        with patch.object(helpers, 'CAT', ACTUAL):
            h = helpers.Harness(); original = KeyboardInterrupt('SYNTHETIC_PRIMARY')
            h.primary = original
            original_verify = h.verify
            def verify(*args):
                data = C.cast(args[2], C.POINTER(g.TrustData)).contents
                if data.choice == 2 and data.action == 2: raise SystemExit(73)
                return original_verify(*args)
            h.api['WinVerifyTrust'] = verify
            _, error, evidence = h.invoke()
            self.assertIs(error, original)
            self.assertEqual(set(h.closed), set(h.handles))
            self.assertTrue(evidence['catalog']['admin_released'])

    def test_other_source_functions_and_four_runtime_dependencies_unchanged(self):
        pins = json.loads((BASE / 'fixtures/unchanged_pins.json').read_text())
        source = Path(g.__file__).read_text()
        tree = ast.parse(source)
        # Native's sole delta is fallback diagnostic schema, never a trust gate.
        native = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Native')
        values = [n for n in ast.walk(native) if isinstance(n, ast.Constant)
                  and n.value == 'qf_catalog_info_path_observation_v2']
        self.assertEqual(len(values), 1)
        values[0].value = 'qf_catalog_info_path_observation_v1'
        nodes = {n.name: hashlib.sha256(ast.dump(n, include_attributes=False).encode()).hexdigest()
            for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
        for name, digest in pins['nodes'].items(): self.assertEqual(nodes[name], digest, name)
        for name, digest in pins['runtime_files'].items():
            self.assertEqual(hashlib.sha256((BASE/'runtime/worker'/name).read_bytes()).hexdigest(), digest, name)


if __name__ == '__main__': unittest.main(verbosity=2)
