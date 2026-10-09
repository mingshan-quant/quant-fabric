"""Isolated synthetic acceptance/transaction branches, never real acceptance."""
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import cost_activation as activation
import cost_entry as entry

HERE=Path(__file__).resolve().parent


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='qf-cost-activation-synthetic-')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.dest=self.root/'04_reports/freqtrade-upgrade-capacity-20261007/cost-consumer-entry-r1'
        self.dest.mkdir(parents=True,mode=0o700)
        (self.root/'14_ledgers').mkdir();(self.root/'09_configs').mkdir()
        self.pointer=self.root/activation.POINTER
        self.before=b'{"development_supply":{"enabled":true,"path":"original-policy","consumer_migration":{"old":"unchanged"}},"programs":["unchanged"]}\n'
        self.pointer.write_bytes(self.before);self.pointer.chmod(0o600)
        self.wrapper={'path':'synthetic/wrapper.json','sha256':'a'*64}
        self.contract={'schema':'EXPLICITLY_SYNTHETIC_OFFLINE_CONTRACT'}
        self.definition={'pointer_before_sha256':activation.sha(self.before),'entry_contract':self.contract}
        for name,value in [('ROOT',self.root),('DEST',self.dest)]:
            p=patch.object(activation,name,value);p.start();self.addCleanup(p.stop)
        p=patch.object(activation,'plan',return_value=self.definition);p.start();self.addCleanup(p.stop)
        self.preflight=patch.object(activation,'load_entry',return_value=types.SimpleNamespace(preflight=lambda ref:
            {'entry_contract':self.contract,'pointer_before_sha256':activation.sha(self.before)}))
        self.loader=self.preflight.start().return_value;self.addCleanup(self.preflight.stop)

    def journals(self):return list(self.dest.parent.glob('.cost-entry-activation-*'))
    def activate(self):return activation.activate(self.wrapper)

    def test_normal_activate_inspect_and_explicit_rollback_exact_original(self):
        result=self.activate();name=Path(result['journal']).name
        self.assertEqual(result['state'],'COMMITTED')
        after=json.loads(self.pointer.read_bytes())
        self.assertEqual(after['programs'],['unchanged'])
        self.assertEqual(after['development_supply']['path'],'original-policy')
        self.assertEqual(after['development_supply']['consumer_migration'],{'old':'unchanged'})
        self.assertEqual(activation.inspect(name)['state'],'COMMITTED')
        self.assertEqual(activation.rollback(name)['state'],'ROLLED_BACK')
        self.assertEqual(self.pointer.read_bytes(),self.before)
        self.assertEqual(activation.inspect(name)['state'],'ROLLED_BACK')
        self.assertTrue((self.journals()[0]/'next-pointer.json').exists())

    def test_signed_preflight_refusal_never_publishes(self):
        self.loader.preflight=lambda _:(_ for _ in ()).throw(ValueError('synthetic missing genuine acceptance'))
        with self.assertRaises(ValueError):self.activate()
        self.assertEqual(self.pointer.read_bytes(),self.before);self.assertEqual(self.journals(),[])

    def test_after_preflight_writer_is_held_before_journal(self):
        def changed(_):
            self.pointer.write_bytes(b'{"new":"unknown writer"}\n')
            return {'entry_contract':self.contract,'pointer_before_sha256':activation.sha(self.before)}
        self.loader.preflight=changed
        with self.assertRaisesRegex(ValueError,'validated_before_drift'):self.activate()
        self.assertEqual(self.pointer.read_bytes(),b'{"new":"unknown writer"}\n')
        self.assertEqual(self.journals(),[])

    def test_pre_exchange_refusal_is_held_without_publication(self):
        original=activation.durable
        def failure(path,raw,metadata=None):
            if path.name=='next-pointer.json':raise OSError('synthetic pre-publication')
            return original(path,raw,metadata)
        with patch.object(activation,'durable',failure),self.assertRaises(OSError):self.activate()
        self.assertEqual(self.pointer.read_bytes(),self.before)
        self.assertEqual(activation.inspect(self.journals()[0].name)['state'],'HELD')

    def test_exact_native_exchange_then_async_exception_is_unknown(self):
        original=activation.exchange
        def interrupted(a,b):original(a,b);raise KeyboardInterrupt('synthetic after native return')
        with patch.object(activation,'exchange',interrupted),self.assertRaises(KeyboardInterrupt):self.activate()
        journal=self.journals()[0]
        self.assertEqual(json.loads((journal/'UNKNOWN.json').read_bytes())['state'],'UNKNOWN')
        self.assertEqual((journal/'next-pointer.json').read_bytes(),self.before)
        self.assertEqual(activation.inspect(journal.name)['state'],'UNKNOWN')
        with self.assertRaises(ValueError):activation.rollback(journal.name)

    def test_writer_in_native_boundary_is_preserved_as_displaced_unknown(self):
        original=activation.exchange;foreign=b'{"foreign":"never discard"}\n'
        def race(a,b):self.pointer.write_bytes(foreign);original(a,b)
        with patch.object(activation,'exchange',race),self.assertRaisesRegex(ValueError,'displaced_before_conflict'):self.activate()
        journal=self.journals()[0]
        self.assertEqual((journal/'before.json').read_bytes(),self.before)
        self.assertEqual((journal/'next-pointer.json').read_bytes(),foreign)
        self.assertEqual(activation.inspect(journal.name)['state'],'UNKNOWN')

    def test_after_committed_write_exception_cannot_promote(self):
        original=activation.durable
        def failure(path,raw,metadata=None):
            original(path,raw,metadata)
            if path.name=='COMMITTED.json':raise SystemExit(72)
        with patch.object(activation,'durable',failure),self.assertRaises(SystemExit):self.activate()
        journal=self.journals()[0]
        self.assertTrue((journal/'COMMITTED.json').exists())
        self.assertEqual(activation.inspect(journal.name)['state'],'UNKNOWN')

    def test_unknown_dominates_rollback_receipt_and_parse_errors_fail_held(self):
        r=self.activate();name=Path(r['journal']).name;activation.rollback(name)
        journal=self.journals()[0]
        (journal/'UNKNOWN.json').write_bytes(b'{"state":"UNKNOWN"}\n')
        self.assertEqual(activation.inspect(name)['state'],'UNKNOWN')
        (journal/'UNKNOWN.json').write_bytes(b'{invalid')
        self.assertEqual(activation.inspect(name)['state'],'HELD')

    def test_new_writer_blocks_rollback_without_overwrite(self):
        r=self.activate();foreign=b'{"next":"unknown"}\n';self.pointer.write_bytes(foreign)
        with self.assertRaisesRegex(ValueError,'rollback_current_cas'):activation.rollback(Path(r['journal']).name)
        self.assertEqual(self.pointer.read_bytes(),foreign)

    def test_after_rollback_exchange_exception_preserves_both_images_unknown(self):
        r=self.activate();original=activation.exchange
        def failure(a,b):original(a,b);raise SystemExit(73)
        with patch.object(activation,'exchange',failure),self.assertRaises(SystemExit):activation.rollback(Path(r['journal']).name)
        self.assertEqual(self.pointer.read_bytes(),self.before)
        journal=self.journals()[0]
        self.assertTrue((journal/'restore-pointer.json').exists())
        self.assertEqual(activation.inspect(journal.name)['state'],'UNKNOWN')

    def test_busy_original_lock_and_symlink_pointer_refused(self):
        with activation.locked(),self.assertRaises(BlockingIOError):self.activate()
        target=self.pointer.with_name('foreign.json');target.write_bytes(self.before)
        self.pointer.unlink();self.pointer.symlink_to(target)
        with self.assertRaisesRegex(ValueError,'physical_path'):self.activate()
        self.assertEqual(target.read_bytes(),self.before)


