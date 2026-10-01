#!/usr/bin/env python3
"""Derive a task-cohort funnel without touching the Hub or protected files."""
import collections as C
import csv
import json
import pathlib
import sys
from datetime import datetime, timedelta

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE / "source"))
import canonical_research_evidence as canonical

data = json.loads((HERE / "indices.json").read_text())["indices"]
extra = json.loads((HERE / "enrichment.json").read_text())
diagnostics = json.loads((HERE / "diagnostics.json").read_text())
invocations = {r["task_id"]:r for r in json.loads((HERE/"invocations.json").read_text())["rows"]}
diag_results = {r["task_id"]:r for r in diagnostics["results"]}
END = datetime.fromisoformat("2026-09-09T05:54:17+00:00")
SPLIT = END-timedelta(days=7)
START = END-timedelta(days=14)

def dt(v):
    return canonical.parse_timestamp(v)

def within(v, lo, hi):
    value = dt(v)
    return bool(value and lo <= value < hi)

def group(rows, key="task_id"):
    out = C.defaultdict(list)
    for r in rows:
        if r.get(key):
            out[r[key]].append(r)
    return out

tasks = group(data["tasks"]["rows"])
results = group(data["results"]["rows"])
evidence = group(data["evidence_index"]["rows"])
trials = group(data["research_trial_ledger"]["rows"], "source_task_id")
projection = canonical.canonicalize_records(extra["structured"])
structured = group(projection["records"], "source_task_id")
current_tasks = {r.get("source_task_id") for r in projection["current_control_plane"]["records"]}

all_backtests = []
for tid,events in tasks.items():
    typed = [r for r in events if r.get("task_type")]
    if not typed:
        continue
    base = typed[-1]
    if base["task_type"] != "freqtrade_min_backtest":
        continue
    params = next((r["params"] for r in reversed(typed) if r.get("params")), {})
    dates = [dt(r.get("created_at")) for r in events if dt(r.get("created_at"))]
    created = min(dates) if dates else None
    ri = params.get("research_identity_v7") or {}
    rs = results.get(tid,[])
    es = evidence.get(tid,[])
    ss = structured.get(tid,[])
    latest_result = rs[-1] if rs else {}
    latest_structured = ss[-1] if ss else {}
    count = latest_structured.get("total_trades")
    economics = [r for r in ss if canonical.is_economic_execution(r)]
    claims = {r.get("claim_id") for r in events if r.get("claim_id")}
    statuses = {r.get("status") for r in events}
    inferred_claims = {(r.get("producer_attestation") or {}).get("lineage",{}).get("claim_id") for r in rs}
    claims |= inferred_claims-{None,""}
    econ_class = (trials.get(tid) or [{}])[-1].get("result_classification")
    row = {"task_id":tid, "created_at":created.isoformat() if created else None,
           "task_type":base["task_type"], "candidate_id":params.get("candidate_id"),
           "stage":params.get("candidate_stage"), "experiment_type":params.get("experiment_type") or ri.get("experiment_type"),
           "evidence_independence_class":params.get("evidence_independence_class"),
           "mechanism_family":params.get("mechanism_family_lineage_sha256") or ri.get("mechanism_lineage_id"),
           "semantic_lineage":params.get("semantic_lineage_sha256"),
           "experiment_id":ri.get("experiment_id"), "artifact_id":ri.get("artifact_instance_id"),
           "latest_task_status":base.get("status"), "lifecycle_event_count":len(events),
           "claim_ids":sorted(claims), "claim_count":len(claims),
           "claimed":bool(claims or "claimed" in statuses or rs),
           "running":bool("running" in statuses or rs),
           "engine_invoked":invocations.get(tid,{}).get("engine_command_observed",False),
           "preflight_blocked":invocations.get(tid,{}).get("preflight_blocked",False),
           "engine_invocation_unknown":bool(rs and invocations.get(tid,{}).get("engine_command_absent",False)),
           "result_rows":len(rs), "result_status":latest_result.get("status"),
           "evidence_index_rows":len(es), "unique_evidence_ids":len({r.get("evidence_id") or r.get("content_sha256") for r in es}),
           "canonical_execution_count":len(economics), "canonical_current":tid in current_tasks,
           "verdict":latest_structured.get("verdict"), "trade_count":count,
           "economic_class":econ_class, "trial_rows":len(trials.get(tid,[])),
           "is_replicate":(trials.get(tid) or [{}])[-1].get("is_replicate"),
           "economic_terminal":bool(economics and count is not None and count>0 and
                latest_structured.get("verdict") not in {"INCONCLUSIVE_DATA_CONTINUITY"}),
           "sample_gate_passed":(latest_structured.get("candidate_gate") or {}).get("checks",{}).get("sample_thickness"),
           "engineering_failure":bool(not economics and latest_result.get("status") in {"failed","error","partial"}),
           "zero_trade":bool(economics and count==0),
           "data_inconclusive":bool(economics and latest_structured.get("verdict")=="INCONCLUSIVE_DATA_CONTINUITY"),
           "failure_reason":diag_results.get(tid,{}).get("failure_reason") or ("UNSPECIFIED_WORKER_FAILURE" if latest_result.get("status")=="failed" else None),
           "rawrefs":{
              "tasks":[{"record":r["_record_ordinal"],"sha256":r["_source_record_sha256"]} for r in events],
              "results":[{"record":r["_record_ordinal"],"sha256":r["_source_record_sha256"],"result_id":r.get("result_id")} for r in rs],
              "evidence":[{"record":r["_record_ordinal"],"stored_as":r.get("stored_as"),"sha256":r.get("content_sha256")} for r in es],
              "structured":[{"record":r["_record_ordinal"],"canonical_execution_id":r.get("canonical_execution_id"),"evidence_ref":r.get("evidence_ref")} for r in ss]}}
    all_backtests.append(row)

