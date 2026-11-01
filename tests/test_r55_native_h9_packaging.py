"""Synthetic original Native receipts to real signing/intake; no FT/production."""
from contextlib import ExitStack
import copy,json,sys,unittest
from pathlib import Path
from unittest.mock import patch
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_r55_native_h9_node_analysis as fixture
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from producer.contract_v1 import verify
from executor.intake_v1 import Intake
import pack_new as P
import supply_core as S
import result_delivery as D
from producer import runtime_context_v1 as R


class CountedKey(Ed25519PrivateKey):
    def __init__(self):self.key=Ed25519PrivateKey.generate();self.calls=0
    def sign(self,data):self.calls+=1;return self.key.sign(data)
    def public_key(self):return self.key.public_key()
    def private_bytes(self,*a,**k):raise AssertionError('no private export')
    def private_bytes_raw(self):raise AssertionError('no private export')
    def __copy__(self):return self
    def __deepcopy__(self,memo):return self


class NativePackaging(unittest.TestCase):
    scope=fixture.NativeH9Originals.scope
    config_for=fixture.NativeH9Originals.config_for
    fake_core=fixture.NativeH9Originals.fake_core
    run_worker=fixture.NativeH9Originals.run_worker
    sync_result=fixture.NativeH9Originals.sync_result

    def setUp(self):
        fixture.NativeH9Originals.setUp(self)
        self.trade_count=31
        self.rules['costs']={'funding_rate':'UNKNOWN'}
        self.job['evaluation_sha256']=S.digest(self.rules)
        self.context['input_version']=self.job['input_version']
        S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})
        self.signer=CountedKey()
        self.pub=self.signer.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':'local-01-qfthin','public_key':self.pub})
        S.atomic(self.root/'freeze/result_delivery.json',{'schema_version':1,'enabled':True,
            'path':'/api/research/result','compatible_reader_commit':'a'*40,
            'authority_ref':'synthetic only','full_package_candidates':{}})

    def prepare(self):
        rc,result=self.run_worker();self.assertEqual(rc,0)
        raw=(self.item/'result.json').read_bytes()
        trial={'classification':'RESEARCH_ITEM','package_id':'local-'+self.job['attempt_id'],
               'research_status':result['research_status'],'result_sha256':S.digest(raw),
               **{k:result[k]for k in('attempt_id','candidate_hash','item')}}
        S.exclusive(self.root/'records/qfthin_research.jsonl',S.canonical(trial)+b'\n')
        return result,raw

    def pack_scope(self):
        s=self.scope()
        s.enter_context(patch.object(R,'native_policy',return_value={'producer_id':'research-01'}))
        return s

    def package(self):
        with self.pack_scope():return P.package(self.root,'1','P1',signer=self.signer)

    def test_same_original_real_signed_full_package_and_unique_receiver(self):
        result,raw=self.prepare();row=self.package()
        self.assertEqual(row['kind'],'NATIVE_H9_FULL_TEST_PACKAGE')
        self.assertEqual(row['producer_id'],'research-01')
        self.assertEqual(row['native_h9_result_sha256'],S.digest(raw))
        self.assertEqual(row['attempt_id'],result['attempt_id'])
        self.assertEqual((self.item/'result.json').read_bytes(),raw)
        self.assertTrue(D.use_light(self.root,result['candidate_hash']))
        with zipfile.ZipFile(row['zip'])as z:
            manifest=json.loads(z.read('manifest.json'));evidence=json.loads(z.read('evidence.json'))
            self.assertEqual(z.read('strategy.py'),self.strategy.encode())
        verify(manifest,self.pub)
        self.assertEqual(manifest['producer_id'],'research-01');self.assertIs(manifest['test'],True)
        self.assertEqual(evidence['decision'],'TEST');self.assertEqual(evidence['data_sha256'],result['input_binding']['data_sha256'])
        self.assertEqual(evidence['lookahead'],evidence['recursive']);self.assertEqual(evidence['recursive'],'PASS')
        self.assertEqual(evidence['trade_count'],31);self.assertEqual(len(evidence['walk_forward']),5)
        hub=Intake((self.root/'private-hub').resolve())
        with hub.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.pub,'synthetic-only'))
        archive=Path(row['zip']).read_bytes();a=hub.package(archive);b=hub.package(archive)
        self.assertEqual(a['status'],'VERIFIED');self.assertEqual(a['receipt_id'],b['receipt_id']);self.assertIs(b['duplicate'],True)
        with hub.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)

    def test_repeat_and_outbox_recovery_never_resign_or_add_trial(self):
        result,raw=self.prepare();a=self.package();archive=Path(a['zip']).read_bytes()
        before=(self.root/'records/qfthin_research.jsonl').read_bytes();self.assertEqual(self.signer.calls,1)
        self.assertEqual(self.package(),a);self.assertEqual(self.signer.calls,1)
        out=self.root/'outbox'/(a['package_id']+'.queued');out.unlink()
        b=self.package();self.assertEqual(a['manifest_sha256'],b['manifest_sha256']);self.assertEqual(self.signer.calls,1)
        self.assertEqual(Path(b['zip']).read_bytes(),archive);self.assertEqual((self.item/'result.json').read_bytes(),raw)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)
        rows=[json.loads(line)for line in before.splitlines()]
        self.assertEqual(sum(r['classification']=='RESEARCH_ITEM'for r in rows),1)
        self.assertEqual(sum(r['classification']=='RESEARCH_PACKAGE'for r in rows),1)
        self.assertFalse(any(r.get('verdict')=='KEEP'for r in rows))

    def test_no_guest_key_fallback_or_wrong_registered_signer(self):
        self.prepare()
        with self.pack_scope():
            for key in (None,CountedKey()):
                with self.assertRaisesRegex(ValueError,'RAM_registered_signer'):
                    P.package(self.root,'1','P1',signer=key)
        self.assertFalse((self.root/'packages').exists());self.assertEqual(self.signer.calls,0)

    def test_missing_result_refuses_before_signing_or_package_creation(self):
        with self.assertRaisesRegex(ValueError,'research_result_document_required'):
            P.package(self.root,'99','P1',signer=self.signer)
        self.assertEqual(self.signer.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_frozen_arm_cannot_relabel_an_original_before_signing(self):
        self.prepare()
        self.plan['param_id']='BO1'
        self.plan['identity'].update(native_h9_arm='breakout_none',
            analysis_config_policy='FT10_DIAGNOSTIC_NO_AVAILABLE_CAPITAL_V1',
            param_id='BO1',strategy_class='QFThinBO1')
        with self.assertRaisesRegex(ValueError,'native_h9_frozen_parameter_identity'):
            self.package()
        self.assertEqual(self.signer.calls,0)

    def test_bo1_caller_cannot_reuse_a_p1_original(self):
        self.prepare()
        with self.pack_scope(),self.assertRaises(ValueError):
            P.package(self.root,'1','BO1',signer=self.signer)
        self.assertEqual(self.signer.calls,0)

    def test_insufficient_sample_or_unknown_analysis_never_signs(self):
        self.trade_count=29;self.prepare()
        with self.assertRaisesRegex(ValueError,'sample_insufficient'):
            self.package()
        self.assertEqual(self.signer.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_unknown_analysis_with_large_sample_never_signs(self):
        self.no_csv=True;self.prepare()
        with self.assertRaisesRegex(ValueError,'analysis_not_passed'):
            self.package()
        self.assertEqual(self.signer.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_package_view_cannot_replace_actual_metrics(self):
        result,raw=self.prepare()
        with self.pack_scope():view=P._native_h9_view(self.root,result,'1','P1')
        view['main']['metrics']['Absolute profit']=99999
        with self.pack_scope(),self.assertRaisesRegex(ValueError,'package_view_changed'):
            P.build_files(self.root,view,'P1')
        self.assertEqual((self.item/'result.json').read_bytes(),raw)

    def test_global_old_p1_never_used_and_existing_package_tamper_refused(self):
        self.prepare();S.exclusive(self.root/'strategies/qfthin_p1.py',b'old unrelated original')
        row=self.package();directory=Path(row['zip']).with_suffix('')
        (directory/'evidence.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'existing_package_changed'):
            self.package()
        self.assertEqual(self.signer.calls,1)

    def test_duplicate_or_changed_original_trial_blocks_full_package(self):
        self.prepare();path=self.root/'records/qfthin_research.jsonl'
        with path.open('ab')as f:f.write(path.read_bytes())
        with self.assertRaisesRegex(ValueError,'original_trial_inspect'):
            self.package()
        self.assertEqual(self.signer.calls,0)


if __name__=='__main__':unittest.main()
