"""Synthetic old10k signal-count fixture; never actual D research or economics.

Uses real frozen S.render/H native semantics. The full-file wrapper also reads
the exact fixed71-shaped RUN/SUMMARY/315-block fixture and confirmed-exit proof.
No NumPy scan, Freqtrade subprocess, real market data, dispatch or deployment.
"""
from copy import deepcopy
import importlib
import shutil
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"),
               str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'), str(ROOT / "producer")]
import l0_downstream_selector_v2 as V
import l0_vectorized_v1 as L
import l0_refinement_v1 as R
import l0_run_files_v1 as F
import supply_core as S
import historical_research_v1 as H
import continuing_plan as C
import test_r41_l0_legacy_science as fixture
import r53_fixed_science_fixture as fixed_science
CURRENT_MODULES=dict(V=V,L=L,R=R,F=F,S=S,H=H,C=C)
_fixed=fixed_science.modules()
V,L,R,F,S,H,C=(_fixed[n]for n in ('l0_downstream_selector_v2','l0_vectorized_v1',
    'l0_refinement_v1','l0_run_files_v1','supply_core','historical_research_v1','continuing_plan'))


class Downstream(unittest.TestCase):
    """Original assertions against the explicit fixed-R51 scientific contract."""
    def setUp(self):
        scope=fixed_science.scientific_import_scope();scope.__enter__()
        self.addCleanup(scope.__exit__,None,None,None)
    @classmethod
    def setUpClass(cls):
        fixture.Legacy.setUpClass()
        cls.addClassCleanup(fixture.Legacy.tearDownClass)
        cls.old = deepcopy(fixture.Legacy.header["selector"])
        cls.policy = V.freeze_policy(cls.old)
        cls.rows = [{**r, "entry_signal_bars": 3, "exit_signal_bars": 2,
                     "fixture": "SYNTHETIC_COUNTS_NOT_D_OR_RESEARCH"}
                    for r in L.candidates(fixture.Legacy.header["plan"])]
        cache = {}
        cls.native = {r["candidate_id"]: R.native_identity(r, supply=S, history=H, cache=cache)
                      for r in cls.rows}
        cls.keys = {family: {cls.native[r["candidate_id"]]["native_mechanism_pair_key"]
                            for r in cls.rows if r["pair"] == R.EXECUTABLE_PAIR and r["family"] == family}
                    for family in L.FAMILIES}
        cls.basis = {"pair": R.EXECUTABLE_PAIR, "timeframe": "1h", "timerange": H.IS_RANGE,
                     "engine_version": "2026.9", "data_sha256": {"SYNTHETIC": "a" * 64},
                     "config_sha256": "b" * 64, "evaluation_sha256": "c" * 64, "costs_sha256": "d" * 64}
        cls.binding = {"run_id": F.LEGACY_71_RUN, "run_sha256": F.LEGACY_71_HEADER_SHA256,
                       "summary_sha256": "a" * 64, "execution_sha256": "b" * 64,
                       **{k: F.LEGACY_71_IDENTITY[k] for k in
                          ("plan_sha256", "inputs_sha256", "selector_sha256")}}

    def select(self, *, rows=None, seen=None, parent="6" * 64, policy=None, basis=None, binding=None):
        if seen is None: seen = self.keys["mean_reversion"]
        # Cache contains hashes derived above with the original real S/H code.
        with patch.object(R, "native_identity", side_effect=lambda r, **kw: deepcopy(self.native[r["candidate_id"]])):
            return V._select(self.rows if rows is None else rows, self.policy if policy is None else policy,
                self.old, seen_native_pair_keys=seen, supply=S, history=H, actual_parent_plan_id=parent,
                basis=self.basis if basis is None else basis, source_binding=self.binding if binding is None else binding)

    def test_policy_is_new_fixed_selection_hypothesis_not_new_authority_or_science(self):
        old = deepcopy(self.old)
        self.assertEqual(V.freeze_policy(old), self.policy)
        p = self.policy["policy"]
        self.assertEqual(p["previous_selector_sha256"], self.old["policy_sha256"])
        self.assertEqual(p["parent_scope_sha256"], self.old["policy"]["parent_scope_sha256"])
        self.assertEqual(p["batch_sizes"], [15, 10, 5])
        self.assertNotIn("expires_at", p)
        self.assertEqual(p["selector_source_sha256"], L._hash(Path(V.__file__).read_bytes()))
        self.assertEqual(old, self.old)
        changed = deepcopy(self.policy); changed["policy"]["safe_concurrency"] = 2
        with self.assertRaisesRegex(ValueError, "policy_changed"):
            self.select(policy=changed)
        with self.assertRaisesRegex(ValueError, "selector_scope_changed"):
            V.freeze_policy(R.freeze_selector("f" * 64))

    def test_package_and_flat_import_freeze_the_same_source_policy(self):
        package = importlib.import_module("producer.l0_downstream_selector_v2")
        self.assertEqual(package.freeze_policy(self.old), self.policy)

    def test_viable_old_five_per_family_refuses_early_takeover(self):
        with self.assertRaisesRegex(ValueError, "original_selector_not_exhausted"):
            self.select(seen=set())

    def test_two_families_rotate_ten_five_by_parent_and_exact_twenty_percent(self):
        a = self.select(parent="6" * 64)["proposal"]
        b = self.select(parent="7" * 64)["proposal"]
        self.assertEqual(a["family_allocation"], {"trend": 10, "mean_reversion": 0, "breakout": 5})
        self.assertEqual(b["family_allocation"], {"trend": 5, "mean_reversion": 0, "breakout": 10})
        for body in (a, b):
            self.assertEqual(body["candidate_count"], 15)
            self.assertEqual(sum(r["selection"] == "EXPLORE" for r in body["candidates"]), 3)
            self.assertEqual(body["exploration_fraction"], "20%")
            self.assertEqual(len({r["native_mechanism_pair_key"] for r in body["candidates"]}), 15)
            self.assertTrue(all(r["pair"] == R.EXECUTABLE_PAIR for r in body["candidates"]))
            self.assertFalse(body["economic_or_bandit_winner"])

    def test_rotation_modulus_is_available_families_not_three_historical_names(self):
        bonus = {"trend": 0, "breakout": 0}
        for n in range(6):
            body = self.select(parent=format(n, "064x"))["proposal"]
            family = "trend" if n % 2 == 0 else "breakout"
            self.assertEqual(body["family_allocation"][family], 10)
            bonus[family] += 1
        self.assertEqual(bonus, {"trend": 3, "breakout": 3})

    def test_single_remaining_family_can_only_use_unseen_original_native_scope(self):
        seen = self.keys["mean_reversion"] | self.keys["breakout"]
        body = self.select(seen=seen)["proposal"]
        self.assertEqual(body["family_allocation"]["trend"], 15)
        self.assertEqual(body["exploration_count"], 3)
        self.assertTrue(all(r["native_mechanism_pair_key"] not in seen for r in body["candidates"]))
        self.assertTrue(all(r["research_purpose"] == "DEVELOPMENT_ONLY" for r in body["candidates"]))

    def test_small_native_pools_quantize_ten_five_then_honest_wait(self):
        others = self.keys["mean_reversion"] | self.keys["breakout"]
        trend = sorted(self.keys["trend"])
        for remain, expected in ((14, 10), (9, 5), (4, 0), (0, 0)):
            with self.subTest(remain=remain):
                seen = others | set(trend[remain:])
                result = self.select(seen=seen)
                if expected:
                    self.assertEqual(result["proposal"]["candidate_count"], expected)
                    self.assertEqual(result["proposal"]["exploration_count"], expected // 5)
                else:
                    self.assertEqual(result["state"], "WAIT_NO_COMPLETE_FIVE_ITEM_NATIVE_BLOCK")
                    self.assertEqual(result["candidates"], [])

    def test_seen_all_is_wait_and_replay_is_stable_without_new_aliases(self):
        a = self.select()
        self.assertEqual(a, self.select(seen=list(reversed(sorted(self.keys["mean_reversion"])))))
        seen = set().union(*self.keys.values())
        self.assertEqual(self.select(seen=seen)["candidates"], [])
        self.assertLessEqual(len(L._raw(a["proposal"])), 50_000)

    def test_second_plan_filters_every_first_plan_semantic_and_keeps_lineage(self):
        first = self.select()
        keys = {r["native_mechanism_pair_key"] for r in first["proposal"]["candidates"]}
        second = self.select(seen=self.keys["mean_reversion"] | keys, parent=first["proposal_sha256"])
        self.assertFalse(keys & {r["native_mechanism_pair_key"] for r in second["proposal"]["candidates"]})
        self.assertEqual(second["proposal"]["parent_plan_id"], first["proposal_sha256"])
        self.assertEqual(second["proposal"]["source_binding"], first["proposal"]["source_binding"])

    def test_zero_signal_wrong_basis_and_wrong_source_are_not_new_candidates(self):
        rows = [{**r, "entry_signal_bars": 0} for r in self.rows]
        self.assertEqual(self.select(rows=rows)["candidates"], [])
        for changes in ({"pair": L.PAIRS[1]}, {"timerange": H.OLD_OOS}, {"engine_version": "2026.8"}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "frozen_basis"):
                self.select(basis=dict(self.basis, **changes))
        with self.assertRaisesRegex(ValueError, "source_binding"):
            self.select(binding=dict(self.binding, selector_sha256="f" * 64))

    def test_truncated_duplicate_or_late_failed_input_cannot_emit_partial_plan(self):
        with self.assertRaisesRegex(ValueError, "complete_result_count"):
            self.select(rows=self.rows[:-1])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.select(rows=self.rows[:-1] + [self.rows[0]])
        def broken():
            yield from self.rows[:-1]
            raise OSError("SYNTHETIC_MISSING_LAST_BLOCK")
        with self.assertRaisesRegex(OSError, "MISSING_LAST_BLOCK"):
            self.select(rows=broken())

    def fixture_case(self):
        case = fixture.Legacy("test_storage_source_changed_old_completed_10000_is_read_only_reused")
        case.setUp(); self.addCleanup(case.doCleanups)
        return case

    def full_state(self, case):
        (case.root / "strategies").mkdir()
        jobs = []
        for r in self.rows:
            if r["pair"] != R.EXECUTABLE_PAIR or r["family"] != "mean_reversion": continue
            n = self.native[r["candidate_id"]]; key = n["native_mechanism_pair_key"]
            param = "MRR41L0" + key[:16]
            raw = S.render(n["frozen_row"], param).encode()
            S.exclusive(case.root / ("strategies/qfthin_" + param.lower() + ".py"), raw)
            jobs.append({"item": str(len(jobs) + 1), "param_id": param,
                         "candidate_hash": L._hash(["SYNTHETIC_PRIOR", key]), "strategy_sha256": S.digest(raw),
                         "status": "FAILED", "mechanism_semantic_sha256": n["native_mechanism_semantic_sha256"]})
        parent = "6" * 64
        state = {"continuing_research": {"plan_id": parent, "state": "EXHAUSTED"},
                 "supply": {"jobs": jobs}, "historical_research": {"used_cpu_seconds": 7200},
                 "financial_unknown": {"unsettled": "UNKNOWN"},
                 "l0_refinement": dict(case.proof, state="WAIT_L0_SCOPE_EXHAUSTED")}
        return state, parent

    def full_propose(self, case, state, parent, seen=None):
        if seen is None: seen = C._seen(case.root, state["supply"]["jobs"])
        with patch.object(S, "process_alive", return_value=False):
            return V.propose(case.root, state, self.policy, seen_native_pair_keys=seen,
                             supply=S, history=H, actual_parent_plan_id=parent, basis=self.basis)

    def test_full_original315_chain_is_readonly_input_no_scan_no_state_or_7200_change(self):
        case = self.fixture_case(); state, parent = self.full_state(case)
        original = deepcopy(state)
        before = {p.name: L._hash(p.read_bytes()) for p in case.folder.iterdir()}
        with patch.object(F, "run_files", side_effect=AssertionError("NO_RESCAN")), \
             patch.object(L, "scan_blocks", side_effect=AssertionError("NO_NUMPY_SCAN")), \
             patch.object(L, "_block", side_effect=AssertionError("NO_RECALC")):
            result = self.full_propose(case, state, parent)
        self.assertEqual(result["proposal"]["candidate_count"], 15)
        self.assertEqual(result["proposal"]["source_binding"]["summary_sha256"], case.proof["summary_sha256"])
        self.assertEqual(state, original)
        self.assertEqual({p.name: L._hash(p.read_bytes()) for p in case.folder.iterdir()}, before)
        self.assertFalse((case.root / "freeze/l0/plans").exists())

    def test_full_wrapper_rejects_missing_seen_inflight_and_parent_not_closed(self):
        case = self.fixture_case(); state, parent = self.full_state(case)
        with self.assertRaisesRegex(ValueError, "full_original_seen"):
            self.full_propose(case, state, parent, seen=set())
        state["supply"]["jobs"][0]["status"] = "RUNNING"
        with self.assertRaisesRegex(ValueError, "work_unresolved"):
            self.full_propose(case, state, parent)
        state["supply"]["jobs"][0]["status"] = "FAILED"
        state["l0_refinement"]["active_proposal"] = "8" * 64
        with self.assertRaisesRegex(ValueError, "last_closed_parent"):
            self.full_propose(case, state, parent)

    def test_missing_original_exit_hash_is_unknown_not_new_selection(self):
        case = self.fixture_case(); state, parent = self.full_state(case)
        del state["l0_refinement"]["execution_sha256"]
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, "completed_proof_required"):
            self.full_propose(case, state, parent)
        self.assertEqual(state, before)

    def test_full_wrapper_refuses_unknown_exit_and_missing_block_without_rescan(self):
        case = self.fixture_case(); state, parent = self.full_state(case)
        p = case.folder / "l0.execution.json"; original = p.read_bytes()
        bad = deepcopy(case.receipt); bad["status"] = "RUNNING"
        p.write_bytes(L._raw(bad) + b"\n")
        state["l0_refinement"]["execution_sha256"] = L._hash(p.read_bytes())
        with self.assertRaisesRegex(ValueError, "exit_not_confirmed"):
            self.full_propose(case, state, parent)
        p.write_bytes(original); state["l0_refinement"]["execution_sha256"] = L._hash(original)
        (case.folder / "block-00314.result.json").unlink()
        with patch.object(F, "run_files", side_effect=AssertionError("NO_RESCAN")):
            with self.assertRaisesRegex(ValueError, "complete_block_set"):
                self.full_propose(case, state, parent)


