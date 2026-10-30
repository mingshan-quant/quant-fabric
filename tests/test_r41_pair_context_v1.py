"""Pure candidate tests with original H/S and synthetic closed candles.

No actual Freqtrade, producer admission, resources, quotes or field adoption.
QF_PAIR_REFERENCE_REPO may name a read-only Main checkout for dependencies.
"""
from copy import deepcopy
from datetime import timedelta
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REF = Path(os.environ.get("QF_PAIR_REFERENCE_REPO", ROOT))
# Current S/H lazily import their reviewed AST semantic dependency. Keep that
# dependency in this same explicit read-only reference closure.
sys.path.insert(0,str((REF/("core" if (REF/"core").is_dir()else"producer/windows_runtime"))/'producer'))


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value)
    return value


P = module("pair_context_candidate", (ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer/pair_context_v1.py')
S = module("pair_context_original_supply", (REF / ("core" if (REF / "core").is_dir() else "producer/windows_runtime")) / 'producer/supply_core.py')
H = module("pair_context_original_history", (REF / ("core" if (REF / "core").is_dir() else "producer/windows_runtime")) / 'producer/historical_research_v1.py')


class PairContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start, end = H._interval(H.IS_RANGE)
        cls.left, cls.right = int((start-timedelta(hours=240)).timestamp()*1000), int(end.timestamp()*1000)
        cls.root = r"D:\qf_thin"
        cls.config = {"datadir": r"D:\quant-fabric\userdata\data", "timeframe": "1h",
            "trading_mode": "futures", "margin_mode": "isolated", "fee": 0.0005,
            "exchange": {"name": "binance", "pair_whitelist": [H.PAIRS[0]], "key": "", "secret": ""},
            "stake_currency": "USDT", "stake_amount": 20, "max_open_trades": 1}
        cls.rules = {"ranges": {"in_sample": H.IS_RANGE, "out_of_sample_reserved": H.OLD_OOS},
            "engine": {"version_expected": "2026.9"}, "costs": {"fee_declared": 0.0005,
            "funding_rate": "frozen existing data; application UNKNOWN"},
            "keep_rules": {"min_trades": 20}, "params": {"old_oos": "unchanged"}}
        cls.config_raw = S.canonical(cls.config) + b"\n"
        cls.rules_raw = b" \n" + json.dumps(cls.rules, indent=2).encode() + b"\n"
        cls.lineage = {"parent_plan_id": "a"*64, "parent_scope_sha256": "b"*64,
            "l0_run_id": "c"*64, "selector_version": "R41-pair-proposal-CANDIDATE-v1", "selector_sha256": "d"*64}
        cls.source = S.render(H.frozen_row("trend"), "FrozenPairProbe").encode()
        cls.payloads, cls.bindings = {}, {}
        for pair in H.PAIRS:
            files, binding = {}, {"pair": pair, "timeframe": "1h", "interval": H.IS_RANGE, "preheat_hours": 240}
            for kind in P.KINDS:
                step = 8*3600000 if kind == "funding_rate" else 3600000
                rows = [[t, 0.0001] if kind == "funding_rate" else [t, 1, 2, 1, 2, 3]
                        for t in range(cls.left, cls.right, step)]
                raw = S.canonical(rows) + b"\n"
                name = pair.replace("/", "_").replace(":", "_") + "-1h-" + kind + ".json"
                files[name] = raw
                binding[kind] = {"interval_sha256": S.digest(raw), "rows": len(rows),
                    "complete": True, "closed": True, "fabricated": False,
                    "timestamp_policy": "EXACT_UTC_GRID", "raw_timestamps_modified": False}
            cls.payloads[pair], cls.bindings[pair] = files, binding

    def prepare(self, pair=None, **overrides):
        pair = pair or H.PAIRS[1]
        args = dict(root=self.root, pair=pair, config_raw=self.config_raw, rules_raw=self.rules_raw,
            selected_data=self.payloads.get(pair, {}), data_binding=self.bindings.get(pair, {}), lineage=self.lineage, history=H)
        args.update(overrides)
        return P.prepare_context(**args)

    def resolve(self, plan=None, **overrides):
        plan = plan or self.prepare()
        args = dict(root=self.root, manifest_raw=plan["manifest_raw"], files=plan["files"],
                    job=dict(plan["job_context"], stage="IS", timerange=H.IS_RANGE), history=H)
        args.update(overrides)
        return P.resolve_context(**args)

    def spec(self, pair=None, source=None):
        source = self.source if source is None else source
        return {"pair": pair or H.PAIRS[1], "stage": "IS", "timerange": H.IS_RANGE, "family": "trend",
            "source_sha256": S.digest(source), "mechanism_semantic_sha256": H.mechanism_semantic_hash(source.decode())}

    def test_three_contexts_exact_pair_names_and_no_global_mutation(self):
        before = deepcopy((self.config, self.rules, self.payloads, self.bindings, self.lineage))
        ids = []
        for pair in H.PAIRS:
            plan = self.prepare(pair); context = self.resolve(plan)
            ids.append(context["pair_context_id"])
            cfg = context["config"]
            self.assertEqual(cfg["exchange"]["pair_whitelist"], [pair])
            restored = deepcopy(cfg); restored["datadir"] = self.config["datadir"]
            restored["exchange"]["pair_whitelist"] = [H.PAIRS[0]]
            self.assertEqual(restored, self.config)
            self.assertEqual(plan["files"]["rules.json"], self.rules_raw)
            self.assertEqual(context["rules"], self.rules)
            self.assertEqual(set(context["data_sha256"]), set(self.payloads[pair]))
            for name, raw in self.payloads[pair].items():
                self.assertIs(plan["files"]["futures/"+name], raw)
            self.assertNotIn("historical_version", context)
            self.assertIsNone(context["input_version"])
            self.assertEqual(plan["manifest"]["old_history_7200"], "UNCHANGED_NOT_REUSED")
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(before, (self.config, self.rules, self.payloads, self.bindings, self.lineage))

    def test_original_selected_data_outputs_are_accepted_without_budget_activation(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(sys.modules, {"supply_core": S, "historical_research_v1": H}):
            R = module("pair_original_history_runtime", (REF / ("core" if (REF / "core").is_dir() else "producer/windows_runtime")) / 'producer/history_runtime.py')
            root = Path(temp); base = root / "futures"; base.mkdir()
            pair = H.PAIRS[1]; expected = {}
            for name, raw in self.payloads[pair].items():
                (base/name).write_bytes(raw)
                expected[name] = {"sha256": S.digest(raw), "bytes": len(raw)}
            raw, binding = R.selected_data(root, pair, expected, {"datadir": str(root)})
            plan = self.prepare(pair, selected_data=raw, data_binding=binding)
            self.assertEqual(self.resolve(plan)["pair"], pair)
            self.assertFalse((root/"state").exists())
            self.assertEqual(set(root.iterdir()), {base})

    def test_recovery_same_inputs_are_byte_identical_not_new_context(self):
        a = self.prepare(); b = self.prepare()
        self.assertEqual(a, b)
        self.assertEqual(S.digest(a["manifest_raw"]), a["job_context"]["pair_context_manifest_sha256"])
        self.assertEqual(S.digest(a["manifest"]["identity"]), a["job_context"]["pair_context_id"])
        self.assertLessEqual(len(a["manifest_raw"]), 50_000)

    def test_pair_semantics_do_not_rewrite_strategy_and_alias_cannot_make_new_mechanism(self):
        found = []
        for pair in H.PAIRS:
            c = self.resolve(self.prepare(pair))
            result = P.candidate_binding(self.spec(pair), c, self.source, supply=S, history=H)
            self.assertEqual(result["job_fields"]["strategy_sha256"], S.digest(self.source))
            self.assertEqual(result["candidate_identity_key"], H.candidate_identity_key(pair, self.spec(pair)["mechanism_semantic_sha256"]))
            self.assertNotIn("historical_version", result["job_fields"])
            self.assertNotIn("history_stage_charges", result["job_fields"])
            self.assertEqual(result["binding"]["pair"], pair)
            found.append(result)
        self.assertEqual(len({r["candidate_hash"] for r in found}), 3)
        self.assertEqual(len({r["candidate_identity_key"] for r in found}), 3)
        alias = S.render(H.frozen_row("trend"), "OtherFrozenAlias").encode()
        a = P.candidate_binding(self.spec(), self.resolve(), self.source, supply=S, history=H)
        b = P.candidate_binding(self.spec(source=alias), self.resolve(), alias, supply=S, history=H)
        self.assertEqual(a["candidate_identity_key"], b["candidate_identity_key"])
        self.assertEqual(a["candidate_hash"], b["candidate_hash"])

    def test_new_lineage_or_root_does_not_manufacture_untried_same_pair_candidate(self):
        c = self.resolve(); a = P.candidate_binding(self.spec(), c, self.source, supply=S, history=H)
        line = dict(self.lineage, parent_plan_id="e"*64)
        plan = self.prepare(lineage=line)
        b = P.candidate_binding(self.spec(), self.resolve(plan), self.source, supply=S, history=H)
        self.assertNotEqual(a["candidate_hash"], b["candidate_hash"])
        self.assertEqual(a["candidate_identity_key"], b["candidate_identity_key"])

    def test_existing_default_resolver_keeps_btc_and_unpublished_new_ref_rejects(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(sys.modules,
                {"supply_core": S, "historical_research_v1": H, "pair_context_v1": P}):
            I = module("pair_original_input_versions", (REF / ("core" if (REF / "core").is_dir() else "producer/windows_runtime")) / 'producer/input_versions.py')
            root = Path(temp); (root/"config").mkdir(); (root/"freeze").mkdir(); (root/"old/futures").mkdir(parents=True)
            cfg = deepcopy(self.config); cfg["datadir"] = str(root/"old")
            S.atomic(root/"config/qfthin_bt.json", cfg); S.atomic(root/"freeze/rules.json", self.rules)
            for name in S.DATA_NAMES:
                (root/"old/futures"/name).write_bytes(b"[1]\n")
            before = (root/"config/qfthin_bt.json").read_bytes()
            a = I.resolve(root)
            plan = P.prepare_context(root=str(root), pair=H.PAIRS[1], config_raw=self.config_raw, rules_raw=self.rules_raw,
                selected_data=self.payloads[H.PAIRS[1]], data_binding=self.bindings[H.PAIRS[1]], lineage=self.lineage, history=H)
            self.assertEqual(a, I.resolve(root)); self.assertEqual(a["config"]["exchange"]["pair_whitelist"], [H.PAIRS[0]])
            self.assertEqual((root/"config/qfthin_bt.json").read_bytes(), before)
            self.assertFalse((root/"data/pair_contexts").exists())
            # Preparing pure bytes never installs them; the new runtime reader
            # must refuse that absent ref rather than silently fall back to BTC.
            with self.assertRaises((ValueError,OSError)):
                I.resolve(root, dict(plan["job_context"], stage="IS", timerange=H.IS_RANGE))

    def test_legacy_selector_or_budget_fields_must_not_be_relabelled(self):
        for field, value in (("selector_version", P.LEGACY_SELECTOR), ("old_history_7200", 7200),
                             ("selector_sha256", "wrong")):
            line = dict(self.lineage); line[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "separate_frozen_selector"):
                self.prepare(lineage=line)

    def test_missing_market_mark_funding_or_bad_coverage_blocks_only_candidate(self):
        for kind in P.KINDS:
            data = deepcopy(self.payloads[H.PAIRS[1]])
            data.pop(P._names(H.PAIRS[1], H)[kind])
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "three_selected_files"):
                self.prepare(selected_data=data)
            binding = deepcopy(self.bindings[H.PAIRS[1]]); binding[kind]["complete"] = False
            with self.subTest(coverage=kind), self.assertRaisesRegex(ValueError, "data_coverage"):
                self.prepare(data_binding=binding)

    def test_btc_files_cannot_be_used_as_eth_input_or_declared_pair(self):
        with self.assertRaisesRegex(ValueError, "data_identity"):
            self.prepare(data_binding=self.bindings[H.PAIRS[0]])
        with self.assertRaisesRegex(ValueError, "three_selected_files"):
            self.prepare(selected_data=self.payloads[H.PAIRS[0]])
        with self.assertRaisesRegex(ValueError, "pair_context_pair"):
            self.prepare(pair="SOL/USDT:USDT", selected_data={}, data_binding={})

    def test_changed_selected_data_and_wrong_rows_do_not_pass_hash_only(self):
        files = dict(self.payloads[H.PAIRS[1]]); name = next(iter(files)); files[name] += b" "
        with self.assertRaisesRegex(ValueError, "selected_data_changed"):
            self.prepare(selected_data=files)
        binding = deepcopy(self.bindings[H.PAIRS[1]]); binding["futures"]["rows"] += 1
        with self.assertRaisesRegex(ValueError, "selected_data_rows"):
            self.prepare(data_binding=binding)

    def test_no_oos_or_engine_market_rule_changes(self):
        cases = [("ranges", "in_sample", H.OLD_OOS), ("ranges", "out_of_sample_reserved", H.IS_RANGE),
                 ("engine", "version_expected", "2026.8")]
        for group, field, value in cases:
            rules = deepcopy(self.rules); rules[group][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "original_basis"):
                self.prepare(rules_raw=S.canonical(rules))
        for field, value in (("timeframe", "5m"), ("trading_mode", "spot"), ("margin_mode", "cross")):
            cfg = deepcopy(self.config); cfg[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "original_basis"):
                self.prepare(config_raw=S.canonical(cfg))

    def test_duplicate_json_keys_nonfinite_and_secret_config_rejected(self):
        for raw in (b'{"timeframe":"1h","timeframe":"5m"}', b'{"fee":NaN}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.prepare(config_raw=raw)
        cfg = deepcopy(self.config); cfg["exchange"]["key"] = "SYNTHETIC-NOT-A-SECRET"
        with self.assertRaisesRegex(ValueError, "no_exchange_secret"):
            self.prepare(config_raw=S.canonical(cfg))
        for value in (None, [], "wrong"):
            cfg = dict(self.config, exchange=value)
            with self.subTest(exchange=value), self.assertRaisesRegex(ValueError, "original_basis"):
                self.prepare(config_raw=S.canonical(cfg))

    def test_context_root_is_fixed_absolute_and_data_path_generated(self):
        for root in ("relative", r"D:\qf_thin\..\other", r"\\host\share", "D:\\qf_thin\n"):
            with self.subTest(root=root), self.assertRaisesRegex(ValueError, "context_root"):
                self.prepare(root=root)
        with self.assertRaisesRegex(ValueError, "job_scope"):
            self.resolve(root=r"D:\other")

    def test_manifest_raw_pin_and_identity_both_required(self):
        plan = self.prepare(); mutated = deepcopy(plan["manifest"]); mutated["identity"]["pair"] = H.PAIRS[2]
        raw = S.canonical(mutated) + b"\n"
        with self.assertRaisesRegex(ValueError, "manifest_binding"):
            self.resolve(plan, manifest_raw=raw)
        job = dict(plan["job_context"], stage="IS", timerange=H.IS_RANGE, pair_context_manifest_sha256=S.digest(raw))
        with self.assertRaisesRegex(ValueError, "manifest_binding"):
            self.resolve(plan, manifest_raw=raw, job=job)

    def test_explicit_job_pair_context_stage_and_range_cannot_fallback_btc(self):
        plan = self.prepare(); job = dict(plan["job_context"], stage="IS", timerange=H.IS_RANGE)
        for field, value in (("pair", H.PAIRS[0]), ("stage", "OOS"), ("timerange", H.OLD_OOS),
                             ("pair_context_id", "f"*64), ("pair_context_manifest_sha256", "0"*64)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.resolve(plan, job=dict(job, **{field:value}))
        for field in ("historical_version", "input_version"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "no_version_alias"):
                self.resolve(plan, job=dict(job, **{field:"a"*64}))

    def test_changed_frozen_config_rules_and_data_reject_even_small_differences(self):
        plan = self.prepare()
        for key in plan["files"]:
            files = dict(plan["files"]); files[key] += b" "
            with self.subTest(file=key), self.assertRaises(ValueError):
                self.resolve(plan, files=files)
        files = dict(plan["files"]); files["../escape"] = b"x"
        with self.assertRaisesRegex(ValueError, "file_set"):
            self.resolve(plan, files=files)

    def test_candidate_source_identity_pair_scope_and_unchanged_parameters(self):
        context = self.resolve(); spec = self.spec(); raw = self.source
        for field, value in (("pair", H.PAIRS[2]), ("stage", "OOS"), ("timerange", H.OLD_OOS),
                             ("source_sha256", "0"*64), ("mechanism_semantic_sha256", "0"*64),
                             ("historical_version", "a"*64)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                P.candidate_binding(dict(spec, **{field:value}), context, raw, supply=S, history=H)
        self.assertEqual(raw, self.source); self.assertEqual(spec, self.spec())

    def test_no_new_method_claims_quote_cost_application_or_admission(self):
        plan = self.prepare(); context = self.resolve(plan)
        result = P.candidate_binding(self.spec(), context, self.source, supply=S, history=H)
        self.assertEqual(plan["manifest"]["admission"], "ORIGINAL_LOOP_ATOMIC_INTENT_REQUIRED")
        for doc in (plan["manifest"], result["binding"], result["job_fields"]):
            for key in ("authorized", "LIVE", "cost_application", "quote", "history_stage_reservation", "budget"):
                self.assertNotIn(key, doc)
        self.assertEqual(result["binding"]["costs"], self.rules["costs"])


if __name__ == "__main__":
    unittest.main()
