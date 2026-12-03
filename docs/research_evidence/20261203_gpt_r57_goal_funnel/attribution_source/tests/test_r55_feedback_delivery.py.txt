"""Synthetic signed fixtures only: no live databases, engine or business PASS."""
from datetime import datetime, timedelta, timezone
import asyncio, ast, copy, json, os, sqlite3, sys, tempfile, time, unittest
from types import SimpleNamespace
from urllib.parse import urlsplit
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from fastapi import FastAPI
from producer.contract_v1 import ContractError, canonical, sha256, sign
from executor.intake_v1 import Intake
from executor.feedback_v1 import Feedback, ACK_DOMAIN, rounds, native_bytes
from executor.read_delivery_v1 import attach_routes, load_policy, load_capacity, open_delivery, persist_feedback_snapshot
from executor.read_projection_v1 import attach_read_routes
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_read_projection_v1 import http


class TestClient:
    """Use the existing real ASGI harness; no new httpx dependency or sockets."""
    def __init__(self,app,**kwargs):self.app=app
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def call(self,method,path,headers=None,content=b''):
        parts=urlsplit(path);headers=dict(headers or {});envelope=headers.pop('x-qf-read-envelope',None)
        status,raw,_=asyncio.run(http(self.app,parts.path,envelope=envelope.encode()if envelope else None,
            query=parts.query.encode(),raw=content,method=method,
            extra_headers=[(k.encode(),v.encode())for k,v in headers.items()]))
        return SimpleNamespace(status_code=status,json=lambda:json.loads(raw))
    def get(self,path,headers=None):return self.call('GET',path,headers)
    def post(self,path,headers=None,content=b''):return self.call('POST',path,headers,content)

NOW=datetime(2026,11,1,0,0,tzinfo=timezone.utc)
OLD='local-01-qfthin';NEW='research-01';OTHER='other-01'


def native(owner=OLD,rid='dry-'+'1'*32,count=1):
    record={'producer_id':owner,'run_id':rid,'package_sha256':sha256(rid.encode()),
            'strategy_class':'SyntheticOnly','pairs':['ETH/USDT:USDT'],'mode':'DRYRUN',
            'account_gate_scope':{'environment':'TEST','live_enabled':False}}
    trades=[];orders=[]
    for i in range(1,count+1):
        trades.append({'id':i,'strategy':'SyntheticOnly','pair':'ETH/USDT:USDT','is_open':0,
                       'is_short':False,'close_date':'2026-10-31T23:00:00Z'})
        for side in ('buy','sell'):
            orders.append({'ft_trade_id':i,'ft_pair':'ETH/USDT:USDT','order_id':'dry_run_'+str(i)+side,
                'ft_order_side':side,'filled':1,'status':'closed','ft_is_open':False,
                'order_date':'2026-10-31T22:00:00Z'if side=='buy'else'2026-10-31T23:00:00Z'})
    digest=sha256(canonical({'trades':trades,'orders':orders}))
    snapshot={'trades':trades,'orders':orders,'snapshot_sha256':digest,'source':'native_freqtrade_sqlite_readonly'}
    control={'snapshot_sha256':digest,'run_id':rid,'package_sha256':record['package_sha256'],
             'reconciliation':'PASS','observed_at':'2026-11-01T00:00:00Z'}
    return record,snapshot,control


def native_execution(owner=OLD,rid='dry-'+'1'*32):
    record,snapshot,control=native(owner,rid)
    snapshot['trades'][0].update(open_date='2026-10-31T22:00:00Z',timeframe=60,
        fee_open_cost=.01,fee_close_cost=.02,fee_open_currency='USDT',fee_close_currency='USDT',
        close_profit_abs=-.23,funding_fees=-.005,stake_amount=100)
    snapshot['orders'][0].update(average=100)
    snapshot['orders'][1].update(average=99.8)
    record['freqtrade_version_required']='2026.10'
    snapshot['snapshot_sha256']=sha256(native_bytes({k:snapshot[k]for k in('trades','orders')}))
    control['snapshot_sha256']=snapshot['snapshot_sha256']
    return record,snapshot,control