class CurrentDownstreamRefusal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.Legacy.setUpClass()
        cls.addClassCleanup(fixture.Legacy.tearDownClass)
    def test_current_source_refuses_old71_without_scan_or_state_rebind(self):
        case=fixture.Legacy("test_storage_source_changed_old_completed_10000_is_read_only_reused")
        case.use_fixed_scope=False
        case.setUp();self.addCleanup(case.doCleanups)
        current=CURRENT_MODULES
        for name in current['F'].PINS:
            shutil.copyfile(ROOT/'core/producer'/name,case.root/'producer'/name)
        state={'continuing_research':{'plan_id':'6'*64,'state':'EXHAUSTED'},'supply':{'jobs':[]},
            'l0_refinement':dict(case.proof,state='WAIT_L0_SCOPE_EXHAUSTED')}
        before=deepcopy(state)
        originals={p.name:p.read_bytes()for p in case.folder.iterdir()}
        policy=current['V'].freeze_policy(case.header['selector'])
        with patch.object(current['L'],'_block',side_effect=AssertionError('old science recalculated')):
            with self.assertRaisesRegex(ValueError,'l0_legacy_native_mapping_changed'):
                current['V'].propose(case.root,state,policy,actual_parent_plan_id='6'*64,
                    seen_native_pair_keys=set(),supply=current['S'],history=current['H'],basis={})
        self.assertEqual(state,before)
        self.assertEqual(originals,{p.name:p.read_bytes()for p in case.folder.iterdir()})


if __name__ == "__main__":
    unittest.main(verbosity=2)
