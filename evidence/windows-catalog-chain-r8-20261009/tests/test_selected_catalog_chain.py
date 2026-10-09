"""R8 affected interfaces only; synthetic native buffers, no Windows/process/network."""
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
import native_acl_doubles as d
g = d.g
CAT = d.original.CAT
SUBDIR = str(g.PureWindowsPath(CAT).parent)
CHAIN = (g.CATALOG_ROOT, SUBDIR, CAT)


class ChainHarness(d.ACLHarness):
    def __init__(self, paths=CHAIN):
        super().__init__()
        self.writer_paths = {p.casefold() for p in paths}
        self.path_modes = {}

    def security(self, handle, *args):
        path = self.handles[handle][0]
        self.fail_path = path
        self.failure = self.path_modes.get(path.casefold(),
            'cryptsvc' if path.casefold() in self.writer_paths else None)
        return super().security(handle, *args)


class SelectedCatalogChain(unittest.TestCase):
    def clean(self, h, error):
        self.assertEqual(set(h.closed), set(h.handles))
        if error is not None:
            # Existing initialization refusal attaches evidence to the exception;
            # a refusal in the entered body retains it on the real bound object.
            evidence = (error.system_executable_diagnostics
                        if hasattr(error, 'system_executable_diagnostics')
                        else h.native.catalog_custody.evidence)
            self.assertTrue(evidence['handles_closed'])
        signature = h.native.signature_evidence or {}
        cat = signature.get('catalog') or {}
        if cat:
            self.assertTrue(cat['admin_released'])
            self.assertTrue(cat['catalog_context_released'])

    def test_each_and_combined_selected_object_chain_synthetic_success(self):
        for paths in [(p,) for p in CHAIN] + [CHAIN]:
            with self.subTest(paths=paths):
                h = ChainHarness(paths)
                bound, error, signature = h.invoke(lambda b: b.check())
                self.assertIsNone(error)
                self.assertEqual(bound._selected_catalog, (CAT, bound.executable_record[0]))
                self.assertTrue(signature['catalog']['native_checks_returned_zero'])
                self.assertEqual(signature['validation_basis'], 'CACHED_MICROSOFT_CATALOG_MEMBER')
                self.assertGreaterEqual(h.lookup_count, 2 * len(paths))
                self.assertEqual(h.calls.count(('enumerate',)), 1)
                self.clean(h, error)

    def test_exact_scope_no_recursive_filename_type_or_alias_exemption(self):
        for p in CHAIN:
            self.assertTrue(g._installed_catalog_scope(p, p != CAT, CAT))
        for p, directory, selected in [
            (CAT, True, CAT), (g.CATALOG_ROOT, False, CAT),
            (SUBDIR + '\\other.cat', False, CAT),
            (SUBDIR + '\\child', True, CAT), (SUBDIR + '\\child\\x.cat', False, CAT),
            (g.CATALOG_ROOT + '2', True, CAT), (g.CATALOG_ROOT + '\\', True, CAT),
            (g.CATALOG_ROOT + '\\{00000000-0000-0000-0000-000000000000}', True, CAT),
            (r'C:\Windows\System32', True, CAT), (g.PATH, False, CAT),
            (CAT + ':ads', False, CAT), (CAT, False, CAT + ':ads'),
            (CAT.replace('synthetic-os.cat', '..\\synthetic-os.cat'), False, CAT),
            ('\\\\?\\' + CAT, False, CAT),
            (r'\\host\C$\Windows\System32\CatRoot', True, CAT),
            (CAT, False, None), (CAT, 0, CAT)]:
            with self.subTest(p=p, directory=directory, selected=selected):
                self.assertFalse(g._installed_catalog_scope(p, directory, selected))

    def test_default_acl_owner_and_truthy_flags_stay_strict(self):
        for sid in (g.CRYPTSVC_SID, 'S-1-1-0', g.CRYPTSVC_SID + '0'):
            with self.subTest(sid=sid), self.assertRaises(g.CustodyError):
                g.validate_acl('S-1-5-18', [(0, 0, 2032127, sid)])
        for value in (1, 'true', {}):
            with self.subTest(value=value), self.assertRaises(g.CustodyError):
                g.validate_acl('S-1-5-18', [(0, 0, 2032127, g.CRYPTSVC_SID)],
                               installed_catalog_cryptsvc=value)
        for p in CHAIN:
            h = ChainHarness(); h.path_modes[p.casefold()] = 'cryptsvc_owner'
            _, error, _ = h.invoke()
            self.assertEqual(str(error), 'system_executable_unsafe_acl')
            self.clean(h, error)
        self.assertNotIn(g.CRYPTSVC_SID, g.TRUSTED)

    def test_executable_shared_ancestors_and_unselected_files_refuse(self):
        for p in (g.PATH, r'C:\Windows', r'C:\Windows\System32'):
            h = ChainHarness((p,)); _, error, _ = h.invoke()
            self.assertEqual(str(error), 'system_executable_untrusted_write_acl')
            self.assertEqual(h.lookup_count, 0); self.clean(h, error)
        h = ChainHarness()
        def body(b):
            p = SUBDIR + '\\other.cat'
            handle = h.open(p, False)
            b.stack.callback(b._close_handle, handle)
            h.writer_paths.add(p.casefold())
            b._read_acl(handle, p, False, h.identity(handle, p), 'SYNTHETIC_UNSELECTED_CONTROL')
        _, error, _ = h.invoke(body)
        self.assertEqual(str(error), 'system_executable_untrusted_write_acl')
        self.clean(h, error)

    def test_create_only_selection_binds_existing_member_and_cannot_retry(self):
        h = ChainHarness()
        def body(b):
            with self.assertRaisesRegex(g.CustodyError, 'catalog_selection_not_bound'):
                b._hold_catalog(CAT, member_handle=999)
            with self.assertRaisesRegex(g.CustodyError, 'catalog_candidate_limit'):
                b._hold_catalog(CAT, member_handle=b.executable_record[0])
        _, error, _ = h.invoke(body)
        self.assertIsNone(error); self.clean(h, error)
        h = ChainHarness(); h.lookup_ok = False
        _, error, _ = h.invoke()
        bound = h.native.catalog_custody
        self.assertEqual(bound._selected_catalog[0], CAT)
        opened = len(h.handles)
        with self.assertRaisesRegex(g.CustodyError, 'catalog_candidate_limit'):
            bound._hold_catalog(CAT, member_handle=bound.executable_record[0])
        self.assertEqual(len(h.handles), opened); self.clean(h, error)

    def test_no_selection_or_wrong_native_context_never_admits_exception(self):
        h = ChainHarness()
        path = g.CATALOG_ROOT
        handle = h.open(path, True)
        before = h.identity(handle, path, True)
        with patch.object(g, '_api', side_effect=lambda lib, name, *a: h.api[name]):
            with self.assertRaisesRegex(g.CustodyError, 'catalog_selection_not_bound'):
                h.native.acl(handle, installed_catalog_identity=(path, True, before))
        self.assertEqual(h.lookup_count, 0)

    def test_each_same_handle_identity_and_reparse_drift_refuses_before_lookup(self):
        for p in CHAIN:
            for mode in ('identity', 'reparse'):
                with self.subTest(p=p, mode=mode):
                    h = ChainHarness((p,)); identity = h.identity; seen = 0
                    def drift(handle, path, directory=False):
                        nonlocal seen
                        if path.casefold() == p.casefold():
                            seen += 1
                            if seen >= 2:
                                if mode == 'reparse':
                                    raise g.CustodyError('system_executable_reparse_or_type')
                                return (999,)
                        return identity(handle, path, directory)
                    h.native.identity = drift
                    _, error, _ = h.invoke()
                    self.assertIsInstance(error, g.CustodyError)
                    self.assertEqual(h.lookup_count, 0); self.clean(h, error)

    def test_each_object_actual_name_domain_failure_and_overflow_refuses(self):
        for p in CHAIN:
            for mode in ('zero', 'name', 'domain', 'overflow'):
                with self.subTest(p=p, mode=mode):
                    h = ChainHarness((p,))
                    if mode == 'zero': h.lookup_ok = False
                    if mode == 'name': h.lookup_name = 'wuauserv'
                    if mode == 'domain': h.lookup_domain = 'BUILTIN'
                    if mode == 'overflow':
                        def overflow(system, ptr, name, n, domain, d, use):
                            C.cast(n, C.POINTER(g.U32)).contents.value = 256
                            return 1
                        h.lookup_override = overflow
                    _, error, _ = h.invoke()
                    self.assertEqual(str(error), 'system_executable_cryptsvc_account_binding_rejected')
                    self.clean(h, error)

    def test_each_name_mapping_and_acl_drift_on_held_recheck_refuses(self):
        for p in CHAIN:
            h = ChainHarness((p,)); lookup = h.lookup
            def drift(*args):
                if h.lookup_count >= 1: h.lookup_name = 'NotCryptSvc'
                return lookup(*args)
            h.api['LookupAccountSidW'] = drift
            _, error, _ = h.invoke()
            self.assertEqual(str(error), 'system_executable_cryptsvc_account_binding_rejected')
            self.assertEqual(error.system_executable_diagnostics['acl_failure']['stage'], 'HELD_RECHECK')
            self.clean(h, error)
        h = ChainHarness()
        def change(b):
            h.path_modes[CAT.casefold()] = 'readonly'
            b.check()
        _, error, _ = h.invoke(change)
        self.assertEqual(str(error), 'system_executable_identity_or_acl_changed'); self.clean(h, error)

    def test_other_effective_ace_not_relaxed_and_inherit_only_not_effective(self):
        h = ChainHarness(); h.extra_rows = [(0, 16, 2, 'S-1-1-0')]
        _, error, _ = h.invoke()
        self.assertEqual(str(error), 'system_executable_untrusted_write_acl')
        ace = error.system_executable_diagnostics['acl_failure']['first_rejected_ace']
        self.assertEqual(ace['sid'], 'S-1-1-0'); self.assertEqual(ace['index'], 1)
        self.clean(h, error)
        h = ChainHarness(); h.extra_rows = [(0, 8, 2, 'S-1-1-0')]
        _, error, _ = h.invoke(); self.assertIsNone(error); self.clean(h, error)

    def test_diagnostic_dictionary_cannot_select_other_catalog(self):
        h = ChainHarness(); acl = h.native.acl
        def misleading(handle, **kw):
            h.native._acl_observation.update(object_path=CAT, directory=False,
                selected_catalog_path=CAT, cryptsvc_writer_bound=True)
            return acl(handle, **kw)
        h.native.acl = misleading
        h.writer_paths.add(g.PATH.casefold())
        _, error, _ = h.invoke()
        self.assertEqual(str(error), 'system_executable_untrusted_write_acl')
        self.assertEqual(h.lookup_count, 0); self.clean(h, error)

    def test_scope_context_cannot_use_different_member_type_or_handle(self):
        h = ChainHarness()
        def body(b):
            record = next(r for r in b.records if r[1] == CAT)
            with self.assertRaisesRegex(g.CustodyError, 'catalog_object_scope_rejected'):
                h.native.acl(record[0], installed_catalog_identity=(CAT, True, record[3]))
            h.native.identity = lambda *args: (999,)
            with self.assertRaisesRegex(g.CustodyError, 'catalog_object_identity_changed'):
                h.native.acl(record[0], installed_catalog_identity=(CAT, False, record[3]))
            h.native.identity = h.identity
            b._selected_catalog = (CAT, 999)
            with self.assertRaisesRegex(g.CustodyError, 'catalog_selection_not_bound'):
                h.native.acl(record[0], installed_catalog_identity=(CAT, False, record[3]))
            b._selected_catalog = (CAT, b.executable_record[0])
        _, error, _ = h.invoke(body); self.assertIsNone(error); self.clean(h, error)

    def test_trust_member_publisher_hash_bytes_cleanup_still_required(self):
        for mode in ('catalog', 'member', 'publisher', 'hash', 'bytes', 'close', 'release'):
            with self.subTest(mode=mode):
                h = ChainHarness()
                if mode == 'catalog': h.result[2] = 0x800B0109
                if mode == 'member': h.result[3] = 0x800B0109
                if mode == 'publisher': h.publisher = 'Not Microsoft'
                if mode == 'hash': h.changed_hash = True
                if mode == 'bytes': h.changed_catalog = True
                if mode == 'close': h.close_result = 1
                if mode == 'release': h.release_ok = False
                _, error, signature = h.invoke()
                self.assertIsInstance(error, g.CustodyError)
                self.assertEqual(set(h.closed), set(h.handles))
                if mode not in ('close', 'publisher'):
                    self.assertGreater(h.lookup_count, 0)
                if signature['catalog'] and mode != 'release': self.clean(h, error)

    def test_primary_mapping_cancel_preserved_and_all_handles_closed(self):
        for p in CHAIN:
            h = ChainHarness((p,)); primary = KeyboardInterrupt('SYNTHETIC_PRIMARY')
            def cancel(*args): raise primary
            h.lookup_override = cancel
            _, error, _ = h.invoke(); self.assertIs(error, primary); self.clean(h, error)

    def test_native_open_access_share_and_reparse_flags_unchanged(self):
        native = d.NATIVE_CLASS.__new__(d.NATIVE_CLASS)
        calls = []
        native.open = lambda *args: calls.append(args) or 123
        for p in CHAIN: d.NATIVE_CLASS.acquire(native, p, p != CAT)
        for args, p in zip(calls, CHAIN):
            directory = p != CAT
            self.assertEqual(args, (p, 0x20000 | (0 if directory else 0x80000000),
                3 if directory else 1, None, 3, 0x200000 | (0x2000000 if directory else 0), None))

    def test_untouched_functions_dependencies_owner_and_write_pins(self):
        pins = json.loads((BASE / 'fixtures/unchanged_pins.json').read_text())
        nodes = {}
        for n in ast.parse(Path(g.__file__).read_text()).body:
            if isinstance(n, ast.FunctionDef): nodes[n.name] = n
            if isinstance(n, ast.ClassDef):
                for m in n.body:
                    if isinstance(m, ast.FunctionDef): nodes[n.name + '.' + m.name] = m
        for name, sha in pins['nodes'].items():
            self.assertEqual(hashlib.sha256(ast.dump(nodes[name], include_attributes=False).encode()).hexdigest(), sha, name)
        self.assertEqual(sorted(g.TRUSTED), pins['trusted']); self.assertEqual(g.WRITE, pins['write'])
        for name, sha in pins['runtime_files'].items():
            self.assertEqual(hashlib.sha256((BASE / 'runtime/worker' / name).read_bytes()).hexdigest(), sha)
        # The large existing signature procedure has ONLY this selection binding delta.
        # This test remains relocatable: original AST pin includes exact expected normalized procedure.
        node = nodes['Native._catalog_signature']
        for n in ast.walk(node):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == '_hold_catalog':
                self.assertEqual(len(n.keywords), 1); self.assertEqual(n.keywords[0].arg, 'member_handle')
                self.assertEqual(ast.dump(n.keywords[0].value), "Name(id='handle', ctx=Load())")
                n.keywords = []
        self.assertEqual(hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest(),
                         pins['normalized_catalog_signature_sha256'])


if __name__ == '__main__': unittest.main(verbosity=2)
