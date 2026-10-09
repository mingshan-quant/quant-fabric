"""Synthetic native ACL buffers only; no Windows APIs, bodies, query or network."""
import ast
import ctypes as C
import hashlib
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE/'fixtures'))
import native_acl_doubles as d
g = d.g


class ACLObservations(unittest.TestCase):
    def failure(self, path, *, recheck=False, kind='policy'):
        h = d.ACLHarness(); h.fail_path = path; h.fail_recheck = recheck; h.failure = kind
        _, error, signature = h.invoke()
        self.assertIsInstance(error, g.CustodyError)
        self.assertEqual(set(h.closed), set(h.handles))
        return h, error, error.system_executable_diagnostics

    def test_catalog_ancestor_first_read_records_original_rejected_ace(self):
        h, error, e = self.failure(g.CATALOG_ROOT)
        a = e['acl_failure']
        self.assertEqual(str(error), 'system_executable_untrusted_write_acl')
        self.assertEqual(a['object_path'], g.CATALOG_ROOT)
        self.assertEqual(a['object_role'], 'CATALOG_ANCESTOR')
        self.assertEqual(a['stage'], 'CATALOG_FIRST_READ')
        self.assertEqual(a['identity_basis'], 'IDENTITY_READ_BEFORE_ACL')
        self.assertEqual(a['state'], 'POLICY_REJECTED')
        self.assertEqual(a['get_security_info_return_u32'], 0)
        self.assertEqual(a['owner_sid'], 'S-1-5-18')
        self.assertEqual(a['first_rejected_ace'], {'index':0,'kind':0,'flags':16,'length_bytes':24,
            'mask_u32':2,'matched_write_bits_u32':2,'inherit_only':False,'sid':'S-1-1-0','sid_truncated':False})
        self.assertEqual(h.acl_handles[-1], next(k for k,v in h.handles.items() if v[0] == g.CATALOG_ROOT))
        self.assertFalse(e['signature_diagnostic']['catalog']['native_checks_returned_zero'])
        self.assertTrue(e['signature_diagnostic']['catalog']['catalog_context_released'])
        self.assertTrue(e['signature_diagnostic']['catalog']['admin_released'])
        self.assertNotIn(('trust',1,2), h.calls)

    def test_catalog_file_first_read_is_distinct(self):
        _, _, e = self.failure(d.original.CAT)
        a = e['acl_failure']
        self.assertEqual(a['object_role'], 'CATALOG_FILE')
        self.assertFalse(a['directory'])
        self.assertEqual(a['stage'], 'CATALOG_FIRST_READ')

    def test_shared_ancestor_recheck_is_distinct_from_catalog(self):
        _, _, e = self.failure(r'C:\Windows', recheck=True)
        a = e['acl_failure']
        self.assertEqual(a['object_role'], 'SHARED_ANCESTOR')
        self.assertEqual(a['stage'], 'HELD_RECHECK')
        self.assertEqual(a['identity_basis'], 'LAST_HELD_RECORD')

    def test_executable_first_read_and_recheck_are_distinct(self):
        for repeat, stage in ((False,'EXECUTABLE_FIRST_READ'), (True,'HELD_RECHECK')):
            with self.subTest(stage=stage):
                _, _, e = self.failure(g.PATH, recheck=repeat)
                self.assertEqual(e['acl_failure']['stage'], stage)
                self.assertEqual(e['acl_failure']['object_role'], 'FIXED_EXECUTABLE')

    def test_owner_policy_refusal_does_not_invent_rejected_ace(self):
        _, error, e = self.failure(d.original.CAT, kind='owner')
        self.assertEqual(str(error), 'system_executable_unsafe_acl')
        a = e['acl_failure']
        self.assertEqual(a['owner_sid'], 'S-1-1-0')
        self.assertFalse(a['owner_trusted'])
        self.assertIsNone(a['first_rejected_ace'])

    def test_native_status_and_parse_errors_are_not_policy_refusals(self):
        phases = {'security':'GET_SECURITY_INFO','null_dacl':'DACL_HEADER','count':'DACL_HEADER',
            'get_ace':'GET_ACE','kind':'ACE_HEADER','length':'ACE_HEADER','sid':'ACE_SID'}
        for condition, phase in phases.items():
            with self.subTest(condition=condition):
                _, _, e = self.failure(d.original.CAT, kind=condition)
                a = e['acl_failure']
                self.assertEqual(a['state'], 'NATIVE_OR_PARSE_ERROR')
                self.assertEqual(a['native_phase'], phase)
                self.assertIsNone(a['first_rejected_ace'])
                if condition == 'security': self.assertEqual(a['get_security_info_return_u32'], 5)
                if condition == 'get_ace': self.assertFalse(a['get_ace_returned_nonzero'])
                if condition in ('kind','length'): self.assertIsNone(a['current_ace']['sid'])

    def test_unchanged_inherit_only_deny_readonly_and_trusted_cases(self):
        for condition in (None,'inherit_only','deny','readonly','max_count'):
            with self.subTest(condition=condition):
                h = d.ACLHarness(); h.failure = condition
                bound, error, _ = h.invoke(lambda b: b.check())
                self.assertIsNone(error)
                self.assertIsNone(bound.evidence['acl_failure'])
                self.assertEqual(set(h.closed), set(h.handles))
                self.assertLess(len(json.dumps(bound.evidence)), 20000)

    def test_policy_and_trust_source_pins_are_unchanged(self):
        pins = json.loads((BASE/'fixtures/unchanged_pins.json').read_text())
        tree = ast.parse(Path(g.__file__).read_text())
        nodes = {}
        for n in tree.body:
            if isinstance(n, ast.FunctionDef): nodes[n.name] = n
            if isinstance(n, ast.ClassDef):
                for m in n.body:
                    if isinstance(m, ast.FunctionDef): nodes[n.name+'.'+m.name] = m
        for name, digest in pins['nodes'].items():
            self.assertEqual(hashlib.sha256(ast.dump(nodes[name],include_attributes=False).encode()).hexdigest(),digest,name)
        self.assertEqual(sorted(g.TRUSTED),pins['trusted'])
        self.assertEqual(g.WRITE,pins['write'])
        for name, digest in pins['runtime_files'].items():
            self.assertEqual(hashlib.sha256((BASE/'runtime/worker'/name).read_bytes()).hexdigest(),digest,name)

    def test_native_diagnostic_update_failure_preserves_primary_and_cleanup(self):
        class Broken(dict):
            def update(self, *a, **k): raise SystemExit(72)
        h = d.ACLHarness(); h.failure = 'policy'
        # The real Native.acl still refuses the real synthetic parsed allow ACE.
        original_acl = h.native.acl
        def acl(handle):
            original = h.native._acl_observation
            h.native._acl_observation = Broken(original)
            return original_acl(handle)
        h.native.acl = acl
        _, error, _ = h.invoke()
        self.assertEqual(str(error),'system_executable_untrusted_write_acl')
        self.assertEqual(set(h.closed),set(h.handles))
        self.assertIn('SystemExit',error.system_executable_diagnostics['acl_diagnostic_errors'])
        self.assertEqual(error.system_executable_diagnostics['acl_failure']['state'], 'UNOBSERVED_NATIVE_OR_ADAPTER_EXCEPTION')

    def test_evidence_sink_failure_preserves_original_exception_object(self):
        class Broken(dict):
            def __setitem__(self,key,value):
                if key in ('acl_observation','acl_failure'): raise SystemExit(73)
                return super().__setitem__(key,value)
        p = g.PowerShellCustody(g.PATH,time.monotonic()+10)
        p.evidence = Broken(p.evidence)
        original = KeyboardInterrupt('SYNTHETIC_PRIMARY_NO_SECRET')
        class Native:
            def acl(self,handle): raise original
        p.native = Native()
        with self.assertRaises(KeyboardInterrupt) as caught:
            p._read_acl(1,g.PATH,False,(1,0,1,10,2,(0,1),0),'HELD_RECHECK')
        self.assertIs(caught.exception,original)
        self.assertTrue(p.evidence['acl_diagnostic_errors'])

    def test_real_sid_conversion_diagnostic_without_windows_dll(self):
        n = g.Native.__new__(g.Native); n._acl_observation = {}
        text = C.create_unicode_buffer('S-1-5-18'); freed = []
        def sid(pointer,out):
            C.cast(out,C.POINTER(g.PTR)).contents.value = C.addressof(text); return 1
        n.sid_string = sid; n.free = lambda p: freed.append(p.value)
        self.assertEqual(n._sid(123),'S-1-5-18')
        self.assertTrue(n._acl_observation['sid_conversion']['returned_nonzero'])
        self.assertEqual(freed,[C.addressof(text)])
        n.sid_string = lambda *a: 0
        with self.assertRaises(g.CustodyError): n._sid(123)
        self.assertFalse(n._acl_observation['sid_conversion']['returned_nonzero'])

    def test_no_diag_sid_lookup_body_export_or_unbounded_row_list(self):
        _, _, e = self.failure(d.original.CAT)
        a = e['acl_failure']
        self.assertNotIn('rows',a)
        self.assertNotIn('handle',a)
        self.assertTrue(a['held_handle_observed'])
        self.assertTrue(a['diagnostic_only_not_authorization'])
        self.assertLess(len(json.dumps(a)),8192)
        self.assertEqual(g._acl_sid_observation('S'*1000),'S'*256)
        self.assertFalse(e['raw_content_exported'])


if __name__ == '__main__': unittest.main(verbosity=2)
