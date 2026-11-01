"""Signed mini transport at an inert HTTP boundary; no production/engine claim."""
from pathlib import Path
import copy,hashlib,json,io,sys,tempfile,unittest,urllib.error
from email.message import Message
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'core/producer'),str(ROOT)]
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
                if digest not in self.receipts:raise urllib.error.HTTPError(request.full_url,404,'not_found',{},io.BytesIO())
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
             'result_sha256':digest,'sent_at':'2026-10-31T01:00:00Z','nonce':'1'*32}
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
        state={'input_version_current':'f'*64}
        run=unittest.mock.Mock()
        with patch.object(S,'jobs',return_value=[]),patch.object(S,'state_locked',return_value=state),patch.object(S,'control',return_value={'pause_new':False}),patch.object(R,'native_policy'),patch.object(R,'local_pointer',return_value=None),patch.object(R,'preregister_fresh',return_value={'state':'FRESH_NATIVE_PLAN_PREDECLARED'})as fresh,patch.object(D,'_budget'),patch.object(L,'_local_runtime'),patch.object(L,'_local_reserve',return_value={'status':'RESERVED'}),patch.object(I,'advance',side_effect=AssertionError('ready fresh supply must run first')):
            self.assertEqual(L.native_iteration(self.root,run=run),'PROGRESS')
        fresh.assert_called_once_with(self.root,'f'*64);run.assert_called_once()
    def test_N1_fresh_wait_keeps_calendar_branch_and_never_reopens_same_D24(self):
        import loop as L
        import input_versions as I
        from producer import runtime_context_v1 as R
        state={'input_version_current':'f'*64}
        with patch.object(S,'jobs',return_value=[]),patch.object(S,'state_locked',return_value=state),patch.object(S,'control',return_value={'pause_new':False}),patch.object(R,'native_policy'),patch.object(R,'local_pointer',return_value=None),patch.object(R,'preregister_fresh',return_value={'state':'WAIT_NATIVE_FRESH_EXHAUSTED'}),patch.object(D,'_budget'),patch.object(I,'advance',return_value={'ready':False,'reason':'WAIT_TWO_UNUSED_CLOSED_UTC_DAYS'})as advance,patch.object(R,'preregister_native',side_effect=AssertionError('same c575 D24 must not reopen')),patch.object(L,'_local_reserve',side_effect=AssertionError('no eligible new plan')):
            self.assertEqual(L.native_iteration(self.root),'WAIT_NATIVE_FRESH_EXHAUSTED')
        advance.assert_called_once()

    def test_signed_GET_full_literal_path_and_wrong_path_refused(self):
        hub=Hub(self.key);raw=IO.native_signed_get('/api/research/feedback/0/64',signer=self.key,opener_factory=lambda:hub)
        self.assertEqual(json.loads(raw)['after_cursor'],0)
        with self.assertRaises(ValueError):IO.native_signed_get('/api/research/feedback/0/64?after=7',signer=self.key,opener_factory=lambda:hub)

if __name__=='__main__':unittest.main()
