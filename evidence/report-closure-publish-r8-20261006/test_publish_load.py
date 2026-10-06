"""Offline closure protocol tests. Child Python code is explicitly synthetic unless identity-only."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('closure_publish',HERE/'candidate/closure_publish.py')
protocol=importlib.util.module_from_spec(spec);sys.modules[spec.name]=protocol;spec.loader.exec_module(protocol)
ENV={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'PYTHONNOUSERSITE':'1','PYTHONDONTWRITEBYTECODE':'1'}


def synthetic(root):
    live=root/'live';new=root/'candidate';live.mkdir();new.mkdir()
    old_dependency="TAG='old'\n"
    for name in ('reporting_snapshot.py','reporting_dimensions.py'):(live/name).write_text(old_dependency)
    old_entry='''import json,sys,time
from pathlib import Path
if '--pause-before-import' in sys.argv:
    Path(sys.argv[-2]).write_text('old script already opened')
    limit=time.monotonic()+10
    while not Path(sys.argv[-1]).exists():
        if time.monotonic()>limit:raise RuntimeError('SYNTHETIC wait timeout')
        time.sleep(.01)
import reporting_snapshot,reporting_dimensions
TAG='old'
def main():
    print(json.dumps({'generation':'old','tags':[TAG,reporting_snapshot.TAG,reporting_dimensions.TAG],'action':sys.argv[1] if len(sys.argv)>1 else 'generate'}))
if __name__=='__main__':main()
'''
    (live/'operating_report.py').write_text(old_entry)
    for name in protocol.NAMES:
        if name!='operating_report.py':(new/name).write_text("TAG='new'\n")
    new_entry='''import json,sys
import reporting_snapshot,reporting_dimensions,reporting_evidence,reporting_front
TAG='new'
def main():
    print(json.dumps({'generation':'new','tags':[TAG,reporting_snapshot.TAG,reporting_dimensions.TAG,reporting_evidence.TAG,reporting_front.TAG],'action':sys.argv[1] if len(sys.argv)>1 else 'generate'}))
'''
    (new/'operating_report.py').write_text(new_entry)
    def pin(path):
        raw=path.read_bytes();return {'size_bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
    contract={'schema':'quant-fabric/report-closure-first-migration/1','task_id':'SYNTHETIC_PROTOCOL_TEST','scope':'SYNTHETIC_OFFLINE_NO_ACCEPTANCE','old':{n:pin(live/n) if (live/n).exists() else None for n in protocol.NAMES},'new':{n:pin(new/n) for n in protocol.NAMES}}
    # Exact active wrapper shape supplied by Mac, no maintenance or 69839B wrapper reconstruction.
    (live/'producer_fragment_fixture.py').write_text("def main():\n    from operating_report import main as operating_main\n    return operating_main()\nif __name__=='__main__':\n    raise SystemExit(main())\n")
    return live,new,contract


def run(path,*args):
    result=subprocess.run([sys.executable,str(path),*args],cwd=path.parent,env=ENV,capture_output=True,text=True,timeout=15)
    if result.returncode!=0:raise AssertionError((result.returncode,result.stderr))
    return json.loads(result.stdout)


def originals(live):
    return {p.name:p.read_bytes() for p in live.iterdir() if p.is_file()}


class PublishLoad(unittest.TestCase):
    def test_both_actual_entry_shapes_and_pre_bridge_inflight_old_import(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);live,new,contract=synthetic(root)
            ready=root/'ready';release=root/'release'
            child=subprocess.Popen([sys.executable,str(live/'operating_report.py'),'--pause-before-import',str(ready),str(release)],env=ENV,cwd=live,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            self.addCleanup(lambda:child.kill() if child.poll() is None else None)
            limit=time.monotonic()+5
            while not ready.exists():
                if time.monotonic()>limit:self.fail('synthetic old process did not start')
                time.sleep(.01)
            # The old Python file was opened before the atomic bootstrap migration,
            # but its legacy dependencies have not been imported yet.
            protocol.publish(live,new,contract)
            release.touch();stdout,stderr=child.communicate(timeout=10)
            self.assertEqual(child.returncode,0,stderr)
            self.assertEqual(set(json.loads(stdout)['tags']),{'old'})
            for entry,args in [('producer_fragment_fixture.py',()),('operating_report.py',('deliver',))]:
                self.assertEqual(set(run(live/entry,*args)['tags']),{'new'})
            for name in ('reporting_snapshot.py','reporting_dimensions.py'):
                self.assertEqual(protocol.sha((live/name).read_bytes()),contract['old'][name]['sha256'])
            for name in ('reporting_evidence.py','reporting_front.py'):self.assertFalse((live/name).exists())

    def test_concurrent_producer_and_direct_sender_see_only_whole_closures(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,contract=synthetic(Path(directory));outcomes=[];errors=[]
            def readers(entry,args):
                try:
                    for _ in range(8):outcomes.append(run(live/entry,*args))
                except BaseException as exc:errors.append(repr(exc))
            threads=[threading.Thread(target=readers,args=('producer_fragment_fixture.py',())),threading.Thread(target=readers,args=('operating_report.py',('deliver',)))]
            for thread in threads:thread.start()
            time.sleep(.03)
            protocol.publish(live,new,contract,checkpoint=lambda _:time.sleep(.015))
            for thread in threads:thread.join(timeout=15);self.assertFalse(thread.is_alive())
            self.assertEqual(errors,[]);self.assertEqual(len(outcomes),16)
            for row in outcomes:self.assertEqual(set(row['tags']),{row['generation']})
            self.assertIn('new',{row['generation'] for row in outcomes})

    def test_all_preimages_absences_and_candidate_pins_conflict_before_namespace_write(self):
        for side,names in [('old',protocol.NAMES),('new',protocol.NAMES)]:
            for name in names:
                with self.subTest(side=side,name=name),tempfile.TemporaryDirectory() as directory:
                    live,new,contract=synthetic(Path(directory));target=(live if side=='old' else new)/name
                    target.write_text('SYNTHETIC PIN DRIFT')
                    before=originals(live)
                    with self.assertRaises(ValueError):protocol.publish(live,new,contract)
                    self.assertEqual(originals(live),before)
                    self.assertFalse((live/'.qf-report-closure').exists())

    def test_hard_interrupt_each_commit_boundary_recovers_complete_old_without_report_writes(self):
        for point in ('after_first_stage_file','after_prepared','after_entry_replace','after_bridge','after_pointer_replace'):
            with self.subTest(point=point),tempfile.TemporaryDirectory() as directory:
                root=Path(directory);live,new,contract=synthetic(root)
                report=root/'sealed_report';report.mkdir();(report/'seal.json').write_text('SYNTHETIC_REPORT_UNCHANGED')
                spec_path=root/'spec.json';spec_path.write_bytes(protocol.raw_json(contract))
                code="import json,os,sys;sys.path.insert(0,sys.argv[1]);import closure_publish as p\ndef checkpoint(phase):\n if phase==sys.argv[5]:os._exit(91)\np.publish(sys.argv[2],sys.argv[3],json.load(open(sys.argv[4])),checkpoint=checkpoint)"
                result=subprocess.run([sys.executable,'-c',code,str(HERE/'candidate'),str(live),str(new),str(spec_path),point],env=ENV,capture_output=True,text=True,timeout=15)
                self.assertEqual(result.returncode,91,result.stderr)
                receipt=protocol.recover(live,contract)
                self.assertIn(receipt['status'],('RECOVERED_ORIGINAL_OLD','RECOVERED_OLD_CLOSURE'))
                self.assertEqual(set(run(live/'operating_report.py','deliver')['tags']),{'old'})
                self.assertEqual((report/'seal.json').read_text(),'SYNTHETIC_REPORT_UNCHANGED')
                control=protocol.control_path(live,protocol.validate_spec(contract))
                rows=[json.loads(line) for line in (control/'events.jsonl').read_text().splitlines()]
                self.assertEqual(rows[-1]['phase'],receipt['status'])

    def test_cas_recheck_before_bridge_rejects_drift_and_unknown_recovery_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,contract=synthetic(Path(directory))
            def drift(point):
                if point=='after_prepared':(live/'operating_report.py').write_text('SYNTHETIC_OTHER_WRITER')
            with self.assertRaisesRegex(ValueError,'EXPECTED_HASH_CONFLICT'):protocol.publish(live,new,contract,checkpoint=drift)
            self.assertEqual((live/'operating_report.py').read_text(),'SYNTHETIC_OTHER_WRITER')
            with self.assertRaisesRegex(ValueError,'UNKNOWN_ENTRY'):protocol.recover(live,contract)
            self.assertEqual((live/'operating_report.py').read_text(),'SYNTHETIC_OTHER_WRITER')

    def test_pointer_drift_or_generation_drift_rejects_before_business_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,contract=synthetic(Path(directory));protocol.publish(live,new,contract)
            control=protocol.control_path(live,protocol.validate_spec(contract))
            pointer=control/'active.json';old=pointer.read_bytes();pointer.write_text('{"generation":"arbitrary"}')
            result=subprocess.run([sys.executable,str(live/'operating_report.py'),'deliver'],env=ENV,capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,'')
            with self.assertRaisesRegex(ValueError,'UNKNOWN_POINTER'):protocol.recover(live,contract)
            pointer.write_bytes(old)
            path=control/'generations/new/reporting_snapshot.py';path.chmod(0o644);path.write_text("TAG='DRIFT'\n")
            result=subprocess.run([sys.executable,str(live/'operating_report.py'),'deliver'],env=ENV,capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,'')
            receipt=protocol.recover(live,contract)
            self.assertEqual(receipt['status'],'RECOVERED_OLD_CLOSURE')
            self.assertEqual(set(run(live/'operating_report.py','deliver')['tags']),{'old'})

    def test_cached_dependency_from_wrong_closure_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,contract=synthetic(Path(directory));protocol.publish(live,new,contract)
            code="import sys;sys.path.insert(0,sys.argv[1]);import reporting_snapshot;import operating_report"
            result=subprocess.run([sys.executable,'-c',code,str(live)],env=ENV,capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('CACHED_MODULE_CONFLICT',result.stderr)

    def test_writer_lock_wait_has_a_finite_failure_terminal(self):
        import fcntl
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'lock'
            with path.open('a+b') as owner,path.open('rb') as other:
                fcntl.flock(owner,fcntl.LOCK_EX)
                before=time.monotonic()
                with self.assertRaisesRegex(ValueError,'PUBLISH_LOCK_TIMEOUT'):
                    protocol.acquire_lock(other,fcntl.LOCK_EX,timeout=.06)
                self.assertLess(time.monotonic()-before,.3)

    def test_loader_wait_timeout_precedes_any_business_main(self):
        import fcntl
        with tempfile.TemporaryDirectory() as directory:
            live,new,contract=synthetic(Path(directory));protocol.publish(live,new,contract)
            control=protocol.control_path(live,protocol.validate_spec(contract))
            with (control/'writer.lock').open('a+b') as owner:
                fcntl.flock(owner,fcntl.LOCK_EX)
                before=time.monotonic()
                result=subprocess.run([sys.executable,str(live/'operating_report.py'),'deliver'],env=ENV,capture_output=True,text=True,timeout=8)
                self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,'')
                self.assertIn('REPORT_CLOSURE_LOAD_LOCK_TIMEOUT',result.stderr)
                self.assertLess(time.monotonic()-before,7)

    def test_two_publisher_cas_owners_cannot_both_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,contract=synthetic(Path(directory));arrived=threading.Event();resume=threading.Event()
            results=[];failures=[]
            def first():
                try:
                    def checkpoint(point):
                        if point=='after_prepared':
                            arrived.set()
                            if not resume.wait(5):raise RuntimeError('SYNTHETIC timeout')
                    results.append(protocol.publish(live,new,contract,checkpoint=checkpoint))
                except BaseException as exc:failures.append(repr(exc))
            def second():
                try:results.append(protocol.publish(live,new,contract))
                except BaseException as exc:failures.append(repr(exc))
            a=threading.Thread(target=first);a.start();self.assertTrue(arrived.wait(5))
            b=threading.Thread(target=second);b.start();time.sleep(.02);resume.set()
            for thread in (a,b):thread.join(10);self.assertFalse(thread.is_alive())
            self.assertEqual(len(results),1);self.assertEqual(len(failures),1)
            self.assertIn('EXISTING_TRANSACTION',failures[0])
            self.assertEqual(set(run(live/'operating_report.py','deliver')['tags']),{'new'})

    def test_exact_original_launchers_are_data_and_wrapper_activity_unchanged(self):
        import ast
        receipt=json.loads((HERE/'launcher-source-receipt.json').read_bytes())
        for row in receipt['files']:
            raw=(HERE/'inputs'/row['name']).read_bytes()
            self.assertEqual(len(raw),row['size_bytes']);self.assertEqual(protocol.sha(raw),row['sha256'])
        self.assertNotEqual(receipt['producer_interpreter'],receipt['sender_interpreter'])
        wrapper=Path(os.environ.get('QF_REPORT_WRAPPER','/workspace/quant-fabric/runtime/hub/daily_report_v6.py'))
        raw=wrapper.read_bytes();self.assertEqual(protocol.sha(raw),receipt['wrapper']['sha256'])
        parsed=ast.parse(raw);main=next(n for n in parsed.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        self.assertEqual(main.body[0].module,'operating_report')
        self.assertEqual(main.body[0].names[0].name,'main')
        self.assertEqual(main.body[1].value.func.id,'operating_main')
        producer=(HERE/'inputs/daily_report.sh').read_text()
        self.assertIn('run_step tmp_db_copy_sweep',producer)
        self.assertIn('run_step v6_evolution_shadow',producer)
        self.assertIn('flock -n 9',producer)
        sender=(HERE/'inputs/daily_report_deliver_existing.sh').read_text()
        self.assertNotIn('flock',sender)
        self.assertIn('/10_scripts/operating_report.py deliver',sender)

    def test_fixed_real_five_module_pins_identity_only_no_business_execution(self):
        contract=json.loads((HERE/'closure-contract.json').read_bytes())
        sources={'old':Path(os.environ.get('QF_REPORT_OLD_MODULES','/workspace/quant-fabric/runtime/hub')),'new':None}
        new_files={'operating_report.py':Path('/workspace/report-missing-pointer-r7/candidate/operating_report.py'),'reporting_snapshot.py':Path('/workspace/daily-report-evidence-r2/candidate/reporting_snapshot.py'),'reporting_dimensions.py':Path('/workspace/daily-report-evidence-r2/candidate/reporting_dimensions.py'),'reporting_evidence.py':Path('/workspace/daily-report-evidence-r2/candidate/reporting_evidence.py'),'reporting_front.py':Path('/workspace/report-adoption-preparation-r6/candidate/reporting_front.py')}
        supplied=os.environ.get('QF_REPORT_NEW_MODULES')
        if supplied:new_files={name:Path(supplied)/name for name in protocol.NAMES}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);live=root/'live';new=root/'new';live.mkdir();new.mkdir()
            for name in protocol.NAMES:
                if contract['old'][name] is not None:shutil.copyfile(sources['old']/name,live/name)
                shutil.copyfile(new_files[name],new/name)
            protocol.publish(live,new,contract)
            identity=run(live/'operating_report.py','--closure-identity')
            self.assertEqual(identity['generation'],'new');self.assertEqual(identity['files'],contract['new'])
            probe=run(HERE/'probe_import.py','--scripts',str(live),'--expected-spec-id',protocol.validate_spec(contract),'--expected-generation','new','--wrapper',str(Path(os.environ.get('QF_REPORT_WRAPPER','/workspace/quant-fabric/runtime/hub/daily_report_v6.py'))))
            self.assertFalse(probe['report_main_called']);self.assertEqual(probe['identity']['files'],contract['new'])
            for name,path in identity['source_paths'].items():self.assertEqual(protocol.sha(Path(path).read_bytes()),contract['new'][name]['sha256'])
            protocol.recover(live,contract)
            old=run(live/'operating_report.py','--closure-identity')
            self.assertEqual(old['generation'],'old')
            self.assertEqual(len(old['files']),3)

if __name__=='__main__':unittest.main()