class EntryTests(unittest.TestCase):
    def test_actual_native_recompute_called_and_fail_closed_without_original_result(self):
        def need(ok,why):
            if not ok:raise ValueError(why)
        dependency=types.ModuleType('native_execution_result_custody')
        dependency.require=need;dependency.identity=lambda value,why:value
        dependency.seconds=lambda *a:0;dependency.receipt_identity=lambda *a:None
        cost=types.ModuleType('qf_freqtrade_cost_consumer')
        with patch.dict(sys.modules,{'native_execution_result_custody':dependency,'qf_freqtrade_cost_consumer':cost}):
            source=HERE/'fixtures/native_cost_result_custody.py'
            spec=importlib.util.spec_from_file_location('actual_native_cost_fixture',source)
            native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)
            with patch.object(native,'history',return_value=[]) as history:
                with self.assertRaisesRegex(ValueError,'versioned_unique_result'):
                    entry.consume(native,{'freqtrade_version':'2026.9'},'old-task','old-result')
                history.assert_called_once()

    def test_actual_return_abi_and_allocation_flags_not_history_substitute(self):
        calls=[]
        def recompute(root,task,result,**kwargs):
            calls.append((root,task,result,kwargs))
            return {'schema':'hub_native_cost_custody_v2','hub_recomputed':True,'task_id':task,'result_id':result,
                'financial_status':'HELD','formal_acceptance':False,'economic_promotion':False,'runtime_authorization':False}
        obj=types.SimpleNamespace(recompute_result=recompute,history=lambda *a: self.fail('history substituted'))
        value=entry.consume(obj,{'freqtrade_version':'2026.9'},'task','result')
        self.assertEqual(len(calls),1);self.assertFalse(value['dispatch']);self.assertFalse(value['economic_acceptance'])
        self.assertEqual(value['runtime_profile']['freqtrade_version'],'2026.9')

    def test_bad_selectors_and_fabricated_or_promoted_returns_rejected(self):
        obj=types.SimpleNamespace(recompute_result=lambda *a,**k:self.fail('bad selector invoked actor'))
        with self.assertRaises(ValueError):entry.consume(obj,{},'../task','result')
        obj=types.SimpleNamespace(recompute_result=lambda *a,**k:{'schema':'history','hub_recomputed':False})
        with self.assertRaisesRegex(ValueError,'recompute_result_contract'):entry.consume(obj,{},'task','result')

    def test_full_rendered_bindings_and_original_r3_source_unchanged(self):
        binding=(HERE/'cost_binding.json').read_bytes()
        self.assertEqual(hashlib.sha256(binding).hexdigest(),entry.BINDING_SHA)
        self.assertEqual(hashlib.sha256((HERE/'cost_entry.py').read_bytes()).hexdigest(),activation.ENTRY_SHA)
        self.assertEqual(hashlib.sha256((HERE/'activation_plan.json').read_bytes()).hexdigest(),activation.PLAN_SHA)
        scope=json.loads(binding)['scope']
        self.assertEqual(len(scope['replacement_source_pins']),36)
        self.assertEqual(len(scope['execution_source_pins']),4)
        self.assertEqual(len(scope['shared_source_pins']),2)
        self.assertEqual(scope['loader']['sha256'],'92e730c5e987ed7067de3154c818f4ba92419ce7738b5c90e34dd1083965fa00')
        self.assertEqual(hashlib.sha256((HERE/'fixtures/native_cost_result_custody.py').read_bytes()).hexdigest(),
            scope['replacement_source_pins']['native_cost_result_custody.py'])
        acceptance=json.loads((HERE/'ACCEPTANCE_SCOPE.json').read_bytes())
        self.assertIsNone(acceptance['hermes_signature']);self.assertIsNone(acceptance['deployment_resource'])


