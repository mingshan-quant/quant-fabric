"""Pure, offline model-proposal -> existing governed program materialization.

Trusted caller owns the template, policy, identities and allocation. The proposal
is untrusted data. No authority/registry/ledger/network writes are performed.
The package-manifest is the final commit marker; interrupted writes can replay.
"""
import ast
import copy
import importlib.util
import json
import math
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from artifact_rebind_template import canonical, digest, rebind, require, sha

SAMPLE = "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"
SCHEMA = "governed_research_program_v1"
COLUMNS = {"open", "high", "low", "close", "volume"}
KINDS = {"MECHANISM", "MECHANISM_IMPROVEMENT", "EVALUATOR_CALIBRATION", "REPLICATION", "BASELINE"}
INFO_ROLES = {"NEW_INFORMATION_RELATION", "EXISTING_MECHANISM_IMPROVEMENT", "REPLICATION", "EVALUATOR_CALIBRATION"}
SHA = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,120}")


def encoded(value):
    return canonical(value) + b"\n"


def ref(value):
    require(isinstance(value, dict) and isinstance(value.get("path"), str)
            and bool(SHA.fullmatch(str(value.get("sha256", "")))), "reference_shape")
    return {"path": value["path"], "sha256": value["sha256"]}


def read_reference(value):
    value = ref(value)
    p = Path(value["path"])
    require(p.is_file() and p.stat().st_size <= 32*1024*1024, "reference_size_or_missing")
    raw = p.read_bytes()
    require(sha(raw) == value["sha256"], "reference_hash:" + p.name)
    return raw


def timestamp(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "timestamp_timezone")
    return parsed.astimezone(timezone.utc)


def integer(value, minimum, maximum, label):
    require(type(value) is int and minimum <= value <= maximum, label)
    return value


def number(value, minimum, maximum, label):
    require(type(value) in (int, float) and math.isfinite(value)
            and minimum <= value <= maximum, label)
    return value


def keys(value, allowed, label):
    require(isinstance(value, dict) and not set(value)-set(allowed.split()), label)


def _dsl_module(reference):
    raw = read_reference(reference)
    name = "qf_materializer_dsl_" + sha(raw)
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, reference["path"], "exec"), module.__dict__)
    return module


