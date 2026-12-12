"""Real signing and original private Intake, no production or Windows writes."""
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_windows_supply_core as fixture
from test_windows_supply_core import put
import pack_new as P
import supply_core as S
import result_delivery as D
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from executor.intake_v1 import Intake
from producer.contract_v1 import canonical, sign, verify


class Delivery(unittest.TestCase):
    setUp = fixture.CoreTests.setUp
    tearDown = fixture.CoreTests.tearDown
    make_result = fixture.CoreTests.make_result

    def ready(self, enabled=True):
        self.job, self.result = self.make_result()
        self.result['completed_at'] = '2026-10-23T00:01:00Z'
        put(self.root/'items'/self.job['item']/'result.json', self.result)
        self.key = Ed25519PrivateKey.generate()
        # Exercise recovery of a genuine fixed pre-gate contract in this
        # synthetic tree. A legacy UNKNOWN package must keep its bytes; these
        # lightweight fixtures must not invent Native attempt/analysis evidence.
        import importlib,importlib.util
        import r53_fixed_science_fixture as fixed
        with fixed.scientific_import_scope():
            path=fixed.root()/'core/producer/contract_v1.py'
            spec=importlib.util.spec_from_file_location('fixed_legacy_result_contract',path)
            contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(contract)
            sys.modules['contract_v1']=contract
            old_pack=importlib.import_module('pack_new')
            old=old_pack.package(self.root,self.job['item'],self.job['param_id'],self.key)
        with zipfile.ZipFile(old['zip']) as z:
            manifest = json.loads(z.read('manifest.json'))
        self.hub = Intake((self.root/'private-hub').resolve())
        public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.hub.register('test-producer', public, manifest, trusted_receipt_sha256='0'*64, receiver='Main')
        put(self.root/'freeze/result_delivery.json', dict(schema_version=1, enabled=enabled,
            path='/api/research/result', compatible_reader_commit='a'*40,
            authority_ref='synthetic-only', full_package_candidates={}))
        return old

    def queue(self):
        return D.queue(self.root, self.job['item'], self.job['param_id'], self.result, 'TEST')

    def opener(self, captured, *, wrong=False, mutation=None, duplicate_key=False):
        hub = self.hub
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self,*a): pass
            def read(self,n): return self.raw[:n]
        class Open:
            def open(self, req, timeout):
                captured.append(req.data)
                doc = hub.research_result(req.data)
                if wrong: doc['candidate_sha256'] = '0'*64
                if mutation: doc.update(mutation)
                r = Response(); r.raw = canonical(doc)
                if duplicate_key: r.raw = b'{"status":"REJECTED",'+r.raw[1:]
                return r
        return Open

    def test_real_signed_receipt_and_fresh_replay_are_one_identity(self):
        self.ready(); row = self.queue(); sent=[]
        a = D.upload_once(self.root, opener=self.opener(sent), signer=self.key)
        self.assertEqual(a['state'], 'VERIFIED')
        path = next((self.root/'outbox').glob('*.result-queued'))
        old = S.load(path); receipt = old['receipt']['receipt_id']
        old.update(status='RETRY',next_attempt_epoch=0); S.atomic(path,old)
        D.upload_once(self.root, opener=self.opener(sent), signer=self.key)
        self.assertNotEqual(sent[0],sent[1])
        self.assertEqual(S.load(path)['receipt']['receipt_id'],receipt)
        self.assertTrue(S.load(path)['receipt']['duplicate'])
        with self.hub.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM research_results_v1').fetchone()[0],1)
        self.assertEqual(row['result']['original_decision'],'TEST')

    def test_cross_producer_original_receipt_requires_explicit_local_finite_scope(self):
        package = self.ready(); self.queue(); sent=[]
        self.assertEqual(D.upload_once(self.root, opener=self.opener(sent), signer=self.key)['state'], 'VERIFIED')
        path=next((self.root/'outbox').glob('*.result-queued')); old=S.load(path)
        original_receipt=old['receipt']
        new_key=Ed25519PrivateKey.generate()
        with zipfile.ZipFile(package['zip']) as z:
            proof=json.loads(z.read('manifest.json'))
        proof['producer_id']='synthetic-next'
        public=new_key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        self.hub.register('synthetic-next',public,sign(proof,new_key),
                          trusted_receipt_sha256='1'*64,receiver='Main')
        new={k:v for k,v in old.items() if k not in ('receipt','receipt_ref','receipt_sha256','received_at')}
        new.update(producer_id='synthetic-next',status='RETRY',next_attempt_epoch=0)
        S.atomic(path,new)
        # The server's origin field cannot grant itself local read/receipt scope.
        # Client-only origin-response fixture. The server semantic dedup change
        # is a separate C3 adoption; no new server source is imported here.
        reply=dict(original_receipt,duplicate=True,origin_producer_id='test-producer')
        class OriginResponse:
            status=200
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return canonical(reply)[:n]
        class OriginOpener:
            def open(self,req,timeout):
                sent.append(req.data);verify(json.loads(req.data),public)
                return OriginResponse()
        origin_opener=OriginOpener
        D.upload_once(self.root,opener=origin_opener,signer=new_key)
        refused=S.load(path)
        self.assertNotEqual(refused['status'],'VERIFIED')
        self.assertEqual(refused['last_error_detail']['reason'],'receipt_identity')
        policy=S.load(self.root/'freeze/result_delivery.json')
        policy['allowed_receipt_producers']=['test-producer']
        S.atomic(self.root/'freeze/result_delivery.json',policy)
        refused.update(next_attempt_epoch=0);S.atomic(path,refused)
        self.assertEqual(D.upload_once(self.root,opener=origin_opener,signer=new_key)['state'],'VERIFIED')
        accepted=S.load(path)['receipt']
        self.assertTrue(accepted['duplicate'])
        self.assertEqual(accepted['origin_producer_id'],'test-producer')
        self.assertEqual(accepted['receipt_id'],original_receipt['receipt_id'])
        self.assertEqual(accepted['first_received_at'],original_receipt['first_received_at'])
        with self.hub.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM research_results_v1').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM research_result_transports_v1').fetchone()[0],1)
        # Scope is finite, response metadata is strict, body identity unchanged.
        for mutation in ({'origin_producer_id':'unlisted'}, {'duplicate':False},
                         {'result_sha256':'f'*64}, {'unexpected':True}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                D.validate_receipt(accepted | mutation,S.load(path),allowed_receipt_producers=['test-producer'])
        missing=dict(accepted);missing.pop('origin_producer_id')
        with self.assertRaisesRegex(ValueError,'receipt_identity'):
            D.validate_receipt(missing,S.load(path),allowed_receipt_producers=['test-producer'])

    def test_invalid_local_receipt_scope_refuses_before_transport_or_signer(self):
        self.ready();self.queue();policy=S.load(self.root/'freeze/result_delivery.json')
        for value in ('test-producer', ['test-producer']*2, [True], [str(n) for n in range(9)]):
            policy['allowed_receipt_producers']=value;S.atomic(self.root/'freeze/result_delivery.json',policy)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError,'receipt_producer_scope'):
                D.upload_once(self.root,opener=lambda: self.fail('must not open network'))

    def test_record_crash_recovers_without_resigning_result(self):
        self.ready()
        with patch.object(S,'append_once',side_effect=RuntimeError('synthetic_crash')):
            with self.assertRaises(RuntimeError): self.queue()
        row = self.queue(); again = self.queue()
        self.assertEqual(row,again)
        lines = (self.root/'records/qfthin_research.jsonl').read_text().splitlines()
        self.assertEqual(sum(json.loads(x).get('delivery_kind')=='RESEARCH_RESULT' for x in lines),1)

    def test_actual_runner_iso_utc_is_accepted_without_changing_original(self):
        self.ready()
        self.result['completed_at'] = '2026-10-23T00:01:00.123456+00:00'
        source = self.root/'items'/self.job['item']/'result.json'
        put(source, self.result)
        before = source.read_bytes()
        row = self.queue()
        self.assertEqual(row['result']['completed_at'], '2026-10-23T00:01:00.123456Z')
        self.assertEqual(row['result']['result_file_sha256'], S.digest(before))
        self.assertEqual(D.upload_once(self.root, opener=self.opener([]), signer=self.key)['state'], 'VERIFIED')
        self.assertEqual(source.read_bytes(), before)

    def test_naive_or_non_utc_runner_time_is_not_guessed(self):
        self.ready()
        for value in ('2026-10-23T00:01:00', '2026-10-23T00:01:00+09:00', 'not-time'):
            self.result['completed_at'] = value
            put(self.root/'items'/self.job['item']/'result.json', self.result)
            with self.assertRaisesRegex(ValueError, 'result_completed_time_utc'):
                self.queue()

    def test_old_signed_package_not_migrated_and_policy_opt_in(self):
        old = self.ready(); archive = Path(old['zip']).read_bytes()
        self.assertEqual(P.package(self.root,self.job['item'],self.job['param_id'],self.key),old)
        self.assertEqual(Path(old['zip']).read_bytes(),archive)
        self.assertFalse(list((self.root/'outbox').glob('*.result-queued')))
        self.assertTrue(D.use_light(self.root,self.result['candidate_hash']))
        policy = S.load(self.root/'freeze/result_delivery.json')
        policy['full_package_candidates'] = {self.result['candidate_hash']:'frozen diagnostic'}
        S.atomic(self.root/'freeze/result_delivery.json',policy)
        self.assertFalse(D.use_light(self.root,self.result['candidate_hash']))

    def test_original_pack_entry_uses_light_for_new_unqualified_research(self):
        self.ready()
        job = S.jobs(self.root)[1]
        result = json.loads(json.dumps(self.result))
        result.update(item=job['item'],param_id=job['param_id'],candidate_hash=job['candidate_hash'],
                      strategy_class='QFThin'+job['param_id'])
        result['input_binding']['strategy_sha256']=job['strategy_sha256']
        put(self.root/'items'/job['item']/'result.json',result)
        row=P.package(self.root,job['item'],job['param_id'],self.key)
        self.assertEqual(row['delivery_kind'],'RESEARCH_RESULT')
        self.assertEqual(row['result']['original_decision'],'TEST')
        self.assertNotIn('manifest_sha256',row)
        self.assertFalse(list((self.root/'packages').glob('*item'+job['item']+'-*')))

    def test_wrong_reply_never_accepted_and_original_error_retained(self):
        self.ready(); self.queue(); sent=[]
        for _ in range(2):
            D.upload_once(self.root,opener=self.opener(sent,wrong=True),signer=self.key)
            path=next((self.root/'outbox').glob('*.result-queued'));row=S.load(path)
            self.assertNotEqual(row['status'],'VERIFIED')
            row['next_attempt_epoch']=0;S.atomic(path,row)
        self.assertEqual(S.load(path)['error_history'][0]['count'],2)

    def test_disabled_pause_mutation_and_budget_boundaries(self):
        self.ready(enabled=False);self.assertIsNone(self.queue())
        self.assertEqual(D.upload_once(self.root)['state'],'RESULT_DELIVERY_NOT_ENABLED')
        self.result['candidate_hash']='b'*64
        with self.assertRaisesRegex(ValueError,'original_changed'): self.queue()

    def test_complete_reply_contract_required(self):
        self.ready();self.queue();sent=[]
        path=next((self.root/'outbox').glob('*.result-queued'))
        for mutation in ({'schema_version':False},{'purpose':'WRONG_RECEIPT_KIND'},
                {'duplicate':'not-bool'},{'first_received_at':'not-a-time'},
                {'first_received_at':'2026-10-23T00:00:00'}, {'unexpected':'not-allowed'}):
            row=S.load(path);row.update(status='RETRY',next_attempt_epoch=0);S.atomic(path,row)
            D.upload_once(self.root,opener=self.opener(sent,mutation=mutation),signer=self.key)
            self.assertNotEqual(S.load(path)['status'],'VERIFIED')
            self.assertEqual(S.load(path)['last_error_detail']['reason'],'receipt_schema')

    def test_raw_duplicate_receipt_key_is_not_overwritten_into_verified(self):
        self.ready();self.queue();sent=[]
        D.upload_once(self.root,opener=self.opener(sent,duplicate_key=True),signer=self.key)
        row=S.load(next((self.root/'outbox').glob('*.result-queued')))
        self.assertNotEqual(row['status'],'VERIFIED')
        self.assertNotIn('receipt',row)
        self.assertEqual(row['last_error_detail']['reason'],'receipt_schema')

    def test_repeated_hub_storage_fault_retries_same_result_with_fresh_transport(self):
        from test_upload_recovery import http_error
        self.ready(); queued=self.queue()
        path=next((self.root/'outbox').glob('*.result-queued'))
        original=(self.root/'items'/self.job['item']/'result.json').read_bytes()
        requests=[]
        for reason in ('research_result_storage_unknown', 'research_result_storage_schema_unknown',
                       'research_result_storage_integrity'):
            class Fault:
                def open(inner, request, timeout):
                    requests.append(request.data)
                    raise http_error(reason=reason)[0]
            for _ in range(3):
                row=S.load(path);row['next_attempt_epoch']=0;S.atomic(path,row)
                result=D.upload_once(self.root,opener=Fault,signer=self.key)
                self.assertEqual(result['state'],'RETRY')
                self.assertEqual(S.load(path)['result_sha256'],queued['result_sha256'])
        self.assertEqual(len(requests),len(set(requests)))
        self.assertEqual((self.root/'items'/self.job['item']/'result.json').read_bytes(),original)
        row=S.load(path);row['next_attempt_epoch']=0;S.atomic(path,row)
        result=D.upload_once(self.root,opener=self.opener([]),signer=self.key)
        self.assertEqual(result['state'],'VERIFIED')
        with self.hub.connect() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM research_results_v1').fetchone()[0],1)


if __name__=='__main__': unittest.main(verbosity=2)
