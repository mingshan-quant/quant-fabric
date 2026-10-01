"""Synthetic-only SQLite -> snapshot -> seal -> delivery -> evolution coverage."""
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest import mock

B = Path(__file__).resolve().parents[1]
END = datetime(2026, 9, 14, 22, tzinfo=timezone.utc)
START = END-timedelta(days=1)
NAMES = ('reporting_snapshot', 'reporting_dimensions', 'operating_report', 'evolution_sentinel', 'owner_attention_gate')


@contextlib.contextmanager
def bundle(kind='candidate'):
    previous = {name: sys.modules.get(name) for name in NAMES}
    loaded = {}
    try:
        for name in NAMES:
            path = B/kind/'10_scripts'/f'{name}.py'
            if not path.exists():
                path = B/'preimage/10_scripts'/f'{name}.py'
            module = types.ModuleType(name)
            module.__file__ = str(path)
            sys.modules[name] = module
            exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
            loaded[name] = module
        yield types.SimpleNamespace(s=loaded[NAMES[0]], d=loaded[NAMES[1]],
                                    r=loaded[NAMES[2]], e=loaded[NAMES[3]], g=loaded[NAMES[4]])
    finally:
        for name, value in previous.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False))


def fixture(root, s):
    (root/'14_ledgers').mkdir(parents=True)
    path = root/'14_ledgers/v8_canonical_core.sqlite3'
    c = sqlite3.connect(path)
    c.executescript('CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,command_id TEXT,commit_sha256 TEXT,created_at TEXT);'
        'CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY,commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT,UNIQUE(commit_seq,ordinal));'
        'CREATE TABLE kernel_meta(key TEXT PRIMARY KEY,value TEXT);')
    c.execute("INSERT INTO kernel_meta VALUES('writer_epoch','synthetic')")
    c.execute('INSERT INTO commits VALUES(0,?,?,?)', ('origin','a'*64,'2026-08-20T00:00:00+00:00'))
    c.commit();c.close()
    write(root/'00_root_seed/current_root_package.json', {'version':'SYNTHETIC_ROOT'})
    write(root/'14_ledgers/research_program_state.json', {'programs':[]})
    write(root/'14_ledgers/latest_node_state.json', {'workers':{}})
    write(root/'09_configs/research_programs_v1.json', {'schema_version':'governed_research_program_registry_v1','programs':[]})
    for name in ('daily_report.sh','daily_report_v6.py','daily_evolution_organ.py'):
        p=root/'10_scripts'/name;p.parent.mkdir(exist_ok=True)
        shutil.copyfile(B/'preimage/10_scripts'/name,p)
    write(root/'09_configs/hermes/cron/jobs.json', {'jobs':[{'id':'a0d694f41de7','name':'evolution-sentinel-daily',
        'enabled':True,'no_agent':True,'script':'evolution_sentinel.sh','schedule':{'expr':'0 9,21 * * *'},'workdir':str(root)}]})
    for name in ('daily_five_dimension_delta.jsonl','daily_five_dimension_snapshot.jsonl','profit_evolution_trace.jsonl',
                 'self_growth_decision.jsonl','worker_value_trace.jsonl'):
        write(root/'14_ledgers'/name, {'date':'2026-09-15'})


def insert(root, ledger, payload, at):
    c=sqlite3.connect(root/'14_ledgers/v8_canonical_core.sqlite3')
    seq=c.execute('SELECT MAX(commit_seq)+1 FROM commits').fetchone()[0]
    raw=json.dumps(payload,ensure_ascii=False,separators=(',',':'))
    sha=hashlib.sha256(raw.encode()).hexdigest()
    c.execute('INSERT INTO commits VALUES(?,?,?,?)',(seq,str(seq),sha,at.isoformat()))
    c.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?)',(str(seq),seq,0,str(root/'14_ledgers'/ledger),sha,raw))
    c.commit();c.close()


