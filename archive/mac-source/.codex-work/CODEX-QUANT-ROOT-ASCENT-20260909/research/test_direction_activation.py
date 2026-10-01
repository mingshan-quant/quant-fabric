"""Local native-helper tests. Four-row fixtures are historical; current budget is 5/6."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).with_name('activate_direction_control.py')
HERE=SOURCE.parent
OWN=HERE/'direction-control-tests'
ROOT=HERE.parent
NOW=datetime(2026,9,9,18,tzinfo=timezone.utc)
SOURCE_SHA=hashlib.sha256(SOURCE.read_bytes()).hexdigest()


def load(name,path,expected=None):
    if expected:
        assert hashlib.sha256(path.read_bytes()).hexdigest()==expected
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


module=load('activation_test_target',SOURCE)
api=vars(module)
old=load('native_activation_io',ROOT/'storage/initial-balance-audit/prospective-program/builder-v1/activation/followup-v6/enable_v7.py',
         '32590f00fc40d9eef5127c9e081f7d769d18c4e7205d65c2a81b89a448a90566')
deploy=load('registry_install',HERE/'deploy_api_pin_guard.py','48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b')
XATTR_NATIVE=hasattr(os,'listxattr')
if not XATTR_NATIVE:
    # macOS Python omits Linux's os xattr API. Only empty fixture xattrs are stubbed.
    deploy.os=SimpleNamespace(**vars(os))
    deploy.os.listxattr=lambda path:[]
NATIVE=ROOT/'storage/initial-balance-audit/prospective-program/builder-v1/activation/followup-v4/inputs/10_scripts'
policy_raw=(NATIVE/'task_lifecycle_closure_audit.py').read_bytes()
assert module.sha(policy_raw)=='be0e651f7c146e4d4d7c6c5e63930d9939b9d6c2ef1a57b1af12327dcd0af9ca'
POLICY={n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse(policy_raw).body
        if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id in {'TERMINAL','ACTIVE'}}
risk_raw=(NATIVE/'worker_dispatch_gate.py').read_bytes()
assert module.sha(risk_raw)=='b3559a151358afa66ee489f51eca472a49790e212da2bd557833e4eb1f2ddfad'
parts=[n for n in ast.parse(risk_raw).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
       and n.targets[0].id=='TASK_TYPES_BY_RISK_CLASS' or isinstance(n,ast.FunctionDef)
       and n.name in {'normalize_task_type','classify_task_risk'}]
risk={};exec(compile(ast.Module(body=parts,type_ignores=[]),'<native-classifier>','exec'),risk)
CLASSIFY=risk['classify_task_risk']


class Tests(unittest.TestCase):
    def registry(self):
        return {'schema_version':'governed_research_program_registry_v1','programs':[
            {'enabled':False,'path':'old-audit/program.json','sha256':'c'*64},
            {'enabled':True,'path':api['OLD_PATH'],'sha256':api['OLD_SHA']}]}

    def rows(self):
        ids=['root-ascent-20260909-carry-001','root-ascent-20260909-carry-001-r1',
             'root-ascent-20260909-carry-001-r1-compat1','root-ascent-20260909-v7-baseline-001']
        return [dict(id=t,type='freqtrade_min_backtest',status='completed',claim=str(i),
                     program='carry-cashflow-development-20260909-v7',semantic='old',strategy_sha='old') for i,t in enumerate(ids)]

    def budget(self,rows):
        return api['budget'](rows,'new','new-source',POLICY,CLASSIFY,NOW)

    def test_history_preserved(self):
        old=self.registry(); raw=json.dumps(old).encode(); new=api['candidate'](raw)
        self.assertEqual(new['programs'][0],old['programs'][0])
        self.assertFalse(new['programs'][1]['enabled'])
        self.assertTrue(new['programs'][1]['historical_economic_result_preserved'])
        self.assertEqual(sum(bool(x['enabled']) for x in new['programs']),1)

    def test_duplicate_revision_denied(self):
        with self.assertRaises(ValueError): api['candidate'](json.dumps(api['candidate'](json.dumps(self.registry()).encode())).encode())

    def test_foreign_active_denied(self):
        r=self.registry();r['programs'][1]['sha256']='bad'
        with self.assertRaises(ValueError):api['candidate'](json.dumps(r).encode())

    def test_four_charged_and_replay_same_claim_dedup(self):
        rows=self.rows(); rows.insert(0,dict(rows[0]))
        self.assertEqual(self.budget(rows)['attempts_charged'],4)

    def test_no_refund_of_extra_attempt(self):
        rows=self.rows();rows.insert(0,dict(rows[0],claim='another'))
        with self.assertRaises(ValueError):self.budget(rows)

    def test_inflight_denied(self):
        rows=self.rows();rows[0]['status']='running'
        with self.assertRaises(ValueError):self.budget(rows)

    def test_renamed_duplicate_denied(self):
        rows=self.rows();rows.append(dict(rows[0],id='renamed',semantic='new'))
        with self.assertRaises(ValueError):self.budget(rows)

    def test_strategy_duplicate_denied(self):
        rows=self.rows();rows[0]['strategy_sha']='new-source'
        with self.assertRaises(ValueError):self.budget(rows)

    def test_missing_history_denied(self):
        with self.assertRaises(ValueError):self.budget(self.rows()[1:])

    def test_failed_parent_not_result(self):
        rows=self.rows();rows[-1]['status']='failed'
        with self.assertRaises(ValueError):self.budget(rows)


class Fixture:
    def __init__(self,path,event=None):
        self.root=Path(path);self.out=self.root/'out';self.out.mkdir()
        self.reg=self.root/'09_configs/research_programs_v1.json';self.reg.parent.mkdir()
        self.before=old.encoded(Tests().registry());self.after=old.encoded(module.candidate(self.before))
        self.reg.write_bytes(self.before);self.reg.chmod(0o640)
        self.info=deploy.metadata(self.reg);self.rows=Tests().rows()
        self.old=SimpleNamespace(read=old.read,encoded=old.encoded,error_info=old.error_info,
                                 canonical_rows=lambda root:copy.deepcopy(self.rows))
        self.io=old.FileIO(event);self.installs=[];self.validation=None;self.after_install=None
        self.intent=dict(schema=module.SCHEMA,program_sha256=module.NEW_SHA,
            before_registry_sha256=module.sha(self.before),after_registry_sha256=module.sha(self.after),
            task_id=module.TASK_ID,strategy_sha256=module.SOURCE_SHA,semantic_sha256='d'*64,metadata=self.info,
            budget=module.budget(self.rows,'d'*64,module.SOURCE_SHA,POLICY,CLASSIFY,NOW))
        (self.out/'registry.preimage.json').write_bytes(self.before)

    def guard(self):
        assert module.budget(self.rows,'d'*64,module.SOURCE_SHA,POLICY,CLASSIFY,NOW)==self.intent['budget']

    def install(self,path,data,info,expected_sha256=None):
        assert path==self.reg
        deploy.install(path,data,info,expected_sha256=expected_sha256)
        self.installs.append('after' if data==self.after else 'before')
        if data==self.after and self.after_install:self.after_install()

    def validate(self):
        assert self.reg.read_bytes()==self.after
        if self.validation:self.validation()

    def run(self):
        return module.register_transaction(self.root,self.out,self.intent,self.before,self.after,
            self.old,self.io,self.install,self.validate,self.guard)

    def recover(self,apply=False):
        return module.reconcile(self.root,self.out,self.intent,self.before,self.after,
            self.old,self.io,self.install,self.guard,apply=apply)

    def work(self,status='running'):
        self.rows.append(dict(id=module.TASK_ID,type='freqtrade_min_backtest',status=status,claim='v8-claim',
            program=module.NEW,semantic='d'*64,strategy_sha=module.SOURCE_SHA))


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=OWN,prefix='recovery-test-')
        self.addCleanup(self.temp.cleanup)

    def fixture(self,event=None):return Fixture(self.temp.name,event)

    def test_native_research_types_all_counted(self):
        for kind in ['freqtrade_parameter_matrix','freqtrade_fee_sensitivity','freqtrade_bias_analysis']:
            for status in ['running','completed']:
                self.assertEqual(CLASSIFY(kind,{}),'RESEARCH_EXECUTION')
                rows=Tests().rows()+[dict(id='root-ascent-extra',type=kind,status=status,claim='extra',program=None)]
                with self.subTest(kind=kind,status=status),self.assertRaises(ValueError):Tests().budget(rows)

    def test_unknown_owned_and_foreign_inflight_denied(self):
        for tid,kind in [('root-ascent-extra','unknown'),('other','freqtrade_parameter_matrix')]:
            rows=Tests().rows()+[dict(id=tid,type=kind,status='running',claim='x',program=None)]
            with self.subTest(kind=kind),self.assertRaises(ValueError):Tests().budget(rows)

    def test_stale_claim_expiry(self):
        for expiry in [None,'invalid','2099-01-01T00:00:00Z','2026-01-01T00:00:00']:
            rows=Tests().rows();rows[0].update(status='stale_claim',lease_expires_at=expiry)
            with self.subTest(expiry=expiry),self.assertRaises(ValueError):Tests().budget(rows)
        rows[0]['lease_expires_at']='2026-09-09T17:00:00Z'
        self.assertEqual(Tests().budget(rows)['attempts_charged'],4)

    def test_failed_v8_is_fifth_attempt_and_blocks_any_restore(self):
        f=self.fixture();f.work('failed');f.reg.write_bytes(f.after)
        with self.assertRaises(ValueError):Tests().budget(f.rows)
        self.assertEqual(f.recover(True)['status'],'WORK_OBSERVED_PRESERVED')
        self.assertEqual(f.reg.read_bytes(),f.after);self.assertEqual(f.installs,[])

    def test_success_durable_commit_and_no_repeat(self):
        f=self.fixture();result=f.run()
        self.assertEqual(result['status'],'REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE')
        self.assertTrue((f.out/'commit.json').exists());self.assertEqual(f.reg.read_bytes(),f.after)
        self.assertEqual(deploy.metadata(f.reg),f.info)
        with self.assertRaises(ValueError):f.run()

    def test_validation_failure_rolls_back(self):
        f=self.fixture();f.validation=lambda:(_ for _ in ()).throw(ValueError('validation_failed'))
        with self.assertRaises(module.RegistrationFailure) as e:f.run()
        self.assertEqual(e.exception.result['status'],'ROLLED_BACK')
        self.assertEqual(f.reg.read_bytes(),f.before);self.assertEqual(deploy.metadata(f.reg),f.info)
        self.assertFalse((f.out/'commit.json').exists())
        self.assertEqual(json.loads((f.out/'receipt.json').read_bytes())['status'],'ROLLED_BACK')

    def test_commit_before_after_replace_faults(self):
        for stage,status in [('commit:before_replace','ROLLED_BACK'),('commit:after_replace','REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE')]:
            with tempfile.TemporaryDirectory(dir=OWN,prefix='recovery-test-') as path:
                fired=[]
                def event(label):
                    if label==stage and not fired:fired.append(label);raise OSError('commit_io_failure')
                f=Fixture(path,event)
                with self.assertRaises(module.RegistrationFailure) as e:f.run()
                self.assertEqual(e.exception.result['status'],status)
                self.assertEqual(f.reg.read_bytes(),f.before if status=='ROLLED_BACK' else f.after)

    def test_receipt_failure_preserves_commit_and_repairs_truth(self):
        fired=[]
        def event(label):
            if label=='recovery_receipt:after_replace' and not fired:fired.append(label);raise OSError('receipt_io_failure')
        f=self.fixture(event)
        with self.assertRaises(module.RegistrationFailure) as e:f.run()
        self.assertEqual(e.exception.result['status'],'REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE')
        self.assertEqual(f.installs,['after'])
        self.assertEqual(json.loads((f.out/'failure.json').read_bytes())['status'],json.loads((f.out/'receipt.json').read_bytes())['status'])

    def test_persistent_receipt_failure_with_later_inflight_repair(self):
        def event(label):
            if label.startswith('recovery_receipt:'):raise OSError('receipt_unavailable')
        f=self.fixture(event)
        with self.assertRaises(module.RegistrationFailure):f.run()
        f.work();f.io=old.FileIO()
        self.assertEqual(f.recover(True)['status'],'REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE')
        self.assertEqual(f.installs,['after']);self.assertEqual(f.reg.read_bytes(),f.after)

    def test_work_after_install_prevents_exception_rollback(self):
        f=self.fixture()
        def validate():f.work('failed');raise ValueError('validation_failure')
        f.validation=validate
        with self.assertRaises(module.RegistrationFailure) as e:f.run()
        self.assertEqual(e.exception.result['status'],'WORK_OBSERVED_PRESERVED')
        self.assertEqual(f.installs,['after']);self.assertEqual(f.reg.read_bytes(),f.after)

    def test_any_new_canonical_history_preserved(self):
        f=self.fixture();f.reg.write_bytes(f.after);f.rows.append(dict(f.rows[0]))
        self.assertEqual(f.recover(True)['status'],'TASK_HISTORY_CHANGED_PRESERVED');self.assertEqual(f.installs,[])

    def test_foreign_registry_never_overwritten(self):
        f=self.fixture()
        def validate():f.reg.write_bytes(b'foreign');raise ValueError('foreign_writer')
        f.validation=validate
        with self.assertRaises(module.RegistrationFailure) as e:f.run()
        self.assertEqual(e.exception.result['status'],'FOREIGN_WRITE_PRESERVED');self.assertEqual(f.reg.read_bytes(),b'foreign')

    def test_recovery_default_does_not_write(self):
        f=self.fixture();f.reg.write_bytes(f.after)
        before={p.name:p.read_bytes() for p in f.out.iterdir()}
        self.assertEqual(f.recover()['status'],'UNCOMMITTED_ROLLBACK_ELIGIBLE')
        self.assertEqual(before,{p.name:p.read_bytes() for p in f.out.iterdir()});self.assertEqual(f.installs,[])

    def test_work_rechecked_immediately_before_restore(self):
        f=self.fixture();f.reg.write_bytes(f.after);f.guard=lambda:f.work('claimed')
        with self.assertRaises(ValueError):f.recover(True)
        self.assertEqual(f.installs,[]);self.assertEqual(f.reg.read_bytes(),f.after)

    def test_legacy_wrong_hash_intents_and_commit_tamper_rejected(self):
        f=self.fixture();path=f.out/'intent.json'
        path.write_bytes(old.encoded(dict(f.intent,schema='legacy')))
        with self.assertRaises(ValueError):module.load_intent(f.old,path,module.sha(path.read_bytes()))
        path.write_bytes(old.encoded(f.intent))
        with self.assertRaises(ValueError):module.load_intent(f.old,path,'0'*64)
        with patch.object(module,'REG_SHA',module.sha(f.before)):
            self.assertEqual(module.load_intent(f.old,path,module.sha(path.read_bytes()))[1:],(f.before,f.after))
        (f.out/'commit.json').write_bytes(b'wrong');f.reg.write_bytes(f.after)
        with self.assertRaises(ValueError):f.recover(True)
        self.assertEqual(f.installs,[])

    def test_signal_handlers_restored(self):
        before={s:signal.getsignal(s) for s in (signal.SIGTERM,signal.SIGINT)}
        self.fixture().run();self.assertEqual(before,{s:signal.getsignal(s) for s in before})

    def test_sigterm_rolls_back_in_real_child(self):
        r=subprocess.run([sys.executable,'-B',__file__,'--child',self.temp.name,'term'],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(json.loads(r.stdout)['status'],'ROLLED_BACK')
        self.assertEqual((Path(self.temp.name)/'09_configs/research_programs_v1.json').read_bytes(),old.encoded(Tests().registry()))

    def test_sigkill_intent_then_manual_recovery(self):
        root=Path(self.temp.name)
        r=subprocess.run([sys.executable,'-B',__file__,'--child',str(root),'kill'],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,-signal.SIGKILL)
        path=root/'out/intent.json';before=(root/'out/registry.preimage.json').read_bytes()
        with patch.object(module,'REG_SHA',module.sha(before)):
            intent,before,after=module.load_intent(old,path,module.sha(path.read_bytes()))
        adapter=SimpleNamespace(read=old.read,encoded=old.encoded,canonical_rows=lambda root:Tests().rows())
        result=module.reconcile(root,path.parent,intent,before,after,adapter,old.FileIO(),deploy.install,lambda:None,apply=True)
        self.assertEqual(result['status'],'ROLLED_BACK')
        self.assertEqual((root/'09_configs/research_programs_v1.json').read_bytes(),before)

    def test_original_preimages_frozen(self):
        self.assertEqual(module.sha((OWN/'activate_direction_control.preimage.py').read_bytes()),'5d4aa801468a1d1e763ea1bf3bf881f0fe0b53ae020f428690e700686cdb49ed')
        self.assertEqual(module.sha((OWN/'test_direction_activation.preimage.py').read_bytes()),'dc39d3e7d895943a8300bdaca81211b2ba36ab4d6181624c580f1f4517ff2529')


if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--child':
        path=Path(sys.argv[2]).resolve();assert path.parent==OWN and path.name.startswith('recovery-test-')
        f=Fixture(path);sig=signal.SIGTERM if sys.argv[3]=='term' else signal.SIGKILL
        f.after_install=lambda:os.kill(os.getpid(),sig)
        try:f.run()
        except module.RegistrationFailure as e:print(json.dumps(e.result));raise SystemExit(0)
        raise SystemExit('expected_interrupt')
    import io
    output=io.StringIO()
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (Tests,RecoveryTests)])
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
    report={'tests':result.testsRun,'passed':result.wasSuccessful(),'source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            'schema':'local_activation_recovery_tests_v2','observed_at_utc':datetime.now(timezone.utc).isoformat(),
            'test_sha256':module.sha(Path(__file__).read_bytes()),'activation_executed':False,'formal_acceptance':False,
            'xattrs':'native' if XATTR_NATIVE else 'empty-fixture shim; mode/uid/gid/replace/fsync real',
            'owner_reported_current_budget':{'consumed':5,'ceiling':6,'unallocated':1,'refund':0},
            'scope':'native classifier/policy/FileIO/install, isolated fixtures and signal children; no main/Hub/SSH','output':output.getvalue()}
    report['passed']=report['passed'] and report['source_sha256']==SOURCE_SHA
    print(json.dumps(report,indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
