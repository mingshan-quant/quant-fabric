"""Synthetic policy/native-adapter doubles. Never launch PowerShell or network."""
import copy
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime/worker'))
import qf_system_executable_custody as guard
import qf_windows_private_maintenance as maintenance
import qf_worker_lifecycle as custody


class FakeNative:
    def __init__(self):
        self.handles, self.closed, self.next = {}, [], 0
        self.changed = False
        self.bad_signature = False
        self.links = 2

    def acquire(self, path, directory=False):
        self.next += 1
        self.handles[self.next] = (path, directory)
        return self.next

    def close(self, handle):
        self.closed.append(handle)
        return True

    def identity(self, handle, path, directory=False):
        guard.need(self.handles[handle] == (path, directory), 'resolved_path_mismatch')
        return (1, 0, handle + int(self.changed), 495616, self.links, (0, 1), 16 if directory else 0)

    def acl(self, handle):
        value = ('S-1-5-18', [(0, 0, guard.WRITE, 'S-1-5-18')])
        guard.validate_acl(*value)
        return value

    def signature(self, handle):
        guard.need(not self.bad_signature, 'offline_signature_rejected')
        return 'Microsoft Windows'

    def digest(self, handle, deadline):
        return 'a' * 64, 495616


class PolicyTests(unittest.TestCase):
    def test_real_signature_adapter_requires_cached_valid_microsoft_and_closes_state(self):
        cert = guard.ProviderCert(16, 123)
        signer = guard.ProviderSigner()
        signer.count, signer.chain = 1, guard.C.pointer(cert)
        for result, publisher, accepted in [(0, 'Microsoft Windows', True),
            (0, 'Other Publisher', False), (-1, 'Microsoft Windows', False)]:
            calls = []
            def verify(hwnd, action, ptr):
                data = guard.C.cast(ptr, guard.C.POINTER(guard.TrustData)).contents
                calls.append(data.action)
                self.assertEqual(data.ui, 2)
                self.assertEqual(data.flags & 0x1000, 0x1000)
                self.assertEqual(data.revoke, 1)
                data.state = 1
                return result if data.action == 1 else 0
            def get_name(certptr, kind, flags, ignored, buffer, size):
                buffer.value = publisher
                return len(publisher) + 1
            functions = {'WinVerifyTrust': verify, 'WTHelperProvDataFromStateData': lambda state: 1,
                'WTHelperGetProvSignerFromChain': lambda *args: guard.C.pointer(signer),
                'CertGetNameStringW': get_name}
            native = guard.Native.__new__(guard.Native)
            native.trust = object(); native.crypt = object()
            with self.subTest(result=result, publisher=publisher), patch.object(guard, '_api', side_effect=lambda lib, name, *args: functions[name]):
                if accepted:
                    self.assertEqual(native.signature(123), publisher)
                else:
                    with self.assertRaises(custody.CustodyError):
                        native.signature(123)
            self.assertEqual(calls, [1, 2])

    def test_real_open_adapter_denies_write_delete_sharing_for_exe(self):
        native = guard.Native.__new__(guard.Native)
        native.open = Mock(return_value=123)
        self.assertEqual(native.acquire(guard.PATH), 123)
        args = native.open.call_args.args
        self.assertEqual(args[2], 1)  # FILE_SHARE_READ only, aliases also held.
        self.assertTrue(args[5] & 0x00200000)  # OPEN_REPARSE_POINT.
        native.open.return_value = guard.C.c_void_p(-1).value
        with self.assertRaisesRegex(custody.CustodyError, 'open_failed'):
            native.acquire(guard.PATH)

    def test_native_handle_close_unknown_cannot_be_success(self):
        fake = FakeNative()
        fake.close = Mock(return_value=False)
        with patch.object(guard, 'Native', return_value=fake), self.assertRaisesRegex(custody.CustodyError, 'handle_cleanup_unknown'):
            with guard.PowerShellCustody(guard.PATH, time.monotonic() + 10) as bound:
                pass
        self.assertFalse(bound.evidence['handles_closed'])
        self.assertTrue(bound.evidence['cleanup_errors'])

    def test_legitimate_two_links_held_through_use(self):
        fake = FakeNative()
        with patch.object(guard, 'Native', return_value=fake):
            with guard.PowerShellCustody(guard.PATH, time.monotonic() + 10) as bound:
                self.assertEqual(bound.evidence['link_count'], 2)
                self.assertEqual(bound.evidence['signature'], 'CACHED_AUTHENTICODE_VALID')
                self.assertFalse(fake.closed)
                bound.check()
        self.assertEqual(set(fake.closed), set(fake.handles))

    def test_other_executable_or_normalized_alias_is_not_exemption(self):
        for path in ('C:\\temp\\powershell.exe', guard.PATH.lower(), guard.PATH + ':other'):
            with self.subTest(path=path), self.assertRaisesRegex(custody.CustodyError, 'fixed_path_required'):
                guard.PowerShellCustody(path, time.monotonic() + 10)

    def test_write_acl_untrusted_and_null_or_unknown_ace_refused(self):
        for owner, aces in [('S-1-1-0', [(0, 0, 1, 'S-1-1-0')]),
            ('S-1-5-18', []), ('S-1-5-18', [(0, 0, 2, 'S-1-1-0')]),
            ('S-1-5-18', [(5, 0, 0, 'S-1-5-18')])]:
            with self.subTest(aces=aces), self.assertRaises(custody.CustodyError):
                guard.validate_acl(owner, aces)

    def test_read_only_users_and_inherit_only_ace_allowed(self):
        guard.validate_acl('S-1-5-18', [(0, 0, 0x120089, 'S-1-1-0'),
            (0, 8, guard.WRITE, 'S-1-3-0'), (1, 0, guard.WRITE, 'S-1-1-0')])

    def test_offline_signature_failure_releases_and_does_not_enter(self):
        fake = FakeNative(); fake.bad_signature = True
        with patch.object(guard, 'Native', return_value=fake), self.assertRaisesRegex(custody.CustodyError, 'offline_signature_rejected'):
            with guard.PowerShellCustody(guard.PATH, time.monotonic() + 10):
                self.fail('no use after rejected signature')
        self.assertEqual(set(fake.closed), set(fake.handles))

    def test_identity_drift_rejects_and_preserves_primary_exception(self):
        fake = FakeNative()
        with patch.object(guard, 'Native', return_value=fake):
            with self.assertRaisesRegex(custody.CustodyError, 'identity_or_acl_changed'):
                with guard.PowerShellCustody(guard.PATH, time.monotonic() + 10):
                    fake.changed = True
        original = KeyboardInterrupt('synthetic-primary')
        fake = FakeNative()
        with patch.object(guard, 'Native', return_value=fake):
            try:
                with guard.PowerShellCustody(guard.PATH, time.monotonic() + 10):
                    fake.changed = True
                    raise original
            except KeyboardInterrupt as seen:
                self.assertIs(seen, original)
        self.assertEqual(set(fake.closed), set(fake.handles))

    def test_deadline_or_acl_drift_fail_closed(self):
        with patch.object(guard, 'Native', return_value=FakeNative()), self.assertRaisesRegex(custody.CustodyError, 'deadline'):
            with guard.PowerShellCustody(guard.PATH, time.monotonic() - 1):
                pass
        fake = FakeNative()
        with patch.object(guard, 'Native', return_value=fake), self.assertRaisesRegex(custody.CustodyError, 'identity_or_acl_changed'):
            with guard.PowerShellCustody(guard.PATH, time.monotonic() + 10):
                fake.acl = lambda h: ('S-1-5-32-544', [(0, 0, guard.WRITE, 'S-1-5-32-544')])

    def test_ordinary_private_file_hardlink_still_refused(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'private.txt'; path.write_bytes(b'synthetic')
            os.link(path, Path(root) / 'alias.txt')
            with self.assertRaisesRegex(custody.CustodyError, 'hardlink_rejected'):
                custody._read(path, 128)

    def test_native_unavailable_not_approved(self):
        if os.name != 'nt':
            with self.assertRaisesRegex(custody.CustodyError, 'native_x64_required'):
                guard.Native()

    def test_rejected_guard_cannot_launch_query(self):
        evidence = {}
        with patch.object(guard, 'Native', side_effect=custody.CustodyError('system_executable_null_dacl')), \
             patch.object(maintenance, 'ProcessScope') as job:
            with self.assertRaises(custody.CustodyError):
                maintenance._execute_query(time.monotonic() + 10, evidence)
        job.assert_not_called()
        self.assertEqual(evidence['query_run']['first_cause'], 'system_executable_null_dacl')

    def test_query_job_and_post_validation_are_inside_held_guard(self):
        fake = FakeNative()
        with tempfile.TemporaryDirectory() as root:
            binary = Path(root) / 'ps.exe'; binary.write_bytes(b'synthetic')
            os.link(binary, Path(root) / 'alias.exe')
            proof = {'platform': 'windows_job', 'tree_exit_confirmed': True,
                'active_processes': 0, 'containment_established': True, 'close_succeeded': True}
            proc = SimpleNamespace(pid=777, returncode=0, poll=lambda: 0,
                stdout=io.BytesIO(b'{}'), stderr=io.BytesIO(b''))
            def launch(*args, **kwargs):
                self.assertFalse(fake.closed)
                self.assertFalse(kwargs['shell'])
                return proc
            def finish(**kwargs):
                self.assertFalse(fake.closed)
                return proof
            job = SimpleNamespace(platform='windows_job', containment_established=True,
                launch=Mock(side_effect=launch), finish=Mock(side_effect=finish))
            evidence = {}
            # Only path token of constructor is substituted; real 2-link stat remains.
            real = guard.PowerShellCustody
            def enter(path, deadline):
                return real(guard.PATH, deadline)
            with patch.object(guard, 'Native', return_value=fake), \
                 patch.object(guard, 'PowerShellCustody', side_effect=enter), \
                 patch.object(maintenance, 'POWERSHELL', binary), \
                 patch.object(maintenance, 'ProcessScope', return_value=job), \
                 patch.object(maintenance, '_snapshot', return_value={'synthetic': True}):
                result = maintenance._execute_query(time.monotonic() + 10, evidence)
            self.assertEqual(result, {'synthetic': True})
            self.assertTrue(evidence['query_run']['validation']['hardlink_exception'])
            job.launch.assert_called_once(); job.finish.assert_called_once()
            self.assertEqual(set(fake.closed), set(fake.handles))


if __name__ == '__main__':
    unittest.main(verbosity=2)
