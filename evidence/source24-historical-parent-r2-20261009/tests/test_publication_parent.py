"""Bounded synthetic publication/CAS tests. No governance or economic acceptance.

python -I -B tests/test_publication_parent.py
Real publisher, template adapter and materializer parent-origin check; explicit
controller/producer/renderer doubles and /tmp sources. No engine/model/Worker.
"""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/'candidate'),str(HERE/'deps'),str(HERE)]
import research_development_supply as supply
import research_development_publication as publication
import research_development_materializer as materializer
from synthetic_historical_fixture import Fixture

spec=importlib.util.spec_from_file_location('legacy_publication',HERE/'deps/research_development_publication.py')
legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)


class PublicationParent(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-parent-publication-synthetic-')
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.f=Fixture(self.root)
        self.f.params.update(mechanism_lineage_id='mechanism_'+('c'*20),
            mechanism_family_lineage_sha256='c'*64,
            research_input_artifact={'manifest_url':'SYNTHETIC/manifest.json','bundle_url':'SYNTHETIC/bundle.zip'},
            deterministic_validator_metadata={'bundle_filename':'synthetic-metadata.zip'})
        self.f.taskref=self.f.put(self.f.taskref['path'],self.f.task)
        self.f.parent['trials'][0]['task_payload_sha256']=self.f.taskref['sha256']
        self.f.parentref=self.f.put(self.f.parentref['path'],self.f.parent)
        self.f.registry={'schema_version':'governed_research_program_registry_v1',
            'programs':[{**self.f.latestref,'enabled':True},{**self.f.parentref,'enabled':False}]}
        self.f.put(str(supply.REGISTRY),self.f.registry)
        self.f.descriptor.update(parent_program=self.f.parentref,parent_task=self.f.taskref)
        self.f.refresh()
        self.f.policy['budget']['max_economic_executions']=1
        self.renderer=self.f.put('10_scripts/SYNTHETIC-renderer.py',{'inert':True})
        self.f.policy['template']=self.f.put('11_packages/research_supply/new/template.json',
            {'materializer':{'dsl_source':self.renderer}})
        self.directory=self.root/'11_packages/research_supply/new/rounds/002'
        self.directory.mkdir(parents=True)
        self.meta={'schema_version':'SYNTHETIC_METADATA','contract_hash_algorithm':'SYNTHETIC','entries':[]}
        self.meta_ref=self.f.put('synthetic-metadata-registry.json',self.meta)
        self.f.put('11_packages/research_artifacts/manifest.json',{'synthetic':True})
        self.f.put('11_packages/research_artifacts/bundle.zip',{'synthetic':True})
        self.f.put('11_packages/synthetic-metadata.zip',{'synthetic':True})
        self.producer=types.SimpleNamespace(CONTRACT_REGISTRY=self.root/self.meta_ref['path'],
            LOCK_PATH=self.root/'14_ledgers/.SYNTHETIC-metadata.lock',
            CONTRACT_REGISTRY_SCHEMA='SYNTHETIC_METADATA',CONTRACT_HASH_ALGORITHM='SYNTHETIC')
        self.f.controller.validate_program=lambda *args:None
        self.f.controller.load=supply.load
        self.migration=types.ModuleType('research_supply_migration')
        self.migration.renderer_reference=lambda *args:copy.deepcopy(self.renderer)
        self.mocks=patch.dict(sys.modules,{'research_program_controller':self.f.controller,
            'research_program_review':self.f.review,'research_supply_migration':self.migration})
        self.mocks.start();self.addCleanup(self.mocks.stop)
        self.context=self.f.material(self.f.context())
        self.request={'schema_version':'SYNTHETIC_REQUEST','context':self.context,
            'context_sha256':supply.digest(self.context),'sequence':2,
            'policy_sha256':supply.digest(self.f.policy),'task':{'task_id':'SYNTHETIC-idea'},
            'predecessor_program':copy.deepcopy(self.f.registry['programs'][0])}
        self.proposal={'experiment_kind':'MECHANISM_IMPROVEMENT','parent_lineage':'c'*64}

    def template(self):
        return publication.template_for_parent(self.root,self.f.policy,self.request,self.directory,self.producer)

    def package(self):
        scope=self.directory/'materialized'
        def put(path,value):
            raw=supply.encoded(value);p=scope/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
            return {'path':path,'sha256':supply.sha(raw)}
        program=put('11_packages/research_programs/SYNTHETIC-new/program.json',
            {'program_id':'SYNTHETIC-new','trials':[]})
        meta=put('11_packages/research_programs/SYNTHETIC-new/metadata.json',self.meta)
        return {'program':program,'files':[program,meta],'metadata_registry':meta,'manifest_sha256':'f'*64}

    def transact(self,package=None,validate=None):
        return publication.publish_transaction(self.root,self.directory,self.request,
            package or self.package(),self.f.controller,self.producer,
            validate=validate or (lambda *args:{'semantic_admission':'PASS','fixture_only':True}),
            policy=self.f.policy)

    def test_positive_economic_preflight_uses_actual_new_publisher(self):
        supply.historical_parent_publication_preflight(self.f.policy,self.context)
        self.assertEqual(supply.sha(Path(publication.__file__).read_bytes()),supply.HISTORICAL_PUBLICATION_SHA256)

    def test_stale_publisher_and_marker_only_are_rejected(self):
        for module in (legacy,types.SimpleNamespace(__file__=legacy.__file__,
                PARENT_REFERENCE_CONTRACT=publication.PARENT_REFERENCE_CONTRACT)):
            with self.subTest(module=type(module).__name__),patch.dict(sys.modules,{'research_development_publication':module}):
                with self.assertRaisesRegex(ValueError,'publication_consumer_contract_required'):
                    supply.historical_parent_publication_preflight(self.f.policy,self.context)

    def test_economic_parent_reads_history_and_materializer_accepts_its_identity(self):
        template=self.template()
        parent=publication.parent_context(self.root,self.request,self.proposal,template)
        self.assertEqual(parent['parent_candidate_ids'],['synthetic-parent'])
        self.assertEqual(parent['parent_lineage'],'c'*64)
        self.assertEqual(parent['mechanism_lineage_id'],'mechanism_'+('c'*20))
        task=supply.load(Path(template['task']['path']))
        materializer._validate_parent_origin(parent,self.proposal,template,self.f.policy,task['params'])
        self.assertEqual(parent['semantic_lineage_sha256'],task['params']['semantic_lineage_sha256'])
        self.assertEqual(self.request['predecessor_program'],self.f.registry['programs'][0])

    def test_parent_template_retains_source_market_costs(self):
        template=self.template();task=supply.load(Path(template['task']['path']))
        expected=copy.deepcopy(self.f.task)
        expected['require_worker_version']=self.f.policy['worker_identity']['version']
        expected['params'].update(require_cashflow_worker_identity=self.f.policy['worker_identity'],
            require_worker_version=self.f.policy['worker_identity']['version'])
        self.assertEqual(task,expected)
        self.assertEqual(supply.load(self.root/self.f.taskref['path']),self.f.task)
        self.assertEqual(template['contract']['sha256'],self.f.contractref['sha256'])

    def test_matching_cache_is_idempotent(self):
        first=self.template();before={p.name:p.read_bytes() for p in self.directory.iterdir() if p.is_file()}
        self.assertEqual(first,self.template())
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.directory.iterdir() if p.is_file()})

    def test_cache_custody_bound_to_request_and_selected_parent(self):
        self.template();before=(self.directory/'materializer-template.json').read_bytes()
        self.request['context']['previous_proposals'][0]['status']='SYNTHETIC changed request'
        self.request['context_sha256']=supply.digest(self.request['context'])
        with self.assertRaisesRegex(ValueError,'historical_cached_custody_mismatch'):self.template()
        self.assertEqual(before,(self.directory/'materializer-template.json').read_bytes())

    def test_cache_cannot_repin_changed_compatible_task(self):
        self.template();path=self.directory/'compatible-parent-template.task.json'
        task=supply.load(path);task['params']['cost_model']['fee_per_side']=0
        path.write_bytes(supply.encoded(task))
        result=supply.load(self.directory/'materializer-template.json')
        result['task']['sha256']=supply.sha(path.read_bytes())
        (self.directory/'materializer-template.json').write_bytes(supply.encoded(result))
        with self.assertRaisesRegex(ValueError,'historical_cached_custody_mismatch'):self.template()
        self.assertEqual(supply.load(path)['params']['cost_model']['fee_per_side'],0)

    def test_changed_selected_task_is_rejected(self):
        (self.root/self.f.taskref['path']).write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'reference_drift'):self.template()

    def test_declared_relation_mismatch_is_proposal_error(self):
        template=self.template()
        with self.assertRaisesRegex(publication.ProposalInputError,'proposal_relation'):
            publication.parent_context(self.root,self.request,{'experiment_kind':'MECHANISM','parent_lineage':'c'*64},template)

    def test_context_hash_and_forged_parent_are_rejected(self):
        self.request['context']['historical_parent']['parent_program']=self.f.latestref
        with self.assertRaisesRegex(ValueError,'historical_publication_context'):
            publication.economic_parent_reference(self.root,self.request)
        self.request['context_sha256']=supply.digest(self.request['context'])
        with self.assertRaisesRegex(ValueError,'historical_publication_relation'):
            publication.economic_parent_reference(self.root,self.request)

    def test_actual_transaction_cas_latest_not_history_and_replay_no_dispatch(self):
        package=self.package();before=(self.root/supply.REGISTRY).read_bytes()
        result=self.transact(package)
        registry=supply.load(self.root/supply.REGISTRY)
        self.assertEqual(result['status'],'PUBLISHED')
        self.assertEqual(sum(r.get('enabled') is True for r in registry['programs']),1)
        self.assertFalse(registry['programs'][0]['enabled'])
        self.assertFalse(registry['programs'][1]['enabled'])
        self.assertEqual(result['economic_parent_program'],self.f.parentref)
        self.assertEqual((self.directory/'program-registry.preimage.json').read_bytes(),before)
        self.assertEqual(result['registry_before_sha256'],supply.sha(before))
        after=(self.root/supply.REGISTRY).read_bytes()
        with patch.object(self.f.controller,'program_runtime',side_effect=AssertionError('replay must not schedule')):
            self.assertEqual(result,self.transact(package))
        self.assertEqual(after,(self.root/supply.REGISTRY).read_bytes())

    def test_cas_rejects_history_as_preimage(self):
        before=(self.root/supply.REGISTRY).read_bytes()
        with self.assertRaisesRegex(ValueError,'previous_owner_changed'):
            publication.successor_registry(before,{**self.f.parentref,'enabled':True},
                {'path':'11_packages/new.json','sha256':'1'*64})
        self.assertEqual(before,(self.root/supply.REGISTRY).read_bytes())

    def test_final_validation_callback_source_drift_is_held_before_cas(self):
        before=(self.root/supply.REGISTRY).read_bytes()
        def changed(*args):
            (self.root/self.f.taskref['path']).write_bytes(b'{}')
            return {'semantic_admission':'PASS','fixture_only':True}
        with self.assertRaisesRegex(ValueError,'reference_drift'):self.transact(validate=changed)
        self.assertEqual(before,(self.root/supply.REGISTRY).read_bytes())
        self.assertFalse((self.directory/'publication.json').exists())
        self.assertEqual((self.root/self.f.taskref['path']).read_bytes(),b'{}')

    def test_foreign_latest_write_is_preserved(self):
        changed_registry=copy.deepcopy(self.f.registry);changed_registry['foreign']='SYNTHETIC concurrent write'
        def changed(*args):
            (self.root/supply.REGISTRY).write_bytes(supply.encoded(changed_registry))
            return {'semantic_admission':'PASS','fixture_only':True}
        with self.assertRaisesRegex(ValueError,'registry_drift'):self.transact(validate=changed)
        self.assertEqual(supply.load(self.root/supply.REGISTRY),changed_registry)
        self.assertFalse((self.directory/'publication.json').exists())

    def test_recovery_plan_binds_exact_historical_context(self):
        result=self.transact()
        self.request['context']['previous_proposals'].append({'status':'SYNTHETIC changed lessons'})
        self.request['context_sha256']=supply.digest(self.request['context'])
        with self.assertRaisesRegex(ValueError,'recovery_hash_or_request'):
            publication.checked_publication_plan(self.directory,self.request,result['program'])
        self.assertEqual(supply.load(self.directory/'publication.json'),result)

    def test_no_selection_legacy_parent_and_cas_bytes_exact(self):
        template={'task':{'path':str(self.root/self.f.taskref['path'])}}
        request={'context':{'parent_trial':'SYNTHETIC-trial','parent_lineage':'c'*64,
            'parent_evidence_refs':[self.f.evref]},'predecessor_program':self.f.parentref}
        self.assertEqual(supply.encoded(publication.parent_context(self.root,request,self.proposal,template)),
                         supply.encoded(legacy.parent_context(self.root,request,self.proposal,template)))
        before=(self.root/supply.REGISTRY).read_bytes()
        new={'path':'11_packages/SYNTHETIC-next.json','sha256':'2'*64}
        self.assertEqual(publication.successor_registry(before,self.f.registry['programs'][0],new),
                         legacy.successor_registry(before,self.f.registry['programs'][0],new))
        self.assertEqual(publication.historical_plan_binding(request),{})


if __name__=='__main__':unittest.main(verbosity=2)
