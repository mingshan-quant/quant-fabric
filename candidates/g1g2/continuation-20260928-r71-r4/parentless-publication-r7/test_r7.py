"""Data-free tests: exact custody, null ancestry, ambiguity and replay."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import sys

HERE = Path(__file__).resolve().parent


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)+'\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(encoded(value).rstrip(b'\n'))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked(root, ref):
    p=(root/ref['path']).resolve(strict=True)
    p.relative_to(root.resolve())
    require(sha(p.read_bytes())==ref['sha256'], 'reference_hash')
    return p


def frozen(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes()==raw, 'frozen_conflict')
    else:
        path.write_bytes(raw)


def functions(file, names):
    nodes=[n for n in ast.parse(file.read_text()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names]
    env={'Path':Path,'json':json,'digest':digest,'sha':sha,'encoded':encoded,
         'load':lambda p:json.loads(p.read_bytes()),'checked':checked,'frozen':frozen,
         'require':require,'ref':lambda r:r,
         'read_reference':lambda r:checked(Path('/'),r).read_bytes()}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(file),'exec'),env)
    return env


class PublicationOriginTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.out=self.root/'out';self.out.mkdir()
        self.pub=functions(HERE/'candidate/research_development_publication.py',
            {'ProposalInputError','template_for_parent','parent_context'})
        self.mat=functions(HERE/'candidate/research_development_materializer.py',{'_validate_parent_origin'})
        def ref(name,value):
            p=self.root/name;frozen(p,encoded(value));return {'path':name,'sha256':sha(p.read_bytes())}
        self.ref=ref
        self.contract=ref('contract.json',{'type':'fixture'})
        bundle=ref('11_packages/research_artifacts/bundle.zip',{'bars':'synthetic'})
        self.manifest=ref('11_packages/research_artifacts/manifest.json',{'scope':'synthetic'})
        ref('11_packages/metadata.json',{'scope':'synthetic'})
        registry=ref('registry.json',{'entries':[]})
        dsl=ref('dsl.py',{'fixture':True})
        self.params={'candidate_contract_path':self.contract['path'],'strategy_contract_sha256':self.contract['sha256'],
            'research_input_artifact':{'bundle_sha256':bundle['sha256'],'manifest_url':'/manifest.json','bundle_url':'/bundle.zip'},
            'deterministic_validator_metadata':{'bundle_filename':'metadata.json'}}
        task=ref('template.task.json',{'params':self.params})
        self.proof={'descriptor':{'source_inputs':{'task':task,'bundle':bundle,'manifest':self.manifest}}}
        self.policy={'template':ref('base.json',{'materializer':{'dsl_source':dsl}}),
                     'worker_identity':{'version':'test'}}
        self.request={'context':{'parent_trial':None,'parent_lineage':None},'task':{'task_id':'fixture-idea-01'},
                      'predecessor_program':ref('old.json',{'trials':[]})}
        self.request['context_sha256']=digest(self.request['context'])
        self.proposal={'experiment_kind':'MECHANISM','parent_lineage':None,'execution_key':'a'*64}
        self.producer=types.SimpleNamespace(CONTRACT_REGISTRY=self.root/registry['path'])
        stub=types.ModuleType('research_development_material_reopen')
        stub.verify_initial_context=lambda *args:copy.deepcopy(self.proof)
        self.patch=patch.dict(sys.modules,{'research_development_material_reopen':stub});self.patch.start();self.addCleanup(self.patch.stop)
        frozen(self.out/'request.json',encoded(self.request))

    def build(self):
        return self.pub['template_for_parent'](self.root,self.policy,self.request,self.out,self.producer)

    def origin(self):
        t=self.build();return t,self.pub['parent_context'](self.root,self.request,self.proposal,t)

    def test_01_parentless_uses_frozen_material_not_previous_trial(self):
        t,p=self.origin();self.assertIsNone(p['parent_lineage']);self.assertEqual(p['parent_candidate_ids'],[])
        self.assertFalse(p['research_origin']['template_is_economic_parent'])
        self.assertEqual(t['contract']['sha256'],self.contract['sha256'])
        self.mat['_validate_parent_origin'](p,self.proposal,t,{'research_root':str(self.root)},self.params)

    def test_02_replay_is_byte_identical(self):
        one=self.build();files={p.name:p.read_bytes() for p in self.out.iterdir()};two=self.build()
        self.assertEqual(one,two);self.assertEqual(files,{p.name:p.read_bytes() for p in self.out.iterdir()})

    def test_03_source_mutation_fails(self):
        (self.root/'template.task.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'reference_hash'):self.build()

    def test_04_wrong_material_bundle_fails(self):
        self.proof['descriptor']['source_inputs']['bundle']['sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'bundle_mismatch'):self.build()

    def test_05_replication_cannot_be_parentless(self):
        self.proposal['experiment_kind']='REPLICATION'
        with self.assertRaisesRegex(ValueError,'parent_required'):self.origin()

    def test_06_declared_parent_cannot_be_silently_dropped(self):
        self.proposal['parent_lineage']='old'
        with self.assertRaisesRegex(ValueError,'identity_conflict'):self.origin()

    def test_07_missing_explicit_parent_is_not_stopiteration(self):
        self.request['context']['parent_trial']='absent'
        with self.assertRaisesRegex(ValueError,'missing_or_ambiguous'):self.build()

    def test_08_duplicate_explicit_parent_fails(self):
        self.request['context']['parent_trial']='x'
        self.request['predecessor_program']=self.ref('ambiguous.json',{'trials':[{'trial_id':'x'},{'trial_id':'x'}]})
        with self.assertRaisesRegex(ValueError,'missing_or_ambiguous'):self.build()

    def test_09_origin_request_mutation_fails(self):
        t,p=self.origin();(self.out/'request.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'reference_hash'):
            self.mat['_validate_parent_origin'](p,self.proposal,t,{'research_root':str(self.root)},self.params)

    def test_10_origin_context_mismatch_fails(self):
        t,p=self.origin();p['research_origin']['context_sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'request_binding'):
            self.mat['_validate_parent_origin'](p,self.proposal,t,{'research_root':str(self.root)},self.params)

    def test_11_origin_template_mismatch_fails(self):
        t,p=self.origin();p['research_origin']['template_task_sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'template_binding'):
            self.mat['_validate_parent_origin'](p,self.proposal,t,{'research_root':str(self.root)},self.params)

    def test_12_unversioned_empty_lineage_fails(self):
        t,p=self.origin();p.pop('research_origin')
        with self.assertRaisesRegex(ValueError,'origin_required'):
            self.mat['_validate_parent_origin'](p,self.proposal,t,{'research_root':str(self.root)},self.params)

    def test_13_legacy_parent_path_preserved(self):
        self.mat['_validate_parent_origin']({'parent_lineage':'old','parent_candidate_ids':['c']},
            {'experiment_kind':'REPLICATION'}, {}, {}, {})

    def test_14_legacy_parent_needs_candidate(self):
        with self.assertRaisesRegex(ValueError,'parent_lineage_required'):
            self.mat['_validate_parent_origin']({'parent_lineage':'old','parent_candidate_ids':[]},
                {'experiment_kind':'REPLICATION'}, {}, {}, {})


if __name__=='__main__':unittest.main(verbosity=2)
