#!/usr/bin/env python3
"""No Hub writes. Only allowlisted ledger indices and implementation sources."""
import collections
import hashlib
import json
import pathlib
import re
import socket
import sys
import zipfile
from datetime import datetime, timezone

sys.dont_write_bytecode = True
BASE = pathlib.Path("/opt/quant-fabric")
sys.path.insert(0, str(BASE / "10_scripts"))
import jsonl_safe_reader as safe

END = "2026-09-09T05:54:17+00:00"
START = "2026-08-26T05:54:17+00:00"
MODE = sys.argv[1]

def shape(value, depth=0):
    if isinstance(value, dict):
        return {k: shape(v, depth+1) if depth < 2 else type(v).__name__
                for k, v in value.items()}
    if isinstance(value, list):
        return {"length": len(value), "sample_shape": shape(value[0], depth+1) if value else None}
    return type(value).__name__

def primitive_fields(row):
    allowed = {"task_id", "result_id", "evidence_id", "event", "status", "task_type",
               "type", "created_at", "updated_at", "timestamp", "ts", "node_id",
               "worker_id", "claim_id", "strategy_id", "family_id", "hypothesis_id",
               "research_role", "evidence_role", "evaluation_role", "stage", "terminal_state",
               "canonical", "canonical_consumed", "economic_status", "execution_status",
               "classification", "generated_at", "submitted_at", "finished_at", "completed_at"}
    return {k:v for k,v in row.items() if k in allowed and not isinstance(v,(dict,list))}

def schema_probe():
    result = {}
    for name in ["tasks", "results", "evidence_index", "task_generation", "safe_task_ingestion_manifest",
                 "research_trial_ledger", "strategy_family_proposals", "engineering_execution_quality",
                 "canonical_research_evidence_corrections", "structured_backtest_results"]:
        path = BASE / "14_ledgers" / (name + ".jsonl")
        blob = safe.read_jsonl_tail(path, limit=8, max_bytes=4*1024*1024)
        rows = blob.pop("records")
        result[name] = {"path": str(path), "size": path.stat().st_size, "parse": blob,
                        "shapes": [shape(r) for r in rows[-2:]],
                        "index_statuses": [primitive_fields(r) for r in rows]}
    return result

def source_index():
    patterns = ("*min*backtest*", "*evaluat*", "*research*", "*opportunity*", "*artifact*",
                "*cost*", "*worker*", "*lifecycle*", "*canonical*", "*parameter*", "*v81*")
    paths = set()
    for pat in patterns:
        paths.update((BASE/"10_scripts").glob(pat))
    return [{"path":str(p),"size":p.stat().st_size} for p in sorted(paths) if p.is_file()]

SOURCES = ["jsonl_safe_reader.py", "canonical_research_evidence.py",
           "canonical_research_evidence_projector.py", "research_lifecycle_truth.py",
           "research_identity_v7.py", "research_opportunity_compiler.py",
           "evidence_index_bnb_min_backtest_absorber.py", "research_data_time_contract.py",
           "evidence_index_parameter_matrix_absorber.py", "strategy_research_frontend.py",
           "v7_market_opportunity_engine.py", "v81_information_gain_controller.py",
           "safe_task_ingestion.py", "hypothesis_execution_gate.py",
           "deterministic_validator_metadata_artifact_producer.py", "research_artifact_revision_producer.py"]
STATE_NAMES = ["canonical_research_evidence_state", "research_lifecycle_truth_state",
               "research_opportunity_compiler_state", "strategy_hypothesis_supply_state",
               "strategy_research_frontend_state", "research_trial_ledger_state",
               "profit_evidence_orchestration_state", "v81_information_gain_state",
               "research_artifact_publication_state", "strategy_artifact_registry",
               "strategy_family_candidate_state"]

def sources():
    files = []
    for name in SOURCES:
        p = BASE/"10_scripts"/name
        raw = p.read_bytes()
        files.append({"path":str(p), "sha256":hashlib.sha256(raw).hexdigest(),
                      "source":raw.decode("utf-8")})
    states = {}
    for name in STATE_NAMES:
        p = BASE/"14_ledgers"/(name+".json")
        data = json.loads(p.read_text())
        states[name] = {"path":str(p), "shape":shape(data)}
    return {"files":files, "states":states}