def task(s, *, tid=None, status='pending', at=START+timedelta(minutes=1)):
    return {'task_id':tid or s.DEVELOPMENT_TASKS[0], 'task_type':'freqtrade_min_backtest', 'status':status,
        'timestamp':at.isoformat(),'claimed_at':(START+timedelta(minutes=2)).isoformat(), 'claim_id':'synthetic-claim',
        'params':{'candidate_stage':'discovery','evidence_authority_class':'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
                  'research_only':True,'research_program_id':'synthetic-program'}}


def result(s, *, at=START+timedelta(hours=1), net='-1', valid=True, tid=None):
    return {'task_id':tid or s.DEVELOPMENT_TASKS[0], 'result_id':'synthetic-result','timestamp':at.isoformat(),
        'producer_attestation':{'runtime_identity':{'worker_version':'synthetic','boolean':True},
            'runtime_identity_match':True,'lineage':{'claim_id':'synthetic-claim'}},
        'details':{'structured_backtest_result':{'timerange':'SYNTHETIC',
            'native_execution_conformance':{'report':{'native_settings':{'backtest_run_end_ts':at.timestamp()},
                'observed':{'run_id':'synthetic-run' if valid else None,'runtime_version':'synthetic-engine'}}},
            'trade_cashflow_evidence':{'status':'VALID','evidence_class':'development','canonical_sha256':'b'*64,
                'count':{'observed':1},'totals':{'net_after_slippage':net,'stress_net':'-2','funding_pnl':'0'}}}},
        'not_allowlisted_private_body':'SYNTHETIC_DO_NOT_PROJECT'}


def snapshot(b, root, now=END+timedelta(seconds=16)):
    with mock.patch.object(b.s,'read_delivery_health',return_value=({'counts_complete':True,
            'counts':{'failed':0,'unknown':0,'unresolved_total':0}}, {'status':'READ','source_observed_at':now.isoformat()})):
        return b.s.collect_snapshot(root,window_end=END,observed_at=now)


