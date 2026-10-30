"""Original C/S lock+ledger with new optional BTC selector; synthetic only.

The old10k/315 block fixture has mocked counts, not actual D data or native
backtests. New proposals/reservations are local test artifacts, never deployment.
"""
from copy import deepcopy
import importlib.util
from pathlib import Path
import shutil
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"),
               str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'), str(ROOT / "producer")]
import test_r41_continuing_l0_hook as original_hook
import test_r41_l0_legacy_science as original_science
import r53_fixed_science_fixture as fixed_science


class DownstreamHook(unittest.TestCase):
    """Old71-positive integration with explicit fixed-R51 scientific source."""
    @classmethod
    def setUpClass(cls):
        original_science.Legacy.setUpClass()
        cls.addClassCleanup(original_science.Legacy.tearDownClass)
        cls.helper_bytes = (fixed_science.root() / "producer/l0_downstream_selector_v2.py").read_bytes()

    def setUp(self):
        legacy = original_science.Legacy("test_storage_source_changed_old_completed_10000_is_read_only_reused")
        legacy.setUp(); self.addCleanup(legacy.doCleanups)
        previous = sys.modules.pop("l0_downstream_selector_v2", None)
        def restore_helper():
            sys.modules.pop("l0_downstream_selector_v2", None)
            if previous is not None: sys.modules["l0_downstream_selector_v2"] = previous
        self.addCleanup(restore_helper)
        self.case = c = original_hook.frozen_scientific_case("test_absent_component_keeps_old_grid_wait_despite_repo_module")
        c.setUp(); self.addCleanup(c.doCleanups)
        self.S, self.H, self.L, self.F, self.R, self.C, self.CL = c.S, c.H, c.L, c.F, c.R, c.C, c.CL
        self.root = c.root.resolve()
        (self.root / "producer/l0_downstream_selector_v2.py").write_bytes(self.helper_bytes)
        self.run_id = self.F.LEGACY_71_RUN
        self.folder = self.root / "items/l0" / self.run_id
        shutil.copytree(legacy.folder, self.folder)
        header = self.F._json(self.folder / "RUN.json")
        chain = self.L._hash(header); total = 0
        summary = self.F._json(self.folder / "SUMMARY.json")
        for index in range(summary["block_count"]):
            path = self.folder / ("block-%05d.result.json" % index)
            wrapper = self.F._json(path); result = wrapper["result"]
            pair = result["results"][0]["pair"]; entry = header["inputs"]["data"][pair]
            base = self.root.parent / "quant-fabric/userdata/data"
            result["source_ref"] = str(self.F._path(base, entry["path"]))
            intent_path = self.folder / ("block-%05d.intent.json" % index)
            intent = self.F._json(intent_path); intent["previous_sha256"] = chain
            wrapper = {"intent_sha256": self.L._hash(intent), "result": result,
                       "result_sha256": self.L._hash(result)}
            intent_path.write_bytes(self.L._raw(intent) + b"\n")
            path.write_bytes(self.L._raw(wrapper) + b"\n")
            chain = wrapper["result_sha256"]; total += len(result["results"])
        summary["last_result_sha256"] = chain
        (self.folder / "SUMMARY.json").write_bytes(self.L._raw(summary) + b"\n")
        receipt = deepcopy(legacy.receipt); receipt["binding"] = self.F.legacy_binding(self.root, self.run_id)
        (self.folder / "l0.execution.json").write_bytes(self.L._raw(receipt) + b"\n")
        c.state["l0_refinement"] = {
            "run_id": self.run_id, "state": "NATIVE_PLAN_ACTIVE",
            "summary_sha256": self.S.file_hash(self.folder / "SUMMARY.json"),
            "execution_sha256": self.S.file_hash(self.folder / "l0.execution.json")}
        self.assertEqual(total, 10000)
        self.assertEqual(self.S.file_hash(self.folder / "RUN.json"), self.F.LEGACY_71_HEADER_SHA256)
        with self.S.lock(self.root / "state/.core-write.lock"):
            self.S.save_state(self.root, c.state)
        self.original_history = deepcopy(c.state["historical_research"])
        self.original_finance = deepcopy(c.state["financial_unknown"])

    def state(self):
        return self.S.load(self.root / "state/continuation.json", {})

    def seed_mean_reversion_seen(self, *, archive=False):
        state = self.state(); cache = {}; count = 0
        plan = self.F._json(self.folder / "RUN.json")["plan"]
        for row in self.L.candidates(plan):
            if row["pair"] != self.H.PAIRS[0] or row["family"] != "mean_reversion": continue
            native = self.R.native_identity(row, supply=self.S, history=self.H, cache=cache)
            key = native["native_mechanism_pair_key"]; param = "MRR41L0" + key[:16]
            raw = self.S.render(native["frozen_row"], param).encode()
            self.S.exclusive(self.root / ("strategies/qfthin_" + param.lower() + ".py"), raw)
            count += 1
            state["supply"]["jobs"].append({
                "item": str(10000 + count), "param_id": param,
                "candidate_hash": self.S.digest(["SYNTHETIC_PRIOR_MR", key]),
                "strategy_sha256": self.S.digest(raw), "status": "PACKAGED",
                "mechanism_semantic_sha256": native["native_mechanism_semantic_sha256"],
                "research_purpose": "DEVELOPMENT_ONLY", "delivery_kind": "RESEARCH_RESULT",
                "research_exit": 0, "continuing_plan_id": "3" * 64,
                "result_sha256": self.S.digest(["SYNTHETIC_RESULT", key]), "parent_feedback": None})
        with self.S.lock(self.root / "state/.core-write.lock"):
            if archive:
                with self.S.lock(self.root / "state/.core-result-upload.lock", wait=False):
                    # Only storage fixture acknowledgements; actual receipt
                    # acceptance is covered by the dedicated original suite.
                    self.S._job_store().save(self.root, state, atomic=self.S.atomic,
                        exclusive=self.S.exclusive, compact_at=1,
                        eligible=lambda job: {"policy": "ACCEPTED_DEVELOPMENT_LIGHT_RESULT_V1",
                                              "fixture": "SYNTHETIC_STORAGE_ONLY"})
            else:
                self.S.save_state(self.root, state)
        return count

    def options(self):
        with self.S.lock(self.root / "state/.core-write.lock"), \
             patch.object(self.S, "process_alive", return_value=False), \
             patch.object(self.CL, "_runner", side_effect=AssertionError("NO_RESCAN_OR_CHILD")):
            state = self.state()
            return self.C.options(self.root, state)

    def reserve(self):
        import input_versions as I
        _, rules, sources = self.S.catalogue(self.root)
        with patch.object(self.S, "process_alive", return_value=False), \
             patch.object(self.S, "catalogue", return_value=([], rules, sources)), \
             patch.object(I, "make_plan", return_value={"ready": False, "reason": "WAIT_TWO_UNUSED_CLOSED_UTC_DAYS"}), \
             patch.object(self.CL, "_runner", side_effect=AssertionError("NO_RESCAN_OR_CHILD")):
            return self.S.replenish(self.root, limit=2)

    def assert_old_preserved(self):
        state = self.state()
        self.assertEqual(state["historical_research"], self.original_history)
        self.assertEqual(state["financial_unknown"], self.original_finance)
        self.assertIn(self.case.old_job, state["supply"]["jobs"])
        self.assertEqual(self.S.file_hash(self.folder / "RUN.json"), self.F.LEGACY_71_HEADER_SHA256)

    def test_old_viable_selector_remains_original_with_new_helper_installed(self):
        with patch.object(self.CL, "_downstream", side_effect=AssertionError("EARLY_TAKEOVER")):
            specs, _, sources = self.options()
        self.assertEqual(len(specs), 15)
        self.assertNotIn("l0_downstream_policy_manifest", sources)
        self.assertFalse((self.root / "freeze/l0/selectors/v2").exists())
        self.assert_old_preserved()

    def test_missing_helper_preserves_old_explicit_wait(self):
        self.seed_mean_reversion_seen()
        (self.root / "producer/l0_downstream_selector_v2.py").unlink()
        specs, _, _ = self.options()
        self.assertEqual(specs, [])
        self.assertEqual(self.state()["l0_refinement"]["reason"], "INSUFFICIENT_UNTRIED_BTC_L0_SIGNALS")
        self.assert_old_preserved()

    def test_wrong_helper_pin_or_origin_refuses_without_hot_swap(self):
        self.seed_mean_reversion_seen(); path = self.root / "producer/l0_downstream_selector_v2.py"
        raw = path.read_bytes(); path.write_bytes(raw + b"\n")
        with self.assertRaisesRegex(ValueError, "source_pin"):
            self.options()
        path.write_bytes(raw)
        with patch.dict(sys.modules, {"l0_downstream_selector_v2": types.SimpleNamespace(__file__="/untrusted/selector.py")}):
            with self.assertRaisesRegex(ValueError, "installed_origin"):
                self.options()
        self.assert_old_preserved()

    def test_sys_path_shadow_is_never_executed_and_fixed_module_is_reused(self):
        shadow = self.root / "shadow"; shadow.mkdir()
        marker = shadow / "executed"
        (shadow / "l0_downstream_selector_v2.py").write_text(
            "from pathlib import Path\nPath(" + repr(str(marker)) + ").write_text('EXECUTED')\n")
        installed = self.root / "producer/l0_downstream_selector_v2.py"
        with patch.object(sys, "path", [str(shadow)] + sys.path):
            module = self.CL._downstream_module(self.root)
            self.assertIs(self.CL._downstream_module(self.root), module)
        self.assertEqual(Path(module.__file__).resolve(), installed.resolve())
        self.assertEqual(Path(module.__spec__.origin).resolve(), installed.resolve())
        self.assertFalse(marker.exists())
        self.assertIs(sys.modules["l0_downstream_selector_v2"], module)

    def test_cached_shadow_cannot_spoof_only_the_installed_file(self):
        installed = self.root / "producer/l0_downstream_selector_v2.py"
        shadow = self.root / "shadow.py"
        cached = types.ModuleType("l0_downstream_selector_v2")
        cached.__file__ = str(installed)
        cached.__spec__ = importlib.util.spec_from_file_location(cached.__name__, shadow)
        with patch.dict(sys.modules, {cached.__name__: cached}):
            with self.assertRaisesRegex(ValueError, "installed_origin"):
                self.CL._downstream_module(self.root)
            self.assertIs(sys.modules[cached.__name__], cached)

    def test_complete_old_chain_full_sharded_seen_new_policy_and_fifteen_no_rescan(self):
        self.seed_mean_reversion_seen(archive=True)
        physical = self.S._job_store().decoded((self.root / "state/continuation.json").read_bytes())
        self.assertGreater(physical["supply"]["closed_jobs_v1"]["archived_count"], 0)
        before = {p.name: self.S.file_hash(p) for p in self.folder.iterdir()}
        specs, _, sources = self.options()
        self.assertEqual(len(specs), 15)
        self.assertTrue(all(s["family"] != "mean_reversion" for s in specs))
        state = self.state(); pointer = state["l0_refinement"]
        self.assertLessEqual(len(self.S.canonical(pointer)), 2048)
        self.assertLessEqual((self.root / "state/continuation.json").stat().st_size, 524288)
        packet = self.F._json(self.root / "freeze/l0/plans" / (pointer["active_proposal"] + ".json"))
        self.assertEqual(packet["proposal"]["kind"], "L0_DOWNSTREAM_SELECTOR_V2_PROPOSAL")
        self.assertEqual(packet["proposal"]["exploration_count"], 3)
        policy_path = self.root / "freeze/l0/selectors/v2" / (packet["proposal"]["policy_sha256"] + ".json")
        self.assertEqual(sources["l0_downstream_policy_manifest"], self.S.file_hash(policy_path))
        self.assertEqual({p.name: self.S.file_hash(p) for p in self.folder.iterdir()}, before)
        self.assert_old_preserved()

    def test_original_atomic_reservations_and_active_policy_provenance_reused(self):
        self.seed_mean_reversion_seen(archive=True)
        first = self.reserve(); self.assertEqual(len(first), 2)
        self.assertTrue(all(j["status"] == "RESERVED" and j["stage"] == "IS" for j in first))
        plan = first[0]["continuing_plan_id"]
        self.assertEqual(self.reserve(), [])  # Original pending queue owns these jobs.
        for job in first: self.S.update_job(self.root, job["candidate_hash"], status="FAILED")
        second = self.reserve(); self.assertEqual(len(second), 2)
        self.assertTrue(all(j["continuing_plan_id"] == plan for j in second))
        self.assertFalse({j["candidate_hash"] for j in first} & {j["candidate_hash"] for j in second})
        batch = self.F._json(self.root / "freeze" / (second[0]["batch_id"].replace("B", "batch", 1) + ".json"))
        self.assertIn("l0_downstream_policy_manifest", batch["baseline_sources"])
        self.assert_old_preserved()

    def test_crash_after_original_pending_intent_recovers_once_not_new_plan(self):
        self.seed_mean_reversion_seen(archive=True); original = self.S.save_state; fired = []
        def after_write(root, state):
            result = original(root, state)
            if state.get("supply", {}).get("pending_batch") and not fired:
                fired.append(True); raise RuntimeError("SYNTHETIC_CRASH_AFTER_ORIGINAL_INTENT")
            return result
        before = len(self.state()["supply"]["jobs"])
        with patch.object(self.S, "save_state", after_write):
            with self.assertRaisesRegex(RuntimeError, "CRASH_AFTER_ORIGINAL_INTENT"):
                self.reserve()
        raw = self.state(); plan = raw["l0_refinement"]["active_proposal"]
        self.assertTrue(raw["supply"]["pending_batch"])
        jobs = self.S.jobs(self.root)
        self.assertEqual(len(jobs), before + 2)
        self.assertEqual(len(self.S.jobs(self.root)), before + 2)
        self.assertEqual(self.state()["l0_refinement"]["active_proposal"], plan)
        self.assert_old_preserved()

    def test_active_policy_tampering_refuses_remaining_specs(self):
        self.seed_mean_reversion_seen(); self.options()
        pointer = self.state()["l0_refinement"]
        proposal = self.F._json(self.root / "freeze/l0/plans" / (pointer["active_proposal"] + ".json"))
        path = self.root / "freeze/l0/selectors/v2" / (proposal["proposal"]["policy_sha256"] + ".json")
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "active_downstream_policy_identity"):
            self.options()
        self.assert_old_preserved()

    def test_unknown_old_execution_stays_wait_without_recompute(self):
        self.seed_mean_reversion_seen(); path = self.folder / "l0.execution.json"
        receipt = self.F._json(path); receipt["status"] = "RUNNING"
        path.write_bytes(self.L._raw(receipt) + b"\n")
        with self.S.lock(self.root / "state/.core-write.lock"):
            state = self.state(); state["l0_refinement"]["execution_sha256"] = self.S.file_hash(path)
            self.S.save_state(self.root, state)
        self.assertEqual(self.reserve(), [])
        self.assertIn("exit_not_confirmed", self.state()["continuing_wait"]["reason"])
        self.assertFalse((self.root / "freeze/l0/selectors/v2").exists())
        self.assert_old_preserved()


if __name__ == "__main__":
    unittest.main(verbosity=2)
