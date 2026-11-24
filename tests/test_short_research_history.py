"""Short fixed-development windows through the existing frozen-input consumer.

All prices and test runtime state are synthetic. No metals archive, execution,
ARM adoption, historical sufficiency or economic qualification is asserted.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools"), str(ROOT),
                str(ROOT / "core/producer"), str(ROOT / "producer")]
import build_research_queue as builder
import continuing_plan as C
import input_versions as I
import supply_core as S
import test_r55_native_resident as native


def profile():
    value = json.loads((ROOT / "producer/research_profiles" /
                        "mark_price_deviation_reversion.json").read_bytes())
    value.update(training_interval="20260118-20261124", minimum_training_days=300,
                 pairs=["XAU/USDT:USDT", "XAG/USDT:USDT"],
                 execution_pairs=["XAU/USDT:USDT", "XAG/USDT:USDT"])
    return value


class ShortResearchHistory(unittest.TestCase):
    def test_normal_queue_plan_freeze_and_read_bind_explicit_minimum(self):
        base = native.NativeFixture()
        base.setUp()
        self.addCleanup(base.doCleanups)
        base.publish()
        root = base.root
        value = C.research_configuration(profile())
        entry = dict(value=value, sha256=S.digest(S.canonical(value) + b"\n"))
        slot = root / C.NODE_RESEARCH_PATH
        slot.parent.mkdir(exist_ok=True)
        slot.write_bytes(S.canonical(dict(schema="fixed_development_queue_v1", profiles=[entry])) + b"\n")
        self.assertEqual(C.node_research(root), entry)
        plan = I.make_native_plan(root)
        self.assertTrue(plan["ready"])
        self.assertEqual(plan["identity"]["research_configuration"], entry)
        self.assertEqual(plan["download_timerange"], "20260108-20261124")
        self.assertEqual(C.frozen_research(root, plan), value)
        self.assertEqual(C.next_node_research(root, entry), None)
        folds = C.research_folds(C.frozen_research(root, plan))
        self.assertEqual(len(folds), 5)
        for fold in folds:
            a, b = fold["train_interval"].split("-")
            c, d = fold["validation_interval"].split("-")
            self.assertLess(a, b)
            self.assertEqual(b, c)
            self.assertLess(c, d)

        changed = dict(value, minimum_training_days=301)
        changed_entry = dict(value=changed, sha256=S.digest(S.canonical(changed) + b"\n"))
        self.assertNotEqual(changed_entry["sha256"], entry["sha256"])
        slot.write_bytes(S.canonical(dict(schema="fixed_development_queue_v1", profiles=[changed_entry])) + b"\n")
        changed_plan = I.make_native_plan(root)
        self.assertNotEqual(changed_plan["plan_id"], plan["plan_id"])
        self.assertEqual(C.frozen_research(root, plan), value)
        self.assertEqual(C.frozen_research(root, changed_plan), changed)

        # The actual input validator still requires the full declared warmup
        # and every closed hour. A listing announcement is never data coverage.
        left, right = [int(I.day(v).timestamp() * 1000)
                       for v in plan["download_timerange"].split("-")]
        name = "XAU_USDT_USDT-1h-futures.json"
        folder = root / "short-window-fixture"
        folder.mkdir()
        path = folder / name
        rows = [[stamp, 100., 101., 99., 100., 1.]
                for stamp in range(left, right, 3600000)]
        path.write_bytes(S.canonical(rows))
        self.assertEqual(I.validate_data(path, name, plan)["rows"], len(rows))
        for incomplete in (rows[240:], rows[:500] + rows[501:]):
            path.write_bytes(S.canonical(incomplete))
            with self.assertRaisesRegex(ValueError, "input_missing_duplicate_or_unordered_candle"):
                I.validate_data(path, name, plan)

    def test_old_queue_bytes_hashes_and_365_day_default_stay_unchanged(self):
        raw = builder.build(ROOT / "producer/research_profiles", with_mark_price_deviation=True)
        self.assertEqual(S.digest(raw), "8f63020f484e4dcb1ccc1e52096c37c111e3b70b42cddff40d788e108b38afa6")
        self.assertEqual(len(raw), 21139)
        for entry in json.loads(raw)["profiles"]:
            original = deepcopy(entry["value"])
            self.assertEqual(C.research_configuration(original), entry["value"])
            self.assertNotIn("minimum_training_days", original)
            self.assertEqual(S.digest(S.canonical(original) + b"\n"), entry["sha256"])
        value = profile()
        value.pop("minimum_training_days")
        value["training_interval"] = "20250101-20251231"  # 364 days
        with self.assertRaisesRegex(ValueError, "research_configuration_training_or_holdout"):
            C.research_configuration(value)

    def test_minimum_is_explicit_fixed_development_only_and_not_a_type_coercion(self):
        for field, bad in (("minimum_training_days", True), ("minimum_training_days", 300.0),
                           ("minimum_training_days", 0), ("minimum_training_days", 3651),
                           ("schema_version", 1), ("training_clock", "EXPANDING_CLOSED_UTC_DAY")):
            value = profile()
            value[field] = bad
            if field == "schema_version":
                # Reach the new window scope check instead of the older
                # schema-2-only joint-pair check earlier in the validator.
                value.pop("execution_pairs")
            with self.subTest(field=field, value=bad), self.assertRaisesRegex(
                    ValueError, "research_configuration_minimum_training_days"):
                C.research_configuration(value)

    def test_shorter_than_frozen_minimum_future_and_empty_fold_are_rejected(self):
        value = profile()
        value["minimum_training_days"] = 311
        with self.assertRaisesRegex(ValueError, "research_configuration_training_or_holdout"):
            C.research_configuration(value)
        value = profile()
        tomorrow = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        value["training_interval"] = (tomorrow - timedelta(days=310)).strftime("%Y%m%d") + "-" + tomorrow.strftime("%Y%m%d")
        with self.assertRaisesRegex(ValueError, "research_configuration_training_or_holdout"):
            C.research_configuration(value)
        value = profile()
        value.update(minimum_training_days=5, training_interval="20260201-20260206")
        with self.assertRaisesRegex(ValueError, "research_configuration_training_folds"):
            C.research_configuration(value)
        value.update(minimum_training_days=6, training_interval="20260201-20260207")
        checked = C.research_configuration(value)
        self.assertTrue(all(f["validation_interval"].split("-")[0] < f["validation_interval"].split("-")[1]
                            for f in C.research_folds(checked)))

    def test_short_window_does_not_relax_samples_or_grant_economic_qualification(self):
        value = C.research_configuration(profile())
        self.assertEqual(value["criteria"]["minimum_trades"], 30)
        self.assertEqual(value["criteria"]["cost_multiplier"], 2)
        for key in ("funding_required", "lookahead_required", "recursive_required"):
            self.assertTrue(value["criteria"][key])
        job = dict(research_pair=value["pairs"][0], research_config_sha256="a" * 64,
                   research_question_sha256="b" * 64, research_criteria=value["criteria"],
                   research_folds=C.research_folds(value), data_sha256={},
                   research_funding_contract="RAW_MS_FUNDING_EXIT_ENTRY_V1")
        stage = {"metrics": {"trades": 29, "Absolute profit": 10.}, "research_funding_clock_sha256": "c" * 64}
        record = dict(research_status="LOCAL_UNSIGNED_COMPLETE", runs=[deepcopy(stage) for _ in range(7)],
                      lookahead=deepcopy(stage), recursive=deepcopy(stage))
        fields = C.research_result_fields(record, job)
        self.assertEqual(fields["research_funding_execution"], "SIMULATED_RAW_SETTLEMENT_MODEL")
        self.assertEqual(fields["economic_evidence"], "INSUFFICIENT")
        self.assertFalse(fields["counts_as_effective_research"])
        self.assertFalse(fields["economic_candidate_criteria_passed"])
        self.assertEqual(fields["formal_qualification"], "NOT_EVALUATED")


if __name__ == "__main__":
    unittest.main()
