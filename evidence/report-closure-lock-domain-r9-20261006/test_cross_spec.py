"""Only cross-spec/target-lock regressions. Import r8 fixture helpers, never its tests."""
import contextlib
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
R8=Path(os.environ.get('QF_REPORT_R8','/workspace/report-closure-publish-r8'))
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module;spec.loader.exec_module(module);return module
fixture=load('_r8_fixture_only',R8/'test_publish_load.py')
old=fixture.protocol
new=load('_r9_target_domain',HERE/'candidate/closure_publish.py')


def pair(root):
    live,source,a=fixture.synthetic(root);b=copy.deepcopy(a);b['task_id']='SYNTHETIC_OTHER_VALID_SPEC'
    assert new.validate_spec(a)!=new.validate_spec(b)
    return live,source,a,b


def launch(function,results,errors,key):
    try:results[key]=function()
    except BaseException as exc:errors[key]=repr(exc)


class CrossSpec(unittest.TestCase):
    def test_r8_two_valid_specs_both_active_new_deterministic_real_read_pause(self):
        with tempfile.TemporaryDirectory() as directory:
            live,source,a,b=pair(Path(directory));arrived={k:threading.Event() for k in ('A','B')};resume={k:threading.Event() for k in ('A','B')}
            reads={'A':0,'B':0};results={};errors={};original=old.existing_bytes
            def observed(path):
                raw=original(path) # Real old implementation's native preimage read, unchanged bytes.
                name=threading.current_thread().name
                if path==live/'operating_report.py' and name in reads:
                    reads[name]+=1
                    if reads[name]==2:
                        arrived[name].set()
                        if not resume[name].wait(5):raise RuntimeError('SYNTHETIC pause timeout')
                return raw
            with patch.object(old,'existing_bytes',observed):
                threads={k:threading.Thread(name=k,target=launch,args=(lambda spec=spec:old.publish(live,source,spec),results,errors,k)) for k,spec in [('A',a),('B',b)]}
                for thread in threads.values():thread.start()
                try:
                    self.assertTrue(arrived['A'].wait(5));self.assertTrue(arrived['B'].wait(5))
                    resume['A'].set();threads['A'].join(5);self.assertFalse(threads['A'].is_alive())
                    self.assertEqual(results['A']['status'],'ACTIVE_NEW')
                    resume['B'].set();threads['B'].join(5);self.assertFalse(threads['B'].is_alive())
                finally:
                    for event in resume.values():event.set()
                    for thread in threads.values():thread.join(5)
            self.assertEqual(errors,{})
            self.assertEqual({r['status'] for r in results.values()},{'ACTIVE_NEW'})
            self.assertEqual((live/'operating_report.py').read_bytes(),old.bridge_source(b,old.validate_spec(b)))
            print('R8_CROSS_SPEC_REPRODUCED: A ACTIVE_NEW then B overwrites A bridge; both legal publish APIs returned ACTIVE_NEW')

    def test_r9_target_lock_blocks_second_spec_then_preimage_recheck_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            live,source,a,b=pair(Path(directory));ready=threading.Event();resume=threading.Event();b_admitted=threading.Event()
            results={};errors={};original=new.read_pin;reads={'B':0}
            def observed(path,pin):
                raw=original(path,pin)
                if path==live/'operating_report.py' and threading.current_thread().name=='B':
                    reads['B']+=1;b_admitted.set()
                return raw
            def first():
                def checkpoint(point):
                    if point=='after_prepared':
                        ready.set()
                        if not resume.wait(5):raise RuntimeError('SYNTHETIC timeout')
                return new.publish(live,source,a,checkpoint=checkpoint)
            with patch.object(new,'read_pin',observed):
                first_thread=threading.Thread(name='A',target=launch,args=(first,results,errors,'A'));first_thread.start();self.assertTrue(ready.wait(5))
                second=threading.Thread(name='B',target=launch,args=(lambda:new.publish(live,source,b),results,errors,'B'));second.start()
                try:
                    self.assertTrue(b_admitted.wait(5));time.sleep(.03)
                    self.assertEqual(reads['B'],1) # Cannot reach second real preimage read under A's target lock.
                    self.assertNotIn('B',results);self.assertNotIn('B',errors)
                finally:resume.set()
                for thread in (first_thread,second):thread.join(10);self.assertFalse(thread.is_alive())
            self.assertEqual(set(results),{'A'});self.assertEqual(results['A']['status'],'ACTIVE_NEW')
            self.assertEqual(set(errors),{'B'});self.assertIn('EXPECTED_HASH_CONFLICT',errors['B'])
            self.assertEqual((live/'operating_report.py').read_bytes(),new.bridge_source(a,new.validate_spec(a)))
            self.assertFalse((new.control_path(live,new.validate_spec(b))/'descriptor.json').exists())
            locks=[new.target_lock_path(new.control_path(live,new.validate_spec(s))) for s in (a,b)]
            self.assertEqual(locks[0],locks[1]);self.assertTrue(locks[0].samefile(locks[1]))
            for entry,args in [('producer_fragment_fixture.py',()),('operating_report.py',('deliver',))]:
                self.assertEqual(set(fixture.run(live/entry,*args)['tags']),{'new'})

    def test_foreign_spec_recovery_uses_same_target_lock_and_never_overwrites_current_bridge(self):
        with tempfile.TemporaryDirectory() as directory:
            live,source,a,b=pair(Path(directory))
            def interrupt(point):
                if point=='after_prepared':raise RuntimeError('SYNTHETIC original A pre-entry interruption')
            with self.assertRaises(RuntimeError):new.publish(live,source,a,checkpoint=interrupt)
            new.publish(live,source,b);current=(live/'operating_report.py').read_bytes()
            with self.assertRaisesRegex(ValueError,'UNKNOWN_ENTRY'):new.recover(live,a)
            self.assertEqual((live/'operating_report.py').read_bytes(),current)
            receipt=new.recover(live,b)
            self.assertEqual(receipt['status'],'RECOVERED_OLD_CLOSURE')
            self.assertEqual(set(fixture.run(live/'operating_report.py','deliver')['tags']),{'old'})

    def test_canonical_live_target_alias_rules_reject_symlinks_before_any_code_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);live,source,a,b=pair(root);alias=root/'alias';alias.symlink_to(live,target_is_directory=True)
            original=fixture.originals(live)
            with self.assertRaisesRegex(ValueError,'LIVE_DIRECTORY_ALIAS'):new.publish(alias,source,a)
            self.assertEqual(fixture.originals(live),original);self.assertFalse((live/'.qf-report-closure').exists())
            self.assertEqual(new.root_path(str(live)+'/'),new.root_path(live))
            # Same physical canonical target selects one family lock regardless of spec.
            self.assertEqual(new.target_lock_path(new.control_path(new.root_path(live),new.validate_spec(a))),new.target_lock_path(new.control_path(new.root_path(str(live)+'/'),new.validate_spec(b))))

    def test_lock_inode_replacement_detected_before_transaction_code_write(self):
        with tempfile.TemporaryDirectory() as directory:
            live,source,a,b=pair(Path(directory));original=fixture.originals(live);acquire=new.acquire_lock
            def replaced(stream,operation,**kwargs):
                acquire(stream,operation,**kwargs)
                lock=new.target_lock_path(new.control_path(live,new.validate_spec(a)))
                lock.rename(lock.with_name('SYNTHETIC_RETIRED_LOCK'))
                lock.write_bytes(b'')
            with patch.object(new,'acquire_lock',replaced):
                with self.assertRaisesRegex(ValueError,'TARGET_LOCK_OR_DIRECTORY_CHANGED'):new.publish(live,source,a)
            self.assertEqual(fixture.originals(live),original)
            self.assertFalse((new.control_path(live,new.validate_spec(a))/'descriptor.json').exists())

    def test_shared_loader_fails_closed_on_replaced_named_inode_and_wait_bound_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            live,source,a,b=pair(Path(directory));new.publish(live,source,a)
            identity=fixture.run(live/'operating_report.py','--closure-identity')
            self.assertEqual(identity['spec_id'],new.validate_spec(a))
            code=(HERE/'candidate/bridge_template.py').read_text()
            self.assertIn("lock = control.parent / 'entry.lock'",code)
            self.assertIn('check_lock_inode()',code)
            self.assertIn('monotonic() + 5.0',code)
            self.assertIn('timeout=10.0',(HERE/'candidate/closure_publish.py').read_text())
            # A namespace link is rejected before code capture/business. Never read its target.
            lock=new.target_lock_path(new.control_path(live,new.validate_spec(a)))
            saved=lock.with_name('SYNTHETIC_SAVED');lock.rename(saved);lock.symlink_to(saved.name)
            result=fixture.subprocess.run([sys.executable,str(live/'operating_report.py'),'deliver'],env=fixture.ENV,capture_output=True,text=True,timeout=8)
            self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,'')
            self.assertIn('LOCK_IDENTITY',result.stderr)
            # A replaced regular inode between operations is also rejected against
            # the descriptor's persisted actual target identity, even without a symlink.
            lock.unlink();lock.write_bytes(b'')
            result=fixture.subprocess.run([sys.executable,str(live/'operating_report.py'),'deliver'],env=fixture.ENV,capture_output=True,text=True,timeout=8)
            self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,'')
            self.assertIn('TARGET_LOCK_BINDING',result.stderr)
            with self.assertRaisesRegex(ValueError,'RECOVERY_TARGET_LOCK_BINDING_CONFLICT'):new.recover(live,a)


if __name__=='__main__':unittest.main()
