"""Synthetic native-call doubles only. No Windows DLL, EXE, process or network."""
import ctypes as C
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime/worker'))
import qf_system_executable_custody as g
import qf_windows_private_maintenance as maintenance

CAT = g.CATALOG_ROOT + '\\{' + g.CATALOG_SUBSYSTEM + '}\\synthetic-os.cat'
NO_SIG = C.c_int32(g.NOSIGNATURE).value


class Harness:
    """Exercise real Native.signature/_catalog_signature AND real held custody."""
    def __init__(self):
        self.calls, self.handles, self.closed = [], {}, []
        self.result = {1: NO_SIG, 2: 0, 3: 0}
        self.close_result, self.publisher = 0, 'Microsoft Windows'
        self.catalog_exists, self.catalog_path = True, CAT
        self.changed_hash, self.changed_acl, self.changed_catalog = False, False, False
        self.hash_calls, self.digest_calls = 0, 0
        self.primary, self.cleanup_error = None, None
        self.release_ok, self.acquire_ok, self.info_ok = True, True, True
        self.hash_size, self.seek_ok, self.hash_ok = 32, True, True
        self.api_mutate = None
        self.trust_sequence = 0
        self.signer = g.ProviderSigner()
        self.cert = g.ProviderCert(16, 123)
        self.signer.count, self.signer.chain = 1, C.pointer(self.cert)
        self.native = g.Native.__new__(g.Native)
        self.native.trust, self.native.crypt = object(), object()
        self.native.acquire, self.native.close = self.open, self.close
        self.native.identity, self.native.acl = self.identity, self.acl
        self.native.digest, self.native.seek = self.digest, lambda *a: self.seek_ok
        self.api = {
            'WinVerifyTrust': self.verify,
            'WTHelperProvDataFromStateData': lambda s: 1,
            'WTHelperGetProvSignerFromChain': lambda *a: C.pointer(self.signer),
            'CertGetNameStringW': self.name,
            'CryptCATAdminAcquireContext2': self.admin,
            'CryptCATAdminCalcHashFromFileHandle2': self.hash,
            'CryptCATAdminEnumCatalogFromHash': self.enumerate,
            'CryptCATCatalogInfoFromContext': self.info,
            'CryptCATAdminReleaseCatalogContext': self.release_catalog,
            'CryptCATAdminReleaseContext': self.release_admin}

    def open(self, path, directory=False):
        h = len(self.handles) + 1; self.handles[h] = path, directory
        return h

    def close(self, handle):
        self.closed.append(handle); return True

    def identity(self, handle, path, directory=False):
        assert self.handles[handle] == (path, directory)
        return (1, 0, handle, 495616, 2, (0, 1), 16 if directory else 0)

    def acl(self, handle):
        if self.changed_acl and self.handles[handle][0] == CAT:
            return ('S-1-5-32-544', [(0, 0, g.WRITE, 'S-1-5-32-544')])
        return ('S-1-5-18', [(0, 0, g.WRITE, 'S-1-5-18')])

    def digest(self, handle, deadline):
        self.digest_calls += 1
        path, _ = self.handles[handle]
        changed = self.changed_catalog and path == CAT and self.digest_calls > 1
        return ('b' if changed else 'a') * 64, 495616

    def verify(self, hwnd, action, pointer):
        data = C.cast(pointer, C.POINTER(g.TrustData)).contents
        self.calls.append(('trust', data.action, data.choice))
        assert (data.ui, data.revoke, data.flags) == (2, 1, 0x3080)
        assert bytes(action).hex() == '6bc5aa0044cdd0118cc200c04fc295ee'
        if data.choice == 2:
            subject = C.cast(data.file, C.POINTER(g.TrustCatalog)).contents
            assert subject.member_path == g.PATH and subject.catalog_path == CAT
            assert self.handles[subject.member_handle][0] == g.PATH
            assert subject.member_tag == '11' * 32
            assert C.string_at(subject.hash, 32) == b'\x11' * 32
            assert subject.hash_size == 32 and subject.admin == 999
            assert subject.catalog_context is None
        else:
            subject = C.cast(data.file, C.POINTER(g.TrustFile)).contents
            assert self.handles[subject.handle][0] == subject.path
        data.state = 1
        if data.action == 2:
            if self.cleanup_error is not None: raise self.cleanup_error
            return self.close_result
        self.trust_sequence += 1
        if self.trust_sequence == 3 and self.primary is not None: raise self.primary
        if self.trust_sequence == 3 and self.api_mutate: self.api_mutate()
        return self.result[self.trust_sequence]

    def name(self, cert, kind, flags, unused, buffer, size):
        buffer.value = self.publisher; return len(self.publisher) + 1

    def admin(self, pointer, subsystem, algorithm, policy, flags):
        self.calls.append(('admin',))
        assert bytes(subsystem).hex() == 'c3e650f7ee38d11185e500c04fc295ee'
        assert algorithm == 'SHA256' and policy is None and flags == 0
        C.cast(pointer, C.POINTER(g.PTR)).contents.value = 999
        return self.acquire_ok

    def hash(self, admin, handle, size, buffer, flags):
        assert admin.value == 999 and flags == 0 and self.handles[handle][0] == g.PATH
        self.calls.append(('hash', buffer is not None))
        C.cast(size, C.POINTER(g.U32)).contents.value = self.hash_size
        if buffer is not None:
            self.hash_calls += 1
            C.memset(buffer, 0x12 if self.changed_hash and self.hash_calls > 1 else 0x11, 32)
        return self.hash_ok

    def enumerate(self, admin, buf, size, flags, previous):
        self.calls.append(('enumerate',))
        assert bytes(buf) == b'\x11' * 32 and size == 32 and flags == 0 and previous is None
        return 777 if self.catalog_exists else None

    def info(self, handle, pointer, flags):
        self.calls.append(('info',))
        assert handle == 777 and flags == 0
        C.cast(pointer, C.POINTER(g.CatalogInfo)).contents.path = self.catalog_path
        return self.info_ok

    def release_catalog(self, admin, selected, flags):
        self.calls.append(('release_catalog',)); assert selected == 777 and flags == 0
        return self.release_ok

    def release_admin(self, admin, flags):
        self.calls.append(('release_admin',)); assert admin.value == 999 and flags == 0
        return self.release_ok

    def invoke(self, body=None):
        bound = None; error = None
        with patch.object(g, '_api', side_effect=lambda lib, name, *a: self.api[name]), \
             patch.object(g, 'Native', return_value=self.native):
            try:
                with g.PowerShellCustody(g.PATH, time.monotonic() + 20) as bound:
                    if body: body(bound)
            except BaseException as exc: error = exc
        return bound, error, self.native.signature_evidence


