import importlib.util
import json
from pathlib import Path
import unittest

P = Path(__file__).parent
spec = importlib.util.spec_from_file_location('launch', P / 'launch_attended_review.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class LaunchTests(unittest.TestCase):
    def test_timeout_and_denial_stop(self):
        for d in ({'status':'blocked'}, {'error':'BLOCKED: user denied'},
                  {'error':'BLOCKED: Command timed out without user response.'}):
            self.assertTrue(m.blocked(json.dumps(d)))

    def test_success_not_approval(self):
        self.assertFalse(m.blocked(json.dumps({'exit_code':0,'output':'ok'})))
        self.assertFalse(m.blocked('invalid probe is not a successful approval'))

    def test_no_resume_or_approval_override(self):
        args = m.command('deepseek')
        for bad in ('--resume','--continue','--yolo','--accept-hooks','--ignore-rules',
                    '--ignore-user-config','--oneshot','--model','--reasoning'):
            self.assertNotIn(bad,args)
        self.assertEqual(args[args.index('--toolsets')+1], 'terminal')

    def test_unresolved_route_rejected(self):
        for p in ('', 'auto'):
            with self.assertRaises(RuntimeError):
                m.command(p)

    def test_owner_presence_before_ssh(self):
        s=(P/'Open_Hermes_R3_Acceptance.command').read_text()
        self.assertLess(s.index('read -r ready'),s.index('exec ssh'))
        self.assertIn('root@47.239.19.85',s)
        self.assertNotIn('osascript',s)

    def test_parent_never_writes_child_stdin(self):
        s=(P/'launch_attended_review.py').read_text()
        self.assertIn('subprocess.Popen(argv, cwd=',s)
        for bad in ('stdin=','child.stdin','sendline(', 'communicate(input=', 'pty.spawn'):
            self.assertNotIn(bad,s)
        self.assertIn('ATTEMPT_ALREADY_STARTED_NO_AUTOMATIC_RETRY',s)


if __name__=='__main__':
    unittest.main()
