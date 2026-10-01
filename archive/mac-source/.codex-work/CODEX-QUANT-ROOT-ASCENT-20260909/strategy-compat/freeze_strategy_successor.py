#!/usr/bin/env python3
"""Main-operated append-only v6 freeze. Default check only; never activates/dispatches."""
import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import sys

from strategy_compatibility import (V4, V5, V6, V4_SHA, V5_SHA, FAILURE_SHA, FAILED_TASK,
    digest, sha, normalization_proof, normalize_source, prove_intent, legacy_indicator_failure)

HERE = Path(__file__).resolve().parent
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"


def freeze(path, value):
    raw = value.encode() if isinstance(value, str) else (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("immutable_successor_collision:" + str(path))
        return
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def verified_inputs(root):
    snapshot = json.loads((HERE / "live_frozen_snapshot.json").read_text())
    for relative, record in snapshot["files"].items():
        if sha((root / relative).read_bytes()) != record["sha256"]:
            raise ValueError("frozen_preimage_changed:" + relative)
    parent = root / "11_packages/research_programs" / V5 / "program.json"
    original = root / "11_packages/research_programs" / V4 / "program.json"
    if sha(parent.read_bytes()) != V5_SHA or sha(original.read_bytes()) != V4_SHA:
        raise ValueError("program_cas_failed")
    return json.loads(parent.read_text())


def verified_original_artifacts(root, program):
    # Hash original immutable source/input bytes, never open outcome artifacts.
    import hashlib
    for trial in program['trials']:
        contract_path = root / trial['strategy_contract_path']
        contract = json.loads(contract_path.read_text())
        source = contract_path.parent / contract['artifact_file']
        if sha(source.read_bytes()) != contract['artifact_sha256']:
            raise ValueError('original_strategy_source_changed')
        params = json.loads((root / trial['task_payload_path']).read_text())['params']
        spec = params['research_input_artifact']
        for kind in ('bundle', 'manifest'):
            filename = spec[kind + '_filename']
            if Path(filename).name != filename:
                raise ValueError('artifact_filename_scope')
            path = root / '11_packages/research_artifacts' / filename
            hasher = hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(1048576), b''):
                    hasher.update(block)
            if hasher.hexdigest() != spec[kind + '_sha256']:
                raise ValueError('original_input_artifact_changed:' + filename)


