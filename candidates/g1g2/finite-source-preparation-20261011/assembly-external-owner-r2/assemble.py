"""Main-local parameter binding around the unchanged original finite builder."""
import argparse
import ast
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import types
import zipfile

HERE = Path(__file__).resolve().parent
PREP = HERE.parent
BASE = PREP.parent
OLD = PREP / "assembly-request-r2/assemble_local.py"
OLD_SHA = "e0ccc6a5e821c23c687b086088a25e1bc2fefd752a9e5f17a3f9a576a9df460a"
REQ = BASE / "cloud-finite-supply-request-r2/closure"
BUILDER = REQ / "candidate/supply/research_finite_supply.py"
BUILDER_SHA = "3014c8a893caba1ab94d272a8f725f24b9850cfba24832ed89fe235200cc8817"
PRODUCER = REQ / "candidate/supply/create_parentless_materialization_requests.py"
PRODUCER_SHA = "0632891b5094ea6d8bb17c965d69c4949ccb3035c9d0991be880dc795d25588e"
PROFILE_VALIDATOR = BASE / "cloud-RUN-role-profile-r1/closure/candidate/runtime/research_run_profile.py"
PROFILE_VALIDATOR_SHA = "a270809025720dedf0830520d525faf317325ee9647a6c4dd1e8289951f525bb"
OWNER = REQ / "metadata/finite-supply-r1/parentless-source-request-r1/04_reports/finite-source3-parentless/owner-source.txt"
CATALOG = REQ / "metadata/finite-supply-r1/actual-source-catalog/source-catalog.json"
_LEGACY = None
DENIALS = []


def need(ok, code):
    if not ok:
        raise ValueError(code)


def legacy():
    global _LEGACY
    if _LEGACY is None:
        need(OLD.resolve(strict=True) == OLD, "legacy_alias")
        raw = OLD.read_bytes()
        need(hashlib.sha256(raw).hexdigest() == OLD_SHA, "legacy_pin")
        m = types.ModuleType("_exact_legacy_assembly_helpers")
        m.__file__ = str(OLD)
        exec(compile(raw, str(OLD), "exec"), m.__dict__)
        _LEGACY = m
    return _LEGACY


def local_ref(path, pin=None, maximum=16777216):
    path = Path(path)
    need(path.is_absolute() and ".." not in path.parts, "absolute_physical_input")
    body = legacy().read(path, pin, maximum)
    return {"path": str(path), "sha256": legacy().sha(body), "bytes": len(body)}, body


def read_ref(value, maximum=16777216):
    need(type(value) is dict and set(value) == {"path", "sha256", "bytes"}, "local_reference_shape")
    ref, body = local_ref(Path(value["path"]), value["sha256"], maximum)
    need(ref == value, "local_reference_size")
    return body


def relative(value):
    need(type(value) is str and value and "\\" not in value and
         not PurePosixPath(value).is_absolute() and
         all(p not in {"", ".", ".."} for p in value.split("/")), "root_relative_path")
    return value


def worker_binding(manifest_path, manifest_sha, package_path, package_sha):
    mref, mraw = local_ref(manifest_path, manifest_sha, 8388608)
    manifest = json.loads(mraw)
    worker = legacy().manifest_identity(manifest)
    pref, praw = local_ref(package_path, package_sha, 33554432)
    need(worker["package_hash"] == package_sha == pref["sha256"], "worker_package_binding")
    rows = {x["path"]: x for x in manifest["files"]}
    need(1 <= len(rows) <= 512, "worker_member_bound")
    for name in rows:
        relative(name)
    with zipfile.ZipFile(io.BytesIO(praw)) as z:
        names = z.namelist()
        need(len(names) == len(set(names)) == len(rows) and set(names) == set(rows), "worker_member_set")
        need(len({n.casefold() for n in names}) == len(names), "worker_case_alias")
        need(sum(i.file_size for i in z.infolist()) <= 67108864, "worker_total_bound")
        bodies = {}
        for name, row in rows.items():
            info = z.getinfo(name)
            need(not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16)
                 and 0 <= info.file_size <= 2097152, "worker_member_type_or_bound")
            body = z.read(name)
            need(len(body) == row["size_bytes"] and legacy().sha(body) == row["sha256"],
                 "worker_member_pin:" + name)
            if name in {"local_worker_client.py", "VERSION"}:
                bodies[name] = body
        if "VERSION" in bodies:
            need(bodies["VERSION"].decode().strip().lstrip("Vv") == worker["version"], "worker_VERSION")
        tree = ast.parse(bodies["local_worker_client.py"])
        versions = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets)]
        need(len(versions) == 1 and versions[0].lstrip("Vv") == worker["version"], "worker_source_VERSION")
    return {"worker_identity": worker, "manifest": mref, "package": pref, "member_count": len(rows),
            "observed_source_members": {n: rows[n]["sha256"] for n in sorted(rows)
             if n.startswith(("qf_deterministic_", "qf_d_", "qf_research_d_", "qf_ram_"))
             or n in {"qf_freqtrade_cost_consumer.py", "qf_windows_job_launch.py"}},
            "native_generation": "NOT_READ_OR_REQUIRED_FOR_OFFLINE_ASSEMBLY"}