class Delivery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.store=Intake(self.root/'14_ledgers/research_intake_v1')
        self.keys={p:Ed25519PrivateKey.generate()for p in (OLD,NEW,OTHER)}
        with self.store.connect()as c:
            for p,k in self.keys.items():c.execute('INSERT INTO producers VALUES(?,?,?)',(p,k.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex(),'synthetic-only'))
        self.now=NOW;self.policy={NEW:[NEW,OLD],OTHER:[OTHER]}
        self.service=Feedback(self.store,self.policy,clock=lambda:self.now)

    def auth(self,path,actor=NEW):
        value={'schema_version':1,'domain':'qf.research.read.v1','method':'GET','path':path,
               'query':'','producer_id':actor,'generated_at':self.now.isoformat().replace('+00:00','Z'),'nonce':'a'*32}
        return {'x-qf-read-envelope':canonical(sign(value,self.keys[actor])).decode()}

    def ack(self,page,nonce='a'*32,actor=NEW,**changes):
        value={'schema_version':1,'domain':ACK_DOMAIN,'producer_id':actor,'before_cursor':page['after_cursor'],
               'through_cursor':page['next_cursor'],
               'events':[{'sequence':e['sequence'],'event_id':e['payload']['event']['event_id']}for e in page['events']],
               'disposition_sha256':'d'*64,'sent_at':self.now.isoformat().replace('+00:00','Z'),'nonce':nonce}
        value.update(changes);return canonical(sign(value,self.keys[actor]))

    def test_installed_ledger_opens_while_another_writer_holds_the_intake_database(self):
        args = native_execution()
        published = self.service.publish(*args)
        first_page = self.service.page(NEW, 0, 64)
        ack = self.service.ack(self.ack(first_page))

        with self.store.connect() as writer:
            writer.execute('BEGIN IMMEDIATE')
            opened = Feedback(self.store, self.policy, clock=lambda: self.now)
            with self.assertRaisesRegex(ContractError, 'feedback_scope_change_requires_explicit_migration'):
                Feedback(self.store, {NEW: [NEW], OTHER: [OTHER]})
            self.assertEqual(opened.publish(*args), {
                'persisted': 0, 'duplicates': 1, 'source_sha256': published['source_sha256'],
            })
            with self.assertRaises(sqlite3.OperationalError) as busy:
                opened.publish(*native_execution(rid='dry-' + '2' * 32))
            self.assertEqual(busy.exception.sqlite_errorcode, sqlite3.SQLITE_BUSY)

        self.assertEqual(opened.page(NEW, 0, 64)['events'], first_page['events'])
        self.assertEqual(opened.ack(self.ack(first_page)), ack)

    def test_new_ack_rejects_stale_scope_but_replays_an_existing_receipt(self):
        next_scope = Feedback(self.store, {NEW: [NEW], OTHER: [OTHER]}, clock=lambda: self.now)
        self.service.publish(*native_execution(owner=NEW))
        first_page = self.service.page(NEW, 0, 64)
        first_wire = self.ack(first_page)
        first_receipt = self.service.ack(first_wire)

        self.service.publish(*native_execution(owner=NEW, rid='dry-' + '2' * 32))
        second_page = self.service.page(NEW, first_receipt['ack_cursor'], 64)
        second_wire = self.ack(second_page, nonce='b' * 32)
        with self.store.connect() as connection:
            connection.execute('UPDATE research_feedback_ack_v1 SET scope_sha256=? WHERE actor=?',
                               (next_scope.scope_hash(NEW), NEW))

        with self.assertRaisesRegex(ContractError, 'feedback_scope_change_requires_explicit_migration'):
            self.service.ack(second_wire)
        self.assertEqual(self.service.ack(first_wire), first_receipt)
        self.assertEqual(next_scope.ack(first_wire), first_receipt)
        next_receipt = next_scope.ack(second_wire)
        self.assertEqual(next_receipt['ack_cursor'], second_page['next_cursor'])
        self.assertEqual(next_receipt['scope_sha256'], next_scope.scope_hash(NEW))

    def test_writer_contention_at_publish_replays_derived_and_raw_as_one_event(self):
        from executor.freqtrade_consumer import Consumer
        from executor.research_result_v1 import LEGACY_CAPACITY

        consumer = Consumer(self.store, self.root / '14_ledgers/research_consumer_v1')
        record, snapshot, gate = native_execution(owner=NEW)
        entry = snapshot['orders'][0]
        snapshot['events'] = [{
            'kind': 'ENTRY', 'pair': entry['ft_pair'], 'order_id': entry['order_id'],
            'signal_at': entry['order_date'],
        }]
        _, raw_events = rounds(record, snapshot, gate)
        self.assertEqual(len(raw_events), 1)
        event_id = raw_events[0]['event_id']
        control = consumer.directory / record['package_sha256'] / 'control'
        control.mkdir(parents=True)
        pending = control / 'feedback_pending_v1.json'
        with patch.dict(os.environ, QF_RESEARCH_FEEDBACK_V1='1'), \
                patch.object(consumer, '_authoritative', return_value=record), \
                patch('executor.read_delivery_v1.load_policy', return_value=self.policy), \
                patch('executor.read_delivery_v1.load_capacity', return_value=LEGACY_CAPACITY):
            with self.store.connect() as writer:
                writer.execute('BEGIN IMMEDIATE')
                result = persist_feedback_snapshot(consumer, record, snapshot, gate)
                self.assertTrue(result['original_snapshot_retained'])
            retained = json.loads(pending.read_bytes())
            self.assertEqual(retained['snapshot']['entry_request_evidence_status'], 'UNKNOWN')
            self.assertNotEqual(retained['snapshot'], snapshot)
            error = json.loads((control / 'feedback_pending_v1.error.json').read_bytes())
            self.assertEqual((error['operation'], error['sqlite_errorname']), ('feedback.publish_current', 'SQLITE_BUSY'))

            # The fresh observation has no round. Only the retained snapshot can publish it.
            empty_tables = {'trades': [], 'orders': []}
            empty_hash = sha256(native_bytes(empty_tables))
            fresh = dict(snapshot, **empty_tables, events=[], snapshot_sha256=empty_hash)
            fresh_gate = dict(gate, snapshot_sha256=empty_hash)
            result = persist_feedback_snapshot(consumer, record, fresh, fresh_gate)
            self.assertEqual(result['state'], 'PERSISTED')

        self.assertFalse(pending.exists())
        page = self.service.page(NEW, 0, 64)
        self.assertEqual([item['payload']['event']['event_id'] for item in page['events']], [event_id])
        replay = self.service.publish(record, snapshot, gate)
        self.assertEqual((replay['persisted'], replay['duplicates']), (0, 1))
        self.assertEqual(self.service.page(NEW, 0, 64), page)
        receipt = self.service.ack(self.ack(page))
        self.assertEqual(receipt['ack_cursor'], page['next_cursor'])

    def test_execution_projection_preserves_existing_event_ACK_and_original_SQL(self):
        self.service.publish(*native_execution())
        old=self.service.page(NEW,0,64);ack=self.service.ack(self.ack(old))
        self.service.publish(*native_execution(rid='dry-'+'2'*32))
        with self.store.connect()as c:
            before=list(c.execute('SELECT seq,payload FROM research_feedback_events_v1 ORDER BY seq'))
        upgraded=Feedback(self.store,self.policy,clock=lambda:self.now,execution_after_cursor=1)
        self.assertEqual(upgraded.page(NEW,0,1)['events'],old['events'])
        page=upgraded.page(NEW,1,64);payload=page['events'][0]['payload'];x=payload['round_execution']
        self.assertEqual(x['net_profit'],'-0.23')
        self.assertEqual(x['funding_fees'],'-0.005')
        self.assertEqual(x['holding_seconds'],'3600')
        self.assertEqual([f['price']for f in x['fills']],['100','99.8'])
        self.assertEqual(x['fees'],{'open':{'amount':'0.01','currency':'USDT'},'close':{'amount':'0.02','currency':'USDT'}})
        self.assertEqual(upgraded.page(NEW,1,64),page)
        self.assertEqual(upgraded.ack(self.ack(old)),ack)
        with self.store.connect()as c:self.assertEqual(list(c.execute('SELECT seq,payload FROM research_feedback_events_v1 ORDER BY seq')),before)

    def test_execution_projection_missing_native_amounts_remain_unknown(self):
        self.service.publish(*native())
        p=Feedback(self.store,self.policy,clock=lambda:self.now,execution_after_cursor=0).page(NEW,0,64)
        x=p['events'][0]['payload']['round_execution']
        self.assertEqual(x['net_profit'],'UNKNOWN');self.assertEqual(x['holding_seconds'],'UNKNOWN')
        self.assertEqual(x['fees']['open']['amount'],'UNKNOWN');self.assertEqual(x['fills'][0]['price'],'UNKNOWN')

    def test_observer_appends_missing_pre_cutover_details_once_without_rewriting_ACK(self):
        args=native_execution(owner=NEW);self.service.publish(*args)
        old=self.service.page(NEW,0,1);ack_raw=self.ack(old);ack=self.service.ack(ack_raw)
        with self.store.connect()as c:
            original=c.execute('SELECT seq,payload FROM research_feedback_events_v1').fetchone()
            sources=list(c.execute('SELECT * FROM research_feedback_sources_v1'))
        upgraded=Feedback(self.store,self.policy,clock=lambda:self.now,execution_after_cursor=1)
        with self.store.connect() as writer:
            writer.execute('BEGIN IMMEDIATE')
            with self.assertRaises(sqlite3.OperationalError) as busy:
                upgraded.publish(*args)
            self.assertEqual(busy.exception.sqlite_errorcode, sqlite3.SQLITE_BUSY)
        self.assertEqual(upgraded.publish(*args)['persisted'],1)
        page=upgraded.page(NEW,1,1);row=page['events'][0];p=row['payload']
        self.assertEqual(row['sequence'],2);self.assertEqual(p['source'],'native_round_details_v1')
        self.assertEqual(p['execution_details_of'],{'sequence':1,'payload_sha256':sha256(original[1])})
        self.assertEqual(p['round_execution']['net_profit'],'-0.23')
        self.assertEqual(upgraded.page(NEW,0,1)['events'],old['events'])
        self.assertEqual(upgraded.ack(ack_raw),ack)
        with self.store.connect() as writer:
            writer.execute('BEGIN IMMEDIATE')
            replay = upgraded.publish(*args)
            self.assertEqual((replay['persisted'], replay['duplicates']), (0, 1))
        self.assertEqual(upgraded.page(NEW,1,1),page)
        with self.store.connect()as c:
            self.assertEqual(c.execute('SELECT seq,payload FROM research_feedback_events_v1 WHERE seq=1').fetchone(),original)
            self.assertEqual(list(c.execute('SELECT * FROM research_feedback_sources_v1')),sources)
        self.assertEqual(upgraded.ack(self.ack(page,nonce='b'*32))['ack_cursor'],2)

    def test_execution_projection_refuses_corrupt_original_without_ACK(self):
        self.service.publish(*native_execution())
        with self.store.connect()as c:c.execute("UPDATE research_feedback_sources_v1 SET body=body||' '")
        service=Feedback(self.store,self.policy,clock=lambda:self.now,execution_after_cursor=0)
        with self.assertRaisesRegex(ContractError,'source_hash'):service.page(NEW,0,64)
        with self.store.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM research_feedback_ack_v1').fetchone()[0],0)

    def test_sixty_backlogged_events_all_sql_pages_survive_reconnect_and_duplicate(self):
        args=native(count=60);self.assertEqual(self.service.publish(*args)['persisted'],60)
        self.assertEqual(self.service.publish(*args)['duplicates'],60)
        service=Feedback(self.store,self.policy,clock=lambda:self.now)
        cursor=0;seen=[];pages=[]
        while True:
            page=service.page(NEW,cursor,13);pages.append(page);seen += [e['sequence']for e in page['events']]
            cursor=page['next_cursor']
            if not page['has_more']:break
        self.assertEqual(len(seen),60);self.assertEqual(len(set(seen)),60)
        for n,page in enumerate(pages):
            raw=self.ack(page,nonce=f'{n:032x}');receipt=service.ack(raw)
            self.assertEqual(service.ack(raw),receipt)
        self.assertEqual(service.page(NEW,cursor,13)['ack_cursor'],cursor)

    def test_ack_cannot_skip_or_go_back_and_unknown_replays_old_exact_receipt(self):
        self.service.publish(*native(count=4));p=self.service.page(NEW,0,2)
        later=self.service.page(NEW,p['next_cursor'],2)
        with self.assertRaisesRegex(ContractError,'out_of_order'):self.service.ack(self.ack(later))
        bad=json.loads(self.ack(p));bad['events'][0],bad['events'][1]=bad['events'][1],bad['events'][0]
        with self.assertRaisesRegex(ContractError,'exact_prefix'):self.service.ack(canonical(sign(bad,self.keys[NEW])))
        raw=self.ack(p);receipt=self.service.ack(raw)
        self.now+=timedelta(days=8)
        self.assertEqual(self.service.ack(raw),receipt)
        self.assertEqual(self.service.page(NEW,0,128)['events'][0]['sequence'],1)
        wrong=json.loads(raw);wrong['through_cursor']+=1
        with self.assertRaisesRegex(ContractError,'nonce_replay'):self.service.ack(canonical(sign(wrong,self.keys[NEW])))
        stale=json.loads(raw);stale['nonce']='b'*32
        with self.assertRaisesRegex(ContractError,'time_window'):self.service.ack(canonical(sign(stale,self.keys[NEW])))
        self.assertEqual(self.service.page(NEW,0,128)['ack_cursor'],p['next_cursor'])

    def test_same_trade_sequence_cross_runs_and_owners_does_not_collapse_or_leak(self):
        self.service.publish(*native())
        self.service.publish(*native(NEW,'dry-'+'2'*32))
        self.service.publish(*native(OTHER,'dry-'+'3'*32))
        page=self.service.page(NEW,0,128)
        self.assertEqual(len(page['events']),2)
        self.assertEqual({e['payload']['event']['trade_id']for e in page['events']},{1})
        self.assertEqual(len({e['payload']['event']['event_id']for e in page['events']}),2)
        self.assertEqual(len(self.service.page(OTHER,0,128)['events']),1)
        with self.assertRaises(ContractError):self.service.page('self-reported-owner',0,128)

    def test_only_real_reconciled_closed_rounds_publish_and_identity_conflict_holds(self):
        r,s,c=native();bad=copy.deepcopy(c);bad['reconciliation']='UNKNOWN_OR_FAILED'
        with self.assertRaisesRegex(ContractError,'snapshot_binding'):self.service.publish(r,s,bad)
        self.assertFalse(self.service.page(NEW,0,128)['events'])
        self.service.publish(r,s,c)
        c2=copy.deepcopy(c);c2['observed_at']='2026-11-01T00:01:00Z'
        self.assertEqual(self.service.publish(r,s,c2)['duplicates'],1)
        changed=copy.deepcopy(s);changed['orders'][1]['order_id']='dry_run_different_exit'
        changed['snapshot_sha256']=sha256(canonical({k:changed[k]for k in ('trades','orders')}))
        c2['snapshot_sha256']=changed['snapshot_sha256']
        with self.assertRaisesRegex(ContractError,'identity_conflict'):self.service.publish(r,changed,c2)
        self.assertEqual(len(self.service.page(NEW,0,128)['events']),1)

    def test_get_is_read_only_and_post_ack_has_distinct_domain_and_signature(self):
        self.service.publish(*native(count=3));app=FastAPI();attach_routes(app,self.service)
        with TestClient(app,base_url='https://synthetic.invalid')as client:
            path='/api/research/feedback/0/2';before=self.service.page(NEW,0,128)
            res=client.get(path,headers=self.auth(path));self.assertEqual(res.status_code,200)
            self.assertEqual(self.service.page(NEW,0,128)['ack_cursor'],before['ack_cursor'])
            self.assertEqual(client.get(path,headers=self.auth(path+'x')).status_code,401)
            self.assertEqual(client.get(path+'?owner='+OTHER,headers=self.auth(path)).status_code,400)
            bad=json.loads(self.ack(res.json()));bad['domain']='qf.research.read.v1'
            self.assertEqual(client.post('/api/research/feedback/ack',content=canonical(sign(bad,self.keys[NEW])),headers={'content-type':'application/json'}).status_code,422)
            self.assertEqual(client.post('/api/research/feedback/ack',content=self.ack(res.json()),headers={'content-type':'application/json'}).status_code,200)
            self.assertEqual(client.get(path).status_code,401)

    def test_wrong_key_future_stale_and_foreign_ack_cannot_mutate_cursor(self):
        self.service.publish(*native(count=2));app=FastAPI();attach_routes(app,self.service)
        with TestClient(app,base_url='https://synthetic.invalid')as client:
            path='/api/research/feedback/0/2'
            for change in ('key','future','stale'):
                header=json.loads(self.auth(path)['x-qf-read-envelope'])
                if change!='key':
                    header['generated_at']=(self.now+timedelta(seconds=1 if change=='future'else-301)).isoformat().replace('+00:00','Z')
                raw=canonical(sign(header,self.keys[OTHER]if change=='key'else self.keys[NEW])).decode()
                self.assertEqual(client.get(path,headers={'x-qf-read-envelope':raw}).status_code,401)
            p=self.service.page(NEW,0,2)
            bad=json.loads(self.ack(p));bad=sign(bad,self.keys[OTHER])
            self.assertEqual(client.post('/api/research/feedback/ack',content=canonical(bad),headers={'content-type':'application/json'}).status_code,422)
            future=self.ack(p,sent_at=(self.now+timedelta(seconds=1)).isoformat().replace('+00:00','Z'))
            self.assertEqual(client.post('/api/research/feedback/ack',content=future,headers={'content-type':'application/json'}).status_code,422)
            self.assertEqual(self.service.page(NEW,0,2)['ack_cursor'],0)

    def test_old_registered_key_keeps_finite_read_but_cannot_add_ack_control_writes(self):
        service=Feedback(self.store,{NEW:[NEW,OLD],OLD:[OLD]},clock=lambda:self.now)
        service.publish(*native());service.publish(*native(NEW,'dry-'+'2'*32))
        app=FastAPI();attach_routes(app,service)
        with TestClient(app,base_url='https://synthetic.invalid')as client:
            path='/api/research/feedback/0/128';page=client.get(path,headers=self.auth(path,OLD))
            self.assertEqual(page.status_code,200);self.assertEqual(len(page.json()['events']),1)
            self.assertFalse(page.json()['ack_allowed'])
            raw=self.ack(page.json(),actor=OLD)
            self.assertEqual(client.post('/api/research/feedback/ack',content=raw,headers={'content-type':'application/json'}).status_code,422)
        with self.store.connect()as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM research_feedback_ack_v1').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM research_feedback_ack_transports_v1').fetchone()[0],0)
        self.assertEqual(len(service.page(NEW,0,128)['events']),2)

    def test_full_original_source_is_retained_and_schema_upgrade_preserves_old_rows(self):
        r,s,c=native();self.service.publish(r,s,c)
        page=self.service.page(NEW,0,2);ref=page['events'][0]['payload']['source_ref']
        with self.store.connect()as db:
            raw=db.execute('SELECT body FROM research_feedback_sources_v1 WHERE digest=?',(ref['sha256'],)).fetchone()[0]
            self.assertEqual(sha256(raw),ref['sha256']);self.assertEqual(json.loads(raw),{'record':r,'snapshot':s,'control':c})
            self.assertEqual(db.execute('SELECT COUNT(*) FROM producers').fetchone()[0],3)
        Feedback(self.store,self.policy,clock=lambda:self.now)
        self.assertEqual(len(self.service.page(NEW,0,2)['events']),1)

    def test_actual_sqlite_floats_and_null_are_losslessly_bound_not_signing_json(self):
        r,s,c=native();s['trades'][0].update(stake_amount=49.5,fee_close_cost=None)
        for row in s['orders']:row['filled']=0.125
        digest=sha256(native_bytes({k:s[k]for k in ('trades','orders')}))
        s['snapshot_sha256']=c['snapshot_sha256']=digest
        self.assertEqual(self.service.publish(r,s,c)['persisted'],1)
        ref=self.service.page(NEW,0,2)['events'][0]['payload']['source_ref']
        with self.store.connect()as db:doc=json.loads(db.execute('SELECT body FROM research_feedback_sources_v1 WHERE digest=?',(ref['sha256'],)).fetchone()[0])
        self.assertIsNone(doc['snapshot']['trades'][0]['fee_close_cost'])
        self.assertEqual(doc['snapshot']['trades'][0]['stake_amount'],49.5)

    def test_optional_feedback_usage_is_shared_and_old_trial_counts_unchanged(self):
        from executor.rejected_retention_v1 import retention_usage
        from executor.research_result_v1 import Capacity
        with self.store.connect()as db:before=retention_usage(db)
        self.service.publish(*native())
        with self.store.connect()as db:after=retention_usage(db)
        self.assertEqual(after['result_documents'],before['result_documents'])
        self.assertEqual(after['result_transports'],before['result_transports'])
        self.assertGreater(after['feedback_retained_bytes'],0)
        self.assertEqual(after['total_retained_bytes']-before['total_retained_bytes'],after['feedback_retained_bytes'])
        # A genuinely insufficient shared physical reservation rejects new data;
        # it is not a fixture that merely changes a reported row count.
        self.store.research_result_capacity=Capacity(8192,16384,16_000_000,64_000_000,128_000_000,4_000_000,())
        with patch('executor.research_result_v1.physical_usage',return_value=128_000_000):
            with self.assertRaisesRegex(ContractError,'physical_capacity'):self.service.publish(*native(NEW,'dry-'+'9'*32))
        self.assertEqual(len(self.service.page(NEW,0,128)['events']),1)

    def test_ack_original_envelope_retained_and_scope_cannot_silently_expand_after_cursor(self):
        self.service.publish(*native());page=self.service.page(NEW,0,128);raw=self.ack(page)
        self.service.ack(raw)
        with self.store.connect()as db:self.assertEqual(db.execute('SELECT envelope FROM research_feedback_ack_transports_v1').fetchone()[0],raw)
        with self.assertRaisesRegex(ContractError,'scope_change'):
            Feedback(self.store,{NEW:[NEW,OLD,OTHER]},clock=lambda:self.now)

    def test_interrupted_ack_transaction_and_isolated_backup_restore_preserve_exact_retry(self):
        self.service.publish(*native(count=3));page=self.service.page(NEW,0,2);raw=self.ack(page)
        with self.store.connect()as c:
            c.execute("CREATE TRIGGER synthetic_only_ack_crash BEFORE INSERT ON research_feedback_ack_transports_v1 BEGIN SELECT RAISE(ABORT,'synthetic interrupted ack'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.service.ack(raw)
        self.assertEqual(self.service.page(NEW,0,2)['ack_cursor'],0)
        with self.store.connect()as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM research_feedback_ack_transports_v1').fetchone()[0],0)
            c.execute('DROP TRIGGER synthetic_only_ack_crash')
        receipt=self.service.ack(raw)
        folder=self.root/'isolated-restore';folder.mkdir();target=sqlite3.connect(folder/'intake.sqlite3')
        with self.store.connect()as original:original.backup(target)
        target.close();restored=Feedback(Intake(folder),self.policy,clock=lambda:self.now)
        self.assertEqual(restored.ack(raw),receipt)
        remaining=restored.page(NEW,page['next_cursor'],128)
        self.assertEqual(len(remaining['events']),1)
        self.assertEqual(remaining['ack_cursor'],page['next_cursor'])

    def test_receipt_lookup_is_exact_scope_and_does_not_add_transport(self):
        result={'candidate_sha256':'a'*64,'input_sha256':'b'*64,'evaluation_sha256':'c'*64,
                'original_decision':'TEST','result_file_sha256':'d'*64,'completed_at':'2026-10-31T00:00:00Z','original_ref':'synthetic-only'}
        digest=sha256(canonical(result));receipt='research-result-'+sha256(canonical([OLD,digest]))
        with self.store.connect()as c:c.execute('INSERT INTO research_results_v1 VALUES(?,?,?,?,?)',(OLD,digest,receipt,canonical(result),'2026-10-31T00:00:01Z'))
        reply=self.service.receipt(NEW,OLD,digest)
        self.assertEqual(reply['receipt_id'],receipt);self.assertEqual(reply['origin_producer_id'],OLD)
        self.assertIsNone(self.service.receipt(NEW,NEW,digest))
        with self.assertRaisesRegex(ContractError,'scope'):self.service.receipt(OTHER,OLD,digest)
        with self.store.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM research_result_transports_v1').fetchone()[0],0)
        app=FastAPI();attach_routes(app,self.service)
        with TestClient(app,base_url='https://synthetic.invalid')as client:
            p='/api/research/result_receipt/'+OLD+'/'+digest;self.assertEqual(client.get(p,headers=self.auth(p)).status_code,200)
            p='/api/research/result_receipt/'+NEW+'/'+digest;self.assertEqual(client.get(p,headers=self.auth(p)).status_code,404)

    def test_policy_is_root_pinned_not_actor_supplied_and_legacy_status_remains(self):
        directory=self.root/'09_configs/research_executor_v1';directory.mkdir(parents=True)
        path=directory/'feedback_policy_v1.json';raw=canonical({'schema_version':1,'mode':'TEST','live':False,'read_owners':self.policy});path.write_bytes(raw);path.chmod(0o600)
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_POLICY_SHA256=sha256(raw)):
            self.assertEqual(load_policy(self.root,owner=os.getuid()),self.policy)
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_POLICY_SHA256='0'*64),self.assertRaises(ContractError):load_policy(self.root,owner=os.getuid())
        app=FastAPI();artifact=self.root/'PIPELINE.md';artifact.write_text('Synthetic only\n')
        attach_read_routes(app,self.store.db,artifact_files={'PIPELINE.md':artifact},source_commit='a'*40,
                           read_scope_policy={NEW:[NEW,OLD]},clock=lambda:self.now)
        with TestClient(app,base_url='https://synthetic.invalid')as client:
            p='/api/research/status'
            self.assertEqual(client.get(p,headers=self.auth(p,NEW)).status_code,200)
            self.assertEqual(client.get(p,headers=self.auth(p,OLD)).status_code,200)
            self.assertEqual(client.get(p,headers=self.auth(p,OTHER)).status_code,401)

    def test_actual_api_attach_uses_same_store_policy_and_fails_soft_when_missing(self):
        from executor.api_v1 import attach
        from executor.research_result_v1 import Capacity
        self.now=datetime.now(timezone.utc)
        capacity=Capacity(8192,16384,16_000_000,64_000_000,128_000_000,4_000_000,())
        directory=self.root/'09_configs/research_executor_v1';directory.mkdir(parents=True)
        path=directory/'feedback_policy_v1.json'
        raw=canonical({'schema_version':1,'mode':'TEST','live':False,'read_owners':self.policy})
        path.write_bytes(raw);path.chmod(0o600)
        real_loader=load_policy
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1',QF_RESEARCH_FEEDBACK_POLICY_SHA256=sha256(raw)),patch('executor.read_delivery_v1.load_policy',side_effect=lambda root:real_loader(root,owner=os.getuid())):
            app=FastAPI();attach(app,self.root,research_result_capacity=capacity)
        self.assertEqual(app.state.research_feedback_status,'READY')
        with TestClient(app,base_url='https://synthetic.invalid')as client:
            p='/api/research/feedback/0/2';self.assertEqual(client.get(p,headers=self.auth(p)).status_code,200)
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch('executor.read_delivery_v1.open_delivery',side_effect=ContractError('feedback_policy_pin')):
            app=FastAPI();attach(app,self.root,research_result_capacity=capacity)
        self.assertEqual(app.state.research_feedback_status,'UNAVAILABLE_CHECK_FIXED_POLICY')
        self.assertIn('/api/research/result',app.openapi()['paths'])
        self.assertNotIn('/api/research/feedback/{after}/{limit}',app.openapi()['paths'])
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch('executor.read_delivery_v1.open_delivery',side_effect=sqlite3.OperationalError('synthetic busy')):
            app=FastAPI();attach(app,self.root,research_result_capacity=capacity)
        self.assertEqual(app.state.research_feedback_status,'UNAVAILABLE_CHECK_FIXED_POLICY')
        self.assertIn('/api/research/result',app.openapi()['paths'])

    def test_cold_receiver_without_retired_artifacts_registers_status_pairing_and_feedback(self):
        import types
        from executor.research_result_v1 import Capacity
        source=Path(__file__).resolve().parents[1]
        cold=self.root/'cold-release';(cold/'producer').mkdir(parents=True)
        for name in ('contract_vectors_v1.json','cross_contract_vectors_v1.json'):
            (cold/'producer'/name).write_bytes((source/'producer'/name).read_bytes())
        module=types.ModuleType('cold_receiver_actual_api')
        module.__file__=str(cold/'executor/api_v1.py')
        raw=(source/'executor/api_v1.py').read_bytes()
        exec(compile(raw,module.__file__,'exec'),module.__dict__)
        directory=self.root/'09_configs/research_executor_v1';directory.mkdir(parents=True)
        policy=canonical({'schema_version':1,'mode':'TEST','live':False,'read_owners':self.policy})
        path=directory/'feedback_policy_v1.json';path.write_bytes(policy);path.chmod(0o600)
        capacity=Capacity(8192,16384,16_000_000,64_000_000,128_000_000,4_000_000,())
        self.now=datetime.now(timezone.utc);loader=load_policy
        with patch.dict(os.environ,{'QF_RESEARCH_READ_V1':'1','QF_RESEARCH_FEEDBACK_V1':'1',
                'QF_RESEARCH_FEEDBACK_POLICY_SHA256':sha256(policy),
                'QF_RESEARCH_READ_SOURCE_COMMIT':'a'*40},clear=True),patch(
                'executor.read_delivery_v1.load_policy',side_effect=lambda root:loader(root,owner=os.getuid())):
            app=FastAPI();module.attach(app,self.root,research_result_capacity=capacity)
        self.assertEqual(app.state.research_read_status,'READY')
        self.assertEqual(app.state.research_feedback_status,'READY')
        with TestClient(app)as client:
            self.assertEqual(client.get('/api/research/status',headers=self.auth('/api/research/status')).status_code,200)
            self.assertEqual(client.get('/api/research/feedback/0/2',headers=self.auth('/api/research/feedback/0/2')).status_code,200)
            pairing=client.get('/api/research/pairing');self.assertEqual(pairing.status_code,200)
            self.assertEqual(pairing.json()['cross_contract_vectors']['source_commit'],'a'*40)
            index=client.get('/api/research/artifacts');self.assertEqual(index.status_code,200)
            self.assertEqual(set(index.json()['files']),{'cross_contract_vectors_v1.json'})
            self.assertEqual(client.get('/api/research/status').status_code,401)
            self.assertEqual(client.get('/api/research/feedback/0/2').status_code,401)

    def test_original_native_default_intake_loads_same_fixed_capacity_without_mutating_it(self):
        from executor.research_result_v1 import Capacity, LEGACY_CAPACITY
        from executor.freqtrade_consumer import Consumer
        cap=Capacity(8192,16384,16_000_000,64_000_000,128_000_000,4_000_000,())
        for rel,value in [('09_configs/research_intake_v1/result_capacity_v1.json',cap.to_document()),
            ('09_configs/research_executor_v1/feedback_policy_v1.json',{'schema_version':1,'mode':'TEST','live':False,'read_owners':self.policy})]:
            p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(canonical(value));p.chmod(0o600)
        capacity_path=self.root/'09_configs/research_intake_v1/result_capacity_v1.json'
        policy_path=self.root/'09_configs/research_executor_v1/feedback_policy_v1.json'
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1');r,s,c=native()
        (consumer.directory/r['package_sha256']/'control').mkdir(parents=True)
        self.assertIs(self.store.research_result_capacity,LEGACY_CAPACITY)
        original_policy,original_capacity=load_policy,load_capacity
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1',QF_RESEARCH_FEEDBACK_POLICY_SHA256=sha256(policy_path.read_bytes()),QF_RESEARCH_RESULT_CAPACITY_SHA256=sha256(capacity_path.read_bytes())),patch.object(consumer,'_authoritative',return_value=r),patch('executor.read_delivery_v1.load_policy',side_effect=lambda root:original_policy(root,owner=os.getuid())),patch('executor.read_delivery_v1.load_capacity',side_effect=lambda root:original_capacity(root,owner=os.getuid())):
            self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PERSISTED')
        self.assertIs(self.store.research_result_capacity,LEGACY_CAPACITY)
        self.assertEqual(len(self.service.page(NEW,0,128)['events']),1)

    def test_absent_feedback_tables_keep_original_usage_shape_and_partial_upgrade_rejects(self):
        from executor.rejected_retention_v1 import retention_usage
        other=Intake(self.root/'old-eleven-table-fixture')
        with other.connect()as c:
            value=retention_usage(c)
            self.assertNotIn('feedback_retained_bytes',value)
            self.assertEqual(value['total_retained_bytes'],0)
            c.execute('CREATE TABLE research_feedback_ack_v1(actor TEXT)')
        with other.connect()as c,self.assertRaisesRegex(ContractError,'feedback_storage_schema'):retention_usage(c)

    def test_failed_observer_delivery_retains_original_and_same_observer_repairs_once(self):
        from executor.freqtrade_consumer import Consumer
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1')
        r,s,c=native();control=consumer.directory/r['package_sha256']/'control';control.mkdir(parents=True)
        s['trades'][0].update(stake_amount=49.5,fee_close_cost=None)
        s['snapshot_sha256']=c['snapshot_sha256']=sha256(native_bytes({k:s[k]for k in ('trades','orders')}))
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch.object(consumer,'_authoritative',return_value=r),patch('executor.read_delivery_v1.open_delivery',return_value=self.service):
            with patch.object(self.service,'publish',side_effect=OSError('synthetic namespace denied')):
                out=persist_feedback_snapshot(consumer,r,s,c)
            self.assertEqual(out['state'],'PENDING_RETRY')
            pending=control/'feedback_pending_v1.json';self.assertTrue(pending.is_file())
            original=pending.read_bytes();self.assertEqual(json.loads(original)['snapshot'],s)
            self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PERSISTED')
            self.assertFalse(pending.exists());self.assertEqual(len(self.service.page(NEW,0,128)['events']),1)
        # New intake tables do not appear in strict original consumer schema.
        with consumer.connect()as db:self.assertEqual({x[0]for x in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")},{'runs','order_events'})

    def test_optional_request_read_failure_does_not_block_original_cost_delivery(self):
        from executor.freqtrade_consumer import Consumer
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1')
        r,s,c=native_execution();control=consumer.directory/r['package_sha256']/'control';control.mkdir(parents=True)
        original=copy.deepcopy(s)
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch.object(consumer,'_authoritative',return_value=r),patch('executor.read_delivery_v1.open_delivery',return_value=self.service),patch('executor.feedback_v1.retain_entry_request_originals',side_effect=RuntimeError('optional read')):
            out=persist_feedback_snapshot(consumer,r,s,c)
        self.assertEqual(out['state'],'PERSISTED');self.assertEqual(s,original)
        self.assertFalse((control/'feedback_pending_v1.json').exists())
        service=Feedback(self.store,self.policy,clock=lambda:self.now,execution_after_cursor=0)
        x=service.page(NEW,0,64)['events'][0]['payload']['round_execution']
        self.assertEqual(x['net_profit'],'-0.23');self.assertEqual(x['fees']['open']['amount'],'0.01')
        self.assertEqual(x['entry_request_evidence']['status'],'UNKNOWN')

    def test_optional_budget_is_shed_before_pending_and_retained_retry_is_exact(self):
        from executor.freqtrade_consumer import Consumer
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1')
        r,s,c=native_execution();control=consumer.directory/r['package_sha256']/'control';control.mkdir(parents=True)
        rich=dict(s,entry_request_originals=[{'padding':'x'*4_100_001}])
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch.object(consumer,'_authoritative',return_value=r),patch('executor.read_delivery_v1.open_delivery',return_value=self.service):
            with patch('executor.feedback_v1.retain_entry_request_originals',return_value=rich),patch.object(self.service,'publish',side_effect=sqlite3.OperationalError('synthetic busy')):
                self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PENDING_RETRY')
            saved=json.loads((control/'feedback_pending_v1.json').read_bytes())
            self.assertEqual(saved['snapshot'],s)
            original_publish=self.service.publish;calls=[]
            def publish(record,snapshot,gate):
                calls.append(copy.deepcopy((record,snapshot,gate)));return original_publish(record,snapshot,gate)
            with patch.object(self.service,'publish',side_effect=publish),patch('executor.feedback_v1.retain_entry_request_originals',side_effect=RuntimeError('changed late input')):
                self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PERSISTED')
            self.assertEqual(calls[0],(r,s,c));self.assertFalse((control/'feedback_pending_v1.json').exists())
            self.assertEqual(len(self.service.page(NEW,0,64)['events']),1)

    def test_original_sqlite_error_is_private_retained_and_logged_without_changing_replay(self):
        from executor.freqtrade_consumer import Consumer
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1')
        r,s,c=native();control=consumer.directory/r['package_sha256']/'control';control.mkdir(parents=True)
        def failed(*_):
            with sqlite3.connect(':memory:')as db:
                db.execute('SELECT * FROM missing_feedback_error_fixture')
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch.object(consumer,'_authoritative',return_value=r),patch('executor.read_delivery_v1.open_delivery',return_value=self.service):
            with patch.object(self.service,'publish',side_effect=failed),self.assertLogs('executor.read_delivery_v1',level='WARNING')as logs:
                out=persist_feedback_snapshot(consumer,r,s,c)
            self.assertTrue(out['original_snapshot_retained'])
            error_path=control/'feedback_pending_v1.error.json';error=json.loads(error_path.read_bytes())
            self.assertEqual(error_path.stat().st_mode&0o777,0o600)
            self.assertEqual(error['error_class'],'sqlite3.OperationalError')
            self.assertEqual(error['error_message'],'no such table: missing_feedback_error_fixture')
            self.assertIn('test_r55_feedback_delivery.py:failed:',error['sql_statement_id'])
            self.assertEqual((error['sqlite_errorname'],error['operation']),('SQLITE_ERROR','feedback.publish_current'))
            self.assertIn(error['error_message'],'\n'.join(logs.output))
            self.assertEqual(set(json.loads((control/'feedback_pending_v1.json').read_bytes())),{'schema_version','record_sha256','snapshot','control'})
            self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PERSISTED')
            self.assertFalse((control/'feedback_pending_v1.json').exists())

    def test_real_intake_lock_does_not_wait_in_risk_observer_and_recovers(self):
        from executor.freqtrade_consumer import Consumer
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1')
        r,s,c=native();(consumer.directory/r['package_sha256']/'control').mkdir(parents=True)
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch.object(consumer,'_authoritative',return_value=r),patch('executor.read_delivery_v1.open_delivery',return_value=self.service):
            for mode in ('IMMEDIATE','EXCLUSIVE'):
                lock=self.store.connect();lock.execute('BEGIN '+mode);start=time.monotonic()
                try:result=persist_feedback_snapshot(consumer,r,s,c)
                finally:lock.rollback();lock.close()
                self.assertLess(time.monotonic()-start,1)
                self.assertEqual(result['state'],'PENDING_RETRY')
                self.assertTrue(result['original_snapshot_retained'])
                self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PERSISTED')
        self.assertEqual(len(self.service.page(NEW,0,128)['events']),1)

    def test_unrenderable_error_still_retains_original_replay_and_recovers(self):
        from executor.freqtrade_consumer import Consumer
        class Unrenderable(Exception):
            def __str__(self):raise RuntimeError('synthetic formatter failure')
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1')
        r,s,c=native();control=consumer.directory/r['package_sha256']/'control';control.mkdir(parents=True)
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch.object(consumer,'_authoritative',return_value=r),patch('executor.read_delivery_v1.open_delivery',return_value=self.service):
            with patch.object(self.service,'publish',side_effect=Unrenderable()):
                result=persist_feedback_snapshot(consumer,r,s,c)
            self.assertTrue(result['original_snapshot_retained'])
            pending=json.loads((control/'feedback_pending_v1.json').read_bytes())
            self.assertEqual(set(pending),{'schema_version','record_sha256','snapshot','control'})
            self.assertEqual(pending['snapshot'],s)
            self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PERSISTED')
        self.assertEqual(len(self.service.page(NEW,0,128)['events']),1)

    def test_pending_is_private_before_rename_and_recovers_after_directory_fsync_interruption(self):
        from executor.freqtrade_consumer import Consumer
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1')
        r,s,c=native();control=consumer.directory/r['package_sha256']/'control';control.mkdir(parents=True)
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch.object(consumer,'_authoritative',return_value=r),patch('executor.read_delivery_v1.open_delivery',return_value=self.service):
            with patch.object(self.service,'publish',side_effect=OSError('synthetic denied')),patch('executor.read_delivery_v1.os.fsync',side_effect=[None,OSError('synthetic interrupted after rename')]):
                self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PENDING_RETRY')
            pending=control/'feedback_pending_v1.json'
            self.assertEqual(pending.stat().st_mode&0o777,0o600)
            self.assertEqual(json.loads(pending.read_bytes())['snapshot'],s)
            self.assertEqual(persist_feedback_snapshot(consumer,r,s,c)['state'],'PERSISTED')
            self.assertFalse(pending.exists())
        self.assertEqual(len(self.service.page(NEW,0,128)['events']),1)

    def test_unexpected_feedback_hook_failure_keeps_real_observer_saved_pass_and_run(self):
        import executor.freqtrade_native_supervisor as n
        from executor.freqtrade_consumer import Consumer
        consumer=Consumer(self.store,self.root/'14_ledgers/research_consumer_v1')
        r,s,c=native();r.pop('account_gate_scope');r.update(strategy_sha256='a'*64,params_sha256='b'*64)
        base=consumer.directory/r['package_sha256']
        for d in ('control','state'):(base/d).mkdir(parents=True)
        s['events']=[];c['new_entries_allowed']=True
        loaded={k:r[k]for k in ('run_id','package_sha256','strategy_class','strategy_sha256','params_sha256')}
        loaded.update(freqtrade_version='2026.9',dry_run=True,exchange_credentials_present=False,pid=7)
        heartbeat={'run_id':r['run_id'],'pid':7,'at':datetime.now(timezone.utc).isoformat().replace('+00:00','Z')}
        supervisor=n.NativeSupervisor.__new__(n.NativeSupervisor);supervisor.consumer=consumer
        supervisor.limits=SimpleNamespace(uid=65532,pids=64,python_entry='/synthetic/python',state_bytes=8_000_000)
        def read(path,*a,**kw):return json.dumps(loaded if str(path).endswith('loaded_runtime.json')else heartbeat).encode()
        real_text=Path.read_text;real_bytes=Path.read_bytes
        def text(path,*a,**kw):
            if str(path).endswith('/cgroup.procs'):return '4321'
            if str(path)=='/proc/4321/status':return 'NSpid:\t4321 7\nUid:\t65532 65532 65532 65532\nCapEff:\t0\nNoNewPrivs:\t1\n'
            if str(path)=='/proc/4321/stat':return 'synthetic birth checked separately'
            return real_text(path,*a,**kw)
        def binary(path,*a,**kw):return b'/synthetic/python\0-B\0/input/qf_runtime_bootstrap.py\0'if str(path)=='/proc/4321/cmdline'else real_bytes(path,*a,**kw)
        with patch.dict(os.environ,QF_RESEARCH_FEEDBACK_V1='1'),patch.object(consumer,'_authoritative',return_value=r),patch.object(supervisor,'_inspect',return_value={}),patch.object(supervisor,'plan',return_value={}),patch.object(supervisor,'_verify_unit'),patch.object(n,'_read',side_effect=read),patch.object(n,'_same_birth',return_value=True),patch.object(n,'_host_memory',return_value=(1_000_000_000,1_000_000_000)),patch.object(Path,'read_text',text),patch.object(Path,'read_bytes',binary),patch.object(n.os,'readlink',side_effect=lambda p:str(p)),patch('executor.read_delivery_v1.persist_feedback_snapshot',side_effect=OSError('synthetic optional import/call failure')):
            value=supervisor.observe_once(r,quote_source=lambda pairs:{},collector=lambda *a:s,controller=lambda *a:dict(c))
        self.assertEqual(value['control']['reconciliation'],'PASS')
        self.assertTrue(value['control']['new_entries_allowed'])
        self.assertEqual(value['feedback']['state'],'PENDING_RETRY')
        gate=json.loads((base/'control/entry_gate.json').read_bytes())
        self.assertEqual(gate['reconciliation'],'PASS');self.assertTrue(gate['new_entries_allowed'])

    def test_seven_days_unconfirmed_retained_and_existing_business_observer_warns(self):
        self.service.publish(*native());self.now+=timedelta(days=7,hours=1)
        with self.assertLogs('executor.feedback_v1',level='WARNING')as capture:self.service.publish(*native())
        self.assertTrue(any('retention_warning'in s for s in capture.output))
        self.assertEqual(len(self.service.page(NEW,0,128)['events']),1)
        self.assertFalse(self.service.page(NEW,0,128)['deletion_enabled'])


if __name__=='__main__':unittest.main(verbosity=2)
