"""Offline source proof, not Hub acceptance or a receiver implementation."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import platform
import sqlite3
import unittest

HERE = Path(__file__).resolve().parent
R34 = HERE.parent.parent
TREES = {}
PINS = {}


def read_pinned(relative):
    path = R34 / relative
    data = path.read_bytes()
    assert len(data) <= 1048576
    assert hashlib.sha256(data).hexdigest() == PINS[relative], relative
    return data


def tree(relative):
    if relative not in TREES:
        TREES[relative] = ast.parse(read_pinned(relative), filename=relative)
    return TREES[relative]


def node(relative, name):
    return next(n for n in tree(relative).body
                if isinstance(n, ast.FunctionDef) and n.name == name)


def function(relative, name, env):
    # Only the exact chosen pure function is compiled; no module imports/main.
    ns = dict(env)
    exec(compile(ast.Module(body=[node(relative, name)], type_ignores=[]),
                 relative, "exec"), ns)
    return ns[name]


def predicate(relative, func, reason, env):
    calls = [n for n in ast.walk(node(relative, func)) if isinstance(n, ast.Call)
             and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant)
             and n.args[1].value == reason]
    assert len(calls) == 1, reason
    return eval(compile(ast.Expression(calls[0].args[0]), relative, "eval"), env)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


FACTORY = "installed_sources34.py"
ADAPTER = "qualification_adapter34.py"
GUARD = "bounded_receiver_resource34_r2.py"
RELAY = "relay-continuation-r37/research_settlement_relay_r37.py"
RUNNER = "runner-fresh-process-r36/research_settlement_runner_r36.py"
INTAKE = "prepare_native_intake34.py"
CONTRACTS = "grammar-propagation-r4/deployment/contracts.py"
SUPPLY = "grammar-propagation-r4/transition/candidate/10_scripts/research_development_supply.py"
REOPEN = "grammar-propagation-r4/transition/candidate/10_scripts/research_development_material_reopen.py"
digest = lambda data: hashlib.sha256(data).hexdigest()


class GuardProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for line in (HERE / "INPUT_SHA256SUMS").read_text().splitlines():
            pin, relative = line.split("  ", 1)
            PINS[relative] = pin
        for relative in PINS:
            read_pinned(relative)
        cls.old = json.loads(read_pinned("receiver-freeze-r2/manifest.json"))
        cls.policy = json.loads(read_pinned("grammar-propagation-r4/transition/baseline/policy11.json"))
        cls.config = cls.old["receiver_operating_config"]
        cls.source35 = json.loads(read_pinned("../predecessor-source-r35/review/manifest.json"))
        cls.pins = cls.source35["consumer_migration_scope"]["replacement_source_pins"]
        constants = {}
        for n in tree(FACTORY).body:
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
                if n.targets[0].id in {"ORIGINAL_AUTHORITY", "BOOTSTRAP_SHA"}:
                    constants[n.targets[0].id] = ast.literal_eval(n.value)
        cls.scope = staticmethod(function(FACTORY, "source_scope", dict(
            constants, require=require, digest=digest, Path=Path)))
        cls.projection = staticmethod(function(ADAPTER, "engineering_projection", {}))

    def test_source_scope_accepts_generic_new24_not_literal_source35(self):
        manifest = copy.deepcopy(self.source35)
        manifest["consumer_migration_scope"]["replacement_source_pins"]["research_development_supply.py"] = "1" * 64
        manifest["files"] = []
        raw = json.dumps(manifest).encode()
        pins, _ = self.scope(manifest, raw, digest(raw))
        self.assertEqual(pins["research_development_supply.py"], "1" * 64)
        # This validates structure only, never independent acceptance.

    def test_source_scope_rejects_authority_loader_count_and_manifest_substitution(self):
        for key in ("active_root_contract.py", "research_consumer_bootstrap.py", None):
            manifest = copy.deepcopy(self.source35)
            pins = manifest["consumer_migration_scope"]["replacement_source_pins"]
            if key:
                pins[key] = "2" * 64
            else:
                pins.pop("research_development_supply.py")
            raw = json.dumps(manifest).encode()
            with self.assertRaises(ValueError):
                self.scope(manifest, raw, digest(raw))
        with self.assertRaises(ValueError):
            self.scope(self.source35, b"substituted", "0" * 64)

    def test_actual_frozen_supply_bytes_reject_old_source35_pin(self):
        bounded = function(FACTORY, "bounded", dict(Path=Path, require=require, digest=digest))
        self.assertNotEqual(PINS[SUPPLY], self.pins["research_development_supply.py"])
        with self.assertRaisesRegex(ValueError, "source_hash"):
            bounded(R34, SUPPLY, self.pins["research_development_supply.py"], 524288)
        self.assertEqual(digest(bounded(R34, SUPPLY, PINS[SUPPLY], 524288)), PINS[SUPPLY])

    def test_adapter_exact_six_fields_no_renaming_or_extra_authority(self):
        scope = self.old["finite_receiver_source_binding_v2"]
        self.assertTrue(predicate(ADAPTER, "_runtime", "receiver_scope", dict(scope=scope)))
        for changed in (dict(scope, allocation=True), {k: v for k, v in scope.items() if k != "source_factory"}):
            self.assertFalse(predicate(ADAPTER, "_runtime", "receiver_scope", dict(scope=changed)))

    def test_a1_exact_source_foreign_refs_and_pin_substitution_reject(self):
        source = {"path": "04_reports/synthetic-source57/manifest.json", "sha256": "3" * 64}
        a1 = self.projection(source, self.pins)
        env = dict(a1=a1, receiver_scope={"source_manifest": source},
                   pins=self.pins, engineering_projection=self.projection)
        self.assertTrue(predicate(ADAPTER, "_validate", "signed_current_source_projection", env))
        for field, value in (("source_manifest", dict(source, sha256="4" * 64)),
                             ("source_pins", dict(self.pins, **{"research_development_supply.py": "5" * 64})),
                             ("new_allocation", True)):
            altered = copy.deepcopy(a1)
            altered[field] = value
            self.assertFalse(predicate(ADAPTER, "_validate", "signed_current_source_projection", dict(env, a1=altered)))

    def test_r2_authority_requires_pointer_migration_before_scope_checks(self):
        accesses = [n for n in ast.walk(node(GUARD, "authority"))
                    if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name)
                    and n.value.id == "pointer" and isinstance(n.slice, ast.Constant)
                    and n.slice.value == "consumer_migration"]
        self.assertEqual(len(accesses), 1)
        with self.assertRaises(KeyError):
            eval(compile(ast.Expression(accesses[0]), GUARD, "eval"), {"pointer": {}})

    def test_r2_current_scope_not_compatible_side_scope(self):
        manifest = self.source35
        scope = manifest["consumer_migration_scope"]
        self.assertTrue(predicate(GUARD, "authority", "current_source_scope", dict(
            migration={"scope": scope}, manifest=manifest)))
        self.assertFalse(predicate(GUARD, "authority", "current_source_scope", dict(
            migration={"scope": {"schema_version": "new-policy11-scope"}}, manifest=manifest)))

    def test_old_event_continuation_never_reads_current_policy(self):
        old_event = {"event_id": "old-event", "policy": {"path": "old10", "sha256": "0" * 64}}
        class FakePath:
            def exists(self):
                return True
        def physical(_root, relative):
            return FakePath()
        env = dict(physical=physical, CONFIG="config", decode=lambda data: data,
                   raw=lambda path: self.config, receiving_authority=lambda *args: (
                       Path("/synthetic/old"), None, old_event, None),
                   settled_evidence=lambda *args: None, require=require,
                   reference=lambda *args: self.config["receiving_continuation"]["original_event"])
        event = function(RELAY, "event", env)
        self.assertEqual(event(Path("/synthetic")), old_event)

    def test_reconcile_continuation_has_unconditional_early_return(self):
        branches = [n for n in ast.walk(node(RELAY, "reconcile"))
                    if isinstance(n, ast.If) and ast.unparse(n.test) == "'receiving_continuation' in config"]
        self.assertEqual(len(branches), 1)
        self.assertIsInstance(branches[0].body[0], ast.Return)
        self.assertEqual(branches[0].body[0].value.func.id, "continuation_pending")

    def test_old_delegation_rejects11_without_any_lineage_io(self):
        delegated = function(RELAY, "delegated", {})
        self.assertTrue(delegated(None, self.config, self.config["eligible_predecessors"][0]))
        self.assertFalse(delegated(None, self.config, {"path": "11_packages/research_supply/new11/policy.json", "sha256": "6" * 64}))

    def test_fixed_old55_contract_rejects_inventory58(self):
        limits = self.old["receiver_operating_resource"]["limits"]
        self.assertTrue(predicate(GUARD, "validate", "finite_three_roles", dict(limits=limits)))
        changed = dict(limits, historical_debits=56, additional_calls=2, global_total=58)
        self.assertFalse(predicate(GUARD, "validate", "finite_three_roles", dict(limits=changed)))

    def test_old_template_same_as11_and_next_fixed_ref_recurs(self):
        template = self.config["policy_template"]
        self.assertEqual(template, self.policy["template"])
        env = dict(template_ref=template, old=self.policy)
        self.assertFalse(predicate(INTAKE, "prepare", "new_reviewed_template_required", env))
        new = dict(template, path=template["path"] + ".prospective-reviewed")
        self.assertTrue(predicate(INTAKE, "prepare", "new_reviewed_template_required", dict(env, template_ref=new)))
        self.assertFalse(predicate(INTAKE, "prepare", "new_reviewed_template_required", dict(
            template_ref=new, old={"template": new})))

    def test_literal_transport_cannot_drop_old_marker(self):
        env = dict(transport="literal_argv_v1", INLINE_TRANSPORT="literal_argv_v1", config=self.config)
        self.assertTrue(predicate(RUNNER, "selected_native", "signed_inline_transport_version", env))
        config = {k: v for k, v in self.config.items() if k != "receiving_continuation"}
        self.assertFalse(predicate(RUNNER, "selected_native", "signed_inline_transport_version", dict(env, config=config)))

    def test_held_switch_requires_absent_migration_then_blocks_reopen(self):
        encoded = lambda value: json.dumps(value).encode()
        held = function(CONTRACTS, "held_registry", dict(json=json, require=require, encoded=encoded))
        policy = {"path": "11_packages/research_supply/new11/policy.json", "sha256": "7" * 64}
        before = encoded({"development_supply": dict(policy, enabled=True)})
        migration = {"path": "04_reports/new57/consumer_migration.json", "sha256": "8" * 64}
        result = json.loads(held(before, {"policy": policy}, migration))["development_supply"]
        self.assertFalse(result["material_reopen_admission_enabled"])
        self.assertNotIn("material_reopen", result)
        self.assertEqual(result["consumer_migration"], migration)
        with self.assertRaises(ValueError):
            held(encoded({"development_supply": result}), {"policy": policy}, migration)

    def test_same_policy_observer_and_eligible_do_not_invoke_receiver(self):
        for relative, name in ((SUPPLY, "observer_candidate"), (REOPEN, "eligible")):
            text = ast.unparse(node(relative, name))
            for forbidden in ("research_settlement_", "bounded_receiver_resource", "qualification_adapter", "receiving_authority"):
                self.assertNotIn(forbidden, text)
        # Structural dependency proof, not proof that every dynamic guard passes.

    def test_h57_h58_window_and_purposes_are_not_successor12_resources(self):
        resource = json.loads(read_pinned("grammar-propagation-r4/qualification/resource-v3-readback.json"))
        self.assertEqual(resource["limits"]["global_total"], 58)
        self.assertEqual(resource["limits"]["additional_calls"], 2)
        self.assertEqual(set(resource["purposes"]), {"qualification", "runtime"})
        self.assertLess(resource["expires_at"], self.config["expires_at"])


if __name__ == "__main__":
    print("LOCAL_OFFLINE_GUARD_PROOF_ONLY; Python=" + platform.python_version()
          + "; SQLite=" + sqlite3.sqlite_version, flush=True)
    unittest.main(verbosity=2)
