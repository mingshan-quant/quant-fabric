"""Real held custody/parser/native-account ABI with synthetic buffers only."""
import ast
import ctypes as C
import hashlib
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'fixtures'))
import native_acl_doubles as d
g=d.g


class CryptSvcScope(unittest.TestCase):
    def harness(self, path=None, kind='cryptsvc'):
        h=d.ACLHarness();h.fail_path=path or g.CATALOG_ROOT;h.failure=kind
        return h

    def assert_clean(self,h,error):
        self.assertEqual(set(h.closed),set(h.handles))
        if error is not None:
            self.assertTrue(error.system_executable_diagnostics['handles_closed'])
        if h.native.signature_evidence and h.native.signature_evidence['catalog']:
            cat=h.native.signature_evidence['catalog']
            self.assertTrue(cat['admin_released']);self.assertTrue(cat['catalog_context_released'])

    def test_deterministic_service_name_mapping_and_existing_control(self):
        def sid(name):
            values=struct.unpack('<5I',hashlib.sha1(name.upper().encode('utf-16le')).digest())
            return 'S-1-5-80-'+'-'.join(map(str,values))
        self.assertEqual(sid('CryptSvc'),g.CRYPTSVC_SID)
        self.assertIn(sid('TrustedInstaller'),g.TRUSTED)
        self.assertNotIn(g.CRYPTSVC_SID,g.TRUSTED)
        self.assertNotEqual(sid('wuauserv'),g.CRYPTSVC_SID)

    def test_default_acl_still_rejects_cryptsvc_and_other_untrusted_writers(self):
        for sid in (g.CRYPTSVC_SID,'S-1-1-0',g.CRYPTSVC_SID+'0'):
            with self.subTest(sid=sid),self.assertRaises(g.CustodyError):
                g.validate_acl('S-1-5-18',[(0,0,2032127,sid)])
        for truthy in (1,'true',{}):
            with self.subTest(truthy=truthy),self.assertRaises(g.CustodyError):
                g.validate_acl('S-1-5-18',[(0,0,2032127,g.CRYPTSVC_SID)],catalog_root_cryptsvc=truthy)

    def test_exact_directory_scope_no_prefix_normalisation_or_file_exception(self):
        self.assertTrue(g._catalog_root_scope(r'C:\WINDOWS\system32\CatRoot',True))
        for path,isdir in [(g.CATALOG_ROOT,False),(g.PATH,False),
                (g.CATALOG_ROOT+'2',True),(g.CATALOG_ROOT+'\\{'+g.CATALOG_SUBSYSTEM+'}',True),
                (d.original.CAT,False),(g.CATALOG_ROOT+'\\',True),
                (r'C:\Windows\System32\x\..\CatRoot',True),(r'\\host\C$\Windows\System32\CatRoot',True)]:
            with self.subTest(path=path):self.assertFalse(g._catalog_root_scope(path,isdir))

    def test_fixed_root_service_writer_passes_only_synthetic_full_trust_chain(self):
        h=self.harness();b,error,signature=h.invoke(lambda b:b.check())
        self.assertIsNone(error);self.assertGreaterEqual(h.lookup_count,2)
        self.assertTrue(signature['catalog']['native_checks_returned_zero'])
        self.assertEqual(signature['validation_basis'],'CACHED_MICROSOFT_CATALOG_MEMBER')
        self.assertIsNone(b.evidence['acl_failure']);self.assert_clean(h,error)
        self.assertIn(('trust',1,2),h.calls)

    def test_service_writer_on_exe_catalog_file_subsystem_or_other_ancestor_refuses(self):
        for path in (g.PATH,d.original.CAT,g.CATALOG_ROOT+'\\{'+g.CATALOG_SUBSYSTEM+'}',r'C:\Windows\System32'):
            with self.subTest(path=path):
                h=self.harness(path);_,error,_=h.invoke()
                self.assertEqual(str(error),'system_executable_untrusted_write_acl')
                self.assertEqual(h.lookup_count,0);self.assert_clean(h,error)

    def test_service_is_never_added_as_owner(self):
        h=self.harness(kind='cryptsvc_owner');_,error,_=h.invoke()
        self.assertEqual(str(error),'system_executable_unsafe_acl');self.assert_clean(h,error)

    def test_other_effective_writer_still_refuses_after_service_name_binding(self):
        h=self.harness();h.extra_rows=[(0,16,2,'S-1-1-0')]
        _,error,_=h.invoke();self.assertEqual(str(error),'system_executable_untrusted_write_acl')
        a=error.system_executable_diagnostics['acl_failure']
        self.assertTrue(a['cryptsvc_writer_bound']);self.assertEqual(a['first_rejected_ace']['index'],1)
        self.assertEqual(a['first_rejected_ace']['sid'],'S-1-1-0');self.assert_clean(h,error)

    def test_native_name_zero_wrong_name_wrong_domain_or_overflow_refuses(self):
        for mode in ('zero','name','domain','overflow'):
            with self.subTest(mode=mode):
                h=self.harness()
                if mode=='zero':h.lookup_ok=False
                if mode=='name':h.lookup_name='wuauserv'
                if mode=='domain':h.lookup_domain='BUILTIN'
                if mode=='overflow':
                    def overflow(system,p,name,n,domain,d,use):
                        C.cast(n,C.POINTER(g.U32)).contents.value=256;return 1
                    h.lookup_override=overflow
                _,error,_=h.invoke()
                self.assertEqual(str(error),'system_executable_cryptsvc_account_binding_rejected')
                a=error.system_executable_diagnostics['acl_failure']
                self.assertEqual(a['native_phase'],'CRYPTSVC_ACCOUNT_BINDING')
                self.assertFalse(a['cryptsvc_account_binding']['expected_name_and_domain_matched'])
                self.assert_clean(h,error)

    def test_name_binding_is_rechecked_and_drift_refuses(self):
        h=self.harness();lookup=h.lookup
        def drift(*args):
            if h.lookup_count>=1:h.lookup_name='NotCryptSvc'
            return lookup(*args)
        h.api['LookupAccountSidW']=drift
        _,error,_=h.invoke();self.assertEqual(str(error),'system_executable_cryptsvc_account_binding_rejected')
        self.assertEqual(error.system_executable_diagnostics['acl_failure']['stage'],'HELD_RECHECK')
        self.assert_clean(h,error)

    def test_wrong_held_identity_or_reparse_failure_prevents_lookup(self):
        for reason in ('identity','reparse'):
            with self.subTest(reason=reason):
                h=self.harness();identity=h.native.identity;seen=0
                def change(handle,path,directory=False):
                    nonlocal seen
                    if path.casefold()==g.CATALOG_ROOT.casefold():
                        seen+=1
                        if seen>=2:
                            if reason=='reparse':raise g.CustodyError('system_executable_reparse_or_type')
                            return (999,)
                    return identity(handle,path,directory)
                h.native.identity=change
                _,error,_=h.invoke();self.assertIsInstance(error,g.CustodyError)
                self.assertEqual(h.lookup_count,0);self.assert_clean(h,error)

    def test_catalog_member_trust_publisher_and_digest_still_refuse(self):
        for mode in ('catalog','member','publisher','digest'):
            with self.subTest(mode=mode):
                h=self.harness()
                if mode=='catalog':h.result[2]=0x800B0109
                if mode=='member':h.result[3]=0x800B0109
                if mode=='publisher':h.publisher='Not Microsoft'
                if mode=='digest':h.changed_catalog=True
                _,error,_=h.invoke();self.assertIsInstance(error,g.CustodyError)
                self.assertGreater(h.lookup_count,0);self.assert_clean(h,error)

    def test_primary_native_mapping_cancellation_object_is_preserved(self):
        h=self.harness();primary=KeyboardInterrupt('SYNTHETIC_PRIMARY')
        def cancel(*args):raise primary
        h.lookup_override=cancel
        _,error,_=h.invoke();self.assertIs(error,primary);self.assert_clean(h,error)

    def test_diagnostic_context_cannot_authorize_a_different_handle(self):
        h=self.harness(g.PATH);native_acl=h.native.acl
        def misleading(handle,**kw):
            h.native._acl_observation.update(object_path=g.CATALOG_ROOT,directory=True)
            return native_acl(handle,**kw)
        h.native.acl=misleading
        _,error,_=h.invoke();self.assertEqual(str(error),'system_executable_untrusted_write_acl')
        self.assertEqual(h.lookup_count,0);self.assert_clean(h,error)

    def test_unchanged_trust_closure_and_diagnostic_source_pins(self):
        pins=json.loads((BASE/'fixtures/unchanged_pins.json').read_text());tree=ast.parse(Path(g.__file__).read_text())
        nodes={}
        for node in tree.body:
            if isinstance(node,ast.FunctionDef):nodes[node.name]=node
            if isinstance(node,ast.ClassDef):
                for n in node.body:
                    if isinstance(n,ast.FunctionDef):nodes[node.name+'.'+n.name]=n
        for name,sha in pins['nodes'].items():
            self.assertEqual(hashlib.sha256(ast.dump(nodes[name],include_attributes=False).encode()).hexdigest(),sha,name)
        self.assertEqual(sorted(g.TRUSTED),pins['trusted']);self.assertEqual(g.WRITE,pins['write'])
        for name,sha in pins['runtime_files'].items():
            self.assertEqual(hashlib.sha256((BASE/'runtime/worker'/name).read_bytes()).hexdigest(),sha,name)


if __name__=='__main__':unittest.main(verbosity=2)
