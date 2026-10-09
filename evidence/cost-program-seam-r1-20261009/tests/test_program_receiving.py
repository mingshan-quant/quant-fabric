"""Temporary-root synthetic receipts/canonical doubles only, no SDK/engine/Root writes."""
import ast
import copy
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
import cost_program_child as c
import cost_program_bridge as b


def objects():
    program={'program_id':'synthetic-program','trials':[{'trial_id':'trial1'}]}
    params={'research_program_id':'synthetic-program','research_program_trial_id':'trial1','freqtrade_version':'2026.9',
        'research_program_sha256':c.sha(c.encoded(program).rstrip(b'\n'))}
    tasks=[{'task_id':'synthetic-task','params':params}]
    cash={'schema':'cashflow_evidence_v2','valid':True,'complete':True,'synthetic':True}
    ref={'schema':'hub_native_cost_custody_v2','hub_recomputed':True,'financial_status':'HELD',
        'formal_acceptance':False,'economic_promotion':False,'runtime_authorization':False,
        'task_id':'synthetic-task','result_id':'synthetic-result','kernel_commit_seq':1,
        'params_sha256':c.sha(c.encoded(params).rstrip(b'\n')),'sources':[{'synthetic':True}],
        'report':{'cashflow':cash}}
    return program,tasks,cash,ref


class ReceivingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);(self.root/'14_ledgers').mkdir();(self.root/'09_configs').mkdir()
        self.store=self.root/'14_ledgers/cost_program_received_v1';self.checks=0
    def recheck(self):self.checks+=1
    def report(self):return {'synthetic':True,'financial_status':'HELD','dispatch':False}

    def test_create_fsync_readback_and_recomputed_exact_replay(self):
        path,first=c.persist(self.report(),self.recheck,self.store)
        self.assertEqual(first['state'],'COMMITTED');self.assertTrue((path/'INTENT.json').exists())
        path2,second=c.persist(self.report(),self.recheck,self.store)
        self.assertEqual(path,path2);self.assertEqual(first,second);self.assertGreaterEqual(self.checks,4)

    def test_unknown_dominates_committed_and_no_retry(self):
        path,_=c.persist(self.report(),self.recheck,self.store)
        c.write_new(path/'UNKNOWN.json',c.encoded({'state':'UNKNOWN'}))
        before=(path/'report.json').read_bytes()
        self.assertEqual(c.inspect(path)['state'],'UNKNOWN')
        with self.assertRaisesRegex(ValueError,'existing_receipt_held'):c.persist(self.report(),self.recheck,self.store)
        self.assertEqual((path/'report.json').read_bytes(),before)

    def test_unknown_malformed_fails_closed(self):
        path,_=c.persist(self.report(),self.recheck,self.store);c.write_new(path/'UNKNOWN.json',b'{bad')
        with self.assertRaises(ValueError):c.inspect(path)

    def test_post_commit_write_exception_preserves_original_and_unknown(self):
        original=c.write_new;first=KeyboardInterrupt('SYNTHETIC_POST_WRITE')
        def write(path,raw):
            original(path,raw)
            if path.name=='COMMITTED.json':raise first
        with patch.object(c,'write_new',write):
            with self.assertRaises(KeyboardInterrupt) as got:c.persist(self.report(),self.recheck,self.store)
        self.assertIs(got.exception,first)
        path=next(self.store.iterdir());self.assertTrue((path/'COMMITTED.json').exists())
        self.assertEqual(c.inspect(path)['state'],'UNKNOWN')
        self.assertTrue(c.decode((path/'UNKNOWN.json').read_bytes())['commit_publication_armed'])

    def test_source_or_pointer_changed_before_commit_refuses(self):
        with self.assertRaisesRegex(ValueError,'synthetic_drift'):
            c.persist(self.report(),lambda:(_ for _ in ()).throw(ValueError('synthetic_drift')),self.store)
        path=next(self.store.iterdir());self.assertFalse((path/'COMMITTED.json').exists())
        self.assertEqual(c.inspect(path)['state'],'UNKNOWN')

    def test_incomplete_intent_never_reconstructed_or_retried(self):
        self.store.mkdir(mode=0o700);path=self.store/c.sha(c.encoded(self.report()));path.mkdir()
        c.write_new(path/'INTENT.json',b'{}')
        with self.assertRaisesRegex(ValueError,'existing_receipt_held'):c.persist(self.report(),self.recheck,self.store)
        self.assertEqual(list(path.iterdir()),[path/'INTENT.json'])

    def test_receipt_hardlink_and_symlink_rejected(self):
        path,_=c.persist(self.report(),self.recheck,self.store);report=path/'report.json'
        (path/'alias').hardlink_to(report)
        with self.assertRaisesRegex(ValueError,'plain_file'):c.inspect(path)
        (path/'alias').unlink();raw=report.read_bytes();report.unlink();target=self.root/'copy';target.write_bytes(raw)
        report.symlink_to(target)
        with self.assertRaisesRegex(ValueError,'physical_path'):c.inspect(path)

    def test_bounded_report_and_unknown_fields_nonfinite_duplicate(self):
        with patch.object(c,'MAX_REPORT',8):
            with self.assertRaisesRegex(ValueError,'report_bound'):c.persist(self.report(),self.recheck,self.store)
        self.assertFalse(self.store.exists())
        for raw in [b'{"a":1,"a":2}',b'{"a":NaN}']:
            with self.assertRaises(ValueError):c.decode(raw)

    def test_original_cost_result_projection_and_authority_refusals(self):
        program,tasks,cash,ref=objects();profile={'freqtrade_version':'2026.9'}
        self.assertTrue(c.validate_result(program,tasks,profile,{'trial1':cash},{'trial1':ref}))
        for change in [('formal_acceptance',True),('hub_recomputed',False),('financial_status','ACCEPTED'),
            ('task_id','other'),('params_sha256','0'*64),('kernel_commit_seq',True),('sources',[])]:
            bad=copy.deepcopy(ref);bad[change[0]]=change[1]
            with self.subTest(change=change),self.assertRaises(ValueError):
                c.validate_result(program,tasks,profile,{'trial1':cash},{'trial1':bad})

    def test_no_future_result_is_a_valid_empty_original_program_read(self):
        program,tasks,_,_=objects()
        self.assertTrue(c.validate_result(program,tasks,{'freqtrade_version':'2026.9'},{},{}))
        self.assertTrue(c.validate_result(program,[],{'freqtrade_version':'2026.9'},{},{}))

    def test_actual_original_program_results_function_called_with_canonical_doubles(self):
        source=(BASE/'fixtures/original_program_results.py').read_text()
        program,tasks,cash,ref=objects();calls=[]
        provider=types.SimpleNamespace(validate_request=lambda p:calls.append('validate'),
            sha=c.sha,canonical=lambda obj:c.encoded(obj).rstrip(b'\n'))
        scope={'time':__import__('time'),'require':c.need,
            'history':lambda root,tid,**kw:[('results.jsonl',{'status':'success','result_id':'synthetic-result'})],
            'recompute_result':lambda root,tid,rid,**kw:(calls.append((tid,rid)) or ref)}
        with patch.dict(sys.modules,{'qf_freqtrade_cost_consumer':provider}):
            exec(compile(source,'exact-original-cost-functions','exec'),scope)
            outcomes,refs=scope['program_results'](program,tasks,self.root)
        self.assertEqual(outcomes,{'trial1':cash});self.assertEqual(refs,{'trial1':ref})
        self.assertEqual(calls,['validate',('synthetic-task','synthetic-result')])

    def bridge_fixture(self):
        program,tasks,cash,ref=objects();pointer=b'{"synthetic":true}'
        (self.root/'09_configs/research_programs_v1.json').write_bytes(pointer)
        report={'schema':'qf_cost_program_received_v1','program_id':program['program_id'],
            'program_sha256':c.sha(c.encoded(program).rstrip(b'\n')),
            'task_rows_sha256':c.sha(c.encoded(tasks).rstrip(b'\n')),'pointer_sha256':c.sha(pointer),
            'runtime_profile':{'freqtrade_version':'2026.9'},'outcomes':{'trial1':cash},'references':{'trial1':ref},
            'financial_status':'HELD','formal_acceptance':False,'economic_promotion':False,
            'runtime_authorization':False,'dispatch':False}
        path,found=c.persist(report,self.recheck,self.store)
        result={'schema':'qf_cost_program_child_return_v1','state':'DURABLY_RECEIVED_NOT_ACCEPTED',
            'program_id':program['program_id'],'report_path':str((path/'report.json').relative_to(self.root)),
            'report_sha256':found['sha256'],'report_size_bytes':found['size_bytes'],
            'financial_status':'HELD','dispatch':False,'formal_acceptance':False}
        self.childfile=self.root/'cost_program_child.py';self.childfile.write_bytes(b'synthetic-code-pin')
        return program,tasks,path,result

    def test_actual_return_plus_original_snapshot_not_receipt_complete_alone(self):
        program,tasks,path,result=self.bridge_fixture()
        with patch.object(b,'ROOT',self.root),patch.object(b,'DEST',self.root),patch.object(b,'load_child',return_value=c),patch.object(b,'execute',return_value=c.encoded(result)) as call:
            outcomes,refs=b.program_results(program,tasks,self.root)
        self.assertTrue(outcomes['trial1']['valid']);self.assertNotIn('report',refs['trial1'])
        self.assertEqual(refs['trial1']['durable_cost_report']['sha256'],result['report_sha256']);call.assert_called_once()

    def test_child_exception_even_with_committed_disk_receipt_never_success(self):
        program,tasks,_,_=self.bridge_fixture();first=KeyboardInterrupt('SYNTHETIC_PRIMARY')
        with patch.object(b,'ROOT',self.root),patch.object(b,'DEST',self.root),patch.object(b,'load_child',return_value=c),patch.object(b,'execute',side_effect=first) as call:
            with self.assertRaises(KeyboardInterrupt) as got:b.program_results(program,tasks,self.root)
        self.assertIs(got.exception,first);call.assert_called_once()

    def test_parent_child_task_snapshot_mismatch_rejected(self):
        program,tasks,_,result=self.bridge_fixture();tasks.append({'task_id':'late','params':{}})
        with patch.object(b,'ROOT',self.root),patch.object(b,'DEST',self.root),patch.object(b,'load_child',return_value=c),patch.object(b,'execute',return_value=c.encoded(result)):
            with self.assertRaisesRegex(ValueError,'parent_child_snapshot'):b.program_results(program,tasks,self.root)

    def test_post_return_unknown_and_pointer_change_rejected(self):
        program,tasks,path,result=self.bridge_fixture()
        for mode in ['unknown','pointer']:
            with self.subTest(mode=mode):
                if mode=='unknown':c.write_new(path/'UNKNOWN.json',b'{"state":"UNKNOWN"}')
                else:(path/'UNKNOWN.json').unlink();(self.root/'09_configs/research_programs_v1.json').write_bytes(b'{"changed":true}')
                with patch.object(b,'ROOT',self.root),patch.object(b,'DEST',self.root),patch.object(b,'load_child',return_value=c),patch.object(b,'execute',return_value=c.encoded(result)):
                    with self.assertRaises(ValueError):b.program_results(program,tasks,self.root)

    def test_late_coherent_receipt_replacement_cannot_change_original_reference(self):
        program,tasks,_,result=self.bridge_fixture();original=c.inspect;calls=[]
        def inspect(path,*args):
            found=original(path,*args);calls.append(True)
            if len(calls)==2:found={**found,'sha256':'0'*64}
            return found
        with patch.object(b,'ROOT',self.root),patch.object(b,'DEST',self.root),patch.object(b,'load_child',return_value=c),patch.object(b,'execute',return_value=c.encoded(result)),patch.object(c,'inspect',side_effect=inspect):
            with self.assertRaisesRegex(ValueError,'late_receipt_or_pointer_changed'):b.program_results(program,tasks,self.root)

    def test_fixed_child_arguments_and_first_cancel_survives_cleanup_exception(self):
        proc=types.SimpleNamespace(communicate=lambda **kw:(b'{}',b''),returncode=0,poll=lambda:0)
        with patch.object(b.subprocess,'Popen',return_value=proc) as spawn:
            self.assertEqual(b.execute('synthetic-program',1),b'{}')
        argv=spawn.call_args.args[0]
        self.assertEqual(argv[1:3],['-I','-B']);self.assertEqual(argv[-2:],['--program-results','synthetic-program'])
        self.assertFalse(spawn.call_args.kwargs['shell']);self.assertNotIn('HOME',spawn.call_args.kwargs['env'])
        first=KeyboardInterrupt('SYNTHETIC_CANCEL');secondary=SystemExit(73)
        proc.communicate=lambda **kw:(_ for _ in ()).throw(first)
        with patch.object(b.subprocess,'Popen',return_value=proc),patch.object(b,'cleanup',side_effect=secondary):
            with self.assertRaises(KeyboardInterrupt) as got:b.execute('synthetic-program',1)
        self.assertIs(got.exception,first);self.assertEqual(first.secondary_cleanup_type,'SystemExit')

    def test_controller_legacy_functions_exact_and_version_selector_lazy(self):
        source=(BASE/'research_program_controller.py').read_text();tree=ast.parse(source)
        pins=json.loads((BASE/'fixtures/controller_function_pins.json').read_bytes())
        for node in tree.body:
            if isinstance(node,ast.FunctionDef) and node.name in pins and node.name!='_program_runtime':
                self.assertEqual(hashlib.sha256(ast.get_source_segment(source,node).encode()).hexdigest(),pins[node.name],node.name)
        selector=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_versioned_cost_requested')
        scope={};exec(compile(ast.Module(body=[selector],type_ignores=[]),'selector','exec'),scope)
        self.assertFalse(scope['_versioned_cost_requested']({'freqtrade_version':'2026.8'}))
        self.assertTrue(scope['_versioned_cost_requested']({'freqtrade_version':'2026.9'}))
        runtime=ast.get_source_segment(source,next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_program_runtime'))
        self.assertIn('_durable_cost_program_results(program, tasks, root',runtime)
        self.assertNotIn('from native_cost_result_custody import',runtime)

    def child_pipeline(self,missing_manifest=False,late_failure=False,empty=False):
        program,tasks,cash,reference=objects()
        dest=self.root/'04_reports/freqtrade-upgrade-capacity-20261007/cost-program-seam-r1'
        dest.mkdir(parents=True);source=self.root/'source';source.mkdir()
        for name in ('cost_program_child.py','cost_program_bridge.py'):(dest/name).write_bytes((BASE/name).read_bytes())
        (source/'research_program_controller.py').write_text('# SYNTHETIC_SOURCE_ONLY\n')
        self.calls=[];profile={'freqtrade_version':'2026.9'}
        scope={'SYNTHETIC_SCOPE_PARSER_ONLY':True};base={'scope':{'SYNTHETIC_BASE_ONLY':True}}
        binding={'source_root':str(source),'scope':scope,'runtime_profile':profile}
        pointer={'programs':[{'path':'program.json','sha256':'a'*64,'enabled':True}],
            'development_supply':{'consumer_cost_entry':{'activation_journal':'14_ledgers/synthetic-journal'}}}
        pointer_raw=c.encoded(pointer);(self.root/'09_configs/research_programs_v1.json').write_bytes(pointer_raw)
        owner={'schema_version':'research_consumer_owner_scope_v1',
            'entrypoints':{str(dest/'cost_program_child.py'):c.sha((dest/'cost_program_child.py').read_bytes())},
            'import_modules':{}}
        (dest/'program_owner_scope.json').write_bytes(c.encoded(owner))
        entry=types.SimpleNamespace(read=c.read,decode=c.decode,close_reads=lambda:self.calls.append('late_recheck'))
        def original_ref(ref):
            self.assertEqual(set(ref),{'path','sha256'});return program
        entry.ref=original_ref
        constructor=types.SimpleNamespace(source_namespace=lambda *a,**k:scope)
        @contextmanager
        def authenticated():
            manifest={} if missing_manifest else {'cost_program_receiving_contract':c.contract(entry,binding)}
            yield constructor,None,{},base,binding,None,manifest,pointer_raw
            if late_failure:raise ValueError('SYNTHETIC_LATE_SIGNATURE_CALLBACK_DRIFT')
        entry.authenticated=authenticated
        mapped=types.SimpleNamespace(resolve=lambda *a:base['scope'],namespace_loaded=lambda *a:self.calls.append('witness'))
        provider=types.SimpleNamespace(PROFILE=profile)
        controller=types.SimpleNamespace(validate_program_contract=lambda p:self.calls.append('program_contract'),
            canonical_program_rows=lambda *a,**k:(tasks,[]))
        cost=types.SimpleNamespace(program_results=lambda *a,**k:(self.calls.append('original_program_results') or
            ({},{} ) if empty else self.calls.append('original_program_results') or ({'trial1':cash},{'trial1':reference})))
        with patch.object(c,'ROOT',self.root),patch.object(c,'DEST',dest),patch.object(c,'STORE',self.store),patch.object(c,'ENTRY',self.root/'04_reports/freqtrade-upgrade-capacity-20261007/cost-consumer-entry-r2/cost_entry.py'),patch.object(c,'__file__',str(dest/'cost_program_child.py')),patch.object(c,'load_entry',return_value=entry),patch.dict(sys.modules,{'research_supply_migration':mapped,'qf_freqtrade_cost_consumer':provider,'research_program_controller':controller,'native_cost_result_custody':cost}):
            return c.run(program['program_id'])

    def test_full_child_abi_active_ref_signature_context_then_durable_return(self):
        result=self.child_pipeline()
        self.assertEqual(result['state'],'DURABLY_RECEIVED_NOT_ACCEPTED')
        found=c.inspect((self.root/result['report_path']).parent)
        self.assertEqual(found['report']['references']['trial1']['result_id'],'synthetic-result')
        self.assertEqual(self.calls.count('original_program_results'),1)

    def test_full_child_empty_results_do_not_need_a_future_positive(self):
        result=self.child_pipeline(empty=True)
        self.assertEqual(c.inspect((self.root/result['report_path']).parent)['report']['outcomes'],{})

    def test_missing_new_runtime_signature_blocks_before_original_cost_and_store(self):
        with self.assertRaisesRegex(ValueError,'program_receiving_not_signed'):self.child_pipeline(missing_manifest=True)
        self.assertNotIn('original_program_results',self.calls);self.assertFalse(self.store.exists())

    def test_late_signature_context_rejection_publishes_no_receipt(self):
        with self.assertRaisesRegex(ValueError,'LATE_SIGNATURE_CALLBACK_DRIFT'):self.child_pipeline(late_failure=True)
        self.assertIn('original_program_results',self.calls);self.assertFalse(self.store.exists())

    def test_entire_runtime_closure_scope_pins_are_consistent(self):
        binding=json.loads((BASE/'cost_binding.json').read_bytes())
        pins=binding['scope']['replacement_source_pins'];support=binding['scope']['execution_source_pins']
        self.assertEqual(len(pins),36);self.assertEqual(len(support),4)
        self.assertEqual(pins['research_program_controller.py'],c.sha((BASE/'research_program_controller.py').read_bytes()))
        entry=(BASE/'cost_entry.py').read_text();tree=ast.parse(entry)
        values={n.targets[0].id:ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
            and isinstance(n.targets[0],ast.Name) and n.targets[0].id in {'BINDING_SHA','MIGRATION_SHA'}}
        self.assertEqual(values['BINDING_SHA'],c.sha((BASE/'cost_binding.json').read_bytes()))
        self.assertEqual(c.ENTRY_SHA,c.sha((BASE/'cost_entry.py').read_bytes()))
        self.assertEqual(b.CHILD_SHA,c.sha((BASE/'cost_program_child.py').read_bytes()))
        namespace=json.loads((BASE/'MATERIALIZATION.json').read_bytes())
        self.assertEqual(len(namespace['source_files']),42)
        changed=[f for f in namespace['source_files'] if 'delivery_member' in f]
        self.assertEqual([f['delivery_member'] for f in changed],['research_program_controller.py'])

    def test_upstream216_timeout_algorithm_extracted_without_sdk_instantiation(self):
        source=(BASE/'fixtures/hermes_timeouts_216.py').read_text()
        config={'providers':{'deepseek':{'request_timeout_seconds':120,'models':{'deepseek-flash':{'timeout_seconds':90}}}}}
        with patch.dict(sys.modules,{'hermes_cli.config':types.SimpleNamespace(load_config_readonly=lambda:config)}):
            helpers={};exec(compile(source,'official-216-timeouts','exec'),helpers)
            stream={'get_provider_request_timeout':helpers['get_provider_request_timeout'],'env_float':lambda k,d:420.,'is_local_endpoint':lambda _:False,'logger':types.SimpleNamespace(debug=lambda *a:None)}
            exec(compile((BASE/'fixtures/stream_timeouts_216.py').read_text(),'official-216-stream','exec'),stream)
            call=types.SimpleNamespace(agent=types.SimpleNamespace(provider='deepseek',model='deepseek-flash',base_url='https://api.deepseek.com'),_stream_stale_timeout=600)
            self.assertEqual(stream['_stream_timeouts'](call),(90.,90.,60.))
        observation=json.loads((BASE/'HERMES_0216_MIGRATION.json').read_bytes())
        self.assertTrue(observation['stream_function_source_exact_equal'])
        self.assertFalse(observation['transport_bootstrap']['changed'])
        self.assertEqual(sum(f['changed'] for f in observation['files']),7)


if __name__=='__main__':unittest.main(verbosity=2)
