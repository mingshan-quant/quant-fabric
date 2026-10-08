"""Author replay of fixed Main F3 cases 05/06/15; not independent acceptance."""
from pathlib import Path
import importlib.util
import json
import sys
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('f3_owned_fixture',HERE/'test_f3.py')
f3=importlib.util.module_from_spec(spec);spec.loader.exec_module(f3)
b=f3.b
ACTUAL=Path('/workspace/source-namespace-compat-r2-20261008/actual-sources')
REFERENCES=Path('/workspace/source-namespace-compat-r2-20261008/delivery/ACTUAL_REFERENCE_PINS.json')
RESULTS=[]

class ExactFinalCallbackTests(unittest.TestCase):
    def setUp(self):
        self.fixture=b.SuccessorTests('test_whole40_and_current20_with_real_execution_records')
        self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        c=self.c=self.fixture.c
        expected={row['name']:row['sha256'] for row in json.loads(REFERENCES.read_text())['files']}
        for name in c.pins:
            raw=(b.t.SOURCE/name).read_bytes() if name in {'research_supply_migration.py','research_supply_versions.py'} else (ACTUAL/name).read_bytes()
            if name!='research_supply_migration.py':self.assertEqual(b.t.sha(raw),expected[name])
            (c.sources/name).write_bytes(raw);c.pins[name]=b.t.sha(raw)
        for name in c.names:
            raw=(b.OLD/'live-preimages'/name).read_bytes() if name in {'research_supply_migration.py','research_supply_versions.py'} else b'SYNTHETIC_CANONICAL_PREDECESSOR_ONLY=True\n' if name in {'research_consumer_bootstrap.py','research_program_controller.py'} else (ACTUAL/name).read_bytes()
            (c.root/'10_scripts'/name).write_bytes(raw);c.current[name]=b.t.sha(raw)
            c.original[name]=b.t.sha(raw+b'# synthetic prior replacement\n') if name in c.M.INITIAL_TRANSPORT_CHANGED else c.current[name]
        for key in c.M.DESCRIPTORS:
            c.policy[key]=c.put('old-'+key+'.json',c.desc(key,c.original))
            c.base['replacement_descriptors'][key]=c.put('base-'+key+'.json',c.desc(key,c.current))
            c.overlay['replacement_descriptors'][key]=c.put('namespace-'+key+'.json',c.desc(key,c.pins))
        c.policy_ref=c.put('policy.json',c.policy)
        c.base.update(policy=dict(c.policy_ref,bytes=len(b.t.encoded(c.policy))),original_descriptors={key:c.policy[key] for key in c.M.DESCRIPTORS},original_source_pins=c.original,replacement_source_pins=c.current)
        ref=c.base['prior_rejection']['request'];request=json.loads((c.root/ref['path']).read_text());request['policy_sha256']=b.t.digest(c.policy)
        c.base['prior_rejection']['request']=c.put(ref['path'],request)
        c.base_ref=c.put('base-migration.json',dict(schema_version=c.M.INITIAL_TRANSPORT_SCHEMA,scope=c.base,acceptance=c.base_accept))
        c.pointer.update(c.policy_ref);c.pointer['consumer_migration']=c.base_ref
        c.overlay.update(policy=c.base['policy'],base_migration=c.base_ref,base_scope_sha256=b.t.sha(b.t.encoded(c.base)))
        c.overlay['loader']['sha256']=c.pins['research_supply_migration.py'];c.save_overlay()

    def replay(self,case,path,occurrence):
        c=self.c;f=self.fixture;f.prepare();events=[];count=0;fired=[]
        target=c.root/path if case=='05' else c.sources/path
        raw=target.read_bytes()
        def signed(origin):
            def callback(root,ref,scope):
                nonlocal count
                self.assertEqual(scope,c.base if ref==c.base_accept else c.overlay if ref==c.new_accept else None)
                events.append([origin,ref['path']])
                if origin=='mapped' and ref==c.new_accept:
                    count+=1
                    if count==occurrence:
                        target.write_bytes(raw+b'# fixed Main F3 callback simulation\n');fired.append(True)
                return {'SYNTHETIC_NOT_ACCEPTANCE':True}
            return callback
        with f.authority(),patch.object(c.M,'signed_receipt',side_effect=signed('mapped')),patch.object(f.boot,'signed_receipt',side_effect=signed('seed')):
            with self.assertRaisesRegex(ValueError,'namespace_snapshot_changed') as caught:
                c.M.resolve(c.root,c.policy)
        self.assertEqual(fired,[True])
        RESULTS.append(dict(case=case,mapped_new_receipts=count,receipts=events,outcome='REJECTED_BEFORE_VERIFIED_RETURN',error=str(caught.exception),actual_namespace_bodies=40,canonical_policy_predecessor_fixture=True,real_signed_acceptance=False))

    def test_05_canonical24_first_mapped_new_receipt(self):
        self.replay('05','10_scripts/active_root_contract.py',1)

    def test_06_namespace_final_mapped_new_receipt(self):
        self.replay('06','qf_process_scope.py',2)

    def test_15_shared_final_mapped_new_receipt(self):
        self.replay('15','freqtrade-cost-v2/qf_native_cashflow_v2.py',2)

def audit(event,args):
    if event.startswith('socket.') or event in {'subprocess.Popen','os.system','sqlite3.connect'}:
        raise RuntimeError('f3_replay_forbidden_effect:'+event)

if __name__=='__main__':
    sys.addaudithook(audit)
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(ExactFinalCallbackTests)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    print(json.dumps(dict(main_evidence_commit='adc833f504b25ff645c730fec6da74796673df51',source_payload='45cd6b4ab47c58f1d70b7a6f7b610e08569a4124',candidate_migration_sha256='92e730c5e987ed7067de3154c818f4ba92419ce7738b5c90e34dd1083965fa00',observations=RESULTS,provider_calls=0,worker_calls=0,production_execution=False,runtime_trust_qualified=False,author_replay_not_independent_review=True),sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() else 2)
