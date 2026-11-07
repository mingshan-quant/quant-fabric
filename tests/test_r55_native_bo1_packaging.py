"""Synthetic BO1 Core originals → real Ed25519/Intake; no FT or production."""
from pathlib import Path
import json,sys,unittest,zipfile
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parent)]
import test_r55_native_h9_diagnostic_config as B
import test_r55_native_h9_packaging as Legacy
from producer.contract_v1 import verify
from executor.intake_v1 import Intake
import pack_new as P
import supply_core as S

class BO1Packaging(unittest.TestCase):
    scope=B.BO1Originals.scope
    config_for=B.BO1Originals.config_for
    fake_core=B.BO1Originals.fake_core
    run_worker=B.BO1Originals.run_worker
    sync_result=B.BO1Originals.sync_result
    prepare=Legacy.NativePackaging.prepare
    pack_scope=Legacy.NativePackaging.pack_scope

    def setUp(self):
        B.BO1Originals.setUp(self)
        self.trade_count=31
        self.rules['costs']={'funding_rate':'UNKNOWN'}
        self.job['evaluation_sha256']=S.digest(self.rules)
        self.context['input_version']=self.job['input_version']
        S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})
        self.signer=Legacy.CountedKey()
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        self.pub=self.signer.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':'local-01-qfthin','public_key':self.pub})
        S.atomic(self.root/'freeze/result_delivery.json',{'schema_version':1,'enabled':True,
            'path':'/api/research/result','compatible_reader_commit':'a'*40,
            'authority_ref':'synthetic only','full_package_candidates':{}})

    def test_frozen_bo1_real_signature_and_unique_receiver(self):
        result,original=self.prepare()
        with self.pack_scope():row=P.package(self.root,'1','BO1',signer=self.signer)
        self.assertEqual(self.signer.calls,1)
        self.assertEqual(row['param_id'],'BO1')
        with zipfile.ZipFile(row['zip'])as z:
            manifest=json.loads(z.read('manifest.json'));evidence=json.loads(z.read('evidence.json'))
            self.assertEqual(z.read('strategy.py'),self.strategy.encode())
        verify(manifest,self.pub)
        self.assertEqual(manifest['strategy_class'],'QFThinBO1')
        self.assertEqual(row['package_id'],'research-01-item1-BO1-r55h9v1')
        self.assertIs(manifest['test'],True);self.assertEqual(evidence['decision'],'TEST')
        self.assertEqual(evidence['lookahead'],evidence['recursive']);self.assertEqual(evidence['recursive'],'PASS')
        self.assertEqual((self.item/'result.json').read_bytes(),original)
        hub=Intake((self.root/'private-hub').resolve())
        with hub.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.pub,'synthetic-only'))
        raw=Path(row['zip']).read_bytes();first=hub.package(raw);again=hub.package(raw)
        self.assertEqual(first['status'],'VERIFIED');self.assertEqual(first['receipt_id'],again['receipt_id'])
        self.assertIs(again['duplicate'],True)
        with hub.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)

    def test_missing_frozen_marker_never_reads_signer(self):
        self.prepare();self.plan['identity'].pop('analysis_config_policy')
        with self.pack_scope(),self.assertRaisesRegex(ValueError,'native_h9_frozen_parameter_identity'):
            P.package(self.root,'1','BO1',signer=self.signer)
        self.assertEqual(self.signer.calls,0)

    def test_native_test_package_does_not_load_legacy_cost_runtime(self):
        result,original=self.prepare()
        with self.pack_scope(),patch.dict(sys.modules,{'cost_application_runtime_v1':None}):
            row=P.package(self.root,'1','BO1',signer=self.signer)
            self.assertIsNone(sys.modules['cost_application_runtime_v1'])
        self.assertEqual(self.signer.calls,1)
        with zipfile.ZipFile(row['zip'])as archive:
            self.assertIs(json.loads(archive.read('manifest.json'))['test'],True)
            self.assertEqual(json.loads(archive.read('evidence.json'))['decision'],'TEST')
        self.assertEqual((self.item/'result.json').read_bytes(),original)

if __name__=='__main__':unittest.main()
