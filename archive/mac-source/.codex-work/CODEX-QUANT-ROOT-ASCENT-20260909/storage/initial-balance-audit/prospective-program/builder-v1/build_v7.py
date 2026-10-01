#!/usr/bin/env python3
"""Offline, exact-input v7 builder. Default --plan writes nothing; Main publishes.

Reuse the native manifest/ZIP/metadata builders, rebind frozen member bytes, and
publish through native metadata/publication stores. No outcomes, raw-source
discovery, network, registry enable, tasks ledger, or enqueue API is used.
"""
import argparse
import ast
import copy
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import re
import sys
from datetime import datetime, timezone
import zipfile

sys.dont_write_bytecode = True
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
OLD = "carry-cashflow-development-20260909-v6"
NEW = "carry-cashflow-development-20260909-v7"
BASE = Path("11_packages/research_programs")
OLD_PROGRAM_SHA = "7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79"
STRATEGY_SHA = "00d546d8d92c4f6b72fcf1bff214edd53ee3cf3b610b8a86b0ff1c4a972e5b33"
API_PINS = {
    "research_artifact_revision_producer": "30acc08c5be279f2b641895a839307645a9ccee4dd825687a3e3ccb1a74fe658",
    "deterministic_validator_metadata_artifact_producer": "ad093a6feb2667e880228ea98f5b615f58baa84332c7dbca09b4358a19730c5b",
}
BINDINGS = Path("04_reports") / MISSION / "strategy-compat" / OLD / "source_binding_additions.json"
MAX_FILE = 4 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode())


def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, "duplicate_json_key")
            value[key] = item
        return value
    def constant(_):
        raise ValueError("nonfinite_json")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def read(path, expected=None):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and path.resolve() == path.absolute(), "regular_file_without_symlink_required")
    require(0 < path.stat().st_size <= MAX_FILE, "input_file_size_bound")
    raw = path.read_bytes()
    require(len(raw) <= MAX_FILE, "input_file_grew")
    require(expected is None or sha(raw) == expected, "input_pin_mismatch:" + path.name)
    return raw


def under(root, relative):
    reference = Path(relative)
    require(not reference.is_absolute() and ".." not in reference.parts, "relative_scope_required")
    path = root / reference
    require(path.resolve().is_relative_to(root.resolve()) and path.resolve() == path.absolute(), "path_escape_or_symlink")
    return path


def stamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None and parsed.utcoffset().total_seconds() == 0, "explicit_UTC_timestamp_required")
    return parsed


def pure_api(root, name, wanted):
    """Compile only the reviewed native pure helpers; imports cannot write or scan results."""
    path = root / "10_scripts" / (name + ".py")
    tree = ast.parse(read(path, API_PINS[name]))
    namespace = {"json": json, "hashlib": hashlib, "io": io, "zipfile": zipfile}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, TypeError):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name):
                    namespace[target.id] = value
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    require({f.name for f in functions} == set(wanted), "native_api_surface_changed")
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)] + functions, type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(path), "exec"), namespace)
    return namespace


def verify_members(root, spec):
    package = root / "11_packages/research_artifacts"
    manifest_raw = read(under(package, spec["manifest_filename"]), spec["manifest_sha256"])
    manifest = decode(manifest_raw)
    archive = read(under(package, spec["bundle_filename"]), spec["bundle_sha256"])
    components = manifest["components"]
    require(len(components) == 3 and {c["component"] for c in components} == {"ohlcv", "mark", "funding"}, "exact_three_components_required")
    members = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        infos = bundle.infolist()
        expected = {c["artifact_path"] for c in components} | {"manifest.json"}
        require(len(infos) == len(expected) and {i.filename for i in infos} == expected, "bundle_members_changed")
        require(sum(i.file_size for i in infos) <= MAX_FILE and all(not i.flag_bits & 1 for i in infos), "zip_bounds_or_encryption")
        require(bundle.read("manifest.json") == manifest_raw, "embedded_manifest_mismatch")
        for c in components:
            data = bundle.read(c["artifact_path"])
            require(sha(data) == c["sha256"] and len(data) == c["byte_size"], "component_bytes_changed")
            members[c["artifact_path"]] = data
    return manifest, members


