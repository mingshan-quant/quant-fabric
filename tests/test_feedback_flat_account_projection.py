"""Synthetic Root observer -> intake -> signed HTTPS ASGI reads, no venue access."""
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from executor import feedback_v1 as F
from executor.live_account_v1 import save_source
from executor.position_policy import dynamic_policy
from executor.read_delivery_v1 import attach_routes, persist_feedback_snapshot
from producer.contract_v1 import canonical, sha256
from tests import test_r55_feedback_delivery as delivery
from tests.test_read_projection_v1 import http


class FlatAccountProjection(unittest.TestCase):
    def setUp(self):
        self.fixture=delivery.Delivery()
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        self.case=self.fixture
        self.base=self.case.root/'native'
        self.service=F.Feedback(self.case.store,{delivery.NEW:[delivery.NEW,delivery.OLD],
            delivery.OLD:[delivery.OLD,delivery.NEW]},clock=lambda:delivery.NOW,execution_after_cursor=0)
        self.app=FastAPI(); attach_routes(self.app,self.service)
        self.source=self.base/'live_sources'
        self.source.mkdir(parents=True,mode=0o700)

    def original(self, number=1, *, padding=0, source='good', owner=delivery.NEW):
        rid='live-'+str(number).zfill(32)
        r,s,c=delivery.native_execution(owner=owner,rid=rid)
        policy=dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1',horizon_minutes=60)
        r.update(mode='LIVE',pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],
            account_gate_scope=dict(environment='LIVE',live_enabled=True,account_policy=policy))
        for i,order in enumerate(s['orders'],1):order['order_id']=str(i)
        at='2026-10-31T22:00:00Z'
        start=int(datetime.fromisoformat(at.replace('Z','+00:00')).timestamp()*1000)
        def fill(price,t,fee,pnl):
            return dict(qty='1',price=price,time=t,commission=fee,commissionAsset='USDT',realizedPnl=pnl)
        c['live_venue']={'rounds':{'1':{'complete':True,'orders':{
            '1':{'fills':[fill('100',start,'.01','0')]},'2':{'fills':[fill('102',start+3600000,'.02','2')]}},
            'funding':{'amount':'-.005','complete':True}}}}
        s['snapshot_sha256']=c['snapshot_sha256']=sha256(F.native_bytes({k:s[k] for k in ('trades','orders')}))
        observed=at if source!='outside' else '2026-10-31T21:59:39Z'
        private=dict(venue=dict(observed_at=observed,positions=[] if source!='nonflat' else [1],open_orders=[],
            equity='120',available_balance='110',account=dict(totalMarginBalance='120',availableBalance='110')),
            reconciliation=dict(reconciled=True),permissions={'SECRET_SENTINEL':'x'*13000},
            no_order_queries=[],no_order_proofs=[],permission_sources=[])
        pin=sha256(F.native_bytes(private)); path=self.source/(pin+'.json')
        if source!='missing':save_source(path, private if source!='changed' else {})
        client='qf-'+'a'*28
        plan=dict(source_sha256=pin,observed_at=observed,algorithm=policy['algorithm'],policy=policy,
                  equity='120',available_before='110',unreflected_reservations='0')
        order=s['orders'][0];pair=order['ft_pair']
        body=F.native_bytes(dict(intent_id=client, client_order_id=client,pair=pair,run_id=rid,
            package_sha256=r['package_sha256'],strategy_id=r['strategy_class'],signal_at=at,
            position_plan=plan,padding='x'*padding)).decode()
        s['events']=[dict(kind='ENTRY',pair=pair,order_id='1',signal_at=at)]
        state=self.base/r['package_sha256']/'state';state.mkdir(parents=True)
        with closing(sqlite3.connect(state/'entry_attempts.sqlite3')) as db,db:
            db.executescript('CREATE TABLE order_bindings(pair,order_id,signal_at,kind);'
                             'CREATE TABLE account_native_requests(client_id,body,phase,order_id);')
            db.execute('INSERT INTO order_bindings VALUES(?,?,?,?)',(pair,'1',at,'ENTRY'))
            db.execute('INSERT INTO account_native_requests VALUES(?,?,?,?)',(client,body,'ORDER_RETURNED','1'))
        return (r,s,c),pin,path,sha256(body.encode())

    def publish(self, args):
        consumer=SimpleNamespace(directory=self.base,intake=self.case.store,_authoritative=lambda r:r)
        with patch.dict(os.environ,{'QF_RESEARCH_FEEDBACK_V1':'1'}),patch(
                'executor.read_delivery_v1.open_delivery',return_value=self.service):
            report=persist_feedback_snapshot(consumer,*args)
        self.assertEqual(report['state'],'PERSISTED',report)

    def get(self, *, after=0, actor=delivery.NEW, headers=(), auth=True):
        path='/api/research/feedback/'+str(after)+'/64'
        envelope=self.case.auth(path,actor)['x-qf-read-envelope'].encode() if auth else None
        return asyncio.run(http(self.app,path,envelope=envelope,extra_headers=headers))

    def rows(self, *, opt=False, **kw):
        headers=((b'accept',F.FLAT_ACCEPT),) if opt else ()
        status,raw,_=self.get(headers=headers,**kw)
        self.assertEqual(status,200,raw[:400]); return json.loads(raw)['events']

    def test_signed_owner_only_get_reopens_persisted_witness_with_original_fees(self):
        (r,s,c),pin,path,request=self.original()
        self.publish((r,s,c))
        size=path.stat().st_size; path.unlink()
        default=self.rows()
        rich=self.rows(opt=True)
        projected=rich[0]['payload']['round_execution']
        evidence=projected['entry_request_evidence']
        witness=evidence.pop('flat_entry_account_v1')
        self.assertEqual(witness,dict(source_sha256=pin,request_sha256=request,source_bytes=size,
            observed_at='2026-10-31T22:00:00Z',signal_at='2026-10-31T22:00:00Z',open_orders=0,open_positions=0,reconciled=True))
        self.assertGreater(witness['source_bytes'],12000)
        self.assertEqual(rich,default)
        self.assertEqual(projected['net_profit'],'1.965')
        self.assertEqual(projected['fees']['open']['amount'],'0.01')
        self.assertNotIn('SECRET_SENTINEL',str(witness))
        self.assertEqual(self.rows(opt=True,actor=delivery.OLD),default)
        self.assertEqual(self.get(headers=((b'accept',F.FLAT_ACCEPT),),auth=False)[0],401)
        code,body,_=self.get(headers=((b'accept',F.FLAT_ACCEPT),(b'accept',F.FLAT_ACCEPT)))
        self.assertEqual((code,json.loads(body)['events']),(200,default))
        self.service.ack(self.case.ack(json.loads(self.get()[1])))
        first_default=self.get()[1];first_rich=self.get(headers=((b'accept',F.FLAT_ACCEPT),))[1]
        self.publish((r,s,c))
        self.assertEqual((self.get()[1],self.get(headers=((b'accept',F.FLAT_ACCEPT),))[1]),(first_default,first_rich))

    def test_first_visible_signed_page_already_has_available_witness(self):
        args, _, path, _ = self.original()
        finder = F._flat_entry_accounts
        retain = self.service._retain_flat_receipts

        def read_before_write(*parameters):
            # An independent writer can still acquire intake while reading files.
            with self.case.store.connect(nonblocking=True) as db:
                db.execute('BEGIN IMMEDIATE')
            self.assertEqual(self.rows(opt=True), [])
            return finder(*parameters)

        def get_before_receipt(*parameters):
            # A real concurrent signed read is still on the old committed page.
            self.assertEqual(self.rows(opt=True), [])
            return retain(*parameters)

        with patch.object(F, '_flat_entry_accounts', side_effect=read_before_write) as preflight, \
                patch.object(self.service, '_retain_flat_receipts', side_effect=get_before_receipt) as custody:
            self.publish(args)
            self.assertEqual((preflight.call_count, custody.call_count), (1, 1))
        first, = self.rows(opt=True)
        base, = self.rows()
        proof = first['payload']['round_execution']['entry_request_evidence'].pop('flat_entry_account_v1')
        self.assertEqual(proof['source_bytes'], path.stat().st_size)
        self.assertEqual(first, base)

    def test_missing_changed_nonflat_expired_alias_and_preexisting_events_keep_original(self):
        for i,source in enumerate(('missing','changed','nonflat','outside','good'),1):
            args,pin,path,_=self.original(i,source=source,owner=delivery.OLD if i==5 else delivery.NEW)
            self.publish(args)
            self.assertEqual(self.rows(opt=True,after=i-1),self.rows(after=i-1))
        args,pin,path,_=self.original(6)
        r,s,c=args
        self.service.publish(r,F.retain_entry_request_originals(self.base/r['package_sha256']/'state',r,s),c)
        before=self.rows(after=5)
        self.publish(args)  # Same existing event stays without a witness.
        self.assertEqual(self.rows(opt=True,after=5),before)

    def test_optional_witness_yields_to_entry_request_and_full_original_page(self):
        args,*_=self.original()
        self.publish(args)
        base=self.rows()[0]
        per_round=len(canonical(base['payload']['round_execution']))
        args,*_=self.original(2,padding=11994-per_round)
        self.publish(args)
        before=self.rows(after=1)
        self.assertEqual(self.rows(after=1,opt=True),before)
        self.assertEqual(before[0]['payload']['round_execution']['entry_request_evidence']['status'],'AVAILABLE')
        per_row=len(canonical(base))
        for number in range(3,7):
            args,*_=self.original(number,padding=9965-per_row)
            self.publish(args)
        normal=self.rows(after=2); extended=self.rows(after=2,opt=True)
        self.assertEqual(len(normal),4)
        self.assertGreater(len(canonical(normal)),39700)
        self.assertLessEqual(len(canonical(extended)),40000)
        self.assertEqual(extended,normal)

    def test_supplied_request_and_retained_capacity_cannot_displace_normal_delivery(self):
        args,_,_,_=self.original()
        r,s,c=args
        retained=F.retain_entry_request_originals(self.base/r['package_sha256']/'state',r,s)
        self.publish((r,retained,c))  # This invocation did not read the bound request from SQLite.
        self.assertEqual(self.rows(opt=True),self.rows())
        args,_,_,_=self.original(2)
        calls=[]
        original=self.service._usage
        def pressure(conn, added=0, *, ack=False):
            calls.append(added)
            if conn.execute('SELECT count(*) FROM research_feedback_events_v1').fetchone()[0] == 2:
                raise F.ContractError('feedback_capacity_reached')
            return original(conn,added,ack=ack)
        with patch.object(self.service,'_usage',side_effect=pressure):
            self.publish(args)
        self.assertEqual(len(calls),2)
        self.assertTrue(0 < calls[1] < calls[0])
        current=self.rows(after=1)
        self.assertEqual(current,self.rows(after=1,opt=True))
        self.assertEqual(current[0]['payload']['round_execution']['entry_request_evidence']['status'],'AVAILABLE')

    def test_signed_default_page_remains_durable_with_available_original_and_unchanged_ack(self):
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core/producer'))
        import consume_feedback as mini
        import supply_core as supply
        args,_,_,_=self.original()
        self.publish(args)
        mini_root=self.case.root/'mini'
        code,raw,_=self.get()
        self.assertEqual(code,200)
        self.assertEqual(mini.receive_transport_page(mini_root,raw,0)['next_cursor'],1)
        record,=supply.load(mini_root/'state/feedback_consumed.json')['receptions'].values()
        self.assertEqual(record['entry_input_observation']['status'],'AVAILABLE')
        self.assertEqual(mini._transport_read(mini_root,record['source_ref']),raw)
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return delivery.NOW
        with patch.object(mini,'datetime',Clock):
            ack=mini.transport_ack_request(mini_root,self.case.keys[delivery.NEW])
        mini.confirm_transport_ack(mini_root,canonical(self.service.ack(ack)))
        before=mini.transport_cursor(mini_root)
        self.assertEqual(before['remote_ack_cursor'],1)
        self.assertIn('flat_entry_account_v1',self.rows(opt=True)[0]['payload']['round_execution']['entry_request_evidence'])
        self.assertEqual(mini.transport_cursor(mini_root),before)

    def test_restore_before_first_publication_preserves_exact_default_get_and_original(self):
        from copy import deepcopy
        from executor.intake_v1 import Intake
        args,_,path,_=self.original()
        old_store=self.case.store
        restored=Intake(self.case.root/'restored-before-publish')
        with old_store.connect() as src, restored.connect() as replica:
            src.backup(replica)
        def original_bytes(store,ref):
            with store.connect() as c:
                raw,=c.execute('SELECT body FROM research_feedback_sources_v1 WHERE digest=?',(ref['sha256'],)).fetchone()
                self.assertEqual((sha256(raw),len(raw)),(ref['sha256'],ref['bytes']))
                return raw
        self.publish(deepcopy(args))
        code,default,_=self.get()
        self.assertEqual(code,200)
        row=json.loads(default)['events'][0]
        native=original_bytes(old_store,row['payload']['source_ref'])
        self.assertNotIn('flat_entry_accounts',json.loads(native))
        self.assertIn('flat_entry_account_v1',self.rows(opt=True)[0]['payload']['round_execution']['entry_request_evidence'])
        path.unlink()
        self.case.store=restored
        self.service=F.Feedback(restored,self.service.owners,clock=lambda:delivery.NOW,execution_after_cursor=0)
        self.app=FastAPI();attach_routes(self.app,self.service)
        self.publish(deepcopy(args))
        self.assertEqual(self.get()[1],default)
        self.assertEqual(self.get(headers=((b'accept',F.FLAT_ACCEPT),))[1],default)
        self.assertEqual(original_bytes(restored,row['payload']['source_ref']),native)

    def test_failed_optional_sql_write_commits_base_and_reopen_does_not_backfill(self):
        args,_,_,_=self.original()
        with self.case.store.connect() as c:
            c.execute("CREATE TRIGGER fail_flat BEFORE INSERT ON research_feedback_sources_v1 "
                      "WHEN substr(NEW.body,1,1)=X'5B' BEGIN SELECT RAISE(ABORT,'test-only'); END")
        self.publish(args)
        default=self.get()[1]
        self.assertEqual(self.get(headers=((b'accept',F.FLAT_ACCEPT),))[1],default)
        with self.case.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM research_feedback_sources_v1').fetchone()[0],1)
            self.assertIsNone(c.execute('SELECT name FROM sqlite_schema WHERE name=?',(F._FLAT_INDEX,)).fetchone())
            c.execute('DROP TRIGGER fail_flat')
            c.commit()
            c.execute('BEGIN IMMEDIATE')
            for _ in range(2):
                reopened=F.Feedback(self.case.store,self.service.owners,clock=lambda:delivery.NOW,execution_after_cursor=0)
                self.assertEqual(reopened.page(delivery.NEW,0,64,flat_account=True)['events'],json.loads(default)['events'])
        self.publish(args)
        self.assertEqual(self.get(headers=((b'accept',F.FLAT_ACCEPT),))[1],default)

    def test_sqlite_rolled_back_optional_transaction_preserves_original_event(self):
        args,_,_,_=self.original()
        with self.case.store.connect() as c:
            c.execute("CREATE TRIGGER abort_tx BEFORE INSERT ON research_feedback_sources_v1 "
                      "WHEN substr(NEW.body,1,1)=X'5B' BEGIN SELECT RAISE(ROLLBACK,'test-only'); END")
        self.publish(args)
        self.assertEqual(self.rows(),self.rows(opt=True))
        self.assertEqual(len(self.rows()),1)
        self.assertEqual(self.rows()[0]['payload']['round_execution']['entry_request_evidence']['status'],'AVAILABLE')

    def test_optional_preflight_and_receipt_encoding_failures_keep_original(self):
        for i, fault in enumerate((ImportError('optional reader missing'), None), 1):
            with self.subTest(error=fault):
                args, *_ = self.original(i)
                event_id = F.rounds(*args)[1][0]['event_id']
                with patch.object(F, '_flat_entry_accounts', side_effect=fault,
                                  return_value={event_id:{'request_sha256':'a'*64, 'invalid':object()}}):
                    self.publish(args)
                plain, = self.rows(after=i-1)
                rich, = self.rows(opt=True, after=i-1)
                self.assertEqual(plain, rich)
                self.assertEqual(plain['payload']['round_execution']['entry_request_evidence']['status'], 'AVAILABLE')

    def test_optional_commit_failure_retries_one_original_publication(self):
        from executor.intake_v1 import _ClosingConnection

        storage = self.case.store
        failures = []
        for i, visibility_unknown in enumerate((False, True), 1):
            with self.subTest(commit_completed_before_error=visibility_unknown):
                args, *_ = self.original(i)

                class CommitFault(_ClosingConnection):
                    def _fail_optional_commit(self):
                        if self.in_transaction and self.total_changes and self.execute(
                                f'SELECT 1 FROM research_feedback_sources_v1 WHERE {F._FLAT_WHERE}').fetchone():
                            failures.append(i)
                            if visibility_unknown:
                                super().commit()
                            raise sqlite3.OperationalError('injected optional commit failure')

                    def commit(self):
                        self._fail_optional_commit()
                        return super().commit()

                    def __exit__(self, exc, value, tb):
                        if exc is None:
                            try:
                                self._fail_optional_commit()
                            except sqlite3.Error:
                                self.rollback()
                                self.close()
                                raise
                        return super().__exit__(exc, value, tb)

                def connect(*, nonblocking=False):
                    db = sqlite3.connect(storage.db, timeout=0 if nonblocking else 5, factory=CommitFault)
                    db.execute('PRAGMA foreign_keys=ON')
                    return db

                with patch.object(storage, 'connect', side_effect=connect):
                    self.publish(args)
                plain, = self.rows(after=i-1)
                rich, = self.rows(opt=True, after=i-1)
                self.assertEqual(plain['sequence'], i)
                self.assertEqual(rich['sequence'], i)
                self.assertEqual('flat_entry_account_v1' in rich['payload']['round_execution']['entry_request_evidence'],
                                 visibility_unknown)
                expected = self.rows(opt=True)
                self.publish(args)
                self.assertEqual(self.rows(opt=True), expected)
        self.assertEqual(failures, [1, 2])

    def test_limited_database_pages_preserve_the_core_event_before_optional_receipt(self):
        from executor.intake_v1 import _ClosingConnection

        record = dict(mode='LIVE', run_id='run', producer_id=delivery.NEW, pairs=['ETH','SOL'])
        event = dict(run_id='run', event_id='round-1')
        witness = dict(request_sha256='a'*64, source_sha256='b'*64, source_bytes=500,
                       observed_at='2026-11-23T00:00:00Z', signal_at='2026-11-23T00:00:00Z',
                       reconciled=True, open_positions=0, open_orders=0)
        payloads = []
        for include_witness in (False, True):
            with self.subTest(include_witness=include_witness):
                uri = f'file:flat-test-{id(self)}-{include_witness}?mode=memory&cache=shared'
                with closing(sqlite3.connect(uri, uri=True)) as seed:
                    seed.execute('PRAGMA page_size=1024')
                    seed.execute('CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT)')
                    seed.execute('INSERT INTO producers VALUES(?,?)',(delivery.NEW,'test-key'))
                    seed.commit()

                    def connect(*, nonblocking=False):
                        db = sqlite3.connect(uri, uri=True, factory=_ClosingConnection)
                        db.execute('PRAGMA max_page_count=20')
                        return db

                    store = SimpleNamespace(connect=connect,research_result_capacity=None)
                    service = F.Feedback(store,{delivery.NEW:[delivery.NEW]},execution_after_cursor=0)
                    with patch.object(F,'rounds',return_value=(b'{}',[event])), patch.object(
                        F,'source_snapshot',return_value={'synthetic_document':'x'*5000}), patch.object(
                        F,'_flat_entry_accounts',return_value={'round-1':witness}) as optional:
                        result = service.publish(record,{}, {},live_sources='test' if include_witness else None)
                    self.assertEqual(result['persisted'],1)
                    self.assertEqual(optional.call_count,int(include_witness))
                    row, = seed.execute('SELECT seq,payload FROM research_feedback_events_v1')
                    self.assertEqual(row[0],1)
                    self.assertEqual(seed.execute('SELECT count(*) FROM research_feedback_sources_v1').fetchone()[0],1)
                    payloads.append(row)
        self.assertEqual(*payloads)

    def test_sqlite_read_error_during_optional_budget_preserves_original_event(self):
        args,_,_,_ = self.original()
        usage = self.service._usage
        def check(db, added, **kwargs):
            if db.execute('SELECT count(*) FROM research_feedback_events_v1').fetchone()[0]:
                raise sqlite3.OperationalError('optional budget read failed')
            return usage(db, added, **kwargs)
        with patch.object(self.service,'_usage',side_effect=check):
            self.publish(args)
        normal = self.rows()
        self.assertEqual(len(normal),1)
        self.assertEqual(self.rows(opt=True),normal)

    def test_sqlite_cannot_inspect_optional_index_still_serves_the_original_page(self):
        args,_,_,_ = self.original()
        self.publish(args)
        default = self.get()[1]
        self.assertNotEqual(self.get(headers=((b'accept',F.FLAT_ACCEPT),))[1],default)
        connect = self.service.connect
        def without_schema_read():
            db = connect()
            def forbid(action, table, *_):
                if action==sqlite3.SQLITE_READ and table in ('sqlite_master','sqlite_schema'):
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            db.set_authorizer(forbid)
            return db
        with patch.object(self.service,'connect',side_effect=without_schema_read):
            code, original, _ = self.get(headers=((b'accept',F.FLAT_ACCEPT),))
        self.assertEqual((code,original),(200,default))

    def test_unrecognized_stored_witness_cannot_export_additional_private_fields(self):
        from copy import deepcopy
        args,_,_,_=self.original()
        self.publish(args)
        payload=self.rows()[0]['payload']
        with self.case.store.connect() as c:
            row=c.execute(f'SELECT digest,body FROM research_feedback_sources_v1 WHERE {F._FLAT_WHERE}').fetchone()
            doc=json.loads(row[1])
        digest=row[0]
        for changes in ({'permissions':{'sentinel':True}},{'open_positions':False},{'source_bytes':'private'}):
            changed=deepcopy(doc)
            changed[2].update(changes)
            raw=F.native_bytes(changed)
            with self.case.store.connect() as c:
                c.execute('UPDATE research_feedback_sources_v1 SET body=?,digest=? WHERE digest=?',(raw,sha256(raw),digest))
                digest=sha256(raw)
            execution=self.rows(opt=True)[0]['payload']['round_execution']
            self.assertNotIn('flat_entry_account_v1',execution['entry_request_evidence'])
            self.assertEqual(execution['entry_request_evidence']['status'],'AVAILABLE')
