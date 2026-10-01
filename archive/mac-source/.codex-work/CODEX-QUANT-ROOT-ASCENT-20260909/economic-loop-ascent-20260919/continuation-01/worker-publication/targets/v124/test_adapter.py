"""Pre-receipt isolated adapter tests; no candidate123 ZIP is constructed."""
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import prepare_v124 as prep

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='.fixture-',dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)
        self.p=types.ModuleType('isolated_adapter124')
        sys.modules[self.p.__name__]=self.p
        self.addCleanup(lambda:sys.modules.pop(self.p.__name__,None))
        self.pins={'archive':'a'*64,'manifest':'b'*64,'source':'c'*64}
        exec(compile(prep.publisher_source(self.pins,'d'*64),'isolated-adapter','exec'),self.p.__dict__)
        self.old=self.p.current_release(HERE/'base-v123',123)
        members=dict(self.old.members)
        for name in prep.CHANGED:members[name]+=b'\n# ISOLATED TEST BYTES; NOT A RELEASE\n'
        self.new=self.p.Release(b'NOT_A_CANDIDATE_ZIP',b'NOT_A_CANDIDATE_MANIFEST',members,124)
        self.root=self.home/'root';self.packages=self.root/'11_packages'
        (self.packages/self.p.NAME).mkdir(parents=True)
        (self.root/'00_root_seed').mkdir()
        (self.root/self.p.ROOT_POINTER).write_bytes(b'isolated-root')
        self.root_sha=self.p.digest(b'isolated-root')
        (self.packages/self.p.LOCK).touch()
        for n,raw in self.old.files().items():
            path=self.packages/n;path.write_bytes(raw);path.chmod(0o640)
        self.state=self.home/'transaction'
        self.before=self.snapshot()

    def snapshot(self):
        return {str(p.relative_to(self.root)):(p.read_bytes(),stat.S_IMODE(p.stat().st_mode)) for p in self.root.rglob('*') if p.is_file()}

    def preimage(self):
        return self.p.save_preimage(self.state,self.packages,self.old,self.new,self.root,self.root_sha)[0]

    def transition(self,claim,rollback=False,event=None):
        return self.p.write_transition(self.packages,self.old,self.new,claim,self.root,self.root_sha,self.state,rollback,event)

    def test_downloaded122_all28_coherent_and_exact_unchanged_guards(self):
        self.assertEqual(len(self.old.members),28)
        fact=json.loads((HERE/'base-readonly.json').read_bytes())
        self.assertTrue(fact['coherent'])
        self.assertEqual(fact['gate']['status'], 'NOT_REQUIRED_FOR_READ_ONLY_BASE_CUSTODY')
        self.assertFalse(fact['gate']['runtime_eligibility_proved'])
        self.assertEqual(self.p.PINS[123],prep.BASE)
        self.assertEqual(self.p.PINS[124],self.pins)

    def test_transformed_adapter_no_additions_and_root_pin_unchanged(self):
        source=prep.publisher_source(self.pins,'d'*64).decode()
        self.assertIn('set(new.members) == set(current.members)',source)
        self.assertIn(prep.ROOT_SHA,source)
        self.assertNotIn('preimage120',source)
        self.assertIn('preimage123',source)
        self.assertIn('target124.zip',source)
        tests=prep.frozen_tests_source().decode()
        self.assertIn('import publish_worker_v124 as pub',tests)
        self.assertIn('pub.current_release(BASE, 123)',tests)
        self.assertNotIn('test_34_',tests)

    def test_missing_frozen_receipt_cannot_stage(self):
        with self.assertRaisesRegex(ValueError,'frozen_receipt_pin_required'):
            prep.prepare(prep.C/'worker124-repair/release124','')
        self.assertFalse((HERE/'stage-v124').exists())

    def test_dryrun_readonly_and_busy_refuses(self):
        with patch.object(self.p,'staged_release',return_value=self.new):
            result=self.p.operate(self.root,self.home/'stage',self.state,self.root_sha,'dry-run',gate=lambda:{'dispatch_eligible':True})
            self.assertEqual(result['status'],'DRY_RUN_CAS123_TO124_VALID')
            with self.assertRaisesRegex(self.p.Refused,'worker_not_idle'):
                self.p.operate(self.root,self.home/'stage',self.state,self.root_sha,'publish',gate=lambda:{'dispatch_eligible':False})
        self.assertEqual(self.snapshot(),self.before)
        self.assertFalse(self.state.exists())

    def test_transition_rollback_exact_bytes_modes_manifest_last(self):
        claim=self.preimage();events=[]
        self.transition(claim,event=events.append)
        self.assertEqual(events[-2:],[self.p.ARCHIVE,self.p.MANIFEST])
        self.transition(claim,rollback=True)
        self.assertEqual(self.snapshot(),self.before)
        self.p.load_preimage(self.state,self.root,self.root_sha)

    def test_failure_after_zip_restores_preimage(self):
        claim=self.preimage()
        def fail(name):
            if name==self.p.ARCHIVE:raise OSError('injected-failure')
        with self.assertRaisesRegex(OSError,'injected-failure'):self.transition(claim,event=fail)
        self.transition(claim,rollback=True)
        self.assertEqual(self.snapshot(),self.before)

    def test_process_death_partial_write_then_explicit_recovery(self):
        claim=self.preimage()
        pid=os.fork()
        if pid==0:
            self.transition(claim,event=lambda n:os._exit(23) if n==self.p.ARCHIVE else None)
            os._exit(24)
        _,status=os.waitpid(pid,0)
        self.assertEqual(os.waitstatus_to_exitcode(status),23)
        self.p.mixed_check(self.packages,self.old,self.new,claim)
        self.transition(claim,rollback=True)
        self.assertEqual(self.snapshot(),self.before)

    def test_foreign_write_and_corrupt_preimage_not_overwritten(self):
        claim=self.preimage()
        target=self.packages/self.p.NAME/self.p.CLIENT
        target.write_bytes(b'foreign')
        with self.assertRaisesRegex(self.p.Refused,'foreign_bytes'):self.transition(claim,rollback=True)
        self.assertEqual(target.read_bytes(),b'foreign')
        (self.state/'preimage123'/self.p.NAME/self.p.CLIENT).write_bytes(b'badpreimage')
        with self.assertRaises(self.p.Refused):self.p.load_preimage(self.state,self.root,self.root_sha)


if __name__=='__main__':
    log=io.StringIO()
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AdapterTests))
    (HERE/'tests.raw.txt').write_text(log.getvalue())
    (HERE/'tests.json').write_text(json.dumps({'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
         'passed':result.wasSuccessful(),'candidate123_zip_created':False,'real_windows_operation':False,
         'scope':'in-memory non-release target; actual123 base and transformed publisher; native gate not required for base custody',
         'formal_acceptance':False},indent=2)+'\n')
    print(log.getvalue())
    raise SystemExit(not result.wasSuccessful())
