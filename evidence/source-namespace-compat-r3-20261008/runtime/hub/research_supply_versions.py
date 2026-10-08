"""Finite compatibility boundary: retired 07 display, explicit new R9 identity.

No version selector, admission authority, registration, or history mutation.
Historical display proves retained bytes, not live source qualification.
"""
import importlib
import json
from pathlib import Path, PurePosixPath

from research_development_supply_contract import digest, sha

POLICY_ID = "economic-loop-c01-governed-successor-07"
POLICY_PATH = "11_packages/research_supply/" + POLICY_ID + "/policy.json"
POLICY_SHA = "7b50c3dc83e1cb8ff8ac1425a2e27a5696f664e9f0d36cc0ec43a9e3c7f379bc"
POLICY_DIGEST = "94cbd4de0190697194fc3f6205e4d3cb74f3009e1beccbfe9ad6f8e6577ca069"
REGISTRY = "09_configs/research_programs_v1.json"
CUSTODY = "10_versions/research_supply/frozen07"
KEY = "consumer_version"
SCHEMA = "research_supply_consumer_version_v1"
VERSION = "r21-scoped-layout-correction-and-arithmetic-identity"
RECORD_PINS = (
    ("a43eae94ac6cc12d7ec93c4cfe596fb579ab09b4ef575bf231c32fa135072373",
     "d333f72a7ad6c317a734787c3918c1416ad482aff393908acd4015d6c2bd6104"),
    ("80521cabb1d250c54db931e4a2ab728ea52f19285282376cac3f7e1d7d5bc07f",
     "265f9fa9655a51fc895a5b39e765b37c16c616ab9ff52a050c56b1754a70d8fb"),
)
OLD_SOURCES = (
    "deterministic_hypothesis_dsl.py", "research_development_governance.py",
    "research_development_material_reopen.py", "research_development_materializer.py",
    "research_development_operational_allocation.py", "research_development_successor07.py",
    "research_development_supply.py", "research_development_supply_contract.py",
    "research_material_projection.py", "research_proposal_interface.py",
)
CURRENT_SOURCES = tuple(sorted(OLD_SOURCES + (
    "research_proposal_layout_resume.py", "research_proposal_layout_derivation.py",
    "fresh_behavior_identity.py",
    "research_material_contract.py", "research_supply_versions.py",
    "research_development_finite_allocation.py", "research_proposal_abstention.py",
    "research_proposal_rejection.py", "research_supply_migration.py",
    "research_consumer_bootstrap.py")))


class VersionDrift(RuntimeError):
    """Infrastructure/custody fault, never a chargeable model rejection."""


def require(ok, reason):
    if not ok:
        raise VersionDrift("supply_version:" + reason)


def raw_file(path, limit=1048576):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path and path.is_file(), "physical_file:" + str(path))
    require(path.stat().st_size <= limit, "file_bound")
    raw = path.read_bytes()
    require(len(raw) <= limit, "file_bound")
    return raw


def reference(root, ref):
    require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}, "reference_shape")
    rel = PurePosixPath(ref["path"])
    require(not rel.is_absolute() and rel.parts and all(x not in {".", ".."} for x in rel.parts), "reference_path")
    raw = raw_file(Path(root) / rel)
    require(sha(raw) == ref["sha256"], "reference_hash:" + str(rel))
    return json.loads(raw)


def consumer_descriptor(root, *, source_root=None):
    """Pure descriptor construction; an explicit source tree grants no use.

    Runtime verify_current authenticates the namespace separately via migration.
    Default callers retain the exact canonical20 descriptor behavior.
    """
    root = Path(root)
    sources = root / "10_scripts" if source_root is None else Path(source_root)
    if source_root is not None:
        require(root.is_absolute() and root.resolve() == root and sources.is_absolute()
                and sources.resolve() == sources and sources.is_dir()
                and root / "04_reports" in sources.parents, "descriptor_source_root")
    return {"schema_version": SCHEMA, "version": VERSION,
            "retired07": "HISTORICAL_DISPLAY_ONLY_NO_ADMISSION_OR_FALLBACK",
            "sources": [{"path": "10_scripts/" + name,
                         "sha256": sha(raw_file(sources / name))}
                        for name in CURRENT_SOURCES]}


def verify_current(root, policy):
    require(policy.get("policy_id") != POLICY_ID, "retired07_no_live_use")
    require("material_contract" in policy and KEY in policy, "explicit_material_and_consumer_binding_required")
    from research_supply_migration import descriptor_binding, namespace_loaded
    spec, namespace = descriptor_binding(root, policy, KEY)
    require(spec == consumer_descriptor(root,
            source_root=namespace['source_root'] if namespace is not None else None),
            "current_disk_identity")
    if namespace is not None:
        namespace_loaded(root, namespace)
        return spec
    for row in spec["sources"]:
        module = importlib.import_module(Path(row["path"]).stem)
        require(sha(raw_file(Path(module.__file__))) == row["sha256"],
                "current_loaded_identity:" + Path(row["path"]).name)
    return spec


def require_live_policy(root, policy):
    require(policy.get("policy_id") != POLICY_ID, "retired07_no_live_use")
    if "material_contract" in policy or KEY in policy:
        verify_current(root, policy)


def reject_retired_task(task):
    params = task.get("params") or {}
    require(not str(task.get("task_id", "")).startswith(POLICY_ID + "-idea-")
            and params.get("supply_policy_sha256") != POLICY_DIGEST,
            "retired07_replay_only")


