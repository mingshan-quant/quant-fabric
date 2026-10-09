"""Bounded010 regression of qualified009R2 gates and actual collector."""
import sys,types,io,json,unittest
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;INPUTS=HERE/'inputs'
sys.path.insert(0,str(INPUTS))
source=(INPUTS/'test_maintenance010.py').read_text()
assert source.count("EVIDENCE=OUT/'invocation-tests'")==1
source=source.replace("EVIDENCE=OUT/'invocation-tests'",'EVIDENCE=Path('+repr(str(HERE/'tests'))+')')
t=types.ModuleType('fixed_fixture');t.__file__=str(INPUTS/'test_maintenance010.py')
exec(compile(source,t.__file__,'exec'),t.__dict__)
r=t.runner;c=t.c;collector=t.collector
class Checks(t.Tests):
    def setUp(self):
        super().setUp()
        (self.base/'caller-r2').mkdir()
        p=self.base/'caller-r2/run_maintenance010.py';p.write_bytes((INPUTS/'caller-r2/run_maintenance010.py').read_bytes());self.patch(r,'__file__',str(p))
    def response(self,mode):
        x=super().response(mode)
        if mode=='dryrun':x['manifest'].update(canonical_transaction=None,post_write_confirmations=[])
        return x
    def good(self):
        with t.mock.patch.object(r.subprocess,'run',side_effect=self.fake):self.assertEqual(self.invoke('dryrun'),0)
    def no_ingest(self):
        with t.mock.patch.object(r.subprocess,'run') as call,self.assertRaises((ValueError,FileNotFoundError)):self.invoke('ingest')
        call.assert_not_called();self.assertFalse((self.base/'ingest-010.intent.json').exists())
    def check_original_dryrun_sideeffect_counterexample(self):
        def bad(args,**kw):
            kw['stdout'].write(c.encode(t.Tests.response(self,'dryrun')));return t.subprocess.CompletedProcess(args,0)
        with t.mock.patch.object(r.subprocess,'run',side_effect=bad) as call:self.assertEqual(self.invoke('dryrun'),2)
        self.assertEqual(call.call_count,1);self.no_ingest()
        value=json.loads((self.base/'dryrun-010.result.json').read_bytes())
        self.assertFalse(value['qualified']);self.assertIn('UNKNOWN',value['state'])
        (t.EVIDENCE/'SIDE_EFFECT_REJECTED.json').write_bytes(c.encode(value))
    def check_dryrun_missing_and_confirmation_only(self):
        for field,value,delete in [('canonical_transaction',None,True),('canonical_transaction',{},False),('post_write_confirmations',None,True),('post_write_confirmations',[{'ok':True}],False)]:
            v=self.response('dryrun')
            if delete:del v['manifest'][field]
            else:v['manifest'][field]=value
            with self.subTest(field=field,delete=delete),self.assertRaises(ValueError):r.accepted(c.encode(v),'dryrun')
    def check_original_raw_stdout_drift_counterexample(self):
        self.good();(self.base/'dryrun-010.stdout').write_bytes(b'{"tampered":true}');self.no_ingest()
    def check_raw_stderr_drift(self):
        self.good();(self.base/'dryrun-010.stderr').write_bytes(b'tampered');self.no_ingest()
    def check_rewritten_digest_not_enough(self):
        self.good();raw=c.encode(t.Tests.response(self,'dryrun'));(self.base/'dryrun-010.stdout').write_bytes(raw)
        p=self.base/'dryrun-010.result.json';v=json.loads(p.read_bytes());v.update(stdout_sha256=c.sha(raw),manifest=json.loads(raw)['manifest']);p.write_bytes(c.encode(v));self.no_ingest()
    def check_saved_result_wire_mismatch(self):
        self.good();p=self.base/'dryrun-010.result.json';original=p.read_bytes()
        for field,value in [('manifest',{}),('evidence_path','changed'),('returncode',2),('state','UNKNOWN'),('canonical_commit',101)]:
            with self.subTest(field=field):
                v=json.loads(original);v[field]=value;p.write_bytes(c.encode(v));self.no_ingest()
    def check_pool_both_phases_before_intent_under_shared_lock(self):
        actual=t.pool010.snapshot;seen=[]
        def snap(generation):
            mode='dryrun' if generation is None else 'ingest'
            self.assertFalse((self.base/(mode+'-010.intent.json')).exists())
            with (self.base/'invocation010.lock').open('a') as f:
                with self.assertRaises(BlockingIOError):r.fcntl.flock(f,r.fcntl.LOCK_EX|r.fcntl.LOCK_NB)
            seen.append(generation);return actual(generation)
        with t.mock.patch.object(t.pool010,'snapshot',side_effect=snap):self.prepare()
        self.assertEqual(seen,[None,'g163'])
    def check_old_009_and_pin_or_package_review_drift(self):
        original=json.loads(json.dumps(self.review))
        mutations=[('caller_sha256',dict(original['caller_sha256'],run_maintenance010_py='unused'))]
        # Exact prior runner hash cannot authorize this010 runner.
        bad=dict(original['caller_sha256']);bad['run_maintenance010.py']='22aff8441fb64afb145a9d5cb9118e9119d5c73c47eecbbc7d6e53e0e253b447'
        mutations=[('caller_sha256',bad),('approved_input_sha256',{'qf-ft-upgrade-capacity-20261007-windows-private-preflight-009.json':c.INPUT_SHA}),('package_review_sha256','0'*64)]
        mutations += [('pins',dict(c.PINS,**{k:'0'*64})) for k in c.PINS]
        for key,value in mutations:
            v=dict(original);v[key]=value;raw=c.encode(v);(self.base/'review/maintenance-ingestion-163.json').write_bytes(raw);self.reviewsha=c.sha(raw)
            with self.subTest(key=key),t.mock.patch.object(r.subprocess,'run') as call,self.assertRaises(ValueError):self.invoke('dryrun')
            call.assert_not_called()
    def check_collector_actual_read_budget(self):
        rows=[];raw=c.encode({'task_id':c.TASK});raw+=b' '*(256*1024-len(raw))
        for i in range(17):
            name=f'bounded-{i}.json';(self.root/'03_evidence/inbox'/name).write_bytes(raw)
            rows.append({'ledger_path':str(self.root/'14_ledgers/evidence_index.jsonl'),'commit_seq':101+i,'payload':{'stored_as':name,'content_sha256':c.sha(raw),'size_bytes':len(raw)}})
        actual=collector.read_small_report;reads=[]
        def read(path,digest,size):
            value=actual(path,digest,size);reads.append(len(value));return value
        with t.mock.patch.object(collector,'read_small_report',side_effect=read):out=collector.evidence(rows)
        self.assertEqual(len(reads),16);self.assertEqual(sum(reads),4194304)
        self.assertEqual(out[-1]['readback'],'UNAVAILABLE_OR_MISMATCH');self.assertIn('budget',out[-1]['error'])
        self.assertTrue(all(x['readback']=='MATCHED' for x in out[:16]))
        (t.EVIDENCE/'COLLECTOR_BUDGET.json').write_bytes(c.encode({'reports_offered':17,'reports_read':len(reads),'bytes_read':sum(reads),'reads':reads,'last':out[-1]}))
    def check_collector_database_closed_on_error(self):
        intent=self.prepare();actual=c.database;closed=[]
        class Proxy:
            def __init__(self):self.db=actual()
            def __getattr__(self,name):return getattr(self.db,name)
            def close(self):closed.append(True);self.db.close()
        with t.mock.patch.object(c,'database',side_effect=Proxy),t.mock.patch.object(collector,'selected_rows',side_effect=ValueError('test_fail')):
            # Make the captured range nonempty without changing production.
            self.insert(101,self.pending())
            with self.assertRaisesRegex(ValueError,'test_fail'):collector.collect(intent)
        self.assertEqual(closed,[True])
    check_wait_no_intent=t.Tests.test_unconverged_pool_waits_without_intent_then_same_generation_passes
    check_samegeneration=t.Tests.test_generation_drift_no_call
    check_pure_gate_drift=t.Tests.test_pure_gate_denial_and_source_drift_before_intent
    check_duplicate=t.Tests.test_success_and_duplicate_refusal
    check_unknown=t.Tests.test_unknown_preserved_no_retry
    check_collector_raw=t.Tests.test_collector_long_raw_and_wrong_row_exclusion
    check_command=t.Tests.test_exact_bootstrap_command
suite=unittest.TestSuite(Checks(n) for n in sorted(dir(Checks)) if n.startswith('check_'))
stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
(t.EVIDENCE/'LOG.txt').write_text(stream.getvalue())
(t.EVIDENCE/'RESULTS.json').write_text(json.dumps({'tests':result.testsRun,'passed':result.wasSuccessful(),'failures':len(result.failures),'errors':len(result.errors),'audit_denials':t.AUDIT,'native_execution':False,'real_bootstrap_calls':0,'network_calls':0,'source_suite_repeated':False},indent=2)+'\n')
print(stream.getvalue());raise SystemExit(not result.wasSuccessful() or bool(t.AUDIT))
