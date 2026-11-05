"""Signed mini transport at an inert HTTP boundary; no production/engine claim."""
from pathlib import Path
import copy,hashlib,json,io,os,sys,tempfile,unittest,urllib.error
import errno
from contextlib import ExitStack
from email.message import Message
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT if (ROOT/'executor').is_dir()else Path(os.environ['QF_R55_TEST_BASE_SOURCE'])
sys.path[:0]=[str(ROOT/'core/producer'),str(BASE/'core/producer'),str(BASE),str(BASE/'tests')]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import consume_feedback as F
import refresh_hub_status as IO
import supply_core as S
import contract_v1 as C
import result_delivery as D
from feedback_state import Store

CAP={'schema_version':1,'results':10000,'transports':20000,'logical_bytes':64*1024**2,
     'full_retained_bytes':64*1024**2,'physical_bytes':128*1024**2,'write_reserve_bytes':2*1024**2,'backup_paths':[]}

def entry(index,*,owner='research-01',run=None):
    run=run or 'dry-'+('%032x'%index)
    event={'event_type':'ROUND_CLOSED','result_type':'ROUND_CLOSED','sequence':1,'trade_id':1,
        'run_id':run,'package_sha256':'a'*64,'strategy_class':'QFFrozenTest','pair':'BTC/USDT:USDT',
        'mode':'DRYRUN','entry_order_id':'dry_run_e'+str(index),'exit_order_id':'dry_run_x'+str(index),
        'entry_order_ids':['dry_run_e'+str(index)],'exit_order_ids':['dry_run_x'+str(index)],
        'closed_at':'2026-10-31T01:00:00Z','observed_at':'2026-10-31T01:00:01Z',
        'reconcile':'PASS','snapshot_sha256':'b'*64,'qualification':'NOT_EVALUATED'}
    event['event_id']='round-'+S.digest({'run_id':run,'event_type':'ROUND_CLOSED','sequence':1})
    return {'sequence':index*2+1,'payload':{'owner_producer_id':owner,'source':'native_round_v1',
        'event':event,'control_sha256':'c'*64,'original_record_sha256':'d'*64,
        'source_ref':{'kind':'research_feedback_sources_v1','sha256':'e'*64,'bytes':2048}}}

class Response:
    status=200
    def __init__(self,raw):self.raw=raw;self.headers=Message();self.headers['Content-Encoding']='identity'
    def read(self,n):return self.raw[:n]
    def __enter__(self):return self
    def __exit__(self,*a):return False

class Hub:
    def __init__(self,key,events=()):
        self.public=key.public_key();self.events=list(events);self.ack=0;self.cache={};self.calls=[]
        self.ack_raw=[];self.result_raw=[];self.receipts={};self.fail_ack_after_commit=False
    def receipt(self,env,duplicate=True):
        digest=env['result_sha256'];result=env['result']
        return {'schema_version':1,'receipt_id':'research-result-'+S.digest(C.canonical_bytes([env['producer_id'],digest])),
            'status':'VERIFIED','purpose':'RESEARCH_RESULT_ONLY','result_sha256':digest,
            'candidate_sha256':result['candidate_sha256'],'original_decision':result['original_decision'],
            'first_received_at':'2026-10-31T01:01:00Z','duplicate':duplicate,'execution_qualification':'NOT_GRANTED','live':False}
    def verify(self,env):
        unsigned={k:v for k,v in env.items()if k!='signature'}
        self.public.verify(bytes.fromhex(env['signature']),C.canonical_bytes(unsigned))
        return unsigned
    def open(self,request,timeout=20):
        path=request.full_url.removeprefix(IO.HUB);method=request.get_method();self.calls.append((method,path))
        if method=='GET':
            header=next(v for k,v in request.header_items()if k.lower()=='x-qf-read-envelope')
            auth=json.loads(header);self.verify(auth)
            assert auth['path']==path and auth['query']==''and auth['method']=='GET'and auth['producer_id']=='research-01'
            if path.startswith('/api/research/result_receipt/'):
                digest=path.rsplit('/',1)[1]
                if digest not in self.receipts:raise urllib.error.HTTPError(request.full_url,404,'not_found',{},io.BytesIO(C.canonical_bytes({'detail':'research_result_not_received'})))
                return Response(C.canonical_bytes(self.receipts[digest]))
            after,limit=path.rsplit('/',2)[-2:];after,limit=int(after),int(limit)
            remaining=[r for r in self.events if r['sequence']>after];chosen=[]
            for row in remaining[:limit]:
                if len(C.canonical_bytes(chosen+[row]))>40000:break
                chosen.append(row)
            page={'schema_version':1,'producer_id':'research-01','after_cursor':after,
                'next_cursor':chosen[-1]['sequence']if chosen else after,'events':chosen,
                'has_more':len(remaining)>len(chosen),'ack_cursor':self.ack,'ack_allowed':True,
                'deletion_enabled':False,'unacknowledged_retention_days_at_least':7}
            return Response(C.canonical_bytes(page))
        raw=request.data;env=json.loads(raw);unsigned=self.verify(env)
        if path=='/api/research/feedback/ack':
            self.ack_raw.append(raw);nonce=env['nonce'];digest=S.digest(C.canonical_bytes(unsigned))
            if nonce in self.cache:
                old,reply=self.cache[nonce];assert old==digest;return Response(reply)
            rows=[r for r in self.events if r['sequence']>env['before_cursor']][:len(env['events'])]
            assert env['before_cursor']<=self.ack and rows
            assert env['events']==[{'sequence':r['sequence'],'event_id':r['payload']['event']['event_id']}for r in rows]
            assert env['through_cursor']==rows[-1]['sequence'];self.ack=max(self.ack,env['through_cursor'])
            reply=C.canonical_bytes({'schema_version':1,'domain':'qf.research.feedback.ack.v1',
                'producer_id':'research-01','receipt_id':'feedback-ack-'+digest,
                'through_cursor':env['through_cursor'],'ack_cursor':self.ack,
                'scope_sha256':S.digest(C.canonical_bytes(sorted(F.TRANSPORT_OWNERS))),
                'received_at':'2026-10-31T01:02:00Z','live':False})
            self.cache[nonce]=(digest,reply)
            if self.fail_ack_after_commit:
                self.fail_ack_after_commit=False;raise urllib.error.URLError('inert_disconnect_after_commit')
            return Response(reply)
        assert path=='/api/research/result';self.result_raw.append(raw)
        reply=self.receipt(env,duplicate=env['result_sha256']in self.receipts)
        self.receipts[env['result_sha256']]=self.receipt(env,True)
        return Response(C.canonical_bytes(reply))

