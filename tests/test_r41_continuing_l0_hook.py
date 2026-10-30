"""Original C/S/H + L0 hook integration; no real D data or native child runs.

Copies the reviewed runtime into a temporary installed layout. Only the native
runner/process probes are doubles. Synthetic L0 signal counts test admission,
lineage and recovery, never market economics, Windows adoption or qualification.
When outside the repository set QF_R41_HOOK_SOURCE_ROOT to the reviewed tree.
"""
from contextlib import ExitStack, contextmanager
from copy import deepcopy
import importlib
import importlib.util
import itertools
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SOURCE = Path(os.environ.get("QF_R41_HOOK_SOURCE_ROOT", Path(__file__).resolve().parents[1]))
NATIVE = (SOURCE / ("core" if (SOURCE / "core").is_dir() else "producer/windows_runtime")) / 'producer'
NAMES = ("supply_core", "historical_research_v1", "throughput", "l0_vectorized_v1",
         "l0_refinement_v1", "l0_run_files_v1", "continuing_plan", "continuing_l0")
# S.save_state's strict closed-job path must use this installed closure, never
# accidentally a repository fallback left by another suite in sys.modules.
STORE_NAMES = ("closed_jobs_v1", "result_delivery", "contract_v1", "semantic_ast_v1")
ALL_NAMES = NAMES + STORE_NAMES
# One in-memory byte snapshot per test run, so concurrent Main edits cannot mix
# candidate revisions between individual fixtures. No source files are changed.
SOURCE_BYTES = {}
for _name in ALL_NAMES:
    _path = (NATIVE if (NATIVE / (_name + ".py")).exists() else SOURCE / "producer") / (_name + ".py")
    SOURCE_BYTES[_name] = _path.read_bytes()
RUNNER_BYTES = ((SOURCE / ("core" if (SOURCE / "core").is_dir() else "producer/windows_runtime")) / 'runner/research_item.py').read_bytes()


