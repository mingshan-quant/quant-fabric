"""Only the two newly reported edges; synthetic data, no SDK/systemd/signals."""
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

import inspect_child as child
import namespace_profile as profile

CANARY = 'SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL'


class FakeSyscalls:
    def __init__(self, bad=None, error=errno.ENOSYS): self.seen=[]; self.bad=bad; self.error=error
    def syscall(self, number, *args):
        n=number.value; values=tuple(v.value for v in args); self.seen.append((n,values))
        ctypes.set_errno(self.error if n == self.bad else errno.EPERM)
        return -1


class IndependentBoundaries(unittest.TestCase):
    def test_queued_signal_filters_and_private_retention_plan(self):
        c=dict(stage='/tmp/qf-source24-zero-egress-synthetic',real_home=str(profile.HOME),
               timeout_seconds=25,deadline_monotonic=time.monotonic()+25,
               child={'path':'/tmp/candidate/inspect_child.py'},
               sources={'sdk':{'path':'/tmp/r3/sdk_call.py'},'guard':{'path':'/tmp/guard/outbound_budget.py'}},
               materials={k:{'path':'/tmp/materials/'+k} for k in ('body','target','candidate','accepted_wrapper')})
        argv=profile.argv_for(c)
        policy=next(x for x in argv if x.startswith('--property=SystemCallFilter='))
        for name in ('kill','tkill','tgkill','pidfd_send_signal','rt_sigqueueinfo','rt_tgsigqueueinfo'):
            self.assertIn(name,policy.split())
        self.assertIn(c['stage']+'/retained-originals',next(x for x in argv if x.startswith('--property=BindPaths=')))
        self.assertIn(c['stage']+'/output:size=8M',next(x for x in argv if x.startswith('--property=TemporaryFileSystem=')))

    def test_effective_signal_probes_deliver_nothing(self):
        fake=FakeSyscalls(); result=child.signal_boundary(fake,'x86_64')
        self.assertEqual([n for n,_ in fake.seen],[62,200,234,424,129,297])
        self.assertEqual(len(result),6)
        for row in result: self.assertEqual(row['signal_number'],0); self.assertIs(row['signal_delivered'],False)
        self.assertEqual(fake.seen[-1][1][-2:],(0,0))

    def test_missing_or_unfiltered_signal_syscall_is_held(self):
        for n in (129,297):
            for error in (errno.ENOSYS,errno.EFAULT,errno.EINVAL):
                with self.subTest(n=n,error=error), self.assertRaisesRegex(ValueError,'signal_filter_not_effective'):
                    child.signal_boundary(FakeSyscalls(n,error),'x86_64')
        with self.assertRaisesRegex(ValueError,'unqualified_signal_architecture'):
            child.signal_boundary(FakeSyscalls(),'aarch64')

    def test_raw_canary_retained_locally_not_encoded_or_named_outward(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); out=root/'output'; out.mkdir(); retained=root/'retained'; retained.mkdir(mode=0o700)
            raw=CANARY.encode(); (out/(CANARY+'.raw')).write_bytes(raw)
            rows=child.artifacts(out,retained)
            self.assertNotIn(CANARY,json.dumps(rows)); self.assertNotIn('bytes_b64',json.dumps(rows))
            self.assertEqual((retained/'artifact-00.raw').read_bytes(),raw)
            self.assertEqual(rows[0]['sha256'],hashlib.sha256(raw).hexdigest())
            self.assertEqual((retained/'artifact-00.raw').stat().st_mode & 0o777,0o600)
            self.assertIn(CANARY,(retained/'private-index.json').read_text())

    def test_unknown_fields_and_warning_exception_values_never_escape(self):
        v=dict(type='qualification_result',status='HELD',reason=CANARY,error_class=CANARY,
               request_observation={'secret':CANARY},warning=CANARY,artifacts=[])
        public=child.public_frame(v)
        self.assertNotIn(CANARY,json.dumps(public)); self.assertIs(public['raw_contents_exported'],False)
        self.assertEqual(public['diagnostic'],'LOCAL_ORIGINALS_REQUIRE_REVIEW')
        with self.assertRaisesRegex(ValueError,'public_frame_type'):
            child.public_frame(dict(type='qualification_artifact',bytes_b64=CANARY))

    def test_oversize_and_symlink_originals_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); out=root/'output'; out.mkdir(); retained=root/'retained'; retained.mkdir(mode=0o700)
            (out/'oversize').write_bytes(b'x'*1048577)
            with self.assertRaisesRegex(ValueError,'artifact_bound'):child.artifacts(out,retained)
            (out/'oversize').unlink(); (out/'alias').symlink_to(root/'outside')
            with self.assertRaisesRegex(ValueError,'unexpected_output_type'):child.artifacts(out,retained)

    def test_whole_main_preserves_native_stderr_and_warnings_without_export(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'output').mkdir(); (root/'retained-originals').mkdir(mode=0o700)
            (root/'binding.json').write_text(json.dumps({'stage':d}))
            code='''import json,logging,os,sys,warnings
from pathlib import Path
import inspect_child as child
logging.basicConfig(level=logging.WARNING)
child.check_os=lambda c: {}
def inspect(c,out,checked):
    print('SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL')
    os.write(1,b'SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL-native-out')
    os.write(2,b'SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL-native-err')
    sys.__stdout__.write('SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL-buffered-out')
    logging.warning('SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL-warning')
    warnings.warn('SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL-python-warning')
    raise ValueError('zero_egress_inspection:SYNTHETIC_SECRET_CANARY_NOT_A_CREDENTIAL')
child.inspect=inspect
raise SystemExit(child.main())
'''
            run=subprocess.run([sys.executable,'-B','-c',code,str(root/'binding.json')],
                               cwd=Path(__file__).parent,capture_output=True,timeout=5)
            self.assertEqual(run.returncode,2)
            self.assertNotIn(CANARY.encode(),run.stdout); self.assertEqual(run.stderr,b'')
            frame=json.loads(run.stdout)
            self.assertEqual(frame['status'],'HELD'); self.assertTrue(frame['artifact_retention_complete'])
            self.assertEqual(frame['logging_warning_count'],1); self.assertEqual(frame['python_warning_count'],1)
            self.assertNotIn('session_id',frame)
            self.assertIn(CANARY,(root/'retained-originals/live-bootstrap-stderr.raw').read_text())
            originals=json.loads((root/'retained-originals/private-index.json').read_text())
            warnings_row=next(r for r in originals if r['original_name']=='warnings-original.json')
            self.assertIn(CANARY,(root/'retained-originals'/warnings_row['local_file']).read_text())


if __name__=='__main__':unittest.main(verbosity=2)
