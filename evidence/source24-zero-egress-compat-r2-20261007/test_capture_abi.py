"""Two affected edges via REAL native capture parser, synthetic SDK-start only."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest

import namespace_profile as profile
import inspect_child as child

CAPTURE = Path('/workspace/engineering-review-receiver-r1/inspection/native_run.py')
CAPTURE_SHA = '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
TASK='t_9174d027'
TARGET='33db54277c81b9443e89a298f97ff1a58b2f4562b06c4dfba9dff412f70b3e92'


def parser():
    assert hashlib.sha256(CAPTURE.read_bytes()).hexdigest() == CAPTURE_SHA
    s=importlib.util.spec_from_file_location('original_capture',CAPTURE);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    return m.Lines(dict(expected_session_id=None,binding=dict(task_id=TASK,source_id=TARGET),
                        limits=dict(max_line=65536,max_events=32)))


class CaptureABI(unittest.TestCase):
    def test_observed_session_matches_real_parser_and_missing_is_not_faked(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d); r=dict(status='INSPECTED_NO_PROVIDER_SEND',provider_calls=0,claim=False,acceptance=False)
            with self.assertRaisesRegex(ValueError,'missing_sdk_session'): child.terminal(r,out)
            start=dict(session_id='SYNTHETIC_SDK_SESSION_NOT_ACCEPTANCE',task_id=TASK,target_sha256=TARGET)
            (out/'native-start.json').write_text(json.dumps(start))
            frame=child.terminal(r,out); p=parser();p.feed((json.dumps(frame)+'\n').encode());p.finish()
            self.assertEqual(p.issues,[]);self.assertEqual(p.result_count,1);self.assertEqual(p.session,start['session_id'])
            (out/'native-start.json').unlink()
            failure=child.terminal(dict(status='HELD',provider_calls=0),out)
            self.assertEqual(failure['type'],'qualification_result');self.assertNotIn('session_id',failure)
            p=parser();p.feed((json.dumps(failure)+'\n').encode());p.finish();self.assertEqual(p.result_count,0)
            start['target_sha256']='f'*64;(out/'native-start.json').write_text(json.dumps(start))
            with self.assertRaisesRegex(ValueError,'start_binding'): child.terminal(r,out)

    def test_os_policy_forbids_cross_process_signals(self):
        c=dict(stage='/tmp/qf-source24-zero-egress-synthetic',real_home='/opt/quant-fabric/09_configs/hermes',
               timeout_seconds=25,deadline_monotonic=time.monotonic()+25,
               child={'path':'/tmp/candidate/inspect_child.py'},
               sources={'sdk':{'path':'/tmp/r3/sdk_call.py'},'guard':{'path':'/tmp/guard/outbound_budget.py'}},
               materials={k:{'path':'/tmp/materials/'+k} for k in ('body','target','candidate','accepted_wrapper')})
        policy=next(x for x in profile.argv_for(c) if x.startswith('--property=SystemCallFilter='))
        for name in ['kill','tkill','tgkill','pidfd_send_signal']:
            self.assertIn(name,policy.split())


if __name__=='__main__':unittest.main(verbosity=2)
