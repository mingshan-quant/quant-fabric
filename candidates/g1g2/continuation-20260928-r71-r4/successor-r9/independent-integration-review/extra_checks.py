"""Bounded local review probes. No production, network, observer or registry."""
import builtins
import difflib
import importlib.util
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent / "integration-candidate"
spec = importlib.util.spec_from_file_location("retained_integration_tests", CANDIDATE / "test_integration.py")
retained = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = retained
spec.loader.exec_module(retained)  # Installs its read-only/network/subprocess guard.

case = retained.IntegrationTests()
case.setUp()
checks = []
paths = [p for p in CANDIDATE.rglob("*") if p.is_file()]
before = {str(p): retained.sha(p.read_bytes()) for p in paths}


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    checks.append(name)


def rejects(site, policy, expected):
    with patch.object(retained.legacy, "build_request") as legacy_build, patch.object(retained.legacy, "validate_received") as legacy_receive, patch.object(retained.reopen, "verify_initial_context") as material_boundary:
        try:
            retained.invoke_site(site, policy, case.request, case.observations, {"abstain": True})
        except expected as exc:
            check("rejected line " + str(site[2].lineno) + ": " + str(exc)[:180], True)
        else:
            raise AssertionError("accepted malformed or stale binding")
        check("no legacy fallback or material evaluation", not legacy_build.called and not legacy_receive.called and not material_boundary.called)


sites = retained.route_sites()
check("four retained consumers", len(sites) == 4)
for value in (None, False, {}, [], "", 0, {"path": "absent", "sha256": "0" * 64}):
    for site in sites:
        rejects(site, {**case.optin(), "material_contract": value}, retained.legacy.InterfaceDrift)

for site in sites:
    rejects(site, {**case.optin(), "material_contract": {
        "path": "fixtures/interface.json", "sha256": case.bindings["proposal_interface"]["sha256"]}},
        retained.legacy.InterfaceDrift)

original_import = builtins.__import__
def deny_material(name, *args, **kwargs):
    if name == "research_material_contract":
        raise ImportError("review_missing_material_module")
    return original_import(name, *args, **kwargs)

with patch("builtins.__import__", side_effect=deny_material):
    for site in sites:
        rejects(site, case.optin(), ImportError)

for site in sites:
    policy = case.optin()
    policy["proposal_interface"] = {
        "path": "fixtures/frozen-interface.json",
        "sha256": retained.sha((CANDIDATE / "fixtures/frozen-interface.json").read_bytes())}
    rejects(site, policy, retained.legacy.InterfaceDrift)

manifest = retained.read(CANDIDATE / "source-manifest.json")
for row in manifest["source_rows"]:
    check("candidate hash: " + row["name"], retained.sha((CANDIDATE / row["candidate_path"]).read_bytes()) == row["candidate_sha256"])
check("retained test hash", retained.sha((CANDIDATE / "test_integration.py").read_bytes()) == manifest["tests"]["source_sha256"])
check("probe hash", retained.sha((CANDIDATE / "probe_hub_integration.py").read_bytes()) == manifest["hub_probe"]["source_sha256"])
original = (retained.FROZEN / "research_development_supply.py").read_text().splitlines(keepends=True)
candidate = Path(retained.supply.__file__).read_text().splitlines(keepends=True)
expected_patch = "".join(difflib.unified_diff(original, candidate,
    fromfile="a/10_scripts/research_development_supply.py",
    tofile="b/10_scripts/research_development_supply.py"))
recorded_patch = (CANDIDATE / "supply-routing.patch").read_text()
def edits(diff):
    return [line for line in diff.splitlines() if line[:1] in {"+", "-"}
            and not line.startswith(("+++", "---")) and line[1:].strip()]
check("same nonblank edits; blank-line hunk alignment may differ", edits(expected_patch) == edits(recorded_patch))
check("recorded patch hash", retained.sha((CANDIDATE / "supply-routing.patch").read_bytes()) == manifest["patch"]["sha256"])
plus = sum(line.startswith("+") and not line.startswith("+++") for line in expected_patch.splitlines())
minus = sum(line.startswith("-") and not line.startswith("---") for line in expected_patch.splitlines())
check("13 added 4 removed", (plus, minus) == (13, 4))
check("all candidate bytes unchanged", before == {str(p): retained.sha(p.read_bytes()) for p in paths})
check("guard counters zero", not any(retained.COUNTERS.values()))
print(json.dumps({
    "scope": "INDEPENDENT_INCREMENT_REVIEW_NOT_ACCEPTANCE",
    "negative_route_cases": 40, "checks_passed": len(checks), "checks": checks,
    "candidate_hashes": before, "counters": retained.COUNTERS,
    "no_full_observer_or_hub_probe_run": True,
    "material_boundary_was_not_reached_in_negative_cases": True,
    "candidate_unchanged": True}, ensure_ascii=False, indent=2))
