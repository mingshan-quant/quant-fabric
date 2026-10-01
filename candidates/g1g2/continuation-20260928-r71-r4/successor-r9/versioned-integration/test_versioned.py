"""Read-only local tests. --old uses genuinely frozen canonical imports."""
import ast
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OLD = "--old" in sys.argv
CODE = HERE / "reference-old07" if OLD else HERE
SOURCE07 = HERE.parent / "handoff-r9-settlement-20260929/sources"
BASE07 = SOURCE07 / "11_packages/research_supply/economic-loop-c01-governed-successor-07"
sys.path.insert(0, str(CODE / "10_scripts"))
COUNTERS = {"writes": 0, "network": 0, "subprocess": 0}


def guard(event, args):
    if event.startswith("socket."):
        COUNTERS["network"] += 1
        raise RuntimeError("offline")
    if event in {"subprocess.Popen", "os.system"}:
        COUNTERS["subprocess"] += 1
        raise RuntimeError("offline")
    if event == "open":
        _, mode, flags = args
        if (mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024):
            COUNTERS["writes"] += 1
            raise RuntimeError("read only")
    if event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink"}:
        COUNTERS["writes"] += 1
        raise RuntimeError("read only")


sys.addaudithook(guard)
import research_development_supply as supply
import research_proposal_interface as legacy
import research_development_supply_contract as contract
import deterministic_hypothesis_dsl as dsl


def read(path):
    return json.loads(path.read_bytes())


