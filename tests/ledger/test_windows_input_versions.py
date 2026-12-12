"""Synthetic input/control tests only: no real market download or research claimed."""
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

HERE = Path(__file__).resolve().parents[1] / "core"
sys.path.insert(0, str(HERE / "producer"))
import input_versions as I
import supply_core as S
import loop as L
import pack_new as P
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_windows_supply_core import fixture, put, CoreTests


def utc(s): return datetime.fromisoformat(s.replace("Z", "+00:00"))


class InputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = fixture(Path(self.tmp.name))
        cfg = S.load(self.root / "config/qfthin_bt.json")
        cfg.update(timeframe="1h", trading_mode="futures", fee=.0005)
        put(self.root / "config/qfthin_bt.json", cfg)
        self.at = utc("2026-10-23T20:45:00Z")
        # The exact real source pins are replaced only for this isolated synthetic fixture.
        put(self.root/"config/qfthin_dl.json", {"exchange": {"name": "synthetic"}})
        script = self.root/"runner/download_data.ps1"; script.parent.mkdir(); script.write_text("synthetic-only")
        self.pins = {n: S.file_hash(self.root/n) for n in I.SOURCE_PINS}
        self.pin_patch = patch.object(I, "SOURCE_PINS", self.pins); self.pin_patch.start()
    def tearDown(self): self.pin_patch.stop(); self.tmp.cleanup()
    def plan(self, at=None): return I.make_plan(self.root, at or self.at)

    def test_direct_entry_does_not_shadow_standard_library(self):
        root = self.root/'entry-shadow-test'
        producer = root/'producer'
        producer.mkdir(parents=True)
        shutil.copyfile(I.__file__, producer/'input_versions.py')
        (producer/'supply_core.py').write_text('')
        marker = root/'SHADOW_EXECUTED'
        (root/'argparse.py').write_text("from pathlib import Path; Path(%r).touch()\n" % str(marker))
        probe = ("import runpy,sys; p=sys.argv[1]; sys.path.insert(0,sys.argv[2]); "
                 "sys.argv=[p];\ntry: runpy.run_path(p,run_name='__main__')\n"
                 "except SystemExit: pass\nimport argparse; print(argparse.__file__)\n")
        result = subprocess.run([sys.executable, '-I', '-B', '-c', probe,
                                 str(producer/'input_versions.py'), str(producer)],
                                cwd=root, capture_output=True, text=True, check=True)
        self.assertFalse(marker.exists())
        self.assertNotEqual(Path(result.stdout.strip()).resolve(), (root/'argparse.py').resolve())

    def test_direct_entry_can_load_installed_expression_preheat(self):
        # The installed child has a flat producer directory and a sibling tools
        # directory. Do not inherit the test runner's extra module paths.
        root = self.root / "installed"
        producer, tools = root / "producer", root / "tools"
        producer.mkdir(parents=True)
        tools.mkdir()
        shutil.copyfile(I.__file__, producer / "input_versions.py")
        (producer / "supply_core.py").write_text("")
        repo = HERE.parent
        shutil.copy(repo / "producer/expression_preheat_research_v1.py", producer)
        for name in ("alpha_factory.py", "vec_panel_screen.py"):
            shutil.copy(repo / "tools" / name, tools)
        (tools / "argparse.py").write_text("raise AssertionError('stdlib shadow')")
        probe = """
import runpy, sys
sys.path[0] = sys.argv[1]
sys.argv = [sys.argv[2]]
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
except SystemExit as error:
    if error.code != 1:
        raise
import argparse
from producer.expression_preheat_research_v1 import required
print(required({"expression": "ts_rank(trades,168)"})["qualification"])
"""
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONSAFEPATH")}
        result = subprocess.run([sys.executable, "-B", "-c", probe,
                                 str(producer), str(producer / "input_versions.py")],
                                cwd=root, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "NOT_GRANTED")

    def test_child_pre_receipt_failure_is_recorded_without_relaunch(self):
        plan = self.plan()
        def failed(argv, root):
            return 1, b'{"state":"INPUT_CHILD_EXCEPTION","error_class":"ModuleNotFoundError"}\n'
        with patch.object(I, '_download_admission', return_value={'ok': True}), \
             patch.object(I, '_child_exit_evidence', side_effect=failed) as launch:
            first = I.advance(self.root, sys.executable, at=self.at)
            self.assertEqual(first['state'], 'DOWNLOAD_RECONCILE_REQUIRED')
            diagnostic = S.load(self.root/'state/input_download'/(plan['execution_id']+'.child-exit.json'))
            self.assertEqual(diagnostic['returncode'], 1)
            self.assertEqual(diagnostic['error_class'], 'ModuleNotFoundError')
            saved = (self.root/'state/input_download'/(plan['execution_id']+'.child-exit.json')).read_bytes()
            again = I.advance(self.root, sys.executable, at=self.at)
            self.assertEqual(again['state'], 'DOWNLOAD_RECONCILE_REQUIRED')
            self.assertEqual(launch.call_count, 1)
            self.assertEqual((self.root/'state/input_download'/(plan['execution_id']+'.child-exit.json')).read_bytes(), saved)

    def test_forged_child_error_class_is_only_hashed(self):
        plan = self.plan()
        def failed(argv, root):
            return 1, b'{"state":"INPUT_CHILD_EXCEPTION","error_class":"SecretLikeText"}\n'
        with patch.object(I, '_download_admission', return_value={'ok': True}), \
             patch.object(I, '_child_exit_evidence', side_effect=failed):
            result = I.advance(self.root, sys.executable, at=self.at)
        self.assertEqual(result['state'], 'DOWNLOAD_RECONCILE_REQUIRED')
        path = self.root/'state/input_download'/(plan['execution_id']+'.child-exit.json')
        self.assertNotIn('error_class', S.load(path))
        self.assertNotIn(b'SecretLikeText', path.read_bytes())

    @unittest.skipIf(os.name == 'nt', 'Windows retains the original tempfile capture')
    def test_child_stderr_is_drained_and_bounded_without_temporary_files(self):
        code = "import os; os.write(2, b'x' * 1048576)"
        with patch.object(tempfile, 'TemporaryFile', side_effect=AssertionError('unexpected temp file')):
            status, prefix = I._child_exit_evidence([sys.executable, '-c', code], self.root)
        self.assertEqual(status, 0)
        self.assertEqual(prefix, b'x' * 4097)

    def test_child_exit_does_not_wait_for_inherited_stderr(self):
        code = ("import subprocess,sys; "
                "subprocess.Popen([sys.executable,'-c','import time;time.sleep(3)']); "
                "sys.stderr.write('child exit');sys.stderr.flush()")
        started = time.monotonic()
        status, prefix = I._child_exit_evidence([sys.executable, '-c', code], self.root)
        self.assertEqual(status, 0)
        self.assertEqual(prefix, b'child exit')
        self.assertLess(time.monotonic() - started, 2)
    def stage(self, plan, *, code=0):
        directory = self.root/"data/input_staging"/plan["execution_id"]/"futures"
        directory.mkdir(parents=True)
        left, right = map(I.day, plan["download_timerange"].split("-"))
        for name in I.NAMES:
            step = 8*3600000 if "funding_rate" in name else 3600000
            rows = [[x, .0001] if "funding_rate" in name else [x,1.,1.,1.,1.,0.]
                    for x in range(int(left.timestamp()*1000), int(right.timestamp()*1000), step)]
            (directory/name).write_text(json.dumps(rows))
        receipt = {"status": "EXITED", "exit_code": code, "resource_stop": None,
                   "plan_id": plan["plan_id"], "execution_id": plan["execution_id"], "attempt": plan["attempt"]}
        S.atomic(self.root/"state/input_download"/(plan["execution_id"]+".receipt.json"), receipt)
        return receipt
    def publish(self, at=None):
        plan = self.plan(at); return plan, I.publish(self.root, plan, self.stage(plan))
    def drain_old(self):
        while True:
            rows = S.replenish(self.root)
            if not rows: break
            for row in rows: S.update_job(self.root, row["candidate_hash"], status="PACKAGED")
    def drain_version(self):
        created = []
        while True:
            rows = S.replenish(self.root)
            if not rows: return created
            created += rows
            for row in rows: S.update_job(self.root, row["candidate_hash"], status="PACKAGED")

    def test_first_range_and_original_download_contract(self):
        plan = self.plan()
        self.assertEqual(plan["identity"]["timerange"], "20260901-20261023")
        self.assertEqual(plan["download_timerange"], "20260830-20261023")
        args = I.command(self.root, plan, "existing-ft9-python")
        self.assertEqual(args[:5], ["existing-ft9-python", "-u", "-m", "freqtrade", "download-data"])
        self.assertIn("funding_rate", args); self.assertIn("BNB/USDT:USDT", args)
        self.assertNotIn("--erase", args)
        self.assertIn("--no-parallel-download", args)

    def test_missing_mark_or_funding_no_publish(self):
        for kind in ("mark", "funding_rate"):
            with self.subTest(kind=kind):
                plan = self.plan(); receipt = self.stage(plan)
                path=self.root/"data/input_staging"/plan["execution_id"]/"futures"/("BTC_USDT_USDT-1h-"+kind+".json")
                path.unlink()
                with self.assertRaises(FileNotFoundError): I.publish(self.root, plan, receipt)
                self.assertIsNone(I.current(self.root))
                shutil.rmtree(self.root/"data/input_staging"/plan["execution_id"])

    def test_public_funding_completion_pages_real_events_and_never_fills_a_gap(self):
        plan=self.plan();receipt=self.stage(plan);stage=I.stage_path(self.root,plan)
        path=stage/'futures'/'BTC_USDT_USDT-1h-funding_rate.json';path.unlink()
        left,right=[int(I.day(v).timestamp()*1000)for v in plan['download_timerange'].split('-')]
        events=[dict(symbol='BTCUSDT',fundingTime=t+4,fundingRate='-0.0001',rateType='Regular')
                for t in range(left,right,8*3600000)];calls=[]
        def read(url):
            from urllib.parse import urlparse,parse_qs
            query=parse_qs(urlparse(url).query);start=int(query['startTime'][0]);calls.append(start)
            self.assertEqual(int(query['endTime'][0]),right-1)
            return S.canonical([x for x in events if x['fundingTime']>=start][:50])
        with patch.object(I, "FUNDING_PAGE_LIMIT", 50):
            completed = I.complete_public_funding(self.root, plan, deadline=time.monotonic()+10, read=read)
        self.assertEqual(json.loads(path.read_bytes()),[[x['fundingTime']//3600000*3600000,-.0001]for x in events])
        self.assertEqual(calls, [left] + [event["fundingTime"] for event in events[49::49]])
        self.assertLess(completed[path.name]["pages"][-1]["rows"], 50)
        self.assertEqual(completed[path.name]['rows'],len(events))
        original=path.read_bytes();I.freeze_closed_snapshot(self.root,plan)
        self.assertEqual((stage/'raw/futures'/path.name).read_bytes(),original)
        # A real missing event remains missing; no rate or row is manufactured.
        raw=(stage/'raw/futures'/path.name);rows=json.loads(raw.read_bytes());rows.pop(1)
        raw.write_bytes(S.canonical(rows))
        with self.assertRaisesRegex(ValueError,'missing_duplicate'):I.freeze_closed_snapshot(self.root,plan)

    def test_native_variable_funding_matches_real_events_without_eight_hour_grid(self):
        plan=self.plan();self.stage(plan);stage=I.stage_path(self.root,plan)
        name='BTC_USDT_USDT-1h-funding_rate.json';path=stage/'futures'/name
        left,right=[int(I.day(v).timestamp()*1000)for v in plan['download_timerange'].split('-')]
        # An actual cadence transition is an event sequence, not missing OHLCV.
        middle=left+24*3600000
        stamps=list(range(left,middle,8*3600000))+list(range(middle,right,4*3600000))
        rows=[[t,.0001]for t in stamps];path.write_bytes(S.canonical(rows)+b'\n');before=path.read_bytes()
        def read(url):
            from urllib.parse import urlparse,parse_qs
            q=parse_qs(urlparse(url).query);cursor=int(q['startTime'][0])
            return S.canonical([dict(symbol='BTCUSDT',fundingTime=t+4,fundingRate='0.0001',rateType='Regular')
                                for t in stamps if t+4>=cursor][:1000])
        with patch.object(I,'input_names',return_value=(name,)):
            result=I.complete_public_funding(self.root,plan,deadline=time.monotonic()+10,
                                            read=read,verify_existing=True)
        self.assertTrue(result[name]['verified_original_events'])
        self.assertEqual(path.read_bytes(),before)
        with patch.object(I,'native_plan',return_value=True):
            self.assertIsNone(I.validate_data(path,name,plan)['step_ms'])
        rows.pop(4);path.write_bytes(S.canonical(rows)+b'\n')
        with patch.object(I,'input_names',return_value=(name,)):
            with self.assertRaisesRegex(ValueError,'funding_source_mismatch'):
                I.complete_public_funding(self.root,plan,deadline=time.monotonic()+10,
                                          read=read,verify_existing=True)
        self.assertEqual(json.loads(path.read_bytes()),rows)  # Never invent the absent event.

    def test_failed_native_partial_download_seed_keeps_original_receipt_and_files(self):
        plan=self.plan();self.stage(plan);stage=I.stage_path(self.root,plan)
        receipt_path=self.root/'state/input_download'/(plan['execution_id']+'.receipt.json')
        old=dict(status='EXITED',download_exit_code=0,exit_code=1,resource_stop=None)
        S.atomic(receipt_path,old);S.atomic(receipt_path.with_name(plan['execution_id']+'.plan.json'),plan)
        (stage/'futures'/S.DATA_NAMES[-1]).unlink();before=receipt_path.read_bytes()
        following=dict(plan,attempt=2,execution_id=plan['plan_id']+'-0002')
        with patch.object(I,'native_plan',return_value=True):
            native_stage=I.stage_path(self.root,plan);native_stage.parent.mkdir(parents=True)
            shutil.move(stage,native_stage);stage=native_stage
            seeded=I.seed_stage(self.root,following)
            self.assertEqual(set(seeded['files']),set(S.DATA_NAMES[:-1]))
            for name in seeded['files']:
                self.assertEqual((I.stage_path(self.root,following)/'futures'/name).read_bytes(),(stage/'futures'/name).read_bytes())
        self.assertEqual(receipt_path.read_bytes(),before)

    def test_unclosed_gap_duplicate_and_nonfinite_rejected(self):
        plan=self.plan();receipt=self.stage(plan)
        file=self.root/"data/input_staging"/plan["execution_id"]/"futures"/I.NAMES[0]
        original=file.read_bytes();rows=json.loads(original)
        cases=[rows+[[int(I.day("20261023").timestamp()*1000),1,1,1,1,0]], rows[1:],rows+[rows[-1]],
               [[rows[0][0],float("nan"),1,1,1,0]]+rows[1:]]
        for value in cases:
            file.write_text(json.dumps(value))
            with self.assertRaises(ValueError): I.publish(self.root,plan,receipt)
            self.assertIsNone(I.current(self.root))
        file.write_bytes(original)
        self.assertTrue(I.publish(self.root,plan,receipt))

    def test_wrong_exit_and_mismatched_receipt_rejected(self):
        plan=self.plan();receipt=self.stage(plan,code=7)
        with self.assertRaisesRegex(ValueError,"download_not_successful"): I.publish(self.root,plan,receipt)
        receipt.update(exit_code=0,execution_id="wrong")
        with self.assertRaisesRegex(ValueError,"download_receipt_identity"): I.publish(self.root,plan,receipt)

    def test_old_job_keeps_input_and_two_new_versions_cross_exhaustion(self):
        old = I.resolve(self.root)
        old_cfg=(self.root/"config/qfthin_bt.json").read_bytes();old_rules=(self.root/"freeze/rules.json").read_bytes()
        old_b8=(self.root/"freeze/batch8.json").read_bytes();old_outbox=self.root/"outbox/untouched.queued"
        put(old_outbox,{"attempts":3,"status":"RETRY","immutable":"old"});before=old_outbox.read_bytes()
        self.drain_old()
        plan,v1=self.publish();first=self.drain_version()
        self.assertEqual(len(first),3);self.assertEqual({j["input_version"] for j in first},{v1})
        self.assertEqual({j["param_id"][3] for j in first},{"B","M","T"})
        self.assertEqual({j["timerange"] for j in first},{"20260901-20261023"})
        self.assertFalse(self.plan(utc("2026-10-24T22:00:00Z"))["ready"])
        p2,v2=self.publish(utc("2026-10-25T01:00:00Z"));second=self.drain_version()
        self.assertEqual(len(second),3);self.assertNotEqual(v1,v2)
        self.assertEqual({j["timerange"] for j in second},{"20261023-20261025"})
        self.assertEqual(len({j["candidate_hash"] for j in first+second}),6)
        self.assertEqual(I.resolve(self.root,first[0])["input_version"],v1)
        self.assertEqual(I.resolve(self.root)["config_path"],old["config_path"])
        self.assertEqual((self.root/"config/qfthin_bt.json").read_bytes(),old_cfg)
        self.assertEqual((self.root/"freeze/rules.json").read_bytes(),old_rules)
        self.assertEqual((self.root/"freeze/batch8.json").read_bytes(),old_b8)
        self.assertEqual(old_outbox.read_bytes(),before)

    def test_same_version_repeated_generation_is_not_new_work(self):
        self.drain_old();plan,version=self.publish();jobs=self.drain_version()
        self.assertEqual(S.replenish(self.root),[])
        self.assertEqual(len(S.jobs(self.root)),9)
        self.assertEqual({j["input_version"] for j in jobs},{version})

    def test_new_input_job_rejects_old_interval_or_changed_data(self):
        plan,version=self.publish()
        with self.assertRaisesRegex(ValueError,"input_job_interval"):
            I.resolve(self.root,{"input_version":version,"timerange":"20260301-20260731"})
        file=self.root/"data/input_versions"/version/"futures"/I.NAMES[0]
        file.write_bytes(file.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"input_data_changed"):I.resolve(self.root,{"input_version":version})

    def test_source_change_during_download_refused(self):
        plan=self.plan();receipt=self.stage(plan)
        (self.root/"config/qfthin_bt.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError,"download_source_changed"):I.publish(self.root,plan,receipt)

    def test_crash_after_rename_recovers_same_version_and_keeps_old_config(self):
        plan=self.plan();receipt=self.stage(plan)
        with patch.object(I,"_adopt",side_effect=RuntimeError("synthetic_after_rename")):
            with self.assertRaises(RuntimeError):I.publish(self.root,plan,receipt)
        self.assertIsNone(I.current(self.root))
        version=I.publish(self.root,plan,receipt)
        self.assertEqual(I.current(self.root)["input_version"],version)
        self.assertEqual(len(list((self.root/"data/input_versions").iterdir())),1)

    def test_physical_limit_counts_partial_and_completed_data(self):
        plan=self.plan();receipt=self.stage(plan);amount=I.managed_bytes(self.root)
        with patch.object(I,"DOWNLOAD_LIMIT",amount-1):
            with self.assertRaisesRegex(ValueError,"download_new_data_limit"):I.publish(self.root,plan,receipt)
        version=I.publish(self.root,plan,receipt)
        self.assertEqual(I.managed_bytes(self.root),amount)
        unknown=self.root/"data/input_staging/orphan.json";unknown.write_bytes(b"123")
        self.assertEqual(I.managed_bytes(self.root),amount+3)

    def test_symlink_or_missing_source_rejected(self):
        source=self.root/"runner/download_data.ps1";raw=source.read_bytes();source.unlink()
        outside=self.root/"outside";outside.write_bytes(raw);source.symlink_to(outside)
        with self.assertRaisesRegex(ValueError,"input_symlink"):self.plan()

    def test_bounded_download_failure_returns_without_touching_research_or_outbox(self):
        def failed(root,plan,python):self.stage(plan,code=7)
        first=I.advance(self.root,"synthetic",at=self.at,run=failed)
        self.assertEqual(first["state"],"DOWNLOAD_FAILED");self.assertEqual(first["exit_code"],7)
        self.assertEqual(S.jobs(self.root),[])
        with patch.object(I.time,"time",return_value=time.time()+901):
            second=I.advance(self.root,"synthetic",at=self.at,run=failed)
        self.assertEqual(second["attempt"],2)
        self.assertEqual(len(list((self.root/"state/input_download").glob("*.receipt.json"))),2)
        self.assertEqual(len(list((self.root/"data/input_staging").iterdir())),2)

    def test_pause_new_prevents_download_pause_upload_does_not(self):
        S.atomic(self.root/"state/research_control.json",{"schema_version":1,"pause_new":True,"pause_upload":False})
        self.assertEqual(I.advance(self.root,"synthetic",at=self.at)["state"],"PAUSED_NEW_INPUT")
        S.atomic(self.root/"state/research_control.json",{"schema_version":1,"pause_new":False,"pause_upload":True})
        result=I.advance(self.root,"synthetic",at=self.at,run=lambda r,p,py:self.stage(p))
        self.assertEqual(result["state"],"PUBLISHED")

    def test_live_old_download_across_day_boundary_never_spawns_second(self):
        plan=self.plan();directory=self.root/"state/input_download"
        S.atomic(directory/(plan["execution_id"]+".plan.json"),plan)
        S.atomic(directory/(plan["execution_id"]+".receipt.json"),{"status":"RUNNING","pid":123,"born":100,
                 "plan_id":plan["plan_id"],"execution_id":plan["execution_id"]})
        S.observe(self.root,input_update={"state":"DOWNLOAD_STARTING","plan_id":plan["plan_id"],"execution_id":plan["execution_id"]})
        with patch.object(S,"process_alive",return_value=True):
            result=I.advance(self.root,"synthetic",at=utc("2026-10-25T02:00:00Z"),run=lambda *a:self.fail("second child"))
        self.assertEqual(result["state"],"DOWNLOAD_RUNNING");self.assertEqual(result["plan_id"],plan["plan_id"])

    def test_missing_previous_spawn_receipt_never_starts_second_child(self):
        plan=self.plan();directory=self.root/"state/input_download"
        S.atomic(directory/(plan["execution_id"]+".plan.json"),plan)
        for state in ("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"):
            S.observe(self.root,input_update={"state":state,"plan_id":plan["plan_id"],"execution_id":plan["execution_id"]})
            result=I.advance(self.root,"synthetic",at=utc("2026-10-25T02:00:00Z"),run=lambda *a:self.fail("unknown original spawn must not be repeated"))
            self.assertEqual(result["state"],"DOWNLOAD_RECONCILE_REQUIRED")
            self.assertEqual(result["plan_id"],plan["plan_id"])
            self.assertEqual(result["reason"],"previous_spawn_receipt_missing_no_recompute")

    def test_download_wait_does_not_stop_existing_sidework_thread(self):
        worker=L.SideWork(self.root);observed=threading.Event()
        worker.tick=lambda:observed.set()
        worker.start()
        try:
            def failed(root,plan,python):
                self.assertTrue(observed.wait(2));self.stage(plan,code=7)
            result=I.advance(self.root,"synthetic",at=self.at,run=failed)
            self.assertEqual(result["state"],"DOWNLOAD_FAILED")
            self.assertTrue(worker.thread.is_alive())
        finally:worker.close()

    def test_loop_uses_original_jobs_after_publish(self):
        self.drain_old();calls=[]
        def advance(root,python):return I.advance(root,python,at=self.at,run=lambda r,p,py:self.stage(p))
        real=I.advance
        def finite(root,python):return real(root,python,at=self.at,run=lambda r,p,py:self.stage(p))
        with patch.object(I,"advance",finite):
            result=L.iteration(self.root,guard=lambda r:{"ok":True},run=lambda r,j:(calls.append(j) or 0))
        self.assertEqual(result,"PROGRESS");self.assertEqual(len(calls),1)
        self.assertTrue(calls[0]["input_version"])

    def test_real_download_child_nonzero_exit_receipt_not_ps_print_success(self):
        plan=self.plan()
        process=lambda pid=None:SimpleNamespace(pid=pid or os.getpid(),create_time=lambda:1.0,children=lambda recursive:[])
        fake=SimpleNamespace(Process=process,NoSuchProcess=ProcessLookupError,
             virtual_memory=lambda:SimpleNamespace(available=8,total=10),
             disk_usage=lambda _:SimpleNamespace(free=100*1024**3,total=200*1024**3))
        with patch.dict(sys.modules,{"psutil":fake}),patch.object(I.subprocess,"run",return_value=SimpleNamespace(stdout="2026.9",returncode=0)),patch.object(I,"command",return_value=[sys.executable,"-c","raise SystemExit(7)"]):
            self.assertEqual(I.child(self.root,plan,sys.executable),7)
        receipt=S.load(self.root/"state/input_download"/(plan["execution_id"]+".receipt.json"))
        self.assertEqual((receipt["status"],receipt["exit_code"],receipt["engine_version"]),("EXITED",7,"2026.9"))
        self.assertEqual(S.jobs(self.root),[])

    def test_public_funding_http_failure_records_bounded_details(self):
        plan = self.plan()
        plan["identity"]["native_profile"] = dict(I.NATIVE_PROFILE)
        fake = SimpleNamespace(Process=lambda: SimpleNamespace(pid=os.getpid(), create_time=lambda: 1.0))
        seed = {"state": "REUSED_FAILED_NATIVE_PUBLIC_DOWNLOAD", "phases": []}
        error = HTTPError("https://example.invalid/should-not-record", 429, "should-not-record", {}, None)
        self.addCleanup(error.close)
        with (
            patch.dict(sys.modules, {"psutil": fake}),
            patch.object(I, "native_plan", return_value=True),
            patch.object(I, "resolve", return_value={"config": {"exchange": {}}}),
            patch.object(I, "seed_stage", return_value=seed),
            patch.object(I.subprocess, "run", return_value=SimpleNamespace(stdout="2026.10", returncode=0)),
            patch("urllib.request.urlopen", side_effect=error),
        ):
            self.assertEqual(I.child(self.root, plan, sys.executable), 1)
        path = self.root / "state/input_download" / (plan["execution_id"] + ".receipt.json")
        receipt = S.load(path)
        self.assertEqual(receipt["status"], "EXITED")
        self.assertEqual(receipt["failure_detail"], {
            "exception_class": "HTTPError", "http_status": 429, "funding_symbol": "BTCUSDT",
            "funding_start_utc_ms": int(I.day(plan["download_timerange"].split("-")[0]).timestamp()*1000),
        })
        self.assertNotIn("should-not-record", path.read_text())

    def test_download_wrong_engine_never_calls_market_cli(self):
        plan=self.plan()
        fake=SimpleNamespace(Process=lambda:SimpleNamespace(pid=os.getpid(),create_time=lambda:1.0))
        with patch.dict(sys.modules,{"psutil":fake}),patch.object(I.subprocess,"run",return_value=SimpleNamespace(stdout="2026.8",returncode=0)),patch.object(I.subprocess,"Popen",side_effect=AssertionError("wrong engine downloads")):
            self.assertEqual(I.child(self.root,plan,sys.executable),13)

    def test_actual_funding_two_columns_and_legacy_six_accepted_not_three(self):
        plan=self.plan();self.stage(plan)
        name="BTC_USDT_USDT-1h-funding_rate.json";file=self.root/"data/input_staging"/plan["execution_id"]/"futures"/name
        rows=json.loads(file.read_bytes())
        self.assertEqual(I.validate_data(file,name,plan)["row_width"],2)
        file.write_text(json.dumps([r+[0,0,0,0] for r in rows]))
        self.assertEqual(I.validate_data(file,name,plan)["row_width"],6)
        file.write_text(json.dumps([r+[0] for r in rows]))
        with self.assertRaisesRegex(ValueError,"input_candle_schema"):I.validate_data(file,name,plan)

    def test_current_nine_file_seed_preserved_and_prepend_append_separate(self):
        plan=self.plan();receipt=self.stage(plan)
        staging=self.root/"data/input_staging"/plan["execution_id"]
        original={}
        for name in I.NAMES:
            all_rows=json.loads((staging/"futures"/name).read_bytes())
            end=I.day("20261022").timestamp()*1000+(16 if "funding_rate" in name else 15)*3600000
            rows=[r for r in all_rows if I.day("20260901").timestamp()*1000 <= r[0] <= end]
            file=self.root/"data/futures"/name;file.write_text(json.dumps(rows));original[name]=file.read_bytes()
        shutil.rmtree(staging);staging.mkdir()
        seed=I.seed_stage(self.root,plan)
        self.assertEqual(seed["phases"],["prepend","append"])
        self.assertEqual(len(seed["files"]),9)
        self.assertEqual({n:(self.root/"data/futures"/n).read_bytes() for n in I.NAMES},original)
        self.assertIn("--prepend",I.command(self.root,plan,"python","prepend"))
        self.assertNotIn("--prepend",I.command(self.root,plan,"python","append"))
        self.assertEqual(seed["files"][I.NAMES[0]]["source_sha256"],S.digest(original[I.NAMES[0]]))
        with self.assertRaises(ValueError):I.publish(self.root,plan,receipt)

    def test_seed_internal_gap_is_not_masked_as_new_data(self):
        plan=self.plan();self.stage(plan)
        stage=self.root/"data/input_staging"/plan["execution_id"]
        for n in I.NAMES:shutil.copyfile(stage/"futures"/n,self.root/"data/futures"/n)
        file=self.root/"data/futures"/I.NAMES[0];rows=json.loads(file.read_bytes());file.write_text(json.dumps(rows[:5]+rows[6:]))
        shutil.rmtree(stage);stage.mkdir()
        with self.assertRaisesRegex(ValueError,"input_seed_internal_gap"):I.seed_stage(self.root,plan)

    def test_exit_zero_but_partial_data_retries_bounded_and_preserves_failed_bytes(self):
        def partial(root,plan,python):
            self.stage(plan);(self.root/"data/input_staging"/plan["execution_id"]/"futures"/I.NAMES[1]).unlink()
        result=I.advance(self.root,"synthetic",at=self.at,run=partial)
        self.assertEqual(result["state"],"DOWNLOAD_FAILED");self.assertEqual(result["missing_file"],I.NAMES[1])
        with patch.object(I.time,"time",return_value=time.time()+901):
            second=I.advance(self.root,"synthetic",at=self.at,run=partial)
        self.assertEqual(second["state"],"WAIT_DOWNLOAD_REPAIR")
        self.assertEqual(I.advance(self.root,"synthetic",at=self.at,run=lambda *a:self.fail("third unchanged attempt")),second)
        self.assertEqual(len(list((self.root/"data/input_staging").iterdir())),2)

    def test_native_runner_args_and_real_signed_package_bind_same_new_input(self):
        self.drain_old();plan,version=self.publish();job=S.replenish(self.root)[0]
        spec=importlib.util.spec_from_file_location("private_newinput_runner",HERE/"runner/research_item.py")
        runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
        runner.ROOT=str(self.root)
        argv=["runner","--item",job["item"],"--param",job["param_id"],"--stage","IS","--timerange",job["timerange"],"--skip-extra"]
        calls=[]
        def fake_backtest(args,tag,item_dir):
            calls.append(list(args))
            return {"exit_code":0,"timed_out":False,"resource_stop":None,"metrics":{"trades":0,"Absolute profit":0.0,"Absolute drawdown":0.0},"artifacts":[]}
        with patch.object(sys,"argv",argv),patch.object(runner.subprocess,"run",return_value=SimpleNamespace(stdout="2026.9",returncode=0)),patch.object(runner,"run_freqtrade",fake_backtest):
            self.assertEqual(runner.main(),0)
        context=I.resolve(self.root,job)
        self.assertEqual(len(calls),4)
        self.assertTrue(all(args[args.index("--datadir")+1]==str(context["config_path"].parent) for args in calls))
        self.assertEqual(calls[1][calls[1].index("--config")+1],str(self.root/"items"/job["item"]/"config_cost2x.json"))
        result=S.load(self.root/"items"/job["item"]/"result.json")
        self.assertEqual(result["input_binding"]["input_version"],version)
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        import zipfile
        key=Ed25519PrivateKey.generate()
        from analysis_gate_v1 import AnalysisEvidenceRequired
        with self.assertRaises(AnalysisEvidenceRequired):
            P.package(self.root,job['item'],job['param_id'],key)
        # Explicit synthetic original analyses for this packaging contract only;
        # the fake --skip-extra engine above does not authorize a strategy.
        from test_windows_supply_core import synthetic_analysis_contract
        synthetic_analysis_contract(self.root,result,context['config_path'])
        put(self.root/'items'/job['item']/'result.json',result)
        row=P.package(self.root,job["item"],job["param_id"],key)
        with zipfile.ZipFile(row["zip"]) as z:
            manifest=json.loads(z.read("manifest.json"));evidence=json.loads(z.read("evidence.json"))
        self.assertEqual(evidence["input_version"],version)
        self.assertEqual(evidence["data_interval"],plan["identity"]["timerange"])
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        from executor.intake_v1 import Intake
        pub=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        hub=Intake((self.root/"private-hub").resolve())
        hub.register("test-producer",pub,manifest,trusted_receipt_sha256="0"*64,receiver="Main")
        raw=Path(row["zip"]).read_bytes();first,again=hub.package(raw),hub.package(raw)
        self.assertEqual(first["status"],"VERIFIED");self.assertTrue(again["duplicate"])
        self.assertEqual(first["receipt_id"],again["receipt_id"])
        # A later input publication does not rewrite old result/package identity.
        self.drain_version();self.publish(utc("2026-10-25T01:00:00Z"))
        again=P.package(self.root,job["item"],job["param_id"],key)
        self.assertEqual(Path(again["zip"]).read_bytes(),raw)

    def test_download_exceptions_record_terminal_without_secret_text(self):
        import subprocess
        fake=SimpleNamespace(Process=lambda pid=None:SimpleNamespace(pid=pid or os.getpid(),create_time=lambda:1.0),NoSuchProcess=ProcessLookupError)
        cases=[("version",subprocess.TimeoutExpired("SECRET_URL",20)),
               ("seed",ValueError("input_seed_internal_gap")),("spawn",FileNotFoundError("SECRET_PATH"))]
        for kind,error in cases:
            with self.subTest(kind=kind):
                plan=I.make_plan(self.root,self.at,attempt=cases.index((kind,error))+1)
                run=patch.object(I.subprocess,"run",side_effect=error) if kind=="version" else patch.object(I.subprocess,"run",return_value=SimpleNamespace(stdout="2026.9",returncode=0))
                seed=patch.object(I,"seed_stage",side_effect=error) if kind=="seed" else patch.object(I,"seed_stage",return_value={"phases":["append"],"files":{}})
                spawn=patch.object(I.subprocess,"Popen",side_effect=error if kind=="spawn" else AssertionError("unexpected spawn"))
                with patch.dict(sys.modules,{"psutil":fake}),run,seed,spawn:
                    self.assertEqual(I.child(self.root,plan,sys.executable),1)
                path=self.root/"state/input_download"/(plan["execution_id"]+".receipt.json")
                receipt=S.load(path)
                self.assertEqual((receipt["status"],receipt["exit_code"]),("EXITED",1))
                self.assertNotIn("SECRET",path.read_text())

    def test_uncertain_live_download_is_not_falsely_marked_exited(self):
        plan=self.plan()
        proc=SimpleNamespace(pid=999,poll=lambda:None)
        fake=SimpleNamespace(Process=lambda pid=None:SimpleNamespace(pid=pid or os.getpid(),create_time=lambda:1.0),
             NoSuchProcess=ProcessLookupError,virtual_memory=lambda:(_ for _ in ()).throw(RuntimeError("unreadable")))
        with patch.dict(sys.modules,{"psutil":fake}),patch.object(I.subprocess,"run",return_value=SimpleNamespace(stdout="2026.9",returncode=0)),patch.object(I,"seed_stage",return_value={"phases":["append"],"files":{}}),patch.object(I.subprocess,"Popen",return_value=proc),patch.object(I,"_settle_download",return_value=False):
            self.assertEqual(I.child(self.root,plan,sys.executable),1)
        receipt=S.load(self.root/"state/input_download"/(plan["execution_id"]+".receipt.json"))
        self.assertEqual(receipt["status"],"RECONCILE_REQUIRED");self.assertIsNone(receipt["exit_code"])

    def test_closed_snapshot_preserves_raw_and_binds_both_full_hashes(self):
        plan=self.plan();receipt=self.stage(plan)
        stage=self.root/"data/input_staging"/plan["execution_id"];raws={}
        for name in I.NAMES:
            file=stage/"futures"/name;rows=json.loads(file.read_bytes());step=8*3600000 if "funding_rate" in name else 3600000
            rows.append([rows[-1][0]+step]+rows[-1][1:]);file.write_text(json.dumps(rows));raws[name]=file.read_bytes()
        receipt["closed_snapshot"]=I.freeze_closed_snapshot(self.root,plan)
        self.assertTrue(all(m["excluded_rows"]==1 for m in receipt["closed_snapshot"]["files"].values()))
        version=I.publish(self.root,plan,receipt);base=self.root/"data/input_versions"/version
        identity=I.resolve(self.root,{"input_version":version})["manifest"]["identity"]
        for name in I.NAMES:
            self.assertEqual((base/"raw/futures"/name).read_bytes(),raws[name])
            self.assertEqual(identity["download_raw"][name]["raw_sha256"],S.digest(raws[name]))
        expected=sum(p.stat().st_size for p in (base/"raw/futures").iterdir())+sum(p.stat().st_size for p in (base/"futures").iterdir())+sum(p.stat().st_size for p in (self.root/"data/futures").iterdir())
        self.assertEqual(I.managed_bytes(self.root),expected)

    def test_snapshot_cannot_hide_gap_or_invalid_excluded_row(self):
        plan=self.plan();self.stage(plan);stage=self.root/"data/input_staging"/plan["execution_id"]
        file=stage/"futures"/I.NAMES[0];original=file.read_bytes();rows=json.loads(original)
        for value in (rows[:10]+rows[11:],rows+[[rows[-1][0]+3600000,float("nan"),1,1,1,0]]):
            file.write_text(json.dumps(value))
            with self.assertRaises(ValueError):I.freeze_closed_snapshot(self.root,plan)
            self.assertFalse((stage/"raw").exists())
        file.write_bytes(original)

    def test_snapshot_interrupted_after_raw_move_resumes_without_loss(self):
        plan=self.plan();self.stage(plan);stage=self.root/"data/input_staging"/plan["execution_id"]
        original=(stage/"futures"/I.NAMES[0]).read_bytes();actual=S.exclusive;count=[0]
        def cut(path,raw):
            count[0]+=1
            if count[0]==1:raise RuntimeError("synthetic interruption")
            return actual(path,raw)
        with patch.object(S,"exclusive",side_effect=cut):
            with self.assertRaises(RuntimeError):I.freeze_closed_snapshot(self.root,plan)
        self.assertEqual((stage/"raw/futures"/I.NAMES[0]).read_bytes(),original)
        result=I.freeze_closed_snapshot(self.root,plan)
        self.assertEqual(result["files"][I.NAMES[0]]["raw_sha256"],S.digest(original))

    def test_snapshot_projected_raw_and_selection_limit_is_checked_before_write(self):
        plan=self.plan();self.stage(plan);stage=self.root/"data/input_staging"/plan["execution_id"]
        before=I.managed_bytes(self.root)
        with patch.object(I,"DOWNLOAD_LIMIT",before):
            with self.assertRaisesRegex(ValueError,"download_new_data_limit"):I.freeze_closed_snapshot(self.root,plan)
        self.assertFalse((stage/"raw").exists());self.assertEqual(I.managed_bytes(self.root),before)


if __name__ == "__main__":unittest.main()