class MiniTransport(unittest.TestCase):
    def test_native_execution_original_is_disposed_once_before_ACK(self):
        from executor.feedback_v1 import round_execution,native_bytes,rounds
        from test_r55_feedback_delivery import native_execution
        record,snapshot,control=native_execution(owner='research-01')
        _,events=rounds(record,snapshot,control)
        raw=native_bytes({'record':record,'snapshot':snapshot,'control':control})
        payload={'owner_producer_id':'research-01','source':'native_round_v1','event':events[0],
            'source_ref':{'kind':'research_feedback_sources_v1','sha256':S.digest(raw),'bytes':len(raw)},
            'original_record_sha256':S.digest(record),'control_sha256':S.digest(native_bytes(control))}
        payload['round_execution']=round_execution(payload,raw)
        hub=Hub(self.key,[{'sequence':3,'payload':payload}]);self.cycle(hub)
        state=S.load(self.root/'state/feedback_consumed.json');decision=next(iter(state['successor_followups'].values()))
        self.assertEqual(hub.ack,3);self.assertEqual(decision['native_net_profit'],'-0.23')
        self.assertEqual(decision['status'],'NO_CHANGE');self.assertEqual(decision['comparable_rounds'],1)
        first=copy.deepcopy(state['successor_followups']);self.cycle(hub)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first)
        bad=copy.deepcopy(payload);bad['round_execution']['trade_id']=9
        with self.assertRaisesRegex(ValueError,'execution_binding'):F._round_execution(bad)

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.key=Ed25519PrivateKey.generate();self.capacity=patch.object(D,'_capacity',return_value=CAP)
        self.capacity.start();self.addCleanup(self.capacity.stop)
    def cycle(self,hub):return IO.native_cycle(self.root,signer=self.key,opener_factory=lambda:hub)
    def clear_backoff(self):
        p=self.root/'state/native_transport_io.json';value=S.load(p,{});value['next_attempt_epoch']=0;S.atomic(p,value)
    def unknown(self):
        result={'candidate_sha256':'f'*64,'original_decision':'TEST','identity':'inert_original'};digest=S.digest(C.canonical_bytes(result))
        row={'delivery_kind':'RESEARCH_RESULT','producer_id':'research-01','result':result,'result_sha256':digest,
             'status':'RETRY','attempts':1,'created_at':'2026-10-31T01:00:00Z','next_attempt_epoch':0}
        path=self.root/'outbox/inert.result-queued';S.atomic(path,row)
        env={'schema_version':1,'kind':'RESEARCH_RESULT','producer_id':'research-01','result':result,
             'result_sha256':digest,'sent_at':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),'nonce':'1'*32}
        env['signature']=self.key.sign(C.canonical_bytes(env)).hex();raw=C.canonical_bytes(env)
        S.exclusive(self.root/'outbox/result_transports'/(S.digest(raw)+'.json'),raw)
        return path,row,env,raw
    def test_backlog70_all_pages_disposed_then_ACK_before_fresh_upload(self):
        hub=Hub(self.key,[entry(n,owner='local-01-qfthin'if n%2 else'research-01')for n in range(1,71)])
        def upload(*a,**kw):self.assertEqual(hub.ack,141);return {'state':'INERT_NEW_OUTBOX'}
        with patch.object(D,'upload_once',side_effect=upload),patch.object(S,'replenish',side_effect=AssertionError('no fake G2/new job')):
            report=self.cycle(hub)
        state=S.load(self.root/'state/feedback_consumed.json');self.assertEqual(len(state['receptions']),70)
        self.assertGreaterEqual(report['pages'],2);self.assertFalse(report['G2']);self.assertEqual(F.transport_cursor(self.root)['handled_cursor'],141)
        self.assertTrue(all(v['status']=='NO_CHANGE'and v['G2_improvement']is False for v in state['successor_followups'].values()))
        first=copy.deepcopy(state['successor_followups']);self.cycle(hub)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first)
    def test_lost_ACK_reply_replays_exact_signed_raw_and_no_second_disposition(self):
        hub=Hub(self.key,[entry(1)]);hub.fail_ack_after_commit=True
        with self.assertRaises(urllib.error.URLError):self.cycle(hub)
        pending=F.transport_ack_request(self.root,self.key);self.assertEqual(pending,hub.ack_raw[0])
        first=S.load(self.root/'state/feedback_consumed.json')['successor_followups'];self.clear_backoff();self.cycle(hub)
        self.assertEqual(hub.ack_raw[0],hub.ack_raw[1]);self.assertEqual(len(hub.cache),1)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first)
    def test_Hub_ACK_backup_rollback_replays_durable_scope_keys(self):
        hub=Hub(self.key,[entry(n)for n in range(1,56)]);self.cycle(hub)
        first=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json')['successor_followups']);hub.ack=0;hub.cache={}
        self.cycle(hub);self.assertEqual(hub.ack,111)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first)
    def test_same_run_trade_event_across_owners_is_not_deduplicated(self):
        one=entry(1);two=copy.deepcopy(one);two['sequence']=5;two['payload']['owner_producer_id']='local-01-qfthin'
        hub=Hub(self.key,[one,two]);self.cycle(hub)
        state=S.load(self.root/'state/feedback_consumed.json');self.assertEqual(len(state['receptions']),2)
    def test_local_journal_failure_never_ACKs_or_uploads(self):
        hub=Hub(self.key,[entry(1)])
        with patch.object(Store,'commit_key',side_effect=OSError('inert_disk_failure')),patch.object(D,'upload_once',side_effect=AssertionError('must not upload')):
            with self.assertRaises(OSError):self.cycle(hub)
        self.assertEqual(hub.ack_raw,[]);self.assertEqual(hub.result_raw,[])
        self.clear_backoff();self.cycle(hub);self.assertEqual(len(S.load(self.root/'state/feedback_consumed.json')['receptions']),1)
    def test_receipt_GET_resolves_unknown_before_feedback_without_POST(self):
        path,row,env,raw=self.unknown();hub=Hub(self.key);hub.receipts[row['result_sha256']]=hub.receipt(env)
        report=self.cycle(hub);self.assertEqual(hub.calls[0][1],'/api/research/result_receipt/research-01/'+row['result_sha256'])
        self.assertEqual(S.load(path)['status'],'VERIFIED');self.assertEqual(hub.result_raw,[])
        self.assertEqual(len(list((self.root/'outbox/result_transports').glob('*.json'))),1)
    def test_receipt404_then_all_feedback_ACK_before_same_raw_POST(self):
        path,row,env,raw=self.unknown();hub=Hub(self.key,[entry(1)])
        self.cycle(hub);self.assertEqual(hub.result_raw,[raw]);self.assertEqual(S.load(path)['status'],'VERIFIED')
        methods=[p for m,p in hub.calls];self.assertLess(methods.index('/api/research/feedback/ack'),methods.index('/api/research/result'))
        self.assertEqual(len(list((self.root/'outbox/result_transports').glob('*.json'))),1)
    def test_wrong_outer_cursor_or_payload_cannot_advance_or_ACK(self):
        hub=Hub(self.key,[entry(1)]);base={'schema_version':1,'producer_id':'research-01','after_cursor':0,
          'next_cursor':3,'events':hub.events,'has_more':False,'ack_cursor':0,'ack_allowed':True,
          'deletion_enabled':False,'unacknowledged_retention_days_at_least':7}
        for change in ('bool','owner','regression','source'):
            doc=copy.deepcopy(base)
            if change=='bool':doc['events'][0]['sequence']=True
            elif change=='owner':doc['events'][0]['payload']['owner_producer_id']='unregistered'
            elif change=='regression':doc['next_cursor']=0
            else:doc['events'][0]['payload']['source']='other_source'
            with self.assertRaises(ValueError):F.receive_transport_page(self.root,C.canonical_bytes(doc),0)
        self.assertEqual(F.transport_cursor(self.root)['handled_cursor'],0)
    def test_actual_candidate_Hub_API_and_Mini_journal_sixty_event_join(self):
        import asyncio
        from datetime import datetime,timezone,timedelta
        from fastapi import FastAPI
        from cryptography.hazmat.primitives import serialization
        sys.path.insert(0,str(ROOT/'tests'))
        from test_r55_feedback_delivery import native
        from test_read_projection_v1 import http
        from executor.intake_v1 import Intake
        from executor.feedback_v1 import Feedback
        from executor.read_delivery_v1 import attach_routes
        store=Intake(self.root/'isolated-Hub/14_ledgers/research_intake_v1')
        with store.connect()as db:
            db.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.key.public_key().public_bytes(
                serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex(),'inert-only'))
        service=Feedback(store,{'research-01':['research-01','local-01-qfthin']},clock=lambda:datetime.now(timezone.utc))
        record,snapshot,control=native(owner='research-01',count=60)
        now=datetime.now(timezone.utc)
        closed=(now-timedelta(minutes=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
        for trade in snapshot['trades']:trade['close_date']=closed
        for order in snapshot['orders']:order['order_date']=closed
        snapshot['snapshot_sha256']=S.digest(C.canonical_bytes({k:snapshot[k]for k in('trades','orders')}))
        control.update(snapshot_sha256=snapshot['snapshot_sha256'],observed_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'))
        self.assertEqual(service.publish(record,snapshot,control)['persisted'],60)
        app=FastAPI();attach_routes(app,service)
        class ASGIOpener:
            def open(_,request,timeout=20):
                from urllib.parse import urlsplit
                path=urlsplit(request.full_url);headers={k.lower():v for k,v in request.header_items()}
                envelope=headers.pop('x-qf-read-envelope',None)
                status,raw,_headers=asyncio.run(http(app,path.path,envelope=envelope.encode()if envelope else None,
                    query=path.query.encode(),raw=request.data or b'',method=request.get_method(),
                    extra_headers=[(k.encode(),v.encode())for k,v in headers.items()]))
                if status!=200:raise urllib.error.HTTPError(request.full_url,status,'inert_API',{},io.BytesIO(raw))
                return Response(raw)
        report=IO.native_cycle(self.root,signer=self.key,opener_factory=ASGIOpener)
        self.assertEqual(report['events'],60)
        state=S.load(self.root/'state/feedback_consumed.json');self.assertEqual(len(state['receptions']),60)
        self.assertEqual(service.page('research-01',0,1)['ack_cursor'],60)
        self.assertEqual(IO.native_cycle(self.root,signer=self.key,opener_factory=ASGIOpener)['events'],0)
        with store.connect()as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM research_feedback_events_v1').fetchone()[0],60)

    def test_N1_loop_prefers_existing_legal_fresh_supply_before_new_download(self):
        import loop as L
        import input_versions as I
        from producer import runtime_context_v1 as R
        state={'input_version_current':'f'*64,'native_test':{'fresh_waits':[]}}
        run=unittest.mock.Mock()
        with patch.object(S,'jobs',return_value=[]),patch.object(S,'state_locked',return_value=state),patch.object(S,'control',return_value={'pause_new':False}),patch.object(R,'native_policy'),patch.object(R,'local_pointer',return_value=None),patch.object(R,'preregister_fresh',return_value={'state':'FRESH_NATIVE_PLAN_PREDECLARED'})as fresh,patch.object(D,'_budget'),patch.object(L,'_local_runtime'),patch.object(L,'_local_reserve',return_value={'status':'RESERVED'}),patch.object(I,'advance',side_effect=AssertionError('ready fresh supply must run first')):
            self.assertEqual(L.native_iteration(self.root,run=run),'PROGRESS')
        fresh.assert_called_once_with(self.root,'f'*64);run.assert_called_once()
    def test_N1_fresh_wait_keeps_calendar_branch_and_never_reopens_same_D24(self):
        import loop as L
        import input_versions as I
        from producer import runtime_context_v1 as R
        state={'input_version_current':'f'*64,'native_test':{'fresh_waits':[]}}
        with patch.object(S,'jobs',return_value=[]),patch.object(S,'state_locked',return_value=state),patch.object(S,'control',return_value={'pause_new':False}),patch.object(R,'native_policy'),patch.object(R,'local_pointer',return_value=None),patch.object(R,'local_context',return_value={}),patch.object(R,'preregister_fresh',return_value={'state':'WAIT_NATIVE_FRESH_EXHAUSTED'}),patch.object(D,'_budget'),patch.object(I,'advance',return_value={'ready':False,'reason':'WAIT_TWO_UNUSED_CLOSED_UTC_DAYS'})as advance,patch.object(R,'preregister_native',side_effect=AssertionError('same c575 D24 must not reopen')),patch.object(L,'_local_reserve',side_effect=AssertionError('no eligible new plan')):
            self.assertEqual(L.native_iteration(self.root),'WAIT_NATIVE_FRESH_EXHAUSTED')
        advance.assert_called_once()

    def test_signed_GET_full_literal_path_and_wrong_path_refused(self):
        hub=Hub(self.key);raw=IO.native_signed_get('/api/research/feedback/0/64',signer=self.key,opener_factory=lambda:hub)
        self.assertEqual(json.loads(raw)['after_cursor'],0)
        with self.assertRaises(ValueError):IO.native_signed_get('/api/research/feedback/0/64?after=7',signer=self.key,opener_factory=lambda:hub)

class ActualAging(unittest.TestCase):
    def setUp(self):
        from datetime import datetime,timezone,timedelta
        from cryptography.hazmat.primitives import serialization
        from fastapi import FastAPI
        from executor.intake_v1 import Intake
        from executor.feedback_v1 import Feedback
        from executor.read_delivery_v1 import attach_routes
        from executor.api_v1 import router
        from test_r55_feedback_delivery import native
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.key=Ed25519PrivateKey.generate()
        self.cap=patch.object(D,'_capacity',return_value=CAP);self.cap.start();self.addCleanup(self.cap.stop)
        self.now=datetime.now(timezone.utc);self.old=self.now-timedelta(seconds=1900);self.clock=None
        self.store=Intake(self.root/'isolated-Hub/14_ledgers/research_intake_v1')
        with self.store.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex(),'actual-code-inert-test'))
        self.service=Feedback(self.store,{'research-01':['research-01','local-01-qfthin']},clock=lambda:self.clock or datetime.now(timezone.utc))
        record,snapshot,control=native(owner='research-01',count=1)
        closed=(self.old-timedelta(minutes=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
        for t in snapshot['trades']:t['close_date']=closed
        for o in snapshot['orders']:o['order_date']=closed
        snapshot['snapshot_sha256']=S.digest(C.canonical_bytes({k:snapshot[k]for k in('trades','orders')}));control.update(snapshot_sha256=snapshot['snapshot_sha256'],observed_at=self.old.strftime('%Y-%m-%dT%H:%M:%SZ'))
        self.clock=self.old;self.service.publish(record,snapshot,control);self.clock=None
        self.app=FastAPI();self.app.include_router(router(self.store,{}));attach_routes(self.app,self.service)
        self.calls=[];self.drop_once=False;self.GET_failure=False;self.POST_override=None
    def open(self,request,timeout=20):
        import asyncio
        from urllib.parse import urlsplit
        from test_read_projection_v1 import http
        p=urlsplit(request.full_url);self.calls.append((request.get_method(),p.path,request.data))
        if self.GET_failure and request.get_method()=='GET':raise urllib.error.URLError('explicit_unknown_GET')
        if self.POST_override and request.get_method()=='POST':raise urllib.error.HTTPError(request.full_url,422,'typed-negative',{},io.BytesIO(C.canonical_bytes({'detail':self.POST_override})))
        headers={k.lower():v for k,v in request.header_items()};envelope=headers.pop('x-qf-read-envelope',None)
        status,raw,_=asyncio.run(http(self.app,p.path,envelope=envelope.encode()if envelope else None,query=p.query.encode(),raw=request.data or b'',method=request.get_method(),extra_headers=[(k.encode(),v.encode())for k,v in headers.items()]))
        if status!=200:raise urllib.error.HTTPError(request.full_url,status,'actual-candidate-API',{},io.BytesIO(raw))
        return Response(raw)
    def cycle(self):return IO.native_cycle(self.root,signer=self.key,opener_factory=lambda:self)
    def clear(self):
        v=S.load(self.root/'state/native_transport_io.json',{});v['next_attempt_epoch']=0;S.atomic(self.root/'state/native_transport_io.json',v)
    def result(self,committed):
        from executor import research_result_v1 as RR
        from executor.rejected_retention_v1 import retention_usage
        result={'candidate_sha256':'a'*64,'input_sha256':'b'*64,'evaluation_sha256':'c'*64,'original_decision':'TEST','result_file_sha256':'d'*64,'completed_at':(self.old-__import__('datetime').timedelta(seconds=1)).isoformat().replace('+00:00','Z'),'original_ref':'inert-original-trial-not-new-execution'}
        digest=S.digest(C.canonical_bytes(result));env={'schema_version':1,'kind':'RESEARCH_RESULT','producer_id':'research-01','result':result,'result_sha256':digest,'sent_at':self.old.isoformat().replace('+00:00','Z'),'nonce':'1'*32};env['signature']=self.key.sign(C.canonical_bytes(env)).hex();raw=C.canonical_bytes(env)
        path=self.root/'outbox/inert.result-queued';row={'delivery_kind':'RESEARCH_RESULT','producer_id':'research-01','result':result,'result_sha256':digest,'status':'RETRY','attempts':1,'created_at':self.old.isoformat().replace('+00:00','Z'),'next_attempt_epoch':0,'attempt_id':'same-inert-research-attempt'};S.atomic(path,row);S.exclusive(self.root/'outbox/result_transports'/(S.digest(raw)+'.json'),raw)
        if committed:
            receipt=RR.receive(self.store.connect,raw,self.store.key,now=self.old,full_retained_usage=retention_usage,full_retained_limit=64000000,capacity=self.store.research_result_capacity)
        return path,row,raw
    def ack(self,committed):
        from datetime import datetime
        page=self.service.page('research-01',0,64);F.receive_transport_page(self.root,C.canonical_bytes(page),0)
        old=self.old
        class Clock(datetime):
            @classmethod
            def now(cls,*a):return old
        with patch.object(F,'datetime',Clock):raw=F.transport_ack_request(self.root,self.key)
        first=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json')['successor_followups'])
        if committed:self.clock=self.old;self.service.ack(raw);self.clock=None
        return raw,first
    def counts(self):
        with self.store.connect()as c:return tuple(c.execute('SELECT COUNT(*)FROM '+t).fetchone()[0]for t in ['research_results_v1','research_result_transports_v1','research_feedback_ack_transports_v1'])
    def test_result_unreceived_after_1900s_actual_API(self):
        path,row,raw=self.result(False)
        self.cycle();after=S.load(path);self.assertEqual(after['status'],'VERIFIED');self.assertEqual(after['result'],row['result']);self.assertEqual(after['attempt_id'],row['attempt_id']);self.assertEqual(self.counts()[:2],(1,1));self.assertTrue((self.root/'outbox/result_transports'/(S.digest(raw)+'.json')).exists());self.assertEqual(len(list((self.root/'outbox/result_transports').glob('*.json'))),2)
        posts=[r for m,p,r in self.calls if p=='/api/research/result'];self.assertEqual(len(posts),1);self.assertNotEqual(posts[0],raw);self.assertEqual(json.loads(posts[0])['result_sha256'],row['result_sha256']);self.assertTrue(after['native_transport_replacements'])
    def test_result_committed_lost_response_after_1900s_actual_API(self):
        path,row,raw=self.result(True);before=self.counts();self.cycle();self.assertEqual(S.load(path)['status'],'VERIFIED');self.assertEqual(self.counts()[:2],before[:2]);self.assertFalse([x for x in self.calls if x[1]=='/api/research/result']);self.assertEqual(len(list((self.root/'outbox/result_transports').glob('*.json'))),1)
    def test_ACK_unreceived_after_1900s_actual_API(self):
        raw,first=self.ack(False)
        self.cycle();self.assertEqual(self.counts()[2],1);self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first);posts=[r for m,p,r in self.calls if p=='/api/research/feedback/ack'];self.assertEqual(posts[0],raw);self.assertEqual(len(posts),2);self.assertNotEqual(posts[1],raw);a,b=json.loads(raw),json.loads(posts[1]);self.assertEqual({k:v for k,v in a.items()if k not in('sent_at','nonce','signature')},{k:v for k,v in b.items()if k not in('sent_at','nonce','signature')})
    def test_ACK_committed_lost_response_after_1900s_actual_API(self):
        raw,first=self.ack(True);self.cycle();self.assertEqual(self.counts()[2],1);self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first);self.assertEqual([r for m,p,r in self.calls if p=='/api/research/feedback/ack'],[raw])

    def test_expired_result_unknown_GET_never_refreshes_transport(self):
        path,row,raw=self.result(False);self.GET_failure=True
        with self.assertRaises(urllib.error.URLError):self.cycle()
        self.assertEqual(self.counts()[:2],(0,0));self.assertEqual(len(list((self.root/'outbox/result_transports').glob('*.json'))),1);self.assertNotIn('native_transport_replacements',S.load(path))
    def test_non_authoritative_receipt404_never_refreshes(self):
        path,row,raw=self.result(False);original=self.open
        def wrong(req,timeout=20):
            if req.get_method()=='GET'and'/result_receipt/'in req.full_url:raise urllib.error.HTTPError(req.full_url,404,'wrong-route',{},io.BytesIO(b'{"detail":"Not Found"}'))
            return original(req,timeout)
        with patch.object(self,'open',side_effect=wrong),self.assertRaisesRegex(ValueError,'404_not_authoritative'):self.cycle()
        self.assertEqual(len(list((self.root/'outbox/result_transports').glob('*.json'))),1)
    def test_ACK_other422_never_refreshes_or_GETs(self):
        raw,first=self.ack(False);self.POST_override='feedback_ack_not_exact_prefix'
        with self.assertRaises(urllib.error.HTTPError):self.cycle()
        self.assertEqual(len(self.calls),1);self.assertEqual(F.transport_ack_request(self.root,self.key),raw);self.assertEqual(self.counts()[2],0)
    def test_ACK_typed_expiry_unknown_fresh_GET_never_refreshes(self):
        raw,first=self.ack(False);self.GET_failure=True
        with self.assertRaises(urllib.error.URLError):self.cycle()
        self.assertEqual(F.transport_ack_request(self.root,self.key),raw);self.assertEqual(self.counts()[2],0)
    def test_ACK_payload_or_disposition_drift_never_refreshes(self):
        raw,first=self.ack(False);oldopen=self.open
        def change(req,timeout=20):
            reply=oldopen(req,timeout)
            if req.get_method()=='GET'and'/feedback/'in req.full_url:
                doc=json.loads(reply.raw);doc['events'][0]['payload']['control_sha256']='0'*64;return Response(C.canonical_bytes(doc))
            return reply
        with patch.object(self,'open',side_effect=change),self.assertRaisesRegex(ValueError,'prefix_or_payload_changed'):self.cycle()
        self.assertEqual(F.transport_ack_request(self.root,self.key),raw);self.assertEqual(self.counts()[2],0);self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first)
    def test_result_refresh_request_publication_crash_uses_same_saved_intent(self):
        path,row,old=self.result(False);oldexclusive=S.exclusive
        def fail(p,raw):
            if Path(p).parent.name=='result_transports'and S.digest(raw)!=S.digest(old):raise OSError('inert_fresh_request_publication_crash')
            return oldexclusive(p,raw)
        with patch.object(S,'exclusive',side_effect=fail),self.assertRaises(OSError):self.cycle()
        pending=S.load(path)['native_refresh_pending'];prepared=pending['raw'].encode();self.assertNotEqual(prepared,old);self.clear();self.cycle();self.assertEqual([r for m,p,r in self.calls if p=='/api/research/result'],[prepared]);self.assertEqual(S.load(path)['status'],'VERIFIED');self.assertEqual(self.counts()[:2],(1,1))
    def test_ACK_refresh_request_publication_crash_uses_same_saved_intent(self):
        old,first=self.ack(False);original=F._transport_file
        def fail(root,kind,raw):
            if kind=='ack'and raw!=old:raise OSError('inert_ACK_publication_crash')
            return original(root,kind,raw)
        with patch.object(F,'_transport_file',side_effect=fail),self.assertRaises(OSError):self.cycle()
        prepared=F.transport_cursor(self.root)['pending_ack']['refresh_intent']['raw'].encode();self.clear();self.cycle();posts=[r for m,p,r in self.calls if p=='/api/research/feedback/ack'];self.assertEqual(posts,[old,prepared]);self.assertEqual(self.counts()[2],1);self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],first)
    def test_typed_expired_ACK_after_Hub_restore_replays_prior_durable_prefix(self):
        # First page was locally disposed and remotely ACKed, the second is
        # durable/unreceived. Restore server cursor tozero and age second raw.
        old,first=self.ack(True);self.cycle()
        from test_r55_feedback_delivery import native
        r,s,c=native(owner='research-01',rid='dry-'+'2'*32,count=1);self.service.publish(r,s,c)
        page=self.service.page('research-01',1,64);F.receive_transport_page(self.root,C.canonical_bytes(page),1)
        from datetime import datetime
        t=self.old
        class Clock(datetime):
            @classmethod
            def now(cls,*a):return t
        with patch.object(F,'datetime',Clock):raw=F.transport_ack_request(self.root,self.key)
        with self.store.connect()as db:db.execute('DELETE FROM research_feedback_ack_transports_v1');db.execute('DELETE FROM research_feedback_ack_v1')
        dispositions=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json')['successor_followups']);self.clear();self.cycle();self.assertEqual(self.service.page('research-01',0,1)['ack_cursor'],2);self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['successor_followups'],dispositions);self.assertEqual(self.counts()[2],1)

