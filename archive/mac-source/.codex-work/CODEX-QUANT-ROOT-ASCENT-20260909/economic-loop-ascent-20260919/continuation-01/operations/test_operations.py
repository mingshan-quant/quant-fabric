import copy
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE/'candidate/10_scripts'))
import reporting_snapshot as s
import operating_report as r

NOW = datetime(2026,9,20,1,tzinfo=timezone.utc)
AT = '2026-09-19T16:00:00+00:00'


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root/'14_ledgers').mkdir()
        self.db = self.root/'14_ledgers/v8_canonical_core.sqlite3'
        self.c = sqlite3.connect(self.db)
        self.addCleanup(self.c.close)
        self.c.executescript('''
        CREATE TABLE kernel_meta(key TEXT PRIMARY KEY,value TEXT);
        INSERT INTO kernel_meta VALUES ('writer_epoch','test');
        CREATE TABLE commands(command_id TEXT PRIMARY KEY,command_type TEXT,status TEXT,created_at TEXT);
        CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,command_id TEXT UNIQUE,commit_sha256 TEXT,created_at TEXT);
        CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY,commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT,UNIQUE(commit_seq,ordinal));
        ''')
        self.seq = 0
        self.program = {'schema_version':'governed_research_program_v1','program_id':'future-new-program',
            'owner_contract':s.MISSION,'sample_class':s.PAIRED_SAMPLE,'research_only':True,
            'no_real_funds':True,'no_automatic_promotion':True,
            'trials':[{'trial_id':'new-trial','research_identity':{'mechanism':'new information'}}]}
        self.publish_program()
        self.task = {'task_id':'new-name-not-an-allowlist','task_type':'freqtrade_min_backtest',
            'status':'completed','timestamp':AT,'completed_at':AT,'claim_id':'c1','result_id':'r1',
            'target_node':'local-01','params':{'research_only':True,'candidate_stage':'discovery',
                'evidence_authority_class':s.PAIRED_SAMPLE,'research_program_id':self.program['program_id'],
                'research_program_sha256':s._program_digest(self.program),'research_program_trial_id':'new-trial',
                'research_semantic_sha256':s._program_digest(self.program['trials'][0]['research_identity'])}}
        self.result = {'task_id':self.task['task_id'],'timestamp':AT,'result_id':'r1',
            'producer_attestation':{'runtime_identity_match':True,'lineage':{'claim_id':'c1'}},
            'details':{'structured_backtest_result':{
                'native_execution_conformance':{'report':{'native_settings':{'backtest_run_end_ts':1750000000},
                    'observed':{'run_id':'native-r1','runtime_version':'2026.8'}}},
                'trade_cashflow_evidence':{'status':'VALID','evidence_class':'development','canonical_sha256':'a'*64,
                    'count':{'observed':2},'totals':{'net_after_slippage':'-1.25','stress_net':'-2'}}}}}
        self.result['details']['structured_backtest_result']['native_execution_conformance']['report']['native_settings']['backtest_run_end_ts']=datetime.fromisoformat(AT).timestamp()

    def publish_program(self):
        p=self.root/'11_packages/research_programs/p/program.json';p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(s.json_bytes(self.program))
        reg=self.root/'09_configs/research_programs_v1.json';reg.parent.mkdir(parents=True,exist_ok=True)
        reg.write_text(json.dumps({'schema_version':'governed_research_program_registry_v1',
            'programs':[{'path':str(p.relative_to(self.root)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'enabled':False}]}))

    def add(self, entries, at=AT, command_type='task_result_acceptance'):
        self.seq+=1;seq=self.seq
        self.c.execute('INSERT INTO commands VALUES (?,?,?,?)',(str(seq),command_type,'accepted',at))
        self.c.execute('INSERT INTO commits VALUES (?,?,?,?)',(seq,str(seq),'b'*64,at))
        for ordinal,(ledger,record) in enumerate(entries):
            raw=json.dumps(record)
            self.c.execute('INSERT INTO outbox VALUES (?,?,?,?,?,?)',(f'{seq}:{ordinal}',seq,ordinal,
                str(self.root/'14_ledgers'/ledger),hashlib.sha256(raw.encode()).hexdigest(),raw))
        self.c.commit()

    def read(self, **kwargs):
        return s._read_canonical_once(self.root,NOW,**kwargs)

    def test_new_registered_program_not_name_filtered(self):
        self.add([('results.jsonl',self.result),('tasks.jsonl',self.task)])
        rows,meta=self.read();self.assertEqual(meta['status'],'READ');self.assertTrue(meta['scope_complete'])
        self.assertEqual(meta['authorized_task_ids'],[self.task['task_id']])
        events,_,gaps=s.project_events(rows)
        self.assertEqual(len(events),1);self.assertEqual(gaps,[])
        self.assertEqual(events[0]['economic']['net_usdt'],'-1.25')

    def test_no_oos_metrics_selected(self):
        bad=copy.deepcopy(self.task);bad['params']['evidence_authority_class']='PROTECTED_OOS'
        self.add([('tasks.jsonl',bad),('results.jsonl',self.result)])
        rows,meta=self.read();self.assertEqual(rows,[]);self.assertEqual(meta['authorized_task_ids'],[])

    def test_result_only_unlinked_is_coverage_gap(self):
        self.add([('results.jsonl',self.result)])
        rows,meta=self.read();self.assertFalse(meta['scope_complete']);self.assertEqual(rows,[])

    def test_program_file_mutation_fail_closed(self):
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        (self.root/'11_packages/research_programs/p/program.json').write_text('{}')
        rows,meta=self.read();self.assertFalse(meta['scope_complete']);self.assertEqual(rows,[])

    def test_historical_program_via_explicit_hash_link_not_task_name(self):
        old=self.root/'11_packages/research_programs/historical/program.json'
        old.parent.mkdir(parents=True);old.write_bytes(s.json_bytes(self.program))
        self.program={**self.program,'program_id':'successor',
            'supersedes_engineering_program':{'path':str(old.relative_to(self.root)),
                'sha256':hashlib.sha256(old.read_bytes()).hexdigest()}}
        self.publish_program()
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        rows,meta=self.read()
        self.assertEqual(meta['status'],'READ');self.assertIn(self.task['task_id'],meta['authorized_task_ids'])
        self.assertEqual(len(s.project_events(rows)[0]),1)

    def test_corrupt_predecessor_is_not_implicit_legacy_permission(self):
        self.program['supersedes_engineering_program']={'path':'11_packages/research_programs/missing/program.json','sha256':'1'*64}
        self.publish_program()
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        rows,meta=self.read();self.assertEqual(rows,[]);self.assertFalse(meta['scope_complete'])

    def test_wrong_trial_hash_not_selected(self):
        self.task['params']['research_semantic_sha256']='0'*64
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        rows,meta=self.read();self.assertEqual(rows,[])

    def test_other_mission_not_selected(self):
        self.program['owner_contract']='elsewhere';self.publish_program()
        self.task['params']['research_program_sha256']=s._program_digest(self.program)
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        self.assertEqual(self.read()[0],[])

    def test_future_task_declaration_cannot_authorize_old_result(self):
        protected=copy.deepcopy(self.task);protected['params']['evidence_authority_class']='OOS'
        self.add([('tasks.jsonl',protected),('results.jsonl',self.result)])
        self.add([('tasks.jsonl',self.task)],at='2026-09-21T16:00:00+00:00')
        self.assertEqual(self.read()[0],[])

    def test_changed_task_scope_fail_closed(self):
        old=copy.deepcopy(self.task);old['params']['research_program_sha256']='f'*64
        self.add([('tasks.jsonl',old)])
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        rows,meta=self.read();self.assertEqual(meta['status'],s.UNKNOWN);self.assertEqual(rows,[])

    def test_replay_dedup_event_identity(self):
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        rows,meta=self.read();events,_,_=s.project_events(rows)
        self.assertEqual(len({e['event_id'] for e in events}),1)

    def test_limit_fail_closed(self):
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        rows,meta=self.read(row_limit=1);self.assertEqual(meta['status'],s.UNKNOWN)

    def test_timeout_reason_is_real_stage(self):
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        for _ in range(100):self.add([('tasks.jsonl',self.task)])
        _,meta=self.read(timeout_seconds=-1)
        self.assertEqual(meta['status'],s.UNKNOWN)
        self.assertIn(meta['failure_stage'],meta['stage_trace'])

    def test_dynamic_execution_separation(self):
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        out=s._read_execution_separations_once(self.root,NOW-timedelta(days=1),NOW,NOW)
        self.assertEqual(out['status'],'READ');self.assertEqual(out['buckets'],{'development_declared':1})

    def test_closed_window_end_excluded(self):
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)],at=NOW.isoformat())
        out=s._read_execution_separations_once(self.root,NOW-timedelta(days=1),NOW,NOW)
        self.assertEqual(out['status'],'READ');self.assertEqual(out['buckets'],{})

    def test_read_only_database_unchanged(self):
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        before=self.db.read_bytes();self.read();self.assertEqual(before,self.db.read_bytes())

    def test_result_claim_mismatch_fail_closed(self):
        self.result['producer_attestation']['lineage']['claim_id']='wrong'
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        self.assertEqual(self.read()[1]['status'],'UNKNOWN')

    def test_foreign_result_rejected_before_metrics_projection(self):
        self.result['task_id']='protected-other-task'
        self.add([('tasks.jsonl',self.task),('results.jsonl',self.result)])
        real=s._projection_row;calls=[]
        def audit(fields, raw):
            if fields is s.FIELDS:calls.append('economic_fields')
            return real(fields,raw)
        with patch.object(s,'_projection_row',side_effect=audit):
            self.assertEqual(self.read()[1]['status'],'UNKNOWN')
        self.assertEqual(calls,[])

    def test_r45_bounded_retry_kept(self):
        for reason, expected in [('SEPARATIONS_READ_TIME_BUDGET_EXCEEDED',2),('MISSING',1)]:
            with patch.object(s,'_read_execution_separations_once',return_value={
                    'status':'UNKNOWN','reason':reason,'failure_reason':reason}) as call:
                self.assertEqual(s.read_execution_separations(self.root,NOW,NOW,NOW)['status'],'UNKNOWN')
                self.assertEqual(call.call_count,expected)

    def test_no_name_gate_current_program_projection(self):
        p=self.root/'14_ledgers/research_program_state.json'
        p.write_text(json.dumps({'generated_at':NOW.isoformat(),'programs':[
            {'program_id':'completely-new','status':'READY','next_consumer':'existing'}]}))
        with patch.object(s,'read_canonical',return_value=([],{'status':'READ','first_commit_at':AT})), \
                patch.object(s,'read_execution_separations',return_value={'status':'READ'}), \
                patch.object(s,'read_delivery_health',return_value=({}, {'status':'OK'})), \
                patch.object(s,'read_paired_receipts',return_value=([],{'status':'UNKNOWN'})):
            snapshot=s.collect_snapshot(self.root,window_end=s.window_for(NOW)['end'],observed_at=NOW)
        self.assertEqual(snapshot['current_state']['programs'][0]['program_id'],'completely-new')

    def test_existing_fstat_guard_retained(self):
        p=self.root/'large.json'
        with p.open('wb') as f:f.truncate(4*1024*1024+1)
        obj,source=s._read_projection(self.root,'large.json',NOW)
        self.assertEqual(obj,{});self.assertEqual(source['status'],s.UNKNOWN)


