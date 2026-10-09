"""Affected R2 tests only; isolated original fixture, all transport doubled."""
import sys,types,io,json,unittest
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
INPUTS=HERE.parent/'inputs'
sys.path.insert(0,str(INPUTS))
source=(INPUTS/'test_maintenance009.py').read_text()
assert source.count("EVIDENCE=OUT/'invocation-tests'")==1
source=source.replace("EVIDENCE=OUT/'invocation-tests'",'EVIDENCE=Path('+repr(str(HERE/'tests'))+')')
t=types.ModuleType('original_fixture');t.__file__=str(INPUTS/'test_maintenance009.py')
exec(compile(source,t.__file__,'exec'),t.__dict__)
c=t.c
r=types.ModuleType('reviewed_r2');r.__file__=str(HERE/'run_maintenance009.py')
exec(compile(Path(r.__file__).read_bytes(),r.__file__,'exec'),r.__dict__)
t.runner=r
class Checks(t.Tests):
    def setUp(self):
        super().setUp()
        (self.base/'caller-r2').mkdir()
        p=self.base/'caller-r2/run_maintenance009.py';p.write_bytes((HERE/'run_maintenance009.py').read_bytes())
        self.patch(r,'__file__',str(p))
        self.review['caller_sha256']['run_maintenance009.py']=c.sha(p.read_bytes())
        # Use actual issued package review bytes, not a newly invented package qualification.
        raw=(HERE.parent/'results.json').read_bytes()
        (self.base/'review/results.json').write_bytes(raw)
        self.review['package_review_sha256']=c.sha(raw)
        self.save_review()
    def save_review(self):
        raw=c.encode(self.review);(self.base/'review/maintenance-ingestion-162.json').write_bytes(raw);self.reviewsha=c.sha(raw)
    def response(self,mode):
        x=super().response(mode)
        if mode=='dryrun':x['manifest'].update(canonical_transaction=None,post_write_confirmations=[])
        return x
    def good(self):
        with t.mock.patch.object(r.subprocess,'run',side_effect=self.fake):self.assertEqual(self.invoke('dryrun'),0)
    def no_ingest(self):
        with t.mock.patch.object(r.subprocess,'run') as call,self.assertRaises((ValueError,FileNotFoundError)):self.invoke('ingest')
        call.assert_not_called();self.assertFalse((self.base/'ingest-009.intent.json').exists())
    def check_original_commit_counterexample_closed(self):
        def bad(args,**kw):
            kw['stdout'].write(c.encode(t.Tests.response(self,'dryrun')))
            return t.subprocess.CompletedProcess(args,0)
        with t.mock.patch.object(r.subprocess,'run',side_effect=bad) as call:self.assertEqual(self.invoke('dryrun'),2)
        self.assertEqual(call.call_count,1);self.no_ingest()
        result=json.loads((self.base/'dryrun-009.result.json').read_bytes())
        self.assertFalse(result['qualified']);self.assertIn('UNKNOWN',result['state'])
        (t.EVIDENCE/'closed_commit_counterexample.json').write_bytes(c.encode(result))
    def check_dryrun_sideeffect_variants(self):
        for key,value,remove in [('canonical_transaction',{},False),('canonical_transaction',None,True),('post_write_confirmations',[{'ok':True}],False),('post_write_confirmations',None,True)]:
            x=self.response('dryrun');m=x['manifest']
            if remove:del m[key]
            else:m[key]=value
            with self.subTest(key=key,remove=remove),self.assertRaises(ValueError):r.accepted(c.encode(x),'dryrun')
    def check_original_wire_counterexample_closed(self):
        self.good();(self.base/'dryrun-009.stdout').write_bytes(b'{"tampered":true}');self.no_ingest()
    def check_stderr_drift(self):
        self.good();(self.base/'dryrun-009.stderr').write_bytes(b'changed');self.no_ingest()
    def check_raw_revalidated_even_if_hash_rewritten(self):
        self.good();raw=c.encode(t.Tests.response(self,'dryrun'))
        (self.base/'dryrun-009.stdout').write_bytes(raw)
        p=self.base/'dryrun-009.result.json';v=json.loads(p.read_bytes());v.update(stdout_sha256=c.sha(raw),manifest=json.loads(raw)['manifest']);p.write_bytes(c.encode(v));self.no_ingest()
    def check_result_manifest_evidence_terminal_drift(self):
        self.good();p=self.base/'dryrun-009.result.json';original=p.read_bytes()
        for key,val in [('manifest',{}),('evidence_path','different'),('returncode',2),('state','UNKNOWN'),('canonical_commit',101),('stderr_sha256','a'*64)]:
            with self.subTest(key=key):
                v=json.loads(original);v[key]=val;p.write_bytes(c.encode(v));self.no_ingest()
        p.write_bytes(original)
    def check_old_runner_hash_qualification_refused(self):
        self.review['caller_sha256']['run_maintenance009.py']=c.sha((INPUTS/'run_maintenance009.py').read_bytes());self.save_review()
        with t.mock.patch.object(r.subprocess,'run') as call,self.assertRaisesRegex(ValueError,'caller_review_binding'):self.invoke('dryrun')
        call.assert_not_called()
    def check_old_attempt_binding_cannot_migrate(self):
        self.good();p=self.base/'dryrun-009.result.json';v=json.loads(p.read_bytes());v['bindings']['runner_sha256']=c.sha((INPUTS/'run_maintenance009.py').read_bytes());p.write_bytes(c.encode(v));self.no_ingest()
    def check_original_scope_owner_boot_cli_and_package_review(self):
        for pin in ('scope','owner','bootstrap','CLI'):
            saved=self.review['pins'];self.review['pins']=dict(saved,**{pin:'0'*64});self.save_review()
            with t.mock.patch.object(r.subprocess,'run') as call,self.assertRaisesRegex(ValueError,'pins_required'):self.invoke('dryrun')
            call.assert_not_called();self.review['pins']=saved
        self.review['package_review_sha256']='0'*64;self.save_review()
        with t.mock.patch.object(r.subprocess,'run') as call,self.assertRaisesRegex(ValueError,'identity_mismatch'):self.invoke('dryrun')
        call.assert_not_called()
    def check_shared_parent_lock_and_correct_runner_directory(self):
        with (self.base/'invocation009.lock').open('a') as f:
            r.fcntl.flock(f,r.fcntl.LOCK_EX|r.fcntl.LOCK_NB)
            with t.mock.patch.object(r.subprocess,'run') as call,self.assertRaises(BlockingIOError):self.invoke('dryrun')
            call.assert_not_called()
        with t.mock.patch.object(r,'__file__',str(self.base/'run_maintenance009.py')),self.assertRaisesRegex(ValueError,'fixed_hub_candidate_directory'):self.invoke('dryrun')
    def check_wire_recheck_preintent_under_lock(self):
        self.good();real=c.pinned
        def pinned(path,expected):
            if path.name=='dryrun-009.stdout':
                self.assertFalse((self.base/'ingest-009.intent.json').exists())
                with (self.base/'invocation009.lock').open('a') as f:
                    with self.assertRaises(BlockingIOError):r.fcntl.flock(f,r.fcntl.LOCK_EX|r.fcntl.LOCK_NB)
            return real(path,expected)
        with t.mock.patch.object(c,'pinned',side_effect=pinned),t.mock.patch.object(r.subprocess,'run',side_effect=self.fake):self.assertEqual(self.invoke('ingest'),0)
    check_success_once_and_duplicate=t.Tests.test_success_and_duplicate_refusal
    check_pool_wait_no_intent=t.Tests.test_unconverged_pool_waits_without_intent_then_same_generation_passes
    check_unknown_preserved=t.Tests.test_unknown_preserved_no_retry
    check_generation_drift=t.Tests.test_generation_drift_no_call
    check_exact_original_bootstrap=t.Tests.test_exact_bootstrap_command
    check_collector_compatible=t.Tests.test_collector_long_raw_and_wrong_row_exclusion
stream=io.StringIO();suite=unittest.TestSuite(Checks(n) for n in sorted(dir(Checks)) if n.startswith('check_'))
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
(t.EVIDENCE/'LOG.txt').write_text(stream.getvalue())
(t.EVIDENCE/'RESULTS.json').write_text(json.dumps({'tests':result.testsRun,'passed':result.wasSuccessful(),'failures':len(result.failures),'errors':len(result.errors),'audit_denials':t.AUDIT,'actual_dispatches':0,'network_calls':0,'production_writes':0,'runner_sha256':c.sha((HERE/'run_maintenance009.py').read_bytes()),'actual_package_review_sha256':c.sha((HERE.parent/'results.json').read_bytes())},indent=2)+'\n')
print(stream.getvalue());raise SystemExit(not result.wasSuccessful() or bool(t.AUDIT))