class LightResultDrain(unittest.TestCase):
    """Serial drain at the signed HTTP seam; no research, sockets or real keys."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.key=Ed25519PrivateKey.generate()
        S.atomic(self.root/'freeze/result_delivery.json',{'schema_version':1,'enabled':True,
            'path':'/api/research/result','compatible_reader_commit':'a'*40,
            'authority_ref':'SYNTHETIC_ONLY','capacity':CAP})
        self.clock=0.;self.package_calls=0
        for p in (patch.object(IO,'monotonic',side_effect=lambda:self.clock),
                  patch('socket.socket.connect',side_effect=AssertionError('NO_NETWORK')),
                  patch('urllib.request.urlopen',side_effect=AssertionError('NO_NETWORK'))):
            p.start();self.addCleanup(p.stop)
        self.trial=self.root/'original_trials.jsonl';self.trial.write_bytes(b'original-trial-one\noriginal-trial-two\n')

    def queued(self,number):
        doc={'candidate_sha256':S.digest(['candidate',number]),'input_sha256':'a'*64,
            'evaluation_sha256':'b'*64,'original_decision':'TEST','result_file_sha256':'c'*64,
            'completed_at':'2026-10-31T00:00:00Z','original_ref':'items/'+str(number)+'/result.json'}
        digest=S.digest(C.canonical_bytes(doc));row={'schema_version':1,'delivery_kind':'RESEARCH_RESULT',
            'producer_id':'research-01','result_sha256':digest,'result':doc,'item':str(number),
            'param_id':'synthetic','status':'QUEUED','attempts':0,
            'created_at':'2026-10-31T01:00:0'+str(number)+'Z','next_attempt_epoch':0}
        path=self.root/'outbox'/('result-'+digest+'.result-queued');S.atomic(path,row)
        return path,row

    def cycle(self,hub,package=None):
        def prepare(*args,**kwargs):
            self.package_calls+=1
            if package:package()
            return {'state':'SYNTHETIC_FULL_PACKAGE_TURN'}
        with patch.object(IO,'native_prepare_h9_package',side_effect=prepare), \
             patch.object(IO,'native_upload_h9_package',return_value={'state':'NO_DUE_H9_PACKAGE'}):
            return IO.native_cycle(self.root,signer=self.key,opener_factory=lambda:hub)

    def test_two_FIFO_receipts_after_ACK_before_one_full_package_turn(self):
        a,one=self.queued(1);b,two=self.queued(2);hub=Hub(self.key,[entry(1)])
        original=hub.open
        def opened(req,timeout=20):
            if req.get_method()=='POST'and req.full_url.endswith('/result'):
                self.assertEqual(hub.ack,3)
                self.assertIsNone(F.transport_cursor(self.root)['pending_ack'])
                if hub.result_raw:self.assertEqual(S.load(a)['status'],'VERIFIED')
            return original(req,timeout)
        hub.open=opened
        report=self.cycle(hub,lambda:self.assertEqual(S.load(b)['status'],'VERIFIED'))
        self.assertEqual([json.loads(raw)['result_sha256']for raw in hub.result_raw],
                         [one['result_sha256'],two['result_sha256']])
        self.assertEqual((report['confirmed'],report['yield_reason'],self.package_calls),
                         (2,'NO_DUE_RESULT_OUTBOX',1));self.assertFalse(report['G2'])
        self.assertEqual(self.trial.read_bytes(),b'original-trial-one\noriginal-trial-two\n')

    def test_time_budget_yields_to_full_package_without_starting_second(self):
        a,one=self.queued(1);b,two=self.queued(2);hub=Hub(self.key);original=hub.open
        def slow(req,timeout=20):
            reply=original(req,timeout)
            if req.get_method()=='POST':self.clock+=30
            return reply
        hub.open=slow;report=self.cycle(hub)
        self.assertEqual((report['confirmed'],report['yield_reason'],self.package_calls),(1,'TIME_BUDGET',1))
        self.assertEqual((S.load(a)['status'],S.load(b)['attempts']),('VERIFIED',0))
        self.cycle(hub);self.assertEqual(S.load(b)['status'],'VERIFIED')
        self.assertEqual(len(hub.result_raw),2)

    def test_pause_after_first_commit_prevents_second_and_package_upload(self):
        a,_=self.queued(1);b,_=self.queued(2);hub=Hub(self.key);original=hub.open
        def pause(req,timeout=20):
            reply=original(req,timeout)
            if req.get_method()=='POST':S.atomic(self.root/'state/research_control.json',{'schema_version':1,'pause_new':False,'pause_upload':True})
            return reply
        hub.open=pause;report=self.cycle(hub)
        self.assertEqual((report['confirmed'],report['yield_reason']),(1,'UPLOAD_PAUSED'))
        self.assertEqual(report['package_upload']['state'],'PACKAGE_UPLOAD_HELD')
        self.assertEqual((S.load(a)['status'],S.load(b)['attempts']),('VERIFIED',0))

    def test_lost_first_reply_stops_then_GET_resolves_before_next_FIFO_POST(self):
        a,_=self.queued(1);b,_=self.queued(2);hub=Hub(self.key);original=hub.open;lost=False
        def lose(req,timeout=20):
            nonlocal lost
            reply=original(req,timeout)
            if req.get_method()=='POST'and not lost:
                lost=True;raise TimeoutError('synthetic_reply_lost')
            return reply
        hub.open=lose;report=self.cycle(hub)
        self.assertEqual(report['confirmed'],0);self.assertEqual(S.load(b)['attempts'],0)
        self.assertEqual(len(hub.result_raw),1);before=len(hub.calls)
        self.cycle(hub)
        self.assertIn('/result_receipt/',hub.calls[before][1])
        self.assertEqual([S.load(x)['status']for x in(a,b)],['VERIFIED','VERIFIED'])
        self.assertEqual(len(hub.result_raw),2)

    @unittest.skipIf(os.name=='nt','POSIX nonblocking flock')
    def test_receipt_lock_busy_preserves_prior_failure_then_reconciles_first(self):
        first,_,_,raw=MiniTransport.unknown(self)
        second,_=self.queued(2)
        hub=Hub(self.key,[entry(1)])
        control=self.root/'state/native_transport_io.json'
        S.atomic(control,{'state':'UNKNOWN_RETAIN_ORIGINALS','failures':2,'next_attempt_epoch':0})
        before=[p.read_bytes() for p in (control,first,second)]
        with S.lock(self.root/'state/.core-result-upload.lock'):
            report=self.cycle(hub)
        self.assertEqual((report['state'],report['stage'],report['errno']),
                         ('WAIT_RESULT_UPLOAD_LOCK','result_receipts',errno.EAGAIN))
        self.assertRegex(report['source'],r'^supply_core\.py:[0-9]+$')
        self.assertEqual([p.read_bytes() for p in (control,first,second)],before)
        self.assertEqual((hub.calls,self.package_calls),([],0))
        self.cycle(hub)
        self.assertIn('/result_receipt/',hub.calls[0][1])
        self.assertEqual(hub.result_raw[0],raw)
        self.assertEqual([S.load(p)['status'] for p in (first,second)],['VERIFIED','VERIFIED'])

    @unittest.skipIf(os.name=='nt','POSIX nonblocking flock')
    def test_lock_busy_after_first_confirmed_result_keeps_receipt_and_yields(self):
        first,_=self.queued(1);second,_=self.queued(2);hub=Hub(self.key)
        upload=D.upload_once
        with ExitStack() as holder:
            def hold_after_confirmation(*args,**kwargs):
                result=upload(*args,**kwargs)
                self.assertEqual(result['state'],'VERIFIED')
                holder.enter_context(S.lock(self.root/'state/.core-result-upload.lock'))
                return result
            with patch.object(D,'upload_once',side_effect=hold_after_confirmation):
                report=self.cycle(hub)
        self.assertEqual((report['state'],report['stage'],self.package_calls),
                         ('WAIT_RESULT_UPLOAD_LOCK','result_upload',0))
        receipt=first.read_bytes()
        self.assertEqual((S.load(first)['status'],S.load(second)['attempts']),('VERIFIED',0))
        self.cycle(hub)
        self.assertEqual((first.read_bytes(),S.load(second)['status'],len(hub.result_raw)),(receipt,'VERIFIED',2))

    def test_http_read_would_block_keeps_network_backoff_and_unknown_receipt(self):
        first,_,_,_=MiniTransport.unknown(self);second,_=self.queued(2);hub=Hub(self.key)
        before=[p.read_bytes() for p in (first,second)]
        with patch.object(hub,'open',side_effect=BlockingIOError(errno.EAGAIN,'fixture-private-text')):
            with self.assertRaises(BlockingIOError):
                self.cycle(hub)
        record=S.load(self.root/'state/native_transport_io.json')
        self.assertEqual((record['state'],record['stage'],record['errno'],record['failures']),
                         ('UNKNOWN_RETAIN_ORIGINALS','result_receipts',errno.EAGAIN,1))
        self.assertRegex(record['source'],r'^refresh_hub_status\.py:[0-9]+$')
        self.assertNotIn('fixture-private-text',str(record))
        self.assertEqual(self.cycle(hub)['state'],'NATIVE_TRANSPORT_BACKOFF')
        self.assertEqual([p.read_bytes() for p in (first,second)],before)
        self.assertEqual((hub.result_raw,self.package_calls),([],0))

    def test_receiver_backpressure_does_not_send_sibling_or_shorten_retry(self):
        a,_=self.queued(1);b,_=self.queued(2);hub=Hub(self.key);original=hub.open;posts=[]
        def reject(req,timeout=20):
            if req.get_method()=='POST':
                posts.append(req.data)
                raise urllib.error.HTTPError(req.full_url,503,'capacity',{},io.BytesIO(b'{}'))
            return original(req,timeout)
        hub.open=reject;first=self.cycle(hub);retry=S.load(a)['next_attempt_epoch']
        self.assertEqual(first['confirmed'],0);self.assertEqual(S.load(b)['attempts'],0)
        self.cycle(hub)
        self.assertEqual(len(posts),1);self.assertEqual(S.load(a)['next_attempt_epoch'],retry)
        self.assertEqual(S.load(b)['attempts'],0)

    def test_local_capacity_failure_stops_before_post_and_preserves_both_rows(self):
        a,_=self.queued(1);b,_=self.queued(2);before=[x.read_bytes()for x in(a,b)]
        policy=S.load(self.root/'freeze/result_delivery.json');policy['capacity']['logical_bytes']=1
        S.atomic(self.root/'freeze/result_delivery.json',policy);hub=Hub(self.key)
        with self.assertRaises(ValueError):self.cycle(hub)
        self.assertEqual(hub.result_raw,[]);self.assertEqual([x.read_bytes()for x in(a,b)],before)

    def test_first_row_persist_failure_stops_then_existing_raw_is_reconciled(self):
        a,_=self.queued(1);b,_=self.queued(2);hub=Hub(self.key);original=S.atomic
        def fail(path,value,*args,**kwargs):
            if Path(path)==a and value.get('status')=='VERIFIED':raise BlockingIOError(errno.EAGAIN,'synthetic_disk_failure')
            return original(path,value,*args,**kwargs)
        with patch.object(S,'atomic',side_effect=fail),self.assertRaises(OSError):self.cycle(hub)
        self.assertEqual(len(hub.result_raw),1);self.assertEqual(S.load(b)['attempts'],0)
        state=S.load(self.root/'state/native_transport_io.json')
        self.assertEqual((state['state'],state['stage'],state['errno']),('UNKNOWN_RETAIN_ORIGINALS','result_upload',errno.EAGAIN))
        self.assertRegex(state['source'],r'^result_delivery\.py:[0-9]+$')
        state['next_attempt_epoch']=0
        S.atomic(self.root/'state/native_transport_io.json',state);before=len(hub.calls)
        self.cycle(hub);self.assertIn('/result_receipt/',hub.calls[before][1])
        self.assertEqual(len(hub.result_raw),2)
        self.assertEqual([S.load(x)['status']for x in(a,b)],['VERIFIED','VERIFIED'])

    def test_saved_raw_404_replay_precedes_fresh_result_without_resigning(self):
        a,_,_,raw=MiniTransport.unknown(self);b,_=self.queued(2);hub=Hub(self.key,[entry(1)])
        report=self.cycle(hub)
        self.assertEqual(hub.result_raw[0],raw);self.assertEqual(len(hub.result_raw),2)
        self.assertEqual((report['confirmed'],S.load(a)['status'],S.load(b)['status']),(2,'VERIFIED','VERIFIED'))
        self.assertEqual(len(list((self.root/'outbox/result_transports').glob('*.json'))),2)


if __name__=='__main__':unittest.main()