class OwnerSummary(unittest.TestCase):
    def report(self):
        return {'metrics':{'economic_runs':{'value':0,'observed_count':0}},'changes':[],
            'current_state':{'observed_at':NOW.isoformat(),'programs_source_at':NOW.isoformat(),'active_tasks':[],
                'programs':[{'program_id':'done','status':'PROGRAM_COMPLETE','next_consumer':'existing/Hermes'}]},
            'reporting_health':{'first_blocker':None}}

    def test_missing_account_source_is_unknown_not_zero(self):
        v=r.owner_operating_summary(self.report())
        self.assertIsNone(v['real_account_orders']['value'])
        self.assertIsNone(v['realized_account_net_usdt']['value'])
        self.assertIn('UNKNOWN','\n'.join(r._owner_first_screen(self.report())))

    def test_program_done_does_not_claim_global_exhaustion(self):
        v=r.owner_operating_summary(self.report())
        self.assertEqual(v['first_observed_barrier']['status'],'UNKNOWN')
        self.assertEqual(v['first_observed_barrier']['reason'],'NEW_SUPPLY_ADMISSION_RECEIPT_NOT_BOUND')
        self.assertFalse(v['consumer_execution_proven'])

    def test_stale_program_does_not_restate_old_failure(self):
        x=self.report();x['current_state']['programs_source_at']=(NOW-timedelta(days=1)).isoformat()
        x['current_state']['programs'][0]['status']='WAIT_WORKER_OFFLINE'
        v=r.owner_operating_summary(x)
        self.assertEqual(v['first_observed_barrier']['reason'],'PROGRAM_SOURCE_STALE_OR_UNAVAILABLE')

    def test_report_source_failure_not_global_research_failure(self):
        x=self.report();x['reporting_health']={'first_blocker':'REPORT_CANONICAL_SOURCE_UNAVAILABLE','owner':'daily'}
        v=r.owner_operating_summary(x)
        self.assertEqual(v['first_observed_barrier']['scope'],'REPORT_SOURCE_ONLY')
        self.assertEqual(v['global_first_barrier'],'UNKNOWN')

    def test_real_active_receipt_prioritized_over_terminal_program(self):
        x=self.report();x['current_state']['active_tasks']=[{'task_id':'n','status':'claimed','target_node':'local-01'}]
        v=r.owner_operating_summary(x)
        self.assertEqual(v['first_observed_barrier']['scope'],'BOUND_ACTIVE_TASK')