def prepare(root, worker_path, worker_sha, proof_path, proof_sha, proof_root, created_at):
    root = Path(root).absolute()
    created = stamp(created_at)
    worker = decode(read(worker_path, worker_sha))
    require(set(worker) == {"version", "package_hash", "source_hash", "manifest_identity_hash"}, "worker_identity_fields")
    require(re.fullmatch(r"1\.1\.23\.[0-9]+", worker["version"]) is not None and int(worker["version"].split(".")[-1]) >= 108, "explicit_108_or_newer_worker_required")
    require(all(isinstance(worker[k], str) and re.fullmatch("[0-9a-f]{64}", worker[k]) for k in worker if k != "version"), "worker_hash_required")
    proof_raw = read(proof_path, proof_sha)
    proof = decode(proof_raw)
    require(proof.get("schema") == "approved_unchanged_funding_input_pins_v1" and proof.get("approved_for_prospective_control") is True and proof.get("source_correction_required") is False, "approved_input_proof_required")
    require(created >= stamp(proof["approval_not_before"]), "prospective_cutoff_precedes_input_approval")
    proof_files = {key: read(under(Path(proof_root).absolute(), proof[key]["path"]), proof[key]["sha256"]) for key in ("report", "comparison")}
    comparison = decode(proof_files["comparison"])
    require(comparison.get("classification") == "OFFICIAL_EXPLICIT_ZERO_RECORDS_MATCH_FROZEN_INPUTS" and comparison.get("mismatch_count") == 0 and comparison.get("candidate_required") is False, "funding_comparison_not_cleared")
    require(comparison.get("scoped_rows") == proof.get("scoped_rows") == 324 and comparison.get("explicit_zeros") == proof.get("explicit_zeros") == 187, "funding_scope_counts")
    parent_raw = read(under(root, BASE / OLD / "program.json"), OLD_PROGRAM_SHA)
    parent = decode(parent_raw)
    old_trial = next(t for t in parent["trials"] if t["trial_id"] == "baseline")
    old_task_raw = read(under(root, old_trial["task_payload_path"]), old_trial["task_payload_sha256"])
    old_contract_raw = read(under(root, old_trial["strategy_contract_path"]), old_trial["strategy_contract_sha256"])
    old_task, old_contract = decode(old_task_raw), decode(old_contract_raw)
    p = old_task["params"]
    source = read(under(root, BASE / OLD / old_contract["artifact_file"]), STRATEGY_SHA)
    require(source == p["strategy_file_content"].encode() and sha(source) == p["strategy_file_sha256"] == old_contract["artifact_sha256"], "baseline_strategy_identity")
    require(p["parameter_set"] == {"mode": "baseline", "holding_hours": 168} and p["initial_balance"] == 1000, "baseline_execution_intent")
    require(p["cost_model"] == parent["cost_model"] == old_contract["cost_model"], "parent_cost_identity")
    require(created >= stamp(parent["created_at"]) and created < stamp(parent["expires_at"]), "prospective_timestamp_outside_authority")
    manifest, members = verify_members(root, p["research_input_artifact"])
    funding = next(c for c in manifest["components"] if c["component"] == "funding")
    require(funding["sha256"] == proof["funding_member_sha256"] and funding["row_count"] == 324, "proof_does_not_bind_frozen_funding")
    bindings_raw = read(under(root, BINDINGS))
    bindings = decode(bindings_raw)
    matches = [b for b in bindings if b.get("candidate_id") == p["candidate_id"]]
    require(len(matches) == 1, "unique_v6_baseline_binding_required")
    binding = copy.deepcopy(matches[0])
    require(binding["research_identity"] == manifest["research_identity"] == p["research_input_artifact"]["research_identity"], "original_binding_identity_mismatch")
    old_metadata = p["deterministic_validator_metadata"]
    read(under(root / "11_packages", old_metadata["bundle_filename"]), old_metadata["bundle_sha256"])
    registry_path = root / "11_packages/deterministic_validator_metadata_contract_registry_v1.json"
    registry = decode(read(registry_path))
    entries = [e for e in registry["entries"] if e.get("candidate_id") == p["candidate_id"] and e.get("strategy_contract_sha256") == old_trial["strategy_contract_sha256"]]
    require(len(entries) == 1 and entries[0]["execution_contract"] == old_metadata, "original_metadata_binding_not_exact")
    native = pure_api(root, "research_artifact_revision_producer", ("canonical_bytes", "stable_hash", "build_manifest", "zip_bytes"))
    meta = pure_api(root, "deterministic_validator_metadata_artifact_producer", ("canonical_bytes", "stable_hash", "contract_for", "registry_entry_for"))
    cid = NEW + "-baseline"
    destination = BASE / NEW
    contract_rel = destination / (cid + ".contract.json")
    contract = copy.deepcopy(old_contract)
    fresh_reason = "Previously frozen weekly-short control selected after disclosed v6 zero-signal/specification observations; prospective native1000 calibration, non-independent development, not new alpha."
    contract.update(candidate_id=cid, research_program_id=NEW, hypothesis_id=cid,
        knowledge_cutoff=created_at, fresh_reason=fresh_reason, independent_mechanism_increment=False)
    contract_sha = sha(encoded(contract))
    meta_source = {"raw_exchange_info_sha256": old_metadata["raw_exchange_info_sha256"],
        "source_id": old_metadata["source_id"], "observed_at": old_metadata["source_observed_at"],
        "raw_artifact_path": entries[0]["raw_artifact_path"]}
    metadata = meta["contract_for"]({"candidate_id": cid}, candidate_contract_sha256=contract_sha,
        symbols=old_metadata["required_symbols"], bundle_filename=old_metadata["bundle_filename"],
        bundle_sha256=old_metadata["bundle_sha256"], source=meta_source, runtime=old_metadata)
    expected_meta = copy.deepcopy(old_metadata)
    expected_meta.update(candidate_id=cid, strategy_contract_sha256=contract_sha)
    expected_meta["execution_contract_sha256"] = native["stable_hash"]({k:v for k,v in expected_meta.items() if k != "execution_contract_sha256"})
    require(metadata == expected_meta, "native_metadata_builder_changed_unrelated_assumptions")
    binding.update(binding_id=cid, artifact_id=cid, candidate_id=cid)
    binding["research_identity"].update(candidate_id=cid, strategy_contract_sha256=contract_sha,
        execution_contract_sha256=metadata["execution_contract_sha256"])
    material = {"binding_id": cid, "artifact_id": cid, "requested_window": binding["requested_window"],
        "research_identity": binding["research_identity"], "source_mode": binding.get("source_mode") or "hub_prepared_offline",
        "components": [{"component": c["component"], "source_path": c["source"]["source_path"],
            "rows_sha256": c["sha256"], "quality": c["quality"]} for c in manifest["components"]]}
    signature = native["stable_hash"](material)
    new_manifest = native["build_manifest"](binding, "v1", copy.deepcopy(manifest["components"]), signature, created_at)
    filename = "qf_research_artifact_" + cid + "_v1"
    base_url = str(binding.get("delivery_base_url") or "").rstrip("/")
    new_manifest["distribution"] = {"manifest_filename": filename + ".json", "bundle_filename": filename + ".zip",
        "manifest_url": base_url + "/" + filename + ".json" if base_url else "",
        "bundle_url": base_url + "/" + filename + ".zip" if base_url else "",
        "delivery_mode": "static_authenticated_or_allowlisted_artifact_endpoint", "realtime_proxy": False}
    manifest_bytes = encoded(new_manifest)
    bundle_bytes = native["zip_bytes"]([(c["artifact_path"], members[c["artifact_path"]]) for c in manifest["components"]] + [("manifest.json", manifest_bytes)])
    publication = copy.deepcopy(p["research_input_artifact"])
    publication.update(binding_id=cid, artifact_id=cid, artifact_version="v1", research_identity=binding["research_identity"],
        research_identity_sha256=native["stable_hash"](binding["research_identity"]),
        material_signature_sha256=signature, manifest_filename=filename+".json", bundle_filename=filename+".zip",
        manifest_sha256=sha(manifest_bytes), bundle_sha256=sha(bundle_bytes),
        manifest_url=new_manifest["distribution"]["manifest_url"], bundle_url=new_manifest["distribution"]["bundle_url"],
        published_at_utc=created_at,
        publication_id="publication:"+native["stable_hash"]({"binding_id":cid,"material_signature_sha256":signature,"version":"v1"})[:32])
    task = copy.deepcopy(old_task)
    task.update(task_id="root-ascent-20260909-v7-baseline-001", require_worker_version="V"+worker["version"])
    task["required_capabilities"] = list(task["required_capabilities"])
    native_capability = "freqtrade_native_execution_conformance_v1123_108"
    if native_capability not in task["required_capabilities"]:
        task["required_capabilities"].append(native_capability)
    task["params"].update(candidate_id=cid, strategy_artifact_id=cid, strategy_contract_sha256=contract_sha,
        candidate_contract_path=str(Path("/opt/quant-fabric") / contract_rel), knowledge_cutoff=created_at,
        deterministic_validator_metadata=metadata, execution_contract_sha256=metadata["execution_contract_sha256"],
        research_input_artifact=publication, data_fingerprint=publication["bundle_sha256"],
        require_cashflow_worker_identity=worker, require_native_execution_contract_v1=True)
    task["params"]["cashflow_evidence_contract"]["preregistered_stress"]["registration_id"] = NEW
    trial = copy.deepcopy(old_trial)
    task_rel = destination / "baseline.task.json"
    trial.update(depends_on=[], task_payload_path=str(task_rel), task_payload_sha256=sha(encoded(task)),
        strategy_contract_path=str(contract_rel), strategy_contract_sha256=contract_sha,
        fresh_reason=fresh_reason, independent_mechanism_increment=False)
    trial.pop("when", None)
    program = copy.deepcopy(parent)
    for key in ("transport_retry_policy", "engineering_predecessors", "strategy_compatibility_policy",
                "supersedes_unexecuted_spec", "supersedes_engineering_program", "supersede_reason"):
        program.pop(key, None)
    program.update(program_id=NEW, created_at=created_at, trials=[trial],
        budget={"max_executions":1, "max_task_seconds":1800, "worker_concurrency":1,
                "maximum_development_trials":1, "model_calls_for_execution":0},
        selection_protocol="One prospective baseline control only; no automatic retry or branch. Result-driven followup requires a new declared revision and fresh lineage budget check.",
        input_proof={"pins_sha256":sha(proof_raw), "report_sha256":proof["report"]["sha256"],
                     "comparison_sha256":proof["comparison"]["sha256"], "funding_member_sha256":funding["sha256"]},
        continuation_lineage={"parent_program_path":str(BASE/OLD/"program.json"), "parent_program_sha256":OLD_PROGRAM_SHA,
            "old_attempts_charged":3, "lineage_max_attempts":6, "this_revision_allocation":1,
            "future_slots_unallocated":2, "cross_program_counter_enforced_by_this_json":False,
            "requires_main_canonical_admission_budget_check":True, "historical_result_rebased":False})
    require(trial["research_identity"] == old_trial["research_identity"] and program["cost_model"] == parent["cost_model"], "semantic_or_cost_mutation")
    report_rel = Path("04_reports") / MISSION / "prospective-v7"
    files = {destination / old_contract["artifact_file"]: source, contract_rel: encoded(contract), task_rel: encoded(task),
        BASE / NEW / "program.json": encoded(program),
        Path("11_packages/research_artifacts") / (filename+".json"): manifest_bytes,
        Path("11_packages/research_artifacts") / (filename+".zip"): bundle_bytes,
        report_rel / "source_binding_additions.json": encoded([binding]),
        report_rel / "input-proof-pins.json": proof_raw,
        report_rel / "funding-REPORT.md": proof_files["report"],
        report_rel / "funding-comparison.json": proof_files["comparison"],
        report_rel / "program_reference.json": encoded({"path":str(BASE/NEW/"program.json"), "sha256":sha(encoded(program)), "activation":"NOT_ENABLED"})}
    preimages = {BASE/OLD/"program.json":sha(parent_raw), Path(old_trial["task_payload_path"]):sha(old_task_raw),
        Path(old_trial["strategy_contract_path"]):sha(old_contract_raw), BASE/OLD/old_contract["artifact_file"]:sha(source),
        BINDINGS:sha(bindings_raw)}
    for kind in ("manifest", "bundle"):
        spec = p["research_input_artifact"]
        preimages[Path("11_packages/research_artifacts") / spec[kind+"_filename"]] = spec[kind+"_sha256"]
    preimages[Path("11_packages") / old_metadata["bundle_filename"]] = old_metadata["bundle_sha256"]
    preimages.update({Path("10_scripts")/(name+".py"):value for name,value in API_PINS.items()})
    summary = {"status":"PLAN_ONLY", "writes":False, "program_id":NEW, "task_id":task["task_id"],
        "program_sha256":sha(encoded(program)), "strategy_sha256":sha(source),
        "research_semantic_sha256":digest(trial["research_identity"]), "worker_identity":worker,
        "input_proof_sha256":sha(proof_raw), "max_new_attempts":1, "old_attempts_charged":3,
        "lineage_cap":6, "retry":False, "activation":"NOT_ENABLED", "outcomes_read":False,
        "input_member_hashes":{c["component"]:c["sha256"] for c in manifest["components"]},
        "files":[{"path":str(k),"bytes":len(v),"sha256":sha(v)} for k,v in sorted(files.items())]}
    return {"files":files,"summary":summary,"preimages":preimages,"program":program,"task":task,
        "old_metadata":old_metadata,"metadata":metadata,"metadata_entry":meta["registry_entry_for"](metadata,meta_source),
        "publication":publication,"binding":binding,"created_at":created_at,"root":root}


