"""Real NOT_ISSUED inputs, synthetic scope/receipt branches. Provider=0."""
import copy,hashlib,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/'candidate'),str(HERE/'deps')]
import research_material_projection as m
import research_proposal_interface as interface
import research_supply_migration as migration
import research_supply_versions as versions

class Material(unittest.TestCase):
    def setUp(self):
        self.p=json.loads((HERE/'inputs/policy.NOT_ISSUED.json').read_bytes())
        self.c=json.loads((HERE/'inputs/context.NOT_ISSUED.json').read_bytes())
        self.o=json.loads((HERE/'inputs/observations.json').read_bytes())
        self.grammar=interface.grammar(self.c['material_projection']['feature_scope'],
                                      expression_v3=True,prospective=True)
    def marker(self):
        return {'schema_version':m.FIRST_INITIAL_TRANSPORT,'sequence':1,
            'policy_id':self.p['policy_id'],'projection_reference':self.c['material_initial']['projection_reference'],
            'worker_identity':copy.deepcopy(self.p['worker_identity']),
            'research_profile_sha256':m.digest(self.p['research_profile']),
            'migration_scope_sha256':'a'*64,'runtime_manifest_sha256':'b'*64}
    def construct(self):
        self.c['initial_transport']=self.marker()
        return m.build_initial_material_request(self.p,1,self.c,self.o,self.grammar)
    def test_old_failures_preserved_no_faked_second_sequence(self):
        with self.assertRaisesRegex(ValueError,'initial_worker'):
            m.build_initial_material_request(self.p,1,self.c,self.o,self.grammar)
        with self.assertRaisesRegex(ValueError,'utf8=31216/27000:argv_utf16=34353/30000'):
            m.compose_material_request(self.p,1,self.c,self.o,self.grammar,
                self.c['material_projection'],self.c['material_initial']['projection_reference'],'material_initial')
    def test_complete_real_request_fits_and_restores_every_source_value(self):
        before=copy.deepcopy(self.c);task=self.construct();proof=m.request_transport_proof(task)
        self.assertEqual((proof['prompt_utf8_bytes'],proof['conservative_argv_utf16_units']),(26567,29656))
        visible=task['params']['input_artifact']['observations'][-1]['projection']
        self.assertEqual(m.encoded(m.reconstruct_first_grid(visible,self.c['material_projection'])),
                         m.encoded(before['material_projection']))
        self.assertEqual(len(visible['ohlcv']['rows']),120)
        self.assertEqual(len(visible['feature_materials'][0]['rows']),120)
        self.assertEqual(task['params']['input_artifact']['observations'][:-1],self.o)
        self.assertEqual(task['require_worker_version'],'1.1.23.163')
        self.assertEqual(task['params']['require_research_worker_identity'],self.p['worker_identity'])
        self.assertEqual(task['params']['supply_sequence'],1)
        self.assertEqual(self.c['previous_proposals'],[])
        self.assertNotIn('material_reuse_basis',self.c)
        self.assertIn(self.grammar,task['params']['research_request'])
    def test_first_marker_does_not_grant_acceptance(self):
        with patch.object(migration,'resolve',return_value=None):
            with self.assertRaisesRegex(ValueError,'transport_marker_binding'):
                self.c['initial_transport']=self.marker()
                migration.verify_initial_transport(Path('/SYNTHETIC'),self.p,1,self.c)
    def test_missing_and_mismatched_worker_profile_version_pins_reject(self):
        for path,value in [(('worker_identity','version'),'1.1.23.132'),
                           (('worker_identity','source_hash'),'BAD'),
                           (('research_profile','policy','max_requests'),2),
                           (('research_profile','policy','tools'),['shell']),
                           (('research_profile','completion_policy','thinking'),'enabled')]:
            original=copy.deepcopy(self.p);ref=self.p
            for key in path[:-1]:ref=ref[key]
            ref[path[-1]]=value
            with self.subTest(path=path),self.assertRaises(ValueError):self.construct()
            self.p=original
    def test_boolean_numeric_profile_and_marker_reject(self):
        self.p['research_profile']['policy']['max_requests']=True
        with self.assertRaisesRegex(ValueError,'first_worker_profile'):self.construct()
        self.p['research_profile']['policy']['max_requests']=1
        self.c['initial_transport']=self.marker();self.c['initial_transport']['sequence']=True
        with self.assertRaisesRegex(ValueError,'first_transport_identity'):
            m.first_initial_transport_enabled(self.p,1,self.c,'material_initial',
                self.c['material_initial']['projection_reference'])

    def test_unknown_profile_and_marker_cannot_opt_in(self):
        self.c['initial_transport']=self.marker();self.c['initial_transport']['schema_version']='UNKNOWN'
        with self.assertRaisesRegex(ValueError,'initial_transport_scope'):
            m.compose_material_request(self.p,1,self.c,self.o,self.grammar,
                self.c['material_projection'],self.c['material_initial']['projection_reference'],'material_initial')
    def test_prior_rejection_is_not_invented_or_reused_for_first(self):
        self.c['previous_proposals']=[{'SYNTHETIC':'not a grant'}]
        with self.assertRaisesRegex(ValueError,'first_transport_not_replayed_reuse'):self.construct()
    def test_lost_rows_values_clock_or_parent_source_reject(self):
        task=self.construct();visible=task['params']['input_artifact']['observations'][-1]['projection']
        for mutate in (lambda v:v['ohlcv']['rows'].pop(),
            lambda v:v['feature_materials'][0]['rows'].pop(),
            lambda v:v['ohlcv']['rows'][0].__setitem__(0,123.0),
            lambda v:v['transport_view']['timestamp_ms'].__setitem__('cadence_ms',1),
            lambda v:v['parent']['excerpts'][0].__setitem__('code','SYNTHETIC_DRIFT')):
            v=copy.deepcopy(visible);mutate(v)
            with self.assertRaises(ValueError):m.reconstruct_first_grid(v,self.c['material_projection'])
    def test_oversize_and_multibyte_still_fail_before_dispatch(self):
        for extra in ('x'*1000,'汉😀'*400):
            self.c['semantic_extra']=extra
            with self.assertRaisesRegex(ValueError,'prompt_resource_or_utf16_bound'):self.construct()
        self.assertEqual(m.MAX_PROMPT_UTF8,27000);self.assertEqual(m.MAX_ARGV_UTF16,30000)
    def test_old_worker_no_opt_in_bytes_equal_baseline(self):
        import importlib.util
        path=HERE/'baseline/research_material_projection.py'
        spec=importlib.util.spec_from_file_location('old_projection_fixed',path)
        old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
        self.p['worker_version']='1.1.23.132';self.p['worker_identity']['version']='1.1.23.132'
        # Larger original prompt remains rejected by both constructors, but the
        # full pre-guard legacy task bytes must remain exactly identical.
        with patch.object(m,'request_transport_proof'),patch.object(old,'request_transport_proof'):
            a=m.build_initial_material_request(self.p,1,self.c,self.o,self.grammar)
            b=old.build_initial_material_request(self.p,1,self.c,self.o,self.grammar)
        self.assertEqual(m.encoded(a),old.encoded(b))

