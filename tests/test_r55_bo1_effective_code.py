"""Local fixed-source and finite-transaction tests. No Docker/SSH/Root commands."""
import ast
from contextlib import ExitStack,contextmanager
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent))
from executor import native_child_code_adoption_v1 as M
from executor import freqtrade_native_supervisor as N
from executor import native_recovery_v1 as R
from executor import freqtrade_bootstrap as B
from executor import native_prepare_profile as P

ORIGINAL=json.loads((D/'fixtures/r55_bo1_code_adoption_public.json').read_text())
CFG=json.loads(ORIGINAL['config']['original_text'])
BINDING=next(x['original_text'].encode()for k,x in ORIGINAL['input'].items()if k.endswith('/binding.json'))
RECORD=json.loads(BINDING)
CONTROL=D.parent
import subprocess
def historical(relative, commit='82260b21e45e773ea9ecf4cd18be82c21b542e3d'):
    return subprocess.check_output(['git','-C',str(CONTROL),'show',commit+':'+str(relative)],timeout=10)



def pin(b):return {'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}


def policy():
    return {'schema_version':1,'kind':M.KIND,'LIVE':False,'run_id':M.RUN,
        'package_sha256':M.PACKAGE,'record_sha256':M.RECORD_SHA,'original_boot_id':M.BOOT,
        'original_execution_root':M.OLD_ROOT,'original_configuration_sha256':M.IMMUTABLE_CFG,
        'original_start_attempt':M.START,'effective_control_root':str(CONTROL),
        'files':{k:{'source':r,'original':v,'effective':pin((CONTROL/r).read_bytes())}
                 for k,(r,v)in M.FILES.items()}}


@contextmanager
def fixture():
    with tempfile.TemporaryDirectory()as td,ExitStack()as stack:
        project=Path(td).resolve();root=project/'14_ledgers/research_consumer_v1';base=root/M.PACKAGE;(base/'input').mkdir(parents=True);(base/'state').mkdir();(base/'control').mkdir()
        sup=SimpleNamespace(consumer=SimpleNamespace(directory=root),limits=N.NativeLimits(**CFG['limits']))
        manifest={'files':{rel:pin((CONTROL/rel).read_bytes())for rel,_ in M.FILES.values()}}
        def read(path,*args,**kwargs):
            path=Path(path)
            if path==CONTROL/'SOURCE_MANIFEST.json':return M.encoded(manifest)
            if path.is_relative_to(CONTROL):return path.read_bytes()
            if path.is_relative_to(Path(M.OLD_ROOT)):return historical(path.relative_to(M.OLD_ROOT))
            if path==base/'input/binding.json':return BINDING
            if path==base/'input/qf_runtime_bootstrap.py':return historical(M.FILES['bootstrap'][0])
            if path==base/'input/qf_daily_support/executor/account_native_client.py':return historical(M.FILES['client'][0])
            if path==base/'control/native_engine_upgrade_start_attempt.json':return ORIGINAL['control']['native_engine_upgrade_start_attempt.json']['original_text'].encode()
            raise AssertionError('unexpected read '+str(path))
        stack.enter_context(patch.object(N,'ROOT',project))
        stack.enter_context(patch.object(N,'_physical'))
        stack.enter_context(patch.object(M,'read',side_effect=read))
        stack.enter_context(patch.object(M.os,'geteuid',return_value=0))
        stack.enter_context(patch.object(N,'_configuration',return_value=CFG))
        check=stack.enter_context(patch.object(P,'check_profile'))
        yield sup,base,policy(),check


class FixedContract(unittest.TestCase):
    def test_actual_original_canonical_id_and_configuration(self):
        self.assertEqual(pin(M.encoded(RECORD)),ORIGINAL['record']['pin'])
        self.assertEqual(hashlib.sha256(R.encoded(R.immutable_configuration(CFG))).hexdigest(),M.IMMUTABLE_CFG)
        self.assertEqual(ORIGINAL['boot_id'],M.BOOT)

    def test_exact_original_input_and_A6_members_are_required(self):
        with fixture()as(s,b,p,check):
            self.assertEqual(M._validated(s,RECORD,M.encoded(p)),p)
            check.assert_called_with(b/'input',RECORD,owner=0)
            for key,value in [('run_id','dry-'+'0'*32),('LIVE',True),('original_execution_root','/tmp/other')]:
                q=dict(p);q[key]=value
                with self.subTest(key=key),self.assertRaises(Exception):M._validated(s,RECORD,M.encoded(q))
            q=json.loads(json.dumps(p));q['files']['client']['effective']['sha256']='0'*64
            with self.assertRaises(Exception):M._validated(s,RECORD,M.encoded(q))
            with self.assertRaises(Exception):M._validated(s,RECORD,M.encoded(p).replace(b'"LIVE":false',b'"LIVE":false,"LIVE":false'))

    def test_other_run_and_absent_policy_do_not_change_original_behavior(self):
        with fixture()as(s,b,p,check):
            self.assertIsNone(M.load_optional(s,dict(RECORD,run_id='dry-'+'0'*32)))
            self.assertIsNone(M.load_optional(s,RECORD))
            original={'argv':['old'],'bwrap_argv':['old']}
            self.assertIs(M.apply_plan(s,RECORD,original),original)
            self.assertEqual(M.control_root(s,RECORD),M.OLD_ROOT)


class ExactInterfaces(unittest.TestCase):
    def test_actual_bootstrap_public_policy_and_receipt_keep_two_identities(self):
        with tempfile.TemporaryDirectory()as td,ExitStack()as stack:
            root=Path(td).resolve();(root/'input').mkdir();(root/'control').mkdir()
            (root/'input/binding.json').write_bytes(BINDING)
            original=policy();raw=M.encoded(original)
            p=root/'control'/M.NAME;p.write_bytes(raw);p.chmod(0o644)
            (root/'input/qf_runtime_bootstrap.py').write_bytes((CONTROL/M.FILES['bootstrap'][0]).read_bytes())
            def path(value):
                if str(value).startswith(('/input/','/control/')):return root/str(value).lstrip('/')
                return Path(value)
            stack.enter_context(patch.object(B,'Path',side_effect=path))
            stack.enter_context(patch.object(B,'native_control_owner',return_value=os.getuid()))
            manifest=B.effective_support_manifest(RECORD,os.getuid())
            self.assertEqual(manifest['executor/account_native_client.py'],M.CLIENT['sha256'])
            self.assertEqual(RECORD['daily_support_sha256']['executor/account_native_client.py'],M.FILES['client'][1]['sha256'])
            receipt=B.effective_code_receipt(RECORD)
            self.assertEqual(receipt['policy_sha256'],hashlib.sha256(raw).hexdigest())
            self.assertEqual(receipt['original_record_sha256'],M.RECORD_SHA)
            self.assertEqual(receipt['support_sha256'],manifest)
            p.chmod(0o666)
            with self.assertRaises(Exception):B.effective_support_manifest(RECORD,os.getuid())
            p.chmod(0o644)
            (root/'input/qf_runtime_bootstrap.py').write_bytes(b'wrong effective code')
            with self.assertRaises(Exception):B.effective_code_receipt(RECORD)

    def test_actual_plan_binds_only_two_files_and_launcher_recomputes_identical_plan(self):
        with fixture()as(s,b,p,check),ExitStack()as stack:
            consumer=SimpleNamespace(directory=b.parent,_authoritative=lambda r:r)
            limits=replace(s.limits,uid=os.getuid())
            stack.enter_context(patch.object(P,'require_runtime_adapter'))
            stack.enter_context(patch.object(N.NativeLimits,'validate'))
            stack.enter_context(patch.object(N.NativeSupervisor,'_network_files'))
            stack.enter_context(patch.object(N,'_physical'))
            stack.enter_context(patch.object(M,'load_optional',return_value=(p,M.encoded(p))))
            parent=N.NativeSupervisor(consumer,limits)
            child_launcher=N.NativeSupervisor(consumer,limits)
            a=parent.plan(RECORD);c=child_launcher.plan(RECORD)
            self.assertEqual(a,c)
            self.assertEqual(a['bwrap_argv'][-3:],[limits.python_entry,'-B','/input/qf_runtime_bootstrap.py'])
            self.assertIn('PYTHONPATH='+str(CONTROL),a['argv'])
            self.assertNotIn('PYTHONPATH='+M.OLD_ROOT,a['argv'])
            expected=['--ro-bind',str(CONTROL/M.FILES['bootstrap'][0]),'/input/qf_runtime_bootstrap.py',
                      '--ro-bind',str(CONTROL/M.FILES['client'][0]),'/input/qf_daily_support/executor/account_native_client.py']
            self.assertEqual(a['bwrap_argv'][-9:-3],expected)
            self.assertEqual(a['collector_sha256'],s.limits.collector_source_sha256)
            self.assertEqual(M.collector_pin(parent,RECORD),M.COLLECTOR['sha256'])

    def test_probe_uses_exact_bootstrap_validator_and_actual_effective_hashes(self):
        with fixture()as(s,b,p,check),patch.object(M,'load_optional',return_value=(policy(),M.encoded(policy()))):
            source=M.probe_source(s,RECORD,R._LOW_PROBE)
            compile(source,'<probe>','exec')
            functions={n.name:ast.dump(n,include_attributes=False)for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
            actual={n.name:ast.dump(n,include_attributes=False)for n in ast.parse((CONTROL/'executor/freqtrade_bootstrap.py').read_text()).body if isinstance(n,ast.FunctionDef)}
            self.assertEqual(functions['native_support'],actual['native_support'])
            self.assertEqual(functions['effective_support_manifest'],actual['effective_support_manifest'])
            self.assertIn('for rel,pin in effective_support_manifest(binding,control_owner).items():',source)
            expected=dict(RECORD['daily_support_sha256']);expected['executor/account_native_client.py']=M.CLIENT['sha256']
            self.assertEqual(M.effective_support(s,RECORD),expected)
            self.assertEqual(RECORD['daily_support_sha256']['executor/account_native_client.py'],M.FILES['client'][1]['sha256'])

    def test_original_loaded_provenance_is_not_accepted_as_effective_code_proof(self):
        with fixture()as(s,b,p,check),patch.object(M,'load_optional',return_value=(policy(),M.encoded(policy()))):
            loaded=json.loads(ORIGINAL['control']['loaded_runtime.json']['original_text'])
            with self.assertRaises(Exception):M.verify_loaded(s,RECORD,loaded)
            loaded['effective_execution_code']=M.expected_receipt(s,RECORD)
            M.verify_loaded(s,RECORD,loaded)
            loaded['effective_execution_code']['support_sha256']['executor/account_native_client.py']='0'*64
            with self.assertRaises(Exception):M.verify_loaded(s,RECORD,loaded)

    def test_old_real_boot_requirement_and_warm_restriction_are_unchanged(self):
        source=(CONTROL/'executor/native_recovery_v1.py').read_text()
        self.assertIn("need(UUID.fullmatch(boot) and boot!=p['original_boot_id'],'different_real_boot_required')",source)
        self.assertIn("'native_warm_same_child_missing_no_start'",(CONTROL/'executor/freqtrade_native_supervisor.py').read_text().replace('"',"'"))
        self.assertEqual((CONTROL/'executor/keyless_test_incident_v1.py').read_bytes(),
                         historical('executor/keyless_test_incident_v1.py','a6babde6b9d024bfa3e2c1159babbbf4cf220715'))


class QuietTransaction(unittest.TestCase):
    def run_case(self, *, fail=None, active_parent=False, preexisting=False):
        with fixture()as(s,base,p,check),ExitStack()as stack:
            s.consumer._authoritative=lambda r:r
            gate={'run_id':M.RUN,'package_sha256':M.PACKAGE,'new_entries_allowed':False}
            snapshot={'trades':{'tables':{'trades':1}},'consumer':{'logical_sha256':'same'},'signals':{'absent':True}}
            plan={'unit':'qf-native-'+M.RUN+'.service','plan_sha256':'a'*64,'argv':['fixed-only']}
            sent=[];events=[]
            s._inspect=lambda unit:{'ActiveState':'active'if active_parent else'inactive','MainPID':'1'if active_parent else'0','ControlPID':'0'}
            stack.enter_context(patch.object(M,'_validated',return_value=p))
            stack.enter_context(patch.object(M,'_slot',side_effect=lambda s:ExitStack()))
            stack.enter_context(patch.object(M,'_parent_quiet',side_effect=Exception('parent active')if active_parent else None))
            stack.enter_context(patch.object(Path,'read_text',return_value=M.BOOT))
            stack.enter_context(patch.object(N,'_read',side_effect=lambda path,*a,**k:M.encoded(gate)if Path(path).name=='entry_gate.json'else M.encoded(CFG)))
            stack.enter_context(patch.object(R,'_quiet'))
            stack.enter_context(patch.object(R,'state_snapshot',return_value=snapshot))
            def publish(path,raw):
                events.append('policy');path.write_bytes(raw)
            stack.enter_context(patch.object(M,'_publish_policy',side_effect=publish))
            stack.enter_context(patch.object(M,'read',side_effect=lambda path,*a,**k:Path(path).read_bytes()))
            stack.enter_context(patch.object(R,'verify_restored_mounts',return_value={'same_backing':True}))
            stack.enter_context(patch.object(R,'configuration_policy',return_value={}))
            def proof(*a):
                events.append('proof')
                if fail=='proof':raise Exception('proof failed')
                return s.limits,{'same':'proof'},plan
            stack.enter_context(patch.object(R,'_fresh_proof',side_effect=proof))
            stack.enter_context(patch.object(R,'_cas_configuration',side_effect=lambda *a:events.append('proof-CAS')))
            def start(*a):
                sent.append('one')
                if fail=='start':raise TimeoutError('unknown transport')
                return {'state':'STARTED_NOT_DRYRUN_ACCEPTED'}
            stack.enter_context(patch.object(R,'_start_reserved',side_effect=start))
            stack.enter_context(patch.object(M,'expected_receipt',return_value={'fixed':True}))
            if preexisting:(base/'control/native_effective_code_adoption_v1').mkdir()
            try:
                result=M.adopt_quiet_same_run(s,RECORD,M.encoded(p))
                self.assertNotIn('PASS',str(result))
            except Exception:
                if not(fail or active_parent or preexisting):raise
            work=base/'control/native_effective_code_adoption_v1'/M.BOOT
            intent=(work/'INTENT.json').exists()
            failed=(work/'FAILED_INSPECT_ONLY.json').exists()
            # A second same-boot call must never send again, regardless of the
            # first transport's outcome or result-file visibility.
            if intent:
                with self.assertRaises(Exception):M.adopt_quiet_same_run(s,RECORD,M.encoded(p))
                self.assertEqual(json.loads((work/'INTENT.json').read_bytes())['boot_id'],M.BOOT)
            return len(sent),events,intent,failed

    def test_known_quiet_path_one_send_and_observation_still_pending(self):
        sent,events,intent,failed=self.run_case()
        self.assertEqual((sent,events,intent,failed),(1,['policy','proof','proof-CAS'],True,False))

    def test_unknown_start_preserves_intent_never_resends(self):
        sent,events,intent,failed=self.run_case(fail='start')
        self.assertEqual((sent,intent,failed),(1,True,True))

    def test_failed_proof_does_not_start_and_old_ledger_is_retained(self):
        sent,events,intent,failed=self.run_case(fail='proof')
        self.assertEqual((sent,intent,failed),(0,True,True))

    def test_live_parent_or_preexisting_attempt_blocks_before_new_intent(self):
        self.assertEqual(self.run_case(active_parent=True)[::2],(0,False))
        self.assertEqual(self.run_case(preexisting=True)[::2],(0,False))


if __name__=='__main__':unittest.main(verbosity=2)