def scope_binding(path, pin):
    source_ref, raw = local_ref(path, pin, 131072)
    value = json.loads(raw)
    fields = {"schema_version", "profile", "assembly_root", "profile_target",
              "issuer_entry", "issuer_python", "consumer_owners"}
    external = value.get("schema_version") == "main_finite_assembly_scope_sources_v2"
    need(set(value) == fields | ({"external_entrypoint_scope"} if external else set()) and
         value["schema_version"] in {"main_finite_assembly_scope_sources_v1",
                                      "main_finite_assembly_scope_sources_v2"}, "scope_sources_fields")
    profile = json.loads(read_ref(value["profile"], 131072))
    root = Path(value["assembly_root"])
    need(root.is_absolute() and root.resolve(strict=True) == root and ".." not in root.parts,
         "scope_assembly_root")
    validator = legacy().load_module(PROFILE_VALIDATOR, PROFILE_VALIDATOR_SHA)
    directory, pins = validator.verify(root, profile, profile["profiles"]["control"], loaded=False)
    need(relative(value["profile_target"]) ==
         str(PurePosixPath(profile["source_directory"]).parent / "profile.json"), "profile_target")
    need(value["issuer_entry"] == {
        "path": profile["source_directory"] + "/research_deterministic_grant.py",
        "sha256": pins["research_deterministic_grant.py"]}, "issuer_source_binding")
    python = value["issuer_python"]
    need(set(python) == {"path", "sha256"} and
         re.fullmatch("[0-9a-f]{64}", python["sha256"]), "issuer_python_reference")
    relative(python["path"])
    owners = value["consumer_owners"]
    need(set(owners) == {"main", "observer_candidate_bridge"}, "consumer_owner_set")
    entrypoints = None
    if external:
        bound = value["external_entrypoint_scope"]
        need(type(bound) is dict and set(bound) == {"source", "target"}, "external_scope_reference")
        relative(bound["target"])
        envelope = json.loads(read_ref(bound["source"], 131072))
        need(type(envelope) is dict and
             set(envelope) == {"schema_version", "entrypoints", "import_modules"} and
             envelope["schema_version"] == "research_consumer_owner_scope_v1" and
             type(envelope["entrypoints"]) is dict and
             type(envelope["import_modules"]) is dict, "external_scope_fields")
        entrypoints = envelope["entrypoints"]
        for target, digest in entrypoints.items():
            need(type(target) is str and target.startswith("/opt/quant-fabric/"),
                 "external_scope_target")
            relative(target[len("/opt/quant-fabric/"):])
            need(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest),
                 "external_scope_digest")
    for name, owner in owners.items():
        need(set(owner) == {"source", "target"}, "consumer_owner_fields")
        read_ref(owner["source"], 1048576)
        relative(owner["target"])
        if name == "observer_candidate_bridge":
            need(owner["source"]["sha256"] == pins["observer_candidate_bridge.py"],
                 "observer_profile_binding")
            if external:
                need(entrypoints.get("/opt/quant-fabric/" + owner["target"]) ==
                     owner["source"]["sha256"], "observer_external_entry_binding")
            else:
                need(owner["target"] == profile["source_directory"] + "/observer_candidate_bridge.py"
                     and Path(owner["source"]["path"]) == directory / "observer_candidate_bridge.py",
                     "observer_profile_binding")
    return {"reference": source_ref, "profile": value["profile"], "profile_target": value["profile_target"],
            "runtime_source_directory": profile["source_directory"],
            "source_pins": profile["profiles"]["control"], "source_count": len(pins),
            "issuer_entry": value["issuer_entry"], "issuer_python": python,
            "consumer_owners": {n: {"path": v["target"], "sha256": v["source"]["sha256"]}
                                for n, v in owners.items()},
            "native_installation": "NOT_INFERRED_FROM_SOURCE_REFS"}


