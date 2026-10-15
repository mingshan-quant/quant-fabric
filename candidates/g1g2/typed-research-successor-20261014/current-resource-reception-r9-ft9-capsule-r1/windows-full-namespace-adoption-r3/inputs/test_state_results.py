"""Actual selected Worker bodies, real isolated files, fake original HTTP only."""
import ast
from copy import deepcopy
import hashlib
import io
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch
import unittest

HERE=Path(__file__).absolute().parents[1]
PKG=HERE/'candidate/package-source'
sys.path[:0]=[str(PKG),str(PKG),str(PKG/'resource191/runtime')]
import qf_active_state_results as C
import qf_worker_lifecycle as L
import qf_d_readonly_bootstrap as B


def functions(file,names,namespace,klass=None):
    tree=ast.parse(file.read_bytes())
    body=tree.body if klass is None else next(n.body for n in tree.body if isinstance(n,ast.ClassDef) and n.name==klass)
    nodes=[n for n in body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes}==set(names)
    return nodes


positive_ns=dict(Path=Path,decode=B.strict_json,deepcopy=deepcopy,MAX_RECORD=524288,
                 FIELD='original_finite_positive_D_initialization_reservation_v1',
                 stage=SimpleNamespace(b=B),c=SimpleNamespace(encoded=L._encoded),
                 need=lambda ok,code:B.need(ok,code),Completion=type('Completion',(),{}))
positive_file=PKG/'qf_d_finite_positive_operational_bootstrap_v6.py'
exec(compile(ast.Module(body=functions(positive_file,['preserve_active_state','require_active_state_clearable'],positive_ns),type_ignores=[]),str(positive_file),'exec'),positive_ns)
positive=SimpleNamespace(**{k:positive_ns[k] for k in ('preserve_active_state','require_active_state_clearable')})
sys.modules['qf_d_finite_positive_operational_bootstrap_v6']=positive
sys.modules['qf_host_handoff']=SimpleNamespace(note_ack=lambda *a:None,note_settled=lambda *a:True,claim_allowed=lambda *a:True)
sys.modules['qf_d_controlled_parent_participants_v1']=SimpleNamespace(enter=lambda *a:object(),leave=lambda *a:None)

selected=['_write_active_task_state','_research_d_atomic_active_state','_clear_active_task_state',
          '_restore_durable_task_state','_resume_interrupted_commit','submit_result','_flush_result_outbox',
          '_task_outbox_pending','_claim_context_for_task','claim_task','_ensure_autonomy_result_fields',
          '_autonomy_fields','_five_dimension_score','_release_local_task_after_commit','_queue_pending_result']
worker_file=PKG/'local_worker_client.py'
ns=dict(__file__=str(worker_file),Path=Path,json=json,os=os,Optional=__import__('typing').Optional,
        now_iso=lambda:'2026-10-15T02:00:00Z',retry_request=lambda fn,*a,**kw:fn(),VERSION='SOURCE_CANDIDATE')
nodes=functions(worker_file,selected,ns,'LocalWorker')
cls=ast.ClassDef(name='LocalWorker',bases=[],keywords=[],body=nodes,decorator_list=[])
module=ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[]))
exec(compile(module,str(worker_file),'exec'),ns)
Worker=ns['LocalWorker']
full_spec=importlib.util.spec_from_file_location('full_candidate_body',worker_file)
full_candidate=importlib.util.module_from_spec(full_spec)
sys.modules['full_candidate_body']=full_candidate
full_spec.loader.exec_module(full_candidate)
Worker=full_candidate.LocalWorker


class Client:
    base_url='https://offline.invalid'
    token='synthetic-not-a-credential'
    default_timeout=3
    def __init__(self,posts,fail=False):self.posts=posts;self.fail=fail
    def open(self,request,timeout):
        value=json.loads(request.data);self.posts.append(value)
        if self.fail:raise TimeoutError('synthetic lost reply')
        return io.BytesIO(json.dumps({'status':'received','task_id':value['task_id']}).encode())


class IntegratedTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.posts=[]
        self.task=dict(task_id='observer-fixture',task_type='asset_data_coverage',params={'pair':'fixture'},
                       claim_id='old-original-claim',worker_generation='old-original-generation',lease_token='synthetic')
        self.worker=self.make_worker()
        self.worker._write_active_task_state(self.task,'RUNNING')

    def make_worker(self):
        worker=Worker.__new__(Worker)
        worker.work_dir=self.root;worker._active_task_state_path=self.root/'active_task_state.json'
        worker.result_outbox_dir=self.root/'outbox/results';worker.result_outbox_dir.mkdir(parents=True,exist_ok=True)
        worker.evidence_outbox_dir=self.root/'outbox/evidence';worker.evidence_outbox_dir.mkdir(parents=True,exist_ok=True)
        worker.node_id='local-01';worker._runtime_instance_id='fresh-runtime-not-old-ticket'
        worker._research_d_state_lock=threading.RLock();worker.config={'current_task':self.task['task_id']}
        worker._current_claim_context={};worker.client=Client(self.posts)
        worker._research_outbox_for=lambda task,kind,default:default
        worker._research_note_ack=lambda *a:None
        worker._write_runtime_identity=lambda *a:{}
        worker._record_hub_http_success=lambda *a:None;worker._record_hub_http_failure=lambda *a:None
        worker.flush_outbox=worker._flush_result_outbox
        worker.logger=SimpleNamespace(info=lambda *a:None,warning=lambda *a:None,error=lambda *a:None)
        return worker

    def result(self,size=1706830):
        value={'status':'success','summary':'fixture-result','details':{'task_type':'asset_data_coverage','padding':''},'evidence_count':1}
        overhead=len(json.dumps(value,separators=(',',':')).encode())
        value['details']['padding']='x'*(size-overhead)
        self.assertEqual(len(json.dumps(value,separators=(',',':')).encode()),size)
        return value

    def commit(self,size=1706830):
        record=self.result(size)
        self.worker._write_active_task_state(self.task,'COMMITTING',result_record=record,result_status='success')
        state=C.read_state(self.worker)
        self.assertLessEqual(self.worker._active_task_state_path.stat().st_size,524288)
        self.assertIn(C.FIELD,state);self.assertNotIn('result_record',state)
        return record,state

    def test_large_results_1706830_and_2215419_stage_before_state(self):
        for size in (1706830,2215419):
            record,state=self.commit(size)
            pending,store,raw,meta=C.original(self.worker,self.task,state[C.FIELD])
            self.assertTrue(pending.exists());self.assertTrue((store/'original.json').exists())
            self.assertEqual(meta['payload']['details']['padding'],record['details']['padding'])
            self.assertEqual(self.posts,[])
            # Isolate the next original claim, never overwrite a live reference.
            if size==1706830:
                self.worker.submit_result(self.task['task_id'],'success',record['summary'],record['details'],self.task)
                self.worker._clear_active_task_state()
                self.task=dict(self.task,claim_id='second-original-claim')
                self.worker._write_active_task_state(self.task,'RUNNING')
                self.posts.clear()

    def test_restart_resume_one_POST_then_no_repost_and_reference_survives_ACK(self):
        record,state=self.commit()
        restart=self.make_worker()
        restored=restart._restore_durable_task_state()
        self.assertTrue(restored['restored'])
        self.assertEqual(restart._current_claim_context['worker_generation'],'old-original-generation')
        result=restart._resume_interrupted_commit()
        self.assertTrue(result['resumed']);self.assertEqual(len(self.posts),1)
        self.assertFalse(restart._active_task_state_path.exists())
        # Durable original is preserved after pending queue ACK deletion.
        _,store,_,_=C.original(restart,self.task,state[C.FIELD])
        self.assertTrue((store/'original.json').exists());self.assertTrue((store/'settled.json').exists())
        self.assertFalse(restart._resume_interrupted_commit()['resumed'])
        self.assertEqual(len(self.posts),1)

    def test_ACK_before_state_clear_restart_does_not_POST_again(self):
        record,state=self.commit()
        C.deliver(self.worker,self.task,state[C.FIELD])
        self.assertEqual(len(self.posts),1)
        restart=self.make_worker();restart._restore_durable_task_state();restart._resume_interrupted_commit()
        self.assertEqual(len(self.posts),1)

    def test_attempt_reply_loss_is_held_without_automatic_duplicate(self):
        record,state=self.commit();self.worker.client=Client(self.posts,fail=True)
        with self.assertRaises(C.StateCustodyError):
            self.worker.submit_result(self.task['task_id'],'success',record['summary'],record['details'],self.task)
        self.assertTrue(self.worker._active_state_recovery_held)
        restart=self.make_worker();restart._restore_durable_task_state()
        with self.assertRaises(C.StateCustodyError):restart._resume_interrupted_commit()
        self.assertEqual(len(self.posts),1)
        restart._active_state_recovery_held=True
        self.assertIsNone(restart.claim_task())

    def test_crash_after_original_stage_before_pending_or_state_recovers(self):
        record=self.result()
        ref=C.stage(self.worker,self.task,record)
        pending,store,_,_=C.original(self.worker,self.task,ref)
        pending.unlink()  # injected crash point: original durable, state still RUNNING
        restart=self.make_worker();restart._restore_durable_task_state()
        self.assertTrue(restart._resume_interrupted_commit()['resumed'])
        self.assertEqual(len(self.posts),1);self.assertTrue((store/'original.json').exists())

    def test_wrong_task_hash_path_generation_and_link_refused(self):
        record,state=self.commit();ref=state[C.FIELD]
        for field,value in (('sha256','0'*64),('filename','../outside.json')):
            bad=dict(ref,**{field:value})
            with self.assertRaises(ValueError):C.original(self.worker,self.task,bad)
        for key in ('task_id','claim_id','worker_generation'):
            task=dict(self.task,**{key:'different'})
            with self.assertRaises(ValueError):C.original(self.worker,task,ref)
        pending,store,raw,meta=C.original(self.worker,self.task,ref)
        os.link(store/'original.json',store/'hardlink')
        with self.assertRaises(ValueError):C.original(self.worker,self.task,ref)
        (store/'hardlink').unlink()
        original=store/'original.json';original.rename(store/'saved.json');original.symlink_to(store/'saved.json')
        with self.assertRaises(ValueError):C.original(self.worker,self.task,ref)
        self.assertEqual(self.posts,[])

    def test_missing_original_or_mutation_never_clears_or_sends(self):
        record,state=self.commit();pending,store,_,_=C.original(self.worker,self.task,state[C.FIELD])
        (store/'original.json').unlink()
        with self.assertRaises(C.StateCustodyError):self.worker._clear_active_task_state()
        self.assertTrue(self.worker._active_task_state_path.exists());self.assertTrue(pending.exists())
        self.assertTrue(self.worker._active_state_recovery_held);self.assertEqual(self.posts,[])

    def test_missing_active_pointer_with_managed_pending_is_HELD_not_claimed(self):
        self.commit();self.worker._active_task_state_path.unlink()
        self.worker._flush_result_outbox()
        self.assertTrue(self.worker._active_state_recovery_held)
        self.assertIsNone(self.worker.claim_task());self.assertEqual(self.posts,[])

    def test_D_UNKNOWN_reservation_preserved_exactly_and_not_cleared(self):
        marker={'schema':positive_ns['FIELD'],'status':'UNKNOWN','charged_bytes':268435456,'refund':False}
        state=C.read_state(self.worker);state[positive_ns['FIELD']]=marker
        self.worker._research_d_atomic_active_state(state)
        record,state=self.commit()
        self.assertEqual(state[positive_ns['FIELD']],marker)
        C.deliver(self.worker,self.task,state[C.FIELD])
        with self.assertRaises(C.StateCustodyError):self.worker._clear_active_task_state()
        self.assertEqual(C.read_state(self.worker)[positive_ns['FIELD']],marker)
        self.assertTrue(self.worker._active_state_recovery_held)

    def test_malformed_retained_marker_rejected_before_any_outbox_stage(self):
        state=C.read_state(self.worker);state[positive_ns['FIELD']]=None
        C.write(self.worker,state)
        before=self.worker._active_task_state_path.read_bytes()
        with self.assertRaises(C.StateCustodyError):self.commit()
        self.assertEqual(self.worker._active_task_state_path.read_bytes(),before)
        self.assertEqual(list(self.worker.result_outbox_dir.iterdir()),[])

    def test_existing_D_route_used_no_C_fallback(self):
        droot=self.root/'synthetic-D/original-result-outbox';droot.mkdir(parents=True)
        self.worker.config['research_d_io_required']=True
        self.worker._research_d_io=object()
        self.worker._research_outbox_for=lambda *a:droot
        record,state=self.commit()
        self.assertEqual(state[C.FIELD]['route'],'original_bound_D')
        restart=self.make_worker();restart.config['research_d_io_required']=True
        with self.assertRaises(C.StateCustodyError):C.original(restart,self.task,state[C.FIELD])
        self.assertEqual(list(restart.result_outbox_dir.glob('*.json')),[])

    def test_final_state_bound_and_old_preimage_retained_on_nonresult_oversize(self):
        before=self.worker._active_task_state_path.read_bytes()
        with self.assertRaises(C.StateCustodyError):
            self.worker._write_active_task_state(self.task,'RUNNING',other='x'*524288)
        self.assertEqual(self.worker._active_task_state_path.read_bytes(),before)
        self.assertTrue(self.worker._active_state_recovery_held)

    def test_original_four_callback_gate_blocks_large_staging_without_side_effects(self):
        before=self.worker._active_task_state_path.read_bytes()
        gate=sys.modules['qf_d_controlled_parent_participants_v1']
        with patch.object(gate,'enter',lambda *a:None),patch.object(gate,'held_result',lambda *a:{'status':'held'},create=True):
            with self.assertRaises(C.StateCustodyError):self.commit()
        self.assertEqual(self.worker._active_task_state_path.read_bytes(),before)
        self.assertEqual(list(self.worker.result_outbox_dir.iterdir()),[])
        self.assertEqual(self.posts,[])

    def test_actual_retention_checker_exact_new_shape(self):
        import qf_d_current_owner_domain as methods
        self.worker._runtime_source_hash=hashlib.sha256(worker_file.read_bytes()).hexdigest()
        check_ns=dict(methods=methods,ast=ast,Path=Path,stage=SimpleNamespace(b=B),need=B.need)
        exec(compile(ast.Module(body=functions(positive_file,['retention_methods'],check_ns),type_ignores=[]),str(positive_file),'exec'),check_ns)
        ns['LocalWorker']=Worker
        self.assertEqual(next(iter(check_ns['retention_methods'](self.worker).values())),self.worker._runtime_source_hash)

    def test_full_candidate_selected_bodies_and_real_four_callback_source_gate(self):
        spec=importlib.util.spec_from_file_location('full_candidate_source',worker_file)
        full=importlib.util.module_from_spec(spec);spec.loader.exec_module(full)
        for name in selected:
            self.assertEqual(getattr(full.LocalWorker,name).__code__,getattr(Worker,name).__code__,name)
        gate_spec=importlib.util.spec_from_file_location('actual_gate_for_test',PKG/'qf_d_controlled_parent_participants_v1.py')
        gate=importlib.util.module_from_spec(gate_spec);gate_spec.loader.exec_module(gate)
        receiver=full.LocalWorker.__new__(full.LocalWorker)
        receiver.__dict__.update(vars(self.worker))
        receiver._runtime_source_hash=hashlib.sha256(worker_file.read_bytes()).hexdigest()
        self.assertEqual(next(iter(gate.methods(receiver).values())),receiver._runtime_source_hash)

    def test_binary_writer_final_UTF8_boundary_exact_and_next_byte_refused(self):
        value={'padding':''}
        overhead=len(C.encoded(value))
        value['padding']='x'*(524288-overhead)
        C.write(self.worker,value)
        self.assertEqual(self.worker._active_task_state_path.stat().st_size,524288)
        before=self.worker._active_task_state_path.read_bytes()
        value['padding']+='x'
        with self.assertRaises(C.StateCustodyError):C.write(self.worker,value)
        self.assertEqual(before,self.worker._active_task_state_path.read_bytes())


if __name__=='__main__':
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(IntegratedTests))
    (HERE/'TEST_RESULTS.txt').write_text(stream.getvalue())
    print(stream.getvalue());raise SystemExit(not result.wasSuccessful())
