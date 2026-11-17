"""Mixed projection replay at the existing inert signed Hub boundary.

The two compatibility tests intentionally expose the current failure; they are
not expectedFailure and do not assert that identity_conflict is a safe recovery.
No production input, network, engine or source implementation is changed.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import traceback
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT),str(ROOT/'core/producer'),str(ROOT/'producer')]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import consume_feedback as F
import supply_core as S
from test_r55_frozen_feedback_decision import events,cycle
from test_r55_feedback_native_mini import Hub


def original(payload, order=None, **changes):
    event=payload['event'];client='qf-synthetic-original'
    body=dict(pair=event['pair'],run_id=event['run_id'],package_sha256=event['package_sha256'],
        intent_id=client,client_order_id=client,strategy_id=event['strategy_class'],
        position_plan={'prediction':0.125,'unused':None})
    body.update(changes)
    # Preserve whitespace: this is original UTF8 text, not reserialization.
    raw=json.dumps(body,indent=1)
    return dict(pair=event['pair'],order_id=order or event['entry_order_ids'][0],
        client_id=client,body=raw,body_sha256=hashlib.sha256(raw.encode()).hexdigest())

def attach(payload, requests=None, status='AVAILABLE', reason='COMPLETE'):
    value=dict(schema_version=1,kind='NATIVE_ENTRY_REQUEST_ORIGINALS_V1',status=status,
        reason=reason,requests=[original(payload)] if requests is None else requests)
    payload['round_execution']['entry_request_evidence']=value
    return value


class MixedVersion(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.key=Ed25519PrivateKey.generate()

    def event(self, with_evidence):
        row=events(1)[0]
        row['payload']['round_execution'].pop('entry_request_evidence',None)
        if with_evidence:attach(row['payload'])
        return row

    def initialized(self, with_evidence):
        row=self.event(with_evidence);hub=Hub(self.key,[row])
        self.assertEqual(cycle(self.root,self.key,hub)['state'],'SIGNED_CURSOR_SYNCHRONIZED')
        cursor=F.transport_cursor(self.root);seq=row['sequence']
        self.assertIsNone(cursor['pending_ack'])
        self.assertEqual([cursor[k]for k in('fetch_cursor','handled_cursor','remote_ack_cursor')],[seq]*3)
        state=S.load(self.root/'state/feedback_consumed.json')
        saved={name:copy.deepcopy(state[name])for name in('receptions','successor_followups','result_events')}
        files={p:p.read_bytes()for p in(self.root/'state/feedback_transport_v1').iterdir()}
        return row,hub,cursor,saved,files

    def originals_preserved(self, saved, files):
        state=S.load(self.root/'state/feedback_consumed.json')
        for name,value in saved.items():self.assertEqual(state[name],value)
        for p,raw in files.items():self.assertEqual(p.read_bytes(),raw)

    def restore_hub(self, hub, row):
        # Synthetic backup rollback of only server ACK/cache; no local edit.
        hub.ack=0;hub.cache={};hub.events=[row]

    def compatibility(self, before_evidence, after_evidence):
        row,hub,before,saved,files=self.initialized(before_evidence)
        changed=copy.deepcopy(row)
        changed['payload']['round_execution'].pop('entry_request_evidence',None)
        if after_evidence:attach(changed['payload'])
        left=copy.deepcopy(row['payload']);right=copy.deepcopy(changed['payload'])
        left['round_execution'].pop('entry_request_evidence',None)
        right['round_execution'].pop('entry_request_evidence',None)
        self.assertEqual(left,right)  # All source/fee/financial fields unchanged.
        self.restore_hub(hub,changed);sent=len(hub.ack_raw)
        try:
            result=cycle(self.root,self.key,hub)  # Includes real transport_rewind_ack.
        except Exception as error:
            self.originals_preserved(saved,files)
            after=F.transport_cursor(self.root)
            self.assertEqual(len(hub.ack_raw),sent)
            self.assertEqual(hub.ack,0)
            print(json.dumps({'case':[before_evidence,after_evidence],
                'initial_cursors':{k:before[k]for k in('fetch_cursor','handled_cursor','remote_ack_cursor','pending_ack')},
                'after_cursors':{k:after[k]for k in('fetch_cursor','handled_cursor','remote_ack_cursor','pending_ack')},
                'error':str(error),'frames':[(Path(f.filename).name,f.name,f.lineno)
                    for f in traceback.extract_tb(error.__traceback__)],
                'originals_preserved':True,'new_ACKs':0},sort_keys=True),flush=True)
            raise  # Preserve actual RED, not an expectedFailure or a green workaround.
        self.assertEqual(result['state'],'SIGNED_CURSOR_SYNCHRONIZED')
        self.assertEqual(hub.ack,row['sequence'])
        self.originals_preserved(saved,files)

    def test_ACKed_new_projection_then_restored_old_projection_can_replay(self):
        self.compatibility(True,False)

    def test_ACKed_old_projection_then_restored_new_projection_can_replay(self):
        self.compatibility(False,True)

    def test_unchanged_legacy_projection_replays_after_backup_ACK_rollback(self):
        self.compatibility(False,False)

    def test_unchanged_new_projection_replays_after_backup_ACK_rollback(self):
        self.compatibility(True,True)

    def test_pending_ACK_forbids_rewind_or_new_page_and_keeps_signed_request(self):
        row=self.event(True);hub=Hub(self.key,[row])
        import refresh_hub_status as IO
        def get():return IO.native_signed_get('/api/research/feedback/0/64',
            signer=self.key,opener_factory=lambda:hub)
        F.receive_transport_page(self.root,get(),0)
        signed=F.transport_ack_request(self.root,self.key)
        before=S.canonical(S.load(self.root/'state/feedback_consumed.json'))
        with self.assertRaisesRegex(ValueError,'feedback_ack_pending_before_rewind'):
            F.transport_rewind_ack(self.root,0)
        hub.events[0]['payload']['round_execution'].pop('entry_request_evidence')
        with self.assertRaisesRegex(ValueError,'feedback_ack_pending$'):
            F.receive_transport_page(self.root,get(),0)
        self.assertEqual(F.transport_ack_request(self.root,self.key),signed)
        self.assertEqual(S.canonical(S.load(self.root/'state/feedback_consumed.json')),before)
        self.assertEqual(hub.ack_raw,[])

    def changed_financial_or_source(self, field):
        row,hub,_,saved,files=self.initialized(True);changed=copy.deepcopy(row)
        payload=changed['payload']
        if field=='fee':payload['round_execution']['fees']['open']['amount']='0.99'
        else:
            payload['source_ref']['sha256']='f'*64
            payload['round_execution']['source_sha256']='f'*64
        self.restore_hub(hub,changed);sent=len(hub.ack_raw)
        with self.assertRaisesRegex(ValueError,'feedback_transport_identity_conflict'):
            cycle(self.root,self.key,hub)
        self.originals_preserved(saved,files)
        self.assertEqual(len(hub.ack_raw),sent)
        self.assertEqual(hub.ack,0)

    def test_changed_paid_fee_must_still_reject_after_rewind(self):
        self.changed_financial_or_source('fee')

    def test_changed_original_source_hash_must_still_reject_after_rewind(self):
        self.changed_financial_or_source('source')

    def test_present_optional_content_change_is_not_a_legacy_presence_change(self):
        row,hub,_,saved,files=self.initialized(True);changed=copy.deepcopy(row)
        changed['payload']['round_execution']['entry_request_evidence']['reason']='DIFFERENT'
        self.restore_hub(hub,changed)
        with self.assertRaisesRegex(ValueError,'feedback_transport_identity_conflict'):
            cycle(self.root,self.key,hub)
        self.originals_preserved(saved,files)

    def test_replayed_variant_can_renew_typed_expiry_but_financial_page_stays_exact(self):
        import contract_v1 as C
        row,hub,_,saved,files=self.initialized(True);changed=copy.deepcopy(row)
        changed['payload']['round_execution'].pop('entry_request_evidence');self.restore_hub(hub,changed)
        F.transport_rewind_ack(self.root,0)
        page=dict(schema_version=1,producer_id='research-01',after_cursor=0,
            next_cursor=row['sequence'],events=[changed],has_more=False,ack_cursor=0,
            ack_allowed=True,deletion_enabled=False,unacknowledged_retention_days_at_least=7)
        raw=C.canonical_bytes(page);F.receive_transport_page(self.root,raw,0)
        old=F.transport_ack_request(self.root,self.key)
        expiry=C.canonical_bytes({'detail':'feedback_ack_time_window'})
        renewed=F.renew_expired_transport_ack(self.root,raw,expiry,self.key)
        self.assertIsInstance(renewed,bytes);self.assertNotEqual(old,renewed)
        compatible=copy.deepcopy(page);compatible['events']=[row]
        again=F.renew_expired_transport_ack(self.root,C.canonical_bytes(compatible),expiry,self.key)
        self.assertEqual({k:v for k,v in json.loads(again).items()if k not in('signature','sent_at','nonce')},
            {k:v for k,v in json.loads(old).items()if k not in('signature','sent_at','nonce')})
        incompatible=copy.deepcopy(compatible)
        incompatible['events'][0]['payload']['round_execution']['fees']['open']['amount']='0.99'
        with self.assertRaisesRegex(ValueError,'feedback_ack_refresh_prefix_or_payload_changed'):
            F.renew_expired_transport_ack(self.root,C.canonical_bytes(incompatible),expiry,self.key)
        self.originals_preserved(saved,files)

    def test_pending_ack_expiry_both_presence_directions_preserves_original_decision(self):
        import contract_v1 as C
        for before,after in((True,False),(False,True)):
            with self.subTest(before=before,after=after):
                self.setUp();row=self.event(before)
                page=dict(schema_version=1,producer_id='research-01',after_cursor=0,
                    next_cursor=row['sequence'],events=[row],has_more=False,ack_cursor=0,
                    ack_allowed=True,deletion_enabled=False,unacknowledged_retention_days_at_least=7)
                raw=C.canonical_bytes(page);F.receive_transport_page(self.root,raw,0)
                old=F.transport_ack_request(self.root,self.key)
                state=S.load(self.root/'state/feedback_consumed.json')
                saved={name:copy.deepcopy(state[name])for name in('receptions','successor_followups','result_events')}
                files={p:p.read_bytes()for p in(self.root/'state/feedback_transport_v1').iterdir()}
                fresh=copy.deepcopy(page);payload=fresh['events'][0]['payload']
                payload['round_execution'].pop('entry_request_evidence',None)
                if after:attach(payload)
                expiry=C.canonical_bytes({'detail':'feedback_ack_time_window'})
                new=F.renew_expired_transport_ack(self.root,C.canonical_bytes(fresh),expiry,self.key)
                unchanged=lambda b:{k:v for k,v in json.loads(b).items()if k not in('signature','sent_at','nonce')}
                self.assertEqual(unchanged(new),unchanged(old));self.originals_preserved(saved,files)
                for field in('fee','source'):
                    bad=copy.deepcopy(fresh)
                    if field=='fee':bad['events'][0]['payload']['round_execution']['fees']['open']['amount']='0.99'
                    else:
                        bad['events'][0]['payload']['source_ref']['sha256']='f'*64
                        bad['events'][0]['payload']['round_execution']['source_sha256']='f'*64
                    with self.assertRaisesRegex(ValueError,'feedback_ack_refresh_prefix_or_payload_changed'):
                        F.renew_expired_transport_ack(self.root,C.canonical_bytes(bad),expiry,self.key)


if __name__=='__main__':unittest.main()