class CatalogPolicy(unittest.TestCase):
    def test_held_catalog_member_success_and_handle_lifetime(self):
        h = Harness()
        def body(bound):
            self.assertFalse(h.closed)
            self.assertEqual(bound.executable_record[1], g.PATH)
            self.assertEqual(len(bound.catalog_digests), 1)
            bound.check()
        bound, error, evidence = h.invoke(body)
        self.assertIsNone(error)
        self.assertEqual(evidence['verify']['hex_u32'], '0x800B0100')
        self.assertEqual(evidence['validation_basis'], 'CACHED_MICROSOFT_CATALOG_MEMBER')
        cat = evidence['catalog']
        self.assertTrue(cat['native_checks_returned_zero'])
        self.assertEqual(cat['member_hash'], cat['member_hash_after'])
        self.assertEqual(cat['member_tag'], cat['member_hash'].upper())
        self.assertTrue(cat['admin_released'] and cat['catalog_context_released'])
        self.assertTrue(bound.evidence['handles_closed'])
        self.assertEqual(set(h.closed), set(h.handles))
        self.assertEqual(h.calls.count(('enumerate',)), 1)
        self.assertEqual([r for r in h.calls if r[0] == 'trust'],
            [('trust', 1, 1), ('trust', 2, 1), ('trust', 1, 1), ('trust', 2, 1), ('trust', 1, 2), ('trust', 2, 2)])

    def test_embedded_valid_never_enumerates_or_reads_catalog(self):
        h = Harness();h.result[1] = 0
        _, error, evidence = h.invoke()
        self.assertIsNone(error);self.assertIsNone(evidence['catalog'])
        self.assertNotIn(('admin',), h.calls)
        self.assertEqual(evidence['validation_basis'], 'CACHED_MICROSOFT_EMBEDDED')

    def test_every_other_embedded_failure_refuses_catalog(self):
        for status in (1, -1, C.c_int32(0x800B0109).value, C.c_int32(0x80092013).value):
            h=Harness();h.result[1]=status
            with self.subTest(status=status):
                _, error, evidence=h.invoke()
                self.assertIsInstance(error,g.CustodyError)
                self.assertIsNone(evidence['catalog']);self.assertNotIn(('admin',),h.calls)

    def test_embedded_close_failure_does_not_allow_catalog(self):
        h=Harness();h.close_result=1
        _,error,evidence=h.invoke()
        self.assertIsInstance(error,g.CustodyError);self.assertIsNone(evidence['catalog'])
        self.assertNotIn(('admin',),h.calls)

    def test_catalog_absent_preserves_embedded_failure_and_native_hash_read(self):
        h=Harness();h.catalog_exists=False
        _,error,evidence=h.invoke()
        self.assertEqual(str(error),'system_executable_catalog_not_found_sha256')
        self.assertEqual(evidence['verify']['hex_u32'],'0x800B0100')
        self.assertTrue(evidence['catalog']['member_hash_native_read_attempted'])
        self.assertTrue(error.system_executable_diagnostics['native_member_hash_read_attempted'])
        self.assertTrue(error.system_executable_diagnostics['content_read'])
        self.assertTrue(error.system_executable_diagnostics['content_read_attempted'])
        self.assertEqual(error.system_executable_diagnostics['content_read_basis'],'NATIVE_CATALOG_MEMBER_HASH_ONLY')
        self.assertFalse(error.system_executable_diagnostics['raw_content_exported'])
        self.assertEqual(h.digest_calls,0)

    def test_untrusted_catalog_and_membership_nonzero_both_refused(self):
        for index in (2,3):
            for status in (1,-1,C.c_int32(0x800B0109).value):
                h=Harness();h.result[index]=status
                with self.subTest(index=index,status=status):
                    _,error,evidence=h.invoke()
                    self.assertIsInstance(error,g.CustodyError)
                    self.assertFalse(evidence['catalog']['native_checks_returned_zero'])
                    self.assertTrue(evidence['catalog']['admin_released'])

    def test_non_microsoft_publisher_refused(self):
        h=Harness();h.publisher='Synthetic untrusted publisher'
        _,error,evidence=h.invoke()
        self.assertEqual(str(error),'system_executable_publisher_rejected')
        self.assertFalse(evidence['catalog']['catalog_file_trust']['publisher_allowed'])

    def test_path_escape_alias_ads_other_store_or_extra_depth_rejected(self):
        for path in (r'C:\temp\x.cat',CAT+':stream',CAT.replace('CatRoot','CatRoot2'),
                CAT.replace('synthetic-os.cat','sub\\x.cat'),CAT.replace('synthetic-os.cat','..\\x.cat'),
                '\\\\?\\'+CAT,CAT.replace('synthetic-os.cat','x..cat')):
            h=Harness();h.catalog_path=path
            with self.subTest(path=path):
                _,error,evidence=h.invoke()
                self.assertEqual(str(error),'system_executable_catalog_path_rejected')
                self.assertFalse(any(p[0] == path for p in h.handles.values()))

    def test_hash_and_acl_drift_after_member_verification_refuse(self):
        for reason in ('hash','acl','bytes'):
            h=Harness()
            h.api_mutate=lambda: setattr(h,{'hash':'changed_hash','acl':'changed_acl','bytes':'changed_catalog'}[reason],True)
            with self.subTest(reason=reason):
                _,error,evidence=h.invoke()
                self.assertIsInstance(error,g.CustodyError)
                self.assertFalse(evidence['catalog']['native_checks_returned_zero'])

    def test_catalog_mutation_during_use_rejected(self):
        h=Harness()
        _,error,_=h.invoke(lambda bound:setattr(h,'changed_catalog',True))
        self.assertEqual(str(error),'system_executable_catalog_bytes_changed')
        self.assertEqual(set(h.closed),set(h.handles))

    def test_first_cancel_survives_trust_close_and_catalog_cleanup(self):
        h=Harness();primary=KeyboardInterrupt('synthetic first')
        h.primary=primary;h.api_mutate=None
        # Only on member CLOSE, to avoid failing before catalog discovery.
        original=h.verify
        def verify(*a):
            d=C.cast(a[2],C.POINTER(g.TrustData)).contents
            if d.choice==2 and d.action==2:raise SystemExit(73)
            return original(*a)
        h.api['WinVerifyTrust']=verify;h.release_ok=False
        _,error,evidence=h.invoke()
        self.assertIs(error,primary)
        self.assertEqual(evidence['catalog']['catalog_member_trust']['close_exception_type'],'SystemExit')
        self.assertEqual(len(evidence['catalog']['cleanup_errors']),2)
        self.assertEqual(set(h.closed),set(h.handles))

    def test_cleanup_failure_cannot_return_success(self):
        h=Harness();h.release_ok=False
        _,error,evidence=h.invoke()
        self.assertEqual(str(error),'system_executable_catalog_cleanup_failed')
        self.assertFalse(evidence['catalog']['native_checks_returned_zero'])
        self.assertEqual(h.calls[-2:],[('release_catalog',),('release_admin',)])

    def test_bad_native_hash_size_or_failed_api_refused(self):
        for field,value in (('hash_size',20),('hash_ok',False),('acquire_ok',False),('info_ok',False),('seek_ok',False)):
            h=Harness();setattr(h,field,value)
            with self.subTest(field=field):
                _,error,evidence=h.invoke()
                self.assertIsInstance(error,g.CustodyError)
                self.assertFalse(evidence['catalog']['native_checks_returned_zero'])

    def test_native_acquire_catalog_is_read_share_only(self):
        native=g.Native.__new__(g.Native);native.open=Mock(return_value=123)
        self.assertEqual(native.acquire(CAT),123)
        self.assertEqual(native.open.call_args.args[2],1)
        self.assertTrue(native.open.call_args.args[5]&0x00200000)

    def test_catalog_boundary_acl_size_and_reparse_are_not_exempt(self):
        for kind in ('acl','size','reparse'):
            h=Harness()
            if kind=='acl':
                original=h.native.acl
                def acl(handle):
                    if h.handles[handle][0]==CAT:g.validate_acl('S-1-5-18',[(0,0,2,'S-1-1-0')])
                    return original(handle)
                h.native.acl=acl
            else:
                original=h.native.identity
                def identity(handle,path,directory=False):
                    row=original(handle,path,directory)
                    if path==CAT:
                        if kind=='reparse':g.need(False,'reparse_or_type')
                        row=row[:3]+(17*1024*1024,)+row[4:]
                    return row
                h.native.identity=identity
            with self.subTest(kind=kind):
                _,error,evidence=h.invoke();self.assertIsInstance(error,g.CustodyError)
                self.assertFalse(evidence['catalog']['native_checks_returned_zero'])
                self.assertEqual(set(h.closed),set(h.handles))

    def test_fixed_windows_abi_layout(self):
        self.assertEqual(C.sizeof(g.TrustFile),32)
        self.assertEqual(C.sizeof(g.TrustData),88)
        self.assertEqual(C.sizeof(g.TrustCatalog),72)
        self.assertEqual(g.TrustCatalog.admin.offset,64)
        # Windows wchar=2 is a native qualification precondition, not Linux evidence.
        class WindowsCatalogInfo(C.Structure):
            _fields_=[('size',g.U32),('path',g.U16*260)]
        self.assertEqual(C.sizeof(WindowsCatalogInfo),524)

    def test_rejected_catalog_cannot_start_query(self):
        h=Harness();h.catalog_exists=False;evidence={}
        with patch.object(g,'_api',side_effect=lambda lib,name,*a:h.api[name]), \
             patch.object(g,'Native',return_value=h.native),patch.object(maintenance,'ProcessScope') as job:
            with self.assertRaisesRegex(g.CustodyError,'catalog_not_found_sha256'):
                maintenance._execute_query(time.monotonic()+20,evidence)
        job.assert_not_called()
        self.assertFalse(evidence['query_run']['validation']['query_process_started'])
        self.assertEqual(evidence['failure_stage'],'FIXED_EXECUTABLE_NATIVE_CUSTODY')
        self.assertTrue(evidence['system_executable_custody']['handles_closed'])


if __name__=='__main__':unittest.main(verbosity=2)
