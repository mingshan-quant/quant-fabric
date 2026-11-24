"""Measured original-resident waits, signed receipt and existing report consumer."""
from datetime import timedelta
from contextlib import contextmanager
from pathlib import Path
import copy
import json
import os
import shutil
import selectors
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core/producer"), str(ROOT / "core/runner"), str(ROOT), str(ROOT / "tests")]
import supply_core as S
from producer import native_daily_summary as D
from producer.summary_v2 import validate_queue_wait, receive_summary_v2
from producer.contract_v1 import canonical, ContractError
import test_native_daily_summary as fixture_source


class QueueWaitTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture_source.DailySummarySource("runTest")
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.start, self.end = self.fixture.start, self.fixture.end

    def add(self, left, right, category="EMPTY_QUEUE", session="a"*32, elapsed=None):
        return D.record_queue_wait(self.root, session=session, action="fixture_closed_wait",
            classification=category, started_at=D._wire_time(left), ended_at=D._wire_time(right),
            elapsed_ms=int((right-left).total_seconds()*1000) if elapsed is None else elapsed,
            queue_source=D.queue_wait_source(self.root))

    def view(self):
        value = D.queue_wait_scope(self.root, self.start, self.end)
        validate_queue_wait(value)
        return value

    def test_missing_source_and_unclosed_tail_are_unknown_not_zero(self):
        value = self.view()
        self.assertEqual(value["empty_queue_ms"],"UNKNOWN")
        self.assertEqual(value["unknown_ms"], D.DAY_MS)
        self.add(self.start, self.start+timedelta(seconds=30))
        value = self.view()
        self.assertEqual(value["empty_queue_ms"], 30000)
        self.assertEqual(value["unknown_ms"], D.DAY_MS-30000)
        self.assertFalse(value["window_complete"])

    def test_actual_intervals_split_at_0700_and_do_not_count_duplicates_or_restart_gap(self):
        left, right = self.end-timedelta(seconds=10), self.end+timedelta(seconds=20)
        self.assertTrue(self.add(left, right))
        self.assertFalse(self.add(left, right))
        self.assertFalse(self.add(left+timedelta(seconds=5), right+timedelta(seconds=5)))
        self.assertEqual(self.view()["empty_queue_ms"], 10000)
        later = D.queue_wait_scope(self.root, self.end, self.end+timedelta(days=1))
        self.assertEqual(later["empty_queue_ms"], 20000)
        self.add(right+timedelta(hours=1), right+timedelta(hours=1,seconds=30), session="b"*32)
        later = D.queue_wait_scope(self.root, self.end, self.end+timedelta(days=1))
        self.assertEqual(later["empty_queue_ms"], 50000)
        self.assertEqual(later["instance_ids"], ["a"*32,"b"*32])
        self.assertEqual(later["unknown_ms"], D.DAY_MS-50000)

    def test_clock_reversal_or_wall_monotonic_disagreement_cannot_create_hours(self):
        self.assertFalse(self.add(self.start+timedelta(seconds=30), self.start))
        self.assertFalse(self.add(self.start, self.start+timedelta(hours=1), elapsed=30000))
        self.assertEqual(self.view()["empty_queue_ms"],"UNKNOWN")

    def test_classification_requires_complete_queue_sweep_and_no_input_or_parent_gap(self):
        action = "WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED"
        self.assertEqual(D.queue_wait_class(self.root, action), "UNKNOWN")
        S.observe(self.root, nr_evaluation={"state":"NO_READY_EVALUATION","bounded_observations":[]})
        self.assertEqual(D.queue_wait_class(self.root, action), "EMPTY_QUEUE")
        self.assertEqual(D.queue_wait_class(self.root, "WAIT_NEXT_PREREGISTERED_CLOSED_UTC_DAY"), "VALID_WAIT")
        self.assertEqual(D.queue_wait_class(self.root, "WAIT_RESULT_CAPACITY_POLICY"), "BLOCKED")
        S.observe(self.root, native_test={"fresh_waits":[{"reason":"missing input"}]})
        self.assertEqual(D.queue_wait_class(self.root, action), "UNKNOWN")
        S.observe(self.root, native_test={"feedback_followup_wait":{"reason":"parent missing"}})
        self.assertEqual(D.queue_wait_class(self.root, action), "UNKNOWN")
        S.observe(self.root, native_test={}, nr_evaluation={"state":"NO_READY_EVALUATION",
            "bounded_observations":[{"state":"WAIT_MATURITY"}]})
        self.assertEqual(D.queue_wait_class(self.root, action), "UNKNOWN")

    def test_shared_state_writers_preserve_totals_and_live_state_is_bounded(self):
        self.add(self.start, self.start+timedelta(seconds=30), "VALID_WAIT")
        before = self.view()
        S.observe(self.root, action="PROGRESS", checked_at=D._wire_time(self.start))
        S.observe_changed(self.root, delivery={"state":"WAIT"})
        with S.lock(self.root/"state/.core-write.lock"):
            state=S.state_locked(self.root);state["input_version_current"]="new";S.save_state(self.root,state)
        self.assertEqual(self.view(), before)
        self.fixture.record_decision("ETH", -1)  # An actual existing research journal.
        for day in range(1,5):
            left=self.start+timedelta(days=day)
            self.add(left,left+timedelta(seconds=30))
        self.assertEqual(len(S.state_locked(self.root)["research_queue_wait_v1"]["days"]),3)
        self.assertEqual(self.view(),before)
        archive=[row for row in S.journal_rows(self.root/"records/qfthin_research.jsonl")
                 if row.get("classification")=="NATIVE_QUEUE_WAIT_DAY"]
        self.assertEqual(len(archive),2)
        old=S.state_locked(self.root)["research_queue_wait_v1"]
        self.assertTrue(D._archive_queue_days(self.root,old["queue_id"],
            {archive[0]["business_date"]:archive[0]["bucket"]}))
        self.assertEqual(sum(row.get("classification")=="NATIVE_QUEUE_WAIT_DAY"
            for row in S.journal_rows(self.root/"records/qfthin_research.jsonl")),2)

    def test_classes_do_not_add_waits_to_empty_or_claim_full_machine_activity(self):
        for i,kind in enumerate(D.QUEUE_CLASSES):
            left=self.start+timedelta(seconds=30*i)
            self.add(left,left+timedelta(seconds=30),kind)
        value=self.view()
        self.assertEqual(value["empty_queue_ms"],30000)
        self.assertEqual(value["observed_ms"],120000)
        self.assertEqual(value["unknown_ms"],D.DAY_MS-90000)
        self.assertEqual(value["scope"],"NATIVE_RESIDENT_CLOSED_WAITS_ONLY")
        bad=copy.deepcopy(value);bad["unknown_ms"]=0
        with self.assertRaises(ContractError):validate_queue_wait(bad)

    def test_queue_change_during_wait_or_scheduler_stall_stays_unknown(self):
        pin = D.queue_wait_source(self.root)
        S.observe(self.root, input_version_current="arrived-during-wait")
        D.record_queue_wait(self.root,session="a"*32,action="fixture",classification="EMPTY_QUEUE",
            started_at=D._wire_time(self.start),ended_at=D._wire_time(self.start+timedelta(seconds=30)),
            elapsed_ms=30000,queue_source=pin)
        self.add(self.start+timedelta(seconds=30),self.start+timedelta(seconds=90))
        value=self.view()
        self.assertEqual(value["empty_queue_ms"],0)
        self.assertEqual(value["observed_ms"],90000)
        self.assertEqual(value["unknown_ms"],D.DAY_MS)

    def run_resident_wait(self, *, waits=1):
        import loop as L
        from producer import runtime_context_v1 as R
        outer=self
        class Stop:
            done=False
            calls=0
            at=outer.start
            def is_set(self):return self.done
            def wait(self, seconds):
                outer.assertEqual(seconds,30)
                self.at += timedelta(seconds=seconds)
                self.calls+=1
                self.done=self.calls >= waits
        stop=Stop()
        def iteration(*args,**kwargs):
            S.observe(self.root,nr_evaluation={"state":"NO_READY_EVALUATION","bounded_observations":[]})
            return "WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED"
        with patch.object(R,"native_mode",return_value=True),patch.object(R,"bootstrap_native"), \
                patch.object(L,"native_iteration",side_effect=iteration), \
                patch.object(S,"now",side_effect=lambda:D._wire_time(stop.at)), \
                patch.object(L.time,"monotonic_ns",side_effect=[tick for i in range(waits)
                    for tick in ((30*i+1)*1_000_000_000,(30*i+31)*1_000_000_000)]):
            L.native_resident(self.root,research_only=True,stop=stop)
        return stop.calls

    def test_optional_prepare_and_record_exceptions_leave_resident_running(self):
        for operation in ("queue_wait_source", "queue_wait_class", "record_queue_wait"):
            for error in (IndexError, RuntimeError, ZeroDivisionError):
                with self.subTest(operation=operation,error=error.__name__), \
                        patch.object(D,operation,side_effect=error("optional metric")):
                    self.assertEqual(self.run_resident_wait(waits=2),2)
        self.assertEqual(self.view()["unknown_ms"],D.DAY_MS)

    def test_optional_measurement_does_not_swallow_process_exit(self):
        for operation in ("queue_wait_source", "record_queue_wait"):
            for error in (KeyboardInterrupt, SystemExit):
                with self.subTest(operation=operation,error=error.__name__), \
                        patch.object(D,operation,side_effect=error()), self.assertRaises(error):
                    self.run_resident_wait()

    @contextmanager
    def held_lock(self, name):
        """A separate process owns the actual advisory lock until stdin closes."""
        script="""
import fcntl, pathlib, sys
path=pathlib.Path(sys.argv[1])/'state'/sys.argv[2]
with path.open('a+b') as stream:
    fcntl.flock(stream,fcntl.LOCK_EX)
    print('LOCKED',flush=True)
    sys.stdin.read()
"""
        holder=subprocess.Popen([sys.executable,"-B","-c",script,str(self.root),name],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            with selectors.DefaultSelector() as ready:
                ready.register(holder.stdout,selectors.EVENT_READ)
                self.assertTrue(ready.select(timeout=3),"lock holder failed to report readiness")
            self.assertEqual(holder.stdout.readline().strip(),"LOCKED")
            yield
        finally:
            try:
                _,err=holder.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                holder.kill(); _,err=holder.communicate()
            self.assertEqual(holder.returncode,0,err)

    def test_busy_write_and_snapshot_locks_leave_only_that_interval_unknown(self):
        script="""
import json, pathlib, sys
sys.path[:0]=['core/producer','.']
from producer import native_daily_summary as D
root=pathlib.Path(sys.argv[1])
left,right=sys.argv[2:4]
recorded=D.record_queue_wait(root,session='b'*32,action='fixture_closed_wait',
    classification='EMPTY_QUEUE',started_at=left,ended_at=right,elapsed_ms=30000,
    queue_source=D.queue_wait_source(root))
print(json.dumps({'recorded':recorded}))
"""
        self.assertTrue(self.add(self.start,self.start+timedelta(seconds=30)))
        initial=S.state_locked(self.root)["research_queue_wait_v1"]
        for name in (".core-write.lock", ".core-snapshot-gate.lock", ".core-snapshot.lock"):
            with self.subTest(name=name),self.held_lock(name):
                done=subprocess.run([sys.executable,"-B","-c",script,str(self.root),
                    D._wire_time(self.start+timedelta(seconds=30)),
                    D._wire_time(self.start+timedelta(seconds=60))],cwd=ROOT,
                    text=True,capture_output=True,timeout=2)
                self.assertEqual(done.returncode,0,done.stderr)
                self.assertFalse(json.loads(done.stdout)["recorded"])
                self.assertEqual(S.state_locked(self.root)["research_queue_wait_v1"],initial)
        self.assertEqual(self.view()["empty_queue_ms"],30000)
        self.assertEqual(self.view()["unknown_ms"],D.DAY_MS-30000)
        # Every failed acquisition released its already-held earlier fence.
        # The later measured interval cannot fill the missing middle interval.
        self.assertTrue(self.add(self.start+timedelta(seconds=60),self.start+timedelta(seconds=90)))
        self.assertEqual(self.view()["observed_ms"],60000)
        self.assertEqual(self.view()["unknown_ms"],D.DAY_MS-60000)

    def test_optional_nested_snapshot_reuses_held_fence_without_reacquiring_gate(self):
        with S.snapshot_writes(self.root):
            with self.held_lock(".core-snapshot-gate.lock"):
                self.assertTrue(self.add(self.start,self.start+timedelta(seconds=30)))
        self.assertEqual(self.view()["empty_queue_ms"],30000)

    def test_original_resident_wait_records_closed_interval_without_new_scheduler(self):
        self.run_resident_wait()
        self.assertEqual(self.view()["empty_queue_ms"],30000)
        self.assertEqual(self.view()["interval_count"],1)

    def test_invalid_optional_recorder_cannot_stop_original_resident(self):
        for damaged in ([], {"queue_id":"temporary", "days":{self.fixture.day:[]}}):
            with self.subTest(damaged=damaged):
                if type(damaged) is dict:
                    stat=self.root.stat()
                    damaged["queue_id"]=S.digest({"root":str(self.root.resolve()),"device":stat.st_dev,"inode":stat.st_ino})
                S.observe(self.root,research_queue_wait_v1=damaged)
                self.run_resident_wait()
                self.assertEqual(S.state_locked(self.root)["action"],"WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED")
                self.assertEqual(self.view()["status"],"UNKNOWN")

    def test_invalid_optional_measurement_does_not_suppress_research_receipt(self):
        self.fixture.record_decision("ETH",-1)
        S.observe(self.root,research_queue_wait_v1={"days":{self.fixture.day:[]}})
        self.assertEqual(self.view()["status"],"UNKNOWN")
        hub,key,public=self.fixture.receiver()
        def post(path,wire):
            return canonical(receive_summary_v2(hub.connect,wire,public,now=self.fixture.now))
        result=D.publish_closed_day(self.root,signer=key,post=post,now=self.fixture.now)
        self.assertEqual(result["state"],"DAILY_SUMMARY_VERIFIED")

    def test_actual_node_source_closure_runs_without_repository_or_hub_imports(self):
        from producer import node_runtime_v1 as N
        with tempfile.TemporaryDirectory() as temporary:
            installed=Path(temporary)
            for name in N.SOURCE_FILES+N.LOCAL_EXTRAS:
                target=installed/(name.removeprefix("core/") if name.startswith("core/") else name)
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(ROOT/name,target)
            self.assertFalse((installed/"producer/summary_v2.py").exists())
            script = """
import sys
sys.path[:0]=['.','producer']
from pathlib import Path
from datetime import datetime,timedelta,timezone
from producer import native_daily_summary as D
root=Path('isolated-state').resolve();(root/'state').mkdir(parents=True)
start=datetime(2026,11,20,22,tzinfo=timezone.utc);end=start+timedelta(days=1)
assert D.queue_wait_scope(root,start,end)['status']=='UNKNOWN'
source=D.queue_wait_source(root)
assert D.record_queue_wait(root,session='a'*32,action='fixture',classification='EMPTY_QUEUE',
    started_at=D._wire_time(start),ended_at=D._wire_time(start+timedelta(seconds=30)),
    elapsed_ms=30000,queue_source=source)
assert D.queue_wait_scope(root,start,end)['empty_queue_ms']==30000
print('COLD_NODE_CLOSURE_OK')
"""
            env=dict(os.environ);env.pop("PYTHONPATH",None)
            completed=subprocess.run([sys.executable,"-B","-c",script],cwd=installed,env=env,
                text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
            self.assertEqual(completed.returncode,0,completed.stderr)
            self.assertIn("COLD_NODE_CLOSURE_OK",completed.stdout)

    def test_current_installed_summary_upgrades_through_original_assembler(self):
        from tools import r55_current_report_assemble as B
        base=(ROOT/"executor/reporting_intake_v1.py").read_bytes()+b'''
CURRENT_ACTOR = "research-01"
def _current_capacity(root): return False, None
def _owner_scale_markdown(*args): return "unchanged original report"
_account_previous_render = _owner_scale_markdown
'''
        original=(ROOT/"tests/source_fixtures/current_daily_summary_original.py").read_bytes()
        source=(ROOT/"tools/report_sources/r55_current_daily_summary.Source.py").read_bytes()
        old=B.compose_current_daily_summary(base,original)
        tail=b'\n\ndef later_unchanged_member(): return "same tail"\n'
        updated=B.compose_current_daily_summary(old+tail,source)
        self.assertTrue(updated.startswith(base))
        self.assertTrue(updated.endswith(tail))
        self.assertEqual(B.compose_current_daily_summary(updated,source),updated)
        namespace={};exec(compile(updated,"assembled-update","exec"),namespace)
        self.assertEqual(namespace['_owner_scale_markdown']({}, {}, {}, False),"unchanged original report")
        self.assertEqual(namespace['later_unchanged_member'](),"same tail")
        with self.assertRaisesRegex(ValueError,"PREVIOUS_BLOCK_UNKNOWN"):
            B.compose_current_daily_summary((old+tail).replace(b'CURRENT_SUMMARY_FIELDS',b'CHANGED_FOREIGN_READER'),source)

    def test_existing_signed_transport_consumes_metric_and_keeps_old_receipt_unchanged(self):
        self.fixture.record_decision("ETH",-1)
        self.add(self.start,self.start+timedelta(seconds=20))
        self.add(self.start+timedelta(seconds=20),self.start+timedelta(seconds=50))
        hub,key,public=self.fixture.receiver()
        def post(path,wire):
            return canonical(receive_summary_v2(hub.connect,wire,public,now=self.fixture.now))
        result=D.publish_closed_day(self.root,signer=key,post=post,now=self.fixture.now)
        self.assertEqual(result["state"],"DAILY_SUMMARY_VERIFIED")
        from executor import reporting_intake_v1 as original
        namespace=dict(vars(original),CURRENT_ACTOR=D.ACTOR,_current_capacity=lambda root:(False,None),
            _owner_scale_markdown=lambda *args:"G1/O1/G2 original report\n")
        source=ROOT/"tools/report_sources/r55_current_daily_summary.Source.py"
        exec(compile(source.read_bytes(),str(source),"exec"),namespace)
        selected=namespace["_current_signed_summary"](hub.db,
            window_start=D._wire_time(self.start),window_end=D._wire_time(self.end),
            observed_at=D._wire_time(self.fixture.now))
        self.assertEqual(selected["status"],"READ",selected)
        self.assertEqual(selected["summary"]["queue_wait"]["empty_queue_ms"],50000)
        rendered=namespace["_owner_scale_markdown"]({}, {"signed_daily_summary":selected}, {},False)
        self.assertIn("G1/O1/G2 original report",rendered)
        self.assertIn("空转下界",rendered)
        self.assertIn("空转下界 0.013 小时",rendered)
        self.assertIn("未知覆盖",rendered)
        saved=self.root/"outbox/daily_summary_v2"/(self.fixture.day+".request.json")
        old=saved.read_bytes()
        proof=json.loads(old)["scope_proof"]["queue_wait_source"]
        self.assertEqual(S.digest(proof),selected["summary"]["queue_wait"]["source_sha256"])
        self.add(self.start+timedelta(seconds=50),self.start+timedelta(seconds=80))
        D.publish_closed_day(self.root,signer=key,post=post,now=self.fixture.now)
        self.assertEqual(saved.read_bytes(),old)

if __name__ == "__main__": unittest.main()
