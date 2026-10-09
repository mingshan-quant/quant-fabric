"""Own counterexamples plus narrow positive controls. No native/SSH/process/network."""
import sys,json,io,unittest
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'inputs'))
import test_maintenance009 as t
c=t.c;runner=t.runner;mock=t.mock
class Independent(t.Tests):
    def response(self,mode):
        r=super().response(mode)
        if mode=='dryrun':
            r['manifest']['canonical_transaction']=None
            r['manifest']['post_write_confirmations']=[]
        return r
    def check_dryrun_commit_is_not_rejected(self):
        def fake(args,**kw):
            mode='dryrun' if '--dry-run' in args else 'ingest'
            r=t.Tests.response(self,mode)
            kw['stdout'].write(c.encode(r))
            return t.subprocess.CompletedProcess(args,0)
        with mock.patch.object(runner.subprocess,'run',side_effect=fake) as call:
            self.assertEqual(self.invoke('dryrun'),0)
            self.assertEqual(self.invoke('ingest'),0)
            self.assertEqual(call.call_count,2)
        result=json.loads((self.base/'dryrun-009.result.json').read_bytes())
        self.assertTrue(result['qualified'])
        self.assertEqual(result['manifest']['canonical_transaction']['commit_seq'],101)
        (t.EVIDENCE/'COUNTEREXAMPLE_DRYRUN_COMMIT.json').write_bytes(c.encode(result))
    def check_tampered_dryrun_wire_is_not_rejected(self):
        with mock.patch.object(runner.subprocess,'run',side_effect=self.fake):self.assertEqual(self.invoke('dryrun'),0)
        before=(self.base/'dryrun-009.stdout').read_bytes()
        (self.base/'dryrun-009.stdout').write_bytes(b'{"tampered":true}')
        with mock.patch.object(runner.subprocess,'run',side_effect=self.fake) as call:
            self.assertEqual(self.invoke('ingest'),0)
            self.assertEqual(call.call_count,1)
        result=json.loads((self.base/'ingest-009.result.json').read_bytes())
        (t.EVIDENCE/'COUNTEREXAMPLE_WIRE_DRIFT.json').write_bytes(c.encode({'before':c.sha(before),'after':c.sha((self.base/'dryrun-009.stdout').read_bytes()),'ingest_result':result}))
    def check_pool_gate_under_lock_before_intent(self):
        real=t.pool009.snapshot
        def snapshot(generation):
            self.assertFalse((self.base/'dryrun-009.intent.json').exists())
            with (self.base/'invocation009.lock').open('a') as lock:
                with self.assertRaises(BlockingIOError):runner.fcntl.flock(lock,runner.fcntl.LOCK_EX|runner.fcntl.LOCK_NB)
            return real(generation)
        with mock.patch.object(t.pool009,'snapshot',side_effect=snapshot),mock.patch.object(runner.subprocess,'run',side_effect=self.fake):
            self.assertEqual(self.invoke('dryrun'),0)
    check_wait_no_intent=t.Tests.test_unconverged_pool_waits_without_intent_then_same_generation_passes
    check_gate_drift=t.Tests.test_pure_gate_denial_and_source_drift_before_intent
    check_generation=t.Tests.test_generation_drift_no_call
    check_duplicate=t.Tests.test_success_and_duplicate_refusal
    check_unknown=t.Tests.test_unknown_preserved_no_retry
    check_caller_binding=t.Tests.test_caller_hash_drift_no_call
    check_collector=t.Tests.test_collector_long_raw_and_wrong_row_exclusion
suite=unittest.TestSuite(Independent(n) for n in sorted(dir(Independent)) if n.startswith('check_'))
stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
log=stream.getvalue();(t.EVIDENCE/'INDEPENDENT_LOG.txt').write_text(log)
(t.EVIDENCE/'INDEPENDENT_RESULTS.json').write_text(json.dumps({'tests':result.testsRun,'successful':result.wasSuccessful(),'failures':len(result.failures),'errors':len(result.errors),'audit_denials':t.AUDIT,'counterexamples_are_expected_observations':True,'native_executed':False},indent=2)+'\n')
print(log)
raise SystemExit(not result.wasSuccessful())
