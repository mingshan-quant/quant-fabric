"""Original entry inputs ride the existing projection; no venue or order calls."""
import copy,json,sqlite3,tempfile,unittest,sys
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from executor.feedback_v1 import Feedback,native_bytes,retain_entry_request_originals
from executor.intake_v1 import Intake
from producer.contract_v1 import sha256
from tests.test_r55_feedback_delivery import native_execution,NOW,NEW


class EntryInputProjection(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Intake(Path(self.tmp.name).resolve()/'intake')
        with self.store.connect() as c:
            public=Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
            c.execute('INSERT INTO producers VALUES(?,?,?)',(NEW,public,'synthetic-only'))
        self.service=Feedback(self.store,{NEW:[NEW]},clock=lambda:NOW,execution_after_cursor=0)

    def fixture(self,*,second=False):
        record,snapshot,control=native_execution(owner=NEW)
        order=snapshot['orders'][0];client='qf-'+'a'*28
        body={'intent_id':client,'client_order_id':client,'run_id':record['run_id'],
            'package_sha256':record['package_sha256'],'pair':order['ft_pair'],
            'strategy_id':record['strategy_class'],'signal_at':'2026-10-31T22:00:00Z',
            'position_plan':{'equity':'653','signal_inputs':{'test':{'prediction':'0.01'}}}}
        raw=json.dumps(body,ensure_ascii=False,separators=(',',':'))
        item=dict(pair=body['pair'],order_id=order['order_id'],client_id=client,body=raw,body_sha256=sha256(raw.encode()))
        snapshot.update(entry_request_originals=[item],entry_request_evidence_status='AVAILABLE',entry_request_evidence_reason=None,entry_request_missing=[])
        if second:
            order['filled']=0.5;added=dict(order,order_id=order['order_id']+'2');snapshot['orders'].insert(1,added)
            snapshot['snapshot_sha256']=sha256(native_bytes({k:snapshot[k]for k in('trades','orders')}));control['snapshot_sha256']=snapshot['snapshot_sha256']
        return record,snapshot,control

    def project(self,record,snapshot,control):
        self.service.publish(record,snapshot,control)
        return self.service.page(NEW,0,64)['events'][0]['payload']['round_execution']

    def test_same_round_original_text_hash_and_fees_preserved(self):
        record,snapshot,control=self.fixture();original=copy.deepcopy(snapshot)
        snapshot['entry_request_originals'].append(dict(snapshot['entry_request_originals'][0],pair='SOL/USDT:USDT',order_id='unrelated'))
        x=self.project(record,snapshot,control);e=x['entry_request_evidence']
        self.assertEqual((e['status'],e['reason']),('AVAILABLE','COMPLETE'))
        self.assertEqual(e['requests'],original['entry_request_originals'])
        self.assertEqual(x['net_profit'],'-0.23');self.assertEqual(x['fees']['open']['amount'],'0.01')
        self.assertEqual(snapshot['entry_request_originals'][0],original['entry_request_originals'][0])

    def test_sqlite_sidecar_is_bound_and_shed_before_the_original(self):
        state=Path(self.tmp.name).resolve()
        record,snapshot,control=self.fixture()
        original,=snapshot.pop('entry_request_originals')
        body=json.loads(original['body'])
        snapshot['events']=[dict(kind='ENTRY',pair=body['pair'],order_id=original['order_id'],signal_at=body['signal_at'])]
        extra=dict(body_sha256=original['body_sha256'],observation='{"snapshot":"same-slot"}')
        with closing(sqlite3.connect(state/'entry_attempts.sqlite3')) as connection, connection:
            connection.executescript('CREATE TABLE order_bindings(pair,order_id,signal_at,kind);'
                'CREATE TABLE account_native_requests(client_id,body,phase,order_id);'
                'CREATE TABLE account_native_peer_inputs(client_id,body_sha256,observation);')
            connection.execute('INSERT INTO order_bindings VALUES(?,?,?,?)',
                (body['pair'],original['order_id'],body['signal_at'],'ENTRY'))
            connection.execute('INSERT INTO account_native_requests VALUES(?,?,?,?)',
                (original['client_id'],original['body'],'ORDER_RETURNED',original['order_id']))
            connection.execute('INSERT INTO account_native_peer_inputs VALUES(?,?,?)',
                (original['client_id'],extra['body_sha256'],extra['observation']))
        retained=retain_entry_request_originals(state,record,snapshot)
        self.assertEqual(retained['entry_request_originals'],[original])
        self.assertEqual(retained['nr_peer_inputs'],[extra])
        with patch('executor.feedback_v1._peer_inputs', side_effect=ValueError('invalid optional observation')):
            without_peer=retain_entry_request_originals(state,record,snapshot)
        self.assertEqual(without_peer['entry_request_originals'],[original])
        self.assertEqual(without_peer['entry_request_evidence_status'],'AVAILABLE')
        self.assertNotIn('nr_peer_inputs',without_peer)
        response=self.project(record,retained,control)
        evidence=response['entry_request_evidence']
        self.assertEqual(evidence['nr_peer_inputs'],[extra])
        self.assertEqual(evidence['requests'],[original])
        self.setUp()
        retained['nr_peer_inputs']=[dict(extra,observation='x'*12000)]
        at_limit=self.project(record,retained,control)
        self.assertEqual(at_limit['net_profit'],response['net_profit'])
        self.assertNotIn('nr_peer_inputs',at_limit['entry_request_evidence'])
        self.assertEqual(at_limit['entry_request_evidence']['requests'],[original])

    def test_capacity_pressure_keeps_original_event_and_reuses_its_digest(self):
        record,snapshot,control=self.fixture()
        before=self.service.publish(record,snapshot,control)
        with self.store.connect() as connection:
            size=connection.execute('SELECT SUM(length(body)) FROM research_feedback_sources_v1').fetchone()[0]
            size+=connection.execute('SELECT SUM(length(payload)) FROM research_feedback_events_v1').fetchone()[0]
        self.setUp()
        with self.store.connect() as connection:
            connection.execute("INSERT INTO research_feedback_sources_v1 VALUES ('reserved',zeroblob(?),'2026-10-31T00:00:00Z')",
                               (12_000_000-size-64,))
        original,=snapshot['entry_request_originals']
        snapshot['nr_peer_inputs']=[dict(body_sha256=original['body_sha256'],observation='{"size":"'+('x'*1000)+'"}')]
        with self.assertLogs('executor.feedback_v1',level='WARNING'):
            adopted=self.service.publish(record,snapshot,control)
        self.assertEqual(adopted,before)
        response=self.service.page(NEW,0,64)['events'][0]['payload']['round_execution']
        self.assertEqual(response['entry_request_evidence']['requests'],[original])
        self.assertNotIn('nr_peer_inputs',response['entry_request_evidence'])
        self.assertEqual(response['net_profit'],'-0.23')
        self.assertEqual(self.service.publish(record,snapshot,control),
                         dict(persisted=0,duplicates=1,source_sha256=before['source_sha256']))

    def test_legacy_original_no_new_field(self):
        x=self.project(*native_execution(owner=NEW));self.assertNotIn('entry_request_evidence',x)

    def test_eighty_percent_warning_tracks_event_and_ack_reserves_separately(self):
        for added,ack in((9_600_000,False),(3_200_000,True)):
            with self.subTest(ack=ack),self.store.connect()as c:
                with self.assertLogs('executor.feedback_v1',level='WARNING')as logs:
                    self.service._usage(c,added,ack=ack)
                self.assertTrue(any('research_feedback_capacity_pressure'in row for row in logs.output))

    def test_round_partial_does_not_reuse_global_available(self):
        x=self.project(*self.fixture(second=True));e=x['entry_request_evidence']
        self.assertEqual(e['status'],'PARTIAL');self.assertEqual(len(e['requests']),1)

    def test_bad_optional_original_is_unknown_not_fee_or_ack_failure(self):
        record,snapshot,control=self.fixture();snapshot['entry_request_originals'][0]['body_sha256']='0'*64
        x=self.project(record,snapshot,control);self.assertEqual(x['entry_request_evidence']['status'],'UNKNOWN')
        self.assertEqual(x['net_profit'],'-0.23')
        page=self.service.page(NEW,0,64)
        self.assertEqual(page['next_cursor'],1);self.assertEqual(page['events'][0]['payload']['round_execution'],x)

    def test_unserializable_optional_originals_preserve_original_trade_and_costs(self):
        for bad in(float('nan'),object(),'\ud800'):
            with self.subTest(kind=type(bad).__name__):
                self.setUp();record,snapshot,control=self.fixture()
                snapshot['entry_request_originals']=[bad]
                x=self.project(record,snapshot,control)
                self.assertNotIn('entry_request_evidence',x)
                self.assertEqual(x['net_profit'],'-0.23')
                self.assertEqual(x['fees']['open']['amount'],'0.01')

    def test_projection_budget_drops_only_optional_not_original_or_paid_fields(self):
        record,snapshot,control=self.fixture();item=snapshot['entry_request_originals'][0]
        body=json.loads(item['body']);body['padding']='x'*14500;item['body']=json.dumps(body,separators=(',',':'));item['body_sha256']=sha256(item['body'].encode())
        self.assertLess(len(item['body'].encode()),16384);before=copy.deepcopy(snapshot)
        x=self.project(record,snapshot,control)
        self.assertLessEqual(len(native_bytes(x)),12000);self.assertEqual(x['entry_request_evidence']['status'],'UNKNOWN')
        self.assertEqual(x['entry_request_evidence']['reason'],'PROJECTION_BYTE_BUDGET');self.assertEqual(x['entry_request_evidence']['requests'],[])
        self.assertEqual(snapshot,before);self.assertEqual(x['funding_fees'],'-0.005')

    def test_corrupt_one_entry_preserves_other_as_partial(self):
        record,snapshot,control=self.fixture(second=True);bad=dict(snapshot['entry_request_originals'][0])
        bad['order_id']=snapshot['orders'][1]['order_id'];bad['body_sha256']='0'*64;snapshot['entry_request_originals'].append(bad)
        x=self.project(record,snapshot,control);e=x['entry_request_evidence'];self.assertEqual(e['status'],'PARTIAL');self.assertEqual(len(e['requests']),1)

    def test_unhashable_optional_order_id_does_not_discard_good_original(self):
        record,snapshot,control=self.fixture();good=copy.deepcopy(snapshot['entry_request_originals'][0])
        snapshot['entry_request_originals'].append(dict(good,order_id=['bad']))
        x=self.project(record,snapshot,control)
        self.assertEqual(x['entry_request_evidence']['status'],'AVAILABLE')
        self.assertEqual(x['entry_request_evidence']['requests'],[good])
        self.assertEqual(x['net_profit'],'-0.23')

    def test_marker_too_large_omits_only_optional_field_at_real_projection_bound(self):
        # Many valid partial fills bring the unchanged base near its real 12KB
        # boundary. No patched byte limit or arbitrary new financial field.
        record,snapshot,control=self.fixture();template=copy.deepcopy(snapshot['orders'][1])
        chosen=None
        for count in range(50,100):
            orders=[copy.deepcopy(snapshot['orders'][0])]+[
                dict(template,order_id='dry_run_exit_'+str(i)+'x'*50,filled=1/count)for i in range(count)]
            snapshot['orders']=orders
            snapshot['snapshot_sha256']=sha256(native_bytes({k:snapshot[k]for k in('trades','orders')}))
            control['snapshot_sha256']=snapshot['snapshot_sha256']
            from executor.feedback_v1 import rounds,round_execution
            _,events=rounds(record,snapshot,control);source=native_bytes(dict(record=record,snapshot=snapshot,control=control))
            payload=dict(event=events[0],source_ref=dict(bytes=len(source),sha256=sha256(source)),
                original_record_sha256=sha256(native_bytes(record)),control_sha256=sha256(native_bytes(control)))
            try:base=round_execution(payload,source)
            except ValueError:continue
            if 'entry_request_evidence'not in base:
                chosen=(payload,source,base);break
        self.assertIsNotNone(chosen)
        payload,source,base=chosen
        self.assertNotIn('entry_request_evidence',base)
        self.assertGreater(len(native_bytes(base)),11800)
        self.assertLessEqual(len(native_bytes(base)),12000)
        # Removing optional originals must yield exactly this same base.
        document=json.loads(source);document['snapshot'].pop('entry_request_originals')
        original=native_bytes(document);payload['source_ref']=dict(bytes=len(original),sha256=sha256(original))
        expected=round_execution(payload,original);base['source_sha256']=expected['source_sha256']
        self.assertEqual(base,expected)

    def test_duplicate_json_and_wrong_run_rejected_only_as_optional_evidence(self):
        for case in('duplicate','wrong_run'):
            with self.subTest(case=case):
                self.setUp();record,snapshot,control=self.fixture();item=snapshot['entry_request_originals'][0]
                item['body']='{"run_id":"wrong",'+item['body'][1:] if case=='duplicate'else item['body'].replace(record['run_id'],'dry-'+'2'*32)
                item['body_sha256']=sha256(item['body'].encode())
                x=self.project(record,snapshot,control);self.assertEqual(x['entry_request_evidence']['status'],'UNKNOWN')
                self.assertEqual(x['net_profit'],'-0.23')

    def test_duplicate_order_identity_is_unknown_in_either_row_order(self):
        for bad_first in(False,True):
            with self.subTest(bad_first=bad_first):
                self.setUp();record,snapshot,control=self.fixture();good=snapshot['entry_request_originals'][0]
                bad=dict(good,body_sha256='0'*64)
                snapshot['entry_request_originals']=[bad,good]if bad_first else[good,bad]
                x=self.project(record,snapshot,control)
                self.assertEqual(x['entry_request_evidence']['status'],'UNKNOWN')
                self.assertEqual(x['net_profit'],'-0.23')

    def test_nonwire_optional_text_does_not_block_original_fee_projection(self):
        record,snapshot,control=self.fixture();item=snapshot['entry_request_originals'][0]
        body=json.loads(item['body']);body['note']='\ufdd0';item['body']=json.dumps(body,ensure_ascii=False)
        item['body_sha256']=sha256(item['body'].encode())
        x=self.project(record,snapshot,control)
        self.assertEqual(x['entry_request_evidence']['status'],'UNKNOWN');self.assertEqual(x['net_profit'],'-0.23')

    def test_actual_root_page_is_persisted_by_original_mini_consumer_before_ack(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core/producer'))
        import consume_feedback as F
        import supply_core as S
        record,snapshot,control=self.fixture();self.service.publish(record,snapshot,control)
        page=self.service.page(NEW,0,64);raw=native_bytes(page);before=copy.deepcopy(page)
        root=Path(self.tmp.name).resolve();result=F.receive_transport_page(root,raw,0)
        self.assertEqual(result['next_cursor'],1)
        state=S.load(root/'state/feedback_consumed.json');stored=next(iter(state['receptions'].values()))
        self.assertEqual(stored['payload'],page['events'][0]['payload'])
        self.assertEqual(stored['entry_input_observation'],dict(status='AVAILABLE',reason='COMPLETE',
            request_sha256=[snapshot['entry_request_originals'][0]['body_sha256']]))
        self.assertEqual(F.transport_cursor(root)['pending_ack']['through_cursor'],1)
        self.assertTrue(all(d['status']=='NO_CHANGE'for d in state['successor_followups'].values()))
        self.assertFalse(F.native_followup_requests(root));self.assertEqual(page,before)

if __name__=='__main__':unittest.main()
