"""New bounded synthetic tests only: no production reader/service/model calls."""
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'candidate'))
import runtime_visibility as v
import canonical_headers as h

NOW='2026-10-06T09:30:00Z'
OBS='2026-10-06T09:29:50Z'
EVT='2026-10-06T09:29:00Z'
PIN='a'*64


def obs(data,complete=True):
    return v.observation(data,source_version='synthetic_offline_1',source_hash=PIN,
        source_hash_kind='OBSERVATION',observed_at=OBS,collected_at=NOW,
        event_at=EVT,coverage_complete=complete)


def header(kind,tid,seq,ordinal,**kw):
    return {'kind':kind,'task_id':tid,'commit_seq':seq,'ordinal':ordinal,
            'payload_sha256':PIN,'committed_at':EVT,'timestamp':EVT,**kw}


def fixture():
    req={'schema':v.REQUEST_SCHEMA,'operation':v.OPERATION,'mission':v.MISSION,
         'request_id':'readonly-state-20261006-r1','issued_at':EVT,'task_ids':[]}
    canonical={'rows':[
        header('task','running-task',2,0,status='running',claim_id='claim-2',target_node='local-01'),
        header('task','doctor-task',1,0,status='completed',claim_id='claim-1',result_id='result-1'),
        header('result','doctor-task',1,1,result_id='result-1',result_claim_id='claim-1',engine_started=False)],
        'truncated':False,'watermark':{'commit_seq':2,'commit_sha256':PIN,'created_at':EVT}}
    sources={
        'services':obs({**dict.fromkeys(v.SERVICES,'active'),'extra.service':'active','secret':'SYNTHETIC_SECRET'}),
        'workers':obs({'workers':{'local-01':{'last_seen':EVT,'current_task':'running-task',
            'current_claim_id':'claim-2','current_mode':'light','runtime_pid':123,
            'auth_token':'SYNTHETIC_SECRET','canonical_runtime_observed_at':EVT,
            'canonical_runtime_freshness_proven':True,'canonical_authoritative':True}}}),
        'canonical':obs(canonical),
        'programs':obs({'generated_at':'2026-10-01T00:00:00Z','status':'WAITING',
            'programs':[{'program_id':'program-1','status':'HELD','next_consumer':'Hermes','prompt':'SYNTHETIC_SECRET'}]}),
        'supply':obs({'generated_at':'2026-10-01T00:00:00Z','status':'EXPOSED_DEVELOPMENT','next_consumer':'Hermes'}),
        'report_summary':obs({'window':{'start':'2026-10-04T22:00:00Z','end':'2026-10-05T22:00:00Z'},
            'coverage_complete':True,'counts':{'operations':4,'other':6,'economic':0},'account_net':123})}
    return req,sources