class EntryParserTests(unittest.TestCase):
    """Synthetic constructor/verifier only: tests parser ordering, not signatures."""
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='qf-cost-entry-parser-synthetic-')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.dest=self.root/'04_reports/freqtrade-upgrade-capacity-20261007/cost-consumer-entry-r1'
        self.dest.mkdir(parents=True);(self.root/'09_configs').mkdir()
        self.binding=json.loads((HERE/'cost_binding.json').read_bytes())
        self.binding.update(root=str(self.root),active_root=[])
        source=self.root/self.binding['scope']['loader']['path'];source.parent.mkdir(parents=True)
        source.write_text('''# EXPLICITLY SYNTHETIC verifier/constructor, not genuine acceptance.
import sys, hashlib
from pathlib import Path
class Finder:
    pins={}
    def find_spec(self,*a):return None
def prepare_namespace_loader(*args):
    finder=Finder();sys.meta_path.insert(0,finder);return finder
def signed_receipt(root,*args):
    manifest=Path(root)/'synthetic-manifest.json'
    if (Path(root)/'MUTATE_POINTER_ON_SIGN').exists():
        (Path(root)/'09_configs/research_programs_v1.json').write_bytes(b'{"foreign":true}')
    return {'manifest_path':str(manifest),'manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest()}
''')
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        self.binding['scope']['loader']['sha256']=digest
        self.binding['source_root']=str(source.parent)
        self.binding['scope']['source_root']=str(source.parent)
        basepath=self.root/self.binding['base_migration']['path'];basepath.parent.mkdir(parents=True,exist_ok=True)
        basepath.write_text('{"scope":{},"acceptance":{}}')
        self.binding['base_migration']['sha256']=hashlib.sha256(basepath.read_bytes()).hexdigest()
        self.binding['scope']['base_migration']=self.binding['base_migration']
        policypath=self.root/self.binding['policy']['path'];policypath.parent.mkdir(parents=True)
        policypath.write_text('{"policy_id":"EXPLICITLY_SYNTHETIC"}')
        self.binding['policy'].update(bytes=policypath.stat().st_size,sha256=hashlib.sha256(policypath.read_bytes()).hexdigest())
        self.pointer=self.root/'09_configs/research_programs_v1.json'
        self.before=json.dumps({'development_supply':{'enabled':True,'consumer_migration':self.binding['base_migration']}}).encode()
        self.pointer.write_bytes(self.before)
        self.binding['pointer_before_sha256']=hashlib.sha256(self.before).hexdigest()
        raw=activation.encode(self.binding);(self.dest/'cost_binding.json').write_bytes(raw)
        (self.dest/'cost_entry.py').write_bytes((HERE/'cost_entry.py').read_bytes())
        entry_digest=hashlib.sha256((self.dest/'cost_entry.py').read_bytes()).hexdigest()
        (self.dest/'owner_scope.json').write_bytes(activation.encode({'schema_version':'research_consumer_owner_scope_v1',
            'entrypoints':{str(self.dest/'cost_entry.py'):entry_digest},'import_modules':{}}))
        (self.dest/'activation_plan.json').write_bytes(b'{"fixture_only":true}')
        (self.dest/'cost_activation.py').write_bytes(b'# explicitly synthetic adapter bytes\n')
        self.wrapper={'path':'synthetic-wrapper.json','sha256':None}
        wrapper={'schema_version':self.binding['scope']['schema_version'],'scope':self.binding['scope'],'acceptance':{}}
        wrapperraw=activation.encode(wrapper);(self.root/'synthetic-wrapper.json').write_bytes(wrapperraw)
        self.wrapper['sha256']=hashlib.sha256(wrapperraw).hexdigest()
        for name,value in [('ROOT',self.root),('DEST',self.dest),('__file__',str(self.dest/'cost_entry.py')),
            ('BINDING_SHA',hashlib.sha256(raw).hexdigest()),('MIGRATION_SHA',digest),('READ_SNAPSHOTS',None)]:
            p=patch.object(entry,name,value);p.start();self.addCleanup(p.stop)
        self.contract=entry.entry_contract(self.binding)
        self.manifest={'synthetic_parser_fixture_only':True,'cost_consumer_entry_contract':self.contract,
            'cost_consumer_activation_contract':entry.activation_contract(self.binding,self.contract)}
        self.manifestpath=self.root/'synthetic-manifest.json'
        self.manifestpath.write_bytes(activation.encode(self.manifest))

    def test_history_only_manifest_is_rejected_before_actor_import(self):
        self.manifestpath.write_bytes(b'{"readonly_entry_contract":{"operation":"history"}}')
        with self.assertRaisesRegex(ValueError,'entry_not_signed'):entry.preflight(self.wrapper)
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_new_contract_parser_preflight_with_no_future_resource_fabricated(self):
        proof=entry.preflight(self.wrapper)
        self.assertEqual(proof['entry_contract'],self.contract)
        self.assertEqual(proof['status'],'SIGNED_PREFLIGHT_NOT_ACTIVATED')
        # Name is runtime ABI; this SYNTHETIC verifier fixture is not signed acceptance evidence.
        self.assertEqual(self.pointer.read_bytes(),self.before)

    def test_signature_callback_pointer_drift_rejected(self):
        (self.root/'MUTATE_POINTER_ON_SIGN').write_bytes(b'fixture')
        with self.assertRaisesRegex(ValueError,'earlier_read_changed|file_pin'):entry.preflight(self.wrapper)

    def test_unknown_created_during_consume_blocks_return(self):
        journal=self.dest.parent/'.cost-entry-activation-synthetic';journal.mkdir()
        pointer={'development_supply':{'enabled':True,'consumer_migration':self.binding['base_migration'],
            'consumer_source_namespace':self.wrapper,'consumer_cost_entry':{'contract':self.contract,
                'activation_journal':str(journal.relative_to(self.root))}}}
        raw=activation.encode(pointer);self.pointer.write_bytes(raw)
        (journal/'COMMITTED.json').write_bytes(activation.encode({'state':'COMMITTED',
            'after_sha256':hashlib.sha256(raw).hexdigest(),'wrapper':self.wrapper,'entry_contract':self.contract}))
        with self.assertRaisesRegex(ValueError,'activation_changed_after_consume'):
            with entry.authenticated():
                (journal/'UNKNOWN.json').write_bytes(b'{"state":"UNKNOWN"}')


if __name__=='__main__':unittest.main(verbosity=2)
