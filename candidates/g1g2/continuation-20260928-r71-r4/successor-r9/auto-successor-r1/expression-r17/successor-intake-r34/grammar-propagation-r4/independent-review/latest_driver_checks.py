"""Focused offline predicate checks, not a mocked authority acceptance."""
import ast
import copy
import datetime
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import types
import unittest

HERE=Path(__file__).resolve().parent
G=HERE.parent
R34=G.parent
EXPR=G.parents[1]
DRIVER=G/'qualification/scoped_review_r4.py'
CONSUMER=G/'qualification/consume_review_r4.py'
GUARD=R34/'bounded_receiver_resource34_r2.py'
RUNNER=R34/'runner-fresh-process-r36/research_settlement_runner_r36.py'
ACTORS=[EXPR/'predecessor-source-r35'/p for p in ('accepted/actor-receipt.json','runtime-accepted/actor-receipt.json')]
PATHS=[DRIVER,CONSUMER,GUARD,RUNNER,G/'qualification/resource-readback.json',G/'qualification/resource-v2-readback.json',*ACTORS,EXPR/'predecessor-source-r35/consume_source.py',EXPR/'layout-resume-r24/deploy_accepted.py']

def sha(raw):return hashlib.sha256(raw).hexdigest()
BEFORE={str(p):sha(p.read_bytes()) for p in PATHS}
TREE=ast.parse(DRIVER.read_bytes())
ROOT=Path('/opt/quant-fabric')
OBS={}

def require(ok,reason):
    if not ok:raise ValueError('scoped_grammar_review:'+reason)

def check(reason,namespace):
    # Execute only the actual standalone predicate, never its authority loader,
    # filesystem custody readers, launch path or source installer.
    node=next(n for n in ast.walk(TREE) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call)
        and isinstance(n.value.func,ast.Name) and n.value.func.id=='require'
        and any(isinstance(a,ast.Constant) and a.value==reason for a in n.value.args))
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(DRIVER),'exec'),{'require':require,**namespace})

