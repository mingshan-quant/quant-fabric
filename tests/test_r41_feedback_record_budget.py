"""N1/C2 real512KiB and original a469 transitions; temporary synthetic roots."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from test_windows_supply_core import fixture,result_event,S,F
from test_r41_feedback_reception import document
import feedback_state as J


class RecordBudget(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=fixture(Path(self.tmp.name))
    def tearDown(self):self.tmp.cleanup()
    def state(self):return S.load(self.root/'state/feedback_consumed.json')
    @staticmethod
    def wait(*a,**kw):return []

    def seed187(self,target=523871):
        stamp='2026-10-24T00:00:00Z';docs={};refs={}
        first=S.canonical(document([result_event(i) for i in range(1,8)]))
        docs[S.digest(first)]=first
        for n in range(1,188):
            row=result_event(n)
            raw=first if n<=7 else F._row_evidence(document([row]),S.canonical(document([row])),
                                                  'CANONICAL_CALLER_INPUT_NOT_WIRE',row)
            docs[S.digest(raw)]=raw;refs[n]={'sha256':S.digest(raw),'bytes':len(raw),
                'representation':'HTTP_BODY_AS_RECEIVED' if n<=7 else 'CANONICAL_PARSED_RESULT_ROW_NOT_HTTP_BODY'}
        blob=io.BytesIO()
        with zipfile.ZipFile(blob,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            for digest,raw in sorted(docs.items()):archive.writestr(digest+'.json',raw)
        packed=blob.getvalue();name='pack-'+S.digest(packed)+'.zip'
        folder=self.root/'state/feedback_sources';folder.mkdir()
        (folder/name).write_bytes(packed)
        state={'consumed':[],'receptions':{},'successor_followups':{},'result_events':{},
            'rejected_results':{},'cursor_by_run':{'r1':0},'legacy_padding':''}
        for n in range(1,188):
            row=result_event(n);key=F.result_key(row);ref={**refs[n],'path':'state/feedback_sources/'+name}
            parent={'event_id':row['event_id'],'result_key':key,'run_id':row['run_id'],
                'package_sha256':row['package_sha256'],'trade_id':n,'result_type':'ROUND_CLOSED','sequence':n}
            state['receptions'][key]={'identity':{k:row.get(k) for k in F.IDENTITY_FIELDS},'event':row,
                'received_at':stamp,'origin':'CURRENT_GET','first_event_sha256':S.digest(row),
                'source_ref':ref,'status':'DURABLY_RECEIVED','application':'NOT_APPLIED'}
            state['successor_followups'][key]={'status':'WAITING_LEGAL_CANDIDATE','parent':parent,
                'intent_at':stamp,'waiting_since':stamp,'checked_at':stamp,'next_check_utc':stamp,
                'historical_consumption_preserved':False,'responsible_program':'producer.loop.SideWork',
                'release_condition':'Original finite replenish returns an untried authorized candidate; no replay or OOS tuning.'}
        state['first_full_get']={**refs[1],'path':'state/feedback_sources/'+name}
        needed=target-len(S.canonical(state))-1;self.assertGreaterEqual(needed,0)
        state['legacy_padding']='p'*needed
        S.atomic(self.root/'state/feedback_consumed.json',state)
        self.assertEqual((self.root/'state/feedback_consumed.json').stat().st_size,target)
        return state

    def test_actual512KiB_read_and_write_boundaries_are_unchanged(self):
        path=self.root/'state/boundary.json';value={'p':''}
        value['p']='x'*(524288-len(S.canonical(value))-1)
        S.atomic(path,value);self.assertEqual(path.stat().st_size,524288)
        self.assertEqual(S.load(path),value)
        with self.assertRaisesRegex(ValueError,'control_state_bound'):S.atomic(path,{'p':value['p']+'x'})
        self.assertEqual(S.load(path),value)
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'control_file_boundary'):S.load(path)

    def test_original_process_lock_blocks_second_process_not_lock_file_existence(self):
        path=self.root/'state/.core-feedback.lock'
        producer=Path(S.__file__).parent
        script=('import sys\nfrom pathlib import Path\nsys.path.insert(0,'+repr(str(producer))+')\n'
            'import supply_core as S\ntry:\n with S.lock(Path('+repr(str(path))+'),wait=False): print("OWNED")\n'
            'except BlockingIOError: print("BLOCKED")\n')
        with S.lock(path):
            blocked=subprocess.run([sys.executable,'-B','-c',script],capture_output=True,text=True,timeout=10)
            self.assertEqual(blocked.returncode,0);self.assertEqual(blocked.stdout.strip(),'BLOCKED')
        self.assertTrue(path.exists())
        owned=subprocess.run([sys.executable,'-B','-c',script],capture_output=True,text=True,timeout=10)
        self.assertEqual(owned.stdout.strip(),'OWNED')

    def test_two_actual_processes_same_feedback_create_one_original_job(self):
        producer=Path(S.__file__).parent
        script=('import sys,json\nfrom pathlib import Path\nsys.path[:0]='+repr([str(producer),str(Path(__file__).resolve().parents[1]/'producer')])+'\n'
            'import consume_feedback as F\nF.consume(Path('+repr(str(self.root))+'),json.loads('
            +repr(json.dumps(document([result_event()])))+'))\n')
        processes=[subprocess.Popen([sys.executable,'-I','-B','-c',script],stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(2)]
        for process in processes:
            out,err=process.communicate(timeout=15);self.assertEqual(process.returncode,0,err.decode())
        self.assertEqual(len(S.jobs(self.root)),1)
        self.assertEqual(len(self.state()['receptions']),1)

    def test_523871_legacy_root_accepts188_and_phase2_visits_all_without_raising_cap(self):
        original=self.seed187();raw=(self.root/'state/feedback_consumed.json').read_bytes();calls=[]
        report=F.consume(self.root,document([result_event(188)]),lambda *a,**kw:calls.append(kw['parent_feedback']) or [])
        self.assertEqual(report['durably_received'],1);self.assertEqual(len(calls),188)
        self.assertEqual(len(self.state()['receptions']),188)
        control=json.loads((self.root/'state/feedback_consumed.json').read_bytes())
        self.assertEqual(control['feedback_layout'],J.LAYOUT)
        ref=control['legacy_root_ref'];archived=self.root/'state/feedback_records_v1'/ref['filename']
        self.assertEqual(archived.read_bytes(),raw)
        self.assertEqual(self.state()['legacy_padding'],original['legacy_padding'])
        self.assertLess((self.root/'state/feedback_consumed.json').stat().st_size,524288)
        self.assertLessEqual(report['record_store']['reserved_bytes'],4*1024*1024)
        self.assertFalse(report['record_write_failures'])

    def test_job_created_then_result_write_fails_other186_continue_restart_reuses_original_job(self):
        self.seed187();first=F.result_key(result_event(1));calls=[];failed=[False]
        original=S.atomic
        def fault(path,record):
            if Path(path).name==J._filename(first) and (record.get('successor_followups') or {}).get('status')=='SUCCESSOR_RESERVED' and not failed[0]:
                failed[0]=True;raise OSError('synthetic_after_real_job_before_commit')
            return original(path,record)
        def run(root,**kw):
            calls.append(kw['parent_feedback']['result_key'])
            return S.replenish(root,**kw) if kw['parent_feedback']['result_key']==first else []
        with patch.object(S,'atomic',fault):report=F.consume(self.root,document([]),run)
        self.assertTrue(failed[0]);self.assertEqual(len(calls),187)
        self.assertEqual(self.state()['successor_followups'][first]['status'],'RESERVATION_INTENT')
        jobs=[j for j in S.jobs(self.root) if j.get('parent_feedback',{}).get('result_key')==first]
        self.assertEqual(len(jobs),1);before=copy.deepcopy(jobs[0])
        calls.clear();report=F.consume(self.root,document([]),run)
        self.assertEqual(len(calls),187)
        self.assertEqual(self.state()['successor_followups'][first]['status'],'SUCCESSOR_RESERVED')
        self.assertEqual([j for j in S.jobs(self.root) if j.get('parent_feedback',{}).get('result_key')==first],[before])
        self.assertEqual(report['new_results'],1);self.assertEqual(report['applied_results'],0)

    def test_ack_write_failure_reuses_first_plan_no_source_orphan_growth(self):
        self.seed187();key=F.result_key(result_event(188));original=S.atomic
        def fault(path,record):
            if Path(path).name==J._filename(key) and record.get('receptions') is not None:
                raise OSError('synthetic_ack_commit_failure')
            return original(path,record)
        counts=[]
        with patch.object(S,'atomic',fault):
            for n in range(3):
                row=dict(result_event(188),observed_at='2026-10-24T16:00:0'+str(n)+'Z',snapshot_sha256=('%064x'%(n+1)))
                calls=[];r=F.consume(self.root,document([row]),lambda *a,**kw:calls.append(kw['parent_feedback']) or [])
                self.assertEqual(len(calls),187)
                self.assertEqual(r['durably_received'],0)
                docs,_,_=F._source_inventory(self.root);counts.append((len(docs),sum(map(len,docs.values()))))
        self.assertEqual(counts,[counts[0]]*3)
        self.assertNotIn(key,self.state()['receptions'])
        report=F.consume(self.root,document([]),self.wait)
        self.assertEqual(report['durably_received'],1)
        self.assertEqual(len(self.state()['receptions']),188)
        self.assertEqual(self.state()['receptions'][key]['event']['observed_at'],'2026-10-24T16:00:00Z')

    def test_total_record_budget_full_blocks_new_source_but_not_prior_dispositions(self):
        self.seed187();F.consume(self.root,document([]),self.wait)
        store=J.Store(self.root);used=store.usage()['reserved_bytes'];before=F._source_inventory(self.root)[0]
        calls=[]
        with patch.object(J,'MAX_TOTAL',used):
            report=F.consume(self.root,document([result_event(188)]),lambda *a,**kw:calls.append(kw['parent_feedback']) or [])
        self.assertEqual(len(calls),187);self.assertEqual(report['durably_received'],0)
        self.assertGreater(report['record_capacity_waits'],0)
        self.assertEqual(F._source_inventory(self.root)[0],before)
        self.assertEqual(len(self.state()['receptions']),187)

    def test_continuous_new_rows_over200_and_across_source_day_preserve_original_keys(self):
        original=self.seed187();keys=set(original['receptions'])
        for start,end,day in ((188,201,24),(201,234,25)):
            for n in range(start,end):
                doc=document([result_event(n)],generated_at='2026-10-%02dT16:00:00Z'%day)
                r=F.consume(self.root,doc,self.wait);self.assertEqual(r['durably_received'],1)
        state=self.state();self.assertEqual(len(state['receptions']),233)
        self.assertTrue(keys<=set(state['receptions']))
        self.assertEqual(state['cursor_by_run']['r1'],0)
        self.assertEqual(state['transport']['global_coverage'],'UNKNOWN_NO_FULL_STREAM_PAGINATION_V1')
        usage=J.Store(self.root).usage();self.assertLessEqual(usage['reserved_bytes'],J.MAX_TOTAL)
        print(json.dumps({'N1_across_windows':233,'root_bytes':usage['root_bytes'],'record_reserved_bytes':usage['reserved_bytes']}))

    def old_module(self):
        path=Path(__file__).parent/'source_fixtures/r41/consume_feedback_a4690093.py'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),'a4690093f91a928d552777bdf90c9cbea2c531928e347a8bc330df954a7ea129')
        spec=importlib.util.spec_from_file_location('synthetic_original_a469',path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

    def test_actual_a469_successor_reserved_is_preserved_and_never_reserved_again(self):
        old=self.old_module();event=result_event();key=F.result_key(event)
        old.consume(self.root,document([event]),S.replenish)
        before=S.load(self.root/'state/feedback_consumed.json');entry=copy.deepcopy(before['result_events'][key])
        jobs=copy.deepcopy(S.jobs(self.root))
        report=F.consume(self.root,document([event]),lambda *a,**kw:self.fail('old_reserved_repeated'))
        self.assertEqual(self.state()['result_events'][key],entry)
        self.assertEqual(self.state()['cursor_by_run'],before['cursor_by_run'])
        self.assertEqual(S.jobs(self.root),jobs);self.assertEqual(report['new_results'],0)

    def test_actual_a469_pending_wait_uses_same_parent_and_intent_before_real_replenish(self):
        old=self.old_module();event=result_event();key=F.result_key(event)
        old.consume(self.root,document([event]),self.wait)
        before=S.load(self.root/'state/feedback_consumed.json');parent=copy.deepcopy(before['pending_result']['parent'])
        def real(root,**kw):
            self.assertEqual(kw['parent_feedback'],parent)
            self.assertEqual(J.Store(root).record(key)['successor_followups']['status'],'RESERVATION_INTENT')
            self.assertEqual(S.load(root/'state/feedback_consumed.json')['pending_result'],before['pending_result'])
            return S.replenish(root,**kw)
        report=F.consume(self.root,document([]),real)
        self.assertEqual(report['new_results'],1)
        self.assertNotIn('pending_result',self.state())
        self.assertEqual(self.state()['result_events'][key]['result'],'SUCCESSOR_RESERVED')
        jobs=[j for j in S.jobs(self.root) if j.get('parent_feedback')==parent];self.assertEqual(len(jobs),1)
        self.assertEqual(F.consume(self.root,document([]),lambda *a,**kw:self.fail('repeat'))['new_results'],0)

    def test_pending_not_cleared_before_durable_result_and_root_metadata_retry_never_repeats_job(self):
        old=self.old_module();event=result_event();key=F.result_key(event)
        old.consume(self.root,document([event]),self.wait)
        F.consume(self.root,document([]),self.wait)
        original=S.atomic
        def root_failure(path,value):
            if Path(path).name=='feedback_consumed.json':raise ValueError('control_state_bound')
            return original(path,value)
        with patch.object(S,'atomic',root_failure):
            report=F.consume(self.root,document([]),S.replenish)
        self.assertTrue(report['metadata_write_failed'])
        self.assertEqual(self.state()['result_events'][key]['result'],'SUCCESSOR_RESERVED')
        self.assertIn('pending_result',self.state())
        self.assertEqual(len(S.jobs(self.root)),1)
        F.consume(self.root,document([]),lambda *a,**kw:self.fail('committed_job_must_not_repeat'))
        self.assertNotIn('pending_result',self.state())
        self.assertEqual(len(S.jobs(self.root)),1)

    def test_read_facade_is_readonly_and_one_unreadable_key_does_not_starve_other_keys(self):
        F.consume(self.root,document([result_event(1),result_event(2)]),self.wait)
        store=J.Store(self.root);bad=F.result_key(result_event(1))
        path=store.folder/J._filename(bad);path.write_bytes(path.read_bytes()+b'X')
        before={str(p):p.read_bytes() for p in store.folder.iterdir()}
        state=self.state();self.assertEqual(len(state['_feedback_record_errors']),1)
        self.assertEqual(before,{str(p):p.read_bytes() for p in store.folder.iterdir()})
        calls=[];report=F.consume(self.root,document([]),lambda *a,**kw:calls.append(kw['parent_feedback']['trade_id']) or [])
        self.assertEqual(calls,[2])
        self.assertEqual(report['reception_status'],'CONTROL_RECORD_WAIT')
        self.assertTrue(S.unresolved_feedback(self.root))


if __name__=='__main__':unittest.main(verbosity=2)
