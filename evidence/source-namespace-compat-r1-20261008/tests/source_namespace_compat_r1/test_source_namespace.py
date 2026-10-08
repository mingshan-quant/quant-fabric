"""Synthetic parser/real-loader tests, never cryptographic or production acceptance.

Base Source60 authenticity and signed_receipt are mocked only in fixture success
branches. Real signed_receipt negative branches are tested separately.
"""
from contextlib import ExitStack
import copy
import argparse
import ast
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SOURCE=(HERE/'delivery/runtime/hub' if (HERE/'delivery').is_dir()
        else HERE.parents[1]/'runtime/hub')
PRE=HERE/'live-preimages'
SYS_NAMES=[]
MATH_FIXTURES=None

def sha(raw): return hashlib.sha256(raw).hexdigest()
def encoded(value): return (json.dumps(value,sort_keys=True,ensure_ascii=True,indent=2,allow_nan=False)+'\n').encode()
def digest(value): return sha(json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode())

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class NamespaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-source-namespace-test-')
        self.root=Path(self.tmp.name).resolve()
        self.modules=dict(sys.modules); self.meta=list(sys.meta_path)
        self.addCleanup(self.restore)
        self.addCleanup(self.tmp.cleanup)
        sys.modules['research_development_supply_contract']=types.SimpleNamespace(sha=sha,encoded=encoded,digest=digest)
        self.V=load('research_supply_versions',SOURCE/'research_supply_versions.py')
        sys.modules['research_supply_versions']=self.V
        self.M=load('research_supply_migration',SOURCE/'research_supply_migration.py')
        sys.modules['research_supply_migration']=self.M
        self.scope24=json.loads((HERE/'inputs/LIVE-SCOPE24.json').read_text())
        self.names=sorted(self.scope24['replacement_source_pins'])
        self.original={}; self.current={}
        for name in self.names:
            raw=((PRE/name).read_bytes() if name in ('research_supply_versions.py','research_supply_migration.py')
                 else (HERE/'fixtures'/name).read_bytes() if name=='research_development_supply_contract.py'
                 else b'SYNTHETIC_OFFLINE_ONLY=True\n')
            self.write('10_scripts/'+name,raw)
            self.current[name]=sha(raw)
            self.original[name]=sha(raw+b'# earlier synthetic source\n') if name in self.M.INITIAL_TRANSPORT_CHANGED else sha(raw)
        self.policy={'policy_id':'synthetic-namespace-offline','budget':{'max_proposals':2},
            **{key:self.put('old-'+key+'.json',self.desc(key,self.original)) for key in self.M.DESCRIPTORS}}
        self.policy_ref=self.put('policy.json',self.policy)
        base_desc={key:self.put('base-'+key+'.json',self.desc(key,self.current)) for key in self.M.DESCRIPTORS}
        context={}
        request={'sequence':1,'context':context,'context_sha256':digest(context),'policy_sha256':digest(self.policy),
            'task':{'task_id':self.policy['policy_id']+'-idea-01'}}
        prior='11_packages/research_supply/'+self.policy['policy_id']+'/requests/001/'
        self.base={'schema_version':self.M.INITIAL_TRANSPORT_SCHEMA,'policy':dict(self.policy_ref,bytes=len(encoded(self.policy))),
            'policy_id':self.policy['policy_id'],'original_descriptors':{k:self.policy[k] for k in self.M.DESCRIPTORS},
            'replacement_descriptors':base_desc,'original_source_pins':self.original,'replacement_source_pins':self.current,
            'effects':{**self.M.EFFECTS,'historical_negative_interpretation':'verified_format_rejected_semantic_abstention_v2'},
            'source_authority':{'SYNTHETIC_NOT_ACCEPTANCE':True},
            'prior_rejection':{'request':self.put(prior+'request.json',request),
                               'decision':self.put(prior+'decision.json',{'status':'PROPOSAL_REJECTED'})}}
        self.base_accept=self.put('base-acceptance.json',{'SYNTHETIC_PARSER_ONLY':True})
        self.base_ref=self.put('base-migration.json',{'schema_version':self.M.INITIAL_TRANSPORT_SCHEMA,
            'scope':self.base,'acceptance':self.base_accept})
        self.sources=self.root/'04_reports/fresh-readonly/10_scripts'
        self.sources.mkdir(parents=True)
        self.pins={}
        for name in sorted(set(self.names)|self.M.NAMESPACE_ADDITIONS):
            if name in ('research_supply_versions.py','research_supply_migration.py'):
                raw=(SOURCE/name).read_bytes()
            elif name=='research_consumer_bootstrap.py':
                raw=(HERE/'inputs/namespace_loader.py').read_bytes()
            elif name=='research_program_controller.py':
                raw=b'SYNTHETIC_READONLY_COST_CONTROLLER=True\n'
            elif name in self.current:
                raw=(self.root/'10_scripts'/name).read_bytes()
            else:
                raw=b'SYNTHETIC_EXTRA_SOURCE=True\n'
            (self.sources/name).write_bytes(raw); self.pins[name]=sha(raw)
        (self.sources/'freqtrade-cost-v2').mkdir()
        math=MATH_FIXTURES
        for relative in self.M.NAMESPACE_SHARED:
            (self.sources/relative).write_bytes((math/Path(relative).name).read_bytes())
        replacement={key:self.put('namespace-'+key+'.json',self.desc(key,self.pins)) for key in self.M.DESCRIPTORS}
        self.overlay={'schema_version':self.M.SOURCE_NAMESPACE_SCHEMA,'policy':self.base['policy'],
            'policy_id':self.policy['policy_id'],'base_migration':self.base_ref,
            'base_scope_sha256':sha(encoded(self.base)),'source_root':str(self.sources),
            'loader':{'path':str((self.sources/'research_consumer_bootstrap.py').relative_to(self.root)),
                      'sha256':self.pins['research_consumer_bootstrap.py']},
            'replacement_source_pins':self.pins,'shared_source_pins':self.M.NAMESPACE_SHARED,
            'replacement_descriptors':replacement,'effects':self.M.NAMESPACE_EFFECTS}
        self.new_accept=self.put('new-acceptance.json',{'SYNTHETIC_PARSER_ONLY':True,'distinct':True})
        self.overlay_ref=self.put('source-namespace.json',{'schema_version':self.M.SOURCE_NAMESPACE_SCHEMA,
            'scope':self.overlay,'acceptance':self.new_accept})
        self.pointer={'enabled':True,**self.policy_ref,'consumer_migration':self.base_ref,
                      self.M.SOURCE_NAMESPACE_KEY:self.overlay_ref}
        self.save_pointer()
        self.events=[]

    def restore(self):
        sys.meta_path[:]=self.meta
        for name in set(sys.modules)-set(self.modules):sys.modules.pop(name,None)
        sys.modules.update(self.modules)

    def write(self,rel,raw):
        p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);return p

    def put(self,rel,value):
        raw=encoded(value);self.write(rel,raw);return {'path':rel,'sha256':sha(raw)}

    def desc(self,key,pins):
        if key=='consumer_version':
            result={'schema_version':self.V.SCHEMA,'version':self.V.VERSION,
                    'retired07':'HISTORICAL_DISPLAY_ONLY_NO_ADMISSION_OR_FALLBACK'}
        else:result={'schema_version':'SYNTHETIC_UNCHANGED_'+key,'rules':{'no_change':True}}
        return dict(result,sources=[{'path':'10_scripts/'+n,'sha256':pins[n]} for n in self.V.CURRENT_SOURCES])

    def save_pointer(self):self.put('09_configs/research_programs_v1.json',{'development_supply':self.pointer})

    def save_overlay(self):
        self.overlay_ref=self.put('source-namespace.json',{'schema_version':self.M.SOURCE_NAMESPACE_SCHEMA,
            'scope':self.overlay,'acceptance':self.new_accept})
        self.pointer[self.M.SOURCE_NAMESPACE_KEY]=self.overlay_ref;self.save_pointer()

    def parser_authority(self):
        stack=ExitStack()
        stack.enter_context(patch.object(self.M,'accepted_source60',return_value=self.original))
        stack.enter_context(patch.object(self.M,'transport_source_binding',return_value=True))
        def signed(root,accepted,scope):
            self.events.append(('SIGNED',accepted['path']))
            expected=self.base if accepted==self.base_accept else self.overlay if accepted==self.new_accept else None
            if expected!=scope:raise ValueError('consumer_migration:signed_scope')
            return {'SYNTHETIC_PARSER_NOT_ACCEPTANCE':True}
        stack.enter_context(patch.object(self.M,'signed_receipt',side_effect=signed))
        return stack

    def install(self, canonical=False):
        path=self.sources/'research_consumer_bootstrap.py'
        loader=load('synthetic_bound_namespace_loader',path)
        pins=self.current if canonical else self.pins
        for name in pins:sys.modules.pop(name[:-3],None)
        loader.install(self.root,pins,source_root=self.root/'10_scripts' if canonical else self.sources)
        self.M=importlib.import_module('research_supply_migration')
        self.V=importlib.import_module('research_supply_versions')
        return loader

    def test_real_namespace_loader_descriptor_and_verify_current(self):
        self.install()
        with self.parser_authority():
            scope=self.M.resolve(self.root,self.policy)
            self.assertEqual(scope,self.base) # base v4 contract/marker identity not rewritten
            spec=self.V.verify_current(self.root,self.policy)
            self.assertEqual(spec,self.V.consumer_descriptor(self.root,source_root=self.sources))
        self.assertTrue(all(getattr(sys.modules[n[:-3]],'_QF_VERIFIED_SOURCE_SHA')==p for n,p in self.pins.items()))
        self.assertIn(('SIGNED','new-acceptance.json'),self.events)

    def test_pure_constructor_requires_no_future_receipt(self):
        self.assertEqual(self.V.consumer_descriptor(self.root),self.desc('consumer_version',self.current))
        self.assertEqual(self.V.consumer_descriptor(self.root,source_root=self.sources),self.desc('consumer_version',self.pins))
        self.assertEqual(self.M.validate_source_namespace(self.root,self.policy,self.base,self.base_ref,self.overlay),self.overlay)
        self.assertEqual(self.events,[])

    def test_legacy_canonical20_and_v4_sequence1_unchanged(self):
        candidate_parser=self.M
        self.base['policy']=dict(self.policy_ref)
        self.base_ref=self.put('base-migration.json',{'schema_version':self.M.INITIAL_TRANSPORT_SCHEMA,
            'scope':self.base,'acceptance':self.base_accept})
        self.pointer['consumer_migration']=self.base_ref
        self.pointer.pop(self.M.SOURCE_NAMESPACE_KEY);self.save_pointer()
        # The old canonical source bytes stay old, with their original pins.
        # Never label newly changed code as covered by the old v4 signature.
        self.install(canonical=True)
        with self.parser_authority():
            self.assertEqual(self.M.resolve(self.root,self.policy),self.base)
            self.assertEqual(self.V.verify_current(self.root,self.policy),self.desc('consumer_version',self.current))
            self.assertIsNone(self.M.initial_transport_marker(self.root,self.policy,1,{}))
        # Exercise the new parser's no-opt-in branch against the unchanged
        # canonical closure separately; this is a unit call, not new acceptance.
        self.M=candidate_parser
        with self.parser_authority():
            self.assertEqual(self.M.resolve(self.root,self.policy),self.base)
            self.assertIsNone(self.M.initial_transport_marker(self.root,self.policy,1,{}))

    def test_new_readonly_scope_cannot_admit_transport(self):
        self.install()
        with self.parser_authority():
            self.assertIsNone(self.M.initial_transport_marker(self.root,self.policy,1,{}))
            with self.assertRaisesRegex(ValueError,'readonly_namespace_no_transport_admission'):
                self.M.transport_admission(self.root,self.policy,2)

    def test_namespace_missing_base_or_policy_does_not_fallback(self):
        for mutation in ('missing','policy'):
            old=copy.deepcopy(self.pointer)
            if mutation=='missing':self.pointer.pop('consumer_migration')
            else:self.pointer['path'],self.pointer['sha256']=self.put('other-policy.json',dict(self.policy,policy_id='other')).values()
            self.save_pointer()
            with self.assertRaisesRegex(ValueError,'namespace_(requires_base_migration|policy_mismatch)'):
                self.M.resolve(self.root,self.policy)
            self.pointer=old;self.save_pointer()

    def test_scope_matrix_rejects_expansion_effects_pin_and_reference_drift(self):
        cases=[('effects',lambda s:s['effects'].update(new_allocation=True),'namespace_shape_and_effects'),
            ('bool',lambda s:s['effects'].update(refund=0),'namespace_shape_and_effects'),
            ('count',lambda s:s['replacement_source_pins'].update(other='0'*64),'namespace_exact_closure'),
            ('authority',lambda s:s['replacement_source_pins'].update({'active_root_contract.py':'0'*64}),'namespace_only_affected_sources'),
            ('base',lambda s:s.update(base_scope_sha256='0'*64),'namespace_base_binding'),
            ('shared',lambda s:s['shared_source_pins'].update({'freqtrade-cost-v2/qf_native_cashflow_v2.py':'0'*64}),'namespace_shared_source_identity'),
            ('traversal',lambda s:s['loader'].update(path='../escape.py'),'namespace_loader_reference')]
        for label,mutate,reason in cases:
            with self.subTest(label=label):
                scope=copy.deepcopy(self.overlay);mutate(scope)
                with self.assertRaisesRegex(ValueError,reason):
                    self.M.validate_source_namespace(self.root,self.policy,self.base,self.base_ref,scope)

    def test_descriptor_formula_version_and_source_set_not_changed(self):
        for mutation,reason in [('semantic','namespace_descriptor_semantics'),('set','namespace_descriptor_source_set'),('duplicate','namespace_descriptor_duplicates')]:
            with self.subTest(mutation=mutation):
                original=copy.deepcopy(self.overlay)
                desc=self.desc('proposal_interface',self.pins)
                if mutation=='semantic':desc['rules']['no_change']=False
                elif mutation=='set':desc['sources']=desc['sources'][:-1]
                else:desc['sources'].append(copy.deepcopy(desc['sources'][0]))
                self.overlay['replacement_descriptors']['proposal_interface']=self.put('mutated.json',desc)
                with self.assertRaisesRegex(ValueError,reason):
                    self.M.validate_source_namespace(self.root,self.policy,self.base,self.base_ref,self.overlay)
                self.overlay=original

    def test_unaccepted_scope_rejected_before_new_import(self):
        # The real signed_receipt rejects this missing acceptance schema.
        with patch.object(self.M,'accepted_source60',return_value=self.original), patch.object(self.M,'transport_source_binding',return_value=True):
            with self.assertRaisesRegex(ValueError,'acceptance_receipt'):
                self.M.resolve(self.root,self.policy)
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_reusing_old_acceptance_rejected_before_new_import(self):
        self.new_accept=self.base_accept;self.save_overlay()
        with self.parser_authority(),self.assertRaisesRegex(ValueError,'signed_scope'):
            self.M.resolve(self.root,self.policy)
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_source_pin_drift_before_acceptance(self):
        (self.sources/'qf_process_scope.py').write_bytes(b'# drift\n')
        with self.parser_authority(),self.assertRaisesRegex(ValueError,'namespace_source_before_import'):
            self.M.resolve(self.root,self.policy)
        self.assertEqual(self.events,[('SIGNED','base-acceptance.json')])
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_symlink_extra_file_and_escaping_source_root(self):
        source=self.sources/'qf_process_scope.py';original=source.read_bytes()
        outside=self.root/'outside.py';outside.write_bytes(original)
        source.unlink();source.symlink_to(outside)
        with self.assertRaisesRegex(self.V.VersionDrift,'physical_file'):
            self.M.validate_source_namespace(self.root,self.policy,self.base,self.base_ref,self.overlay)
        source.unlink();source.write_bytes(original)
        rogue=self.sources/'unlisted.py';rogue.write_text('WRONG=True\n')
        with self.assertRaisesRegex(ValueError,'namespace_directory_members'):
            self.M.validate_source_namespace(self.root,self.policy,self.base,self.base_ref,self.overlay)
        rogue.unlink()
        self.overlay['source_root']=str(self.root/'10_scripts')
        with self.assertRaisesRegex(ValueError,'namespace_source_root'):
            self.M.validate_source_namespace(self.root,self.policy,self.base,self.base_ref,self.overlay)

    def test_wrong_marker_loader_and_preloaded_canonical_are_rejected(self):
        self.install()
        with self.parser_authority():self.M.resolve(self.root,self.policy)
        module=sys.modules['qf_process_scope']
        for attr,value in [('_QF_VERIFIED_SOURCE_SHA','0'*64),('__file__',str(self.root/'10_scripts/qf_process_scope.py')),('__loader__',None)]:
            old=getattr(module,attr);setattr(module,attr,value)
            with self.assertRaisesRegex(ValueError,'namespace_loaded_source'):
                self.M.namespace_loaded(self.root,self.overlay)
            setattr(module,attr,old)
        namespace_finder=sys.meta_path[0];namespace_finder.pins=dict(self.current)
        with self.assertRaisesRegex(ValueError,'namespace_exact_finder'):
            self.M.namespace_loaded(self.root,self.overlay)

    def test_real_live_transport_binding_and_policy_byte_shape(self):
        live=json.loads((HERE/'inputs/LIVE-SCOPE24.json').read_text())
        policy={k:live['original_descriptors'][k] for k in self.M.DESCRIPTORS}
        self.assertTrue(self.M.transport_source_binding(policy,live,live['original_source_pins']))
        self.assertTrue(self.M.transport_policy_reference_matches(self.root,self.base['policy'],self.policy_ref))
        for val in (False,None,0,999999):
            self.assertFalse(self.M.transport_policy_reference_matches(self.root,dict(self.policy_ref,bytes=val),self.policy_ref))

    def test_import_time_byte_drift_rejected_by_real_loader(self):
        self.install()
        with self.parser_authority():
            original=self.M.signed_receipt.side_effect
            def mutate(root,accepted,scope):
                result=original(root,accepted,scope)
                if accepted==self.new_accept:
                    (self.sources/'qf_process_scope.py').write_bytes(b'# changed after accepted-byte check\n')
                return result
            self.M.signed_receipt.side_effect=mutate
            with self.assertRaisesRegex(RuntimeError,'research_bootstrap:source_identity'):
                self.M.resolve(self.root,self.policy)
        self.assertNotIn('qf_process_scope',sys.modules)

    def test_signed_callback_pointer_drift_cannot_return_resolved_namespace(self):
        self.install()
        with self.parser_authority():
            original=self.M.signed_receipt.side_effect
            def mutate(root,accepted,scope):
                result=original(root,accepted,scope)
                if accepted==self.new_accept:
                    self.pointer.pop(self.M.SOURCE_NAMESPACE_KEY);self.save_pointer()
                return result
            self.M.signed_receipt.side_effect=mutate
            with self.assertRaisesRegex(ValueError,'namespace_pointer_changed'):
                self.M.resolve(self.root,self.policy)
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_preloaded_canonical_module_is_never_evicted_or_reinterpreted(self):
        self.install()
        value=types.ModuleType('qf_process_scope')
        value.__file__=str(self.root/'10_scripts/qf_process_scope.py')
        value._QF_VERIFIED_SOURCE_SHA=self.pins['qf_process_scope.py']
        sys.modules['qf_process_scope']=value
        with self.parser_authority(),self.assertRaisesRegex(ValueError,'namespace_loaded_source:qf_process_scope'):
            self.M.resolve(self.root,self.policy)
        self.assertIs(sys.modules['qf_process_scope'],value)

    def test_real_signed_receipt_parser_rejects_old_manifest_for_new_scope(self):
        manifest=self.put('04_reports/old-accepted-manifest.json',{'consumer_migration_scope':self.base})
        signature=self.put('15_hub_acceptance/SYNTHETIC_NOT_REAL.json',{
            'reviewed_by':'cloud-hub-01 / Hermes','active_root_sha256':'SYNTHETIC_ROOT',
            'manifest_path':str(self.root/manifest['path']),'manifest_sha256':manifest['sha256']})
        receipt=self.put('synthetic-acceptance-parser.json',{'schema_version':'research_supply_migration_acceptance_v1',
            'signature':signature,'registry_readback':{'path':'NOT_REACHED','sha256':'0'*64}})
        # This stub only lets the original parser reach its signed_scope check;
        # it does not generate a HMAC or represent any signature as accepted.
        sys.modules['canonical_delivery_registry']=types.SimpleNamespace(ROOT=self.root,
            acceptance_contract_errors=lambda _:[],root_sha256=lambda:'SYNTHETIC_ROOT')
        with self.assertRaisesRegex(ValueError,'consumer_migration:signed_scope'):
            self.M.signed_receipt(self.root,receipt,self.overlay)

    def test_byte_limits_remain_per_source_and_cumulative_including_shared(self):
        # The cumulative test supplies bounded synthetic bytes from a read
        # double. It writes no large files and executes none of those bytes.
        raw=b'#'+b' '*(524288-2)+b'\n'; pin=sha(raw)
        base=copy.deepcopy(self.base);scope=copy.deepcopy(self.overlay)
        base['replacement_source_pins']={name:'0'*64 if name in self.M.NAMESPACE_CHANGED else pin for name in self.names}
        scope['replacement_source_pins']={name:pin for name in self.pins}
        scope['base_scope_sha256']=sha(encoded(base))
        def read(path,limit=1048576):
            path=Path(path)
            return path.read_bytes() if 'freqtrade-cost-v2' in path.parts else raw
        with patch.object(self.V,'raw_file',side_effect=read),self.assertRaisesRegex(ValueError,'namespace_closure_bytes'):
            self.M.validate_source_namespace(self.root,self.policy,base,self.base_ref,scope)
        path=self.sources/'qf_process_scope.py';original=path.read_bytes()
        path.write_bytes(b' ' * 524289)
        with self.assertRaisesRegex(self.V.VersionDrift,'file_bound'):
            self.M.validate_source_namespace(self.root,self.policy,self.base,self.base_ref,self.overlay)
        path.write_bytes(original)

    def test_original_crypto_source24_and_request_semantics_code_is_unchanged(self):
        def functions(path):
            return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_text()).body
                    if isinstance(n,ast.FunctionDef)}
        old,new=functions(PRE/'research_supply_migration.py'),functions(SOURCE/'research_supply_migration.py')
        for name in set(old)-{'resolve','descriptor','transport_admission'}:
            self.assertEqual(old[name],new[name],name)
        old,new=functions(PRE/'research_supply_versions.py'),functions(SOURCE/'research_supply_versions.py')
        for name in set(old)-{'consumer_descriptor','verify_current'}:
            self.assertEqual(old[name],new[name],name)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--math-fixtures',type=Path,required=True)
    args,remaining=parser.parse_known_args()
    MATH_FIXTURES=args.math_fixtures.resolve(strict=True)
    for name,pin in [('qf_native_cashflow_v2.py','bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603'),
                     ('qf_native_execution_contract.py','bb584ea7505a29cb6429768f7f41c285b841c94c9f97cc49beeee5d16cbd558b')]:
        if sha((MATH_FIXTURES/name).read_bytes())!=pin:raise ValueError('offline_math_fixture_identity')
    unittest.main(argv=[sys.argv[0],*remaining],verbosity=2)