def build(root, failure_raw, metadata_for, publish_artifact):
    if not legacy_indicator_failure(failure_raw):
        raise ValueError("exact_failure_proof_required")
    program = verified_inputs(root)
    original_program = copy.deepcopy(program)
    destination = root / "11_packages/research_programs" / V6
    out = root / "04_reports" / MISSION / "strategy-compat" / V6
    bindings = json.loads((root / "04_reports" / MISSION / "research" / V4 / "source_binding_additions.json").read_text())
    additions, proofs = [], {}
    for trial in program["trials"]:
        old_task = json.loads((root / trial["task_payload_path"]).read_text())
        old_contract = json.loads((root / trial["strategy_contract_path"]).read_text())
        task, contract = copy.deepcopy(old_task), copy.deepcopy(old_contract)
        p = task["params"]
        source = normalize_source(p["strategy_file_content"])
        proof = normalization_proof(p["strategy_file_content"], source)
        cid = p["candidate_id"].replace(V4, V6)
        source_path = destination / contract["artifact_file"]
        contract_path = destination / (cid + ".contract.json")
        freeze(source_path, source)
        contract.update(candidate_id=cid, research_program_id=V6, artifact_sha256=proof["after_sha256"])
        freeze(contract_path, contract)
        contract_sha = sha(contract_path.read_bytes())
        metadata = metadata_for(cid, contract_path, contract_sha, old_task)
        binding = copy.deepcopy(next(b for b in bindings if b["candidate_id"] == old_task["params"]["candidate_id"]))
        identity = copy.deepcopy(binding["research_identity"])
        identity.update(candidate_id=cid, strategy_artifact_sha256=proof["after_sha256"],
            strategy_contract_sha256=contract_sha, execution_contract_sha256=metadata["execution_contract_sha256"])
        binding.update(binding_id=cid, artifact_id=cid, candidate_id=cid, research_identity=identity)
        spec = publish_artifact(binding, old_task)
        p.update(strategy_file_content=source, strategy_file_sha256=proof["after_sha256"],
            strategy_artifact_sha256=proof["after_sha256"], strategy_contract_sha256=contract_sha,
            candidate_id=cid, strategy_artifact_id=cid,
            candidate_contract_path=str(Path('/opt/quant-fabric') / contract_path.relative_to(root)),
            deterministic_validator_metadata=metadata, execution_contract_sha256=metadata["execution_contract_sha256"],
            research_input_artifact=spec, data_fingerprint=spec["bundle_sha256"])
        task["task_id"] += "-compat1"
        proofs[trial["trial_id"]] = prove_intent(old_task, task, old_contract, contract)
        task_path = destination / (trial["trial_id"] + ".task.json")
        freeze(task_path, task)
        trial.update(task_payload_path=str(task_path.relative_to(root)), task_payload_sha256=sha(task_path.read_bytes()),
            strategy_contract_path=str(contract_path.relative_to(root)), strategy_contract_sha256=contract_sha)
        original = next(t for t in original_program["trials"] if t["trial_id"] == trial["trial_id"])
        assert trial["research_identity"] == original["research_identity"]
        additions.append(binding)
    program.update(program_id=V6, supersedes_engineering_program={
        "path": "11_packages/research_programs/" + V5 + "/program.json", "sha256": V5_SHA,
        "reason": "Exact pre-indicator pandas unit failure; two UTC ns casts only."})
    program["engineering_predecessors"].append({"task_id": FAILED_TASK, "trial_id": "carry",
        "evidence_sha256": FAILURE_SHA, "reason": "exact_legacy_indicator_timeunit_compatibility"})
    program["strategy_compatibility_policy"] = {"schema": "utc_ns_two_assignments_only_v1",
        "maximum_compatibility_successors": 1, "legacy_failure_sha256": FAILURE_SHA,
        "parent_program_sha256": V5_SHA, "proof_path": str((out / "intent_proofs.json").relative_to(root))}
    assert program["budget"] == original_program["budget"]
    freeze(out / "source_binding_additions.json", additions)
    freeze(out / "intent_proofs.json", proofs)
    freeze(destination / "program.json", program)
    freeze(out / "program_registry_candidate.json", {"schema_version": "governed_research_program_registry_v1",
        "programs": [{"enabled": True, "path": str((destination / "program.json").relative_to(root)),
                      "sha256": sha((destination / "program.json").read_bytes())}]})
    receipt = {"program_sha256": sha((destination / "program.json").read_bytes()),
        "parent_program_sha256": V5_SHA, "original_v4_sha256": V4_SHA, "failure_sha256": FAILURE_SHA,
        "frozen_trials": len(proofs), "source_bindings": len(additions), "economic_rules_changed": False,
        "worker_identity_changed": False, "activation": "NOT_ACTIVATED", "canonical_writes": False}
    freeze(out / "freeze_receipt.json", receipt)
    verified_inputs(root)
    return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path('/opt/quant-fabric'))
    parser.add_argument("--failure-evidence", type=Path, required=True)
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    verified_original_artifacts(args.root, verified_inputs(args.root))
    raw = args.failure_evidence.read_bytes()
    if not legacy_indicator_failure(raw):
        raise ValueError("exact_failure_proof_required")
    if not args.freeze:
        print(json.dumps({"status": "PREIMAGE_CHECK_PASS", "writes": False, "parent_sha256": V5_SHA}))
        return
    if args.root.resolve() != Path('/opt/quant-fabric'):
        raise ValueError("production_publish_requires_exact_root")
    sys.path.insert(0, str(args.root / "10_scripts"))
    from deterministic_validator_metadata_artifact_producer import ensure_contracts
    from safe_task_ingestion import lookup_deterministic_validator_metadata_contract
    import research_artifact_revision_producer as producer

    def metadata_for(cid, path, contract_sha, old_task):
        ensure_contracts([{"candidate_id": cid, "contract_path": str(path), "loadable_contract": True,
            "market_type": "futures", "execution_asset": "BNB/USDT:USDT",
            "stage": "GOVERNED_DEVELOPMENT_PROGRAM", "candidate_stage": "discovery"}], write=True)
        result = lookup_deterministic_validator_metadata_contract(cid, contract_sha)
        if not result:
            raise ValueError("metadata_not_published")
        return result

    def publish_artifact(binding, old_task):
        with producer.LOCK_PATH.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            previous = producer.read_json(producer.PUBLICATION_STATE, {})
            result = producer.publish(binding, previous, write=True)
            if result.get("status") not in {"PUBLISHED", "UNCHANGED"} or not result.get("latest"):
                raise ValueError("artifact_publication_failed")
            state = copy.deepcopy(previous)
            state.setdefault("bindings", {})[binding["binding_id"]] = {
                **result, "published": True, "material_signature_sha256": result["latest"]["material_signature_sha256"]}
            producer.atomic_json(producer.PUBLICATION_STATE, state)
            return result["latest"]

    print(json.dumps(build(args.root, raw, metadata_for, publish_artifact), sort_keys=True))


if __name__ == "__main__":
    main()