class HookIntegration(unittest.TestCase):
    source_bytes = SOURCE_BYTES
    source_names = ALL_NAMES
    runner_bytes = RUNNER_BYTES
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        installed = self.root / "producer"; installed.mkdir()
        for name in self.source_names:
            (installed / (name + ".py")).write_bytes(self.source_bytes[name])
        (self.root / "runner").mkdir()
        (self.root / "runner/research_item.py").write_bytes(self.runner_bytes)
        previous = {name: sys.modules.get(name) for name in self.source_names}
        for name in self.source_names: sys.modules.pop(name, None)
        sys.path.insert(0, str(installed))
        def restore():
            sys.path.remove(str(installed))
            for name, module in previous.items():
                if module is None: sys.modules.pop(name, None)
                else: sys.modules[name] = module
        self.addCleanup(restore)
        modules = [importlib.import_module(name) for name in NAMES]
        self.S, self.H, self.T, self.L, self.R, self.F, self.C, self.CL = modules
        for relative in ("freeze/history", "config", "data/original/futures", "strategies", "items", "records"):
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        self.cfg = {"datadir": str(self.root / "data/original"), "timeframe": "1h",
                    "trading_mode": "futures", "fee": 0.0005,
                    "exchange": {"pair_whitelist": [self.H.PAIRS[0]]}}
        self.rules = {"ranges": {"in_sample": self.H.IS_RANGE, "out_of_sample_reserved": self.H.OLD_OOS},
            "engine": {"version_expected": "2026.9"},
            "params": {"consumption": "KEEP -> same param promoted to reserved out-of-sample"},
            "costs": {"fee_declared": 0.0005, "funding_rate": "application UNKNOWN"},
            "keep_rules": {"min_trades": 20, "min_profit_factor": 1.05}}
        self.S.atomic(self.root / "config/qfthin_bt.json", self.cfg)
        self.S.atomic(self.root / "freeze/rules.json", self.rules)
        self.S.atomic(self.root / "freeze/freeze_manifest.json",
                      {"variants": [self.H.frozen_row(f) for f in self.H.FAMILIES]})
        for name in self.S.DATA_NAMES:
            (self.root / "data/original/futures" / name).write_bytes(b"[[1,2,3,4,5,6]]\n")
        identity = {"request": {"authority": {"kind": "R41_CONTINUING_OWNER",
                                                "source_sha256": self.C.OWNER_SOURCE_SHA256}}}
        old_id = self.S.digest(identity); manifest = self.root / "freeze/history" / (old_id + ".json")
        self.S.atomic(manifest, {"version": old_id, "identity": identity})
        self.state = {"supply": {"version": self.S.VERSION, "jobs": [], "last_batch": None},
            "historical_research": {"version": old_id, "manifest_sha256": self.S.file_hash(manifest),
                "old_record_count": 84, "cumulative_search_count": 63, "used_cpu_seconds": 7200},
            "financial_unknown": {"held": "UNKNOWN", "unsettled": 768 * 1024**2}}
        # Actual original finite C grid exhausts without an installed L0 component.
        component = installed / "continuing_l0.py"; raw = component.read_bytes(); component.unlink()
        count = 0
        while True:
            specs, _, _ = self.options()
            if not specs: break
            for spec in specs: self.attempt(spec); count += 1
        self.assertEqual(count, 82)
        component.write_bytes(raw)
        row = self.H.frozen_row("trend"); source = self.S.render(row, "OldBudget").encode()
        (self.root / "strategies/qfthin_oldbudget.py").write_bytes(source)
        # Synthetic old-budget job, not a repair to an actual legacy record.
        # Original S/HR publish candidate_hash before appending every job.
        old_candidate = self.S.digest({"fixture": "SYNTHETIC_OLD_BUDGET_ONLY",
            "param_id": "OldBudget", "row": row, "source_sha256": self.S.digest(source)})
        self.old_job = {"item": "900", "param_id": "OldBudget", "candidate_hash": old_candidate,
            "strategy_sha256": self.S.digest(source),
            "status": "WAIT_HISTORY_BUDGET", "stage": "HISTORICAL_IS", "timerange": self.H.IS_RANGE,
            "history_stage_charges": {"main": {"cpu_seconds": 7200}},
            "history_wait": {"reason": "HISTORY_BUDGET_EXHAUSTED"}}
        self.state["supply"]["jobs"].append(deepcopy(self.old_job))
        self.old_history = deepcopy(self.state["historical_research"])
        self.old_finance = deepcopy(self.state["financial_unknown"])
        self.S.save_state(self.root, self.state)

    def options(self):
        with self.S.lock(self.root / "state/.core-write.lock"):
            return self.C.options(self.root, self.state)

    def attempt(self, spec, status="PACKAGED"):
        param = spec["legacy_param_id"]; raw = self.S.render(spec["row"], param).encode()
        (self.root / ("strategies/qfthin_" + param.lower() + ".py")).write_bytes(raw)
        job = {"item": str(len(self.state["supply"]["jobs"]) + 1), "param_id": param,
            "stage": spec["stage"], "timerange": spec["timerange"], "status": status,
            "strategy_sha256": self.S.digest(raw), "candidate_hash": self.S.digest(raw),
            **{k: spec[k] for k in self.C.LINEAGE_FIELDS}}
        self.state["supply"]["jobs"].append(job)
        return job

    def publish_l0(self, plan, inputs, selector, directory, complete, blocks=None):
        """MOCK native child outputs: counts are synthetic, no prices are read."""
        exp = self.F.experiment(plan, inputs, selector)
        header = {**exp, "plan": plan, "inputs": inputs, "selector": selector}
        self.S.exclusive(directory / "RUN.json", self.L._raw(header) + b"\n")
        body = self.L._plan(plan)
        evaluation_bars = (body["end_ms"] - body["start_ms"]) // self.L.HOUR_MS
        receipts = {pair: {"original_file_sha256": entry["sha256"],
            "original_file_bytes": entry["bytes"],
            "selected_json_sha256": self.L._hash(["SYNTHETIC_COUNTS_NOT_D", pair]),
            "selected_rows": evaluation_bars + body["warmup_bars"],
            "selection_start_ms": body["start_ms"] - body["warmup_bars"] * self.L.HOUR_MS,
            "selection_end_ms": body["end_ms"]} for pair, entry in inputs["data"].items()}
        chain, index, processed = self.L._hash(header), 0, 0
        for pair in self.L.PAIRS:
            stream = (r for r in self.L.candidates(plan) if r["pair"] == pair)
            while True:
                chunk = list(itertools.islice(stream, self.F.BLOCK_SIZE))
                if not chunk: break
                if blocks is not None and index >= blocks: return processed
                intent = {"run_id": exp["run_id"], "block_index": index, "previous_sha256": chain,
                          "candidate_ids": [r["candidate_id"] for r in chunk]}
                entry = inputs["data"][pair]
                # The actual C caller resolves ROOT before passing it to the
                # child. Use that exact invocation path, not tempfile's /var
                # alias for the same /private/var location on macOS.
                child_root = Path(directory).parents[2]
                base = (child_root / "data" if entry["storage"] == "QF_THIN_DATA"
                        else child_root.parent / "quant-fabric/userdata/data")
                result = {"state": "L0_BLOCK_CALCULATED", "plan_sha256": plan["plan_sha256"],
                          "source_kind": body["mode"], "processed_before_block": processed,
                          "raw_source_sha256": receipts[pair]["selected_json_sha256"],
                          "source_ref": str(self.F._path(base, entry["path"])),
                          "evaluation_bars": evaluation_bars,
                          "results": [{**r, "entry_signal_bars": 20 + r["first"] % 9,
                           "exit_signal_bars": 12 + r["second"] % 7} for r in chunk],
                          "fixture": "SYNTHETIC_COUNTS_NOT_D_OR_NATIVE_RESEARCH"}
                wrapped = {"intent_sha256": self.L._hash(intent), "result": result,
                           "result_sha256": self.L._hash(result)}
                self.S.exclusive(directory / ("block-%05d.intent.json" % index), self.L._raw(intent) + b"\n")
                self.S.exclusive(directory / ("block-%05d.result.json" % index), self.L._raw(wrapped) + b"\n")
                chain = wrapped["result_sha256"]; index += 1; processed += len(chunk)
        if complete:
            summary = {"schema_version": 1, "run_id": exp["run_id"],
                "state": "COMPLETE_L0_NOT_NATIVE_RESEARCH", "plan_sha256": plan["plan_sha256"],
                "selector_sha256": selector["policy_sha256"], "inputs_sha256": self.L._hash(inputs),
                "source_kind": plan["plan"]["mode"], "candidate_count": processed,
                "block_count": index, "last_result_sha256": chain, "native_research_runs": 0,
                "qualification": "NOT_GRANTED", "fixture": "SYNTHETIC_COUNTS_NO_REAL_D_READ",
                "data_receipts": receipts}
            self.S.exclusive(directory / "SUMMARY.json", self.L._raw(summary) + b"\n")
        return processed

    def runner_double(self, *outcomes):
        owner = self; modes = iter(outcomes or ("COMPLETE",))
        class NativeRunnerDouble:
            PY = owner.F.FT_LAUNCHER
            INPUT_BINDING = None
            calls = 0
            def run_freqtrade(runner, args, tag, item_dir, *, auxiliary_limits, on_running):
                runner.calls += 1; mode = next(modes); directory = Path(item_dir)
                binding = owner.S.digest({"argv": args, "python": runner.PY,
                    "input_binding": runner.INPUT_BINDING, "auxiliary_limits": auxiliary_limits})
                receipt = {"status": "RUNNING", "binding": binding, "pid": 900001,
                           "born": 123.0, "started_at": "1970-01-01T00:02:02Z"}
                path = directory / "l0.execution.json"; owner.S.atomic(path, receipt)
                on_running(path, dict(receipt))
                if mode == "UNKNOWN": raise RuntimeError("MOCK_unknown_child_exit")
                values = [owner.F._json(owner.root / args[args.index(key) + 1])
                          for key in ("--plan", "--inputs", "--selector")]
                processed = owner.publish_l0(*values, directory, mode == "COMPLETE",
                                             None if mode == "COMPLETE" else 3)
                (directory / "l0.stdout.txt").write_bytes(owner.L._raw({
                    "state": "COMPLETE_L0_NOT_NATIVE_RESEARCH" if mode == "COMPLETE" else "WAIT_RESOURCE",
                    "run_id": runner.INPUT_BINDING["run_id"], "processed": processed}) + b"\n")
                (directory / "l0.stderr.txt").write_bytes(b"")
                result = {"exit_code": 0, "resource_stop": None, "timed_out": False, "artifacts": []}
                receipt.update(status="EXITED", result=result); owner.S.atomic(path, receipt)
                return result
        return NativeRunnerDouble()

    @contextmanager
    def native_boundary(self, runner):
        process = SimpleNamespace(create_time=lambda: 100.0)
        fake_psutil = SimpleNamespace(Process=lambda: process)
        identities = {"owner_executable": r"C:\fixture\owner.exe",
                      "launcher_executable": self.F.FT_LAUNCHER,
                      "base_executable": r"C:\fixture\ft-base.exe"}
        with patch.object(self.CL, "_runner", return_value=runner), \
             patch.object(self.CL, "_runtime", return_value=identities), \
             patch.object(self.S, "process_alive", return_value=False), \
             patch.dict(sys.modules, {"psutil": fake_psutil}):
            yield

    def directory(self):
        return self.root / "items/l0" / self.state["l0_refinement"]["run_id"]

    def assert_old_preserved(self):
        self.assertEqual(self.state["historical_research"], self.old_history)
        self.assertEqual(self.state["financial_unknown"], self.old_finance)
        self.assertIn(self.old_job, self.state["supply"]["jobs"])

    def test_current_source_pins_reach_fresh_l0_metadata_and_request(self):
        self.assertEqual(tuple(self.F.PINS), ("supply_core.py", "historical_research_v1.py", "throughput.py"))
        self.F.load_native(self.root)
        runner=self.runner_double("COMPLETE")
        with self.native_boundary(runner):
            metadata=self.CL._runtime
            proposed=self.options()[0]
            self.assertEqual(metadata.call_count,1)
        self.assertEqual(len(proposed),15)
        self.assertNotEqual(self.state["l0_refinement"]["run_id"],self.F.LEGACY_71_RUN)
        self.assertEqual(runner.calls,1)
        self.assert_old_preserved()

    def test_current_unresolved_job_blocks_before_l0_metadata_or_new_child(self):
        self.state["supply"]["jobs"].append({"status":"RECONCILE_REQUIRED","candidate_hash":"e"*64})
        before=deepcopy(self.state["supply"]["jobs"])
        with patch.object(self.CL,"_runtime",side_effect=AssertionError("unresolved work admitted")):
            self.assertEqual(self.options()[0],[])
        self.assertEqual(self.state["supply"]["jobs"],before)
        self.assertEqual(self.state["continuing_wait"]["reason"],"CONTINUING_PRIOR_EXECUTION_OR_RESERVATION")

    def test_absent_component_keeps_old_grid_wait_despite_repo_module(self):
        (self.root / "producer/continuing_l0.py").unlink()
        with patch.object(self.CL, "options", side_effect=AssertionError("uninstalled component invoked")):
            self.assertEqual(self.options()[0], [])
        self.assertEqual(self.state["continuing_research"]["state"], "EXHAUSTED")
        self.assert_old_preserved()

    def test_closed_store_and_receipt_validator_use_installed_complete_closure(self):
        store = self.S._job_store()
        modules = {"closed_jobs_v1": store, **{name: importlib.import_module(name)
                   for name in ("result_delivery", "contract_v1")}}
        for name, module in modules.items():
            self.assertEqual(Path(module.__file__).resolve(),
                             (self.root / "producer" / (name + ".py")).resolve())
            self.assertEqual(Path(module.__file__).read_bytes(), self.source_bytes[name])
        self.assert_old_preserved()

    def test_unknown_legacy_missing_candidate_identity_is_not_repaired_or_erased(self):
        # J must not manufacture a historical business identity to fit storage.
        # The original S/HR consumers also require candidate_hash unconditionally.
        path = self.root / "state/continuation.json"
        raw = self.F._json(path)
        old = next(job for job in raw["supply"]["jobs"] if job["item"] == "900")
        del old["candidate_hash"]
        self.S.atomic(path, raw)
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "closed_jobs_job_identity"):
            self.S.load(path, {})
        self.assertEqual(path.read_bytes(), before)
        original = json.loads(before)
        self.assertEqual(original["historical_research"]["used_cpu_seconds"], 7200)
        self.assertEqual(original["financial_unknown"], self.old_finance)
        self.assertEqual(len(original["supply"]["jobs"]), 83)
        self.assertNotIn("candidate_hash", original["supply"]["jobs"][-1])
        self.assertFalse((self.root / "state/closed_jobs_v1").exists())

    def test_complete_child_missing_data_receipt_rejected_without_relaunch(self):
        runner = self.runner_double()
        original = self.publish_l0
        def incomplete(*args, **kwargs):
            count = original(*args, **kwargs)
            summary_path = args[3] / "SUMMARY.json"
            if summary_path.exists():
                summary = self.F._json(summary_path)
                summary.pop("data_receipts")
                self.S.atomic(summary_path, summary)
            return count
        with self.native_boundary(runner), patch.object(self, "publish_l0", incomplete):
            with self.assertRaisesRegex(ValueError, "l0_complete_data_receipts"):
                self.options()
            with self.assertRaisesRegex(ValueError, "l0_complete_data_receipts"):
                self.options()
        self.assertEqual(runner.calls, 1)
        self.assert_old_preserved()

    def test_installed_component_must_be_actual_import_origin(self):
        with patch.object(self.CL, "__file__", str(self.root / "other/continuing_l0.py")):
            with self.assertRaisesRegex(ValueError, "installed_component_origin"):
                self.options()
        self.assert_old_preserved()

    def test_c82_to_fifteen_and_two_exhaustions_new_plans_without_recalibration(self):
        runner = self.runner_double(); new_keys, plans = set(), []
        old_keys = self.C._seen(self.root, self.state["supply"]["jobs"])
        with self.native_boundary(runner):
            for _ in range(3):
                specs, rules, sources = self.options()
                self.assertEqual(len(specs), 15)
                self.assertEqual(rules, self.rules)
                self.assertIn("l0_plan_manifest", sources)
                plans.append(specs[0]["continuing_plan_id"])
                keys = {self.H.candidate_identity_key(self.H.PAIRS[0], s["mechanism_semantic_sha256"])
                        for s in specs}
                self.assertEqual(len(keys), 15); self.assertFalse(keys & (new_keys | old_keys))
                new_keys.update(keys)
                for spec in specs:
                    self.assertEqual((spec["stage"], spec["timerange"]), ("IS", self.H.IS_RANGE))
                    self.assertEqual(spec["research_purpose"], "DEVELOPMENT_ONLY")
                    self.assertEqual(spec["legacy_param_id"], spec["reuse_param_id"])
                    self.attempt(spec)
        self.assertEqual(len(set(plans)), 3); self.assertEqual(len(new_keys), 45)
        self.assertEqual(self.state["l0_refinement"]["closed_plan_count"], 2)
        self.assertEqual(runner.calls, 1)
        self.assert_old_preserved()

    def test_development_results_cannot_enter_original_oos_successor(self):
        runner = self.runner_double()
        with self.native_boundary(runner): specs, _, _ = self.options()
        for spec in specs: self.attempt(spec)
        # Even an unavailable/high-profit result must never be loaded to promote these jobs.
        with patch.object(self.S, "load", wraps=self.S.load) as reads:
            result = self.S.keep_validation_options(self.root, self.state, self.rules,
                                                   self.S.data_identity(self.root, self.rules))
        self.assertEqual(result, [])
        self.assertFalse(any(str(call.args[0]).endswith("/result.json") for call in reads.call_args_list))
        self.assert_old_preserved()

    def test_real_state_bound_blocks_child_before_spawn_without_clearing(self):
        # Measure the original writer's physical projection, including bounded
        # storage diagnostic fields; the logical view has a nonpersistent CAS
        # context and is deliberately not the physical-size oracle.
        self.state["large_unknown"] = "x" * 196608
        first = self.S.save_state(self.root, self.state)
        self.state["large_unknown"] += "x" * (524288 - first["control_bytes"] - 70)
        self.S.save_state(self.root, self.state)
        before = (self.root / "state/continuation.json").read_bytes()
        self.assertEqual(len(before), 524288 - 70)
        runner = self.runner_double()
        with self.native_boundary(runner):
            with self.assertRaisesRegex(ValueError, "STATE_HEADROOM"):
                self.options()
        self.assertEqual(runner.calls, 0)
        self.assertEqual((self.root / "state/continuation.json").read_bytes(), before)
        self.assert_old_preserved()

    def test_unknown_native_exit_never_launches_again(self):
        runner = self.runner_double("UNKNOWN")
        with self.native_boundary(runner):
            with self.assertRaisesRegex(RuntimeError, "MOCK_unknown_child_exit"): self.options()
            with self.assertRaisesRegex(ValueError, "prior_exit_unknown"): self.options()
        self.assertEqual(runner.calls, 1)
        self.assertEqual(self.F._json(self.directory() / "l0.execution.json")["status"], "RUNNING")
        self.assert_old_preserved()

    def test_explicit_wait_resumes_only_remaining_committed_prefix(self):
        runner = self.runner_double("WAIT", "COMPLETE")
        with self.native_boundary(runner):
            self.assertEqual(self.options()[0], [])
            directory = self.directory(); before = (directory / "block-00000.result.json").read_bytes()
            old_receipt = (directory / "l0.execution.json").read_bytes()
            specs, _, _ = self.options()
        self.assertEqual(len(specs), 15); self.assertEqual(runner.calls, 2)
        self.assertEqual((directory / "block-00000.result.json").read_bytes(), before)
        self.assertEqual((directory / "attempts" / self.L._hash(old_receipt) / "l0.execution.json").read_bytes(), old_receipt)
        self.assert_old_preserved()

    def test_intent_without_result_cannot_resume_wait(self):
        runner = self.runner_double("WAIT", "COMPLETE")
        with self.native_boundary(runner):
            self.options(); (self.directory() / "block-00001.result.json").unlink()
            with self.assertRaisesRegex(ValueError, "l0_(?:unknown_block_exit|unknown_or_gapped_blocks)_no_recompute"):
                self.options()
        self.assertEqual(runner.calls, 1)

    def test_wait_missing_middle_block_must_not_recompute_it(self):
        runner = self.runner_double("WAIT", "COMPLETE")
        with self.native_boundary(runner):
            self.options()
            for suffix in ("intent", "result"):
                (self.directory() / ("block-00001." + suffix + ".json")).unlink()
            with self.assertRaises(ValueError): self.options()
        self.assertEqual(runner.calls, 1)

    def test_wait_with_timeout_or_resource_stop_must_not_restart(self):
        runner = self.runner_double("WAIT", "COMPLETE")
        with self.native_boundary(runner):
            self.options(); path = self.directory() / "l0.execution.json"
            receipt = self.F._json(path); receipt["result"]["timed_out"] = True
            self.S.atomic(path, receipt)
            with self.assertRaises(ValueError): self.options()
        self.assertEqual(runner.calls, 1)

    def test_wait_stdout_different_run_is_not_reusable_receipt(self):
        runner = self.runner_double("WAIT", "COMPLETE")
        with self.native_boundary(runner):
            self.options(); path = self.directory() / "l0.stdout.txt"
            record = self.F._json(path); record["run_id"] = "f" * 64
            path.write_bytes(self.L._raw(record) + b"\n")
            with self.assertRaises(ValueError): self.options()
        self.assertEqual(runner.calls, 1)

    def test_missing_starting_receipt_is_unknown_not_first_launch(self):
        runner = self.runner_double("UNKNOWN")
        with self.native_boundary(runner):
            with self.assertRaisesRegex(RuntimeError, "MOCK_unknown_child_exit"): self.options()
            (self.directory() / "l0.execution.json").unlink()
            with self.assertRaisesRegex(ValueError, "missing_prior_receipt_no_recompute"): self.options()
        self.assertEqual(runner.calls, 1)

    def test_wait_resume_transition_recovers_after_receipt_unlink(self):
        runner = self.runner_double("WAIT", "COMPLETE")
        with self.native_boundary(runner):
            self.options(); old_receipt = (self.directory() / "l0.execution.json").read_bytes()
            with patch.object(self.CL, "_runtime", side_effect=RuntimeError("MOCK_crash_after_wait_unlink")):
                with self.assertRaisesRegex(RuntimeError, "crash_after_wait_unlink"): self.options()
            self.assertFalse((self.directory() / "l0.execution.json").exists())
            saved = self.S.load(self.root / "state/continuation.json")["l0_refinement"]
            self.assertEqual(saved["state"], "RESUME_SETTLED_WAIT")
            self.assertEqual(saved["resume_receipt_sha256"], self.L._hash(old_receipt))
            self.assertEqual(len(self.options()[0]), 15)
        self.assertEqual(runner.calls, 2)
        self.assertEqual((self.directory() / "attempts" / self.L._hash(old_receipt) /
                          "l0.execution.json").read_bytes(), old_receipt)
        self.assert_old_preserved()

    def test_wait_status_malformed_outputs_fail_as_valueerror_and_empty_stderr_is_valid(self):
        directory = self.root / "log-fixture"; directory.mkdir()
        stdout = directory / "l0.stdout.txt"
        for raw in (b"", b"null\n", b"[]\n", b"{}\n", b'{"state":"WAIT_RESOURCE","run_id":"wrong","processed":0}\n'):
            stdout.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.CL._wait_status(stdout, "f" * 64)
        stderr = directory / "l0.stderr.txt"; stderr.write_bytes(b"")
        self.assertEqual(self.CL._log(stderr), b"")
        alias = directory / "alias.txt"; alias.symlink_to(stderr)
        with self.assertRaisesRegex(ValueError, "log_bound"): self.CL._log(alias)

    def test_complete_summary_without_confirmed_exit_does_not_start_new_child(self):
        runner = self.runner_double()
        with self.native_boundary(runner):
            self.options(); path = self.directory() / "l0.execution.json"
            receipt = self.F._json(path); receipt["status"] = "RUNNING"; self.S.atomic(path, receipt)
            with self.assertRaisesRegex(ValueError, "without_confirmed_exit"): self.options()
        self.assertEqual(runner.calls, 1)

    def test_complete_summary_reuses_scientific_chain_without_child_relaunch(self):
        runner = self.runner_double()
        with self.native_boundary(runner):
            first = self.options()
            with patch.object(runner, "run_freqtrade", side_effect=AssertionError("recomputed native child")):
                self.assertEqual(self.options(), first)
        self.assertEqual(runner.calls, 1)
        self.assert_old_preserved()

    def load_actual_runner(self):
        return self.CL._runner(self.root)

    def test_original_runner_new_callback_binds_exact_running_receipt_and_limits(self):
        runner = self.load_actual_runner(); runner.INPUT_BINDING = {"fixture": "NO_NATIVE_EXECUTION"}
        directory = self.root / "runner-fixture"; directory.mkdir()
        (self.root / "user_data/backtest_results").mkdir(parents=True)
        observed = []
        child = SimpleNamespace(pid=987, poll=lambda: 0, wait=lambda **kw: 0)
        process = SimpleNamespace(create_time=lambda: 123.0)
        def callback(path, receipt):
            raw = path.read_bytes(); self.assertEqual(self.F._decode(raw), receipt)
            self.assertEqual(receipt["status"], "RUNNING"); observed.append(self.L._hash(raw))
        def popen(argv, **kwargs):
            kwargs["stdout"].write(b'{"state":"WAIT_RESOURCE","fixture":"NO_NATIVE_EXECUTION"}\n')
            return child
        fake_psutil = SimpleNamespace(Process=lambda pid: process)
        with patch.object(runner, "HAVE_PSUTIL", True), patch.object(runner, "psutil", fake_psutil, create=True), \
             patch.object(runner.subprocess, "Popen", side_effect=popen) as spawn:
            result = runner.run_freqtrade(["synthetic-not-executed.py"], "l0", str(directory),
                                          auxiliary_limits=self.CL.LIMITS, on_running=callback)
        invocation = {"argv": ["synthetic-not-executed.py"], "python": runner.PY,
                      "input_binding": runner.INPUT_BINDING, "auxiliary_limits": self.CL.LIMITS}
        receipt = self.F._json(directory / "l0.execution.json")
        self.assertEqual(receipt["binding"], self.S.digest(invocation))
        self.assertEqual(receipt["status"], "EXITED"); self.assertEqual(result["exit_code"], 0)
        self.assertEqual(len(observed), 1); self.assertEqual(spawn.call_count, 1)
        self.assertIn("cpu_seconds_budget_charge", result)
        self.assert_old_preserved()

    def test_original_runner_unknown_exit_blocks_popen(self):
        runner = self.load_actual_runner(); runner.INPUT_BINDING = {"fixture": "NO_NATIVE_EXECUTION"}
        directory = self.root / "runner-fixture"; directory.mkdir()
        args = ["synthetic-not-executed.py"]
        binding = self.S.digest({"argv": args, "python": runner.PY,
            "input_binding": runner.INPUT_BINDING, "auxiliary_limits": self.CL.LIMITS})
        self.S.atomic(directory / "l0.execution.json", {"status": "STARTING", "binding": binding})
        with patch.object(runner.subprocess, "Popen", side_effect=AssertionError("unknown invocation repeated")):
            with self.assertRaisesRegex(RuntimeError, "exit_unknown"):
                runner.run_freqtrade(args, "l0", str(directory), auxiliary_limits=self.CL.LIMITS)
        self.assert_old_preserved()

    def test_original_runner_three_argument_exit_receipt_keeps_legacy_binding(self):
        runner = self.load_actual_runner(); runner.INPUT_BINDING = {"fixture": "LEGACY_THREE_ARGUMENTS"}
        directory = self.root / "runner-fixture"; directory.mkdir(); args = ["not-executed.py"]
        result = {"exit_code": 0, "metrics": {}, "artifacts": []}
        receipt = {"status": "EXITED", "binding": self.S.digest({"argv": args,
            "python": runner.PY, "input_binding": runner.INPUT_BINDING}), "result": result}
        self.S.atomic(directory / "legacy.execution.json", receipt)
        before = (directory / "legacy.execution.json").read_bytes()
        with patch.object(runner.subprocess, "Popen", side_effect=AssertionError("legacy replay spawned")):
            self.assertEqual(runner.run_freqtrade(args, "legacy", str(directory)), result)
        self.assertEqual((directory / "legacy.execution.json").read_bytes(), before)
        self.assert_old_preserved()

    def test_original_runner_failed_callback_cleans_only_fresh_tree(self):
        runner = self.load_actual_runner(); runner.INPUT_BINDING = {"fixture": "NO_NATIVE_EXECUTION"}
        directory = self.root / "runner-fixture"; directory.mkdir()
        (self.root / "user_data/backtest_results").mkdir(parents=True)
        events = []
        descendant = SimpleNamespace(terminate=lambda: events.append("fresh-descendant-terminate"))
        process = SimpleNamespace(create_time=lambda: 123.0, is_running=lambda: True,
                                  children=lambda recursive: [descendant])
        child = SimpleNamespace(pid=987, terminate=lambda: events.append("fresh-root-terminate"),
                                wait=lambda **kw: 0)
        fake_psutil = SimpleNamespace(Process=lambda pid: process,
            wait_procs=lambda children, timeout: (children, []), NoSuchProcess=ProcessLookupError)
        with patch.object(runner, "HAVE_PSUTIL", True), patch.object(runner, "psutil", fake_psutil, create=True), \
             patch.object(runner.subprocess, "Popen", return_value=child):
            with self.assertRaisesRegex(RuntimeError, "MOCK_callback_failed"):
                runner.run_freqtrade(["not-executed.py"], "l0", str(directory),
                    auxiliary_limits=self.CL.LIMITS,
                    on_running=lambda *args: (_ for _ in ()).throw(RuntimeError("MOCK_callback_failed")))
        self.assertEqual(events, ["fresh-descendant-terminate", "fresh-root-terminate"])
        self.assertEqual(self.F._json(directory / "l0.execution.json")["status"], "RUNNING")
        self.assert_old_preserved()


def frozen_scientific_case(method):
    """Old71-positive consumer tests explicitly request fixed R51 science.

    HookIntegration itself always defaults to the current SOURCE_BYTES above;
    its current admission/metadata/recovery tests are never redirected here.
    """
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import r53_fixed_science_fixture as fixed
    root=fixed.root()
    case=HookIntegration(method)
    paths={name:(root/'core/producer'/(name+'.py') if (root/'core/producer'/(name+'.py')).is_file()
                  else root/'producer'/(name+'.py'))for name in ALL_NAMES}
    case.source_bytes={name:path.read_bytes()for name,path in paths.items()if path.is_file()}
    case.source_names=tuple(case.source_bytes)
    case.runner_bytes=(root/'core/runner/research_item.py').read_bytes()
    return case

if __name__ == "__main__": unittest.main()