def window(start, end, *, now=None):
    need(start is not None and end is not None, "explicit_window_required")
    try:
        a = datetime.fromisoformat(start.replace("Z", "+00:00"))
        b = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ValueError("timezone_aware_window_required") from None
    need(a.tzinfo is not None and b.tzinfo is not None, "timezone_aware_window_required")
    need(0 < (b-a).total_seconds() <= 10800, "finite_window_bound")
    need(b > (now or datetime.now(timezone.utc)), "expired_window_no_renewal")
    return {"not_before": start, "expires_at": end}


def output_path(path):
    path = Path(path)
    need(path.is_absolute() and ".." not in path.parts and path.parent == HERE, "local_output_scope")
    need(path.parent.resolve(strict=True) == HERE and not path.exists() and not path.is_symlink(),
         "create_only_output")
    return path


def source_inputs():
    old = legacy()
    supply = old.load_module(BUILDER, BUILDER_SHA)
    generator = old.load_module(PRODUCER, PRODUCER_SHA)
    inherited = json.loads(old.read(PREP / "prepared-r1/INPUT_BINDINGS.json",
                                   "c3910b86ae8eef99f67036d6df16e6818813bd3d12b2d00d693242675f559b29"))
    template = copy.deepcopy(inherited["template"])
    template["dsl_source"] = old.ref(REQ / "candidate/supply/source/deterministic_hypothesis_dsl.py")
    for ref in template.values():
        read_ref(ref, 33554432)
    old_task = json.loads(read_ref(template["task"]))
    need(old_task["params"]["freqtrade_version"] == "2026.8", "preserved_FT2026_8_template")
    catalog_ref = old.ref(CATALOG)
    need(catalog_ref["sha256"] == generator.CATALOG_SHA, "retained_catalog")
    catalog = json.loads(read_ref(catalog_ref))
    plan = generator.finite_plan(catalog)
    need(plan["totals"] == {"max_executions": 3, "max_worker_seconds": 5400,
         "sum_output_reservations_bytes": 402653184, "max_concurrent_executions": 1}, "finite_caps")
    return supply, generator, inherited, template, old_task, catalog_ref, catalog, plan


def reference_closure(root, receipt, generated_root, generated, worker, scope, cost, supply):
    old = legacy()
    need(len(receipt["files"]) == 39 and len(receipt["materializations"]) == 3, "material_count")
    refs = {}
    for row in receipt["files"]:
        relative(row["path"])
        ref, _ = local_ref(root / row["path"], row["sha256"])
        need(ref["bytes"] == row["bytes"] and row["path"] not in refs, "material_receipt")
        refs[row["path"]] = {"path": row["path"], "sha256": row["sha256"]}
    plan = json.loads(old.read(root / receipt["epoch_plan"]["path"], receipt["epoch_plan"]["sha256"]))
    need(len(plan["epochs"]) == 1, "one_epoch")
    for item in plan["epochs"][0]["catalog"]:
        for ref in [item["program"], *item["dependencies"], *item["execution_inputs"].values()]:
            need(refs.get(ref["path"]) == ref, "catalog_reference_closure")
    baseline = json.loads(old.read(PREP / "family-and-rebind-r1/prepared-r1/MIGRATION_PLAN.json",
                          "c925472ea93d8131b70a96a721bc568d08e5f72bc273ddc35b6ce48f92a772b6"))
    invariants = {x["research_semantic_sha256"]: x for x in baseline["baseline_invariants"]}
    tasks = []
    for row in receipt["materializations"]:
        task = json.loads(old.read(root / row["final_task"]["path"], row["final_task"]["sha256"]))
        program = json.loads(old.read(root / row["final_program"]["path"], row["final_program"]["sha256"]))
        p = task["params"]
        need(p["require_cashflow_worker_identity"] == worker and
             p["require_worker_version"] == task["require_worker_version"] == worker["version"],
             "task_worker_identity")
        need(program["cost_model"] == cost and p["freqtrade_version"] == "2026.8",
             "economic_contract_changed")
        original = row["original_materialization"]
        invariant = invariants[original["research_semantic_sha256"]]
        need(original["source"]["sha256"] == invariant["strategy_file_sha256"], "strategy_changed")
        engine_ref = p["deterministic_execution_inputs"]["engine"]
        engine = json.loads(old.read(root / engine_ref["path"], engine_ref["sha256"]))
        need(engine["worker_identity"] == worker and
             engine["scope_sources"]["reference"] == scope["reference"], "engine_binding")
        tasks.append(row["final_task"])
    parentless_refs = []
    for row in generated["file_refs"]:
        relative(row["path"])
        r, _ = local_ref(generated_root / row["path"], row["sha256"])
        need(r["bytes"] == row["bytes"], "parentless_reference")
        parentless_refs.append(r)
    consumer, _ = supply.pinned_consumers()
    consumer.validate_catalog(root, plan["epochs"][0])
    return {"material_files": receipt["files"], "tasks": tasks,
            "parentless_sources": parentless_refs, "engine_scope_binding": True,
            "catalog_dependencies_all_inside_materialized39": True,
            "external_provenance_note": "Original input/Owner/allocation/source refs remain provenance, not invented Hub-installed files. Stage source-requests and binding evidence as well as39 materials.",
            "catalog_sha256": consumer.digest(plan)}


