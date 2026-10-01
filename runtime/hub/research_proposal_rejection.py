"""Classify one consumed malformed proposal; no acceptance, retry or refund.

Requires upstream canonical custody, authenticated claim/task/input binding AND
runtime attestation matching the frozen require_research_worker_identity. Raw
helper proof cannot independently authenticate a Worker. No positive verifier
is imported or altered. Unknown/missing/conflicting proof returns False.
"""
import hashlib
import json
import re


FAILURE = "QF_STRUCTURED_OUTPUT_INVALID"
PROFILE = "qf_research_only_profile_v122"
COMPLETION = {"contract": "qf_structured_completion_v130", "reasoning_effort": "none",
              "response_format": "json_object", "thinking": "disabled"}
POLICY = {"contract": PROFILE, "max_requests": 1, "max_tokens": 8192,
          "max_output_bytes": 131072, "timeout_seconds": 240, "tools": [], "retries": 0}
SHA = re.compile(r"[0-9a-f]{64}\Z")
SESSION = re.compile(r"session-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")


def _require(condition):
    if not condition:
        raise ValueError("unverified_malformed_proposal")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(value, **kwargs):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, **kwargs).encode()


def _hash(value):
    _require(isinstance(value, str) and SHA.fullmatch(value) is not None)
    return value


def _int(value, low, high):
    _require(type(value) is int and low <= value <= high)
    return value


def _same(actual, expected):
    # JSON comparison also rejects bool/int equivalence in policy/count fields.
    _require(_json(actual, sort_keys=True) == _json(expected, sort_keys=True))


