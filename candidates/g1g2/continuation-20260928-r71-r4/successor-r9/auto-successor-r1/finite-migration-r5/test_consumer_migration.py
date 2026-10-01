"""Model-free negative tests; no production writes or synthetic economics."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "10_scripts"))
import research_supply_migration as migration
import research_supply_versions as versions


class ConsumerMigration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        names = set(versions.CURRENT_SOURCES) | {
            "canonical_delivery_registry.py", "active_root_contract.py",
            "research_program_controller.py", "research_development_publication.py"}
        new = {"research_supply_migration.py", "research_proposal_abstention.py",
               "research_proposal_rejection.py", "research_consumer_bootstrap.py"}
        self.pins = {}
        self.modules = {}
        for name in names:
            path = self.root / "10_scripts" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("# isolated fixture " + name).encode())
            self.pins[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            self.modules[name[:-3]] = types.SimpleNamespace(__file__=str(path),
                _QF_VERIFIED_SOURCE_SHA=self.pins[name])
        original = {k: v for k, v in self.pins.items() if k not in new}
        self.old_refs, self.new_refs = {}, {}
        for key in migration.DESCRIPTORS:
            schema = {"schema_version": key + "_test_v1", "rules": "unchanged"}
            if key == "consumer_version":
                schema["version"] = "original"
            old = dict(schema, sources=[{"path": "10_scripts/" + k, "sha256": v}
                                      for k, v in sorted(original.items())])
            current = dict(schema, sources=[{"path": "10_scripts/" + k, "sha256": v}
                                          for k, v in sorted(self.pins.items())])
            if key == "consumer_version":
                current["version"] = "migration"
            self.old_refs[key] = self.save("descriptors/old-" + key + ".json", old)
            self.new_refs[key] = self.save("descriptors/new-" + key + ".json", current)
        self.policy = dict(policy_id="same-policy", budget={"max_proposals": 2},
                           **self.old_refs)
        self.policy_ref = self.save("policy.json", self.policy)
        self.scope = dict(schema_version=migration.SCHEMA, policy=self.policy_ref,
                          policy_id=self.policy["policy_id"], original_descriptors=self.old_refs,
                          replacement_descriptors=self.new_refs, original_source_pins=original,
                          replacement_source_pins=self.pins, effects=copy.deepcopy(migration.EFFECTS))
        self.acceptance = {"path": "acceptance.json", "sha256": "a" * 64}
        self.install()

    def save(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(value, sort_keys=True) + "\n").encode()
        path.write_bytes(data)
        return {"path": rel, "sha256": hashlib.sha256(data).hexdigest()}

    def install(self, scope=None, **changes):
        ref = self.save("migration.json", dict(schema_version=migration.SCHEMA,
                       scope=scope or self.scope, acceptance=self.acceptance, **changes))
        self.save("09_configs/research_programs_v1.json", dict(development_supply={
            "enabled": True, **self.policy_ref, migration.KEY: ref}))

    def resolve(self, policy=None):
        with patch.object(migration, "signed_receipt", return_value={}), patch.object(
                migration.importlib, "import_module", side_effect=lambda name: self.modules[name]):
            return migration.resolve(self.root, policy or self.policy)

    def test_same_policy_preserves_budget_and_history(self):
        before = (self.root / "policy.json").read_bytes()
        self.assertEqual(self.resolve(), self.scope)
        self.assertEqual(self.resolve(), self.scope)
        self.assertEqual((self.root / "policy.json").read_bytes(), before)

    def test_unsigned_missing_or_rejected_acceptance_is_not_authority(self):
        with patch.object(migration, "signed_receipt", side_effect=ValueError("signature_invalid")):
            with self.assertRaisesRegex(ValueError, "signature_invalid"):
                migration.resolve(self.root, self.policy)
        with self.assertRaises((ValueError, KeyError, OSError, RuntimeError)):
            migration.signed_receipt(self.root, self.acceptance, self.scope)

    def test_effects_cannot_refund_refill_or_promote(self):
        for key in migration.EFFECTS:
            bad = copy.deepcopy(self.scope)
            bad["effects"][key] = "changed"
            self.install(bad)
            with self.assertRaisesRegex(ValueError, "policy_and_effects"):
                self.resolve()

    def test_policy_and_lineage_are_not_inherited(self):
        wrong = copy.deepcopy(self.policy)
        wrong["budget"]["max_proposals"] = 3
        with self.assertRaisesRegex(ValueError, "current_policy_identity"):
            self.resolve(wrong)
        wrong["policy_id"] = "different-policy"
        self.assertIsNone(self.resolve(wrong))
        bad = copy.deepcopy(self.scope)
        bad["policy_id"] = "other"
        self.install(bad)
        with self.assertRaisesRegex(ValueError, "policy_and_effects"):
            self.resolve()

    def test_material_and_grammar_semantics_cannot_silently_change(self):
        for key in migration.DESCRIPTORS:
            bad = copy.deepcopy(self.scope)
            replacement = versions.reference(self.root, self.new_refs[key])
            replacement["rules"] = "weaker"
            bad["replacement_descriptors"][key] = self.save("bad-" + key + ".json", replacement)
            self.install(bad)
            with self.assertRaisesRegex(ValueError, "descriptor_semantics"):
                self.resolve()

    def test_non_scoped_source_or_pin_mutation_fails_closed(self):
        for key in ("canonical_delivery_registry.py", "deterministic_hypothesis_dsl.py"):
            bad = copy.deepcopy(self.scope)
            bad["replacement_source_pins"][key] = "f" * 64
            self.install(bad)
            with self.assertRaisesRegex(ValueError, "change_scope"):
                self.resolve()
        self.install()
        path = self.root / "10_scripts/research_supply_migration.py"
        path.write_bytes(b"# mutated after acceptance")
        with self.assertRaisesRegex(ValueError, "source_before_import"):
            self.resolve()

    def test_wrong_loaded_path_and_missing_source_fail(self):
        module = self.modules["research_supply_migration"]
        module.__file__ += ".shadow"
        with self.assertRaisesRegex(ValueError, "loaded_source"):
            self.resolve()
        bad = copy.deepcopy(self.scope)
        bad["replacement_source_pins"].pop("research_proposal_rejection.py")
        self.install(bad)
        with self.assertRaisesRegex(ValueError, "source_set"):
            self.resolve()

    def test_no_amendment_keeps_old_descriptor(self):
        self.save("09_configs/research_programs_v1.json", dict(development_supply={
            "enabled": True, **self.policy_ref}))
        self.assertIsNone(self.resolve())
        self.assertEqual(migration.descriptor(self.root, self.policy, "consumer_version"),
                         versions.reference(self.root, self.old_refs["consumer_version"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
