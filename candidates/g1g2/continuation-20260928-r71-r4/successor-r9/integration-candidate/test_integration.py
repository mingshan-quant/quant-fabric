"""Read-only consumer/pin tests; no observer loop, registration or research."""
import ast
import builtins
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
B = D.parent
sys.path[:0] = [str(HERE / "10_scripts"), str(B / "fresh-source/10_scripts"),
               str(B / "fresh-report/10_scripts")]
COUNTERS = {"network_attempts": 0, "write_attempts": 0, "subprocess_attempts": 0}
METRICS = {}


def audit(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system"}:
        COUNTERS["network_attempts" if event.startswith("socket.") else "subprocess_attempts"] += 1
        raise RuntimeError("offline test: " + event)
    if event == "open":
        _, mode, flags = args
        if (mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024):
            COUNTERS["write_attempts"] += 1
            raise RuntimeError("read-only test")
    if event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir"}:
        COUNTERS["write_attempts"] += 1
        raise RuntimeError("read-only test")


sys.addaudithook(audit)
import research_development_supply as supply
import research_proposal_interface as legacy
import research_material_contract as material
import research_development_material_reopen as reopen
import research_material_projection as projection
import research_development_supply_contract as contract
import research_development_materializer as materializer
import deterministic_hypothesis_dsl as dsl
import research_development_governance as governance
import research_development_operational_allocation as allocation
import research_development_successor07 as successor

FROZEN = D / "successor-r8/shadow04/candidate"
SOURCE07 = D / "successor-r9/handoff-r9-settlement-20260929/sources"
BASE07 = SOURCE07 / "11_packages/research_supply/economic-loop-c01-governed-successor-07"
MAIN_R9_SHA = "16bd4e5dd776d235503dcc5508d76822c365a7ca6907ef4b8ac2f26600dfdd30"
OLD_SUPPLY_SHA = "ab49e341f311292fc462db246f9c29f348a68a5ef7dfb5920af4e832e5773eae"


def read(path):
    return json.loads(path.read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fixture_documents():
    """Describe fixtures on stdout only; creation is separately via apply_patch."""
    interface = legacy.interface_descriptor(HERE)
    extended = material.descriptor(HERE)
    frozen_interface = copy.deepcopy(interface)
    for row in frozen_interface["sources"]:
        if row["path"] == "10_scripts/research_development_supply.py":
            row["sha256"] = OLD_SUPPLY_SHA
    renderer = next(row for row in extended["sources"] if row["path"].endswith("/deterministic_hypothesis_dsl.py"))
    template = {"materializer": {"dsl_source": renderer}, "fixture_only": True}
    documents = {"fixtures/interface.json": interface,
                 "fixtures/material-contract.json": extended,
                 "fixtures/frozen-interface.json": frozen_interface,
                 "fixtures/template.json": template}
    def ref(name):
        return {"path": name, "sha256": sha(contract.encoded(documents[name]))}
    documents["fixtures/bindings.json"] = {
        "proposal_interface": ref("fixtures/interface.json"),
        "material_contract": ref("fixtures/material-contract.json"),
        "template": ref("fixtures/template.json")}
    return documents


def route_sites():
    """Extract the actual assignment and call at each of the four consumers."""
    tree = ast.parse(Path(supply.__file__).read_text())
    sites = []
    for owner in (node for node in tree.body if isinstance(node, ast.FunctionDef)):
        calls = [node for node in ast.walk(owner) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id in {"build_request", "validate_received"}]
        for call in calls:
            assignments = [node for node in ast.walk(owner) if isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == call.func.id for t in node.targets)
                and node.lineno < call.lineno]
            assignment = max(assignments, key=lambda node: node.lineno)
            sites.append((owner.name, assignment, call))
    return sorted(sites, key=lambda item: item[2].lineno)


def invoke_site(site, policy, request, observations, model):
    _, assignment, call = site
    env = {"_proposal_interface": supply._proposal_interface, "root": HERE, "policy": policy,
           "seq": 1, "choose": {"sequence": 1}, "request": request,
           "context": request["context"], "template": {"model_observations": observations},
           "observations": observations, "received": {"model": model}}
    exec(compile(ast.Module(body=[assignment], type_ignores=[]), supply.__file__, "exec"), env)
    return eval(compile(ast.Expression(body=call), supply.__file__, "eval"), env)


class ReachedFullMaterialVerifier(RuntimeError):
    pass


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.bindings = read(HERE / "fixtures/bindings.json")
        self.policy = read(BASE07 / "policy.json")
        self.request = read(BASE07 / "requests/001/request.json")
        self.context = self.request["context"]
        self.observations = [o for o in self.request["task"]["params"]["input_artifact"]["observations"]
                             if o.get("kind") != "frozen_material_projection"]

    def optin(self):
        policy = {**self.policy, **self.bindings, "policy_id": "fixture-material-integration"}
        policy.pop("operational_allocation", None)
        return policy

    def test_main_r9_and_other_three_r8_files_unchanged(self):
        self.assertEqual(sha(Path(material.__file__).read_bytes()), MAIN_R9_SHA)
        self.assertEqual(sha((D / "successor-r9/material-contract/research_material_contract.py").read_bytes()), MAIN_R9_SHA)
        for name in ("research_proposal_interface.py", "research_development_operational_allocation.py", "research_development_successor07.py"):
            self.assertEqual((HERE / "10_scripts" / name).read_bytes(), (FROZEN / name).read_bytes())
        self.assertEqual(sha((FROZEN / "research_development_supply.py").read_bytes()), OLD_SUPPLY_SHA)

    def test_only_helper_and_four_imports_changed(self):
        original = (FROZEN / "research_development_supply.py").read_text()
        candidate = Path(supply.__file__).read_text()
        tree = ast.parse(candidate)
        helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_proposal_interface")
        lines = candidate.splitlines(keepends=True)
        del lines[helper.lineno-1:helper.end_lineno+2]
        restored = "".join(lines).replace("build_request = _proposal_interface(policy).build_request", "from research_proposal_interface import build_request").replace("validate_received = _proposal_interface(policy).validate_received", "from research_proposal_interface import validate_received")
        self.assertEqual(restored, original)
        self.assertEqual([(owner, call.func.id) for owner, _, call in route_sites()], [
            ("validate_request", "build_request"), ("observer_candidate", "validate_received"),
            ("observer_candidate", "build_request"), ("observer_candidate", "validate_received")])
        METRICS["consumer_sites"] = [{"function": owner, "line": call.lineno, "entrypoint": call.func.id}
                                     for owner, _, call in route_sites()]

    def test_optin_is_presence_based_and_never_import_fallback(self):
        original_import = builtins.__import__
        def deny(name, *args, **kwargs):
            if name == "research_material_contract":
                raise ImportError("synthetic R9 absent")
            return original_import(name, *args, **kwargs)
        with patch("builtins.__import__", side_effect=deny):
            self.assertIs(supply._proposal_interface({}), legacy)
            for value in (None, {}, False):
                with self.assertRaisesRegex(ImportError, "R9 absent"):
                    supply._proposal_interface({"material_contract": value})
        self.assertIs(supply._proposal_interface(self.optin()), material)

    def test_descriptors_pin_actual_disk_and_loaded_candidate(self):
        self.assertEqual(read(HERE / "fixtures/interface.json"), legacy.interface_descriptor(HERE))
        self.assertEqual(read(HERE / "fixtures/material-contract.json"), material.descriptor(HERE))
        material.verify_binding(HERE, self.optin())
        self.assertIs(sys.modules["research_development_supply"], supply)
        METRICS["coherent_descriptor_refs"] = self.bindings

    def test_frozen07_descriptor_exact_but_rejects_patched_root(self):
        frozen_pin = HERE / "fixtures/frozen-interface.json"
        self.assertEqual(sha(frozen_pin.read_bytes()), self.policy["proposal_interface"]["sha256"])
        policy = {**self.policy, "proposal_interface": {"path": "fixtures/frozen-interface.json", "sha256": sha(frozen_pin.read_bytes())}}
        with self.assertRaisesRegex(legacy.InterfaceDrift, "source_or_contract_drift"):
            supply._proposal_interface(policy).build_request(HERE, policy, 1, self.context, self.observations)
        METRICS["frozen07_same_root_gap"] = "proposal_interface:source_or_contract_drift"

    def test_loaded_original_supply_cannot_impersonate_new_pin(self):
        spec = importlib.util.spec_from_file_location("frozen_supply_for_test", FROZEN / "research_development_supply.py")
        frozen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(frozen)
        with patch.dict(sys.modules, {"research_development_supply": frozen}):
            with self.assertRaisesRegex(legacy.InterfaceDrift, "loaded_source_drift:research_development_supply.py"):
                material.verify_binding(HERE, self.optin())

    def test_renderer_dynamic_selection_p1_remains_required(self):
        original = reopen.json_reference
        def mismatch(root, ref):
            value = original(root, ref)
            if ref == self.bindings["template"]:
                value["materializer"]["dsl_source"]["sha256"] = "0" * 64
            return value
        with patch.object(reopen, "json_reference", side_effect=mismatch):
            with self.assertRaisesRegex(ValueError, "template_renderer_mismatch"):
                material.verify_binding(HERE, self.optin())

    def test_four_actual_sites_reach_r9_after_real_pin_checks(self):
        for site in route_sites():
            with self.subTest(line=site[2].lineno), patch.object(reopen, "verify_initial_context", side_effect=ReachedFullMaterialVerifier("full material boundary")) as full, patch.object(legacy, "build_request") as old_build, patch.object(legacy, "validate_received") as old_receive:
                with self.assertRaisesRegex(ReachedFullMaterialVerifier, "full material boundary"):
                    invoke_site(site, self.optin(), self.request, self.observations, {"abstain": True})
                full.assert_called_once_with(HERE, self.optin(), self.context)
                old_build.assert_not_called()
                old_receive.assert_not_called()

    def test_all_sites_use_legacy_without_optin(self):
        for site in route_sites():
            name = site[2].func.id
            sentinel = object()
            with patch.object(legacy, name, return_value=sentinel) as selected, patch.object(material, name) as unselected:
                self.assertIs(invoke_site(site, self.policy, self.request, self.observations, {}), sentinel)
                selected.assert_called_once()
                unselected.assert_not_called()

    def test_unbound_legacy06_builds_exact_bytes_through_adapter(self):
        base = D / "handoff-r7-20260928T1233Z/sources/11_packages/research_supply/economic-loop-c01-governed-successor-06"
        policy = read(base / "policy.json")
        self.assertNotIn("proposal_interface", policy)
        self.assertNotIn("material_contract", policy)
        for seq in ("001", "002"):
            request = read(base / "requests" / seq / "request.json")
            observations = [o for o in request["task"]["params"]["input_artifact"]["observations"] if o.get("kind") != "frozen_material_projection"]
            rebuilt = supply._proposal_interface(policy).build_request(HERE, policy, int(seq), request["context"], observations)
            self.assertEqual(contract.encoded(rebuilt), contract.encoded(request["task"]))
        self.assertIsNone(supply._proposal_interface(policy).validate_received(HERE, policy, {}, None))
        METRICS["unbound_legacy06"] = {"requests": 2, "actual_adapter_bytes_identical": True}

    def test_malformed_optin_is_engineering_fault_no_downgrade(self):
        for invalid in (None, {}, False, {"path": "absent", "sha256": "0" * 64}):
            policy = {**self.optin(), "material_contract": invalid}
            with patch.object(legacy, "build_request") as fallback:
                with self.assertRaises(legacy.InterfaceDrift):
                    supply._proposal_interface(policy).build_request(HERE, policy, 1, self.context, self.observations)
                fallback.assert_not_called()

    def test_optin_build_sites_preserve_payload_with_mocked_material(self):
        policy = self.optin()
        for site in (s for s in route_sites() if s[2].func.id == "build_request"):
            with patch.object(material, "verified_material", return_value={"fixture_only": "NOT_REAL_COVERAGE"}), patch.object(legacy, "validator_inputs", return_value=()), patch.object(legacy, "strict_validate"):
                task = invoke_site(site, policy, self.request, self.observations, {})
            expected = projection.build_initial_material_request(policy, 1, self.context, self.observations, legacy.grammar(self.context["material_projection"]["feature_scope"]))
            self.assertEqual(task["params"]["input_artifact"], expected["params"]["input_artifact"])
            self.assertEqual(task["params"]["challenge_nonce"], expected["params"]["challenge_nonce"])
            self.assertIn(material.SCHEMA, task["params"]["research_request"])
            METRICS["mocked_material_request_transport"] = projection.request_transport_proof(task)

    def test_exact_frozen07_payloads_and_unused_diagnostics_unchanged(self):
        from datetime import datetime, timezone
        start = int(datetime(2025, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
        params = {"pair": "BTC/USDT:USDT", "timerange": "20250601-20260712",
            "strategy_file_content": "@informative('1h', candle_type='mark', fmt='mark_{column}')\ndef populate_informative_0(): pass\n",
            "informative_pairs": [{"pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark"}]}
        manifest = {"requested_window": {"start_inclusive_ms": start - 240 * 3600000}}
        for seq in ("001", "002"):
            request = read(BASE07 / "requests" / seq / "request.json")
            decision = read(BASE07 / "requests" / seq / "decision.json")
            observations = [o for o in request["task"]["params"]["input_artifact"]["observations"] if o.get("kind") != "frozen_material_projection"]
            rebuilt = projection.build_initial_material_request(self.policy, int(seq), request["context"], observations, legacy.grammar(request["context"]["material_projection"]["feature_scope"]))
            self.assertEqual(contract.encoded(rebuilt), contract.encoded(request["task"]))
            raw = (SOURCE07 / Path(decision["source_reference"]["path"]).relative_to("/opt/quant-fabric")).read_bytes()
            self.assertEqual(sha(raw), decision["source_reference"]["sha256"])
            model = json.loads(raw)["model_response"]
            before = copy.deepcopy(model)
            for site in (s for s in route_sites() if s[2].func.id == "validate_received"):
                with patch.object(material, "verified_material", return_value={"fixture_only": True}), patch.object(legacy, "validator_inputs", return_value=(dsl, params, manifest, self.policy["risk_limits"])):
                    with self.assertRaisesRegex(ValueError, decision["reason"]):
                        invoke_site(site, self.optin(), request, observations, model)
            self.assertEqual(model, before)
            METRICS.setdefault("real07", {})[seq] = {"task_bytes_identical": True,
                "raw_sha256": sha(raw), "rejection": decision["reason"],
                "scope": "exact graphs with synthetic validator parameters; no full source admission"}

    def test_policy_key_is_not_registration_or_governance_authority(self):
        self.assertNotIn("research_material_contract.py", successor.REQUIRED_SOURCES)
        with self.assertRaisesRegex(ValueError, "unsupported_operational_policy"):
            governance.verify_operational_policy(HERE, {"policy_id": "fixture-material-integration",
                "operational_allocation": {}, "material_contract": self.bindings["material_contract"]}, {}, for_admission=False)
        METRICS["authority_gap"] = "Existing finite adapter does not authorize an arbitrary R9 policy; unchanged"

    def test_hub_probe_fails_before_work_on_other_host_and_guards_writes(self):
        spec = importlib.util.spec_from_file_location("integration_probe_test", HERE / "probe_hub_integration.py")
        probe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(probe)
        with patch.object(probe.socket, "gethostname", return_value="not-cloud-hub-01"):
            with self.assertRaisesRegex(RuntimeError, "wrong_host"):
                probe.main()
        counters = {"blocked_external_attempts": 0, "blocked_write_attempts": 0}
        guard = probe.guard_for(HERE / "scratch-fixture", counters)
        for event, args in (("open", ("/opt/quant-fabric/policy.json", "w", 0)),
                            ("socket.connect", (None,)), ("subprocess.Popen", (None,))):
            with self.assertRaises(PermissionError):
                guard(event, args)
        self.assertEqual(counters, {"blocked_external_attempts": 2, "blocked_write_attempts": 1})
        METRICS["hub_probe"] = "LOCAL_GUARD_TEST_ONLY_NOT_RUN_ON_HUB"


def run():
    paths = list((HERE / "10_scripts").glob("*.py")) + [Path(__file__), D / "successor-r9/material-contract/research_material_contract.py"]
    paths += list(FROZEN.glob("*.py"))
    paths += [BASE07 / "policy.json"] + [BASE07 / "requests" / seq / name for seq in ("001", "002") for name in ("request.json", "decision.json")]
    before = {str(p): sha(p.read_bytes()) for p in paths}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(IntegrationTests))
    unchanged = before == {str(p): sha(p.read_bytes()) for p in paths}
    print(stream.getvalue())
    print(json.dumps({"status": "CANDIDATE_TEST_EVIDENCE_NOT_ACCEPTANCE", "tests": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors), "source_hashes": before,
        "protected_and_candidate_sources_unchanged": unchanged, "counters": COUNTERS, "metrics": METRICS,
        "full_observer_or_registry_invoked": False, "real_material_verifier_mocked_in_route_tests": True}, indent=2, sort_keys=True))
    return 0 if result.wasSuccessful() and unchanged and not any(COUNTERS.values()) else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--describe-fixtures"]:
        print(json.dumps(fixture_documents(), sort_keys=True, indent=2))
    else:
        raise SystemExit(run())