def run(args, *, now=None):
    out = output_path(args.output)
    chosen_window = None
    if args.assemble or args.not_before is not None or args.expires_at is not None:
        chosen_window = window(args.not_before, args.expires_at, now=now)
    target = worker_binding(args.worker_manifest, args.manifest_sha256, args.worker_package, args.package_sha256)
    scope = scope_binding(args.scope_refs, args.scope_refs_sha256)
    supply, generator, inherited, template, old_task, catalog_ref, catalog, plan = source_inputs()
    task = legacy().compatible_template(old_task, target["worker_identity"])
    limits = plan["limits"]
    out.mkdir(mode=0o700, exist_ok=False)
    old = legacy()
    phase = "dry_prepare"
    try:
        executed = old.put(out, "assemble.executed.py", old.read(Path(__file__)))
        task_ref = old.put(out, "binding/compatible-2026.8.task.json", task)
        binding = {"target": target, "scope_sources": scope, "limits": limits, "totals": plan["totals"],
                   "window": chosen_window, "authority": False, "current_generation_required": False,
                   "future_grant_required": False, "prepared_template": task_ref, "executed_source": executed}
        old.put(out, "INPUT_BINDING.json", binding)
        if not args.assemble:
            result = {"status": "DRY_PREPARED_NOT_ASSEMBLED", "binding": old.ref(out / "INPUT_BINDING.json"),
                      "materials_generated": 0, "window_required_for_assemble": chosen_window is None,
                      "authority": False, "dispatch": False}
            old.put(out, "RESULT.json", result)
            return result
        phase = "original_parentless_producer"
        template["task"] = task_ref
        engine = {"schema_version": "main_source_assembly_engine_descriptor_v1",
                  "worker_identity": target["worker_identity"], "package_binding": target,
                  "scope_sources": scope, "freqtrade_version": "2026.8",
                  "economic_contract": "unchanged actual-notional-fee-funding-slippage-v1",
                  "source_assembly_only": True, "authority": False,
                  "native_engine_and_resources": "NOT_QUALIFIED_BY_PACKAGE_OR_THIS_BUILDER"}
        engine_ref = old.put(out, "binding/engine.json", engine)
        source_root = out / "source-requests"
        generated = generator.prepare(old.ref(OWNER), catalog_ref, task_ref, source_root)
        contracts = {i["mechanism_id"]: json.loads(old.read(
            Path(catalog_ref["path"]).parent / i["execution_contract"]["path"], i["execution_contract"]["sha256"]))
            for i in catalog["items"]}
        bounds, depths = old.risk_bounds(contracts)
        allocation = old.put(out, "binding/MATERIAL_PARAMETERS_NOT_AUTHORITY.json", {
            "schema_version": "main_offline_materialization_parameters_v1", "owner_source": old.ref(OWNER),
            "source_proposal": old.ref(source_root / generator.PREFIX / "FINITE_RESOURCE_WINDOW_PROPOSAL_V2.json"),
            "totals": plan["totals"], "limits": limits, **chosen_window,
            "risk_limits": bounds, "required_history_bars": depths, "authority": False,
            "window_status": "EXPLICIT_CALLER_SELECTED_SOURCE_WINDOW_NOT_NATIVE_ALLOCATION",
            "history": "No day/epoch ledger, UNKNOWN consumption or pending state reset"})
        tag = old.sha(supply.encoded({"worker": target["worker_identity"],
            "scope_sources_sha256": scope["reference"]["sha256"], "window": chosen_window,
            "catalog_sha256": catalog_ref["sha256"]}))[:16]
        version = target["worker_identity"]["version"].split(".")[-1]
        selections = []
        created = (now or datetime.now(timezone.utc)).isoformat()
        for entry in generated["bindings"]:
            name = entry["mechanism_id"]
            policy = {"program_id": "finite" + version + "-" + name + "-" + tag,
                "research_root": str(source_root), "created_at": created, "expires_at": args.expires_at,
                "max_task_seconds": limits["max_task_seconds"], "risk_limits": bounds,
                "worker_identity": target["worker_identity"], "owner_contract": "SOURCE_PREPARATION_ONLY:OWNER_SHA256:" + generator.OWNER_SHA,
                "batch_id": "r10-r2-source3-" + tag, "owner_allocation": allocation,
                "owner_mission_source": old.ref(OWNER), "review_consumer": "Main offline source assembly; native authority remains separate",
                "authority": False, "registered": False, "dispatch": False}
            selections.append({"mechanism_id": name, "policy": policy,
                               "parent_context": old.ref(source_root / entry["parent_context"]["path"])})
        consumer, _ = supply.pinned_consumers()
        spec = {"schema_version": "deterministic_finite_supply_assembly_v1",
                "source_catalog": catalog_ref, "template": template, "engine": engine_ref,
                "scope_bounds": {**chosen_window, "limits": limits, "max_total_executions": 3},
                "epochs": [{"epoch": 1, "policy_id": consumer.PREFIX + "source-" + tag,
                    "grant_id": "prospective-unissued-" + tag, "resource_id": "prospective-unreserved-" + tag,
                    **chosen_window, "limits": limits, "selections": selections}]}
        spec_ref = old.put(out, "assembly-spec.json", spec)
        phase = "original_assemble_epoch_plan"
        receipt = supply.assemble_epoch_plan(spec, out / "materialized")
        phase = "reference_and_identity_readback"
        closure = reference_closure(out / "materialized", receipt, source_root, generated,
                                    target["worker_identity"], scope, inherited["original_cost_model"], supply)
        old.put(out, "REFERENCE_CLOSURE.json", closure)
        # Original epoch validator, with the actual newly generated plan; no native scope.
        pure_scope = {**spec["scope_bounds"], "max_epochs": 1,
                      "epoch_plan": {k: receipt["epoch_plan"][k] for k in ("path", "sha256")},
                      "catalog_sha256": closure["catalog_sha256"]}
        consumer.epoch_plan(out / "materialized", pure_scope)
        local_ref(args.worker_manifest, args.manifest_sha256, 8388608)
        local_ref(args.worker_package, args.package_sha256, 33554432)
        scope_binding(args.scope_refs, args.scope_refs_sha256)
        need(not DENIALS, "audit_denial_during_assembly")
        result = {"status": "SOURCE_ASSEMBLED_REFERENCE_CLOSED_NOT_NATIVE_QUALIFIED",
                  "binding": old.ref(out / "INPUT_BINDING.json"), "spec": spec_ref,
                  "receipt": old.ref(out / "materialized/ASSEMBLY_RECEIPT.json"),
                  "reference_closure": old.ref(out / "REFERENCE_CLOSURE.json"),
                  "scope_catalog_inputs": pure_scope, "material_files": 39, "tasks": 3,
                  "limits": limits, "totals": plan["totals"], "authority": False, "dispatch": False,
                  "scope_signed_or_installed": False, "new_grant_issued": False, "audit_denials": DENIALS}
        old.put(out, "RESULT.json", result)
        return result
    except Exception as exc:
        old.put(out, "FAILURE.json", {"phase": phase, "exception": type(exc).__name__, "reason": str(exc),
                "authority": False, "dispatch": False, "automatic_retry": False,
                "recovery": "Keep this occupied attempt; fix only own mapping or request exact Cloud repair. New output directory only."})
        raise


def audit(event, args):
    if event.startswith(("socket.", "subprocess.", "ctypes.", "os.exec", "os.spawn")) or event == "os.system":
        DENIALS.append(event)
        raise RuntimeError("offline_boundary:" + event)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--worker-manifest", required=True, type=Path)
    p.add_argument("--manifest-sha256", required=True)
    p.add_argument("--worker-package", required=True, type=Path)
    p.add_argument("--package-sha256", required=True)
    p.add_argument("--scope-refs", required=True, type=Path)
    p.add_argument("--scope-refs-sha256", required=True)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--assemble", action="store_true")
    p.add_argument("--not-before")
    p.add_argument("--expires-at")
    return p


if __name__ == "__main__":
    a = parser().parse_args()
    sys.addaudithook(audit)
    try:
        print(json.dumps(run(a), sort_keys=True))
    except Exception as e:
        print(json.dumps({"status": "HELD", "exception": type(e).__name__, "reason": str(e),
                          "automatic_retry": False}), file=sys.stderr)
        raise SystemExit(2)
