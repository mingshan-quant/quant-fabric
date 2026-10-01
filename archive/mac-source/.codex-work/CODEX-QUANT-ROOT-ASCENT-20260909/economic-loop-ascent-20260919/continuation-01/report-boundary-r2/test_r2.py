"""Actual 0002 snapshot: renderer order, historical custody and producer tests."""
import copy,hashlib,importlib.util,io,json,random,shutil,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
sys.dont_write_bytecode=True
D=Path(__file__).resolve().parent;C=D.parent
sys.path.insert(0,str(D/'fixture/10_scripts'))
import reporting_dimensions as dims
def module(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
migration=module(D/'migrate_0003.py','_migration_r2_test')
FOLDER='04_reports/operating_daily/'+migration.RID

class Sender:
    def __init__(self,mod):self.mod=mod;self.preflights=[];self.sends=0
    def preflight(self,body):
        self.preflights.append(body);return self.mod._single_body_guard(body,body.decode(),4000)
    def __call__(self,*args):self.sends+=1;raise AssertionError('NO_SEND_ALLOWED')

class R2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=D,prefix='local-fixture-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'root';shutil.copytree(D/'fixture',self.root)
        self.mod=module(self.root/'10_scripts/operating_report.py','_r2_live_fixture')
        self.old=module(D/'preimage/operating_report.py','_r2_old_fixture')
        self.plan=json.loads((D/'plan.json').read_bytes());self.folder=self.root/FOLDER
        self.report=json.loads((self.folder/'revisions/0002.json').read_bytes())
        self.stored=(self.folder/'revisions/0002.md').read_bytes()
        self.historical=migration.historical_order(self.report,dims)
        self.history={row['path']:(self.root/row['path']).read_bytes() for row in self.plan['immutable_history']}
        self.pointer=(self.folder/'current.json').read_bytes()
        self.sender=Sender(self.mod);self.hooks=(self.mod.read_ready,self.mod.locked,self.mod.render_markdown)
        def collector(root,*,window_end,observed_at):
            value=copy.deepcopy(self.historical)
            value['events']=value.pop('changes')+value.pop('corrections')
            value['source_observed_at']=self.mod.iso(observed_at)
            return value
        self.collector=collector;self.mod.collect_snapshot=collector
        # generate's default captures the native collector: explicitly replace it
        # only in this local fixture, never in the staged migration.
        original=self.mod.generate
        self.mod.generate=lambda *a,**kw:original(*a,collector=self.collector,**kw)
    def run_migration(self,apply=True):
        return migration.migrate(self.root,self.plan,self.mod,self.old,dims,self.sender,apply=apply)
    def preserved(self):
        for name,raw in self.history.items():self.assertEqual((self.root/name).read_bytes(),raw)
        self.assertEqual((self.mod.read_ready,self.mod.locked,self.mod.render_markdown),self.hooks)
        self.assertEqual(self.sender.sends,0)
    def test_preimage_reproduces_native_1888_1918_failure(self):
        self.assertEqual(self.old.render_markdown(self.historical).encode(),self.stored)
        self.assertEqual(len(self.stored.decode()),1888)
        self.assertEqual(len(self.old.render_markdown(self.report)),1918)
        self.assertIsNone(self.old.read_ready(self.folder,self.old.stamp(migration.END)))
        self.assertEqual(self.old.json_bytes(self.historical),self.old.json_bytes(self.report))
    def test_exact_historical_pair_validates_all_old_checks(self):
        ready=migration.historical_pair(self.root,self.plan,self.old,dims)
        self.assertEqual(ready[1],self.stored);self.assertEqual(ready[0],self.report)
        self.preserved()
    def test_new_render_roundtrip_preserves_body_without_mutating_input(self):
        before=copy.deepcopy(self.historical)
        a=self.mod.render_markdown(self.historical)
        b=self.mod.render_markdown(json.loads(self.mod.json_bytes(self.historical)))
        self.assertEqual(a,b);self.assertEqual(before,self.historical)
        self.assertLessEqual(len(a),3900);self.sender.preflight(a.encode())
        self.assertIn('admission=2/0/2',a);self.assertIn('engineering_failures=0/0/0',a)
    def test_dictionary_permutations_do_not_change_render(self):
        expected=self.mod.render_markdown(self.report);rng=random.Random(203)
        def shuffled(v):
            if isinstance(v,dict):
                rows=list(v.items());rng.shuffle(rows);return {k:shuffled(x) for k,x in rows}
            if isinstance(v,list):return [shuffled(x) for x in v]
            return v
        for _ in range(20):self.assertEqual(self.mod.render_markdown(shuffled(self.report)),expected)
    def test_current_0002_is_not_blessed_by_new_reader(self):
        self.assertIsNone(self.mod.read_ready(self.folder,self.mod.stamp(migration.END)))
    def test_preview_no_report_write(self):
        result=self.run_migration(False);self.assertEqual(result['status'],'PREVIEW_ONLY_NO_REPORT_WRITE')
        self.assertEqual((self.folder/'current.json').read_bytes(),self.pointer)
        self.assertFalse((self.folder/'revisions/0003.json').exists());self.preserved()
    def test_native_producer_append_three_and_cold_reader(self):
        result=self.run_migration();self.assertTrue(result['cold_read_ready'])
        ready=self.mod.read_ready(self.folder,self.mod.stamp(migration.END))
        self.assertEqual(ready[0]['revision'],3);self.assertEqual(ready[0]['supersedes_revision'],2)
        self.assertTrue(self.sender.preflights);self.preserved()
    def test_replay_does_not_create_four(self):
        self.run_migration();result=self.run_migration()
        self.assertEqual(result['status'],'REVISION_THREE_ALREADY_READY_NO_REGEN')
        self.assertFalse((self.folder/'revisions/0004.json').exists());self.preserved()
    def test_mutation_each_historical_subject_blocks(self):
        for name,raw in self.history.items():
            with self.subTest(name=name):
                p=self.root/name;p.write_bytes(b'changed-fixture')
                with self.assertRaisesRegex(ValueError,'HASH_MISMATCH'):self.run_migration()
                self.assertFalse((self.folder/'revisions/0003.json').exists());p.write_bytes(raw)
    def test_unproven_bucket_order_fails(self):
        changed=copy.deepcopy(self.report);changed['separations']['items']=[]
        with self.assertRaisesRegex(ValueError,'BUCKET_ORDER_INCOMPLETE'):migration.historical_order(changed,dims)
    def test_wrong_frozen_renderer_cannot_reconstruct(self):
        self.old.render_markdown=lambda r:'wrong'
        with self.assertRaisesRegex(ValueError,'EXACT_RENDER_FAILED'):self.run_migration()
    def test_partial_three_preserved_no_overwrite(self):
        p=self.folder/'revisions/0003.json';p.write_bytes(b'partial')
        with self.assertRaisesRegex(ValueError,'PARTIAL_OR_FOREIGN'):self.run_migration()
        self.assertEqual(p.read_bytes(),b'partial');self.assertFalse((self.folder/'revisions/0004.json').exists())
    def test_send_marker_blocks_before_publication(self):
        (self.folder/'delivery.json').write_text('{"status":"ATTEMPTING"}')
        with self.assertRaisesRegex(ValueError,'SEND_MARKER'):self.run_migration()
        self.assertFalse((self.folder/'revisions/0003.json').exists())
    def test_preflight_failure_blocks_before_revision_write(self):
        self.sender.preflight=lambda body:(_ for _ in ()).throw(ValueError('TEST_PREFLIGHT'))
        with self.assertRaisesRegex(ValueError,'TEST_PREFLIGHT'):self.run_migration()
        self.assertFalse((self.folder/'revisions/0003.json').exists());self.preserved()
    def test_interrupted_native_publication_preserves_history_and_blocks_replay(self):
        original=self.mod.atomic_write
        def fail_after_json(path,raw):
            original(path,raw)
            if Path(path)==self.folder/'revisions/0003.json':raise OSError('TEST_INTERRUPTED_PUBLICATION')
        with patch.object(self.mod,'atomic_write',side_effect=fail_after_json):
            with self.assertRaisesRegex(OSError,'INTERRUPTED'):self.run_migration()
        partial=(self.folder/'revisions/0003.json').read_bytes()
        self.assertEqual((self.folder/'current.json').read_bytes(),self.pointer)
        self.preserved()
        with self.assertRaisesRegex(ValueError,'PARTIAL_OR_FOREIGN'):self.run_migration()
        self.assertEqual((self.folder/'revisions/0003.json').read_bytes(),partial)
        self.assertFalse((self.folder/'revisions/0004.json').exists())
    def test_unknown_source_blocks_migration_not_masked(self):
        for field in ('canonical','separations'):
            if field=='canonical':self.historical['source_watermarks']['canonical']['status']='UNKNOWN'
            else:self.historical['separations']['status']='UNKNOWN'
            with self.assertRaisesRegex(ValueError,'SOURCE_NOT_READY'):self.run_migration()
            self.assertFalse((self.folder/'revisions/0003.json').exists())
    def test_unknown_and_high_failure_visible_and_roundtrip_stable(self):
        report=copy.deepcopy(self.historical)
        report['reporting_health']['first_blocker']='REPORT_CANONICAL_SOURCE_UNAVAILABLE'
        report['reporting_health']['canonical']['failure_reason']='TEST_AUTHENTICATION_FAILURE'
        report['metrics']['engineering_failures']['value']=9
        report['metrics']['control_attempts_without_result']['value']=7
        report['separations']={'status':'UNKNOWN','reason':'TEST_SOURCE_NOT_READ'}
        body=self.mod.render_markdown(report)
        for s in ('REPORT_CANONICAL_SOURCE_UNAVAILABLE','TEST_AUTHENTICATION_FAILURE','TEST_SOURCE_NOT_READ','工程失败 9','领取后无结果 7','UNKNOWN'):
            self.assertIn(s,body)
        self.assertEqual(body,self.mod.render_markdown(json.loads(self.mod.json_bytes(report))))
    def test_unknown_dimension_reason_priority_stable(self):
        report=copy.deepcopy(self.report)
        for d in report['seven_dimensions']['dimensions']:
            for name,v in d['metrics'].items():v.update(value=None,reason='TEST_'+name)
        self.assertEqual(self.mod.render_markdown(report),self.mod.render_markdown(json.loads(self.mod.json_bytes(report))))
    def test_normal_compact_boundary_exact_3900_and_3901(self):
        import ast
        tree=ast.parse((D/'candidate/operating_report.py').read_bytes())
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='render_markdown')
        function=copy.deepcopy(function);function.name='_full_before_compact'
        function.body=[n for n in function.body if not (
            isinstance(n,ast.If) and isinstance(n.test,ast.Compare)
            and any(isinstance(x,ast.Constant) and x.value==3900 for x in n.test.comparators))]
        namespace=dict(self.mod.__dict__)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[])),'<test-only-full-render>','exec'),namespace)
        full=namespace['_full_before_compact']
        report=copy.deepcopy(self.historical);report.pop('seven_dimensions')
        report['changes']=[{'kind':'readonly_attestation','identity':{'task_id':''},'status':'completed','result_status':'success'}]
        while len(full(report))<3902-180:
            report['changes'].append(copy.deepcopy(report['changes'][0]))
        base=len(full(report));self.assertLess(base,3899)
        for size in (3899,3900,3901,3902):
            value=copy.deepcopy(report);value['changes'][0]['identity']['task_id']='X'*(size-base)
            self.assertEqual(len(full(value)),size)
            cold=json.loads(self.mod.json_bytes(value))
            with patch.object(self.mod,'_compact_operating_markdown',wraps=self.mod._compact_operating_markdown) as compact:
                body=self.mod.render_markdown(value)
                self.assertEqual(compact.call_count,int(size>3900))
            self.assertEqual(body,self.mod.render_markdown(cold))
            self.assertLessEqual(len(body),3900)

    def test_only_rendering_functions_ast_changed(self):
        import ast
        before=ast.parse((D/'preimage/operating_report.py').read_bytes())
        after=ast.parse((D/'candidate/operating_report.py').read_bytes())
        def rest(tree):return [ast.dump(n,include_attributes=False) for n in tree.body if getattr(n,'name',None) not in {'_compact_operating_markdown','render_markdown'}]
        self.assertEqual(rest(before),rest(after))