class ReportPersistence(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.end=s.window_for(NOW)['end']

    def snapshot(self, root, *, window_end, observed_at):
        return {'schema_version':s.SCHEMA,'report_id':s.report_id(window_end),
            'window':s.window_for(window_end),'source_observed_at':s.iso(observed_at),'source_identity':'a'*64,
            'source_watermarks':{'canonical':{'status':'READ','authorized_task_ids':[]}},
            'coverage_complete':True,'events':[],'gaps':[],'account_trades':'UNKNOWN',
            'current_state':{'observed_at':s.iso(observed_at),'programs_source_at':s.iso(observed_at),
                'programs':[],'active_tasks':[]},'identities':{'root':{'version':'V9'}}}

    def test_seal_replay_and_first_screen_order(self):
        report=r.generate(self.root,end=self.end,now=NOW,collector=self.snapshot,publish_compat=False)
        self.assertIn('owner_operating_summary',report)
        folder=r.directory(self.root,self.end);body=(folder/'revisions/0001.md').read_text()
        self.assertLess(body.index('真实账户下单'),body.index('本期实际变化'))
        with patch.object(r,'collect_snapshot',side_effect=AssertionError('do not reread')):
            again=r.generate(self.root,end=self.end,now=NOW,collector=self.snapshot,publish_compat=False)
        self.assertEqual(report,again);self.assertEqual(len(list((folder/'revisions').glob('*.json'))),1)

    def test_legacy_sealed_pair_requires_delivery_custody(self):
        report=r.generate(self.root,end=self.end,now=NOW,collector=self.snapshot,publish_compat=False)
        folder=r.directory(self.root,self.end)
        report['schema_version']='operating_snapshot_v2'
        raw=s.json_bytes(report);body=b'original historical renderer\n'
        (folder/'revisions/0001.json').write_bytes(raw);(folder/'revisions/0001.md').write_bytes(body)
        pointer=json.loads((folder/'current.json').read_bytes())
        pointer['json']['sha256']=r._sha(raw);pointer['md']['sha256']=r._sha(body)
        (folder/'current.json').write_bytes(s.json_bytes(pointer))
        self.assertIsNone(r.read_ready(folder,self.end))
        (folder/'delivery_message.md').write_bytes(body)
        (folder/'delivery.json').write_bytes(s.json_bytes({'report_id':report['report_id'],'revision':1,
            'job_id':r.JOB_ID,'message_sha256':r._sha(body),'artifact':{'json_sha256':r._sha(raw),
            'md_sha256':r._sha(body),'seal_sha256':r._sha((folder/'seal.json').read_bytes())}}))
        self.assertIsNotNone(r.read_ready(folder,self.end))

    def test_delivery_implementation_ast_unchanged(self):
        import ast
        paths=[BASE/'preimage/10_scripts/operating_report.py',BASE/'candidate/10_scripts/operating_report.py']
        if not paths[0].exists():self.skipTest('source comparison recorded on Mac only')
        maps=[{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_text()).body
               if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))} for p in paths]
        for name in ('deliver','run_delivery','deliver_corrections','_queue_correction','generate','seal','closed_fact_identity'):
            self.assertEqual(maps[0][name],maps[1][name],name)


