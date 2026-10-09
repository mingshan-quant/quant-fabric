"""Pure, exact legacy failure and UTC-unit successor proof; no admission authority."""
import ast
import copy
import hashlib
import json

V4 = "carry-cashflow-development-20260909-v4"
V5 = "carry-cashflow-development-20260909-v5"
V6 = "carry-cashflow-development-20260909-v6"
V4_SHA = "4356e6db9d3c04061bcf29375818f636e2162ba64673e6447484fa55340d0444"
V5_SHA = "02fa22e6a18040be6f441c7d5b48cad9ab8ac11279e980caf54dd81937e2a1d2"
FAILED_TASK = "root-ascent-20260909-carry-001-r1"
FAILURE_SHA = "73c9bf859a4016ca741764b1a660ba0dba5e28ef7710327b7849f675c5ce44e7"
ERROR = "pandas.errors.MergeError: incompatible merge keys [0] datetime64[ms, UTC] and datetime64[us, UTC], must be the same type"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def normalize_source(source):
    for target in ("funding", "data"):
        old = '{0}["date"] = pd.to_datetime({0}["date"], utc=True)'.format(target)
        if source.count(old) != 1:
            raise ValueError("date_assignment_not_unique")
        source = source.replace(old, old + '.astype("datetime64[ns, UTC]")')
    return source


def normalization_proof(before, after):
    expected = normalize_source(before)
    if ast.dump(ast.parse(expected), include_attributes=False) != ast.dump(ast.parse(after), include_attributes=False):
        raise ValueError("not_only_two_utc_ns_casts")
    # Byte equality also excludes extra comments/directives or hidden source edits.
    if expected != after:
        raise ValueError("unexpected_source_bytes")
    return {"schema": "utc_ns_two_assignments_only_v1", "before_sha256": sha(before.encode()),
            "after_sha256": sha(after.encode()), "changed_assignments": ["funding.date", "data.date"],
            "economic_logic_changed": False}


def legacy_indicator_failure(raw):
    if not isinstance(raw, bytes) or sha(raw) != FAILURE_SHA:
        return False
    ev = json.loads(raw)
    structured = ev.get("structured_backtest_result") or {}
    cash = structured.get("trade_cashflow_evidence") or {}
    command = ev.get("backtest_command") or {}
    return (ev.get("task_id") == FAILED_TASK and ev.get("node_id") == "local-01"
        and ev.get("status_ok") is False and ev.get("result_status") == "failed"
        and ev.get("external_fetch_allowed") is False and not ev.get("backtest_result_file")
        and (ev.get("research_input_artifact") or {}).get("ok") is True
        and (ev.get("data_prepare") or {}).get("source_mode") == "hub_prepared_offline"
        and command.get("returncode") == 1 and command.get("timeout") is False
        and command.get("stderr", "").rstrip().endswith(ERROR)
        and "self.strategy.advise_all_indicators(data)" in command["stderr"]
        and "in populate_indicators" in command["stderr"]
        and cash.get("status") == "INVALID" and cash.get("valid") is False
        and cash.get("complete") is False and cash.get("totals") is None
        and cash.get("trades") == [] and cash.get("transactions") == []
        and not cash.get("input_sha256")
        and cash.get("count") == {"observed": None, "declared": None, "emitted": 0}
        and not any(structured.get(k) is not None for k in
            ("total_trades", "trade_count", "profit_total", "profit_abs", "profit_total_abs")))