class FocusedChecks(unittest.TestCase):
    def test_wrong_prior_reference_rejects(self):
        ns=dict(PRIOR_RESOURCE=ROOT/'09_configs/unit/resource-v2.json',ROOT=ROOT,
            PRIOR_RESOURCE_PIN='a'*64,prior_ref={'path':'09_configs/unit/resource-v2.json','sha256':'a'*64})
        check('immutable_prepared_revision',ns)
        for key in ('path','sha256'):
            changed=copy.deepcopy(ns);changed['prior_ref'][key]='foreign' if key=='path' else 'b'*64
            with self.assertRaisesRegex(ValueError,'immutable_prepared_revision'):check('immutable_prepared_revision',changed)

    def test_no_new_time_history_purposes_capacity(self):
        prior=json.loads((G/'qualification/resource-v2-readback.json').read_bytes())
        value=copy.deepcopy(prior)
        ns=dict(value=value,prior=prior,LIMITS=prior['limits'])
        check('no_new_time_or_debit_capacity',ns)
        for key in ('created_at','expires_at','historical_intents','purposes'):
            changed=copy.deepcopy(ns)
            changed['value'][key]='foreign' if key.endswith('_at') else []
            with self.assertRaisesRegex(ValueError,'no_new_time_or_debit_capacity'):check('no_new_time_or_debit_capacity',changed)
        v1=json.loads((G/'qualification/resource-readback.json').read_bytes())
        for key in ('created_at','expires_at','historical_intents','purposes','limits'):
            self.assertEqual(prior[key],v1[key])
        constants={n.targets[0].id:n.value.value for n in TREE.body if isinstance(n,ast.Assign)
            and isinstance(n.targets[0],ast.Name) and isinstance(n.value,ast.Constant)}
        self.assertEqual(constants['PRIOR_RESOURCE_PIN'],sha((G/'qualification/resource-v2-readback.json').read_bytes()))
        OBS['retained_deadline']=prior['expires_at']

    def test_source35_namespace_fullpin_and_own_entry_reject(self):
        src=ROOT/'04_reports/source35/manifest.json'
        check('exact_prequalification_source35',dict(source_ref={'path':str(src.relative_to(ROOT)),'sha256':'a'*64},SOURCE35=src,SOURCE35_PIN='a'*64,ROOT=ROOT))
        with self.assertRaisesRegex(ValueError,'exact_prequalification_source35'):
            check('exact_prequalification_source35',dict(source_ref={'path':str(src.relative_to(ROOT)),'sha256':'b'*64},SOURCE35=src,SOURCE35_PIN='a'*64,ROOT=ROOT))
        pins={'unit.py':'a'*64};ref={'path':'04_reports/unit','sha256':'b'*64}
        for bad in ('pins','manifest'):
            proof={'source_manifest':copy.deepcopy(ref),'source_pins':copy.deepcopy(pins)}
            if bad=='pins':proof['source_pins']['unit.py']='f'*64
            else:proof['source_manifest']['sha256']='f'*64
            with self.assertRaisesRegex(ValueError,'exact_authenticated_source_closure'):
                check('exact_authenticated_source_closure',dict(source_proof=proof,source_ref=ref,expected_pins=pins))
        with self.assertRaisesRegex(ValueError,'driver_bound_to_target'):
            check('driver_bound_to_target',dict(manifest={'files':[]},value={'runtime':ref}))
        target=ROOT/'04_reports/foreign/manifest.json'
        with self.assertRaisesRegex(ValueError,'exact_target_namespace'):
            check('exact_target_namespace',dict(target=target,EXPECTED_HERE=ROOT/'04_reports/expected/qualification',phase='qualification'))
        with self.assertRaisesRegex(ValueError,'actual_report_namespace'):
            check('actual_report_namespace',dict(ROOT=ROOT,Path=Path,HERE=ROOT/'04_reports/foreign',EXPECTED_HERE=ROOT/'04_reports/expected',__file__=str(DRIVER)))

    def test_both_fences_reject_resource_target_request_changes(self):
        for reason,prefix in (('fenced_invocation_snapshot_changed','locked'),('quiescent_invocation_snapshot_changed','last')):
            base=dict(value={'unit':'resource'},target_ref={'unit':'target'},request_ref={'unit':'request'},request='unit text',
                ROOT=ROOT,template_ref={'unit':'template'})
            class Reader:
                NATIVE_TEMPLATE={'unit':'template'}
                def checked(self,root,ref):return b'unit text'
            base['guard']=Reader()
            for key in ('value','target','request'):
                ns=dict(base)
                ns[prefix+'_value']=copy.deepcopy(base['value'])
                ns[prefix+'_target']=copy.deepcopy(base['target_ref'])
                ns[prefix+'_request']=copy.deepcopy(base['request_ref'])
                ns[prefix+'_'+key]={'unit':'foreign'}
                with self.assertRaisesRegex(ValueError,reason):check(reason,ns)

    def test_real_schema_and_pretty_row_canonical_raw_comparison(self):
        for path in ACTORS:self.assertEqual(json.loads(path.read_bytes())['schema_version'],'research_supply_migration_acceptance_v1')
        signature={'path':'unit-only-signature','sha256':'a'*64}
        event={'event_id':'UNIT_ONLY_NOT_ACCEPTANCE','value':1}
        canonical=json.dumps(event,separators=(',',':')).encode()+b'\n'
        pretty=json.dumps(event,indent=2).encode()+b'\n'
        self.assertNotEqual(sha(pretty),sha(canonical))
        class Decoder:
            decode=staticmethod(json.loads)
        base=dict(signature=signature,canonical_event_bytes=canonical,event_bytes=pretty,
            source_proof={'signature':signature,'registry_event_sha256':sha(canonical),'registry_event_id':event['event_id']},
            guard=Decoder(),hashlib=hashlib)
        check('exact_qualification_registry_event',base)
        for key in ('signature','registry_event_sha256','registry_event_id'):
            ns={**base,'source_proof':copy.deepcopy(base['source_proof'])};ns['source_proof'][key]='foreign'
            with self.assertRaisesRegex(ValueError,'exact_qualification_registry_event'):check('exact_qualification_registry_event',ns)
        OBS['canonical_comparison']='Exact predicate tested with differently encoded equal rows. No _accepted call mocked as successful.'

    def test_runtime_qualified_delta_all_fields_reject_change(self):
        keys=('consumer_migration_scope','consumer_owner_scope','original_source_pins','candidate_sources',
            'launcher_plan','scoped_review_resource','scoped_review_resource_reference','history_unchanged')
        qualified={key:{'unit':key} for key in keys}
        for key in keys:
            manifest=copy.deepcopy(qualified);manifest[key]={'unit':'foreign'}
            with self.assertRaisesRegex(ValueError,'runtime_qualified_delta_unchanged'):
                check('runtime_qualified_delta_unchanged',dict(manifest=manifest,qualified=qualified))

    def raw_stream_loop(self, root, folder, files):
        consumer=ast.parse(CONSUMER.read_bytes())
        loop=next(n for n in ast.walk(consumer) if isinstance(n,ast.For)
            and ast.unparse(n.iter)=="proof['files'].items()")
        spec=importlib.util.spec_from_file_location('independent_raw_guard',GUARD)
        guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
        namespace={'Q':types.SimpleNamespace(ROOT=root,require=require),
            'guard':guard,'folder':folder,'proof':{'files':files},'hashlib':hashlib}
        # The exact new consumer loop uses real physical/raw/hash readers.
        # Do not execute the capture/authority/signature/receipt-writing pipeline.
        exec(compile(ast.Module(body=[loop],type_ignores=[]),str(CONSUMER),'exec'),namespace)

    def stream_fixture(self, root, name, size):
        folder=root/'unit-native/qualification'
        path=folder/'capture/unit-run/unit-attempt'/(name+'.raw')
        path.parent.mkdir(parents=True,exist_ok=True)
        raw=b'x'*size
        path.write_bytes(raw)
        return folder,path,{'path':str(path.relative_to(root)),'sha256':sha(raw)}

    def test_consumer_2mib_plus_one_streams_accepted(self):
        with tempfile.TemporaryDirectory(dir=str(Path('/tmp').resolve())) as tmp:
            for name in ('stdout','stderr'):
                with self.subTest(name=name):
                    folder,_,ref=self.stream_fixture(Path(tmp),name,2*1024*1024+1)
                    self.raw_stream_loop(Path(tmp),folder,{name:ref})
        OBS['consumer_2mib_plus_one']='stdout and stderr actual loop accepted2097153 bytes with correct hash/canonical own-capture paths.'

    def test_consumer_8mib_exact_accepts_and_plus_one_rejects(self):
        with tempfile.TemporaryDirectory(dir=str(Path('/tmp').resolve())) as tmp:
            for name in ('stdout','stderr'):
                with self.subTest(name=name):
                    folder,_,ref=self.stream_fixture(Path(tmp),name,8388608)
                    self.raw_stream_loop(Path(tmp),folder,{name:ref})
                    folder,_,ref=self.stream_fixture(Path(tmp),name,8388609)
                    with self.assertRaisesRegex(ValueError,'file_bound'):
                        self.raw_stream_loop(Path(tmp),folder,{name:ref})
        OBS['consumer_8mib']='Both streams accept8388608, reject8388609 via original guard.raw file_bound.'

    def test_consumer_hash_mutation_rejects(self):
        with tempfile.TemporaryDirectory(dir=str(Path('/tmp').resolve())) as tmp:
            for name in ('stdout','stderr'):
                with self.subTest(name=name):
                    folder,path,ref=self.stream_fixture(Path(tmp),name,2*1024*1024+1)
                    ref['sha256']='f'*64
                    with self.assertRaisesRegex(ValueError,'raw_stream_hash'):
                        self.raw_stream_loop(Path(tmp),folder,{name:ref})
                    ref['sha256']=sha(path.read_bytes())
                    with path.open('r+b') as stream:stream.write(b'y')
                    with self.assertRaisesRegex(ValueError,'raw_stream_hash'):
                        self.raw_stream_loop(Path(tmp),folder,{name:ref})
        OBS['consumer_hash_mutations']='Wrong recorded hash and changed bytes at same canonical path reject for each raw stream.'

    def test_consumer_foreign_path_name_noncanonical_and_symlink_reject(self):
        with tempfile.TemporaryDirectory(dir=str(Path('/tmp').resolve())) as tmp:
            root=Path(tmp)
            for name in ('stdout','stderr'):
                folder,path,ref=self.stream_fixture(root,name,8)
                for bad in ('foreign-folder','wrong-name','absolute','parent','symlink','extra-key'):
                    changed=copy.deepcopy(ref)
                    if bad=='foreign-folder':
                        foreign=root/'other-native/capture'/(name+'.raw')
                        foreign.parent.mkdir(parents=True,exist_ok=True);foreign.write_bytes(b'x'*8)
                        changed['path']=str(foreign.relative_to(root))
                    elif bad=='wrong-name':changed['path']=str((path.parent/'other.raw').relative_to(root))
                    elif bad=='absolute':changed['path']=str(path)
                    elif bad=='parent':changed['path']='../foreign/'+name+'.raw'
                    elif bad=='symlink':
                        link=path.parent/('link-'+name+'.raw');link.symlink_to(path)
                        changed['path']=str(link.relative_to(root))
                    else:changed['bytes']=8
                    reason='raw_stream_reference' if bad=='extra-key' else 'raw_stream_custody' if bad in ('foreign-folder','wrong-name') else 'relative_path' if bad in ('absolute','parent') else 'physical_path'
                    with self.subTest(name=name,bad=bad),self.assertRaisesRegex(ValueError,reason):
                        self.raw_stream_loop(root,folder,{name:changed})
        OBS['consumer_custody']='Foreign folder, wrong basename, absolute/traversal path, symlink and extra reference key reject; no path/hash reader mocks.'

    def test_consumer_non_streams_keep_2mib_limit(self):
        with tempfile.TemporaryDirectory(dir=str(Path('/tmp').resolve())) as tmp:
            folder,_,ref=self.stream_fixture(Path(tmp),'stdout',2*1024*1024+1)
            with self.assertRaisesRegex(ValueError,'file_bound'):
                self.raw_stream_loop(Path(tmp),folder,{'result':ref})
        OBS['consumer_other_files']='Non-stream result key still rejects2MiB+1 with original guard.checked.'

    def test_consumer_has_no_refresh_sign_or_dispatch_calls(self):
        tree=ast.parse(CONSUMER.read_bytes())
        called={ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n,ast.Call)}
        self.assertFalse(any(x.endswith(('.refresh','.run','.sign','.register','.dispatch')) for x in called))
        self.assertIn('accepted_reader._accepted',called)
        self.assertIn('runner.inline_capture',called)
        OBS['consumer_actions']='Reads/recomputes and freezes derived receipts only; not executed here. No refresh/sign/economic dispatch call in source.'

def main():
    log=io.StringIO()
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FocusedChecks))
    after={str(p):sha(p.read_bytes()) for p in PATHS}
    out={'schema_version':'independent_latest_driver_predicate_review_v1','inputs_before':BEFORE,'inputs_after':after,
        'inputs_unchanged':BEFORE==after,'tests':{'run':result.testsRun,'errors':len(result.errors),'failures':len(result.failures),'raw':log.getvalue()},
        'observations':OBS,'remaining_confirmed_blockers':[],
        'resolved_historical_findings':['CONSUMER_RAW_CAPTURE_READER_LIMIT'],
        'scope':'Pure exact driver predicates + exact consumer stream loop with real physical/raw/hash readers only. No authority success, source installation, launch, signing, refresh or Registry was executed.',
        'qualified':False,'signed':False,'paid_calls':0,'old_builder_or_legacy_tests_run':0,'scratch':'canonical /tmp, auto-cleaned'}
    print(json.dumps(out,indent=2,sort_keys=True))
    return not(result.wasSuccessful() and BEFORE==after)

if __name__=='__main__':raise SystemExit(main())