def summarize(lo,hi):
    cohort = [r for r in all_backtests if within(r["created_at"],lo,hi)]
    tids = {r["task_id"] for r in cohort}
    bt_events = [r for tid in tids for r in tasks[tid] if within(r.get("_event_time_utc"),lo,hi)]
    prior = [r for r in all_backtests if dt(r["created_at"]) and dt(r["created_at"])<lo]
    seen_mechanisms = {r["mechanism_family"] for r in prior if r["mechanism_family"]}
    seen_experiments = {r["experiment_id"] for r in prior if r["experiment_id"]}
    fresh_mechs = {r["mechanism_family"] for r in cohort if r["mechanism_family"]}-seen_mechanisms
    novel_origin = {r["mechanism_family"] for r in cohort if r["mechanism_family"] in fresh_mechs and r["experiment_type"]=="MECHANISM"}
    proposals = [r for r in data["strategy_family_proposals"]["rows"] if within(r.get("timestamp"),lo,hi)]
    proposal_ids = {r.get("candidate_id") for r in proposals}
    prior_pids = {r.get("candidate_id") for r in data["strategy_family_proposals"]["rows"] if dt(r.get("timestamp")) and dt(r.get("timestamp"))<lo}
    supply_new = proposal_ids-prior_pids
    ingest = [r for r in data["safe_task_ingestion_manifest"]["rows"] if within(r.get("timestamp"),lo,hi) and not r.get("dry_run")]
    economic_ingest = [r for r in ingest if r.get("source")=="observer_candidate_bridge_v2"]
    diag_ingest=[r for r in diagnostics["admission_errors"] if within(r.get("timestamp"),lo,hi)]
    bridge_errors=[e for r in diag_ingest if r.get("source")=="observer_candidate_bridge_v2" for e in r["errors"]]
    admission_ids = {v.get("task_id") for r in ingest for v in r["ingested"] if v.get("task_id") in tids}
    daily = []
    for d in range(7):
        a=lo+timedelta(days=d); b=a+timedelta(days=1)
        daily.append({"start":a.isoformat(),"admitted_tasks":sum(within(r["created_at"],a,b) for r in cohort)})
    activity_tasks = [r for r in all_backtests if any(within(e.get("_event_time_utc"),lo,hi) for e in tasks[r["task_id"]])]
    all_type_counts=C.Counter()
    for tid,ev in tasks.items():
        cr=[dt(e.get("created_at")) for e in ev if dt(e.get("created_at"))]
        if cr and lo<=min(cr)<hi:
            all_type_counts[next((e.get("task_type") for e in reversed(ev) if e.get("task_type")),"UNKNOWN")]+=1
    out = {"window_start":lo.isoformat(),"window_end":hi.isoformat(),"all_task_type_counts":dict(all_type_counts),
           "proposal_rows":len(proposals),"unique_proposed_candidates":len(proposal_ids),
           "first_ever_proposed_candidates":len(supply_new),"proposal_experiment_types":dict(C.Counter(r.get("experiment_type") or "UNCLASSIFIED" for r in proposals)),
           "admitted_backtest_tasks":len(cohort),"independent_admission_receipt_tasks":len(admission_ids),
           "claimed_backtest_tasks":sum(r["claimed"] for r in cohort),
           "running_or_result_backtest_tasks":sum(r["running"] for r in cohort),
           "actual_engine_command_tasks":sum(r["engine_invoked"] for r in cohort),
           "preflight_blocked_tasks":sum(r["preflight_blocked"] for r in cohort),
           "engine_invocation_unknown_result_tasks":sum(r["engine_invocation_unknown"] for r in cohort),
           "unique_claim_attempts":sum(r["claim_count"] for r in cohort),
           "task_lifecycle_events_in_window":len(bt_events),
           "task_lifecycle_excess_over_unique_tasks":len(bt_events)-len({e["task_id"] for e in bt_events}),
           "completed_result_tasks":sum(bool(r["result_rows"]) for r in cohort),
           "result_rows":sum(r["result_rows"] for r in cohort),
           "engineering_failure_tasks":sum(r["engineering_failure"] for r in cohort),
           "engine_export_tasks":sum(bool(r["canonical_execution_count"]) for r in cohort),
           "effective_economic_terminal_tasks":sum(r["economic_terminal"] for r in cohort),
           "zero_trade_tasks":sum(r["zero_trade"] for r in cohort),
           "data_inconclusive_tasks":sum(r["data_inconclusive"] for r in cohort),
           "economic_reject_nonzero_tasks":sum(r["economic_terminal"] and r["verdict"]=="NEGATIVE" for r in cohort),
           "sample_qualified_economic_terminal_tasks":sum(r["economic_terminal"] and r["sample_gate_passed"] is True for r in cohort),
           "sample_qualified_unique_candidates":len({r["candidate_id"] for r in cohort if r["economic_terminal"] and r["sample_gate_passed"] is True}),
           "thin_sample_economic_terminal_tasks":sum(r["economic_terminal"] and r["sample_gate_passed"] is False for r in cohort),
           "not_resulted_tasks":sum(not r["result_rows"] for r in cohort),
           "evidence_index_rows":sum(r["evidence_index_rows"] for r in cohort),
           "evidence_indexed_tasks":sum(bool(r["evidence_index_rows"]) for r in cohort),
           "canonically_consumed_execution_tasks":sum(bool(r["canonical_execution_count"]) for r in cohort),
           "trial_receipted_tasks":sum(bool(r["trial_rows"]) for r in cohort),
           "current_control_plane_tasks":sum(r["canonical_current"] for r in cohort),
           "unique_candidate_ids":len({r["candidate_id"] for r in cohort}),
           "unique_mechanism_family_ids":len({r["mechanism_family"] for r in cohort if r["mechanism_family"]}),
           "first_seen_origin_mechanism_families":len(novel_origin),
           "unique_declared_experiment_ids":len({r["experiment_id"] for r in cohort if r["experiment_id"]}),
           "distinct_new_declared_experiment_ids":len({r["experiment_id"] for r in cohort if r["experiment_id"]}-seen_experiments),
           "task_experiment_types":dict(C.Counter(r["experiment_type"] or "UNCLASSIFIED" for r in cohort)),
           "canonical_trial_replicates":sum(r["is_replicate"] is True for r in cohort),
           "economic_reject_nonreplicate_tasks":sum(r["economic_terminal"] and r["is_replicate"] is False for r in cohort),
           "actual_positive_verdicts":sum(r["verdict"]=="POSITIVE" for r in cohort),
           "ingestion_rows_all":len(ingest),"ingestion_errors_all":sum(len(r["errors"]) for r in ingest),
           "ingestion_skips_all":sum(len(r["skipped"]) for r in ingest),
           "observer_bridge_ingestion_rows":len(economic_ingest),
           "observer_bridge_ingestion_errors":sum(len(r["errors"]) for r in economic_ingest),
           "observer_bridge_ingestion_skips":sum(len(r["skipped"]) for r in economic_ingest),
           "observer_bridge_ingestion_error_breakdown":dict(C.Counter(e.get("error","UNKNOWN") for e in bridge_errors)),
           "observer_bridge_failed_distinct_payload_hashes":len({e.get("raw_sha256") for e in bridge_errors if e.get("raw_sha256")}),
           "engineering_failure_breakdown":dict(C.Counter(r["failure_reason"] for r in cohort if r["engineering_failure"])),
           "activity_backtest_tasks":len(activity_tasks),"carry_in_activity_tasks":len({r["task_id"] for r in activity_tasks}-tids),
           "all_backtest_lifecycle_activity_rows":sum(sum(within(e.get("_event_time_utc"),lo,hi) for e in tasks[r["task_id"]]) for r in activity_tasks),
           "daily_supply":daily,
           "task_ids":sorted(tids)}
    assert out["completed_result_tasks"] == out["engine_export_tasks"] + out["engineering_failure_tasks"]
    assert out["completed_result_tasks"] == out["actual_engine_command_tasks"] + out["preflight_blocked_tasks"] + out["engine_invocation_unknown_result_tasks"]
    assert out["engine_export_tasks"] == out["effective_economic_terminal_tasks"] + out["zero_trade_tasks"] + out["data_inconclusive_tasks"]
    return out

out={"cutoff":END.isoformat(),"preceding_7d":summarize(START,SPLIT),"last_7d":summarize(SPLIT,END),
     "method":"task creation cohort, outcomes as of fixed cutoff; activity and carry-in separately; economic terminal requires actual export, nonzero trades, no data-continuity inconclusive",
     "canonical_projection_stats_sanitized_input":projection["stats"],
     "tasks":[r for r in all_backtests if within(r["created_at"],START,END)]}
out["canonical_projection_caution"]="Sanitized historical projection cannot reproduce protected metric-dependent global stats. Only window-specific task joins and current slot identities are used here; native state statistics are separately captured."
(HERE/"funnel.json").write_text(json.dumps(out,indent=2)+"\n")
with (HERE/"task_funnel.csv").open("w",newline="") as f:
    cols=[k for k in out["tasks"][0] if k not in {"rawrefs","claim_ids"}]
    w=csv.DictWriter(f,fieldnames=cols,extrasaction="ignore");w.writeheader();w.writerows(out["tasks"])
print(json.dumps({k:{a:b for a,b in v.items() if a not in {"task_ids","daily_supply"}} for k,v in out.items() if k in {"last_7d","preceding_7d"}},indent=2))