if __name__=='__main__':
    import argparse,ast
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=D/'test-results.json')
    args=parser.parse_args();output=args.output.resolve();output.relative_to(D)
    log=io.StringIO();suite=unittest.defaultTestLoader.loadTestsFromTestCase(R2Tests)
    # Reuse the six original compact behavior tests with only the candidate binding changed.
    retained=ast.parse((D/'test_support/test_compact.py').read_bytes())
    cls=next(n for n in retained.body if isinstance(n,ast.ClassDef) and n.name=='Compact')
    namespace={'unittest':unittest,'copy':copy,'__name__':'retained_compact',
        'REPORT':json.loads((D/'fixture'/FOLDER/'revisions/0001.json').read_bytes()),
        'r':module(D/'candidate/operating_report.py','_retained_r2_candidate'),
        'old':module(D/'test_support/legacy_report.py','_retained_precompact')}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),'<retained-tests>','exec'),namespace)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(namespace['Compact']))
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    value={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
           'output':log.getvalue(),'hub_writes':0,'sends':0,'paid_calls':0,
           'scope':'actual captured revision0002; actual generator with local fixture collector; cold candidate reader',
           'native_collect_and_native_sender':'MAIN_PENDING',
           'candidate_sha256':hashlib.sha256((D/'candidate/operating_report.py').read_bytes()).hexdigest()}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(value,indent=2)+'\n')
    print(json.dumps({k:v for k,v in value.items() if k!='output'},indent=2))
    if not result.wasSuccessful():print(log.getvalue())
    raise SystemExit(not result.wasSuccessful())