def _bound_input(expected, task_id):
    nonce = expected["challenge_nonce"]
    request_text = expected["research_request"]
    _require(isinstance(nonce, str) and bool(nonce))
    _require(isinstance(request_text, str) and bool(request_text.strip()))
    artifact = expected["input_artifact"]
    request = {"task_id": task_id, "research_request": request_text,
               "input_artifact": artifact, "freqtrade_reference": expected["freqtrade_reference"],
               "challenge_nonce": nonce}
    # Exact Worker132 Windows Path.write_text serialization, including CRLF.
    raw = _json(request, indent=2).decode().replace("\n", "\r\n").encode()
    request_sha = _sha(raw)
    prompt = (
        "Research-only task. Do not use tools, files, shell, network, exchange data, credentials, or trading actions. "
        "Use only the supplied non-fixture observation artifact. Do not invent missing values. "
        "Return exactly one JSON object with keys: mechanism_class, hypothesis, directional_bias, abstain, evidence_used, "
        "uncertainty, falsifiers, data_limitations, freqtrade_followup, challenge_nonce, input_request_sha256, non_fixture_guard. "
        "mechanism_class, hypothesis, directional_bias, uncertainty and challenge_nonce are strings; "
        "abstain and non_fixture_guard are booleans; evidence_used, falsifiers and data_limitations are lists of strings. "
        "freqtrade_followup is a JSON object. Any execution_contract inside it is a data-only JSON object, never Python or shell code. "
        "Set non_fixture_guard to true only because the supplied artifact is not a fixed fixture. "
        "The challenge_nonce and input_request_sha256 must be copied exactly. If evidence is insufficient, abstain=true. "
        "Assess whether the observations justify a falsifiable research hypothesis, not a trade. "
        f"Task-specific research request: {request_text.strip()}. "
        f"challenge_nonce={nonce}; input_request_sha256={request_sha}; supplied_artifact="
        + json.dumps({"asset": artifact.get("asset"), "market_type": artifact.get("market_type"),
                      "observed_at_utc": artifact.get("observed_at_utc"),
                      "source_artifact_sha256": artifact.get("source_artifact_sha256"),
                      "observations": artifact["observations"],
                      "freqtrade_reference": expected["freqtrade_reference"] or {}},
                     ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    )
    return request_sha, _sha(prompt.encode()), _sha(nonce.encode())


def _classify(ev, expected):
    profile = expected["require_research_profile"]
    worker = expected["require_research_worker_identity"]
    version = re.fullmatch(r"1\.1\.23\.(\d+)", worker["version"])
    _require(version is not None and 130 <= int(version[1]) <= 132)
    for key in ("source_hash", "package_hash", "manifest_identity_hash"):
        _hash(worker[key])
    _same(profile["completion_policy"], COMPLETION)
    completion_sha = _sha(_json(COMPLETION, separators=(",", ":")))
    _require(profile["completion_policy_sha256"] == completion_sha)
    _same(profile["policy"], POLICY)
    _require(profile["contract"] == PROFILE)
    _require(profile["route_selection_basis"] == "CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN")
    _require(ev["task_type"] == "deepseek_harness_real_research" and ev["node_id"] == "local-01")
    _require(ev["task_id"] == expected["dedup_key"] and bool(ev["task_id"]))
    for flag in ("research_only", "live_forbidden", "trading_forbidden", "no_exchange_data", "no_trade_guard"):
        _require(expected[flag] is True and ev[flag] is True)
    _require(ev["declared_release_tag"] == expected["expected_release_tag"])
    _require(ev["official_repository"] == "deepseek-ai/deepseek-harness")
    _same(ev["input_artifact"], expected["input_artifact"])
    a = ev["research_artifact"]
    run, probe = a["run"], ev["probe"]
    pre, proof = run["profile_preflight"], run["profile_proof"]
    # Helper completed and reported the inner guard's failure; not a timeout.
    _require(_int(probe["returncode"], 0, 0) == 0 and probe["timeout"] is False and probe["stderr"] == "")
    _require(_int(run["returncode"], 1, 1) == 1 and run["timeout"] is False)
    _require(proof["failure"] == FAILURE and proof["completed"] is False)
    _require(proof["finish_kind"] == "stop" and proof["turn_end_kind"] == "completed")
    _require(run["structured_decode_error"] == "JSONDecodeError:invalid_or_incomplete_json")
    _require(run["structured_output_complete"] is False and run["stdout_tail_truncated"] is False)
    _require(run["stdout_tail"] == "" and _int(run["stdout_chars"], 0, 0) == 0)
    _require(run["stdout_sha256"] == _sha(b""))
    _require(run["stderr_tail"] == FAILURE + "\n" and run["stderr_chars"] == len(FAILURE) + 1)
    _require(run["stderr_sha256"] == _sha((FAILURE + "\n").encode()))
    for obj in (ev, a):
        for flag in ("status_ok", "response_schema_valid", "challenge_nonce_match", "non_fixture_guard"):
            _require(obj[flag] is False)
        _require(obj["failure_reason"] == "real_research_contract_failed")
        _require(obj["model_usage_observable"] is True)
    _require(a["result_status"] == "failed" and a["capability_proven"] is False)
    _same(ev["model_response"], {})
    _same(a["parsed_response"], {})
    _require(ev["model_output_sha256"] == _sha(b"{}"))
    _require(ev["output_envelope_sha256"] == _sha(_json(a, sort_keys=True)))
    for flag in ("input_binding_valid", "helper_execution_valid", "research_profile_guard_valid"):
        _require(ev[flag] is False)
    _require(run["model_input_binding_valid"] is False and run["profile_guard_valid"] is False)
    _require(pre["status_ok"] is True and pre["credentials_read_or_copied"] is False)
    _require(pre["provider_config_changed"] is False and _int(pre["model_calls"], 0, 0) == 0)
    _require(pre["actual_execution"] == "MODEL_FREE_SOURCE_CHECK" and pre["target_behavior"] == "NOT_RUN")
    for obj in (pre, proof):
        _require(obj["contract"] == PROFILE)
        _same(obj["policy"], POLICY)
        _same(obj["completion_policy"], COMPLETION)
        _require(obj["completion_policy_sha256"] == completion_sha)
        for field in ("error", "errors", "failure_code", "security_failure"):
            _require(not obj.get(field))
    identity = proof["identity"]
    _require(identity["actual_execution"] == "MODEL_FREE_SOURCE_CHECK")
    for field in ("guard_sha256", "pins_sha256"):
        _require(pre[field] == identity[field] == _hash(profile[field]))
    _same(pre["reviewed_packages"], identity["reviewed_packages"])
    _require(bool(pre["reviewed_packages"]))
    for field in ("model_requests", "request_attempts", "wire_requests", "wire_effort_fields"):
        _int(proof[field], 1, 1)
    _int(proof["tool_schemas"], 0, 0)
    _int(proof["request_max_tokens"], 8192, 8192)
    _require(proof["request_reasoning_effort"] == "none" and proof["adapter_reasoning_effort"] == "off")
    _require("structured_output_valid" not in proof or proof["structured_output_valid"] is False)
    route = {"provider": proof["selected_provider"], "model": proof["selected_model"]}
    _require(route["provider"] == "deepseek-official")
    model = route["model"]
    _require(isinstance(model, str) and 0 < len(model) <= 256 and all(32 < ord(c) < 127 for c in model))
    if "approved_route" in profile:
        _same(route, profile["approved_route"])
    _same(proof["wire_policy"], {"max_tokens": 8192, "model": model, "reasoning_effort": "none",
                                  "response_format": "json_object", "thinking": "disabled"})
    request_sha, prompt_sha, nonce_sha = _bound_input(expected, ev["task_id"])
    _require(ev["input_request_sha256"] == a["input_request_sha256"] == proof["input_sha256"] == request_sha)
    _require(a["prompt_sha256"] == a["transport_prompt_sha256"] == proof["prompt_sha256"] == prompt_sha)
    _require(proof["nonce_sha256"] == nonce_sha)
    artifact_sha = _sha(_json(expected["input_artifact"], sort_keys=True, separators=(",", ":")))
    _require(ev["received_artifact_sha256"] == a["received_artifact_sha256"] == artifact_sha)
    _require(a["source_artifact_sha256"] == _hash(expected["input_artifact"]["source_artifact_sha256"]))
    _require(a["prompt_transport_contract"] == a["prompt_transport"]["contract"] == "reviewed_node_entry_direct_argv_no_shell_v1")
    _require(a["prompt_transport"]["shell"] is False)
    _require(run["usage_guard_session_match"] is True)
    _require(isinstance(proof["session_id"], str) and SESSION.fullmatch(proof["session_id"]))
    _int(proof["assistant_event_seq"], 1, 10**9)
    usage = proof["usage"]
    raw_input = _int(usage["inputTokens"], 1, 10**9)
    cache = _int(usage.get("cacheReadTokens", 0), 0, 10**9)
    output = _int(usage["outputTokens"], 1, 8192)
    _int(usage.get("reasoningTokens", 0), 0, 0)
    total = _int(usage["totalTokens"], 1, 10**9)
    _require(total == raw_input + cache + output and proof["output_tokens"] == output)
    _int(proof["output_tokens"], 1, 8192)
    size = _int(proof["output_bytes"], 1, 131072)
    _require(_int(proof["response_text_bytes"], 1, 131072) == _int(proof["text_bytes"], 1, 131072) == size)
    normalized = dict(prompt_tokens=raw_input + cache, completion_tokens=output,
                      cache_read_tokens=cache, reasoning_tokens=0, total_tokens=total)
    _same(ev["usage"], a["usage"])
    observed = a["usage"]
    _same({k: observed[k] for k in normalized}, normalized)
    _int(observed["usage_records"], 1, 1)
    _same(observed["usage_decode_errors"], [])
    _same(observed["usage_attribution_errors"], [])
    _require(observed["usage_accounting_contract"] == "official_session_attempt_accounting_v129")
    _require(observed["usage_observation_source"] == "deepseek_harness_session_persistence_jsonl")
    _require(observed["session_overlay_sha256"] == _hash(pre["overlay_sha256"]))
    refs, artifacts = observed["usage_record_refs"], observed["session_artifacts"]
    _require(isinstance(refs, list) and len(refs) == 1 and isinstance(artifacts, list) and len(artifacts) == 1)
    ref, artifact = refs[0], artifacts[0]
    _require(ref["type"] == "assistant/message" and ref["seq"] == proof["assistant_event_seq"])
    _require(ref["relative_path"] == artifact["relative_path"])
    _require(ref["relative_path"].split("/")[-2:] == [proof["session_id"], "session.jsonl"])
    _require(ref["file_sha256"] == _hash(artifact["sha256"]) and artifact["decoder"] == "raw-jsonl")
    _hash(observed["session_artifact_sha256"])
    return {"contract": "verified_malformed_proposal_v1", "classification": "CONSUMED_INVALID_MODEL_OUTPUT",
            "failure": FAILURE, "task_id": ev["task_id"], "model_requests": 1,
            "wire_requests": 1, "request_attempts": 1, "usage": normalized,
            "input_request_sha256": request_sha, "prompt_sha256": prompt_sha,
            "nonce_sha256": nonce_sha, "completion_policy_sha256": completion_sha,
            "selected_route": route, "session_id": proof["session_id"],
            "output_bytes": size, "pinned_worker_identity": dict(worker),
            "proof_scope": "UPSTREAM_AUTHENTICATED_CUSTODY_PLUS_CLIENT_GUARD_AND_SESSION_USAGE",
            "provider_served_identity": "UNVERIFIED", "proposal_valid": False,
            "economic_evidence": False, "retry_authorized": False, "refund_authorized": False}


def verified_malformed_proposal(ev, expectedparams):
    """Return narrow negative-disposition proof or False; never complete success."""
    try:
        return _classify(ev, expectedparams)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError):
        return False