def freeze(path, raw):
    if path.exists():
        require(read(path) == raw, "immutable_candidate_collision:" + path.name)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def publish_candidate(plan, native, meta):
    """Main-only explicit candidate publication; no programme registry or task API."""
    import fcntl
    root = plan["root"]
    expected_stores = ((native.PUBLICATION_STATE,root/"14_ledgers/research_artifact_publication_state.json"),
        (native.PUBLICATION_LEDGER,root/"14_ledgers/research_artifact_publication_ledger.jsonl"),
        (meta.CONTRACT_REGISTRY,root/"11_packages/deterministic_validator_metadata_contract_registry_v1.json"),
        (meta.PUBLICATION_LEDGER,root/"14_ledgers/deterministic_validator_metadata_publication_ledger.jsonl"))
    for actual, expected in expected_stores:
        require(actual == expected and actual.resolve() == actual.absolute(), "native_store_scope")
        require(not actual.exists() or actual.stat().st_size <= 8*1024*1024,"publication_store_size_bound")
    for relative, expected in plan["preimages"].items():
        read(under(root, relative), expected)
    for relative, raw in plan["files"].items():
        path = under(root, relative)
        if path.exists():
            require(read(path) == raw, "immutable_candidate_collision:" + path.name)
    program_path = BASE / NEW / "program.json"
    for relative, raw in plan["files"].items():
        if relative != program_path:
            freeze(under(root, relative), raw)
    # Native publication locks and stores only; no broad result/source refresh API.
    meta.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with meta.LOCK_PATH.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        registry, error = meta.load_contract_registry()
        require(not error, "metadata_registry_unavailable")
        old_entries = [e for e in registry["entries"] if e.get("candidate_id") == plan["old_metadata"]["candidate_id"]
                       and e.get("strategy_contract_sha256") == plan["old_metadata"]["strategy_contract_sha256"]]
        require(len(old_entries) == 1 and old_entries[0]["execution_contract"] == plan["old_metadata"], "metadata_preimage_moved")
        prior = [e for e in registry["entries"] if e.get("candidate_id") == plan["metadata"]["candidate_id"]]
        require(not prior or prior == [plan["metadata_entry"]], "metadata_candidate_collision")
        if not prior:
            updated = copy.deepcopy(registry)
            updated["entries"].append(plan["metadata_entry"])
            updated["entries"].sort(key=lambda e:(e["candidate_id"],e["strategy_contract_sha256"]))
            meta.atomic_json(meta.CONTRACT_REGISTRY, updated)
        metadata_identity = {k:plan["metadata"][k] for k in ("candidate_id","strategy_contract_sha256","execution_contract_sha256")}
        meta.append_once(meta.PUBLICATION_LEDGER, {"publication_id":"validator-metadata:"+digest(metadata_identity)[:32],
            "event":"deterministic_validator_metadata_contract_published", "candidate_id":plan["metadata"]["candidate_id"],
            "schema_version":"deterministic_validator_metadata_publication_v1",
            "strategy_contract_sha256":plan["metadata"]["strategy_contract_sha256"],
            "execution_contract_sha256":plan["metadata"]["execution_contract_sha256"],
            "bundle_filename":plan["metadata"]["bundle_filename"], "bundle_sha256":plan["metadata"]["bundle_sha256"],
            "raw_exchange_info_sha256":plan["metadata"]["raw_exchange_info_sha256"],
            "source_id":plan["metadata"]["source_id"],"source_observed_at":plan["metadata"]["source_observed_at"],
            "required_symbols":plan["metadata"]["required_symbols"],
            "metadata_origin_execution_contract_sha256":plan["old_metadata"]["execution_contract_sha256"],
            "runtime_not_reobserved":True,"canonical_acceptor":False,
            "publication_semantics":"exact_frozen_metadata_rebind_no_source_or_runtime_discovery",
            "published_at":plan["created_at"],"task_writer":False,"economic_evidence":False})
    native.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with native.LOCK_PATH.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        previous = decode(read(native.PUBLICATION_STATE)) if native.PUBLICATION_STATE.exists() else {}
        require(isinstance(previous,dict),"publication_state_invalid")
        current = (previous.get("bindings") or {}).get(plan["binding"]["binding_id"])
        require(not current or current.get("latest") == plan["publication"],"publication_identity_collision")
        native.append_once(native.PUBLICATION_LEDGER, plan["publication"])
        if not current:
            state = copy.deepcopy(previous)
            state.setdefault("bindings",{})[plan["binding"]["binding_id"]] = {
                "status":"PUBLISHED","published":True,"latest":plan["publication"],
                "material_signature_sha256":plan["publication"]["material_signature_sha256"]}
            native.atomic_json(native.PUBLICATION_STATE,state)
    for relative, expected in plan["preimages"].items():
        read(under(root, relative),expected)
    freeze(under(root,program_path),plan["files"][program_path])
    receipt = {**plan["summary"],"status":"CANDIDATE_ARTIFACTS_PUBLISHED_NOT_ENABLED","writes":True,
        "publication_api":"native_manifest_zip_metadata_builders_and_native_publication_stores",
        "registry_enable":False,"task_enqueue":False,"parent_bytes_unchanged":True}
    receipt_path = Path("04_reports")/MISSION/"prospective-v7/publication_receipt.json"
    freeze(under(root,receipt_path),encoded(receipt))
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan",action="store_true",help="default: in-memory hashes, no writes")
    mode.add_argument("--publish",action="store_true",help="Main-only artifact publication, never enable/enqueue")
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--worker-identity",type=Path,required=True)
    parser.add_argument("--worker-identity-sha256",required=True)
    parser.add_argument("--input-proof",type=Path,required=True)
    parser.add_argument("--input-proof-sha256",required=True)
    parser.add_argument("--proof-root",type=Path,required=True)
    parser.add_argument("--created-at",required=True,help="explicit fixed UTC prospective timestamp")
    args = parser.parse_args(argv)
    plan = prepare(args.root,args.worker_identity,args.worker_identity_sha256,args.input_proof,
        args.input_proof_sha256,args.proof_root,args.created_at)
    if not args.publish:
        print(json.dumps(plan["summary"],sort_keys=True))
        return 0
    require(plan["root"] == Path("/opt/quant-fabric"), "main_publish_requires_exact_hub_root")
    require(stamp(args.created_at) <= datetime.now(timezone.utc),"publish_cutoff_in_future")
    for name, expected in API_PINS.items():
        read(args.root/"10_scripts"/(name+".py"),expected)
    os.environ["QF_ROOT"] = str(args.root)
    sys.path.insert(0,str(args.root/"10_scripts"))
    native = importlib.import_module("research_artifact_revision_producer")
    meta = importlib.import_module("deterministic_validator_metadata_artifact_producer")
    require(native.ROOT == args.root and meta.ROOT == args.root,"native_api_root_mismatch")
    print(json.dumps(publish_candidate(plan,native,meta),sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
