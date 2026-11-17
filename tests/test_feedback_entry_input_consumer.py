"""Synthetic original JSON and the existing inert signed transport; no live input."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT),str(ROOT/'core/producer'),str(ROOT/'producer')]
import consume_feedback as F
import supply_core as S
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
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


class EntryInput(unittest.TestCase):
    def setUp(self):
        self.payload=events(1)[0]['payload']
        self.payload['round_execution'].pop('entry_request_evidence',None)  # Explicit legacy input.

    def unknown(self, payload=None, reason=None):
        result=F._entry_request_evidence(self.payload if payload is None else payload)
        self.assertEqual(result['status'],'UNKNOWN')
        self.assertEqual(result['requests'],[])
        self.assertIsInstance(result['reason'],str)
        self.assertTrue(result['reason'])
        if reason:self.assertEqual(result['reason'],reason)
        return result

    def test_legacy_missing_is_unknown_and_financial_projection_unchanged(self):
        before=S.canonical(self.payload)
        self.assertIs(F._round_execution(self.payload),self.payload['round_execution'])
        self.unknown(reason='NOT_PROVIDED')
        without=copy.deepcopy(self.payload);without.pop('round_execution')
        self.unknown(without,reason='NOT_PROVIDED')
        self.assertEqual(S.canonical(self.payload),before)

    def test_available_keeps_original_text_finite_float_null_and_optional_diagnostic(self):
        value=attach(self.payload)
        self.payload['round_execution']['diagnostic_entry_id']='qf-dp-'+'c'*24
        before=S.canonical(self.payload)
        self.assertIs(F._round_execution(self.payload),self.payload['round_execution'])
        result=F._entry_request_evidence(self.payload)
        self.assertEqual(result,value)
        self.assertIsNot(result,value)
        self.assertIsNot(result['requests'][0],value['requests'][0])
        self.assertEqual(result['requests'][0]['body'],value['requests'][0]['body'])
        self.assertEqual(S.canonical(self.payload),before)

    def test_partial_is_nonempty_strict_subset_and_available_requires_all(self):
        oid='dry_run_additional'
        self.payload['event']['entry_order_ids'].append(oid)
        self.payload['round_execution']['fills'].insert(1,dict(leg='ENTRY',order_id=oid,price='1',quantity='1'))
        value=attach(self.payload,status='PARTIAL',reason='ONE_ORIGINAL_MISSING')
        self.assertEqual(F._entry_request_evidence(self.payload),value)
        value['status']='AVAILABLE';self.unknown(reason='REQUEST_COVERAGE_INVALID')
        value['requests'].append(original(self.payload,oid))
        self.assertEqual(F._entry_request_evidence(self.payload)['status'],'AVAILABLE')
        value['status']='PARTIAL';self.unknown(reason='REQUEST_COVERAGE_INVALID')

    def test_unknown_explicit_and_invalid_status_reason_shape_fail_closed(self):
        value=attach(self.payload,[],status='UNKNOWN',reason='ORIGINAL_MISSING')
        self.assertEqual(F._entry_request_evidence(self.payload),value)
        for changes in [dict(status='READY'),dict(reason=None),dict(schema_version=True),dict(extra=1)]:
            with self.subTest(changes=changes):
                attach(self.payload,[],status='UNKNOWN').update(changes)
                self.unknown(reason='EVIDENCE_SCHEMA_INVALID')
        attach(self.payload,[],status='PARTIAL');self.unknown(reason='REQUEST_COVERAGE_INVALID')
        attach(self.payload,status='UNKNOWN');self.unknown(reason='REQUEST_COVERAGE_INVALID')

    def test_wrong_original_identity_and_hash_are_only_unknown(self):
        for changes in [dict(run_id='other'),dict(pair='SOL/USDT:USDT'),
                        dict(package_sha256='b'*64),dict(intent_id='other'),
                        dict(client_order_id='other'),dict(strategy_id='not a class'),dict(strategy_id='OtherStrategy')]:
            with self.subTest(changes=changes):
                attach(self.payload,[original(self.payload,**changes)])
                self.unknown(reason='REQUEST_IDENTITY_INVALID')
                F._round_execution(self.payload)
        request=original(self.payload);request['body_sha256']='0'*64
        attach(self.payload,[request]);self.unknown(reason='BODY_SHA256_INVALID')
        for key in ('pair','client_id','order_id'):
            request=original(self.payload);request[key]='other'
            attach(self.payload,[request]);self.unknown()

    def test_duplicate_json_keys_nonfinite_and_unparseable_body_are_unknown(self):
        for text in ['{"run_id":"one","run_id":"two"}',
                     '{"nested":{"a":1,"a":2}}','{"x":NaN}',
                     '{"x":Infinity}','{"x":1e999}','[1,2]','{']:
            with self.subTest(text=text):
                request=original(self.payload);request.update(body=text,
                    body_sha256=hashlib.sha256(text.encode()).hexdigest())
                attach(self.payload,[request]);self.unknown(reason='BODY_JSON_INVALID')

    def test_duplicate_foreign_orders_and_unknown_request_fields_are_unknown(self):
        request=original(self.payload)
        for requests in [[request,dict(request)],[dict(request,order_id='dry_run_foreign')],
                         [dict(request,derived_body={})]]:
            with self.subTest(requests=requests):
                attach(self.payload,requests);self.unknown()

    def test_existing_projection_byte_budget_is_not_increased(self):
        request=original(self.payload,note='x'*12000)
        attach(self.payload,[request]);before=S.canonical(self.payload)
        self.unknown(reason='PROJECTION_BYTE_BUDGET')
        self.assertEqual(S.canonical(self.payload),before)

    def test_unknown_outer_execution_fields_and_financial_errors_still_reject(self):
        attach(self.payload)
        self.payload['round_execution']['other']=1
        with self.assertRaisesRegex(ValueError,'execution_binding'):F._round_execution(self.payload)
        self.payload['round_execution'].pop('other')
        self.payload['round_execution']['fees']['open']['amount']='NaN'
        with self.assertRaisesRegex(ValueError,'execution_number'):F._round_execution(self.payload)

    def test_bad_optional_input_does_not_block_ACK_or_rewrite_prior_decision(self):
        # Existing Hub fixture is an in-process signed HTTP boundary, not network.
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);key=Ed25519PrivateKey.generate();rows=events(2)
            hub=Hub(key,rows[:1]);cycle(root,key,hub)
            before=copy.deepcopy(S.load(root/'state/feedback_consumed.json')['successor_followups'])
            attach(rows[1]['payload'],[original(rows[1]['payload'],run_id='wrong')])
            signed_bytes=S.canonical(rows[1]['payload']);hub.events=rows;cycle(root,key,hub)
            state=S.load(root/'state/feedback_consumed.json')
            for k,v in before.items():self.assertEqual(state['successor_followups'][k],v)
            self.assertEqual(hub.ack,rows[-1]['sequence'])
            self.assertEqual(S.canonical(rows[1]['payload']),signed_bytes)
            self.assertTrue(all(d['status']=='NO_CHANGE' for d in state['successor_followups'].values()))
            self.assertFalse(F.native_followup_requests(root))
            new=next(r for r in state['receptions'].values()if r['transport_sequence']==rows[-1]['sequence'])
            self.assertEqual(new['entry_input_observation']['status'],'UNKNOWN')
            self.assertEqual(new['entry_input_observation']['request_sha256'],[])


if __name__=='__main__':unittest.main()
