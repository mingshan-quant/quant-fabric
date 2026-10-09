"""R2 adaptations of the independent R1 counterexamples, not native qualification."""
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE));sys.dont_write_bytecode=True
import main_transaction as driver
import store_r2 as store

class Fixture:
    def __init__(self):
        self.temp=tempfile.TemporaryDirectory(prefix='case-',dir=HERE)
        self.root=Path(self.temp.name);self.home=self.root/'home';self.home.mkdir()
        self.source=self.root/'final/hermes-agent'
        (self.source/'.hermes/bin').mkdir(parents=True)
        (self.source/'.hermes/bin/hermes').write_text('fixture launcher\n')
        (self.source/'install-stamp.json').write_text('{}')
        (self.source/'hermes_state.py').write_text('# fixture v1\n')
        self.selection=self.root/'final/installs/key'
        self.venv=self.selection/'environments/env/venv';self.venv.mkdir(parents=True)
        (self.venv/'dependency.py').write_text('# fixture dependency\n')
        (self.selection/'facts.json').write_text(json.dumps({'packages':{'venv':{'environment':str(self.venv)}}}))
        self.python=self.root/'final/tools/python';self.python.parent.mkdir()
        self.python.write_bytes(b'fixture interpreter, never executed')
        (self.python.parent/'facts.json').write_text('{}')
        self.facts={'source':str(self.source),'store_python':str(self.python),
            'selected_venv':str(self.venv),'selection_file':str(self.selection/'facts.json')}
        (self.root/'final-install.json').write_text(json.dumps(self.facts))
        self.old=self.root/'old';self.old.mkdir();self.pointer=self.root/'pointer';self.pointer.symlink_to(self.old)
        self.wrapper=self.root/'wrapper';self.wrapper.write_text('HERMES="$INSTALL_DIR/venv/bin/hermes"\n')
        self.fence=self.root/'fence';self.fence.write_text(str(os.getpid()))
        for name in ('state.db','history.sqlite'):
            with contextlib.closing(sqlite3.connect(self.home/name)) as c:
                c.execute('CREATE TABLE fixture(value TEXT)');c.execute("INSERT INTO fixture VALUES ('before')");c.commit()
        (self.home/'config.yaml').write_text('fixture: true\n')
        self.tx=self.root/'tx';self.review=self.root/'review.json';self.binding=self.home/'installs/key'
        self.before=store.inventory(self.home);self.calls=0;self.hook=lambda:None
        self.patches=contextlib.ExitStack()
        self.patches.enter_context(patch.multiple(driver,B=self.root,EXPECTED=self.root,HOME=self.home,
            OLD=self.old,POINTER=self.pointer,WRAPPER=self.wrapper,FENCE=self.fence,TX=self.tx))
        self.patches.enter_context(patch.object(driver,'make_guard',lambda r:self.guard))
        self.patches.enter_context(patch.object(driver,'run_migration',self.migrate))
        self.patches.enter_context(patch.dict(os.environ,{k:'' for k in ('HERMES_RUNTIME_DIR','HERMES_INSTALL_ROOT','PYTHONHOME','PYTHONPATH','VIRTUAL_ENV')}))
        self.approval=dict.fromkeys(('independent_review_approved','representative_migration_accepted',
            'affected_consumers_reviewed','recovery_accepted','qq_guard_disposition_accepted'),True)
        self.approval.update(reviewer='FIXTURE_ONLY',evidence=['not-native-qualification'],approved_epoch=time.time(),
            maintenance_pid=os.getpid(),candidate=driver.inspect_candidate()[1],baseline=driver.live_baseline())
        self.review.write_text(json.dumps(self.approval))
    def guard(self):
        if time.time()-self.fence.stat().st_mtime>60:raise RuntimeError('FENCE_MISSING_OR_STALE')
    def migrate(self,facts,shadow,guard):
        self.calls+=1;self.hook()
        with contextlib.closing(sqlite3.connect(shadow/'state.db')) as c:
            c.execute("UPDATE fixture SET value='migrated'");c.commit()
    def run(self,phase):
        previous=os.umask(0o077)
        try:
            with patch.object(sys,'argv',['driver',phase,'--execute','--review',str(self.review)]),contextlib.redirect_stdout(io.StringIO()):
                driver.main()
        finally:os.umask(previous)
    def cutover(self):self.run('snapshot');self.run('cutover')
    def close(self):self.patches.close();store.EXCLUDED_PATHS=set();self.temp.cleanup()