class ReportClosureTests(unittest.TestCase):
    def setUp(self):
        (B/'tests/work').mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=B/'tests/work')
        self.root=Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_multipath_matches_all_old_sql_field_types_without_payload_body(self):
        with bundle() as b:
            obj=result(b.s);obj.update(task(b.s));obj['details']=result(b.s)['details']
            raw=json.dumps(obj,ensure_ascii=False)
            c=sqlite3.connect(':memory:')
            c.execute('CREATE TABLE outbox(payload_json TEXT)');c.execute('INSERT INTO outbox VALUES(?)',(raw,))
            for fields in (b.s.FIELDS,b.s.NON_ECONOMIC_FIELDS):
                old=','.join("json_extract(o.payload_json,'"+p+"')" for p in fields.values())
                expected=dict(zip(fields,c.execute('SELECT '+old+' FROM outbox o').fetchone()))
                actual=b.s._projection_row(fields,c.execute('SELECT '+b.s._projection_sql(fields)+' FROM outbox o').fetchone()[0])
                self.assertEqual(expected,actual)
                self.assertNotIn('SYNTHETIC_DO_NOT_PROJECT',json.dumps(actual))
            c.close()

    def test_current_query_has_one_projection_parse_and_one_transaction(self):
        with bundle() as b:
            fixture(self.root,b.s);insert(self.root,'tasks.jsonl',task(b.s),START+timedelta(minutes=1))
            sql=[];connect=sqlite3.connect
            def traced(*args,**kwargs):
                c=connect(*args,**kwargs);c.set_trace_callback(sql.append);return c
            with mock.patch.object(b.s.sqlite3,'connect',side_effect=traced):
                rows,source=b.s.read_canonical(self.root,END)
            self.assertEqual(source['status'],'READ');self.assertEqual(len(rows),1)
            queries=[q for q in sql if q.startswith('SELECT o.commit_seq')]
            self.assertEqual(len(queries),2)
            self.assertTrue(all(q.count('json_extract(')==2 for q in queries))
            self.assertEqual(sql.count('BEGIN'),1)
            self.assertIn('PRAGMA query_only=ON',sql)

    def test_missing_database_unknown_precise_no_file_created(self):
        with bundle() as b:
            rows,source=b.s.read_canonical(self.root,END)
            self.assertEqual(rows,[]);self.assertEqual(source['status'],'UNKNOWN')
            self.assertEqual(source['failure_reason'],'CANONICAL_DATABASE_UNAVAILABLE')
            self.assertEqual(source['failure_stage'],'OPEN_READ_ONLY_DATABASE')
            self.assertFalse((self.root/'14_ledgers/v8_canonical_core.sqlite3').exists())

    def test_timeout_preserves_unknown_with_safe_cause_and_stage(self):
        with bundle() as b:
            fixture(self.root,b.s)
            clock=[0.0]
            connect=sqlite3.connect
            class Connection:
                def __init__(self,*args,**kw):self.connection=connect(*args,**kw)
                def __getattr__(self,name):return getattr(self.connection,name)
                def execute(self,sql,*args):
                    if sql.startswith('SELECT o.commit_seq'):
                        clock[0]=2.0
                        error=sqlite3.OperationalError('SYNTHETIC_SENSITIVE_ERROR_BODY')
                        error.sqlite_errorname='SQLITE_INTERRUPT'
                        raise error
                    return self.connection.execute(sql,*args)
            with mock.patch.object(b.s.sqlite3,'connect',Connection), mock.patch.object(b.s.time,'monotonic',lambda:clock[0]):
                rows,source=b.s.read_canonical(self.root,END,timeout_seconds=1)
            self.assertEqual(rows,[]);self.assertEqual(source['status'],'UNKNOWN')
            self.assertEqual(source['failure_reason'],'CANONICAL_READ_TIME_BUDGET_EXCEEDED')
            self.assertEqual(source['failure_stage'],'READ_DEVELOPMENT_ROWS')
            self.assertNotIn('SYNTHETIC_SENSITIVE_ERROR_BODY',json.dumps(source))

    def test_missing_table_is_not_mislabeled_missing_database(self):
        with bundle() as b:
            fixture(self.root,b.s)
            c=sqlite3.connect(self.root/'14_ledgers/v8_canonical_core.sqlite3');c.execute('DROP TABLE outbox');c.close()
            rows,source=b.s.read_canonical(self.root,END)
            self.assertEqual(rows,[]);self.assertEqual(source['failure_stage'],'READ_DEVELOPMENT_DECLARATIONS')
            self.assertEqual(source['failure_reason'],'CANONICAL_QUERY_OR_PROJECTION_INVALID')

    def test_row_limit_fails_closed_and_names_phase(self):
        with bundle() as b:
            fixture(self.root,b.s);insert(self.root,'tasks.jsonl',task(b.s),START+timedelta(minutes=1))
            rows,source=b.s.read_canonical(self.root,END,row_limit=0)
            self.assertEqual(rows,[]);self.assertEqual(source['status'],'UNKNOWN')
            self.assertEqual(source['failure_reason'],'CANONICAL_ROW_LIMIT_EXCEEDED')
            self.assertEqual(source['failure_stage'],'READ_DEVELOPMENT_ROWS')

    def test_non_economic_row_limit_also_invalidates_whole_snapshot(self):
        with bundle() as b:
            fixture(self.root,b.s)
            p=task(b.s);p['task_type']='deepseek_harness_attestation';p['params']['parent_mission']=b.s.MISSION
            insert(self.root,'tasks.jsonl',p,START)
            rows,source=b.s.read_canonical(self.root,END,row_limit=0)
            self.assertEqual(rows,[]);self.assertEqual(source['failure_stage'],'READ_NON_ECONOMIC_METADATA')

    def test_unapproved_declaration_does_not_project_result(self):
        with bundle() as b:
            fixture(self.root,b.s);p=task(b.s);p['params']['candidate_stage']='holdout'
            insert(self.root,'tasks.jsonl',p,START);insert(self.root,'results.jsonl',result(b.s),START+timedelta(hours=1))
            rows,source=b.s.read_canonical(self.root,END)
            self.assertEqual(rows,[]);self.assertEqual(source['authorized_task_ids'],[])
            self.assertEqual(source['other_scopes'],'UNKNOWN_NOT_READ')

    def test_same_run_duplicate_receipt_one_negative_one_cohort_denominator(self):
        with bundle() as b:
            fixture(self.root,b.s);insert(self.root,'tasks.jsonl',task(b.s),START+timedelta(minutes=1))
            p=result(b.s);insert(self.root,'results.jsonl',p,START+timedelta(hours=1))
            insert(self.root,'results.jsonl',p,START+timedelta(hours=2))
            report=b.r.project_report(snapshot(b,self.root),as_of=END,generated_at=END+timedelta(seconds=16))
            m=report['seven_dimensions']['retrospective']['1d']['metrics']
            self.assertEqual(report['metrics']['economic_runs']['value'],1)
            self.assertEqual(m['development_negative']['value'],1)
            self.assertEqual(m['admission_to_evaluable']['numerator'],1)
            self.assertEqual(m['admission_to_evaluable']['denominator'],1)
            self.assertEqual(m['claimed_attempts']['value'],1)
            self.assertNotIn('SYNTHETIC_DO_NOT_PROJECT',json.dumps(report))
            self.assertIsNone(m['live_profit_usdt']['value'])
            self.assertIsNone(m['engineering_net_change']['value'])
            self.assertIsNone(m['owner_action_count']['value'])

    def test_exact_24h_half_open_boundary(self):
        with bundle() as b:
            fixture(self.root,b.s);insert(self.root,'tasks.jsonl',task(b.s),START)
            p=result(b.s,at=START);insert(self.root,'results.jsonl',p,START)
            p=result(b.s,at=END);p['details']['structured_backtest_result']['native_execution_conformance']['report']['observed']['run_id']='end-excluded'
            insert(self.root,'results.jsonl',p,END)
            report=b.r.project_report(snapshot(b,self.root),as_of=END,generated_at=END+timedelta(seconds=16))
            self.assertEqual(len(report['changes']),1)
            self.assertEqual(report['changes'][0]['event_time'],START.isoformat())
            self.assertEqual(b.s.stamp(report['window']['end'])-b.s.stamp(report['window']['start']),timedelta(hours=24))

    def test_every_unknown_metric_has_reason_when_economic_identity_gap(self):
        with bundle() as b:
            fixture(self.root,b.s);insert(self.root,'tasks.jsonl',task(b.s),START)
            insert(self.root,'results.jsonl',result(b.s,valid=False),START+timedelta(hours=1))
            report=b.r.project_report(snapshot(b,self.root),as_of=END,generated_at=END+timedelta(seconds=16))
            extension=report['seven_dimensions'];self.assertFalse(extension['retrospective']['1d']['economic_coverage_complete'])
            for dim in extension['dimensions']:
                for name,metric in dim['metrics'].items():
                    if metric['value'] is None:self.assertTrue(metric['reason'],name)

    def test_gap_committed_after_cutoff_not_retroactively_known(self):
        with bundle() as b:
            fixture(self.root,b.s);s=snapshot(b,self.root)
            s['operating_input']['all_event_gaps']=[{'received_at':(END-timedelta(seconds=1)).isoformat(),
                'committed_at':(END+timedelta(seconds=1)).isoformat()}]
            before=b.d.period(s,[],START,END,END);after=b.d.period(s,[],START,END,END+timedelta(seconds=2))
            self.assertTrue(before['economic_coverage_complete']);self.assertFalse(after['economic_coverage_complete'])
            self.assertEqual(before['metrics']['development_evaluable']['value'],0)
            self.assertIsNone(after['metrics']['development_evaluable']['value'])
            s['coverage_complete']=False;s['gaps']=copy.deepcopy(s['operating_input']['all_event_gaps'])
            report=b.r.project_report(s,as_of=END,generated_at=END+timedelta(seconds=16))
            self.assertTrue(report['coverage_complete']);self.assertEqual(report['gaps'],[])
            self.assertEqual(report['metrics']['economic_runs']['value'],0)

    def test_seal_delivery_same_identity_once_no_recollection(self):
        with bundle() as b:
            fixture(self.root,b.s);calls=[];sent=[]
            def collect(root,**kw):calls.append(1);return snapshot(b,root,kw['observed_at'])
            report=b.r.generate(self.root,end=END,now=END+timedelta(seconds=16),collector=collect)
            again=b.r.generate(self.root,end=END,now=END+timedelta(minutes=1),collector=collect)
            self.assertEqual(report,again);self.assertEqual(len(calls),1)
            def send(p,timeout):sent.append(p.read_bytes());return {'success':True,'message_id':'synthetic-only'}
            first=b.r.deliver(self.root,sender=send,now=lambda:END+timedelta(minutes=5))
            second=b.r.deliver(self.root,sender=send,now=lambda:END+timedelta(minutes=6))
            self.assertEqual(first,second);self.assertEqual(len(sent),1);self.assertEqual(len(calls),1)
            self.assertEqual(first['source_identity'],report['source_identity'])
            self.assertEqual(first['message_sha256'],hashlib.sha256(sent[0]).hexdigest())
            self.assertEqual(len(report['seven_dimensions']['dimensions']),7)
            self.assertTrue(all(d['source_identity']==report['source_identity'] for d in report['seven_dimensions']['dimensions']))

    def test_unknown_send_is_never_retried(self):
        with bundle() as b:
            fixture(self.root,b.s);b.r.generate(self.root,end=END,now=END,collector=lambda root,**kw:snapshot(b,root))
            calls=[]
            def send(p,timeout):calls.append(1);raise TimeoutError('synthetic')
            first=b.r.deliver(self.root,sender=send,now=lambda:END+timedelta(minutes=5))
            second=b.r.deliver(self.root,sender=send,now=lambda:END+timedelta(hours=2))
            self.assertEqual(first['status'],'UNKNOWN');self.assertEqual(first,second);self.assertEqual(len(calls),1)

    def test_evolution_uses_sealed_source_unknown_not_retirement(self):
        with bundle() as b:
            fixture(self.root,b.s);s=snapshot(b,self.root);s['source_watermarks']['canonical']['status']='UNKNOWN'
            s['source_watermarks']['canonical']['failure_reason']='CANONICAL_READ_TIME_BUDGET_EXCEEDED'
            s['coverage_complete']=False
            b.r.generate(self.root,end=END,now=END+timedelta(seconds=16),collector=lambda *a,**kw:s)
            value=b.e.evaluate(self.root,END+timedelta(hours=3))
            self.assertIn('REPORT_CANONICAL_SOURCE_UNAVAILABLE',[i['code'] for i in value['issues']])
            self.assertEqual(value['producer']['status'],'PRESENT_NOT_IN_CURRENT_DAILY_PATH')
            self.assertTrue((self.root/'10_scripts/daily_evolution_organ.py').is_file())
            self.assertEqual(value['operating_production']['status'],'SOURCE_OR_COVERAGE_UNKNOWN')

    def test_existing_attention_gate_dedup_state_survives_fresh_module_load(self):
        for iteration in range(2):
            with bundle() as b:
                g=b.g;g.ROOT=self.root;g.STATE=self.root/'attention-state.json';g.LOCK=self.root/'attention.lock';g.LEDGER=self.root/'attention.jsonl'
                at=END+timedelta(hours=3+12*iteration);g.now_iso=lambda:at.isoformat()
                p={'schema_version':b.e.SCHEMA,'observed_at':at.isoformat(),'issues':[b.e.issue('REPORT_CANONICAL_SOURCE_UNAVAILABLE','canonical_report')],
                   'report_id':str(iteration),'arbitrary_source_hash':str(iteration)}
                decision={}
                self.assertEqual(g.should_deliver(b.e.JOB_NAME,b.e.PREFIX+json.dumps(p),'evolution',decision=decision),iteration==0)
                self.assertFalse(decision['confirmed_sent_receipt'])
        rows=[json.loads(s) for s in (self.root/'attention.jsonl').read_text().splitlines()]
        self.assertEqual([r['action'] for r in rows],['DELIVER','SUPPRESS'])
        self.assertEqual(rows[0]['notification_id'],rows[1]['notification_id'])

    def test_material_change_recovery_and_unknown_delivery_no_blind_repeat(self):
        with bundle() as b:
            p={'issues':[b.e.issue('REPORT_CANONICAL_SOURCE_UNAVAILABLE','canonical_report')]}
            step=b.e.transition({},p,END,'UNKNOWN');previous={**step,'last_emitted_at':END.isoformat()}
            repeat=b.e.transition(previous,p,END+timedelta(hours=49),'UNKNOWN')
            self.assertFalse(repeat['emit']);self.assertEqual(repeat['reason'],'unconfirmed_delivery_no_blind_repeat')
            reminder=b.e.transition(previous,p,END+timedelta(hours=49),'DELIVERED');self.assertTrue(reminder['emit'])
            changed=b.e.transition(previous,{'issues':[b.e.issue('REPORT_PUBLICATION_MISSING_OR_INVALID','operating_daily')]},END,'UNKNOWN')
            self.assertTrue(changed['emit'])
            recovered=b.e.transition(previous,{'issues':[]},END,'UNKNOWN');self.assertTrue(recovered['emit'])
            self.assertFalse(b.e.transition(recovered,{'issues':[]},END,'UNKNOWN')['emit'])

    def test_behavioral_rollback_and_old_frozen_bytes_preserved(self):
        with bundle('preimage') as b:
            fixture(self.root,b.s);insert(self.root,'tasks.jsonl',task(b.s),START)
            insert(self.root,'results.jsonl',result(b.s,valid=False),START+timedelta(hours=1))
            old=b.r.generate(self.root,end=END,now=END+timedelta(seconds=16),collector=lambda root,**kw:snapshot(b,root))
            old_folder=b.r.directory(self.root,END)
            originals={str(p.relative_to(self.root)):p.read_bytes() for p in old_folder.rglob('*') if p.is_file()}
            self.assertTrue(any(i['code']=='OPERATING_DUTY_INVALID' for i in b.e.evaluate(self.root,END+timedelta(hours=3))['issues']))
        with bundle() as b:
            self.assertIsNotNone(b.r.read_ready(old_folder,END))
            fixed=b.r.project_report(snapshot(b,self.root),as_of=END,generated_at=END+timedelta(seconds=16))
            self.assertTrue(fixed['seven_dimensions']['retrospective']['1d']['metrics']['development_evaluable']['reason'])
        with bundle('preimage') as b:
            rolled=b.r.project_report(snapshot(b,self.root),as_of=END,generated_at=END+timedelta(seconds=16))
            self.assertIsNone(rolled['seven_dimensions']['retrospective']['1d']['metrics']['development_evaluable']['reason'])
            self.assertIsNotNone(b.r.read_ready(old_folder,END))
        with bundle() as b:
            fixed_again=b.r.project_report(snapshot(b,self.root),as_of=END,generated_at=END+timedelta(seconds=16))
            self.assertEqual(b.r.closed_fact_identity(fixed),b.r.closed_fact_identity(fixed_again))
        self.assertEqual(originals,{str(p.relative_to(self.root)):p.read_bytes() for p in old_folder.rglob('*') if p.is_file()})

    def test_candidate_seal_remains_readable_after_whole_bundle_rollback(self):
        with bundle() as b:
            fixture(self.root,b.s)
            new=b.r.generate(self.root,end=END,now=END+timedelta(seconds=16),collector=lambda root,**kw:snapshot(b,root))
            folder=b.r.directory(self.root,END)
            originals={p.name:p.read_bytes() for p in (folder/'revisions').iterdir()}
        with bundle('preimage') as b:
            ready=b.r.read_ready(folder,END)
            self.assertIsNotNone(ready)
            self.assertEqual(ready[0],new)
        self.assertEqual(originals,{p.name:p.read_bytes() for p in (folder/'revisions').iterdir()})


if __name__=='__main__':
    unittest.main(verbosity=2)
