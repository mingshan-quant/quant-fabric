"""Frozen forward parser only: temporary TEST key/files, no business signer or HTTP."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import os
import shutil
import subprocess
from unittest.mock import patch
import zipfile
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'core/producer'),str(Path(__file__).resolve().parents[1])]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import supply_core as S
import pack_new as P
import refresh_hub_status as H

QUALIFICATION='TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION'

def make_prereg(experiment,algorithm='CORE_CANONICAL_V1',result=None):
    value=dict(classification='FREQAI_EXPERIMENT',experiment_id=experiment,
        result=result or dict(classification='FORWARD_PREREGISTRATION',experiment_id=experiment,promotion=dict(kind=QUALIFICATION)))
    value['record_id']=(S.digest(value)if algorithm=='CORE_CANONICAL_V1'else
        S.digest(json.dumps(value,sort_keys=True,allow_nan=False).encode()))
    return value

ORIGINAL_RECORD=make_prereg('SYNTHETIC_FORWARD_A')
ORIGIN=ORIGINAL_RECORD['record_id']
EXPERIMENT=ORIGINAL_RECORD['experiment_id']


class ForwardReader(unittest.TestCase):
    def test_exact_normalized_node_tree_uses_its_installed_core_contract(self):
        from producer.node_runtime_v1 import SOURCE_FILES,LOCAL_EXTRAS
        repo=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory()as temporary:
            node=Path(temporary).resolve()
            for name in SOURCE_FILES+LOCAL_EXTRAS:
                relative=name.removeprefix('core/')if name.startswith('core/')else name
                target=node/relative;target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(repo/name,target)
            tests=node/'tests';tests.mkdir();shutil.copyfile(__file__,tests/Path(__file__).name)
            # Full repo imports masked the producer/core contract layout difference.
            self.assertEqual((node/'producer/contract_v1.py').read_bytes(),(repo/'core/producer/contract_v1.py').read_bytes())
            dependencies=[p for p in sys.path if p.endswith('/site-packages') or p=='/deps/site']
            environment=dict(os.environ,PYTHONPATH=os.pathsep.join(list(map(str,(node/'producer',tests,node)))+dependencies))
            check=subprocess.run([sys.executable,'-B','-c','import producer.forward_paper_eligibility'],
                cwd=node,env=environment,capture_output=True,text=True,timeout=30)
            self.assertEqual(check.returncode,0,check.stdout+check.stderr)
            child=subprocess.run([sys.executable,'-B','-m','unittest',
                'test_forward_paper_package_reader.ForwardReader.test_signed_minute_nonlegacy_row_uses_existing_archive_and_no_legacy_plan'],
                cwd=node,env=environment,capture_output=True,text=True,timeout=30)
            self.assertEqual(child.returncode,0,child.stdout+child.stderr)

    def setUp(self):self.prepare()

    def prepare(self,*,root=None,key=None,experiment=EXPERIMENT,producer='test-node-a',timeframe='1m',algorithm='CORE_CANONICAL_V1',prereg_result=None):
        from producer.node_runtime_v1 import LOCAL_ENGINE
        if root is None:
            self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name).resolve()
        self.root=root;self.key=key or Ed25519PrivateKey.generate();self.producer=producer
        self.record=make_prereg(experiment,algorithm,prereg_result);self.origin=self.record['record_id']
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id=producer,public_key=P.C.public_key_hex(self.key.public_key())))
        self.pid=producer+'-forward-'+S.digest([self.origin,'freqai','TEST'])[:32]
        self.cls='MinuteFrozenRegression'
        self.refs={};self.payload_refs={}
        self.refs['prereg_ref']=self.freeze('prereg.json',self.record)
        if algorithm!='FREQAI_DEFAULT_JSON_V1':self.refs['prereg_ref']['record_digest_algorithm']=algorithm
        self.refs['validation_ref']=self.freeze('validation.json',dict(kind=QUALIFICATION,experiment_id=experiment,
            origin_trial_record_id=self.origin,decision='TEST',scope='SYNTHETIC_READER_FIXTURE_NOT_ELIGIBILITY'))
        self.files={'strategy.py':('from freqtrade.strategy import IStrategy\nclass '+self.cls+'(IStrategy):\n    timeframe='+repr(timeframe)+'\n').encode(),
            'params.json':b'{}\n','config_fragment.json':self.encoded(dict(pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],
            timeframe=timeframe,trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE'))}
        for name,raw in self.files.items():self.payload_refs[name]=self.freeze(name,raw)
        self.deployment=dict(experiment_id=experiment,origin_trial_record_id=self.origin,strategy_class=self.cls,
            timeframe=timeframe,freqtrade_version=LOCAL_ENGINE['version'],source_refs=self.payload_refs)
        self.refs['deployment_ref']=self.freeze('deployment.json',self.deployment)
        forward_refs=dict(self.refs,source_refs=self.payload_refs)
        self.evidence=dict(experiment_id=experiment,origin_trial_record_id=self.origin,decision='TEST',freqtrade_version=LOCAL_ENGINE['version'],timeframe=timeframe,
            qualification=QUALIFICATION,formal_qualification='NOT_GRANTED',walk_forward='NOT_PERFORMED_FORWARD_PAPER_ONLY',
            lookahead='UNKNOWN',recursive='UNKNOWN',forward_refs=forward_refs)
        self.files['evidence.json']=self.encoded(self.evidence)
        self.refs['source_refs']=dict(self.payload_refs,**{'evidence.json':self.freeze('evidence.json',self.files['evidence.json'])})
        self.row=P.publish_frozen(self.root,self.pid,producer_id=producer,package_version='TEST_FIXTURE',
            strategy_class=self.cls,files=self.files,signer=self.key,outbox_metadata=dict(kind='NATIVE_FORWARD_PAPER_TEST_PACKAGE',
            producer_id=producer,experiment_id=experiment,origin_trial_record_id=self.origin,strategy_class=self.cls,timeframe=timeframe,**self.refs))
        self.out=self.root/'outbox'/(self.pid+'.queued')

    def encoded(self,value):return (json.dumps(value,sort_keys=True,allow_nan=False)+'\n').encode()
    def freeze(self,name,value):
        raw=value if isinstance(value,bytes)else self.encoded(value)
        path=self.root/'freeze/forward'/self.origin/name;S.exclusive(path,raw)
        return dict(path=str(path.relative_to(self.root)),sha256=S.digest(raw))
    def save_row(self):S.atomic(self.out,self.row)
    def archive(self,mutate):
        path=Path(self.row['zip'])
        with zipfile.ZipFile(path)as z:files={name:z.read(name)for name in z.namelist()}
        mutate(files)
        with zipfile.ZipFile(path,'w')as z:
            for name,raw in files.items():z.writestr(name,raw)
        self.row['archive_sha256']=S.file_hash(path);self.save_row()

    def test_signed_minute_nonlegacy_row_uses_existing_archive_and_no_legacy_plan(self):
        original=Path(self.row['zip']).read_bytes()
        with patch.object(H,'_native_package_frozen_plan',side_effect=AssertionError('legacy assumption')):
            result=H._native_package_rows(self.root)
        self.assertEqual(len(result),1);path,row,archive,manifest=result[0]
        self.assertEqual((path,row,archive),(self.out,self.row,Path(self.row['zip'])))
        self.assertEqual(manifest['strategy_class'],self.cls);self.assertIs(manifest['test'],True)
        self.assertEqual(archive.read_bytes(),original);self.assertNotIn('item',row);self.assertNotIn('param_id',row)
        self.assertEqual(S.digest({k:v for k,v in ORIGINAL_RECORD.items()if k!='record_id'}),ORIGIN)

    def test_confirmed_history_does_not_block_original_pending_archive(self):
        outbox = self.out.parent
        confirmed = self.encoded(dict(kind=self.row['kind'], status='VERIFIED',
                                      native_package_state='CONFIRMED'))
        for index in range(4096):
            (outbox / f'confirmed-{index:04d}.queued').write_bytes(confirmed)

        rows = H._native_package_rows(self.root)

        self.assertEqual([(path, row) for path, row, _, _ in rows], [(self.out, self.row)])
        self.assertEqual(len(list(outbox.glob('*.queued'))), 4097)
        self.assertEqual((outbox / 'confirmed-4095.queued').read_bytes(), confirmed)

    def test_pending_packages_keep_lexical_priority_and_resource_bound(self):
        first = self.out
        self.prepare(root=self.root, key=self.key, experiment='SYNTHETIC_FORWARD_B')
        self.assertNotEqual(first, self.out)
        self.assertEqual([path for path, _, _, _ in H._native_package_rows(self.root)],
                         sorted((first, self.out)))

        with patch.object(H, '_NATIVE_PENDING_PACKAGE_LIMIT', 1):
            with self.assertRaisesRegex(ValueError, 'native_package_pending_bound'):
                H._native_package_rows(self.root)

    def test_original_digest_algorithm_is_explicit_not_dual_hash_fallback(self):
        for algorithm in (None,'FREQAI_DEFAULT_JSON_V1','UNKNOWN_ALGORITHM'):
            with self.subTest(algorithm=algorithm):
                ref=self.row['prereg_ref']
                if algorithm is None:ref.pop('record_digest_algorithm',None)
                else:ref['record_digest_algorithm']=algorithm
                self.save_row()
                with self.assertRaises(ValueError):H._native_package_rows(self.root)
        self.row['prereg_ref']['record_digest_algorithm']='CORE_CANONICAL_V1';self.save_row()
        self.assertEqual(len(H._native_package_rows(self.root)),1)

    def test_all_original_references_missing_or_changed_refuse_any_upload_tuple(self):
        for ref in [self.refs[name]for name in ('prereg_ref','validation_ref','deployment_ref')]+list(self.refs['source_refs'].values()):
            path=self.root/ref['path'];raw=path.read_bytes()
            for absent in (False,True):
                if absent:path.unlink()
                else:path.write_bytes(raw+b'changed')
                with self.subTest(path=path.name,absent=absent),self.assertRaises(ValueError):H._native_package_rows(self.root)
                path.write_bytes(raw)

    def test_reference_system_escape_parent_symlink_and_changed_origin_refuse(self):
        original=copy.deepcopy(self.row)
        for value in ('/etc/passwd','freeze/../handoff/HANDOFF.json','handoff/HANDOFF.json'):
            self.row['prereg_ref']['path']=value;self.save_row()
            with self.assertRaises(ValueError):H._native_package_rows(self.root)
        self.row=copy.deepcopy(original);self.save_row()
        path=self.root/self.row['prereg_ref']['path'];raw=path.read_bytes();elsewhere=self.root/'original-copy';elsewhere.write_bytes(raw)
        path.unlink();path.symlink_to(elsewhere)
        with self.assertRaises(ValueError):H._native_package_rows(self.root)
        path.unlink();path.write_bytes(raw)
        self.row['origin_trial_record_id']='0'*64;self.save_row()
        with self.assertRaises(ValueError):H._native_package_rows(self.root)

    def test_metadata_class_timeframe_and_test_manifest_cannot_be_relabelled(self):
        original=copy.deepcopy(self.row)
        for key,value in (('strategy_class','QFThinP1'),('timeframe','1h'),('package_id','research-01-forward-'+'0'*32)):
            self.row[key]=value;self.save_row()
            with self.assertRaises(ValueError):H._native_package_rows(self.root)
            self.row=copy.deepcopy(original)
        self.save_row()
        def change(files):
            m=json.loads(files['manifest.json']);m['test']=False
            m['signature']=self.key.sign(P.C.canonical_bytes({k:v for k,v in m.items()if k!='signature'})).hex()
            self.row['manifest_sha256']=S.digest(P.C.canonical_bytes({k:v for k,v in m.items()if k!='signature'}))
            files['manifest.json']=self.encoded(m)
        self.archive(change)
        with self.assertRaises(ValueError):H._native_package_rows(self.root)

    def test_valid_archive_hash_does_not_substitute_for_signature_or_file_binding(self):
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id=self.producer,public_key=P.C.public_key_hex(Ed25519PrivateKey.generate().public_key())))
        with self.assertRaisesRegex(ValueError,'signature'):H._native_package_rows(self.root)
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id=self.producer,public_key=P.C.public_key_hex(self.key.public_key())))
        self.archive(lambda files:files.update({'strategy.py':files['strategy.py']+b'# changed'}))
        with self.assertRaisesRegex(ValueError,'file_changed'):H._native_package_rows(self.root)

    def test_resigned_boolean_schema_or_extra_manifest_file_is_not_contract_v1(self):
        def change(files):
            m=json.loads(files['manifest.json']);m['schema_version']=True
            m['files']['extra.json']={'bytes':1,'sha256':'0'*64}
            m['signature']=self.key.sign(P.C.canonical_bytes({k:v for k,v in m.items()if k!='signature'})).hex()
            self.row['manifest_sha256']=S.digest(P.C.canonical_bytes({k:v for k,v in m.items()if k!='signature'}))
            files['manifest.json']=self.encoded(m)
        self.archive(change)
        with self.assertRaisesRegex(ValueError,'manifest_schema'):H._native_package_rows(self.root)

    def test_original_change_during_signature_check_is_rechecked_before_return(self):
        path=self.root/self.row['validation_ref']['path'];original=P.C.verify_hex
        def verified(*args):
            result=original(*args);path.write_bytes(path.read_bytes()+b'changed during read');return result
        with patch.object(P.C,'verify_hex',side_effect=verified),self.assertRaisesRegex(ValueError,'original_changed'):
            H._native_package_rows(self.root)

    def test_source_evidence_self_hash_is_not_part_of_the_frozen_DAG(self):
        source_refs=self.row['source_refs'];self.assertEqual(set(source_refs),set(P.FILES))
        self.assertNotIn('evidence.json',self.evidence['forward_refs']['source_refs'])
        self.assertNotIn('evidence.json',self.deployment['source_refs'])
        cyclic=dict(self.deployment,source_refs=source_refs)
        self.row['deployment_ref']=self.freeze('bad-cyclic-deployment.json',cyclic);self.save_row()
        with self.assertRaisesRegex(ValueError,'deployment_sources'):H._native_package_rows(self.root)

    def test_two_legitimate_experiments_keep_their_own_origins_and_declarations(self):
        other=ForwardReader('runTest');self.addCleanup(other.doCleanups)
        other.prepare(root=self.root,key=self.key,experiment='SYNTHETIC_FORWARD_B',producer=self.producer,timeframe='5m',algorithm='FREQAI_DEFAULT_JSON_V1')
        rows=H._native_package_rows(self.root)
        self.assertEqual({r[1]['experiment_id']for r in rows},{EXPERIMENT,'SYNTHETIC_FORWARD_B'})
        self.assertEqual({r[1]['timeframe']for r in rows},{'1m','5m'})
        self.row['validation_ref']=other.row['validation_ref'];self.save_row()
        with self.assertRaisesRegex(ValueError,'frozen_identity'):H._native_package_rows(self.root)

    def test_only_forward_preregistration_and_test_only_promotion_are_accepted(self):
        for key,value in (('classification','BACKTEST'),('promotion',dict(kind='ECONOMIC_PASS'))):
            result=dict(classification='FORWARD_PREREGISTRATION',experiment_id='SYNTHETIC_BAD',promotion=dict(kind=QUALIFICATION));result[key]=value
            other=ForwardReader('runTest');self.addCleanup(other.doCleanups)
            other.prepare(experiment='SYNTHETIC_BAD',prereg_result=result)
            with self.assertRaisesRegex(ValueError,'original_trial'):H._native_package_rows(other.root)

    def test_wrong_engine_declaration_rejects_even_with_frozen_consistent_refs(self):
        other=ForwardReader('runTest');self.addCleanup(other.doCleanups)
        from producer.node_runtime_v1 import LOCAL_ENGINE
        with patch.dict(LOCAL_ENGINE,version='TEST_UNADOPTED_ENGINE'):other.prepare()
        with self.assertRaisesRegex(ValueError,'frozen_identity'):H._native_package_rows(other.root)

    def test_expired_original_can_be_read_for_existing_receipt_reconciliation(self):
        def expire(files):
            m=json.loads(files['manifest.json']);m.update(generated_at='2020-01-01T00:00:00Z',expires_at='2020-01-02T00:00:00Z')
            unsigned={k:v for k,v in m.items()if k!='signature'};m['signature']=self.key.sign(P.C.canonical_bytes(unsigned)).hex()
            self.row['manifest_sha256']=S.digest(P.C.canonical_bytes(unsigned));files['manifest.json']=self.encoded(m)
        self.archive(expire);self.assertEqual(len(H._native_package_rows(self.root)),1)
        self.row['status']='VERIFIED';self.save_row()
        (self.root/self.row['prereg_ref']['path']).unlink()
        self.assertEqual(H._native_package_rows(self.root),[])


if __name__=='__main__':unittest.main()