class Counterexamples(unittest.TestCase):
    def setUp(self):self.f=Fixture()
    def tearDown(self):self.f.close()
    def test_in_tree_venv_alias_bound(self):
        f=self.f;(f.venv/'lib').mkdir();(f.venv/'lib/module.py').write_text('# first')
        (f.venv/'lib64').symlink_to('lib',target_is_directory=True)
        before=driver.tree_identity(f.venv)
        (f.venv/'lib/module.py').write_text('# drift')
        self.assertNotEqual(before,driver.tree_identity(f.venv))
    def test_external_venv_alias_rejected(self):
        f=self.f;(f.venv/'lib64').symlink_to(f.old,target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError,'EXTERNAL_OR_EXCLUDED'):driver.tree_identity(f.venv)
    def unchanged_controls(self):
        self.assertEqual(self.f.pointer.resolve(),self.f.old)
        self.assertEqual(self.f.wrapper.read_text(),'HERMES="$INSTALL_DIR/venv/bin/hermes"\n')
    def test_two_store_roundtrip(self):
        f=self.f;f.cutover();f.run('restore');f.run('restore')
        self.assertEqual(store.inventory(f.home),f.before);self.unchanged_controls();self.assertFalse(f.binding.exists())
    def test_between_phase_write_not_sealed(self):
        f=self.f;f.run('snapshot');(f.home/'later-business.txt').write_text('committed')
        with self.assertRaisesRegex(RuntimeError,'LATER_WRITES'):f.run('cutover')
        with self.assertRaisesRegex(RuntimeError,'LATER_WRITES'):f.run('restore')
        self.assertEqual(f.calls,0);self.assertTrue((f.home/'later-business.txt').exists());self.unchanged_controls()
    def test_during_shadow_write_not_sealed(self):
        f=self.f;f.run('snapshot');f.hook=lambda:(f.home/'later-business.txt').write_text('committed')
        with self.assertRaisesRegex(RuntimeError,'LATER_WRITES'):f.run('cutover')
        self.assertTrue((f.home/'later-business.txt').exists());self.unchanged_controls()
    def test_after_commit_write_refuses_restore(self):
        f=self.f;f.cutover();(f.home/'later-business.txt').write_text('committed')
        with self.assertRaisesRegex(RuntimeError,'LATER_WRITES'):f.run('restore')
        self.assertTrue((f.home/'later-business.txt').exists());self.assertFalse((f.tx/'restore-original').exists())
    def test_wrapper_backup_tamper_before_cutover(self):
        f=self.f;f.run('snapshot');(f.tx/'wrapper.before').write_text('tampered')
        with self.assertRaisesRegex(RuntimeError,'WRAPPER_BACKUP_DRIFT'):f.run('cutover')
        self.unchanged_controls();self.assertEqual(store.inventory(f.home),f.before)
    def test_wrapper_backup_tamper_before_restore(self):
        f=self.f;f.cutover();before=store.inventory(f.home);(f.tx/'wrapper.before').write_text('tampered')
        with self.assertRaisesRegex(RuntimeError,'WRAPPER_BACKUP_DRIFT'):f.run('restore')
        self.assertEqual(store.inventory(f.home),before);self.assertFalse((f.tx/'restore-original').exists())
    def test_pointer_interruption_recovery_retry(self):
        f=self.f;f.run('snapshot');original=Path.replace
        def fail(path,target):
            if Path(target)==f.pointer:raise OSError('INJECTED_POINTER_LOSS')
            return original(path,target)
        with patch.object(Path,'replace',fail):
            with self.assertRaisesRegex(OSError,'INJECTED'):f.run('cutover')
        with patch.object(Path,'replace',fail):
            with self.assertRaisesRegex(OSError,'INJECTED'):f.run('restore')
        f.run('restore');f.run('restore');self.unchanged_controls();self.assertEqual(store.inventory(f.home),f.before)
    def test_pm_retarget_before_cutover(self):
        f=self.f;f.run('snapshot');f.binding.parent.mkdir();f.binding.symlink_to(f.old)
        with self.assertRaisesRegex(RuntimeError,'PM_BINDING_DRIFT'):f.run('cutover')
        self.assertEqual(f.calls,0);self.unchanged_controls()
    def test_pm_retarget_after_cutover(self):
        f=self.f;f.cutover();f.binding.unlink();f.binding.symlink_to(f.old)
        with self.assertRaisesRegex(RuntimeError,'PM_BINDING_DRIFT'):f.run('restore')
        self.assertFalse((f.tx/'restore-original').exists())
    def test_source_drift(self):
        f=self.f;f.run('snapshot');(f.source/'hermes_state.py').write_text('# drift')
        with self.assertRaisesRegex(RuntimeError,'IDENTITY_DRIFT'):f.run('cutover')
        self.assertEqual(f.calls,0);self.unchanged_controls()
    def test_dependency_drift(self):
        f=self.f;f.run('snapshot');(f.venv/'dependency.py').write_text('# drift')
        with self.assertRaisesRegex(RuntimeError,'IDENTITY_DRIFT'):f.run('cutover')
    def test_selection_drift(self):
        f=self.f;f.run('snapshot');(f.selection/'facts.json').write_text('{"packages":{"venv":{"environment":"/different"}}}')
        with self.assertRaisesRegex(RuntimeError,'SELECTION_FACTS'):f.run('cutover')
    def test_ambient_runtime_rejected(self):
        f=self.f;f.run('snapshot')
        with patch.dict(os.environ,{'HERMES_RUNTIME_DIR':str(f.old)}):
            with self.assertRaisesRegex(RuntimeError,'AMBIENT_RUNTIME'):f.run('cutover')
    def test_corrupt_archive_before_mutation(self):
        f=self.f;f.cutover();before=store.inventory(f.home);archive=f.tx/'preimage/files/state.db.gz'
        archive.chmod(0o600);archive.write_bytes(b'corrupt')
        with self.assertRaisesRegex(RuntimeError,'CORRUPT_ARCHIVE'):f.run('restore')
        self.assertFalse((f.tx/'restore-original').exists());self.assertEqual(store.inventory(f.home),before)
    def test_wrong_home(self):
        f=self.f;f.run('snapshot');other=f.root/'other';other.mkdir()
        with self.assertRaisesRegex(RuntimeError,'WRONG_HOME'):store.restore(other,f.tx/'preimage',f.root/'quarantine')
        self.assertFalse((f.root/'quarantine').exists())
    def test_stale_fence(self):
        f=self.f;os.utime(f.fence,(time.time()-120,)*2)
        with self.assertRaisesRegex(RuntimeError,'FENCE_MISSING_OR_STALE'):f.run('snapshot')
        self.assertFalse(f.tx.exists())
    def test_transaction_lock(self):
        f=self.f;f.tx.mkdir()
        with (f.tx/'transaction.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):f.run('snapshot')
        self.assertFalse((f.tx/'preimage').exists())
    def test_completed_restore_later_deletion_rejected(self):
        f=self.f;f.cutover();f.run('restore');(f.home/'state.db').unlink()
        with self.assertRaisesRegex(RuntimeError,'LATER_GENERATION'):f.run('restore')
        self.assertFalse((f.home/'state.db').exists())
    def test_completed_restore_other_target_deletion_rejected(self):
        f=self.f;f.cutover();f.run('restore');(f.home/'history.sqlite').unlink()
        with self.assertRaisesRegex(RuntimeError,'LATER_GENERATION'):f.run('restore')
        self.assertFalse((f.home/'history.sqlite').exists())
    def test_completed_restore_added_or_modified_rejected(self):
        f=self.f;f.cutover();f.run('restore');(f.home/'later.txt').write_text('later')
        with self.assertRaisesRegex(RuntimeError,'LATER_GENERATION'):f.run('restore')
        (f.home/'later.txt').unlink();(f.home/'history.sqlite').write_bytes(b'later changed bytes')
        with self.assertRaisesRegex(RuntimeError,'LATER_GENERATION'):f.run('restore')
        self.assertEqual((f.home/'history.sqlite').read_bytes(),b'later changed bytes')
    def test_completed_restore_no_write_idempotence(self):
        f=self.f;f.cutover();f.run('restore')
        paths=[f.tx/'journal.json',f.tx/'restore-original/restore-plan.json',f.wrapper,f.pointer,f.home/'state.db']
        before=[p.lstat() for p in paths];f.run('restore')
        self.assertEqual(before,[p.lstat() for p in paths])
    def test_completed_store_plan_refuses_deletion(self):
        f=self.f;f.cutover();target=store.inventory(f.home);f.run('restore');(f.home/'state.db').unlink()
        with self.assertRaisesRegex(RuntimeError,'LATER_WRITES_AFTER_COMPLETED_RESTORE'):
            store.restore(f.home,f.tx/'preimage',f.tx/'restore-original',expected_current=target)
        self.assertFalse((f.home/'state.db').exists())
    def empty_plan_failure(self):
        f=self.f;f.cutover();original=store.publish_json
        def fail(path,value):
            if path==f.tx/'restore-original/restore-plan.json':raise OSError('INJECTED_BEFORE_PLAN')
            return original(path,value)
        with patch.object(store,'publish_json',fail):
            with self.assertRaisesRegex(OSError,'INJECTED_BEFORE_PLAN'):f.run('restore')
    def test_empty_plan_gap_controlled_repair(self):
        f=self.f;self.empty_plan_failure()
        with self.assertRaisesRegex(RuntimeError,'UNKNOWN_QUARANTINE'):f.run('restore')
        before=store.inventory(f.home);f.run('repair-empty-restore-init')
        self.assertEqual(before,store.inventory(f.home));f.run('restore')
        self.assertEqual(f.before,store.inventory(f.home));self.unchanged_controls()
    def test_nonempty_unknown_init_refused(self):
        f=self.f;self.empty_plan_failure();(f.tx/'restore-original/unique-evidence').write_bytes(b'unique')
        with self.assertRaisesRegex(RuntimeError,'NONEMPTY'):f.run('repair-empty-restore-init')
        self.assertEqual((f.tx/'restore-original/unique-evidence').read_bytes(),b'unique')
    def test_init_repair_later_generation_refused(self):
        f=self.f;self.empty_plan_failure();(f.home/'state.db').unlink()
        with self.assertRaisesRegex(RuntimeError,'LATER_GENERATION'):f.run('repair-empty-restore-init')
        self.assertFalse((f.home/'state.db').exists())
    def test_pm_unrelated_files_retained(self):
        f=self.f;(f.home/'tools').mkdir();(f.home/'tools/private.json').write_text('{"retain":true}')
        self.assertIn('tools/private.json',store.inventory(f.home))
    def test_orphan_wal_shm_tracked_and_quarantined(self):
        f=self.f;f.run('snapshot')
        for name in ('new.sqlite-wal','new.sqlite-shm'):(f.home/name).write_bytes(b'orphan evidence')
        current=store.inventory(f.home)
        for name in ('new.sqlite-wal','new.sqlite-shm'):self.assertIn(name,current)
        store.restore(f.home,f.tx/'preimage',f.tx/'orphan-recovery',expected_current=current)
        self.assertEqual(store.inventory(f.home),f.before)
        for name in ('new.sqlite-wal','new.sqlite-shm'):
            self.assertFalse((f.home/name).exists());self.assertEqual((f.tx/'orphan-recovery/original'/name).read_bytes(),b'orphan evidence')
    def test_new_unreviewed_db_refuses_promotion(self):
        f=self.f;f.run('snapshot')
        def migrate(facts,shadow,guard):(shadow/'new.sqlite-wal').write_bytes(b'unreviewed')
        with patch.object(driver,'run_migration',migrate):
            with self.assertRaisesRegex(RuntimeError,'UNREVIEWED_MIGRATION_OUTPUT'):f.run('cutover')
        self.unchanged_controls();self.assertEqual(store.inventory(f.home),f.before)
    def test_restore_file_move_interruption_resumes(self):
        f=self.f;f.cutover();original=os.replace;count=[0]
        def fail(src,dst):
            if str(dst).startswith(str(f.tx/'restore-original/original')):
                count[0]+=1
                result=original(src,dst)
                if count[0]==1:raise OSError('INJECTED_AFTER_FILE_MOVE')
                return result
            return original(src,dst)
        with patch.object(os,'replace',fail):
            with self.assertRaisesRegex(OSError,'INJECTED'):f.run('restore')
        f.run('restore');self.assertEqual(store.inventory(f.home),f.before);self.unchanged_controls()
    def test_promotion_file_move_interruption_resumes(self):
        f=self.f;f.run('snapshot');original=os.replace
        def fail(src,dst):
            result=original(src,dst)
            if str(dst).startswith(str(f.tx/'promotion-original/original')):raise OSError('INJECTED_PROMOTION')
            return result
        with patch.object(os,'replace',fail):
            with self.assertRaisesRegex(OSError,'INJECTED'):f.run('cutover')
        f.run('restore');self.assertEqual(store.inventory(f.home),f.before);self.unchanged_controls()

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Counterexamples)
    names=[case.id() for case in suite]
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    review=HERE.parents[2]/'hermes-upgrade-independent-review/review_fixtures.py'
    receipt={'tests':names,'tests_run':result.testsRun,'errors':len(result.errors),'failures':len(result.failures),
        'passed':result.wasSuccessful(),'native_migration_tested':False,'independent_review':False,'production_accepted':False,
        'provenance':'Adapted R1 independent counterexamples; independent originals untouched; migration mocked only in driver unit fixtures',
        'independent_fixture_sha256':hashlib.sha256(review.read_bytes()).hexdigest(),
        'independent_r2_fixture_sha256':hashlib.sha256((review.parent/'review_r2.py').read_bytes()).hexdigest(),
        'source_sha256':{n:hashlib.sha256((HERE/n).read_bytes()).hexdigest() for n in ('main_transaction.py','store_r2.py','test_counterexamples.py')}}
    (HERE/'SELFTEST_RESULTS.json').write_text(json.dumps(receipt,indent=2)+'\n')
    raise SystemExit(not result.wasSuccessful())