def settled07_records(root):
    """Exact two downloaded settlements; no current-policy or quota inference."""
    root = Path(root)
    policy = reference(root, {"path": POLICY_PATH, "sha256": POLICY_SHA})
    require(digest(policy) == POLICY_DIGEST and policy["budget"]["max_proposals"] == 2,
            "terminal_policy_identity")
    base = root / Path(POLICY_PATH).parent / "requests"
    require(base.resolve() == base and sorted(p.name for p in base.iterdir()) == ["001", "002"],
            "terminal_round_set")
    rows = []
    for seq, pins in enumerate(RECORD_PINS, 1):
        directory = base / str(seq).zfill(3)
        # A pending publication is not a harmless terminal proposal.
        require(sorted(p.name for p in directory.iterdir()) == ["decision.json", "request.json"],
                "terminal_unexpected_artifact")
        request, decision = [reference(root, {"path": str((directory / name).relative_to(root)), "sha256": pin})
                             for name, pin in zip(("request.json", "decision.json"), pins)]
        task_id = POLICY_ID + "-idea-" + str(seq).zfill(2)
        require(request["policy_sha256"] == POLICY_DIGEST
                and request["context_sha256"] == digest(request["context"])
                and request["task"]["task_id"] == task_id
                and request["task"]["params"]["supply_policy_sha256"] == POLICY_DIGEST
                and decision["status"] == "PROPOSAL_REJECTED", "terminal_request_identity")
        source = decision["source_reference"]
        require(source["task_id"] == task_id and source["economic_evidence"] is False,
                "terminal_source_identity")
        # Absolute source provenance is retained, never rewritten in the record.
        rel = str(Path(source["path"]).relative_to("/opt/quant-fabric"))
        raw = reference(root, {"path": rel, "sha256": source["sha256"]})
        raw = raw.get("evidence", raw)
        require(raw["input_artifact"] == request["task"]["params"]["input_artifact"],
                "terminal_raw_binding")
        rows.append((request, decision, raw))
    return policy, rows


def snapshot_sources(snapshot, manifest_sha=None):
    """Small code-only custody; no archives, databases, caches or symlinks."""
    snapshot = Path(snapshot)
    raw = raw_file(snapshot / "snapshot.json")
    if manifest_sha is not None:
        require(sha(raw) == manifest_sha, "snapshot_manifest_pin")
    spec = json.loads(raw)
    require(set(spec) == {"schema_version", "sources"}
            and spec["schema_version"] == "research_supply_code_snapshot_v1", "snapshot_schema")
    sources = spec["sources"]
    require(isinstance(sources, list) and 10 <= len(sources) <= 512, "snapshot_source_bound")
    names, total = set(), 0
    for ref in sources:
        rel = PurePosixPath(ref["path"])
        require(len(rel.parts) == 2 and rel.parts[0] == "10_scripts"
                and rel.suffix == ".py" and rel.stem.isidentifier() and rel.name not in names,
                "snapshot_code_only")
        names.add(rel.name)
        data = raw_file(snapshot / rel, 524288)
        require(sha(data) == ref["sha256"], "snapshot_source_hash:" + rel.name)
        total += len(data)
    require(total <= 16777216 and set(OLD_SOURCES) <= names, "snapshot_closure_bound")
    require({p.name for p in (snapshot / "10_scripts").iterdir()} == names, "snapshot_unmanifested_file")
    return spec


def verify_terminal_custody(root, policy):
    snapshot = Path(root) / CUSTODY
    spec = snapshot_sources(snapshot)
    pins = {Path(row["path"]).name: row["sha256"] for row in spec["sources"]}
    qualified = reference(root, policy["operational_allocation"]["qualification_reference"])
    require(set(qualified["source_pins"]) == set(OLD_SOURCES), "old_qualified_source_set")
    require(all(pins.get(name) == pin for name, pin in qualified["source_pins"].items()),
            "old_qualified_source_identity")
    interface = reference(root, policy["proposal_interface"])
    require(all(pins.get(Path(row["path"]).name) == row["sha256"] for row in interface["sources"]),
            "old_interface_source_identity")
    return {"snapshot_sha256": sha(raw_file(snapshot / "snapshot.json")),
            "proposal_interface": policy["proposal_interface"],
            "qualification_reference": policy["operational_allocation"]["qualification_reference"]}


def terminal_if_current(root):
    registry = json.loads(raw_file(Path(root) / REGISTRY))
    current = registry.get("development_supply") or {}
    if current.get("enabled") is not True:
        return None
    policy = reference(root, {k: current[k] for k in ("path", "sha256")})
    if policy.get("policy_id") != POLICY_ID:
        return None
    require(current["path"] == POLICY_PATH and current["sha256"] == POLICY_SHA,
            "terminal_pointer_identity")
    policy, rows = settled07_records(root)
    custody = verify_terminal_custody(root, policy)
    tokens = sum(row[1]["source_reference"]["usage"]["total_tokens"] for row in rows)
    return policy, {"status": "WAIT_BOUNDED_ALLOCATION_REVIEW", "proposal_reserved": 2,
        "programs_published": 0, "model_calls_consumed": 2, "total_tokens": tokens,
        "no_refund_or_automatic_budget_refill": True, "historical_consumer": custody,
        "scope": "EXACT_SETTLED07_RECORDS_AND_CODE_CUSTODY_NOT_LIVE_QUALIFICATION",
        "economic_result": None, "canonical_task_absence": "NOT_ASSERTED_BY_DISPLAY",
        "admission_allowed": False, "old_active_fallback": False}
