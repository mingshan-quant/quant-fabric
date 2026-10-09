"""Independent161/008 boundary assertions using the existing fixture adapter only."""
import contextlib,copy,fcntl,importlib.util,io,json,os,sys,unittest
from pathlib import Path
from unittest import mock
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'package008-inputs'))
import test_maintenance008 as h
c=h.c;runner=h.runner;collector=h.collector
spec=importlib.util.spec_from_file_location('publisher_review',HERE/'package008-inputs/publish_worker161.py')
pub=importlib.util.module_from_spec(spec);spec.loader.exec_module(pub)
class Independent(h.Tests):
    # Inherited setup is an isolated fake root and fake bootstrap; no inherited tests are selected.
    def check_exact_route_and_flags(self):
        d=json.loads((self.base/c.INPUT).read_bytes())
        self.assertEqual(d['require_worker_version'],'1.1.23.161')
        self.assertEqual(d['task_id'],'qf-ft-upgrade-capacity-20261007-windows-private-preflight-008')
        self.assertTrue(all(v is True for k,v in d['params'].items() if k!='maintenance_contract'))
        args=runner.command('ingest')
        self.assertEqual(args[:3],[str(c.PYTHON),'-B',str(c.BOOT)])
        self.assertEqual(args[-2:],['--source','codex-factory-maintenance-20261009'])
        self.assertEqual(args[args.index('--payload')+1],str(self.base/c.INPUT))
        self.assertEqual(runner.command('dryrun'),args+['--dry-run'])
        self.assertEqual(c.CONTRACT,'qf-windows-private-preflight-20261009-v8')
    def check_interrupt_never_reissues(self):
        with mock.patch.object(runner.subprocess,'run',side_effect=self.fake):self.assertEqual(self.invoke('dryrun'),0)
        with mock.patch.object(runner.subprocess,'run',side_effect=KeyboardInterrupt('isolated kill')) as send:
            with self.assertRaises(KeyboardInterrupt):self.invoke('ingest')
            self.assertEqual(send.call_count,1)
        raw=(self.base/'ingest-008.intent.json').read_bytes()
        self.assertFalse((self.base/'ingest-008.result.json').exists())
        with mock.patch.object(runner.subprocess,'run') as send:
            with self.assertRaisesRegex(ValueError,'prior_attempt'):self.invoke('ingest')
            send.assert_not_called()
        self.assertEqual(raw,(self.base/'ingest-008.intent.json').read_bytes())
    def check_same_lock_blocks_before_intent(self):
        with (self.base/'invocation008.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with mock.patch.object(runner.subprocess,'run') as send:
                with self.assertRaises(BlockingIOError):self.invoke('dryrun')
                send.assert_not_called()
        self.assertFalse((self.base/'dryrun-008.intent.json').exists())
    def check_generation_and_claim_before_dispatch(self):
        with mock.patch.object(runner.subprocess,'run',side_effect=self.fake):self.assertEqual(self.invoke('dryrun'),0)
        for delta in [{'runtime_instance_id':'other161'}, {'current_claim_id':'priorclaim'}, {'worker_generation':'mismatch'}]:
            node=dict(self.worker,**delta)
            (self.root/'14_ledgers/latest_node_state.json').write_bytes(c.encode({'workers':{'local-01':node}}))
            with mock.patch.object(runner.subprocess,'run') as send:
                with self.assertRaises(ValueError):self.invoke('ingest')
                send.assert_not_called()
            self.assertFalse((self.base/'ingest-008.intent.json').exists())
    def check_dryrun_hash_and_old007_input_rejected(self):
        with mock.patch.object(runner.subprocess,'run',side_effect=self.fake):self.assertEqual(self.invoke('dryrun'),0)
        p=self.base/'dryrun-008.intent.json';raw=p.read_bytes();p.write_bytes(raw+b' ')
        with mock.patch.object(runner.subprocess,'run') as send:
            with self.assertRaisesRegex(ValueError,'dryrun_intent_identity'):self.invoke('ingest')
            send.assert_not_called()
        p.write_bytes(raw)
        x=self.base/c.INPUT;x.write_bytes(x.read_bytes().replace(b'preflight-008',b'preflight-007'))
        with mock.patch.object(runner.subprocess,'run') as send:
            with self.assertRaisesRegex(ValueError,'identity_mismatch'):self.invoke('ingest')
            send.assert_not_called()
    def check_review_rejects_old_identity_and_privilege_inflation(self):
        for key,value in [('verdict','QUALIFIED_EXACT160_SINGLE_READONLY007_INPUT_VIA_ORIGINAL_BOOTSTRAP'),('reviewer_thread_id',c.BUILDER),('worker_package_sha256','0'*64),('worker_manifest_sha256','1'*64),('Hermes_signature',True),('Registry_signature',True),('resource_grant',True),('research_or_trading_authorized',True)]:
            with self.subTest(key=key),self.assertRaises(ValueError):c.validate_review(dict(self.review,**{key:value}),self.pr,self.prsha)
        for key in c.PINS:
            with self.subTest(pin=key),self.assertRaises(ValueError):c.validate_review(dict(self.review,pins=dict(c.PINS,**{key:'0'*64})),self.pr,self.prsha)
    def check_collector_exact008_raw_and_no_replay(self):
        intent=self.prepare();self.insert(101,self.pending())
        self.insert(102,dict(self.pending(),task_id=c.TASK.replace('008','007'),note=c.TASK))
        body={'task_id':c.TASK,'status_ok':False,'catalog':{'catalog_path':None,'catalog_path_observation':{'raw_path':'SYNTHETIC_ONLY','first_failed_predicate':'parent_is_exact_installed_subsystem'}},'cleanup':False}
        raw=c.encode(body);(self.root/'03_evidence/inbox/008.json').write_bytes(raw)
        self.insert(103,{'task_id':c.TASK,'stored_as':'008.json','content_sha256':c.sha(raw),'size_bytes':len(raw)},'evidence_index.jsonl')
        before=self.dbpath.read_bytes()
        with mock.patch.object(runner.subprocess,'run') as send,contextlib.redirect_stdout(io.StringIO()):
            collector.collect(intent);p=self.base/'NATIVE008-101-103.json';first=p.read_bytes();collector.collect(intent)
            send.assert_not_called()
        self.assertEqual(first,p.read_bytes());self.assertEqual(before,self.dbpath.read_bytes())
        result=json.loads(first);self.assertEqual(len(result['rows']),2)
        self.assertEqual(result['small_evidence_reports'][0]['raw_utf8'].encode(),raw)
        self.assertTrue(result['job_terminal_is_not_internal_preflight_success'])
    def check_failed_reports_keep_budget(self):
        rows=[{'ledger_path':str(self.root/'14_ledgers/evidence_index.jsonl'),'commit_seq':101+i,'payload':{'task_id':c.TASK,'stored_as':str(i)+'.json','content_sha256':'a'*64,'size_bytes':2*1024*1024}} for i in range(3)]
        with mock.patch.object(collector,'read_small_report',side_effect=ValueError('hash mismatch')) as read:
            items=collector.evidence(rows)
        self.assertEqual(read.call_count,2)
        self.assertEqual(items[-1]['error'],'small_report_budget_exceeded')
        self.assertTrue(all(x['readback']=='UNAVAILABLE_OR_MISMATCH' for x in items))
    def check_publisher_baseline_generation_and_preimage_pins(self):
        p=self.root/'publisher-state.json'
        worker=dict(self.worker,worker_version='1.1.23.160',runtime_source_hash=pub.OLD_SOURCE)
        p.write_bytes(c.encode({'workers':{'local-01':worker}}))
        with mock.patch.object(pub,'STATE',p):
            self.assertEqual(pub.fresh()['runtime_instance_id'],'g161')
            with self.assertRaisesRegex(AssertionError,'generation_changed'):pub.fresh('different')
            worker['worker_version']='1.1.23.161';p.write_bytes(c.encode({'workers':{'local-01':worker}}))
            with self.assertRaises(AssertionError):pub.fresh()
        self.assertEqual(pub.NEW_ZIP,c.PACKAGE_SHA)
        self.assertEqual(pub.NEW_MANIFEST,c.MANIFEST_SHA)
        self.assertEqual(pub.NEW_SOURCE,c.SOURCE_SHA)
        self.assertEqual(pub.OLD_ZIP,'29d1e5c57fd2b21b046ea4f88d1c4a723ed45fede270c8964830848838b1a872')

names=[n for n in Independent.__dict__ if n.startswith('check_')]
stream=io.StringIO()
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.TestSuite(Independent(n) for n in names))
(h.EVIDENCE/'independent-output.txt').write_text(stream.getvalue())
out={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'passed':result.wasSuccessful(),'cases':names,'audit_denials':h.AUDIT,'actual_native':False,'actual_bootstrap_calls':0,'production_writes':0,'network_calls':0,'candidate_modified':False}
(h.EVIDENCE/'independent-results.json').write_text(json.dumps(out,indent=2)+'\n')
print(stream.getvalue());print(json.dumps(out))
raise SystemExit(0 if result.wasSuccessful() and not h.AUDIT else 1)