class SupplyProjection(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.policy={'schema_version':'research_development_supply_v1','policy_id':'p1','enabled':True,
            'research_only':True,'no_real_funds':True,'no_automatic_promotion':True}
        p=self.root/'11_packages/research_supply/p1/policy.json';p.parent.mkdir(parents=True)
        p.write_text(json.dumps(self.policy));self.policy_path=p
        reg=self.root/'09_configs/research_programs_v1.json';reg.parent.mkdir()
        reg.write_text(json.dumps({'development_supply':{'enabled':True,'path':str(p.relative_to(self.root)),
            'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}}))
        self.path=self.root/'14_ledgers/research_development_supply_state.json';self.path.parent.mkdir()
        self.state={'schema_version':'research_development_supply_v1','generated_at':NOW.isoformat(),
            'policy_id':'p1','policy_sha256':s._program_digest(self.policy),'status':'WAIT_MATERIAL_INPUT_OR_GOVERNANCE',
            'next_consumer':'Hermes','task_owner':'observer_candidate_bridge','economic_acceptance':False,
            'reopen_if':['material input or governance decision']}
        self.write()

    def write(self):self.path.write_text(json.dumps(self.state))

    def test_fresh_supply_shared_status_not_execution_receipt(self):
        view,source=s.read_research_supply(self.root,NOW)
        self.assertEqual(source['status'],'READ');self.assertEqual(view['status'],self.state['status'])
        self.assertFalse(view['consumer_execution_proven']);self.assertEqual(view['standing_recheck']['status'],'UNKNOWN')
        report={'current_state':{'research_supply':view},'reporting_health':{}}
        summary=r.owner_operating_summary(report)
        self.assertEqual(summary['first_observed_barrier']['scope'],'RESEARCH_DEVELOPMENT_SUPPLY_NOT_GLOBAL')
        self.assertFalse(summary['consumer_execution_proven'])

    def test_all_declared_supply_states_read_without_task_name_filter(self):
        for status in s.SUPPLY_STATUSES:
            self.state['status']=status;self.write()
            self.assertEqual(s.read_research_supply(self.root,NOW)[0]['status'],status)

    def test_stale_future_invalid_and_missing_supply_fail_closed(self):
        for at in (NOW-timedelta(hours=1),NOW+timedelta(seconds=1)):
            self.state['generated_at']=at.isoformat();self.write()
            self.assertEqual(s.read_research_supply(self.root,NOW)[0]['status'],'UNKNOWN')
        self.path.unlink()
        self.assertEqual(s.read_research_supply(self.root,NOW)[0]['status'],'UNKNOWN')

    def test_wrong_policy_and_economic_acceptance_fail_closed(self):
        self.state['policy_sha256']='0'*64;self.write()
        self.assertEqual(s.read_research_supply(self.root,NOW)[0]['status'],'UNKNOWN')
        self.state['policy_sha256']=s._program_digest(self.policy);self.state['economic_acceptance']=True;self.write()
        self.assertEqual(s.read_research_supply(self.root,NOW)[0]['status'],'UNKNOWN')

    def test_oversize_supply_does_not_become_zero(self):
        self.path.write_bytes(b' '*65537)
        view,source=s.read_research_supply(self.root,NOW)
        self.assertEqual(source['reason'],'SUPPLY_SOURCE_SIZE');self.assertEqual(view['status'],'UNKNOWN')

    def test_knowledge_clock_only_dedup_preserves_original_provenance(self):
        import ast
        path=BASE/'candidate/10_scripts/observer_knowledge_projection.py'
        if not path.exists():
            import observer_knowledge_projection as knowledge
            namespace=knowledge.__dict__
        else:
            tree=ast.parse(path.read_text())
            names={'semantic_sha','state_provenance','preserve_published_provenance'}
            namespace={'json':json,'digest':lambda raw:hashlib.sha256(raw).hexdigest(),
                'fail':lambda code:(_ for _ in ()).throw(ValueError(code))}
            exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),str(path),'exec'),namespace)
        view,source=s.read_research_supply(self.root,NOW)
        payload={'selector_source_generated_at':NOW.isoformat(),'runtime_facts':{'schema':'mission-live-facts/v4',
            'programs':[],'program_state_source':{'sha256':'a'*64,'bytes':100},
            'research_supply':{'view':view,'source':source}}}
        old=copy.deepcopy(payload)
        prior=namespace['state_provenance'](old)
        payload['runtime_facts']['research_supply']['view']['generated_at']='2026-09-20T01:10:00+00:00'
        payload['runtime_facts']['research_supply']['source'].update(sha256='b'*64,source_generated_at='2026-09-20T01:10:00+00:00',source_observed_at='2026-09-20T01:10:00+00:00')
        self.assertEqual(namespace['semantic_sha'](payload),namespace['semantic_sha'](old))
        frozen=namespace['preserve_published_provenance']({'payload':payload},{'program_state_provenance':prior})
        self.assertEqual(frozen['payload'],old)
        payload['runtime_facts']['research_supply']['view']['status']='IN_FLIGHT'
        self.assertNotEqual(namespace['semantic_sha'](payload),namespace['semantic_sha'](old))


if __name__=='__main__':
    unittest.main(verbosity=2)