def driver(name, relative):
    spec = importlib.util.spec_from_file_location(name, HERE / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


if OLD:
    versions = driver("version_driver_only", "10_scripts/research_supply_versions.py")
else:
    import research_supply_versions as versions
    import research_material_contract as material


def validator_fixture(policy):
    from datetime import datetime, timezone
    start = int(datetime(2025, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
    params = {"pair": "BTC/USDT:USDT", "timerange": "20250601-20260712",
        "strategy_file_content": "@informative('1h', candle_type='mark', fmt='mark_{column}')\ndef populate_informative_0(): pass\n",
        "informative_pairs": [{"pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark"}]}
    return dsl, params, {"requested_window": {"start_inclusive_ms": start - 240 * 3600000}}, policy["risk_limits"]


class FrozenReplayTests(unittest.TestCase):
    def test_original_source_and_loaded_pins(self):
        policy = read(BASE07 / "policy.json")
        spec = legacy.verify_interface(CODE, policy)
        self.assertEqual(contract.sha(contract.encoded(spec)), policy["proposal_interface"]["sha256"])
        self.assertEqual(contract.sha(Path(supply.__file__).read_bytes()),
                         "ab49e341f311292fc462db246f9c29f348a68a5ef7dfb5920af4e832e5773eae")

    def test_exact_requests_and_rejections_with_synthetic_validator_inputs(self):
        policy, rows = versions.settled07_records(SOURCE07)
        for sequence, (request, decision, raw) in enumerate(rows, 1):
            observations = [o for o in request["task"]["params"]["input_artifact"]["observations"]
                            if o.get("kind") != "frozen_material_projection"]
            model = copy.deepcopy(raw["model_response"])
            with patch.object(legacy, "validator_inputs", return_value=validator_fixture(policy)):
                self.assertEqual(legacy.build_request(CODE, policy, sequence, request["context"], observations), request["task"])
                with self.assertRaisesRegex(ValueError, decision["reason"]):
                    legacy.validate_received(CODE, policy, request, model)
            self.assertEqual(model, raw["model_response"])

    def test_terminal_original_decision_is_not_economic_result(self):
        from datetime import datetime, timezone
        policy, records = versions.settled07_records(SOURCE07)
        rounds = [{"sequence": i, "request": r, "decision": d} for i, (r, d, _) in enumerate(records, 1)]
        state = contract.decision(policy, rounds, sorted(contract.QUIESCENT)[0], datetime(2026, 9, 29, tzinfo=timezone.utc))
        self.assertEqual(state["status"], "WAIT_BOUNDED_ALLOCATION_REVIEW")
        self.assertEqual(state["programs_published"], 0)


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.bindings = read(HERE / "fixtures/bindings.json")
        self.policy = {**read(BASE07 / "policy.json"), **self.bindings, "policy_id": "fixture-new-explicit-policy"}
        self.policy.pop("operational_allocation")

    def test_current_disk_loaded_and_material_descriptors_coherent(self):
        versions.verify_current(HERE, self.policy)
        material.verify_binding(HERE, self.policy)
        self.assertIs(supply._proposal_interface(self.policy, HERE), material)

    def test_no_optin_preserves_legacy_selector(self):
        self.assertIs(supply._proposal_interface({}, HERE), legacy)
        self.assertIsNone(versions.require_live_policy(HERE, {"policy_id": "legacy"}))

    def test_missing_malformed_version_and_material_never_fallback(self):
        for missing in (versions.KEY, "material_contract"):
            policy = copy.deepcopy(self.policy)
            policy.pop(missing)
            with self.assertRaises(versions.VersionDrift):
                versions.require_live_policy(HERE, policy)
            with self.assertRaises(versions.VersionDrift):
                supply._proposal_interface(policy, HERE)
        for invalid in (None, {}, False, {"path": "../outside", "sha256": "0" * 64}):
            with self.assertRaises(versions.VersionDrift):
                supply._proposal_interface({**self.policy, versions.KEY: invalid}, HERE)

    def test_stale_loaded_supply_rejected(self):
        with patch.object(supply, "__file__", str(HERE / "reference-old07/10_scripts/research_development_supply.py")):
            with self.assertRaisesRegex(versions.VersionDrift, "current_loaded_identity"):
                versions.verify_current(HERE, self.policy)

    def test_old_interface_does_not_validate_new_source(self):
        old = read(BASE07 / "policy.json")
        with self.assertRaisesRegex(legacy.InterfaceDrift, "source_or_contract_drift"):
            legacy.verify_interface(HERE, old)

    def test_retired_policy_and_tasks_have_no_new_admission(self):
        policy, rows = versions.settled07_records(SOURCE07)
        with self.assertRaisesRegex(versions.VersionDrift, "retired07_no_live_use"):
            versions.require_live_policy(HERE, policy)
        for request, _, _ in rows:
            with self.assertRaisesRegex(versions.VersionDrift, "retired07_replay_only"):
                supply.validate_request(request["task"], SOURCE07, for_admission=True)

    def test_existing_result_custody_helpers_unchanged_and_retirement_admission_only(self):
        old = ast.parse((HERE / "reference-old07/10_scripts/research_development_supply.py").read_text())
        new = ast.parse(Path(supply.__file__).read_text())
        for name in ("received_proposal", "canonical_request", "verify_profile_proof", "verify_completion_proof"):
            before = next(n for n in old.body if isinstance(n, ast.FunctionDef) and n.name == name)
            after = next(n for n in new.body if isinstance(n, ast.FunctionDef) and n.name == name)
            self.assertEqual(ast.dump(before), ast.dump(after))
        validate = next(n for n in new.body if isinstance(n, ast.FunctionDef) and n.name == "validate_request")
        self.assertIsInstance(validate.body[1], ast.If)
        self.assertEqual(ast.dump(validate.body[1].test), "Name(id='for_admission', ctx=Load())")
        self.assertIn("reject_retired_task", ast.unparse(validate.body[1]))

    def test_exact_terminal_records_and_consumption(self):
        policy, rows = versions.settled07_records(SOURCE07)
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(r[1]["source_reference"]["usage"]["total_tokens"] for r in rows), 17828)
        with patch.object(versions, "RECORD_PINS", (("0" * 64, versions.RECORD_PINS[0][1]), versions.RECORD_PINS[1])):
            with self.assertRaisesRegex(versions.VersionDrift, "reference_hash"):
                versions.settled07_records(SOURCE07)

    def test_extra_publication_or_round_fails_closed(self):
        original = Path.iterdir
        def changed(path):
            result = list(original(path))
            if path.name == "001":
                result.append(path / "publication-intent.json")
            return iter(result)
        with patch.object(Path, "iterdir", changed):
            with self.assertRaisesRegex(versions.VersionDrift, "terminal_unexpected_artifact"):
                versions.settled07_records(SOURCE07)

    def test_terminal_display_has_no_new_work_or_governance_claim(self):
        original = versions.raw_file
        def registry(path, limit=1048576):
            if Path(path) == SOURCE07 / versions.REGISTRY:
                return json.dumps({"development_supply": {"enabled": True, "path": versions.POLICY_PATH, "sha256": versions.POLICY_SHA}}).encode()
            return original(path, limit)
        with patch.object(versions, "raw_file", registry), patch.object(versions, "verify_terminal_custody", return_value={"fixture_only": True}):
            _, state = versions.terminal_if_current(SOURCE07)
        self.assertEqual(state["total_tokens"], 17828)
        self.assertFalse(state["admission_allowed"])
        self.assertFalse(state["old_active_fallback"])
        self.assertIn("NOT_LIVE_QUALIFICATION", state["scope"])

    def test_missing_disabled_pointer_no_old_fallback(self):
        for registry in ({}, {"development_supply": {"enabled": False}}):
            with patch.object(versions, "raw_file", return_value=json.dumps(registry).encode()):
                self.assertIsNone(versions.terminal_if_current(HERE))

    def test_snapshot_physical_hashes_and_extra_file_rejection(self):
        root = HERE / "reference-old07"
        pin = contract.sha((root / "snapshot.json").read_bytes())
        spec = versions.snapshot_sources(root, pin)
        self.assertEqual(len(spec["sources"]), 11)
        with self.assertRaisesRegex(versions.VersionDrift, "snapshot_manifest_pin"):
            versions.snapshot_sources(root, "0" * 64)
        original = Path.iterdir
        with patch.object(Path, "iterdir", lambda p: iter(list(original(p)) + [p / "unlisted.py"])):
            with self.assertRaisesRegex(versions.VersionDrift, "snapshot_unmanifested_file"):
                versions.snapshot_sources(root, pin)

    def test_real_observer_terminal_branch_returns_before_governance(self):
        tree = ast.parse(Path(supply.__file__).read_text())
        observer = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "observer_candidate")
        prefix = copy.deepcopy(observer)
        prefix.body = prefix.body[:3]
        prefix.decorator_list = []
        from contextlib import nullcontext
        published = []
        env = {"ROOT": HERE, "lock": lambda _: nullcontext(), "publish_state": lambda *a, **kw: published.append((a, kw))}
        exec(compile(ast.Module(body=[prefix], type_ignores=[]), supply.__file__, "exec"), env)
        with patch.object(versions, "terminal_if_current", return_value=({"policy_id": versions.POLICY_ID}, {"status": "WAIT_BOUNDED_ALLOCATION_REVIEW"})):
            self.assertIsNone(env["observer_candidate"](HERE))
        self.assertEqual(len(published), 1)

    def test_existing_finite_governance_is_not_implicitly_extended(self):
        import research_development_operational_allocation as allocation
        with self.assertRaisesRegex(ValueError, "unsupported_operational_policy"):
            allocation.verify_operational_policy(HERE, {**self.policy, "operational_allocation": {}}, {}, for_admission=False)

    def test_atomic_exchange_preimage_and_new_active_policy_gate(self):
        atomic = driver("atomic_test", "atomic_code_exchange.py")
        staged = HERE / "reference-old07/10_scripts/research_development_supply.py"
        with self.assertRaisesRegex(ValueError, "preimage_mismatch"):
            atomic.exchange(HERE, staged, live_sha256="0" * 64, staged_sha256="0" * 64, registry_sha256="0" * 64)
        with patch.object(atomic, "checked", return_value=json.dumps({"development_supply": {"enabled": True, "path": "new", "sha256": "f" * 64}}).encode()):
            with self.assertRaisesRegex(ValueError, "active_new_policy_blocks_code_exchange"):
                atomic.exchange(HERE, staged, live_sha256="a", staged_sha256="b", registry_sha256="c")

    def test_replay_guard_blocks_writes_and_paid_actions(self):
        replay = driver("replay_test", "replay_frozen07.py")
        for event, args in (("open", ("/x", "w", os.O_WRONLY)), ("socket.connect", (None,)),
                            ("subprocess.Popen", (None,)), ("sqlite3.connect", ("file:db?mode=rw",))):
            with self.assertRaises(RuntimeError):
                replay.readonly_audit(event, args)
        with patch.object(replay.sys, "platform", "darwin"):
            with self.assertRaisesRegex(versions.VersionDrift, "linux_mount_namespace_privilege_required"):
                replay.mount_readonly_view(HERE, HERE / "reference-old07")

    def test_replay_missing_real_helpers_is_explicit_not_recovered(self):
        replay = driver("replay_missing_test", "replay_frozen07.py")
        spec = read(HERE / "reference-old07/snapshot.json")
        with self.assertRaisesRegex(versions.VersionDrift, "missing_replay_sources:active_root_contract.py,canonical_delivery_registry.py"):
            replay.require_replay_sources(spec)

    def test_executing_venv_path_survives_without_project_search(self):
        replay = driver("replay_runtime_test", "replay_frozen07.py")
        replay.sysconfig.get_paths()
        dependency = str(HERE / "fixtures")
        with patch.object(replay.site, "getsitepackages", return_value=[dependency]), patch.object(replay.sys, "path", [dependency, str(HERE)]):
            header = replay.runtime_header()
        self.assertEqual(header["dependency_paths"], [dependency])
        self.assertNotIn(str(HERE), header["stdlib_paths"] + header["dependency_paths"])

    def test_unbound_installed_module_cannot_be_reported_verified(self):
        replay = driver("replay_module_test", "replay_frozen07.py")
        with self.assertRaisesRegex(versions.VersionDrift, "unbound_installed_dependency"):
            replay.verify_imported_dependencies({"runtime": {"dependency_paths": [str(HERE / "10_scripts")]}, "modules": {}})


if __name__ == "__main__":
    protected = list((HERE / "10_scripts").glob("*.py")) + list((HERE / "reference-old07/10_scripts").glob("*.py"))
    protected += [BASE07 / "policy.json"] + [BASE07 / "requests" / s / n for s in ("001", "002") for n in ("request.json", "decision.json")]
    before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FrozenReplayTests if OLD else VersionTests))
    unchanged = all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == pin for p, pin in before.items())
    print(stream.getvalue())
    print(json.dumps({"mode": "old" if OLD else "current", "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "unchanged": unchanged, "counters": COUNTERS, "full_namespace_replay": "NOT_RUN_LOCAL_MAC",
        "validator_fixture": "SYNTHETIC_PARAMS_NOT_MATERIAL_COVERAGE", "source_hashes": before}, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() and unchanged and not any(COUNTERS.values()) else 1)
