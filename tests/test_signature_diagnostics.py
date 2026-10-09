"""Native API doubles only: no actual Windows signature or query execution."""
import ctypes as C
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime/worker'))
import qf_system_executable_custody as guard
import qf_windows_private_maintenance as maintenance
from test_system_executable_custody import FakeNative


class SignatureDiagnostics(unittest.TestCase):
    def invoke(self, result=0, close=0, publisher='Microsoft Windows', primary=None, secondary=None):
        native = guard.Native.__new__(guard.Native)
        native.trust, native.crypt = object(), object()
        cert = guard.ProviderCert(16, 123)
        signer = guard.ProviderSigner()
        signer.count, signer.chain = 1, C.pointer(cert)
        calls = []
        def verify(hwnd, action, pointer):
            data = C.cast(pointer, C.POINTER(guard.TrustData)).contents
            file = C.cast(data.file, C.POINTER(guard.TrustFile)).contents
            self.assertEqual(file.path, guard.PATH)
            self.assertEqual(file.handle, 123)
            self.assertEqual((data.ui, data.revoke, data.choice, data.flags), (2, 1, 1, 0x3080))
            self.assertEqual(bytes(action).hex(), '6bc5aa0044cdd0118cc200c04fc295ee')
            calls.append(data.action)
            data.state = 1
            error = primary if data.action == 1 else secondary
            if error is not None:
                raise error
            return result if data.action == 1 else close
        def name(cert, kind, flags, unused, text, length):
            text.value = publisher
            return len(publisher) + 1
        functions = {'WinVerifyTrust': verify, 'WTHelperProvDataFromStateData': lambda s: 1,
            'WTHelperGetProvSignerFromChain': lambda *a: C.pointer(signer), 'CertGetNameStringW': name}
        seen = None
        with patch.object(guard, '_api', side_effect=lambda lib, name, *a: functions[name]):
            try:
                returned = native.signature(123)
            except BaseException as exc:
                seen = exc; returned = None
        self.assertEqual(calls, [1, 2])
        return native.signature_evidence, seen, returned

    def test_only_zero_accepts_including_positive_nonzero(self):
        for value in (0, 1, -1, C.c_int32(0x800B0100).value,
                      C.c_int32(0x800B0109).value, C.c_int32(0x80092013).value):
            with self.subTest(value=value):
                evidence, error, returned = self.invoke(result=value)
                self.assertEqual(error is None, value == 0)
                self.assertEqual(evidence['verify']['long_signed'], value)
                self.assertEqual(evidence['verify']['hex_u32'], f'0x{value & 0xffffffff:08X}')
                self.assertTrue(evidence['close']['accepted'])
                self.assertEqual(returned, 'Microsoft Windows' if value == 0 else None)

    def test_returned_status_not_supplementary_last_error(self):
        with patch.object(C, 'set_last_error', create=True) as clear, \
             patch.object(C, 'get_last_error', return_value=1234, create=True):
            evidence, error, _ = self.invoke()
        self.assertIsNone(error)
        self.assertEqual(evidence['verify']['last_error_supplementary'], 1234)
        self.assertEqual(clear.call_count, 2)

    def test_first_native_exception_identity_survives_secondary_cancel(self):
        first = KeyboardInterrupt('synthetic first')
        evidence, seen, _ = self.invoke(primary=first, secondary=SystemExit(73))
        self.assertIs(seen, first)
        self.assertIsNone(evidence['verify'])
        self.assertIsNone(evidence['close'])
        self.assertEqual(evidence['close_exception_type'], 'SystemExit')

    def test_rejected_signature_is_not_overwritten_by_close_failure(self):
        evidence, error, _ = self.invoke(result=-1, close=-2)
        self.assertEqual(str(error), 'system_executable_offline_signature_rejected')
        self.assertEqual(evidence['close']['long_signed'], -2)
        self.assertEqual(evidence['close_exception_type'], 'CustodyError')

    def test_close_failure_alone_refuses(self):
        evidence, error, _ = self.invoke(close=1)
        self.assertEqual(str(error), 'system_executable_signature_cleanup_failed')
        self.assertTrue(evidence['verify']['accepted'])
        self.assertFalse(evidence['close']['accepted'])

    def test_non_microsoft_publisher_refused_without_raw_name(self):
        evidence, error, _ = self.invoke(publisher='Synthetic untrusted publisher')
        self.assertEqual(str(error), 'system_executable_publisher_rejected')
        self.assertFalse(evidence['publisher_allowed'])
        self.assertNotIn('Synthetic untrusted publisher', json.dumps(evidence))

    def test_x64_fixed_width_structure_layout(self):
        self.assertEqual(C.sizeof(guard.TrustFile), 32)
        self.assertEqual(C.sizeof(guard.TrustData), 88)
        self.assertEqual(guard.TrustData.state.offset, 56)
        self.assertEqual(guard.TrustData.flags.offset, 72)

    def test_failed_enter_propagates_actual_bound_diagnostic_and_never_launches(self):
        fake = FakeNative()
        native_evidence, rejection, _ = self.invoke(result=C.c_int32(0x800B0109).value)
        fake.signature_evidence = native_evidence
        fake.signature = Mock(side_effect=rejection)
        fake.digest = Mock(side_effect=AssertionError('must not read rejected body'))
        evidence = {}
        with patch.object(guard, 'Native', return_value=fake), patch.object(maintenance, 'ProcessScope') as job:
            try:
                maintenance._execute_query(time.monotonic() + 10, evidence)
            except guard.CustodyError as seen:
                self.assertIs(seen, rejection)
            else:
                self.fail('expected refusal')
        bound = evidence['system_executable_custody']
        self.assertEqual(bound['signature_diagnostic'], native_evidence)
        self.assertEqual(bound['held_file_identity'][4], 2)
        self.assertEqual(len(bound['acl_sha256']), 64)
        self.assertFalse(bound['content_read_attempted'])
        self.assertIsNone(bound['sha256'])
        self.assertTrue(bound['handles_closed'])
        self.assertFalse(evidence['query_run']['validation']['query_process_started'])
        self.assertEqual(evidence['failure_stage'], 'FIXED_EXECUTABLE_NATIVE_CUSTODY')
        fake.digest.assert_not_called(); job.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
