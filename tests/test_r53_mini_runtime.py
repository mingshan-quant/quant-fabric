"""Synthetic process/state proof; market performance and field adoption remain unproven."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

HERE = Path(os.environ.get("QF_R53_SOURCE_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(HERE/"core/producer"))
sys.path.insert(1, str(HERE/"producer"))
import supply_core as S
import loop as LOOP
import runtime_context_v1 as LOCAL
import throughput as T
import analysis_gate_v1 as GATE


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NODE = load("r53_node", HERE/"producer/node_runtime_v1.py")
ADAPTER = load("r53_adapter", HERE/"adapters/macos/run_local_factory.py")
BUILD = load("r53_build", HERE/"tools/build_mini_runtime.py")


RUNNER = '''import argparse,json,os,time,hashlib
from pathlib import Path
import sys
root=Path(os.environ['QF_THIN_ROOT']);sys.path.insert(0,str(root/'producer'))
import supply_core as S
p=argparse.ArgumentParser();p.add_argument('--item');p.add_argument('--param');p.add_argument('--stage');p.add_argument('--timerange');p.add_argument('--skip-extra',action='store_true');a=p.parse_args()
job=next(j for j in S.jobs(root) if j['item']==a.item)
directory=root/'items'/a.item;directory.mkdir(parents=True,exist_ok=True)
with (directory/'launches.txt').open('a') as f:f.write(os.environ['QF_JOB_ATTEMPT']+'\\n')
time.sleep(float(os.environ.get('R53_TEST_DELAY','.15')))
if a.item==os.environ.get('R53_TEST_FAIL'):raise SystemExit(7)
artifact=directory/'stages/main/artifacts/same-name.json';artifact.parent.mkdir(parents=True,exist_ok=True)
artifact.write_text(json.dumps({'synthetic_item':a.item,'synthetic_value':sum(range(5000))},sort_keys=True))
result={'research_status':'COMPLETE','candidate_hash':job['candidate_hash'],'param_id':a.param,'item':a.item,'input_binding':{k:job[k] for k in ('strategy_sha256','data_sha256','config_sha256','evaluation_sha256')},'attempt_id':os.environ['QF_JOB_ATTEMPT'],'artifact_sha256':S.file_hash(artifact)}
S.atomic(directory/'result.json',result)
'''


class Runtime(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict(os.environ, {"QF_LOCAL_RESEARCH_ONLY": "1", "QF_TOTAL_RESEARCH_THREADS": "8", "QF_HISTORY_DEDUP": "UNKNOWN"}))
        self.install(self.root)

    def install(self, root):
        for name in NODE.SOURCE_FILES:
            if name.startswith("core/"):
                target = name.removeprefix("core/")
            elif name == "PIPELINE.md":
                target = "dashboard/PIPELINE.md"
            else:
                target = name
            path = root/target
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((HERE/name).read_bytes())

    def jobs(self, count=4, root=None):
        root = root or self.root
        jobs = [{"item": str(i), "param_id": "P" + str(i), "stage": "IS", "timerange": "20250601-20260228",
                 "candidate_hash": hashlib.sha256(str(i).encode()).hexdigest(), "status": "RESERVED",
                 "strategy_sha256": "a"*64, "data_sha256": {"a": "b"*64},
                 "config_sha256": "c"*64, "evaluation_sha256": "d"*64} for i in range(1, count+1)]
        S.atomic(root/"state/continuation.json", {"supply": {"version": S.VERSION, "jobs": jobs, "last_batch": None}})
        (root/"runner/research_item.py").write_text(RUNNER)
        return jobs

    def test_atomic_claim_has_one_winner_no_duplicate_attempt(self):
        job = self.jobs(1)[0]
        def claim(_):
            try:
                return S.claim_job(self.root, job["candidate_hash"])["attempt_id"]
            except BlockingIOError:
                return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            attempts = list(pool.map(claim, range(8)))
        self.assertEqual(len([x for x in attempts if x]), 1)
        self.assertEqual(S.jobs(self.root)[0]["status"], "STARTING")

    def test_confirmed_historical_stage_resume_reuses_attempt_and_consumes_exact_proof(self):
        job = self.jobs(1)[0]
        path = self.root/"items/1/main.execution.json"
        S.atomic(path,{"status":"EXITED","binding":"c"*64,"result":{"exit_code":0}})
        proof = {"relative":"items/1/main.execution.json","tag":"main","binding":"c"*64,"sha256":S.file_hash(path)}
        S.update_job(self.root,job["candidate_hash"],historical_version="b"*64,attempt_id="a"*32,
                     recovery="EXACT_EXIT_RECEIPT_SETTLED_NO_RECOMPUTE",resume_stage_receipt=proof,pid=123,born=123.)
        with patch.object(S,"process_alive",return_value=False):
            resumed = S.claim_job(self.root,job["candidate_hash"])
        self.assertEqual(resumed["attempt_id"],"a"*32)
        self.assertEqual(resumed["resume_count"],1)
        self.assertNotIn("resume_stage_receipt",resumed)
        with self.assertRaises(BlockingIOError):S.claim_job(self.root,job["candidate_hash"])

    def test_serial_n2_n4_have_equal_synthetic_artifacts_and_one_launch_each(self):
        hashes = []
        for n in (1, 2, 4):
            root = self.root/("n" + str(n));root.mkdir();self.install(root)
            jobs = self.jobs(root=root)
            with patch.dict(os.environ, {"QF_RESEARCH_CONCURRENCY": str(n)}):
                with S.lock(root/"state/.core-loop.lock", wait=False):
                    for offset in range(0, len(jobs), n):
                        LOOP.run_batch(root, jobs[offset:offset+n])
            self.assertEqual({j["status"] for j in S.jobs(root)}, {"RESULT_READY"})
            result_hashes = []
            for job in jobs:
                result = S.load(root/"items"/job["item"]/"result.json")
                self.assertEqual(result["candidate_hash"], job["candidate_hash"])
                self.assertEqual(len((root/"items"/job["item"]/"launches.txt").read_text().splitlines()), 1)
                result_hashes.append(result["artifact_sha256"])
            self.assertEqual(len(set(result_hashes)), 4)
            hashes.append(result_hashes)
        self.assertEqual(hashes[0], hashes[1]);self.assertEqual(hashes[0], hashes[2])

    def test_single_failed_child_does_not_cancel_three_other_children(self):
        jobs = self.jobs()
        with patch.dict(os.environ, {"R53_TEST_FAIL": "2", "QF_RESEARCH_CONCURRENCY": "4"}):
            LOOP.run_batch(self.root, jobs)
        statuses = {j["item"]: j["status"] for j in S.jobs(self.root)}
        self.assertEqual(statuses, {"1": "RESULT_READY", "2": "FAILED", "3": "RESULT_READY", "4": "RESULT_READY"})

    def test_stale_result_cannot_be_new_attempt_or_recovered_as_current(self):
        job = self.jobs(1)[0]
        S.atomic(self.root/"items/1/result.json", {"research_status": "COMPLETE", "candidate_hash": job["candidate_hash"], "param_id": "P1", "attempt_id": "old"})
        with self.assertRaisesRegex(ValueError, "unreconciled_result"):
            S.claim_job(self.root, job["candidate_hash"])
        job.update(status="RESEARCHING", attempt_id="current")
        with self.assertRaisesRegex(ValueError, "recovery_result_identity"):
            LOOP.recover(self.root, job)

    def wait_for_runner(self, root, seconds=8):
        until = time.monotonic()+seconds
        while time.monotonic() < until:
            current = S.jobs(root)[0]
            if current.get("pid") and current.get("born"):
                return current
            time.sleep(.02)
        self.fail("synthetic runner did not publish PID/birth")

    def test_child_kill_preserves_attempt_and_never_blind_reclaims(self):
        job = self.jobs(1)[0]
        with patch.dict(os.environ, {"R53_TEST_DELAY": "5"}):
            thread = threading.Thread(target=LOOP.run_research, args=(self.root, job))
            thread.start();current = self.wait_for_runner(self.root)
            self.assertTrue(S.process_alive(current["pid"], current["born"]))
            os.kill(current["pid"], signal.SIGTERM)
            thread.join(8)
        self.assertFalse(thread.is_alive())
        settled = S.jobs(self.root)[0]
        self.assertEqual(settled["status"], "FAILED")
        self.assertEqual(settled["attempt_id"], current["attempt_id"])
        with self.assertRaises(BlockingIOError):
            S.claim_job(self.root, job["candidate_hash"])

    def test_parent_kill_reconnects_original_child_and_result_without_second_launch(self):
        job = self.jobs(1)[0]
        code = "import sys;sys.path.insert(0,sys.argv[1]+'/producer');import loop,supply_core as S;from pathlib import Path;r=Path(sys.argv[1]);\nwith S.lock(r/'state/.core-loop.lock',wait=False):loop.run_research(r,S.jobs(r)[0])"
        env = dict(os.environ, R53_TEST_DELAY="1", QF_THIN_PYTHON=sys.executable)
        parent = subprocess.Popen([sys.executable, "-c", code, str(self.root)], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(lambda: parent.poll() is None and parent.kill())
        current = self.wait_for_runner(self.root)
        parent.kill();parent.wait(timeout=8)
        with S.lock(self.root/"state/.core-loop.lock", wait=False):
            observed = LOOP.recover(self.root, current)
            self.assertEqual(observed["status"], "RESEARCHING")
            until = time.monotonic()+8
            while not (self.root/"items/1/result.json").exists() and time.monotonic() < until:
                time.sleep(.03)
            recovered = LOOP.recover(self.root, S.jobs(self.root)[0])
        self.assertEqual(recovered["status"], "RESULT_READY")
        self.assertEqual(recovered["attempt_id"], current["attempt_id"])
        self.assertEqual(len((self.root/"items/1/launches.txt").read_text().splitlines()), 1)
        parent.stderr.close()

    def test_unsigned_local_result_has_original_ref_without_false_delivery(self):
        job = self.jobs(1)[0]
        LOOP.run_research(self.root, job)
        path = self.root/"items/1/result.json";before = path.read_bytes()
        current = S.jobs(self.root)[0]
        LOCAL.local_result(self.root, current)
        settled = S.jobs(self.root)[0]
        self.assertEqual(settled["status"], "LOCAL_RESULT_READY")
        self.assertNotEqual(settled["status"], "PACKAGED")
        ref = S.load(self.root/settled["local_result_ref"])
        self.assertFalse(ref["signed"]);self.assertFalse(ref["uploaded"])
        self.assertFalse(ref["first_discovery_countable"])
        self.assertEqual(ref["historical_dedup"], "UNKNOWN")
        self.assertEqual(path.read_bytes(), before)

    def test_two_plan_exhaustions_keep_frozen_untried_and_holdout_semantics(self):
        fixture_module = load("r53_continuing_fixture", HERE/"tests/test_r41_continuing_plan.py")
        fixture = fixture_module.ContinuingPlanTests()
        fixture.setUp()
        try:
            prior = copy.deepcopy(fixture.state["historical_research"])
            plans, semantics = [], set()
            for _ in range(3):
                specs, rules, _ = fixture.options()
                self.assertEqual(len(specs), 12)
                self.assertFalse(semantics & {s["mechanism_semantic_sha256"] for s in specs})
                semantics.update(s["mechanism_semantic_sha256"] for s in specs)
                plans.append(specs[0]["continuing_plan_id"])
                for spec in specs:
                    self.assertEqual(spec["timerange"], fixture_module.H.IS_RANGE)
                    self.assertEqual(spec["research_purpose"], "DEVELOPMENT_ONLY")
                    fixture.attempt(spec, status="LOCAL_RESULT_READY")
            self.assertEqual(len(set(plans)), 3)
            self.assertEqual(fixture.state["continuing_research"]["closed_plan_count"], 2)
            self.assertEqual(fixture.state["historical_research"], prior)
            self.assertEqual(len(semantics), 36)
        finally:
            fixture.doCleanups()

    def test_total_threads_never_multiplies_with_child_count(self):
        for count in (1, 2, 4):
            env = T.child_environment(self.root, cpu_count=14, concurrency=count)
            self.assertLessEqual(int(env["OMP_NUM_THREADS"])*count, 8)
        with self.assertRaises(ValueError):
            T.child_environment(self.root, cpu_count=4, concurrency=4)

    def node(self):
        return {"schema_version": 2, "node_id": "mini-research-01", "platform": "darwin",
                "root": str(self.root), "python": sys.executable, "data_dir": str(self.root/"public-data"),
                "producer": {"producer_id": "research-01", "display_name": "研究工蜂一号"},
                "runtime": {"kind": "colima-arm64", "docker_context": "colima-quant-fabric", "image": NODE.FT_IMAGE,
                            "cpus": 14, "memory_bytes": 32*1024**3, "concurrency": 1, "total_threads": 8},
                "source_commit": "a"*40, "source_manifest_sha256": "b"*64}

    def test_strict_mini_config_is_named_research01_and_cannot_enable_parallel(self):
        value = self.node();path = self.root/"node.json";path.write_text(json.dumps(value))
        plan = NODE.execution_plan(NODE.load_node(path))
        self.assertEqual(plan["producer_id"], "research-01");self.assertEqual(plan["host_mounts"], [])
        self.assertEqual(plan["network"], "none");self.assertEqual(plan["execution"], "NOT_STARTED")
        self.assertNotIn("D:", json.dumps(plan))
        for mutation in (lambda v: v["runtime"].update(image="freqtradeorg/freqtrade:latest"),
                         lambda v: v["runtime"].update(concurrency=4),
                         lambda v: v["producer"].update(producer_id="local-01-qfthin"),
                         lambda v: v.update(private_key="FICTIONAL")):
            v = copy.deepcopy(value);mutation(v);path.write_text(json.dumps(v))
            with self.assertRaises(ValueError):
                NODE.load_node(path)

    def test_inventory_rejects_secret_names_and_symlinks(self):
        (self.root/"handoff/keys").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "mini_forbidden_input"):
            ADAPTER.inventory(self.root, 256*1024**2)
        shutil.rmtree(self.root/"handoff")
        (self.root/"sym").symlink_to(self.root/"producer/loop.py")
        with self.assertRaisesRegex(ValueError, "mini_forbidden_input"):
            ADAPTER.inventory(self.root, 256*1024**2)

    def test_public_metadata_is_a_frozen_input_pin_and_changed_original_is_refused(self):
        data = self.root/"data";path=data/"public_metadata/exchangeInfo.json";path.parent.mkdir(parents=True)
        path.write_bytes(b'{"symbols":[],"synthetic":true}')
        expected=S.file_hash(path)
        S.atomic(self.root/"freeze/public_egress.json",{"metadata_sha256":expected})
        with patch.dict(os.environ,{"QF_PUBLIC_METADATA_SHA256":expected,"QF_THIN_DATA_DIR":str(data)}):
            self.assertEqual(LOCAL.public_input_pin(self.root),expected)
            path.write_bytes(b'{"symbols":[],"changed":true}')
            with self.assertRaisesRegex(ValueError,"public_metadata_original_changed"):
                LOCAL.public_input_pin(self.root)

    def test_prepare_exact_inventory_has_no_subprocess_or_private_key_access(self):
        root = self.root/"ready";root.mkdir();self.install(root)
        data = self.root/"public-data";data.mkdir();(data/"public.json").write_text("[[1,2,3,4,5,6]]")
        sources = ADAPTER.inventory(root, 256*1024**2)
        S.atomic(root/"NODE_SOURCE_MANIFEST.json", {"schema_version": 1, "source_commit": "a"*40, "files": sources})
        S.atomic(root/"config/qfthin_bt.json", {"datadir": "/qf/data", "exchange": {"name": "binance", "key": "", "secret": ""}})
        S.atomic(root/"freeze/mini_data_manifest.json", {"schema_version": 1, "files": ADAPTER.inventory(data, 4*1024**3)})
        inputs = {name: {"bytes": (root/name).stat().st_size, "sha256": S.file_hash(root/name)}
                  for name in ("config/qfthin_bt.json", "freeze/mini_data_manifest.json")}
        S.atomic(root/"NODE_INPUT_MANIFEST.json", {"schema_version": 1, "files": inputs, "historical_dedup": "UNKNOWN"})
        node = self.node();node.update(root=str(root), data_dir=str(data), source_manifest_sha256=S.file_hash(root/"NODE_SOURCE_MANIFEST.json"))
        with patch.object(ADAPTER.subprocess, "run", side_effect=AssertionError("prepare must not execute")):
            result = ADAPTER.prepare(node)
        self.assertEqual(result["state"], "PREPARED_NOT_STARTED")
        self.assertEqual(result["host_mounts"], []);self.assertFalse(result["signed"])
        metadata=data/"public_metadata/exchangeInfo.json";metadata.parent.mkdir();metadata.write_bytes(b'{"symbols":[]}')
        endpoint="http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1"
        S.atomic(root/"config/qfthin_bt.json",{"datadir":"/qf/data","exchange":{"ccxt_config":{"urls":{"api":{"fapiPublic":endpoint}},"options":{"fetchMarkets":{"types":["linear"]}}}}})
        S.atomic(root/"freeze/public_egress.json",{"schema_version":1,"plan_id":"f"*64,"metadata_sha256":S.file_hash(metadata),"proxy_source_sha256":S.file_hash(root/"producer/public_market_proxy_v1.py"),"endpoint":endpoint})
        S.atomic(root/"freeze/mini_data_manifest.json",{"schema_version":1,"files":ADAPTER.inventory(data,4*1024**3)})
        inputs={name:{"bytes":(root/name).stat().st_size,"sha256":S.file_hash(root/name)}for name in ("config/qfthin_bt.json","freeze/public_egress.json","freeze/mini_data_manifest.json")}
        S.atomic(root/"NODE_INPUT_MANIFEST.json",{"schema_version":1,"files":inputs,"historical_dedup":"UNKNOWN"})
        public=ADAPTER.prepare(node,"qf-mini-public-fixture")
        self.assertEqual(public["network"],"qf-mini-public-fixture")
        self.assertEqual(public["public_egress"]["metadata_sha256"],S.file_hash(metadata))
        with self.assertRaisesRegex(ValueError,"mini_internal_public_network_name"):
            ADAPTER.prepare(node,"bridge")
        (root/"unlisted.py").write_text("# not in reviewed source")
        with self.assertRaisesRegex(ValueError, "mini_exact_runtime_inventory"):
            ADAPTER.prepare(node)

    @unittest.skipUnless(shutil.which("git"), "fixed source builder test requires git")
    def test_mini_builder_consumes_one_fixed_git_tree_and_exact_dependencies(self):
        repo = self.root/"fixed-git";repo.mkdir()
        for name in NODE.SOURCE_FILES:
            target = repo/name;target.parent.mkdir(parents=True, exist_ok=True);target.write_bytes((HERE/name).read_bytes())
        env = dict(os.environ, GIT_AUTHOR_NAME="R53 synthetic fixture", GIT_COMMITTER_NAME="R53 synthetic fixture",
                   GIT_AUTHOR_EMAIL="fixture@invalid", GIT_COMMITTER_EMAIL="fixture@invalid")
        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args], env=env, stderr=subprocess.DEVNULL).decode().strip()
        git("init", "-q");git("add", ".");git("commit", "-qm", "synthetic fixed source closure")
        commit = git("rev-parse", "HEAD")
        result = BUILD.build(repo, commit, self.root/"built")
        manifest = json.loads((self.root/"built/NODE_SOURCE_MANIFEST.json").read_bytes())
        self.assertEqual(result["source_manifest_sha256"], S.file_hash(self.root/"built/NODE_SOURCE_MANIFEST.json"))
        self.assertIn("producer/runtime_context_v1.py", manifest["files"])
        self.assertIn("adapters/macos/run_local_factory.py", manifest["files"])
        for name, expected in manifest["files"].items():
            self.assertEqual(S.file_hash(self.root/"built"/name), expected["sha256"])
        with self.assertRaisesRegex(ValueError, "mini_fixed_commit"):
            BUILD.build(repo, "main", self.root/"moving-ref")

    def test_runner_stage_artifacts_and_tmp_are_isolated_with_actual_subprocesses(self):
        code = """import sys,json,os
