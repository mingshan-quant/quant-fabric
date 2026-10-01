"""Read-only final release verification; write evidence only alongside this file."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
import zipfile

V = Path(__file__).resolve().parent
WORKER = V.parent
N = WORKER.parent
MISSION = N.parent
RELEASE = N / "publication117/worker-v117"
BASE = MISSION / "paired-readiness-20260913/publication116/worker-v116"
FROZEN = WORKER / "delivery-v1"
REAL = MISSION / "research-operating-20260913/paired/prepared/qf_research_artifact_ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131.json"
sys.dont_write_bytecode = True
sys.path.insert(0, str(RELEASE))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, sort_keys=True); handle.write("\n")


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def load_fixture(path, name, overrides):
    # Change only path bindings; preserve the original test functions/assertions.
    tree = ast.parse(path.read_bytes())
    tree.body = [node for node in tree.body if not (
        isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in overrides for t in node.targets))]
    mod = types.ModuleType(name)
    mod.__dict__.update(overrides, __file__=str(path))
    sys.modules[name] = mod
    exec(compile(tree, str(path), "exec"), mod.__dict__)
    return mod


def version(raw):
    return next(n.value.value for n in ast.parse(raw).body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets))


def main():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    paths = [*sorted(p for p in RELEASE.rglob("*") if p.is_file()),
             *sorted(p for p in BASE.rglob("*") if p.is_file()),
             *sorted(p for p in FROZEN.rglob("*") if p.is_file()),
             N / "initial-p0.json", N / "originals/paired_planned_task_20260913.json", REAL,
             N / "hub/candidate/10_scripts/paired_research_contract.py"]
    before = {str(p): {"sha256": sha(p.read_bytes()), "size_bytes": p.stat().st_size} for p in paths}
    save(V / ("inputs-before-" + stamp + ".json"), before)
    alias = V / "candidate"
    if not alias.is_symlink():
        alias.symlink_to(RELEASE, target_is_directory=True)
    assert alias.resolve() == RELEASE.resolve()
    W = load(RELEASE / "qf_paired_worker.py", "qf_paired_worker")
    release_raw = (RELEASE / "local_worker_client.py").read_bytes()
    assert version(release_raw) == "1.1.23.117"
    assert (RELEASE / "qf_paired_worker.py").read_bytes() == (FROZEN / "candidate/qf_paired_worker.py").read_bytes()
    assert release_raw == (FROZEN / "candidate/local_worker_client.py").read_bytes().replace(
        b'VERSION = "1.1.23.116"', b'VERSION = "1.1.23.117"', 1)
    manifest_path = RELEASE / "local-worker-client_windows_v1_v117_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    base_manifest = json.loads((BASE / "local-worker-client_windows_v1_v116_manifest.json").read_bytes())
    members = {x["path"]: x["sha256"] for x in manifest["files"]}
    old_members = {x["path"]: x["sha256"] for x in base_manifest["files"]}
    assert len(members) == len(manifest["files"]) == 26 and set(members) == set(old_members)
    assert set(p.name for p in RELEASE.iterdir()) == set(members) | {
        "CAS_RECEIPT.json", "local-worker-client_windows_v1_v117.zip", manifest_path.name}
    for name, expected in members.items():
        assert sha((RELEASE / name).read_bytes()) == expected
        assert sha((BASE / name).read_bytes()) == old_members[name]
    changed = sorted(name for name in members if members[name] != old_members[name])
    assert changed == ["local_worker_client.py", "qf_paired_worker.py"]
    archive = RELEASE / "local-worker-client_windows_v1_v117.zip"
    assert sha(archive.read_bytes()) == manifest["zip_sha256"] == manifest["package_hash"]
    with zipfile.ZipFile(archive) as z:
        assert len(z.infolist()) == 26 and set(z.namelist()) == set(members)
        for name, expected in members.items():
            assert sha(z.read(name)) == expected
    hub = load(N / "hub/candidate/10_scripts/paired_research_contract.py", "read_only_hub_contract")
    identity = {"version": "1.1.23.117", "source_hash": manifest["source_hash"],
                "package_hash": manifest["package_hash"], "manifest_identity_hash": hub.digest(manifest)}
    assert sha(release_raw) == identity["source_hash"]
    P = load_fixture(FROZEN / "test_live_preflight.py", "test_live_preflight", {
        "HERE": V, "N": N, "MISSION": MISSION, "FROZEN": RELEASE, "REAL": REAL})
    assert P.W is W and Path(W.__file__).resolve() == RELEASE / "qf_paired_worker.py"
    setup = P.LivePreflightTests.setUp
    def actual_release_setup(self):
        setup(self)
        self.identity.clear()
        self.identity.update(identity)
        self.task["params"]["require_cashflow_worker_identity"] = dict(identity)
        self.worker._runtime_source_hash = identity["source_hash"]
    P.LivePreflightTests.setUp = actual_release_setup
    focused_rc = P.main()
    L = load_fixture(FROZEN / "test_legacy_scoped.py", "release_legacy_scoped", {"HERE": V})
    assert L.P is P and L.mod.W is W
    legacy_rc = L.main()

    initial = json.loads((N / "initial-p0.json").read_bytes())
    planned = json.loads((N / "originals/paired_planned_task_20260913.json").read_bytes())[0]
    rows = [r for r in initial["records"] if r["ledger"].endswith("tasks.jsonl")
            and r["record"].get("task_id") == planned["task_id"]]
    original = rows[-1]["record"]
    assert original["status"] == "failed" and original["params"] == planned["params"]
    assert original["required_capabilities"] == [W.CAPABILITY]
    marker = {"schema": W.PREFLIGHT_SCHEMA, "original_task_id": original["task_id"],
        "original_params_sha256": hub.digest(original["params"]),
        "original_claim_id": original["claim_id"], "original_worker_generation": original["worker_generation"],
        "original_worker_identity": original["params"]["require_cashflow_worker_identity"],
        "economic_execution_forbidden": True, "max_seconds": 120}
    probe = {k: copy.deepcopy(planned[k]) for k in (
        "task_id", "task_type", "target_node", "params", "required_capabilities", "require_worker_version")}
    probe.update(task_id=hub.live_preflight_id(original["task_id"], original["claim_id"], identity),
                 require_worker_version="V1.1.23.117", task_risk_class="RESEARCH_EXECUTION")
    probe["required_capabilities"] = sorted(set(original["required_capabilities"]) | {W.PREFLIGHT_CAPABILITY})
    probe["params"].update(paired_live_preflight=marker, require_cashflow_worker_identity=identity)
    assert set(marker) == hub.PREFLIGHT_KEYS
    assert probe["task_id"] == "paired-live-preflight-" + W.sha(W.canonical_bytes([
        original["task_id"], original["claim_id"], identity]))[:40]
    assert hub.digest(original["params"]) == W.sha(W.canonical_bytes(original["params"]))
    assert W.validate_live_preflight_contract(probe, "https://47.239.19.85:18080") == probe["params"]
    hub.contract(probe)
    assert probe["params"]["timeout_seconds"] == probe["params"]["paired_execution_contract"]["max_seconds"] == 1800
    cap_worker = P.original_methods(release_raw, {"capabilities"}, version(release_raw))()
    cap_worker._verified_release_manifest_runtime_capabilities = lambda: manifest["runtime_capabilities"]
    caps = cap_worker.capabilities()
    assert set(probe["required_capabilities"]) <= set(caps) & set(manifest["capabilities"])
    assert set(manifest["capabilities"]) - set(base_manifest["capabilities"]) == {W.PREFLIGHT_CAPABILITY}
    assert not set(base_manifest["capabilities"]) - set(manifest["capabilities"])
    compatibility = {"status": "PASS", "original_task_id": original["task_id"], "original_commit": rows[-1]["commit"],
        "original_required_capabilities": original["required_capabilities"],
        "new_required_capabilities": probe["required_capabilities"], "stable_task_id": probe["task_id"],
        "marker_keys": sorted(marker), "original_claim_id": marker["original_claim_id"],
        "original_params_sha256": marker["original_params_sha256"], "actual_release_identity": identity,
        "unchanged_economic_timeout": 1800, "preflight_bound": 120, "risk_class": "RESEARCH_EXECUTION",
        "Worker_pure_grammar": "PASS", "Hub_pure_contract": "PASS", "original_P0_cutoff": initial["at"],
        "actual_client_capabilities": caps, "manifest_added_capabilities": [W.PREFLIGHT_CAPABILITY],
        "note": "Stable ID and exact8 marker compatible for117/current original. Worker requires exact117+2caps; broader future Hub schema requires a future compatibility decision.",
        "canonical_admission_exercised": False, "production_task_created": False}
    save(V / ("compatibility-" + stamp + ".json"), compatibility)
    after = {str(p): {"sha256": sha(p.read_bytes()), "size_bytes": p.stat().st_size} for p in paths}
    save(V / ("inputs-after-" + stamp + ".json"), after)
    unchanged = before == after
    assert unchanged
    report = {"schema": "qf_release117_builder_reverification_v1", "at": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if focused_rc == legacy_rc == 0 else "FAIL", "focused_tests": 25, "legacy_tests": 7,
        "test_source": "UNMODIFIED_FROZEN_TEST_ASSERTIONS", "fixture_adaptation": [
            "Redirect all package paths/imports/AST client extraction to actual final worker-v117",
            "Replace fixture a/b/c runtime pins with actual final manifest identity in setup",
            "Keep all temporary files and reports under release117-verification"],
        "manifest_sha256": sha(manifest_path.read_bytes()), "archive_sha256": sha(archive.read_bytes()),
        "loaded_receiver_sha256": sha((RELEASE / "qf_paired_worker.py").read_bytes()),
        "actual_client_source_sha256": sha(release_raw), "actual_client_version": version(release_raw),
        "archive_members": members, "base_members": old_members, "changed_members": changed,
        "unchanged_members": 24, "added_members": [], "removed_members": [], "undeclared_changes": [],
        "all_sources_rehashed_unchanged": unchanged, "compatibility": compatibility,
        "GET_and_upload": "ACTUAL_IMPLEMENTATIONS_WITH_INERT_ENDPOINT_FIXTURES",
        "real73": "QUALITY_ONLY", "synthetic_legacy": "ISOLATED_REAL_CLI_NOT_ECONOMIC_TRIAL",
        "production_dispatch": False, "Hub_writes": False, "windows_execution_proven": False,
        "formal_acceptance": False}
    report_path = V / ("release117-verification-" + stamp + ".json")
    save(report_path, report)
    artifacts = {str(p.relative_to(V)): {"sha256": sha(p.read_bytes()), "bytes": p.stat().st_size}
                 for p in sorted(V.iterdir()) if p.is_file()}
    receipt = {"schema": "qf_staged_release117_verification_receipt_v1", "status": report["status"],
        "report": str(report_path), "report_sha256": sha(report_path.read_bytes()), "artifacts": artifacts,
        "recipient": "Main", "transport": "EXISTING_SHARED_MAC_WORKSPACE", "Hub_receipt_claimed": False,
        "release_unchanged": unchanged, "tests": 32, "compatibility": "PASS", "changed_members": changed}
    receipt_path = V / ("receipt-" + stamp + ".json")
    save(receipt_path, receipt)
    print(json.dumps({"status": report["status"], "tests": 32, "report": str(report_path),
        "report_sha256": receipt["report_sha256"], "receipt": str(receipt_path),
        "receipt_sha256": sha(receipt_path.read_bytes()), "stable_task_id": probe["task_id"],
        "changed_members": changed}, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