def _immutable_file(target, body):
    """A crash can strand a .tmp, never a truncated committed artifact."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        require(not target.is_symlink() and target.read_bytes() == body, "output_race_conflict:"+str(target))
        return
    fd, temporary = tempfile.mkstemp(prefix=".materializer-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, target)
        except FileExistsError:
            require(not target.is_symlink() and target.read_bytes() == body, "output_race_conflict:"+str(target))
        directory = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        os.unlink(temporary)


def _validate_dsl(value, dsl, template_params, manifest, limits):
    keys(value, "schema_version research_only live_forbidden deploy_forbidden dry_run_forbidden timeframe startup_candle_count features runtime_inputs signals risk can_short builder_translation_contract_sha256", "dsl_unknown_field")
    value = copy.deepcopy(value)
    require(value.get("schema_version") in {"deterministic_hypothesis_dsl_v1", "deterministic_hypothesis_dsl_v2", "deterministic_hypothesis_dsl_v3"}, "dsl_version")
    # The owner input forbids fill. v1's renderer uses pad for pct_change, so the
    # published contract explicitly records this versioned no-fill migration.
    if value["schema_version"] != "deterministic_hypothesis_dsl_v3":
        value["schema_version"] = "deterministic_hypothesis_dsl_v2"
    runtime = value.setdefault("runtime_inputs", {})
    runtime.setdefault("data_quality", {"schema_version": "feature_sidecar_data_quality_v2",
        "missing_value_policy": "propagate_missing_no_fill", "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"})
    value = dsl.validate_execution_contract(value)
    require(type(value.get("can_short", True)) is bool, "can_short_boolean")
    runtime = value["runtime_inputs"]
    keys(runtime, "data_quality informative_columns informative_pairs sidecar_fields", "runtime_unknown_field")
    require(runtime.get("data_quality") == {"schema_version": "feature_sidecar_data_quality_v2",
        "missing_value_policy": "propagate_missing_no_fill", "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"}, "data_quality_contract")
    require(not runtime.get("sidecar_fields"), "template_has_no_sidecar")
    declared = runtime.get("informative_columns") or []
    require(isinstance(declared, list) and len(declared) == len(set(declared)), "informative_columns")
    allowed_informative = set()
    declared_pairs = template_params.get("informative_pairs", [])
    # Discover the retained template's actual informative naming, not a guessed
    # provider column list or an independent renderer.
    template_formats = set()
    for node in ast.walk(ast.parse(template_params["strategy_file_content"])):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "informative":
            fields = {kw.arg: ast.literal_eval(kw.value) for kw in node.keywords}
            if fields.get("candle_type") == "mark":
                template_formats.add(fields.get("fmt"))
    methods = set()
    pairs = runtime.get("informative_pairs") or []
    require(len(pairs) <= 1, "informative_pair_limit")
    for row in pairs:
        keys(row, "pair timeframe candle_type fmt method_name", "informative_unknown_field")
        require(row.get("candle_type") == "mark", "only_declared_mark_informative")
        require({"pair": row.get("pair", template_params["pair"]), "timeframe": row["timeframe"],
                 "candle_type": row["candle_type"]} in declared_pairs, "informative_not_in_template")
        require(row["fmt"] in template_formats and row["fmt"].count("{column}") == 1
                and "{" not in row["fmt"].replace("{column}", ""), "informative_fmt")
        method = row.get("method_name", "populate_informative_0")
        require(method.startswith("populate_informative_") and method not in methods, "informative_method_collision")
        methods.add(method)
        allowed_informative.update(row["fmt"].replace("{column}", column) for column in COLUMNS)
    require(set(declared) <= allowed_informative, "informative_column_not_available")
    startup = integer(value.get("startup_candle_count", 240), 24, 4096, "startup_bound")
    start = manifest["requested_window"]["start_inclusive_ms"]
    research_start = int(datetime.strptime(template_params["timerange"].split("-")[0], "%Y%m%d")
                         .replace(tzinfo=timezone.utc).timestamp()*1000)
    require(startup <= (research_start-start)//3600000, "startup_history_insufficient")
    maximum = integer(limits["max_lookback_bars"], 1, 4096, "policy_lookback_bound")
    require(maximum <= startup, "policy_lookback_exceeds_startup")
    lookbacks = {}
    reserved = COLUMNS | allowed_informative | {"date", "enter_long", "enter_short", "exit_long", "exit_short", "enter_tag", "exit_tag"}
    for feature in value["features"]:
        keys(feature, "name source transforms", "feature_unknown_field")
        name = feature["name"]
        require(name not in reserved and not name.startswith("__"), "feature_overwrites_runtime_column")
        source = feature["source"]
        kind = source["kind"]
        keys(source, "kind feature" if kind == "feature" else "kind column lag_buckets", "source_unknown_field")
        if kind == "feature":
            age = lookbacks[source["feature"]]
        else:
            require(kind in {"candle", "informative"}, "source_kind_not_in_template")
            require(source["column"] in (COLUMNS if kind == "candle" else set(declared)), "source_column_not_available")
            age = integer(source["lag_buckets"], 1, maximum, "source_lag_bound")
        for transform in feature.get("transforms", []):
            op = transform["op"]
            fields = {"abs": "op", "clip": "op lower upper", "log": "op floor",
                "multiply": "op feature value", "difference": "op periods", "pct_change": "op periods",
                "add": "op feature value", "subtract": "op feature value",
                "divide": "op feature value zero_denominator_policy",
                "rolling_mean": "op window min_periods baseline_lag", "rolling_std": "op window min_periods baseline_lag",
                "rolling_z": "op window min_periods baseline_lag"}[op]
            keys(transform, fields, "transform_unknown_field")
            if op in {"difference", "pct_change"}:
                age += integer(transform["periods"], 1, maximum, "transform_period_bound")
            elif op.startswith("rolling_"):
                window = integer(transform["window"], 2, maximum, "transform_window_bound")
                require(transform.get("min_periods", window) == window, "partial_rolling_window_forbidden")
                lag = integer(transform.get("baseline_lag", 1 if op == "rolling_z" else 0),
                              1 if op == "rolling_z" else 0, maximum, "transform_lag_bound")
                age += window-1+lag
            elif op in {"multiply", "add", "subtract", "divide"} and transform.get("feature"):
                require("value" not in transform, "multiply_ambiguous" if op == "multiply" else "arithmetic_ambiguous")
                age = max(age, lookbacks[transform["feature"]])
        require(age <= maximum, "composed_lookback_exceeds_policy")
        lookbacks[name] = age
    keys(value["signals"], "enter_long enter_short exit_long exit_short", "signal_unknown_field")
    def expression(node):
        if node is None:
            return
        op = node["op"]
        # NOT(NaN > x) can turn missing data into an entry. Existing renderer is
        # retained; reject this unavailable no-fill guarantee at materialization.
        require(op != "not", "negated_missing_signal_not_supported")
        if op in {"all", "any"}:
            keys(node, "op args", "expression_unknown_field")
            for child in node["args"]:
                expression(child)
        elif op == "fresh_true":
            keys(node, "op arg", "expression_unknown_field")
            expression(node["arg"])
        else:
            keys(node, "op feature" if op == "is_finite" else "op feature value", "expression_unknown_field")
    for node in value["signals"].values():
        expression(node)
    risk = value["risk"]
    keys(risk, "stoploss minimal_roi", "risk_unknown_field")
    max_loss = number(limits["max_loss_fraction"], 0.000001, 0.99, "policy_max_loss")
    number(risk["stoploss"], -max_loss, -0.000001, "risk_stoploss_bound")
    max_roi = number(limits["max_roi_fraction"], 0, 1, "policy_max_roi")
    max_minutes = integer(limits["max_roi_minutes"], 0, 100000, "policy_roi_minutes")
    for minute, roi in risk["minimal_roi"].items():
        require(bool(re.fullmatch(r"0|[1-9][0-9]*", minute)) and int(minute) <= max_minutes, "roi_minutes_bound")
        number(roi, 0, max_roi, "risk_roi_bound")
    return value


def _template(template):
    required = ("task", "contract", "artifact_manifest", "artifact_bundle", "metadata_bundle", "metadata_registry", "dsl_source")
    raw = {key: read_reference(template[key]) for key in required}
    task, contract, manifest, metadata = [json.loads(raw[key]) for key in
                                         ("task", "contract", "artifact_manifest", "metadata_bundle")]
    p = task["params"]
    require(task["task_type"] == "freqtrade_min_backtest", "template_task_type")
    require(task["require_worker_version"].lstrip("Vv") == p["require_cashflow_worker_identity"]["version"], "template_worker_identity")
    require(p["candidate_id"] == contract["candidate_id"], "template_candidate_identity")
    require(p["strategy_contract_sha256"] == sha(raw["contract"]), "template_contract_identity")
    require(sha(p["strategy_file_content"].encode()) == p["strategy_file_sha256"]
            == p["strategy_artifact_sha256"] == contract["artifact_sha256"], "template_source_identity")
    require(p["research_input_artifact"]["bundle_sha256"] == sha(raw["artifact_bundle"])
            and p["research_input_artifact"]["manifest_sha256"] == sha(raw["artifact_manifest"]), "template_artifact_identity")
    require(manifest["research_identity"] == p["research_input_artifact"]["research_identity"], "template_manifest_identity")
    for key, value in manifest["research_identity"].items():
        require(p[key] == value, "template_bound_identity:" + key)
    require(contract["cost_model"] == p["cost_model"], "template_cost_identity")
    require(p["evidence_authority_class"] == contract["sample_class"] == SAMPLE, "template_sample_class")
    for key in ("research_only", "live_forbidden", "deploy_forbidden", "dry_run_forbidden"):
        require(p[key] is True and contract[key] is True, "template_boundary:" + key)
    require(p["external_fetch_forbidden"] is True and p["auto_download_missing_data"] is False,
            "template_offline_required")
    require(p["require_trade_cashflows"] is True and p["require_native_execution_contract_v1"] is True, "native_cashflows_required")
    require(p.get("feature_sidecars") == [] and p["candidate_stage"] == "discovery" and not p.get("oos_timerange"), "template_development_scope")
    execution = p["deterministic_validator_metadata"]
    require(execution["bundle_sha256"] == sha(raw["metadata_bundle"]), "metadata_bundle_hash")
    require(execution["execution_contract_sha256"] == digest({k:v for k,v in execution.items() if k != "execution_contract_sha256"}), "metadata_execution_hash")
    require(execution["strategy_contract_sha256"] == sha(raw["contract"])
            and execution["candidate_id"] == p["candidate_id"], "metadata_identity")
    require(metadata["network_mode"] == execution["network_mode"] == "offline_replay_fail_closed"
            and metadata["historical_truth"] is False and execution["historical_truth"] is False, "metadata_semantics")
    source = metadata["source"]
    for key in ("source_id", "raw_exchange_info_sha256"):
        require(source[key] == execution[key], "metadata_source_identity")
    require(source["observed_at"] == execution["source_observed_at"], "metadata_observation")
    entries = [row for row in json.loads(raw["metadata_registry"])["entries"] if row["candidate_id"] == p["candidate_id"]]
    require(len(entries) == 1 and entries[0]["execution_contract"] == execution, "metadata_registry_identity")
    require(entries[0]["raw_artifact_sha256"] == source["raw_exchange_info_sha256"]
            and entries[0]["raw_artifact_path"] == source["raw_artifact_path"], "metadata_raw_reference")
    return raw, task, contract, manifest, entries[0]


def _validate_parent_origin(parent, proposal, template, policy, params):
    if parent.get('parent_lineage'):
        require(isinstance(parent.get('parent_candidate_ids'), list)
                and bool(parent['parent_candidate_ids']), 'parent_lineage_required')
        require('research_origin' not in parent, 'parent_origin_conflict')
        return
    require(parent.get('parent_lineage') is None and parent.get('parent_candidate_ids') == []
            and proposal.get('parent_lineage') is None and proposal['experiment_kind'] == 'MECHANISM',
            'parentless_mechanism_required')
    origin = parent.get('research_origin') or {}
    require(origin.get('schema_version') == 'development_research_origin_v1'
            and origin.get('kind') == 'DECLARED_PARENTLESS_MECHANISM'
            and origin.get('template_is_economic_parent') is False, 'parentless_origin_required')
    reference = ref(origin['request_reference'])
    root = Path(policy['research_root']).resolve()
    path = (root/reference['path']).resolve(strict=True)
    path.relative_to(root)
    request = json.loads(read_reference({**reference, 'path':str(path)}))
    require(reference['sha256'] == origin.get('request_sha256')
            and request['task']['task_id'] == origin.get('request_task_id')
            and request['context']['parent_trial'] is None
            and request['context'].get('parent_lineage') is None
            and digest(request['context']) == request['context_sha256'] == origin.get('context_sha256'),
            'parentless_request_binding')
    require(origin.get('template_task_sha256') == template['task']['sha256']
            and origin.get('source_bundle_sha256') == params['research_input_artifact']['bundle_sha256'],
            'parentless_template_binding')


def build_proposal_package(proposal, template, policy, parent_context, output_root):
    """Return immutable relative file references; no registration or dispatch.

    All timestamps, authority references, worker identity, risk limits and IDs
    come from the caller. output_root is a package root, not a production root.
    See API.md and fixture_inputs.py for complete input shapes.
    """
    proposal, policy, parent = [json.loads(canonical(v)) for v in (proposal, policy, parent_context)]
    original_proposal = copy.deepcopy(proposal)
    keys(proposal, "proposal_id mechanism hypothesis falsifiers source_refs experiment_kind fresh_reason information_role execution_contract execution_key parent_lineage information_source mechanism_relation uncertainty abstain independent_mechanism_increment sample_class", "proposal_unknown_field")
    require(proposal.get("abstain", False) is False and proposal.get("independent_mechanism_increment", False) is False
            and proposal.get("sample_class", SAMPLE) == SAMPLE, "proposal_scope")
    proposal.setdefault("proposal_id", "proposal-"+digest(original_proposal)[:24])
    proposal.setdefault("information_role", {"MECHANISM":"NEW_INFORMATION_RELATION",
        "MECHANISM_IMPROVEMENT":"EXISTING_MECHANISM_IMPROVEMENT", "REPLICATION":"REPLICATION",
        "BASELINE":"EVALUATOR_CALIBRATION", "EVALUATOR_CALIBRATION":"EVALUATOR_CALIBRATION"}.get(proposal.get("experiment_kind")))
    policy.setdefault("max_task_seconds", (policy.get("budget") or {}).get("max_task_seconds"))
    if "owner_mission_source" not in policy and "mission_source" in policy:
        policy["owner_mission_source"] = policy["mission_source"]
    for key in ("proposal_id", "mechanism", "hypothesis", "fresh_reason"):
        require(isinstance(proposal.get(key), str) and 0 < len(proposal[key]) <= 4000, "proposal_missing:" + key)
    require(bool(ID.fullmatch(proposal["proposal_id"])), "proposal_id")
    require(proposal["experiment_kind"] in KINDS and proposal["information_role"] in INFO_ROLES, "proposal_experiment_kind")
    require(isinstance(proposal["falsifiers"], list) and 1 <= len(proposal["falsifiers"]) <= 16
            and all(isinstance(s,str) and 0 < len(s) <= 2000 for s in proposal["falsifiers"]), "falsifiers_required")
    raw, task, contract, manifest, metadata_entry = _template(template)
    p = task["params"]
    known = {c["component"]: c["sha256"] for c in manifest["components"]}
    if "source_refs" not in proposal:
        # Source support comes from the pinned template, never model prose.
        used = {"ohlcv"}
        if (proposal["execution_contract"].get("runtime_inputs") or {}).get("informative_pairs"):
            used.add("mark")
        proposal["source_refs"] = [{"component": k, "sha256": known[k]} for k in sorted(used)]
    require(isinstance(proposal["source_refs"], list) and 1 <= len(proposal["source_refs"]) <= 8, "source_refs_required")
    source_ids = set()
    for source in proposal["source_refs"]:
        keys(source, "component sha256", "proposal_source_ref_shape")
        require(known.get(source.get("component")) == source.get("sha256"), "proposal_source_not_in_template")
        require(source["component"] not in source_ids, "duplicate_source_ref")
        source_ids.add(source["component"])
    require("ohlcv" in source_ids, "candle_source_reference_required")
    dsl = _dsl_module(template["dsl_source"])
    execution_dsl = _validate_dsl(proposal["execution_contract"], dsl, p, manifest, policy["risk_limits"])
    require(not execution_dsl["runtime_inputs"].get("informative_pairs") or "mark" in source_ids, "mark_source_reference_required")
    created = timestamp(policy["created_at"])
    require(timestamp(policy["expires_at"]) > created, "allocation_expired_at_materialization")
    require(created >= timestamp(manifest["assembled_at_utc"])
            and created >= timestamp(p["deterministic_validator_metadata"]["source_observed_at"]), "materialization_predates_inputs")
    seconds = integer(policy["max_task_seconds"], 60, min(3600,p["timeout_seconds"]), "task_time_budget")
    program_id = policy["program_id"]
    require(bool(ID.fullmatch(program_id)), "program_id")
    candidate = program_id + "-trial"
    require(len(candidate) <= 140, "candidate_id_length")
    worker = policy["worker_identity"]
    require(worker == p["require_cashflow_worker_identity"], "worker_identity_mismatch")
    require(set(worker) == {"version", "source_hash", "package_hash", "manifest_identity_hash"}, "worker_identity_shape")
    require(all(SHA.fullmatch(worker[k]) for k in ("source_hash", "package_hash", "manifest_identity_hash")), "worker_hash_shape")
    require(task["target_node"] in manifest["consumer_nodes"], "template_consumer_mismatch")
    for key in ("semantic_lineage_sha256", "mechanism_family_lineage_sha256"):
        require(bool(SHA.fullmatch(str(parent.get(key,"")))), "parent_lineage_hash")
    require(parent["mechanism_lineage_id"] == "mechanism_"+parent["semantic_lineage_sha256"][:20], "parent_identity_mismatch")
    _validate_parent_origin(parent, proposal, template, policy, p)
    require(isinstance(parent.get("evidence_refs"), list) and bool(parent["evidence_refs"]), "parent_evidence_required")
    for r in parent["evidence_refs"]:
        ref(r)
    if proposal.get("parent_lineage"):
        require(proposal["parent_lineage"] == parent["parent_lineage"], "proposal_parent_mismatch")
    if proposal["experiment_kind"] in {"MECHANISM_IMPROVEMENT", "REPLICATION"}:
        require(parent["mechanism_lineage_id"] == p["mechanism_lineage_id"]
                and parent["semantic_lineage_sha256"] == p["semantic_lineage_sha256"], "parent_template_identity_mismatch")
    # Descriptive novelty remains a claim. Existing controller treats all these
    # trials as PARAMETER development, never automatically independent evidence.
    semantics = {"mechanism": proposal["mechanism"], "information_source": proposal["source_refs"],
        "intervention": {"execution_contract": execution_dsl, "hypothesis": proposal["hypothesis"],
                         "falsifiers": proposal["falsifiers"]},
        "window": p["timerange"], "cost_model": p["cost_model"], "sample_class": SAMPLE,
        "information_role": proposal["information_role"], "parent_lineage": parent["parent_lineage"]}
    semantic_sha = digest(semantics)
    class_name = "QFDevelopment" + semantic_sha[:24]
    source = dsl.render_strategy_source(class_name, execution_dsl)
    compile(source, class_name+".py", "exec")
    source_sha = sha(source.encode())
    rel = PurePosixPath("11_packages/research_programs") / program_id
    contract_path = rel / (candidate+".contract.json")
    task_path = rel / "trial.task.json"
    lineage = {k: parent[k] for k in ("semantic_lineage_sha256", "mechanism_lineage_id", "mechanism_family_lineage_sha256", "parent_lineage", "parent_candidate_ids")}
    provenance = {"type": "model_proposed_bounded_dsl_development", "proposal_sha256": digest(original_proposal),
        "dsl_source_sha256": template["dsl_source"]["sha256"], "parent_evidence_refs": parent["evidence_refs"],
        "source_bundle_sha256": sha(raw["artifact_bundle"]), "exposed_before_design": True,
        "new_independent_evidence": False, "external_literature_claimed": False,
        "information_source_claim": proposal.get("information_source"),
        "mechanism_relation_claim": proposal.get("mechanism_relation"),
        "uncertainty_claim": proposal.get("uncertainty"),
        "execution_key_from_caller": proposal.get("execution_key")}
    if 'research_origin' in parent:
        provenance['research_origin'] = parent['research_origin']
    shared = {**lineage, "candidate_id": candidate, "hypothesis_id": candidate,
        "research_program_id": program_id, "strategy_class": class_name,
        "generated_by": SCHEMA, "research_only": True, "no_real_funds": True,
        "live_forbidden": True, "dry_run_forbidden": True, "deploy_forbidden": True,
        "no_automatic_promotion": True, "experiment_kind": proposal["experiment_kind"],
        "experiment_type": "PARAMETER", "independent_mechanism_increment": False,
        "information_role": proposal["information_role"], "fresh_reason": proposal["fresh_reason"],
        "economic_mechanism": proposal["mechanism"], "mechanism_family": proposal["mechanism"],
        "economic_hypothesis": proposal["hypothesis"], "falsifiers": proposal["falsifiers"],
        "research_identity": semantics, "research_semantic_sha256": semantic_sha,
        "source_provenance": provenance, "sample_class": SAMPLE}
    contract.update(shared)
    contract.update(artifact_file=class_name+".py", artifact_sha256=source_sha,
        execution_contract=execution_dsl, dsl_contract_sha256=digest(execution_dsl),
        materialization_normalization={"version": "explicit_no_fill_dsl_v2_v1",
            "input_execution_contract_sha256": digest(proposal["execution_contract"]),
            "output_execution_contract_sha256": digest(execution_dsl),
            "input_schema": proposal["execution_contract"]["schema_version"],
            "output_schema": execution_dsl["schema_version"],
            "reason": "Owner requires no-fill; v1 pct_change renderer pads; retain original proposal and version explicitly"},
        time_semantics={"window": p["timerange"], "signal_inputs": "completed lagged observations only",
                        "availability": "retained informative merge; lag >=1; native next-bar entry",
                        "missing": "propagate_missing_no_fill; incomplete rolling windows rejected"})
    contract["data_requirements"]["startup_candle_count_1h"] = execution_dsl.get("startup_candle_count",240)
    contract_raw = encoded(contract)
    metadata = copy.deepcopy(p["deterministic_validator_metadata"])
    metadata.update(candidate_id=candidate, strategy_contract_sha256=sha(contract_raw))
    metadata.pop("execution_contract_sha256")
    metadata["execution_contract_sha256"] = digest(metadata)
    identity = {"candidate_id": candidate, "strategy_artifact_sha256": source_sha,
        "strategy_contract_sha256": sha(contract_raw), "execution_contract_sha256": metadata["execution_contract_sha256"],
        **{k:p[k] for k in ("pair","pairs","timeframe","timerange")}}
    manifest_raw, bundle_raw, artifact = rebind(raw["artifact_bundle"], raw["artifact_manifest"],
        sha(raw["artifact_bundle"]), identity, candidate, policy["created_at"])
    p.update(shared)
    p.update(identity)
    p.update(strategy=class_name, strategy_artifact_id=candidate, strategy_file_name=class_name+".py",
        strategy_file_content=source, strategy_file_sha256=source_sha,
        candidate_contract_path=str(PurePosixPath(policy["research_root"])/contract_path),
        deterministic_validator_metadata=metadata, research_input_artifact=artifact,
        data_requirements=contract["data_requirements"],
        parameter_set={"dsl_contract_sha256": digest(execution_dsl)}, outcome_exposure=provenance,
        research_axis="bounded_dsl_development", timeout_seconds=seconds)
    p["cashflow_evidence_contract"]["preregistered_stress"]["registration_id"] = candidate
    for key in ("pre_emit_gate", "research_identity_v7", "artifact_instance_id", "experiment_id",
                "validation_window_id", "evidence_instance_id", "research_program_sha256",
                "research_program_trial_id", "dedup_key"):
        p.pop(key, None)
    task["task_id"] = candidate+"-001"
    for key in ("status", "claim_id", "claimed_at", "completed_at", "worker_generation", "source_metric"):
        task.pop(key,None)
    task_raw = encoded(task)
    trial = {"trial_id": "trial", "depends_on": [], "experiment_kind": proposal["experiment_kind"],
        "parent_lineage": parent["parent_lineage"], "fresh_reason": proposal["fresh_reason"],
        "independent_mechanism_increment": False, "research_identity": semantics,
        "strategy_contract_path": str(contract_path), "strategy_contract_sha256": sha(contract_raw),
        "task_payload_path": str(task_path), "task_payload_sha256": sha(task_raw)}
    program = {"schema_version": SCHEMA, "program_id": program_id, "owner_contract": policy["owner_contract"],
        "batch_id": policy["batch_id"], "research_only": True, "no_real_funds": True,
        "no_automatic_promotion": True, "sample_class": SAMPLE, "cost_model": p["cost_model"],
        "budget": {"max_executions": 1, "max_task_seconds": seconds}, "expires_at": policy["expires_at"],
        "owner_allocation": ref(policy["owner_allocation"]), "owner_mission_source": ref(policy["owner_mission_source"]),
        "review_consumer": policy["review_consumer"], "trials": [trial],
        "enabled": False, "registered": False,
        "materialization": {"created_at": policy["created_at"], "proposal_sha256": digest(original_proposal),
                            "caller_policy_sha256": digest(policy), "parent_context_sha256": digest(parent)}}
    if policy.get("owner_approval_source"):
        program["owner_approval_source"] = ref(policy["owner_approval_source"])
    metadata_entry.update(candidate_id=candidate, strategy_contract_sha256=sha(contract_raw),
        execution_contract_sha256=metadata["execution_contract_sha256"], execution_contract=metadata)
    registry = {"schema_version": "deterministic_validator_metadata_contract_registry_v1",
        "contract_hash_algorithm": "sha256_canonical_json_utf8_sort_keys_compact_v1", "entries": [metadata_entry]}
    files = {str(contract_path): contract_raw, str(task_path): task_raw,
        str(rel/(class_name+".py")): source.encode(), str(rel/"program.json"): encoded(program),
        str(rel/"metadata-registry-entries.json"): encoded(registry), str(rel/"proposal.received.json"): encoded(original_proposal),
        str(rel/"parent-context.json"): encoded(parent), str(rel/"materialization-policy.json"): encoded(policy),
        "11_packages/"+metadata["bundle_filename"]: raw["metadata_bundle"],
        "11_packages/research_artifacts/"+artifact["manifest_url"].rsplit("/",1)[1]: manifest_raw,
        "11_packages/research_artifacts/"+artifact["bundle_url"].rsplit("/",1)[1]: bundle_raw}
    refs = [{"path": name, "sha256": sha(body), "bytes": len(body)} for name,body in sorted(files.items())]
    result = {"schema_version": "development_proposal_package_v1", "status": "LOCAL_BUILDER_PACKAGE_NOT_REGISTERED",
        "program_id": program_id, "candidate_id": candidate, "proposal_sha256": digest(original_proposal),
        "research_semantic_sha256": semantic_sha, "program": next(r for r in refs if r["path"] == str(rel/"program.json")),
        "task": next(r for r in refs if r["path"] == str(task_path)),
        "contract": next(r for r in refs if r["path"] == str(contract_path)),
        "source": next(r for r in refs if r["path"] == str(rel/(class_name+".py"))),
        "artifact_manifest": next(r for r in refs if r["path"].endswith("/"+artifact["manifest_url"].rsplit("/",1)[1])),
        "artifact_bundle": next(r for r in refs if r["path"].endswith("/"+artifact["bundle_url"].rsplit("/",1)[1])),
        "metadata_bundle": next(r for r in refs if r["path"] == "11_packages/"+metadata["bundle_filename"]),
        "metadata_registry": next(r for r in refs if r["path"] == str(rel/"metadata-registry-entries.json")),
        "files": refs, "input_references": {key:ref(value) for key,value in template.items()},
        "dsl_renderer_reused": True, "market_bytes_unchanged": True,
        "metadata_bytes_unchanged": True, "independent_promotion": False, "dispatch": False,
        "next_owner": "caller: validate allocation, register metadata/artifact/program, admission via existing observer"}
    files["package-manifest.json"] = encoded(result)
    output = Path(output_root)
    # Preflight every destination before the first write. Never replace a prior
    # committed package or follow a symlink into somebody else's write surface.
    require(not any(p.is_symlink() for p in (output,*output.parents)), "output_symlink")
    for name,body in files.items():
        relative = PurePosixPath(name)
        require(not relative.is_absolute() and ".." not in relative.parts and "\\" not in name, "output_path")
        target = output/relative
        require(not any(p.is_symlink() for p in (target,*target.parents)), "output_symlink")
        require(not target.exists() or target.is_file() and target.read_bytes() == body, "output_conflict:"+name)
    for name,body in files.items():
        target = output/name
        _immutable_file(target, body)
    return {**result, "manifest_sha256": sha(files["package-manifest.json"])}
