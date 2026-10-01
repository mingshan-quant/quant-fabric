"""Offline preparation/packing only. No deployment, native call, signing or registration."""
import argparse
import copy
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import socket
import sys

sys.dont_write_bytecode = True
SAFE_FIELDS = (
    "asset", "continuation", "model_consumption", "no_automatic_budget_refill",
    "no_automatic_economic_retry", "no_automatic_promotion", "no_real_funds",
    "old_allocations_modified", "owner_contract", "prompt_contract", "research_only",
    "research_profile", "review_consumer", "risk_limits", "sample_class",
    "schema_version", "mission_source", "sop_source", "stop_conditions",
    "template", "worker_identity", "worker_version",
)
BUDGET = ("max_proposals", "max_economic_executions", "max_model_seconds",
          "max_task_seconds", "max_concurrent_executions")
CAPS = BUDGET + ("max_output_tokens_per_call",)
CHOICES = ("allocate", "exclusive_new_reservation", "policy_id", "decision_id",
           "resource_id", "at_utc", "not_before", "expires_at", "resource_source_ids")
sha = lambda raw: hashlib.sha256(raw).hexdigest()
INSTALLED_SOURCES34_SHA256 = "a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211"


def require(ok, reason):
    if not ok:
        raise ValueError("native_intake:" + reason)


def raw(path, limit=1048576):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path and path.is_file()
            and path.stat().st_size <= limit, "physical_bounded_file")
    value = path.read_bytes()
    require(len(value) <= limit, "file_bound")
    return value


def decode(value):
    def unique(pairs):
        obj = {}
        for key, item in pairs:
            require(key not in obj, "duplicate_key")
            obj[key] = item
        return obj
    return json.loads(value, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "nonfinite_json"))


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode()


def ref(root, path):
    return {"path": str(path.relative_to(root)), "sha256": sha(raw(path))}


def save(root, path, value):
    require(path.is_relative_to(root) and path.resolve() == path, "output_path")
    with path.open("xb") as stream:
        stream.write(encoded(value))
        stream.flush()
        os.fsync(stream.fileno())
    return ref(root, path)