class ViewTests(unittest.TestCase):
    def setUp(self):self.req,self.src=fixture()
    def view(self):return v.project(self.req,self.src,generated_at=NOW)
    def change(self,slot,key,value):
        self.src[slot]['data'][key]=value
        self.src[slot]['source']['projection_sha256']=v.digest(self.src[slot]['data'])
    def test_positive_deterministic_sanitized_semantics(self):
        out=self.view();self.assertEqual(out,self.view())
        raw=v.encoded(out).decode();self.assertNotIn('SYNTHETIC_SECRET',raw)
        self.assertNotIn('auth_token',raw);self.assertNotIn('account_net',raw)
        self.assertEqual(out['worker']['worker_load_mode'],'light')
        self.assertEqual(out['worker']['trading_mode'],'UNKNOWN')
        self.assertEqual(out['canonical']['active_header_count'],1)
        self.assertEqual(out['canonical']['worker_link'],'BOUND_REPORTED_TASK_CLAIM_NOT_ENGINE_EXECUTION')
        doctor=next(t for t in out['canonical']['tasks'] if t['task_id']=='doctor-task')
        self.assertTrue(doctor['historical_lifecycle_not_current_run'])
        self.assertEqual(doctor['engine_status'],'REPORTED_NOT_STARTED')
        self.assertEqual(out['canonical']['engine_acceptance'],'UNKNOWN')
        self.assertIsNone(out['realized_net']);self.assertIsNone(out['real_account_orders'])
        self.assertEqual(out['closed_window']['counts']['economic'],0)
        self.assertEqual(out['research']['programs']['freshness']['status'],'STALE')
        self.assertEqual(out['research']['supply']['freshness']['status'],'STALE')
    def test_missing_sources_do_not_create_zero(self):
        self.src={};out=self.view()
        self.assertEqual(out['source_watermarks']['workers']['status'],'NOT_CONNECTED')
        self.assertIsNone(out['canonical']['active_header_count'])
        self.assertIsNone(out['closed_window']['counts']['economic'])
    def test_projection_drift_fails_closed(self):
        self.src['workers']['data']['workers']['local-01']['current_task']='different'
        self.assertEqual(self.view()['source_watermarks']['workers']['status'],'UNKNOWN')
        self.assertEqual(self.view()['worker']['status'],'UNKNOWN')
    def test_unknown_not_connected_not_applicable_remain_distinct(self):
        self.src['workers']['source']['status']='NOT_APPLICABLE'
        self.src['report_summary']['source']['status']='UNKNOWN'
        del self.src['services']
        out=self.view()
        self.assertEqual(out['worker']['status'],'NOT_APPLICABLE')
        self.assertEqual(out['closed_window']['status'],'UNKNOWN')
        self.assertEqual(out['services'][0]['source_status'],'NOT_CONNECTED')
    def test_time_roles_stale_and_future(self):
        self.change('workers','workers',{'local-01':{'last_seen':'2026-10-01T00:00:00Z','current_mode':'medium'}})
        self.assertEqual(self.view()['worker']['freshness']['status'],'STALE')
        self.change('workers','workers',{'local-01':{'last_seen':NOW}})
        self.assertEqual(self.view()['worker']['status'],'UNKNOWN')
        self.change('programs','generated_at',NOW)
        self.assertEqual(self.view()['research']['programs']['freshness']['status'],'UNKNOWN')
    def test_old_service_health_is_not_current_health(self):
        self.src['services']['source'].update(source_observed_at='2026-10-01T00:00:00Z',event_at=None)
        self.assertEqual(self.view()['services'][0]['freshness']['status'],'STALE')
    def test_source_clock_and_hash_kind_conflicts(self):
        for name,value in [('source_observed_at','2026-10-07T00:00:00Z'),('received_at',EVT),('sha256','bad'),('hash_kind','FILE_ASSUMED')]:
            with self.subTest(name=name):
                req,src=fixture();src['services']['source'][name]=value
                out=v.project(req,src,generated_at=NOW)
                self.assertEqual(out['source_watermarks']['services']['status'],'UNKNOWN')
    def test_result_claim_commit_and_duplicate_fail_closed(self):
        for field,value in [('result_claim_id','wrong'),('commit_seq',2)]:
            req,src=fixture();src['canonical']['data']['rows'][2][field]=value
            src['canonical']['source']['projection_sha256']=v.digest(src['canonical']['data'])
            out=v.project(req,src,generated_at=NOW)
            self.assertFalse(out['canonical']['coverage_complete']);self.assertIsNone(out['canonical']['active_header_count'])
        rows=self.src['canonical']['data']['rows'];rows.append(copy.deepcopy(rows[0]));self.change('canonical','rows',rows)
        self.assertEqual(self.view()['canonical']['status'],'UNKNOWN')
    def test_header_unknown_clock_id_status_watermark(self):
        for field,value in [('task_id',None),('timestamp',NOW),('status','not_a_lifecycle_status')]:
            req,src=fixture();src['canonical']['data']['rows'][0][field]=value
            src['canonical']['source']['projection_sha256']=v.digest(src['canonical']['data'])
            self.assertIsNone(v.project(req,src,generated_at=NOW)['canonical']['active_header_count'])
        self.change('canonical','watermark',{'commit_seq':0,'commit_sha256':PIN,'created_at':EVT})
        self.assertEqual(self.view()['canonical']['status'],'UNKNOWN')
    def test_terminal_heartbeat_conflict_no_engine_inference(self):
        workers=self.src['workers']['data']['workers'];workers['local-01'].update(current_task='doctor-task',current_claim_id='claim-1')
        self.change('workers','workers',workers)
        self.assertEqual(self.view()['canonical']['worker_link'],'HEARTBEAT_BUSY_CANONICAL_TERMINAL_CONFLICT')
    def test_incomplete_window_and_headers_never_zero(self):
        self.change('canonical','truncated',True)
        self.assertIsNone(self.view()['canonical']['active_header_count'])
        self.change('report_summary','coverage_complete',False)
        self.assertIsNone(self.view()['closed_window']['counts']['economic'])
        self.change('report_summary','counts',{'operations':4,'other':6,'economic':False})
        self.assertEqual(self.view()['closed_window']['status'],'UNKNOWN')
    def test_readonly_request_rejects_commands_and_unbounded_input(self):
        for delta in [{'operation':'execute_git'},{'command':'python payload.py'},{'task_ids':[{}]},{'task_ids':['x','x']}]:
            with self.assertRaises(ValueError):v.project({**self.req,**delta},self.src,generated_at=NOW)
        with self.assertRaises(ValueError):v.project(self.req,{'workers':'界'*9000},generated_at=NOW)
    def test_business_custody_identity_distinct(self):
        out=v.project(self.req,self.src,generated_at=NOW,custody_reference={'delivery_identity':PIN,'source_commit':'b'*40})
        self.assertNotEqual(out['business_request_identity'],PIN)
        self.assertFalse(out['formal_acceptance']);self.assertFalse(out['production_execution'])
    def test_cli_fixed_stdin_duplicate_and_invalid_no_body_echo(self):
        value={'request':self.req,'sources':self.src,'generated_at':NOW}
        run=lambda raw:subprocess.run([sys.executable,str(ROOT/'candidate/runtime_visibility.py')],input=raw,capture_output=True,timeout=5)
        ok=run(v.encoded(value));self.assertEqual(ok.returncode,0);self.assertEqual(json.loads(ok.stdout),self.view())
        for raw in [b'{"sources":{},"sources":{},"secret":"SYNTHETIC_SECRET"}',b'{"command":"SYNTHETIC_SECRET"}']:
            bad=run(raw);self.assertEqual(bad.returncode,2);self.assertNotIn(b'SYNTHETIC_SECRET',bad.stdout+bad.stderr)


class SQLTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='qf-visibility-offline-')
        self.path=Path(self.temp.name)/'v8_canonical_core.sqlite3'
        self.task=str(self.path.parent/'tasks.jsonl');self.result=str(self.path.parent/'results.jsonl')
        db=sqlite3.connect(self.path)
        db.executescript('CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,commit_sha256 TEXT,created_at TEXT);'
            'CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT);')
        db.execute('INSERT INTO commits VALUES(1,?,?)',(PIN,EVT))
        self.add(db,1,0,self.task,{'task_id':'doctor-task','status':'completed','claim_id':'claim-1','result_id':'result-1',
            'timestamp':EVT,'params':{'token':'SYNTHETIC_SECRET'}})
        self.add(db,1,1,self.result,{'task_id':'doctor-task','result_id':'result-1','timestamp':EVT,
            'producer_attestation':{'lineage':{'claim_id':'claim-1'}},'details':{'engine_started':False,'stdout':'SYNTHETIC_SECRET','net':99}})
        db.commit();db.close()
        self.before=self.files()
        self.conn=sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True);self.conn.execute('PRAGMA query_only=ON')
    def tearDown(self):self.conn.close();self.temp.cleanup()
    def add(self,db,seq,ordinal,ledger,payload):
        raw=json.dumps(payload);db.execute('INSERT INTO outbox VALUES(?,?,?,?,?)',(seq,ordinal,ledger,hashlib.sha256(raw.encode()).hexdigest(),raw))
    def files(self):return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.path.parent.iterdir() if p.is_file()}
    def read(self,**kw):
        return h.read_headers(self.conn,database_path=str(self.path),task_ledger=self.task,result_ledger=self.result,
            observed_at=OBS,collected_at=NOW,**kw)
    def test_real_sqlite_ro_header_interface_no_body_or_file_write(self):
        got=self.read();self.assertEqual(got['source']['status'],'READ')
        raw=json.dumps(got);self.assertNotIn('SYNTHETIC_SECRET',raw);self.assertNotIn('stdout',raw);self.assertNotIn('net',raw)
        self.assertEqual(self.before,self.files());self.assertFalse(self.conn.in_transaction)
        req,src=fixture();src['canonical']=got
        out=v.project(req,src,generated_at=NOW)
        self.assertEqual(out['canonical']['active_header_count'],0)
        self.assertEqual(out['canonical']['tasks'][0]['result_link'],'BOUND_CANONICAL_HEADERS_NOT_ENGINE_ACCEPTANCE')
    def test_connection_path_queryonly_and_transaction_gates(self):
        self.conn.execute('PRAGMA query_only=OFF')
        with self.assertRaises(ValueError):self.read()
        self.conn.execute('PRAGMA query_only=ON');self.conn.execute('BEGIN')
        with self.assertRaises(ValueError):self.read()
        self.conn.rollback()
        with self.assertRaises(ValueError):h.read_headers(self.conn,database_path=str(self.path),task_ledger=self.task+'/evil',result_ledger=self.result,observed_at=OBS,collected_at=NOW)
        with self.assertRaises(ValueError):h.read_headers(self.conn,database_path=str(self.path.parent/'other.sqlite3'),task_ledger=self.task,result_ledger=self.result,observed_at=OBS,collected_at=NOW)
    def test_truncation_preserves_unknown_total(self):
        db=sqlite3.connect(self.path);self.add(db,1,2,self.task,{'task_id':'another','status':'running'});db.commit();db.close()
        got=self.read(row_limit=1);self.assertTrue(got['data']['truncated']);self.assertFalse(got['source']['coverage_complete'])
        req,src=fixture();src['canonical']=got;self.assertIsNone(v.project(req,src,generated_at=NOW)['canonical']['active_header_count'])
    def test_malformed_json_and_missing_tables_unknown_not_zero(self):
        db=sqlite3.connect(self.path);db.execute("UPDATE outbox SET payload_json='not-json'");db.commit();db.close()
        self.assertEqual(self.read()['source']['status'],'UNKNOWN')
        self.assertEqual(self.read()['data']['rows'],[])
        db=sqlite3.connect(self.path);db.execute('DROP TABLE outbox');db.commit();db.close()
        self.assertEqual(self.read()['source']['status'],'UNKNOWN')
    def test_deadline_unknown_no_partial_zero(self):
        with patch.object(h.time,'monotonic',side_effect=[0,3]):
            got=self.read()
        self.assertEqual(got['source']['status'],'UNKNOWN');self.assertTrue(got['data']['truncated'])
        self.assertEqual(got['data']['rows'],[])
    def test_authorizer_no_attach_write_or_extension(self):
        self.conn.set_authorizer(h.authorize)
        for sql in ["ATTACH ':memory:' AS other","DELETE FROM outbox","SELECT load_extension('x')"]:
            with self.assertRaises(sqlite3.DatabaseError):self.conn.execute(sql)
        self.conn.set_authorizer(None)


if __name__=='__main__':unittest.main(verbosity=2)