def prove_intent(previous, successor, old_contract, new_contract):
    """Exact frozen payload proof, not a wildcard economic-identity exclusion."""
    old, new = previous["params"], successor["params"]
    proof = normalization_proof(old["strategy_file_content"], new["strategy_file_content"])
    cid = old["candidate_id"].replace(V4, V6)
    expected_contract = copy.deepcopy(old_contract)
    expected_contract.update(candidate_id=cid, research_program_id=V6, artifact_sha256=proof["after_sha256"])
    if new_contract != expected_contract:
        raise ValueError("strategy_contract_semantics_changed")
    if new["strategy_contract_sha256"] != sha((json.dumps(new_contract, sort_keys=True, indent=2) + "\n").encode()):
        raise ValueError("strategy_contract_hash_mismatch")
    if new["candidate_contract_path"] != "/opt/quant-fabric/11_packages/research_programs/" + V6 + "/" + cid + ".contract.json":
        raise ValueError("strategy_contract_successor_path")
    metadata = copy.deepcopy(old["deterministic_validator_metadata"])
    metadata.update(candidate_id=cid, strategy_contract_sha256=new["strategy_contract_sha256"])
    metadata.pop("execution_contract_sha256")
    metadata["execution_contract_sha256"] = digest(metadata)
    if new["deterministic_validator_metadata"] != metadata:
        raise ValueError("metadata_changed_beyond_source_binding")
    spec, prior = new["research_input_artifact"], old["research_input_artifact"]
    identity = copy.deepcopy(prior["research_identity"])
    identity.update(candidate_id=cid, strategy_artifact_sha256=proof["after_sha256"],
        strategy_contract_sha256=new["strategy_contract_sha256"],
        execution_contract_sha256=metadata["execution_contract_sha256"])
    if spec["research_identity"] != identity or spec["research_identity_sha256"] != digest(identity):
        raise ValueError("input_identity_binding")
    for key in ("source_hashes", "requested_window", "time_semantics", "required_components",
                "source_mode", "artifact_type", "producer_node", "consumer_nodes", "economic_evidence",
                "canonical_acceptor", "task_writer"):
        if spec.get(key) != prior.get(key):
            raise ValueError("input_material_or_scope_changed:" + key)
    if spec["artifact_id"] != cid or spec["binding_id"] != cid:
        raise ValueError("input_successor_identity")
    expected = copy.deepcopy(previous)
    expected["task_id"] = previous["task_id"] + "-compat1"
    p = expected["params"]
    p.update(strategy_file_content=new["strategy_file_content"],
        strategy_file_sha256=proof["after_sha256"], strategy_artifact_sha256=proof["after_sha256"],
        strategy_contract_sha256=new["strategy_contract_sha256"], candidate_id=cid, strategy_artifact_id=cid,
        candidate_contract_path=new["candidate_contract_path"], deterministic_validator_metadata=metadata,
        execution_contract_sha256=metadata["execution_contract_sha256"],
        research_input_artifact=spec, data_fingerprint=spec["bundle_sha256"])
    if expected != successor:
        raise ValueError("successor_payload_changed_beyond_verified_bindings")
    proof.update(previous_task_sha256=digest(previous), successor_task_sha256=digest(successor),
                 original_source_hashes=prior["source_hashes"], conceptual_identity_changed=False)
    return proof


def legacy_custody(raw, index, claim, latest, related_indices, history_complete=False):
    """Caller supplies complete canonical history under its existing lock.

    Never read another outcome: any additional received body for this failed task
    blocks reopening until separately audited. This function cannot dispatch.
    """
    if history_complete is not True:
        raise ValueError("complete_canonical_history_required")
    if not legacy_indicator_failure(raw):
        raise ValueError("not_exact_legacy_indicator_failure")
    auth = index.get("producer_attestation") or {}
    runtime = auth.get("runtime_identity") or {}
    expected = claim["params"]["require_cashflow_worker_identity"]
    if (index.get("task_id") != FAILED_TASK or index.get("evidence_type") != "freqtrade_min_backtest"
        or index.get("content_sha256") != FAILURE_SHA or latest.get("task_id") != FAILED_TASK
        or latest.get("status") != "failed" or claim.get("task_id") != FAILED_TASK
        or not claim.get("claim_id") or auth.get("attestation_status") != "VERIFIED"
        or auth.get("authenticated_scope") != "node_bound" or auth.get("runtime_identity_match") is not True
        or auth.get("conflicts") or (auth.get("lineage") or {}).get("task_id") != FAILED_TASK
        or (auth.get("lineage") or {}).get("claim_id") != claim["claim_id"]
        or (auth.get("lineage") or {}).get("evidence_id") != index.get("evidence_id")
        or int(index.get("kernel_commit_seq", 0)) <= int(claim.get("_v8_commit_seq", 0))
        or runtime.get("worker_version", "").lstrip("Vv") != expected["version"]
        or any(runtime.get(k) != expected[k] for k in ("package_hash", "source_hash", "manifest_identity_hash"))):
        raise ValueError("legacy_failure_custody_unproven")
    known = {FAILED_TASK: FAILURE_SHA,
        "root-ascent-20260909-carry-001": "3dde74de1d0d6725f64b6bf5ecad04fb12c75fb4bc17d6b209e2283a03b27a4e"}
    if not any(r.get("task_id") == FAILED_TASK for r in related_indices) or any(
            r.get("task_id") not in known or r.get("content_sha256") != known[r["task_id"]] for r in related_indices):
        raise ValueError("additional_or_missing_evidence_blocks_replay")
    return {"schema": "exact_indicator_compatibility_reopen_v1", "task_id": FAILED_TASK,
        "evidence_sha256": FAILURE_SHA, "maximum_compatibility_successors": 1,
        "economic_outcome": False, "dispatch_authorized": False}


def replay_guard(raw, index, claim, latest, related_indices, successor_rows, history_complete=False):
    proof = legacy_custody(raw, index, claim, latest, related_indices, history_complete)
    if successor_rows:
        raise ValueError("compatibility_successor_already_admitted")
    return proof