def identity21(root):
    import types
    path = root / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r13/receiver-compat/receiver_identity21.py'
    value = types.ModuleType('fixed_receiver_identity21')
    value.__file__ = str(path)
    source = raw(path)
    require(sha(source) == 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70', 'identity21_pin')
    exec(compile(source, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def installed(root, release, release_sha, code_root=None):
    require(code_root is None, 'no_staged_or_17_source_fallback')
    F, proof = installed_source_binding(root, release, release_sha)
    return F, copy.deepcopy(proof['source_pins'])


def source_factory34():
    import types
    path = Path(__file__).resolve().with_name('installed_sources34.py')
    source = raw(path)
    require(sha(source) == INSTALLED_SOURCES34_SHA256, 'installed_sources34_pin')
    factory = types.ModuleType('_intake34_installed_sources_factory')
    factory.__file__ = str(path)
    exec(compile(source, str(path), 'exec', dont_inherit=True), factory.__dict__)
    return factory


def installed_source_binding(root, release, release_sha):
    factory = source_factory34()
    F, proof = factory.installed(root, release, release_sha)
    require(isinstance(proof, dict)
            and proof['schema_version'] == 'installed_source_closure34_readback_v1',
            'source_acceptance_binding')
    require(proof['source_manifest'] == ref(root, release)
            and proof['source_manifest']['sha256'] == release_sha,
            'source_manifest_binding')
    for key in ('policy_epoch_used_for_source_identity', 'candidate_independently_accepted',
                'new_allocation', 'resource_reset', 'registered'):
        require(proof[key] is False, 'source_only_proof:' + key)
    require(isinstance(proof['signature'], dict)
            and set(proof['signature']) == {'path', 'sha256'}
            and isinstance(proof['registry_event_id'], str) and bool(proof['registry_event_id'])
            and all(isinstance(proof[k], str) and re.fullmatch('[0-9a-f]{64}', proof[k])
                    for k in ('registry_event_sha256', 'active_root_sha256'))
            and isinstance(proof['source_pins'], dict), 'source_acceptance_proof_fields')
    return F, copy.deepcopy(proof)


def recheck_source_binding(root, binding):
    factory = source_factory34()
    proof = factory.recheck(root, copy.deepcopy(binding))
    require(proof == binding, 'source_acceptance_changed')
    return copy.deepcopy(proof)


def evidence(root, F, index, historical_parent):
    require(set(index) == {"governance_candidates", "jev_scope_only", "context_only"}, "evidence_roles")
    require(all(isinstance(v, list) for v in index.values())
            and 0 < sum(map(len, index.values())) <= 16, "evidence_count")
    rows, total = [], 0
    restricted = {historical_parent["sha256"]} | {r["sha256"] for r in index["jev_scope_only"]}
    for role, refs in index.items():
        for i, source in enumerate(refs, 1):
            data = F.legacy.read_reference(root, source)
            total += len(data)
            require(len(data) <= 1048576 and total <= 2097152, "evidence_bytes")
            require(role != "governance_candidates" or source["sha256"] not in restricted,
                    "expired_parent_or_jev_not_general_resource")
            rows.append(dict(id=role + ":" + str(i), role=role, reference=source,
                             absolute_path=str(root / source["path"]), bytes=len(data)))
    return rows


def skeletons(F, old, material, registry_sha, floor, descriptors, predecessor):
    policy = {k: copy.deepcopy(old[k]) for k in SAFE_FIELDS}
    policy.update(policy_id=None, enabled=None, batch_id=F.BATCH, not_before=None, expires_at=None,
        canonical_floor=floor, budget={k: None for k in BUDGET},
        resource_bound={"maximum_reserved_worker_seconds": None}, **descriptors,
        finite_allocation={"schema_version": F.SCHEMA, "decision_id": None, "resource_id": None})
    resource = dict(schema_version=F.RESOURCE_SCHEMA, role=F.ROLE, mission=F.MISSION, batch=F.BATCH,
        resource_id=None, decision_id=None, policy_id=None, owner_source=policy["mission_source"],
        not_before=None, expires_at=None, source_references=None, exclusive=None, basis=None,
        no_refund=True, no_refill=True, no_carryover=True,
        limits={k: None for k in CAPS + ("max_model_calls", "maximum_reserved_worker_seconds")})
    decision = dict(schema_version=F.DECISION_SCHEMA, role=F.ROLE, mission=F.MISSION, batch=F.BATCH,
        decision_id=None, at_utc=None, verdict=None, policy=policy, resource_evidence=None,
        predecessor_policy=predecessor,
        registry_before_sha256=registry_sha, material=material,
        no_refund=True, no_refill=True, no_carryover=True)
    return dict(policy=policy, resource=resource, decision=decision)


def current(root, F, intake):
    require(sha(F.read_registry(root)) == intake["registry"]["sha256"], "registry_changed")
    require(F.legacy.canonical_floor(root) >= intake["canonical_floor"], "floor_rollback")
    require(F.old07(root) == intake["old07"], "old07_changed")
    F.settled_predecessor(root, intake["predecessor_policy"], F.legacy.decode(F.read_registry(root)))
    F.quiescent(root, F.legacy.decode(F.read_registry(root)))
    for row in intake["evidence"]:
        F.legacy.read_reference(root, row["reference"])
    R = importlib.import_module("canonical_delivery_registry")
    require(R.root_sha256() == intake["active_root_sha256"], "active_root_changed")


def prepare(root, out, release, release_sha, evidence_index, template, code_root=None):
    require(code_root is None, 'no_staged_or_17_source_fallback')
    F, source_binding = installed_source_binding(root, release, release_sha)
    pins = copy.deepcopy(source_binding['source_pins'])
    S = importlib.import_module("research_development_supply")
    M = importlib.import_module("research_development_material_reopen")
    G = importlib.import_module("research_development_governance")
    I = importlib.import_module("research_proposal_interface")
    V = importlib.import_module("research_supply_versions")
    C = importlib.import_module("research_material_contract")
    require(out.is_relative_to(root / "04_reports") and out.resolve() == out and not out.exists(),
            "fresh_report_directory")
    with (nullcontext() if code_root else S.lock(F.physical(root, "14_ledgers/.research_development_supply.lock"))), \
            (nullcontext() if code_root else S.lock(F.physical(root, "14_ledgers/.research_program_admission.lock"))):
        old_ref = F.old07(root)
        before = F.read_registry(root)
        registry = F.legacy.decode(before)
        pointer = registry["development_supply"]
        predecessor = {k: pointer[k] for k in ("path", "sha256")}
        F.settled_predecessor(root, predecessor, registry)
        old = F.object_ref(root, predecessor)
        F.quiescent(root, registry)
        initial = M.initial_material(root, old, pointer["initial_material"])["descriptor"]
        old_intent_path = root / Path(predecessor["path"]).parent / "registration-intent.json"
        old_intent = decode(raw(old_intent_path))
        material = (old_intent["bindings"]["material"] if predecessor == old_ref else
                    F.read_decision(root, old_intent["bindings"])["material"])
        require(all(material[k] == initial[k] for k in
                ("source_inputs", "specification_reference", "projection_reference")), "current_material_binding")
        for source in material["qualification_references"]:
            F.legacy.read_reference(root, source)
        for key in ("mission_source", "sop_source", "template"):
            F.legacy.read_reference(root, old[key])
        template_ref = ref(root, template)
        require(template_ref != old['template'], 'new_reviewed_template_required')
        F.legacy.read_reference(root, template_ref)
        renderer = F.object_ref(root, template_ref)['materializer']['dsl_source']
        require(renderer['sha256'] == pins['deterministic_hypothesis_dsl.py'],
                'current_template_renderer')
        F.legacy.read_reference(root, renderer)
        require(old["worker_identity"] == G.desired_worker_identity(root), "worker_changed")
        parent = F.object_ref(root, old_ref)["operational_allocation"]["predecessor_envelope"]
        parent_value = F.object_ref(root, parent)
        require(F.timestamp(parent_value["expires_at"]) <= datetime.now(timezone.utc), "parent_not_historical")
        rows = evidence(root, F, decode(raw(evidence_index)), parent)
        out.mkdir(parents=True)
        descriptors = {key: save(root, out / (key + ".json"), value) for key, value in (
            ("proposal_interface", I.interface_descriptor(code_root or root)),
            ("material_contract", C.descriptor(code_root or root)),
            ("consumer_version", V.consumer_descriptor(code_root or root)))}
        floor = F.legacy.canonical_floor(root)
        values = skeletons(F, old, material, sha(before), floor, descriptors, predecessor)
        values['policy']['template'] = copy.deepcopy(template_ref)
        C.verify_binding(root, values["policy"])
        intake = dict(schema_version="finite_native_intake_v2", not_authority=True,
            captured_at_utc=datetime.now(timezone.utc).isoformat(), root=str(root),
            helper_sha256=sha(raw(Path(__file__).resolve())),
            code_root=str(code_root or root),
            source_identity_status="INSTALLED_BYTES_VERIFIED",
            input_consistency="EXISTING_LOCKS",
            release=copy.deepcopy(source_binding['source_manifest']), source_pins=pins,
            source_acceptance_binding=source_binding, reviewed_policy_template=template_ref,
            registry=ref(root, root / F.REGISTRY), canonical_floor=floor, old07=old_ref,
            predecessor_policy=predecessor,
            old_intent=ref(root, old_intent_path), initial_material=pointer["initial_material"],
            active_root_sha256=importlib.import_module("canonical_delivery_registry").root_sha256(),
            historical_parent={"reference": parent, "expires_at": parent_value["expires_at"],
                               "authority_for_new_caps": False},
            inherited_policy_batch=old["batch_id"], evidence=rows, skeletons=values,
            unresolved={**{k: None for k in CHOICES}, "caps": {k: None for k in CAPS}},
            mechanical_fields=["model_calls=proposals", "worker_seconds=sum of reserved calls * seconds",
                               "duplicate IDs/windows", "resource hash/reference", "receiving/reference hashes"],
            retained_transport="Old pinned per-call profile restrictions only; not a new resource allowance",
            jev_boundary="Fresh Owner Jev scope is NOT general or unlimited research funding")
        current(root, F, intake)
        recheck_source_binding(root, source_binding)
        intake_ref = save(root, out / "intake.json", intake)
        for name, value in values.items():
            save(root, out / (name + ".skeleton.json"), value)
        save(root, out / "choices.skeleton.json", intake["unresolved"])
        request = native_request(out, intake_ref["sha256"])
        with (out / "request.draft.txt").open("x") as stream:
            stream.write(request)
        return {"intake": intake_ref, "request": ref(root, out / "request.draft.txt"),
                "native_called": False, "registered": False, "signed": False}


def fill(F, intake, choices):
    require(set(choices) == set(CHOICES) | {"caps"}, "choice_fields")
    require(choices["allocate"] is True and choices["exclusive_new_reservation"] is True,
            "no_affirmative_finite_decision")
    caps = choices["caps"]
    require(set(caps) == set(CAPS) and all(type(v) is int and v >= 0 for v in caps.values()), "caps")
    selected = choices["resource_source_ids"]
    available = {r["id"]: r["reference"] for r in intake["evidence"] if r["role"] == "governance_candidates"}
    require(isinstance(selected, list) and 0 < len(selected) <= len(available)
            and all(isinstance(v, str) and v in available for v in selected)
            and len(set(selected)) == len(selected), "resource_basis_choice")
    values = copy.deepcopy(intake["skeletons"])
    policy, resource, decision = (values[k] for k in ("policy", "resource", "decision"))
    policy.update(policy_id=choices["policy_id"], enabled=True,
                  not_before=choices["not_before"], expires_at=choices["expires_at"])
    policy["budget"] = {k: caps[k] for k in BUDGET}
    total = caps["max_proposals"] * caps["max_model_seconds"] + caps["max_economic_executions"] * caps["max_task_seconds"]
    policy["resource_bound"]["maximum_reserved_worker_seconds"] = total
    for key in ("decision_id", "resource_id"):
        policy["finite_allocation"][key] = choices[key]
        resource[key] = choices[key]
    resource.update(policy_id=policy["policy_id"], not_before=policy["not_before"],
        expires_at=policy["expires_at"], exclusive=True, source_references=[available[i] for i in selected],
        basis="NEW_EXCLUSIVE_RESERVATION_NOT_PREDECESSOR_BALANCE",
        limits={**caps, "max_model_calls": caps["max_proposals"], "maximum_reserved_worker_seconds": total})
    decision.update(policy=policy, decision_id=choices["decision_id"], at_utc=choices["at_utc"],
                    verdict="ALLOCATE_EXCLUSIVE_FINITE_RESEARCH")
    F.directory(policy)
    F.validate_policy(policy, datetime.now(timezone.utc))
    return values


def native_capture(root, receipt_path, receipt_sha, intake_sha, choices_raw, mission):
    """Verify existing native-run/v1 custody, not governance authority."""
    data = raw(receipt_path)
    require(sha(data) == receipt_sha, "capture_hash")
    require(receipt_path.is_relative_to(root / "04_reports"), "capture_scope")
    receipt = decode(data)
    require(receipt["schema"] == "native-run/v1"
            and receipt["authority"] == "capture_only_not_acceptance", "capture_schema")
    files = {"receipt": ref(root, receipt_path)}

    def captured(name, entry, limit=1048576):
        filename = entry["file"]
        require(isinstance(filename, str) and Path(filename).name == filename, "capture_file_scope")
        path = receipt_path.parent / filename
        value = raw(path, limit)
        require(sha(value) == entry["sha256"] and len(value) == entry.get("bytes", len(value)),
                "capture_file_hash:" + name)
        files[name] = {"path": str(path.relative_to(root)), "sha256": sha(value)}
        return value

    manifest = decode(captured("manifest", {"file": "manifest.json", "sha256": receipt["manifest_sha256"]}))
    execution_path = receipt_path.parent / "execution.json"
    execution_raw = raw(execution_path)
    execution = decode(execution_raw)
    files["execution"] = {"path": str(execution_path.relative_to(root)), "sha256": sha(execution_raw)}
    require(execution == receipt["execution"] and execution["raw_complete"] is True
            and type(execution["native_exit_code"]) is int and execution["native_exit_code"] == 0
            and execution["origin"] == "observed_process" and execution["reason"] == "exited"
            and execution["error"] is None and execution["wrapper_signal"] is None,
            "native_not_finished_exit0")
    binding = receipt["binding"]
    require(manifest["schema"] == "native-run/v1" and manifest["mode"] == "run"
            and manifest["binding"] == binding and binding["task_id"] == mission
            and binding["source_id"] == "existing-hermes-governance-acceptor"
            and binding["authorization_ref"] == "intake-sha256:" + intake_sha, "capture_intake_binding")
    # Existing wrapper's 8 MiB stream ceiling is a custody bound, not a research cap.
    stdout = captured("stdout", receipt["raw"]["stdout"], 8388608)
    captured("stderr", receipt["raw"]["stderr"], 8388608)
    require(not receipt["raw"]["stdout"]["issues"] and not receipt["raw"]["stderr"]["issues"]
            and receipt["result_available"] is True, "capture_incomplete")
    result_raw = captured("result", receipt["result_slice"])
    span = receipt["result_slice"]["stdout_byte_range"]
    require(isinstance(span, list) and len(span) == 2 and all(type(i) is int for i in span)
            and 0 <= span[0] < span[1] == len(stdout) and stdout[span[0]:span[1]] == result_raw,
            "capture_result_slice")
    result = decode(result_raw)
    session = receipt["session_id"]
    require(isinstance(session, str) and bool(session) and result["session_id"] == session
            and manifest.get("expected_session_id") in (None, session), "capture_session")
    require(result["type"] == "result" and type(result["exit_code"]) is int
            and result["exit_code"] == 0, "native_result_failed")
    require(isinstance(result["text"], str) and result["text"].encode("utf-8") == choices_raw,
            "choices_not_exact_native_final")
    require(isinstance(decode(choices_raw), dict), "native_final_json_object")
    return dict(authority="capture_only_not_acceptance", session_id=session, binding=binding,
                execution=execution, files=files)


def pack(intake_path, intake_sha, choices_path, capture_path, capture_sha):
    data = raw(intake_path)
    require(sha(data) == intake_sha, "intake_hash")
    intake = decode(data)
    require(intake["not_authority"] is True and intake["schema_version"] == "finite_native_intake_v2"
            and intake["helper_sha256"] == sha(raw(Path(__file__).resolve())), "intake_identity")
    root, out = Path(intake["root"]), intake_path.parent
    require(out.is_relative_to(root / "04_reports") and choices_path.parent == out, "native_artifact_scope")
    staged = False
    require(intake["source_identity_status"] == "INSTALLED_BYTES_VERIFIED"
            and intake['code_root'] == str(root), "source_status")
    release_ref = intake['release']
    require(isinstance(release_ref['path'], str) and not Path(release_ref['path']).is_absolute()
            and '..' not in Path(release_ref['path']).parts, 'source_manifest_scope')
    release = root / release_ref['path']
    F, source_binding = installed_source_binding(root, release, release_ref['sha256'])
    pins = copy.deepcopy(source_binding['source_pins'])
    require(source_binding == intake['source_acceptance_binding'], 'source_acceptance_changed')
    require(pins == intake["source_pins"], "source_pins_changed")
    require(intake['reviewed_policy_template'] == intake['skeletons']['policy']['template'],
            'reviewed_template_binding')
    F.legacy.read_reference(root, intake['reviewed_policy_template'])
    importlib.import_module('research_material_contract').verify_binding(root, intake['skeletons']['policy'])
    choices_raw = raw(choices_path)
    capture = native_capture(root, capture_path, capture_sha, intake_sha, choices_raw, F.MISSION)
    values = fill(F, intake, decode(choices_raw))
    S = importlib.import_module("research_development_supply")
    with (nullcontext() if staged else S.lock(F.physical(root, "14_ledgers/.research_development_supply.lock"))), \
            (nullcontext() if staged else S.lock(F.physical(root, "14_ledgers/.research_program_admission.lock"))):
        current(root, F, intake)
        recheck_source_binding(root, source_binding)
        native = out / "native"
        require(native.resolve() == native and not native.exists(), "native_artifacts_already_exist")
        native.mkdir()
        # Main's deterministic assembly of native choices, not a signature or authority.
        policy_ref = save(root, native / "policy.json", values["policy"])
        resource_ref = save(root, native / "resource.json", values["resource"])
        values["decision"]["resource_evidence"] = resource_ref
        decision_ref = save(root, native / "decision.json", values["decision"])
        receiving_ref = save(root, native / "receiving.json", dict(
            schema_version="hermes_versioned_finite_receiving_v1", mission=F.MISSION, batch=F.BATCH,
            decision=decision_ref, status="RECEIVED_NOT_ACCEPTANCE"))
        decision = F.read_decision(root, dict(decision=decision_ref, receiving=receiving_ref, qualification=None))
        F.resource(root, decision)
        if not staged:
            F.material(root, decision)
            importlib.import_module("research_supply_versions").verify_current(root, values["policy"])
            importlib.import_module("research_material_contract").verify_binding(root, values["policy"])
        else:
            # Revalidate frozen material, not a claim of installed new consumers.
            importlib.import_module("research_development_material_reopen").initial_material(
                root, F.object_ref(root, intake["predecessor_policy"]), intake["initial_material"])
        current(root, F, intake)
        require(raw(choices_path) == choices_raw, "choices_changed")
        for source in capture["files"].values():
            require(sha(raw(root / source["path"], 8388608)) == source["sha256"], "capture_changed")
        require(raw(intake_path) == data, "intake_changed")
        recheck_source_binding(root, source_binding)
        receipt = dict(status="NATIVE_BODY_PACKED_NOT_SIGNED_NOT_REGISTERED",
            intake=ref(root, intake_path), native_choices=ref(root, choices_path),
            native_capture=capture,
            policy=policy_ref, resource=resource_ref, decision=decision_ref, receiving=receiving_ref,
            source_identity_status=intake["source_identity_status"],
            source_pins=pins, source_acceptance_binding=source_binding,
            signed=False, registered=False, acceptance=False)
        save(root, native / "packing-receipt.json", receipt)
        return receipt


def native_request(out, intake_sha):
    return f"""Same Mission: actual finite resource governance, not another template review.
Read {out / 'intake.json'} once with terminal. SHA256 is {intake_sha}.
STAGED_NOT_INSTALLED pins, when present, describe final candidate bytes only. They do not claim deployment
or engineering qualification and do not block your actual resource choice. Activation remains separately gated.
Use only its exact indexed evidence paths; no find/search/history scans. Pins are computed, not model work.
Determine whether your current delegated authority and cited evidence justify ONE exclusive finite research
reservation. Expired r10 is historical only. Fresh Owner Jev authorization is scope-specific, NOT general
or unlimited research funds. Old07's two spent tickets remain spent; no economic-slot conversion/refund.
No budget, expiry or resource authority is selected in the skeletons. Only fill the enumerated unresolved
choices. Retained risk/profile fields are restrictions, not funding.
If allocating, your FINAL response must be exactly ONE JSON object with these keys and no others:
{json.dumps(list(CHOICES) + ['caps'])}
The caps object must contain exactly: {json.dumps(list(CAPS))}.
Use true for allocate/exclusive_new_reservation only for your actual affirmative finite decision;
provide actual IDs, UTC dates, selected governance_candidates IDs and all six explicit finite integer caps.
Do not include markdown fences, a receipt, rationale fields or any surrounding prose in the final JSON.
If unsupported, FINAL JSON is {{"allocate": false, "missing_authority_or_evidence": ["exact blocker"]}}.
Do not manufacture numbers or another template. WITHHOLD is not packable as a grant.
Output FINAL JSON ONLY: do not write any artifact, script, config or choices file, and do not run pack.
Main, not Hermes, preserves the complete raw streams, session and original native-run/v1 receipt;
validates finished native execution and result exit0; extracts final text unchanged; and runs its
pre-reviewed deterministic packer under existing authorization. All hash/arithmetic work belongs to Main.
That packing receipt records output custody only, not self-authority, a signature or acceptance.
A rejected action must remain rejected: do not bypass a gate, retry via another route, or restart a
stopped attempt. Report an actual blocker as WITHHOLD. Submission exit0 alone is not native completion.
Do not call providers for research, dispatch, sign engineering acceptance, or activate resources.
Later independent qualification, existing qualified Hermes signature and original canonical Registry
consumption remain required for the exact packed decision before registration or activation.
Main supplies native execution limits through its existing reviewed invocation; none are new research caps.
"""


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--root", type=Path, default=Path("/opt/quant-fabric"))
    p.add_argument("--code-root", type=Path, help="Forbidden: staged sources are not accepted")
    for name in ("out", "release", "evidence-index", "template"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--release-sha256", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--intake", type=Path, required=True)
    p.add_argument("--intake-sha256", required=True)
    p.add_argument("--choices", type=Path, required=True)
    p.add_argument("--capture-receipt", type=Path, required=True)
    p.add_argument("--capture-sha256", required=True)
    args = parser.parse_args()
    require(socket.gethostname() == "cloud-hub-01", "hub_identity")
    result = (prepare(args.root, args.out, args.release, args.release_sha256, args.evidence_index,
                      args.template, args.code_root)
              if args.mode == "prepare" else pack(args.intake, args.intake_sha256, args.choices,
                                                  args.capture_receipt, args.capture_sha256))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
