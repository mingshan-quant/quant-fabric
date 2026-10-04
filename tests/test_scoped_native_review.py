"""Isolated launch and replay tests; never run Hermes or touch the Hub."""
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC=importlib.util.spec_from_file_location('scoped_review',Path(__file__).parents[1]/'tools/launch_scoped_native_review.py')
R=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(R)

class ScopedReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name).resolve()
        self.base=self.root/'04_reports/review'
        self.base.mkdir(parents=True)
        self.capture=self.root/'capture.py'
        self.capture.write_bytes(b'isolated capture fixture\n')
        self.resource={'issuer':'BUILDER_DISPATCH_CONFIGURATION_NOT_HERMES_GOVERNANCE_GRANT',
            'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
            'limits':dict(native_sessions=1,max_turns=24,run_seconds=300,capture_timeout_seconds=330,
                memory_mib=768,cpu_quota_percent=40,parallel=1,automatic_retries=0,
                economic_runs=0,Worker_runs=0,new_external_paid_services=0)}
        self.write_resource()
        (self.base/'review-request.txt').write_text('Isolated review fixture, not a production request.')
        self.patches=[patch.object(R,'ROOT',self.root),patch.object(R,'CAPTURE',self.capture),
                      patch.object(R,'CAPTURE_SHA',hashlib.sha256(self.capture.read_bytes()).hexdigest())]
        for p in self.patches:p.start()

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()

    def write_resource(self):
        (self.base/'review-resource.json').write_text(json.dumps(self.resource))

    def launch(self):
        with patch('sys.argv',['launch','--directory',str(self.base)]):
            return R.main()

    def test_native_once_and_replay_does_not_execute(self):
        with patch.object(R.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'ok','')) as run:
            self.assertEqual(self.launch(),0)
            self.assertEqual(self.launch(),0)
        self.assertEqual(run.call_count,1)
        args=run.call_args.args[0]
        self.assertIn('--property=ProtectSystem=strict',args)
        self.assertIn('--property=ProtectHome=yes',args)
        self.assertIn('--property=MemoryMax=768M',args)
        self.assertEqual(args[args.index('--max-turns')+1],'24')
        env=args.index('/usr/bin/env')
        self.assertEqual(args[env+1:env+5],['-u','HERMES_YOLO','-u','HERMES_ACCEPT_HOOKS'])
        self.assertFalse(any('HERMES_YOLO=' in a for a in args))
        self.assertFalse(any('/15_hub_acceptance' in a for a in args))

    def test_expired_resource_never_creates_intent(self):
        self.resource['expires_at']='2020-01-01T00:00:00+00:00'
        self.write_resource()
        with patch.object(R.subprocess,'run') as run,self.assertRaisesRegex(ValueError,'expired'):
            self.launch()
        run.assert_not_called()
        self.assertFalse((self.base/'native-review/dispatch-intent.json').exists())

    def test_timeout_preserves_intent_without_retry(self):
        with patch.object(R.subprocess,'run',side_effect=subprocess.TimeoutExpired('fixture',1)) as run:
            with self.assertRaises(subprocess.TimeoutExpired):self.launch()
            self.assertEqual(self.launch(),0)
        self.assertEqual(run.call_count,1)
        self.assertTrue((self.base/'native-review/dispatch-intent.json').exists())

    def test_changed_request_cannot_reuse_intent(self):
        with patch.object(R.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','failure')) as run:
            self.assertEqual(self.launch(),1)
            (self.base/'review-request.txt').write_text('different fixture')
            with self.assertRaisesRegex(ValueError,'identity_conflict'):self.launch()
        self.assertEqual(run.call_count,1)

    def test_expanded_budget_fails_closed(self):
        self.resource['limits']['economic_runs']=1
        self.write_resource()
        with patch.object(R.subprocess,'run') as run,self.assertRaisesRegex(ValueError,'bounded_review_resource'):
            self.launch()
        run.assert_not_called()

    def test_wrong_capture_fails_before_intent(self):
        self.capture.write_bytes(b'mutated fixture')
        with patch.object(R.subprocess,'run') as run,self.assertRaisesRegex(ValueError,'capture_identity'):
            self.launch()
        run.assert_not_called()

    def test_symlink_directory_rejected(self):
        alias=self.root/'04_reports/alias'
        alias.symlink_to(self.base,target_is_directory=True)
        with patch('sys.argv',['launch','--directory',str(alias)]),self.assertRaisesRegex(ValueError,'scoped_report_directory'):
            R.main()

if __name__=='__main__':unittest.main()