STATUS_KEYS = set("task_id source_task_id task_type event status timestamp created_at updated_at completed_at claimed_at running_at stale_at claim_id result_id evidence_id node_id target_node generation_id created_task_id candidate_id hypothesis_id candidate_stage window_class experiment_type evidence_independence_class independent_mechanism_increment is_replicate replicate_index canonical_execution_id canonical_observed_at canonical_control_plane_id execution_id result_classification verdict economic_status economic_value_status execution_status terminal_state result_status worker_reported_result_status worker_reported_status_ok status_ok canonical_consumed canonical_eligible classification admission_id admission_contract_sha256 proposal_status declared_novelty evidence_ref content_sha256 stored_as filename strategy strategy_artifact_id strategy_artifact_sha256 input_dataset_sha256 artifact_instance_id experiment_id mechanism_lineage_id mechanism_spec_sha256 mechanism_experiment_sha256 mechanism_family_lineage_sha256 semantic_lineage_sha256 multiplicity_family_id validation_window_id replication_of_candidate_id data_fingerprint trial_id source_row_sha256 recorded_at observed_at ingested_by ingestion_source source generated_by task_source task_layer task_risk_class research_only live_forbidden deploy_forbidden trading_forbidden edge_evidence_eligible edge_class producer_attestation_status contract_identity_status dry_run source_dimension source_metric parameter_set_id family_axis recipe_id selection_protocol knowledge_cutoff timerange timeframe pair asset market_type verified_positive forward_candidate live_small_readiness pnl_semantics_version verdict_semantics_version fee slippage_assumption funding_rate_assumption strategy_contract_sha256 canonical_status protected reason decision terminal_reason engineering_reason cost_model_version valid_no_trade_evidence no_trade_reason".split())
METRIC_KEYS = set("total_trades entry_count signal_count profit_total_abs profit_total_pct net_pnl pnl gross_pnl gross_before_fee net_after_fee estimated_gross_before_fee fee fee_setting fee_estimate fee_ratio fee_to_profit_ratio fee_to_stake_ratio fee_to_estimated_gross_ratio average_duration avg_duration slippage_cost_estimate slippage_stress_net funding_cost_estimate funding_rate_assumption slippage_assumption max_drawdown profit_factor wins losses draws leverage_requested stake_amount cost_failure_reason cost_model_version pnl_semantics_note pnl_semantics_version returncode timeout parser_version exit_reason_parser_status unknown_ratio valid_no_trade_evidence no_trade_reason".split())

def keep(row, keys=STATUS_KEYS):
    if not isinstance(row, dict):
        return {}
    return {k:v for k,v in row.items() if k in keys and not isinstance(v,(dict,list))}

def dt(value):
    try:
        s = str(value).replace("Z", "+00:00")
        if re.search(r"[+-]\d\d:\d\d$", s):
            s = s[:-3]+s[-2:]
        fmt = "%Y-%m-%dT%H:%M:%S" + (".%f" if "." in s else "")
        if re.search(r"[+-]\d{4}$", s):
            fmt += "%z"
        if len(s) == 10:
            fmt = "%Y-%m-%d"
        d = datetime.strptime(s, fmt)
        return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None

def event_time(r):
    for key in ["timestamp","recorded_at","canonical_observed_at","created_at","updated_at","observed_at"]:
        val = dt(r.get(key))
        if val:
            return val
    return None

def development(row, task=None):
    p = (task or {}).get("params") or {}
    stage = str(row.get("candidate_stage") or p.get("candidate_stage") or "").lower()
    window = str(row.get("window_class") or "").lower()
    return stage in ("discovery", "development", "developmental", "screen") or window in ("discovery", "development", "developmental")