class Loading(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-first24-SYNTHETIC-')
        self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.p=json.loads((HERE/'inputs/policy.NOT_ISSUED.json').read_bytes())
        self.c=json.loads((HERE/'inputs/context.NOT_ISSUED.json').read_bytes())
        self.calls=[];self.imports=[]
        def put(name,v):
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True)
            raw=m.encoded(v);p.write_bytes(raw);return {'path':name,'sha256':m.sha(raw)}
        self.put=put
        self.p['material_contract']=put('old-material.json',{'sources':[],'schema_version':'SYNTHETIC'})
        self.p['consumer_version']=put('old-consumer.json',{'sources':[],'version':'SYNTHETIC'})
        self.p['proposal_interface']=put('old-interface.json',{'sources':[],'schema_version':'SYNTHETIC'})
        names=sorted(migration.INITIAL_TRANSPORT_CHANGED)+['synthetic_retained_%02d.py'%i for i in range(21)]
        self.original={};self.replacement={}
        for name in names:
            p=self.root/'10_scripts'/name;p.parent.mkdir(exist_ok=True)
            p.write_bytes(('# SYNTHETIC source '+name+'\n').encode())
            self.replacement[name]=m.sha(p.read_bytes())
            self.original[name]='0'*64 if name in migration.INITIAL_TRANSPORT_CHANGED else self.replacement[name]
        base={'schema_version':migration.INITIAL_TRANSPORT_SCHEMA,
              'scope':{'schema_version':migration.INITIAL_TRANSPORT_SCHEMA,
                       'replacement_source_pins':self.original},
              'acceptance':put('old-receipt.json',{'synthetic_not_acceptance':True})}
        worker=put('worker-binding.json',{'worker_identity':self.p['worker_identity'],
            'research_profile':self.p['research_profile'],
            'manifest_reference':put('worker-manifest.json',{'synthetic_not_live_manifest':True})})
        projection=put('projection.json',self.c['material_projection'])
        initial=put('initial.json',{'synthetic_only':True})
        pr=put('policy.json',self.p)
        self.scope={'schema_version':migration.FIRST_TRANSPORT_SCHEMA,'policy':pr,'policy_id':self.p['policy_id'],
            'original_descriptors':{k:self.p[k] for k in migration.DESCRIPTORS},
            'replacement_descriptors':{k:self.p[k] for k in migration.DESCRIPTORS},
            'original_source_pins':self.original,'replacement_source_pins':self.replacement,
            'effects':migration.EFFECTS,'base_migration':put('base.json',base),
            'first_initial_transport':{'schema_version':migration.FIRST_TRANSPORT_MARKER,
                'sequence':1,'policy_id':self.p['policy_id'],'projection_reference':projection,
                'initial_descriptor_reference':initial,'worker_qualification':worker}}
        self.wrapper={'schema_version':migration.FIRST_TRANSPORT_SCHEMA,'scope':self.scope,
            'acceptance':put('new-receipt.json',{'synthetic_not_acceptance':True})}
        self.pointer={'enabled':True,**pr,migration.KEY:put('wrapper.json',self.wrapper)}
        put('09_configs/research_programs_v1.json',{'development_supply':self.pointer})
        def receipt(root,ref,scope):
            self.calls.append(ref);return {'manifest_sha256':'f'*64}
        self.receipt=receipt
        def imported(name):
            self.imports.append(name)
            assert len(self.calls)>=2,'import before applicable receipts'
            path=self.root/'10_scripts'/(name+'.py')
            return types.SimpleNamespace(__file__=str(path),_QF_VERIFIED_SOURCE_SHA=self.replacement[name+'.py'])
        self.imported=imported
    def resolve(self):
        with patch.object(migration,'signed_receipt',side_effect=self.receipt),\
             patch.object(migration.importlib,'import_module',side_effect=self.imported):
            return migration.resolve(self.root,self.p)
    def change_scope(self):
        self.pointer[migration.KEY]=self.put('wrapper.json',self.wrapper)
        self.put('09_configs/research_programs_v1.json',{'development_supply':self.pointer})
    def test_scope_definition_needs_no_future_signature_and_does_not_make_one(self):
        cap=self.scope['first_initial_transport']
        value=migration.first_transport_scope_definition(self.scope['policy'],self.p,
            self.scope['base_migration'],migration.reference(self.root,self.scope['base_migration']),
            self.scope['replacement_descriptors'],{k:self.replacement[k] for k in migration.INITIAL_TRANSPORT_CHANGED},
            cap['projection_reference'],cap['initial_descriptor_reference'],cap['worker_qualification'])
        self.assertEqual(value,self.scope)
        self.assertNotIn('acceptance',value)
        self.assertFalse(value['effects']['new_allocation'])

    def test_explicit_parent_epoch_retains_24_and_first_delta_only_three(self):
        # Synthetic parser/receipt branch only; no genuine acceptance is claimed.
        oldref=self.scope['base_migration'];old=migration.reference(self.root,oldref)
        # The first replacement supply has a distinct parent-only predecessor.
        before=copy.deepcopy(old)
        before['scope']['replacement_source_pins']['research_development_supply.py']='1'*64
        before['scope']['replacement_source_pins']['research_development_publication.py']='2'*64
        # Add publication to the actual24 synthetic closure by replacing one retained name.
        replaced='synthetic_retained_20.py'
        for pins in (self.original,self.replacement):
            pins['research_development_publication.py']=pins.pop(replaced)
        self.original['research_development_supply.py']='3'*64
        # The parent-only epoch changes supply+publication, then first transport
        # changes supply+projection+migration relative to that independently accepted epoch.
        before['scope']['replacement_source_pins']=dict(self.original)
        before['scope']['replacement_source_pins']['research_development_supply.py']='1'*64
        before['scope']['replacement_source_pins']['research_development_publication.py']='2'*64
        oldref=self.put('previous-v4.json',before)
        epoch=migration.historical_parent_source_epoch_definition(oldref,before,{
            'research_development_supply.py':self.original['research_development_supply.py'],
            'research_development_publication.py':self.original['research_development_publication.py']})
        base={'schema_version':migration.PARENT_SOURCE_EPOCH,'scope':epoch,
              'acceptance':self.put('parent-receipt.json',{'synthetic_not_acceptance':True})}
        self.scope['base_migration']=self.put('parent-base.json',base)
        (self.root/'10_scripts/research_development_publication.py').write_bytes(
            (self.root/'10_scripts'/replaced).read_bytes())
        self.change_scope()
        result=self.resolve()
        self.assertEqual(len(result['replacement_source_pins']),24)
        self.assertEqual(len(self.calls),3)
        self.assertEqual({k for k in self.original if self.original[k]!=self.replacement[k]},
                         set(migration.INITIAL_TRANSPORT_CHANGED))
        self.assertNotIn('acceptance',epoch)

    def test_real_resolve_interface_pins_and_receipts_precede_imports(self):
        self.assertEqual(self.resolve(),self.scope);self.assertEqual(len(self.imports),24)
    def test_nonaccepted_receipt_stops_before_import(self):
        self.receipt=lambda *args:(_ for _ in ()).throw(ValueError('SYNTHETIC_NOT_ACCEPTED'))
        with self.assertRaisesRegex(ValueError,'SYNTHETIC_NOT_ACCEPTED'):self.resolve()
        self.assertEqual(self.imports,[])
    def test_24_count_and_exact_three_replacement_scope_reject(self):
        self.scope['replacement_source_pins']['synthetic_retained_00.py']='f'*64;self.change_scope()
        with self.assertRaisesRegex(ValueError,'first_exact_source24_three'):self.resolve()
        self.assertEqual(self.imports,[])
    def test_pre_signature_pin_drift_cannot_import(self):
        (self.root/'10_scripts/research_material_projection.py').write_bytes(b'# drift')
        with self.assertRaisesRegex(ValueError,'first_source_before_import'):self.resolve()
        self.assertEqual(self.calls,[]);self.assertEqual(self.imports,[])
    def test_signing_callback_late_drift_rejects_before_import(self):
        original=self.receipt
        def late(*args):
            v=original(*args)
            if len(self.calls)==2:(self.root/'10_scripts/research_development_supply.py').write_bytes(b'# late')
            return v
        self.receipt=late
        with self.assertRaisesRegex(ValueError,'first_late_byte_drift'):self.resolve()
        self.assertEqual(self.imports,[])
    def test_wrong_loaded_marker_fails(self):
        original=self.imported
        def wrong(name):
            value=original(name);value._QF_VERIFIED_SOURCE_SHA='0'*64;return value
        self.imported=wrong
        with self.assertRaisesRegex(ValueError,'first_loaded_source'):self.resolve()
    def runtime(self, *, qualified=True):
        proof=self.put('runtime-proof.json',{'status':'SOURCE24_FIRST_TRANSPORT_INTERFACE_PASS_NO_DISPATCH',
            'scope_sha256':migration.sha(migration.encoded(self.scope)),
            'replacement_source_pins':self.replacement,'dispatch':False,'paid_calls':0,'Worker_runs':0})
        self.targets=tuple(self.root/('synthetic-launcher-%d'%i) for i in range(4))
        for t in self.targets:t.write_bytes(b'# SYNTHETIC never run')
        deployment=self.put('deployment.json',{'status':'SOURCE24_FIRST_TRANSPORT_DEPLOYED_HELD',
            'scope_sha256':migration.sha(migration.encoded(self.scope)),
            'replacement_source_pins':self.replacement,
            'launcher_pins':{str(t):m.sha(t.read_bytes()) for t in self.targets}})
        self.runtime_ref=self.put('runtime.json',{'scope':'SOURCE24_FIRST_INITIAL_TRANSPORT_RUNTIME_V1',
            'registry_role':'CURRENT_FROZEN_DELIVERY','runtime_qualified':qualified,
            'initial_transport_admission_enabled':True,'policy':self.scope['policy'],
            'migration_acceptance':self.wrapper['acceptance'],'replacement_source_pins':self.replacement,
            'new_allocation':False,'economic_allocation':False,'runtime_proof':proof,'deployment':deployment})
        self.actor=self.put('runtime-receipt.json',{'synthetic_not_acceptance':True})
        self.pointer.update(initial_transport_admission_enabled=True,first_initial_transport_runtime=self.actor)
        self.put('09_configs/research_programs_v1.json',{'development_supply':self.pointer})
        original=self.receipt
        def receipt(root,ref,scope):
            result=original(root,ref,scope)
            if ref==self.actor:return {'manifest_path':str(self.root/self.runtime_ref['path']),
                                      'manifest_sha256':self.runtime_ref['sha256']}
            return result
        self.receipt=receipt
    def test_actual_first_marker_and_constructor_interfaces_without_dispatch(self):
        self.runtime()
        cap=self.scope['first_initial_transport']
        self.c['material_initial']['projection_reference']=cap['projection_reference']
        self.c['material_initial']['descriptor_reference']=cap['initial_descriptor_reference']
        with patch.object(migration,'signed_receipt',side_effect=self.receipt),\
             patch.object(migration.importlib,'import_module',side_effect=self.imported),\
             patch.object(migration,'transport_launcher_targets',return_value=self.targets):
            marker=migration.initial_transport_marker(self.root,self.p,1,self.c)
            self.c['initial_transport']=marker
            self.assertEqual(migration.verify_initial_transport(self.root,self.p,1,self.c),marker)
        task=m.build_initial_material_request(self.p,1,self.c,[],interface.grammar(
            self.c['material_projection']['feature_scope'],expression_v3=True,prospective=True))
        self.assertEqual(task['params']['supply_sequence'],1)
        self.assertEqual(marker['runtime_manifest_sha256'],self.runtime_ref['sha256'])
    def test_held_runtime_and_launcher_drift_remain_held(self):
        for mode in ('not_qualified','launcher_drift'):
            self.runtime(qualified=mode!='not_qualified')
            if mode=='launcher_drift':self.targets[0].write_bytes(b'# drift')
            with patch.object(migration,'signed_receipt',side_effect=self.receipt),\
                 patch.object(migration.importlib,'import_module',side_effect=self.imported),\
                 patch.object(migration,'transport_launcher_targets',return_value=self.targets):
                with self.subTest(mode=mode),self.assertRaises(ValueError):
                    migration.transport_admission(self.root,self.p,1)

    def test_migration_acceptance_cannot_be_runtime_admission(self):
        self.pointer['initial_transport_admission_enabled']=True
        self.pointer['first_initial_transport_runtime']=self.wrapper['acceptance']
        self.put('09_configs/research_programs_v1.json',{'development_supply':self.pointer})
        with patch.object(migration,'resolve',return_value=self.scope):
            with self.assertRaisesRegex(ValueError,'first_separate_runtime_acceptance'):
                migration.transport_admission(self.root,self.p,1)

if __name__=='__main__':unittest.main(verbosity=2)
