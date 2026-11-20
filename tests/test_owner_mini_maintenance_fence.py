"""Actual CLI dispatch and kernel locks; no Hub, signing or business action."""
import ast
from contextlib import redirect_stdout
import fcntl
import hashlib
import io
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'deploy/owner_r187/OWNER_R187_COORDINATED_ADOPT.py'


class MaintenanceFence(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.lock=self.root/'backup.lock'
        self.lock.touch(mode=0o600)
        self.module=runpy.run_path(str(SOURCE),run_name='readonly_fence_test')
        self.fence=self.module['mini_maintenance_fence']
        self.globals=self.fence.__wrapped__.__globals__
        self.patch=patch.dict(self.globals,MINI_BACKUP_LOCK=self.lock,MINI_SOURCE_MAINTENANCE=None,OUT=self.root)
        self.patch.start();self.addCleanup(self.patch.stop)
        self.cli=ast.parse(SOURCE.read_text()).body[-1]

    def invoke(self,args,adopt):
        ns=dict(self.module,__name__='__main__',sys=SimpleNamespace(argv=['qf-r187-adopt']+args),
                adopt=adopt,precheck=lambda:{'state':'READONLY'},resume_precheck=lambda:{'state':'READONLY'})
        with redirect_stdout(io.StringIO()):
            exec(compile(ast.Module(body=[self.cli],type_ignores=[]),str(SOURCE),'exec'),ns)

    def test_both_owner_mutating_dispatches_stop_before_any_precheck_or_action_when_maintenance_busy(self):
        calls=[]
        with self.lock.open('rb')as maintenance:
            fcntl.flock(maintenance,fcntl.LOCK_EX|fcntl.LOCK_NB)
            for args in ([],['--resume']):
                with self.subTest(args=args),self.assertRaisesRegex(RuntimeError,'BUSY_NO_FINANCIAL_EFFECT'):
                    self.invoke(args,lambda **kw:calls.append(kw))
        self.assertEqual(calls,[])

    def test_owner_holds_shared_inode_through_entire_callback_and_releases_it(self):
        calls=[]
        def action(**kw):
            with self.lock.open('rb')as maintenance:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(maintenance,fcntl.LOCK_EX|fcntl.LOCK_NB)
            calls.append(kw)
        self.invoke([],action);self.invoke(['--resume'],action)
        self.assertEqual(calls,[{},dict(continuation=True)])
        with self.lock.open('rb')as maintenance:fcntl.flock(maintenance,fcntl.LOCK_EX|fcntl.LOCK_NB)

    def test_readonly_dispatch_does_not_wait_for_maintenance_or_mutate(self):
        with self.lock.open('rb')as maintenance:
            fcntl.flock(maintenance,fcntl.LOCK_EX|fcntl.LOCK_NB)
            for args in (['--precheck'],['--resume-precheck']):
                self.invoke(args,lambda **kw:self.fail('readonly branch invoked adoption'))

    def test_released_lock_does_not_clear_unknown_or_changed_maintenance_receipt(self):
        intent=self.root/'EXECUTION_ONCE.json';result=self.root/'RESULT.json'
        # The real original precheck intent is over 2MB: hash it in bounded chunks.
        raw=json.dumps(dict(profile_sha256='profile-test',precheck='x'*2_200_000)).encode()
        intent.write_bytes(raw)
        boundary=dict(intent=str(intent),result=str(result),profile_sha256='profile-test',
                      old_id='old-test',new_id='new-test')
        self.globals['MINI_SOURCE_MAINTENANCE']=boundary
        with self.assertRaisesRegex(RuntimeError,'UNRESOLVED_INSPECT'):
            self.invoke([],lambda **kw:self.fail('unknown maintenance cannot act'))
        done=dict(state='MINI_SOURCE_MAINTAINED_HOST_KEY_ENTRY_REUSED',profile_sha256='profile-test',
            execution_intent_sha256=hashlib.sha256(raw).hexdigest(),old_id='old-test',new_id='new-test')
        result.write_text(json.dumps(done));calls=[]
        self.invoke([],lambda **kw:calls.append(kw));self.assertEqual(calls,[{}])
        intent.write_bytes(raw+b' ')
        with self.assertRaisesRegex(RuntimeError,'UNRESOLVED_INSPECT'):
            self.invoke([],lambda **kw:self.fail('changed original intent cannot act'))

    def test_lock_alias_cannot_bypass_the_original_inode(self):
        alias=self.root/'alias';alias.symlink_to(self.lock)
        self.globals['MINI_BACKUP_LOCK']=alias
        with self.assertRaisesRegex(RuntimeError,'LOCK_ALIAS'):
            self.invoke([],lambda **kw:self.fail('aliased lock cannot act'))
