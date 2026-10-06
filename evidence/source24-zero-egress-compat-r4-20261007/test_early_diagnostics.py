"""Only new early-receipt/gateway edges; no SDK/namespace/Provider/host signals."""
import ast
import errno
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import inspect_child as child

HERE=Path(__file__).resolve().parent
CANARY='SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL'
HOME='/opt/quant-fabric/09_configs/hermes'


class EarlyDiagnostics(unittest.TestCase):
    def run_early(self,statement):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'output';out.mkdir();retained=root/'retained-originals';retained.mkdir(mode=0o700)
            # An unqualified directory may contain arbitrary pre-existing raw.
            # No session/read/write must be attempted via these files.
            (out/'native-start.json').write_text(json.dumps({'session_id':CANARY,'task_id':'t_9174d027',
                'target_sha256':'33db54277c81b9443e89a298f97ff1a58b2f4562b06c4dfba9dff412f70b3e92'}))
            (out/'bootstrap-stderr.raw').write_text(CANARY)
            before={p.name:p.read_bytes() for p in out.iterdir()}
            (root/'binding.json').write_text(json.dumps({'stage':d}))
            script="""import inspect_child as child
def check(c):
    child.mark('SOURCE_READONLY')
    STATEMENT
child.check_os=check
child.inspect=lambda *a: (_ for _ in ()).throw(AssertionError('SDK_MUST_NOT_RUN'))
raise SystemExit(child.main())
""".replace('STATEMENT',statement)
            run=subprocess.run([sys.executable,'-B','-c',script,str(root/'binding.json')],cwd=HERE,
                capture_output=True,timeout=5)
            self.assertEqual(run.returncode,2);self.assertEqual(run.stderr,b'')
            self.assertNotIn(CANARY.encode(),run.stdout)
            frame=json.loads(run.stdout);self.assertEqual(frame['type'],'qualification_result')
            self.assertEqual(frame['status'],'HELD');self.assertNotIn('session_id',frame)
            self.assertFalse(frame['os_boundary_verified']);self.assertFalse(frame['artifact_retention_complete'])
            self.assertEqual(frame['raw_evidence_status'],'NOT_ATTEMPTED_UNVERIFIED_BOUNDARY')
            self.assertEqual(list(retained.iterdir()),[])
            self.assertEqual(before,{p.name:p.read_bytes() for p in out.iterdir()})
            return frame

    def test_known_requirement_has_static_check_id_without_path_or_raw(self):
        f=self.run_early("child.require(False,'source_or_board_not_readonly:SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL')")
        self.assertEqual(f['failure_diagnostic'],dict(phase='OS_BOUNDARY',check_group='SOURCE_READONLY',
            check_id='source_or_board_not_readonly',error_class='InspectionBoundaryError',errno=None))

    def test_os_exception_keeps_class_errno_but_never_message_or_filename(self):
        f=self.run_early("raise PermissionError(13,'SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL','SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL')")
        d=f['failure_diagnostic'];self.assertEqual(d['error_class'],'PermissionError');self.assertEqual(d['errno'],errno.EACCES)
        self.assertEqual(d['check_id'],'UNCLASSIFIED_EXCEPTION')

    def test_unknown_requirement_is_not_forged_as_an_existing_known_check(self):
        f=self.run_early("child.require(False,'SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL')")
        self.assertEqual(f['failure_diagnostic']['check_id'],'UNCLASSIFIED_REQUIREMENT')

    def test_public_diagnostic_has_exact_enum_fields_only(self):
        f=child.public_frame(dict(type='qualification_result',status='HELD',failure_diagnostic={
            'phase':CANARY,'check_group':CANARY,'check_id':CANARY,'error_class':CANARY,'errno':True,
            'message':CANARY,'path':CANARY}))
        self.assertNotIn(CANARY,json.dumps(f));self.assertIsNone(f['failure_diagnostic']['errno'])
        self.assertEqual(f['failure_diagnostic']['error_class'],'OTHER_EXCEPTION')

    def test_actual_gateway_object_contract_with_unrelated_fields(self):
        role={'pid':2237631,'home':HOME}
        raw=json.dumps({'pid':2237631,'hermes_home':HOME,'unrelated_metadata':CANARY}).encode()
        self.assertEqual(child.gateway_identity(raw,role,HOME),{'pid':2237631,'home_bound':True})

    def test_gateway_wrong_type_pid_home_duplicate_or_old_integer_is_held(self):
        role={'pid':2237631,'home':HOME}
        cases=[b'2237631',b'{"pid":true,"hermes_home":"'+HOME.encode()+b'"}',
               json.dumps({'pid':2237632,'hermes_home':HOME}).encode(),
               json.dumps({'pid':2237631,'hermes_home':'/tmp/SYNTHETIC_WRONG_HOME'}).encode(),
               b'{"pid":2237631,"pid":2237631,"hermes_home":"'+HOME.encode()+b'"}',
               b'x'*4097]
        for raw in cases:
            with self.subTest(raw_size=len(raw)),self.assertRaises(ValueError):child.gateway_identity(raw,role,HOME)

    def test_frozen_signal_namespace_and_session_functions_are_unchanged(self):
        r3=Path('/workspace/source24-zero-egress-compat-r3-20261007')
        self.assertEqual((HERE/'namespace_profile.py').read_bytes(),(r3/'namespace_profile.py').read_bytes())
        def funcs(p):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_bytes()).body if isinstance(n,ast.FunctionDef)}
        a,b=funcs(r3/'inspect_child.py'),funcs(HERE/'inspect_child.py')
        for n in ('signal_boundary','terminal','artifacts','original_streams'):
            self.assertEqual(a[n],b[n],n)


if __name__=='__main__':unittest.main(verbosity=2)