from pathlib import Path
sys.path.insert(0,sys.argv[1]+'/core/runner')
import research_item as R
r=Path(sys.argv[2]);item=sys.argv[3];d=r/'items'/item;d.mkdir(parents=True)
R.ROOT=str(r);R.PY=sys.executable;R.INPUT_BINDING={'synthetic_item':item};R.ATTEMPT_ID='synthetic-'+item
artifact=d/'stages/main/artifacts/same-name.json'
task='from pathlib import Path;import os,sys;Path(sys.argv[1]).write_text(sys.argv[2]);print(os.environ["TMPDIR"])'
result=R.run_freqtrade(['-c',task,str(artifact),item],'main',str(d))
print(json.dumps(result,sort_keys=True))
"""
        def run(item):
            process = subprocess.run([sys.executable, "-c", code, str(HERE), str(self.root), str(item)],
                                     capture_output=True, text=True, timeout=20)
            self.assertEqual(process.returncode, 0, process.stderr)
            return json.loads(process.stdout)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(run, range(1, 5)))
        paths = []
        for item, result in enumerate(results, 1):
            self.assertEqual(result["exit_code"], 0)
            self.assertEqual(len(result["artifacts"]), 1)
            path = Path(result["artifacts"][0]["path"]);paths.append(path)
            self.assertEqual(path.read_text(), str(item))
            self.assertEqual(result["artifacts"][0]["sha256"], S.file_hash(path))
            stdout = Path(result["stdout_path"]).read_text()
            self.assertIn(str(self.root/"items"/str(item)/"stages/main/tmp"), stdout)
            self.assertGreaterEqual(result["cpu_seconds"], 0)
        self.assertEqual(len(set(paths)), 4)

    @unittest.skipUnless(sys.platform == "linux" and platform.machine() in {"aarch64", "arm64"}, "actual ARM64 engine probe requires fixed container")
    def test_actual_arm64_ft_metadata_identity(self):
        import continuing_l0 as C
        result = C._runtime(sys.executable)
        self.assertTrue(os.path.samefile(result["owner_executable"], sys.executable))
        self.assertTrue(os.path.samefile(result["base_executable"], sys.executable))


class AnalysisGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve();self.directory = self.root/"items/1";self.directory.mkdir(parents=True)
        self.result = {"item": "1", "strategy_class": "QFThinP1", "timerange": "20250601-20260228", "input_binding": {"frozen": True}, "attempt_id": "a"*32}
        self.config = self.root/"config.json";S.atomic(self.config,{"datadir":"/qf/data"})
        self.result["input_binding"]["config_sha256"] = S.file_hash(self.config)

    def stage(self, tag, text="", csv_bias="False"):
        argv = ["-m", "freqtrade", tag+"-analysis", "--config", str(self.config), "--datadir", "/qf/data", "--strategy", self.result["strategy_class"], "--timerange", self.result["timerange"]]
        artifacts = []
        if tag == "lookahead":
            path = self.directory/"lookahead.csv"
            path.write_text("filename,strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\nqfthin_p1.py,QFThinP1,"+csv_bias+",21,0,0,\n")
            argv += ["--lookahead-analysis-exportfilename", str(path)]
            artifacts.append({"path": str(path), "bytes": path.stat().st_size, "sha256": S.file_hash(path)})
        invocation = {"argv": argv, "python": sys.executable, "input_binding": self.result["input_binding"], "attempt_id": self.result["attempt_id"]}
        binding = S.digest(invocation)
        run = {"exit_code": 0, "timed_out": False, "resource_stop": None, "artifacts": artifacts,
               "invocation_binding": binding, "attempt_id": self.result["attempt_id"]}
        for stream in ("stdout", "stderr"):
            path = self.directory/(tag+"."+stream+".txt");path.write_text(text if stream == "stderr" else "")
            run[stream+"_path"] = str(path);run[stream+"_sha256"] = S.file_hash(path)
        self.result[tag] = run
        S.atomic(self.directory/(tag+".execution.json"), {"status": "EXITED", "binding": binding, "invocation": invocation, "result": run})

    def good(self):
        self.stage("lookahead")
        self.stage("recursive", "No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.")

    def test_only_original_successful_both_analyses_pass(self):
        self.good();self.assertEqual(GATE.require_pass(self.root, self.result)["recursive"], "PASS")

    def test_skipped_or_failed_or_mixed_recursive_output_cannot_sign(self):
        with self.assertRaises(ValueError):GATE.require_pass(self.root, self.result)
        self.good();self.stage("lookahead", csv_bias="True")
        with self.assertRaisesRegex(ValueError, "lookahead_not_passed"):GATE.require_pass(self.root, self.result)
        self.good();self.stage("recursive", "No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.\nRecursive Analysis")
        with self.assertRaisesRegex(ValueError, "recursive_not_passed"):GATE.require_pass(self.root, self.result)

    def test_cached_log_csv_or_attempt_changed_is_not_fresh_evidence(self):
        self.good();(self.directory/"lookahead.csv").write_text("cached adjacent result")
        with self.assertRaisesRegex(ValueError, "lookahead_csv_original"):GATE.require_pass(self.root, self.result)
        self.good();self.result["attempt_id"] = "new"
        with self.assertRaisesRegex(ValueError, "analysis_execution_evidence"):GATE.require_pass(self.root, self.result)

    def test_post_l1_analysis_sidecar_preserves_original_result_and_is_hash_bound(self):
        self.good()
        original = copy.deepcopy(self.result)
        original.update(lookahead={"status":"UNKNOWN"},recursive={"status":"UNKNOWN"})
        S.atomic(self.directory/"result.json",original)
        before = (self.directory/"result.json").read_bytes()
        sidecar = {"schema_version":1,"research_result_sha256":S.file_hash(self.directory/"result.json"),
                   "input_binding":original["input_binding"],"candidate_hash":original.get("candidate_hash"),
                   "attempt_id":original["attempt_id"],"lookahead":self.result["lookahead"],"recursive":self.result["recursive"]}
        S.atomic(self.directory/"strategy_analysis.json",sidecar)
        self.assertEqual(GATE.require_pass(self.root,original)["lookahead"],"PASS")
        self.assertEqual((self.directory/"result.json").read_bytes(),before)
        sidecar["research_result_sha256"]="0"*64
        S.atomic(self.directory/"strategy_analysis.json",sidecar)
        with self.assertRaisesRegex(ValueError,"strategy_analysis_original_binding"):
            GATE.require_pass(self.root,original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