def indices():
    output = {}
    taskmap = {}
    lo, hi = dt(START), dt(END)
    names = ["tasks", "results", "evidence_index", "task_generation", "safe_task_ingestion_manifest",
             "strategy_family_proposals", "structured_backtest_results", "research_trial_ledger",
             "canonical_research_evidence_corrections", "execution_quality_ledger"]
    for name in names:
        path = BASE/"14_ledgers"/(name+".jsonl")
        errors, quarantine, warnings, rows = [], [], [], []
        size_before = path.stat().st_size
        count = 0
        first, last = None, None
        undated = 0
        for n,r in enumerate(safe.iter_jsonl_stream(path, errors=errors, quarantined=quarantine,
                                                   structural_warnings=warnings),1):
            count += 1
            ts = event_time(r)
            if ts:
                first = min(first,ts) if first else ts
                last = max(last,ts) if last else ts
            else:
                undated += 1
            if ts and ts >= hi:
                continue
            # Preserve task history and derived identity indices for first-seen/repeat accounting.
            historical = name in ("tasks", "structured_backtest_results", "research_trial_ledger", "strategy_family_proposals")
            if not historical and (not ts or ts < lo):
                continue
            row = keep(r)
            row["_record_ordinal"] = n
            row["_source_record_sha256"] = hashlib.sha256(json.dumps(r,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
            row["_event_time_utc"] = ts.isoformat() if ts else None
            if name == "tasks":
                p = r.get("params") or {}
                row["params"] = keep(p)
                for key in ("research_identity_v7", "cost_model", "cost_model_version", "feature_sidecars", "required_metadata", "strategy_artifact", "input_dataset_manifest"):
                    if key in p:
                        row["params"][key+"_shape"] = shape(p[key])
                for key in ("research_identity_v7",):
                    if isinstance(p.get(key),dict):
                        row["params"][key] = keep(p[key])
                taskmap[r.get("task_id")] = r
            if name == "results":
                d = r.get("details") or {}
                row["details"] = keep(d)
                row["details_keys"] = sorted(d)
                row["producer_attestation"] = {"lineage":keep((r.get("producer_attestation") or {}).get("lineage") or {}),
                    "runtime_identity":(r.get("producer_attestation") or {}).get("runtime_identity") or {}}
                if development(d,taskmap.get(r.get("task_id"))):
                    row["development_summary"] = keep(d,METRIC_KEYS)
                    for k in ("structured_backtest_result", "backtest_summary", "futures_risk", "cost_model"):
                        if isinstance(d.get(k),dict):
                            row["development_summary"][k] = keep(d[k],METRIC_KEYS)
                row["development_metrics_permitted"] = development(d,taskmap.get(r.get("task_id")))
            if name == "evidence_index":
                row["lineage"] = keep((r.get("producer_attestation") or {}).get("lineage") or {})
            if name == "safe_task_ingestion_manifest":
                for key in ("ingested", "skipped", "errors", "post_write_confirmations", "post_write_confirmation_errors"):
                    row[key] = [keep(v) if isinstance(v,dict) else str(v)[:240] for v in (r.get(key) or [])]
            if name in ("structured_backtest_results", "research_trial_ledger", "execution_quality_ledger"):
                for k in ("research_identity_v7", "proof"):
                    if isinstance(r.get(k),dict):
                        row[k] = keep(r[k])
                row["development_metrics_permitted"] = development(r,taskmap.get(r.get("source_task_id") or r.get("task_id")))
                if row["development_metrics_permitted"]:
                    row["development_summary"] = keep(r,METRIC_KEYS)
                    for key in ("metrics", "structured_backtest_result", "futures_risk", "cost_model"):
                        if isinstance(r.get(key),dict):
                            row["development_summary"][key] = keep(r[key],METRIC_KEYS)
            rows.append(row)
        output[name] = {"path":str(path), "size_before":size_before, "size_after":path.stat().st_size,
                       "decoded_records":count, "projected_records":len(rows), "undated_records":undated,
                       "first_timestamp":first.isoformat() if first else None,
                       "last_timestamp":last.isoformat() if last else None,
                       "errors":errors,"quarantined":quarantine,"structural_warnings":warnings,"rows":rows}
    return output

def enrichment():
    out = {"states":{}, "structured":[], "task_contracts":[]}
    state_keys = STATUS_KEYS | set("active_root_revision lifecycle_state wait_reason phase reason_scope discovery_surface selected_opportunity_ids status reason projection_only_not_authority blocker evidence_absorption terminal_result invariants hard_gates canonical_evidence_projection structured_projection execution_quality_projection current_control_plane_count cross_execution_superseded_count source_ledgers state_fingerprint source_paths policy canonical_owner count_source global_trial_count global_unique_experiment_count proposal_count_today proposal_capacity catalog_recipe_count candidate_contract_count contract_count loadable_contract_count dispatchable_candidate_count parked_candidate_count active_candidate_id active_candidate_stage active_candidate active_root_revision orthogonal_frontier all_event_counts_before_bounded_tail event_counts visible_prompt_event_counts sample_count_basis aligned_rows visible_events total_events_before_bounded_tail deterministic_validator_metadata_supply".split())
    card_keys = STATUS_KEYS | set("already_observed economic_trial_observed eligible executable selected blocked_by blocked_reasons artifact_file artifact_materialized artifact_path contract_path strategy_class artifact_sha256 artifact_sha256_actual contract_sha256_actual loadable_contract dispatch_ready family_trial_count family_trial_budget family_trial_budget_passed data_gate_passed event_count event_count_gate event_thickness_gate_passed minimum_extreme_events required_market_inputs missing_market_inputs required_worker_capabilities required_worker_version feature_sidecars informative_pairs required_microstructure_streams cost_model data_requirements windows gates stake_amount max_open_trades economic_mechanism hypothesis feature_tags source_recipe_id source_of_truth_note expected_regime source_path file_exists worker_loadable artifact_id artifact_type sha256 deployment_required target_nodes class_found blueprint_id semantic_lineage_seen missing_prerequisites".split())
    for name in STATE_NAMES:
        p = BASE/"14_ledgers"/(name+".json")
        data = json.loads(p.read_text())
        selected = {k:v for k,v in data.items() if k in state_keys}
        for array in ("cards", "candidates", "artifacts", "blueprint_evaluations"):
            if isinstance(data.get(array),list):
                selected[array] = [{k:v for k,v in r.items() if k in card_keys} for r in data[array] if isinstance(r,dict)]
        if name == "v81_information_gain_state":
            # Only eligibility/status summaries; no escrow or validation payloads.
            selected["metadata"] = {k:v for k,v in (data.get("metadata") or {}).items()
                                    if k in {"all_event_counts_before_bounded_tail","event_counts","visible_prompt_event_counts","aligned_rows","visible_events","total_events_before_bounded_tail"}}
        out["states"][name] = {"path":str(p),"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"data":selected}
    keys = STATUS_KEYS | set("bnb_min_backtest_absorption_key supersedes_bnb_min_backtest_absorption_key matrix_absorption_key supersedes_matrix_absorption_key correction_reason absorbed_at result_timestamp finished_at candidate_gate_passed economic_execution_eligible non_execution_reason eligible_for_current_control_plane result_file evidence_gate_reason research_axis hot_asset variant correction_count".split())
    p = BASE/"14_ledgers/structured_backtest_results.jsonl"
    for ordinal,r in enumerate(safe.iter_jsonl_stream(p),1):
        row = keep(r, keys)
        row["_record_ordinal"] = ordinal
        row["_source_record_sha256"] = hashlib.sha256(json.dumps(r,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
        row["_event_time_utc"] = event_time(r).isoformat() if event_time(r) else None
        row["data_continuity_gate"] = {"passed":(r.get("data_continuity_gate") or {}).get("passed")}
        gate = r.get("candidate_gate")
        row["candidate_gate"] = {k:v for k,v in gate.items() if k in {"passed","checks","failed_checks","gates"}} if isinstance(gate,dict) else {}
        # Trade buckets are safe operational classifications, not protected metrics.
        trade_count = r.get("total_trades")
        row["trade_bucket"] = "unknown" if trade_count is None else ("zero" if int(trade_count)==0 else "nonzero")
        row["research_identity_v7"] = keep(r.get("research_identity_v7") or {})
        row["development_metrics_permitted"] = development(r)
        if development(r):
            row["total_trades"] = trade_count
            row["development_summary"] = keep(r,METRIC_KEYS)
            for key in ("structured_backtest_result", "cost_model", "futures_risk"):
                row["development_summary"][key] = keep(r.get(key) or {},METRIC_KEYS)
        out["structured"].append(row)
    p = BASE/"14_ledgers/tasks.jsonl"
    latest = {}
    for r in safe.iter_jsonl_stream(p):
        if r.get("task_type") == "freqtrade_min_backtest" and (dt(r.get("created_at")) or dt("2000-01-01")) >= dt(START):
            ts = event_time(r)
            if ts and ts < dt(END):
                latest[r.get("task_id")] = r
    contract_keys = STATUS_KEYS | set("strategy_file strategy_class strategy_source_path strategy_artifact_path strategy_sha256 artifact_filename artifact_sha256 strategy_payload strategy_payload_sha256 engine_version cost_model funding_rate_assumption funding_rate slippage leverage leverage_native_confirmed stake_amount max_open_trades deterministic_validator_metadata deterministic_validator_metadata_bundle deterministic_validator_metadata_artifact execution_contract data_requirements historical_ranges informative_pairs pairs data_pairs execution_pairs feature_sidecars required_worker_capabilities required_worker_version input_dataset_manifest success_gates validation_plan time_boundary_contract timezone date_window_semantics".split())
    for tid,r in latest.items():
        p = r.get("params") or {}
        selected = {k:v for k,v in p.items() if k in contract_keys and k != "strategy_payload"}
        out["task_contracts"].append({"task_id":tid,"params":selected,"params_keys":sorted(p)})
    # Latest node state is an existing status projection; export identity only.
    p = BASE/"14_ledgers/latest_node_state.json"
    data = json.loads(p.read_text())
    out["node_state_shape"] = shape(data)
    def node_projection(r):
        if isinstance(r,dict):
            allowed = {"node_id","timestamp","updated_at","worker_version","version","source_hash","runtime_source_hash","package_hash","worker_generation","runtime_identity","runtime_instance_id","runtime_observed_at","current_task","status"}
            return {k:node_projection(v) if isinstance(v,(dict,list)) else v for k,v in r.items() if k in allowed or k in {"nodes","local-01","cloud-hub-01"}}
        if isinstance(r,list):
            return [node_projection(v) for v in r]
        return r
    out["node_identity"] = node_projection(data)
    return out

def diagnostics():
    out = {"results":[], "admission_errors":[]}
    path = BASE/"14_ledgers/results.jsonl"
    blob = safe.read_jsonl_tail(path,limit=None,max_bytes=96*1024*1024)
    allrows = blob.pop("records")
    out["result_reader"] = {"reader":"jsonl_safe_reader.read_jsonl_tail", "max_bytes":96*1024*1024,
                            "rows":len(allrows), "parse":blob,
                            "earliest_timestamp":min(r.get("timestamp","") for r in allrows)}
    for r in allrows:
        ts = event_time(r)
        if not ts or not dt(START)<=ts<dt(END) or "bnb_strategy_family" not in r.get("task_id",""):
            continue
        d=r.get("details") or {}
        row=keep(r)
        for k in ("failure_reason","parse_error","parser_stage","freqtrade_version","freqtrade_client_version","python_version"):
            if k in d:
                row[k]=str(d[k])[:700]
        row["backtest_status"] = keep(d.get("backtest_command") or {},METRIC_KEYS)
        row["diagnostic_shapes"]={k:shape(d[k]) for k in ("config_effective_summary","strategy_precheck","deterministic_validator_metadata","export_diagnostics") if k in d}
        row["config_effective_summary"]={k:v for k,v in (d.get("config_effective_summary") or {}).items()
                                         if k in {"fee","stake_amount","max_open_trades","timeframe","trading_mode","margin_mode","funding_rate","futures_funding_rate"}}
        row["runtime_identity"]=(r.get("producer_attestation") or {}).get("runtime_identity") or {}
        out["results"].append(row)
    for i,r in enumerate(safe.iter_jsonl_stream(BASE/"14_ledgers/safe_task_ingestion_manifest.jsonl"),1):
        ts=event_time(r)
        if ts and dt(START)<=ts<dt(END) and ((r.get("errors") or []) or (r.get("skipped") or [])):
            # Ingestion errors are schema/identity diagnostics, not outcomes.
            out["admission_errors"].append({"record_ordinal":i,"timestamp":r.get("timestamp"),"source":r.get("source"),
                "errors":r.get("errors") or [],"skipped":r.get("skipped") or []})
    p=BASE/"14_ledgers/latest_node_state.json"
    d=(json.loads(p.read_text()).get("workers") or {}).get("local-01") or {}
    fields={"node_id","worker_version","package_hash","source_hash","runtime_source_hash","package_identity_status","manifest_identity_hash","runtime_instance_id","worker_generation","timestamp","last_seen","current_task","canonical_runtime_observed_at","canonical_runtime_freshness_proven","identity_conflict"}
    out["node_identity"]={k:v for k,v in d.items() if k in fields}
    out["files"]=[]
    selected=[BASE/"11_packages/local-worker-client_windows_v1"/n for n in ["local_worker_client.py","qf_freqtrade_offline_metadata.py","qf_freqtrade_offline_launcher.py"]]
    prototypes=["bnb_cross_asset_residual_momentum_v1","bnb_cross_asset_residual_reversal_v1","bnb_funding_crowding_reversal_v1","bnb_basis_dislocation_relative_value_reversion_v1","cross_asset_funding_oi_price_divergence_reversal_v1","btc_positioning_flow_confirmation_positioning_confirmed_continuation_1888c4d2f7_v2"]
    registry=json.loads((BASE/"14_ledgers/strategy_family_candidate_state.json").read_text())
    for c in registry.get("candidates") or []:
        if c.get("candidate_id") in prototypes:
            for k in ("artifact_path","contract_path"):
                if c.get(k):
                    p=pathlib.Path(c[k])
                    if str(p).startswith(str(BASE/"11_packages/strategy_family_candidates")) and p.is_file():
                        selected.append(p)
    for p in selected:
        raw=p.read_bytes()
        out["files"].append({"path":str(p),"sha256":hashlib.sha256(raw).hexdigest(),"source":raw.decode("utf-8")})
    return out

def active_source():
    manifest_path=BASE/"11_packages/local-worker-client_windows_v1_manifest.json"
    manifest=json.loads(manifest_path.read_text())
    package=BASE/"11_packages/local-worker-client_windows_v1.zip"
    out={"manifest_path":str(manifest_path),"manifest":keep(manifest,STATUS_KEYS|{"version","source_hash","package_hash","sha256"}),
         "manifest_shape":shape(manifest),"package_path":str(package),"package_sha256":hashlib.sha256(package.read_bytes()).hexdigest(),"files":[]}
    with zipfile.ZipFile(str(package)) as z:
        for name in z.namelist():
            if pathlib.PurePosixPath(name).name in {"local_worker_client.py","qf_freqtrade_offline_metadata.py","qf_freqtrade_offline_launcher.py"}:
                raw=z.read(name)
                out["files"].append({"path":"active_"+pathlib.PurePosixPath(name).name,
                     "rawref":str(package)+"!"+name,"sha256":hashlib.sha256(raw).hexdigest(),"source":raw.decode("utf-8")})
    return out

def invocations():
    allowed=set()
    for r in safe.iter_jsonl_stream(BASE/"14_ledgers/tasks.jsonl"):
        if r.get("task_type")=="freqtrade_min_backtest" and development(r,r) and dt(START)<=(dt(r.get("created_at")) or dt("2000-01-01"))<dt(END):
            allowed.add(r.get("task_id"))
    blob=safe.read_jsonl_tail(BASE/"14_ledgers/results.jsonl",limit=None,max_bytes=96*1024*1024)
    rows=[]
    for r in blob["records"]:
        if r.get("task_id") not in allowed or not dt(START)<=(event_time(r) or dt("2000-01-01"))<dt(END):
            continue
        d=r.get("details") or {}
        b=d.get("backtest_command") or {}
        command=b.get("command") or ""
        if isinstance(command,list):
            command=" ".join(str(v) for v in command)
        preflight=bool(b.get("preflight_blocked") or str(command).startswith("not_executed"))
        rows.append({"task_id":r.get("task_id"),"timestamp":r.get("timestamp"),"status":r.get("status"),
             "result_id":r.get("result_id"),"preflight_blocked":preflight,"preflight_reason":b.get("preflight_reason"),
             "engine_command_observed":bool(command and not preflight and "backtesting" in str(command)),
             "engine_command_absent":not bool(command),"returncode":b.get("returncode"),
             "failure_reason":d.get("failure_reason"),"started_at":b.get("started_at"),"finished_at":b.get("finished_at"),
             "structured_export_present":bool(d.get("structured_backtest_result")),
             "explicit_fee_argument_present":"--fee" in str(command),
             "offline_launcher_used":"offline_launcher" in str(command),
             "fee_from_result":(d.get("structured_backtest_result") or {}).get("fee")})
    p=BASE/"04_reports/economic_reset_20260909_R1_delivery.json"
    return {"allowed_task_count":len(allowed),"rows":rows,"tail_earliest_timestamp":min(r.get("timestamp","") for r in blob["records"]),
            "delivery_report":{"path":str(p),"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"document":json.loads(p.read_text())}}

def governance():
    path=BASE/"09_configs/hermes/cron/jobs.json"
    raw=path.read_bytes()
    data=json.loads(raw)
    jobs=data if isinstance(data,list) else data.get("jobs",[])
    if isinstance(jobs,dict):
        jobs=list(jobs.values())
    out={"jobs_path":str(path),"jobs_sha256":hashlib.sha256(raw).hexdigest(),"shape":shape(data),"jobs":[],"selected_jobs":[],"sources":[]}
    public={"id","job_id","name","title","enabled","paused","status","schedule","interval","interval_seconds","cron","timezone","next_run_at","next_run","last_run_at","last_run","last_status","run_count","created_at","updated_at","repeat","state","mode","model","profile","no_agent","workdir","script"}
    for r in jobs:
        if not isinstance(r,dict):
            continue
        projected={k:v for k,v in r.items() if k in public}
        projected["keys"]=sorted(r)
        out["jobs"].append(projected)
        name=str(r.get("name") or r.get("title") or "")
        if re.search(r"governance|research|review|quant|治理|研究|复盘|codex-window|wheelb-propose|daily-report|self-operating",name+" "+str(r.get("prompt") or "")+" "+str(r.get("script") or ""),re.I):
            p=dict(projected)
            for k in ("prompt","message","task","instructions","prompt_file","script","command"):
                if k in r:
                    p[k]=r[k]
            out["selected_jobs"].append(p)
    for p in sorted((BASE/"10_scripts").glob("*hermes*")):
        if p.is_file():
            out["sources"].append({"path":str(p),"size":p.stat().st_size})
    return out

def governance_chain():
    import subprocess
    selected = [BASE/"10_scripts"/n for n in (
        "hub_cognitive_observer.py", "observer_candidate_bridge.py", "hermes_gateway_cloud_hub_run.sh")]
    selected += [BASE/"09_configs/hermes/scripts"/n for n in (
        "canonical_delivery_notification_dispatch.py", "wheelb_propose_20260903.sh")]
    selected += [pathlib.Path("/etc/cron.d/quant-fabric-research-observer")]
    files=[]
    for p in selected:
        raw=p.read_bytes()
        files.append({"path":str(p),"sha256":hashlib.sha256(raw).hexdigest(),"source":raw.decode("utf-8")})
    rootcron=subprocess.check_output(["crontab","-l"]).decode("utf-8")
    service=subprocess.check_output(["systemctl","show","hermes-gateway-cloud-hub.service",
        "-p","ActiveState","-p","SubState","-p","FragmentPath","-p","ExecStart"]).decode("utf-8")
    exact_matches=[]
    searched=[]
    for directory in [BASE/"10_scripts",BASE/"09_configs/hermes/scripts"]:
        for p in sorted(directory.iterdir()):
            if p.is_file() and p.suffix in (".py",".sh",".md",".txt"):
                searched.append(str(p))
                for i,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                    if "hermesgovernance" in line.lower() or "hermes_governance" in line.lower():
                        exact_matches.append({"path":str(p),"line":i,"text":line[:800]})
    status={}
    for name in ("crond","hermes-gateway-cloud-hub.service"):
        status[name]=subprocess.check_output(["systemctl","is-active",name]).decode().strip()
    return {"files":files,"root_crontab_observer_lines":[{"line":i,"text":line} for i,line in enumerate(rootcron.splitlines(),1) if "hub_cognitive_observer.py" in line],
        "service":service,"active_services":status,"hermes_install_realpath":str((BASE/"06_services/hermes/hermes-agent").resolve()),
        "exact_governance_matches":exact_matches,"search_scope_file_count":len(searched),
        "search_scope_directories":[str(BASE/"10_scripts"),str(BASE/"09_configs/hermes/scripts")]}

if socket.gethostname() != "cloud-hub-01":
    raise SystemExit("host identity mismatch")
out = {"host": socket.gethostname(), "snapshot_at": datetime.now(timezone.utc).isoformat(),
       "planned_window_end": END, "mode": MODE}
if MODE == "schema":
    out["indices"] = schema_probe()
    out["sources"] = source_index()
elif MODE == "sources":
    out.update(sources())
elif MODE == "indices":
    out["indices"] = indices()
elif MODE == "enrichment":
    out.update(enrichment())
elif MODE == "diagnostics":
    out.update(diagnostics())
elif MODE == "active_source":
    out.update(active_source())
elif MODE == "invocations":
    out.update(invocations())
elif MODE == "governance":
    out.update(governance())
elif MODE == "governance_chain":
    out.update(governance_chain())
else:
    raise SystemExit("unknown probe mode")
print(json.dumps(out, ensure_ascii=True, indent=2))
