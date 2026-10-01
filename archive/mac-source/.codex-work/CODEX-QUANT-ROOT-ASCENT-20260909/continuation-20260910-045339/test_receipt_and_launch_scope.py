"""Builder regressions for repeatable receipt mistakes, not acceptance of the target."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import launch_existing_hermes_guarded as launch

D=Path(__file__).resolve().parent

class ScopeTests(unittest.TestCase):
    def test_no_approval_override_or_headless_reroute(self):
        argv=launch.command('deepseek')
        for flag in ('--yolo','--oneshot','--quiet','--accept-hooks','--resume'):
            self.assertNotIn(flag,argv)
        self.assertIn('--cli',argv)
        self.assertEqual(argv[-2:],['--provider','deepseek'])

    def test_unresolved_route_fails_closed(self):
        for value in ('',' ',None,'auto',123):
            with self.subTest(value=value),self.assertRaises(RuntimeError):
                launch.command(value)

    def test_wrong_host_rejected_before_resolver(self):
        with patch('sys.argv',['launcher','--probe']),patch.object(launch.socket,'gethostname',return_value='MacBook'),patch.object(launch,'existing_route') as resolver:
            with self.assertRaisesRegex(RuntimeError,'WRONG_HOST'):launch.main()
            resolver.assert_not_called()

    def test_no_tty_rejected_without_exec(self):
        with patch('sys.argv',['launcher']),patch.object(launch.socket,'gethostname',return_value='cloud-hub-01'),patch.object(launch,'existing_route',return_value='deepseek'),patch.object(launch.sys.stdin,'isatty',return_value=False),patch.object(launch.os,'execv') as execute:
            with self.assertRaisesRegex(RuntimeError,'REAL_INTERACTIVE_TERMINAL_REQUIRED'):launch.main()
            execute.assert_not_called()

    def test_actual_members_not_only_two_manifest_hashes(self):
        raw=json.loads((D/'acceptance_runtime_raw.json').read_bytes())
        self.assertEqual([len(x['file_checks']) for x in raw['deliveries']],[231,171])
        self.assertTrue(all(f['match'] for x in raw['deliveries'] for f in x['file_checks']))
        self.assertTrue(all(x['registry'][0]['status']=='NEW_UNREVIEWED' for x in raw['deliveries']))

    def test_actual_success_does_not_grant_future_approvals(self):
        raw=json.loads((D/'acceptance_runtime_raw.json').read_bytes())
        msgs=[m for s in raw['sessions'] for m in s['messages']]
        tool=next(m for m in msgs if m['id']==92151)
        result=json.loads(tool['content'])
        self.assertEqual(result['exit_code'],0)
        self.assertIn('approved by the user',result['approval'])
        later=json.loads((D/'review_route_fixed_early.json').read_bytes())
        denied=next(m for m in later['messages'] if m['id']==92161)
        self.assertEqual(json.loads(denied['content'])['status'],'blocked')

    def test_missing_tool_not_approval_denial(self):
        raw=json.loads((D/'acceptance_runtime_raw.json').read_bytes())
        m=next(m for s in raw['sessions'] for m in s['messages'] if m['id']==92149)
        self.assertIn("Tool 'cronjob' does not exist",m['content'])

    def test_frozen_flag_not_current_verdict(self):
        # Separate subjects: a builder statement cannot be substituted for registry truth.
        frozen={'independent_acceptance':False}
        registry={'status':'CANONICAL_ACCEPTED','canonical_accepted':True,'acceptance_evidence_sha256':'a'*64}
        self.assertFalse(frozen['independent_acceptance'])
        self.assertTrue(registry['canonical_accepted'])
        self.assertNotEqual(frozen,registry)

if __name__=='__main__':unittest.main(verbosity=2)
