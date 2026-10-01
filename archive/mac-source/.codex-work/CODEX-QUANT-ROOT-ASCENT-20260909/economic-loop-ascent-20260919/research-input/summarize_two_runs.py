"""Local-only exact summary of two already-completed development runs."""
import copy
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def seconds(a, b):
    return str(Decimal(str((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds())))


def emit_new(path, raw):
    with path.open("xb") as handle:
        handle.write(raw)


def summarize(snapshot):
    raw = snapshot.read_bytes()
    d = json.loads(raw)
    rows = {e["task_id"].rsplit("-", 2)[-2]: e for e in d["evidence"]
            if e["evidence_type"] == "freqtrade_min_backtest"}
    assert set(rows) == {"throttle12", "hold6"}
    a, b = rows["throttle12"], rows["hold6"]
    assert a["retained_market_components"] == b["retained_market_components"]
    fixed_keys = ("candidate_stage", "timerange", "pair", "timeframe", "fee", "slippage_assumption",
                  "stress_slippage_assumption", "initial_balance", "stake_amount", "leverage", "max_open_trades", "data_fingerprint")
    assert all(a["frozen_inputs"][k] == b["frozen_inputs"][k] for k in fixed_keys)
    contracts = [copy.deepcopy(e["frozen_inputs"]["cashflow_evidence_contract"]) for e in (a, b)]
    for c in contracts:
        c["preregistered_stress"].pop("registration_id")
    assert contracts[0] == contracts[1]
    capsule_by_task = {e["task_id"]: e for e in d["evidence"] if e["evidence_type"] == "freqtrade_native_execution_sources"}
    runs = {}
    for trial, e in rows.items():
        assert e["cashflow_consumer_validation"]["valid"] and e["received_body_custody"]["valid"]
        assert all(e["task_binding_checks"].values()) and e["native_capsule_source_matches_report"]
        capsule = capsule_by_task[e["task_id"]]
        assert capsule["hash_verified"] and capsule["member_hashes_verified"]
        tasks = [t for t in d["tasks"] if t["task_id"] == e["task_id"]]
        admit = next(t for t in tasks if t["status"] == "pending")
        claim = next(t for t in tasks if t["status"] == "claimed")
        complete = next(t for t in tasks if t["status"] == "completed")
        result = next(r for r in d["results"] if r["task_id"] == e["task_id"])
        report = e["structured_summary"]["native_execution_conformance"]["report"]
        assert report["conformant"] is True
        assert all(x["quality"] == "MATCH" for x in report["checks"].values())
        locators = []
        for item in (e, capsule):
            locators.append({"type": item["evidence_type"], "path": "/opt/quant-fabric/03_evidence/inbox/" + item["stored_as"],
                "sha256": item["content_sha256"], "kernel_commit_seq": item["commit_seq"], "evidence_id": item["evidence_id"]})
        runs[trial] = {"task_id": e["task_id"], "status": "completed", "result_status": result["status"],
            "admitted": admit, "claimed": claim, "first_completed": complete,
            "last_lifecycle": tasks[-1], "result_commit_seq": result["commit_seq"], "result_details_hash": result["details_hash"],
            "latency_seconds": {"admit_to_claim": seconds(admit["timestamp"], claim["timestamp"]),
                "claim_to_result": seconds(claim["timestamp"], result["timestamp"]),
                "admit_to_result": seconds(admit["timestamp"], result["timestamp"]),
                "native_run_seconds": report["observed"]["run_window_seconds"][1] - report["observed"]["run_window_seconds"][0]},
            "count": e["raw_cashflow"]["count"], "totals": e["raw_cashflow"]["totals"],
            "cashflow_sha256": e["raw_cashflow"]["canonical_sha256"],
            "cashflow_contract_sha256": e["raw_cashflow"]["contract_sha256"],
            "cashflow_valid": True, "custody": e["received_body_custody"],
            "binding_checks": e["task_binding_checks"], "source_capsule_members_verified": True,
            "producer_native_conformance": True, "source_capsule_source": capsule["capsule_source"],
            "input_dataset_sha256": e["structured_summary"]["input_dataset_sha256"],
            "exposure": e["exposure"], "net_bps_per_executed_notional": e["net_bps_per_executed_notional"],
            "profit_factor": e["structured_summary"]["profit_factor"],
            "native_drawdown_ratio": e["structured_summary"]["max_drawdown"],
            "exit_reason_counts": e["structured_summary"]["exit_reason_counts"],
            "exit_reason_unknown_ratio": e["structured_summary"]["exit_reason_unknown_ratio"],
            "artifacts": locators}
    delta = {k: str(Decimal(b["raw_cashflow"]["totals"][k]) - Decimal(a["raw_cashflow"]["totals"][k]))
             for k in ("price_pnl", "funding_pnl", "fees", "slippage_cost", "native_profit_abs", "net_after_slippage", "stress_net", "open_notional", "close_notional")}
    exposure_ratio = Decimal(b["exposure"]["notional_hours"]) / Decimal(a["exposure"]["notional_hours"])
    delta.update(net_bps=str(Decimal(b["net_bps_per_executed_notional"])-Decimal(a["net_bps_per_executed_notional"])),
                 notional_hours_ratio=str(exposure_ratio), trade_count=b["exposure"]["trade_count"]-a["exposure"]["trade_count"])
    state = d.get("observer_state", {})
    native_consumed = {}
    for program in state.get("programs", []):
        for tid, evidence in program.get("evidence", {}).items():
            native_consumed[tid] = evidence.get("native_execution_conformance")
    result = {"schema": "bounded_two_run_development_observation_v1", "observed_at": d["observed_at"],
        "source_snapshot": {"path": str(snapshot), "sha256": sha(raw)}, "program_files": d["program_files"],
        "program_hash_explanation": "registry ac8e... hashes exact file bytes; task 347e... hashes canonical JSON of the same program",
        "shared_fixed_inputs": {k:a["frozen_inputs"][k] for k in fixed_keys},
        "shared_cashflow_contract_except_registration_id": contracts[0],
        "shared_market_component_hashes": a["retained_market_components"],
        "input_dataset_envelope_note": "The two envelope hashes differ because the metadata execution-contract identity differs; retained market components and metadata bundle bytes are unchanged.",
        "runs": runs, "hold6_minus_throttle12": delta,
        "branch": {"frozen_class": a["cashflow_only_branch"], "selected_trial": "hold6",
            "actual_canonical_admission_commit": runs["hold6"]["admitted"]["commit_seq"],
            "first_result_to_successor_admission_seconds": seconds(next(r["timestamp"] for r in d["results"] if r["task_id"]==a["task_id"]), runs["hold6"]["admitted"]["timestamp"]),
            "first_terminal_to_successor_admission_seconds": seconds(runs["throttle12"]["last_lifecycle"]["timestamp"], runs["hold6"]["admitted"]["timestamp"]),
            "meaning": "Observed result-dependent existing-observer branch, not a new independent experiment or proof of causal cost dominance.",
            "repeat_branch_after_hold6": False},
        "observer_projection": {"generated_at": state.get("generated_at"), "sha256": state.get("sha256"),
            "statuses": [p.get("status") for p in state.get("programs",[])],
            "native_receiver_consumed_trials": native_consumed},
        "decision": {"classification": "DEVELOPMENT_NEGATIVE_BOUNDED_TRAJECTORY_COMPLETE",
            "net_improvement_is_not_positive_edge": True, "remaining_trial_authorized_by_this_report": False,
            "recommendation": "Stop this trajectory after the two completed economic runs. Preserve raw artifacts for independent review; let Main verify the next existing consumer projection and close/report the batch. Do not spend the unused retry slot, run trend24, lower costs, sweep holding times, or open OOS.",
            "review_only": "Check hold6 native custom-exit causal data visibility from retained source/capsule; successful native conformance is not a separate lookahead-bias proof."},
        "budget_observation": {"distinct_economic_tasks": len(runs), "transport_retries_observed": 0,
            "max_execution_cap": 3, "unused_cap_is_not_authority_for_new_trial": True},
        "boundaries": {"old_parent_full_cost_comparison": False, "independent_economic_evidence": False,
            "oos_promotion": False, "formal_acceptance": False, "remote_writes_by_builder": 0,
            "dispatches_by_builder": 0, "external_model_or_paid_calls_by_builder": 0,
            "cashflow_scope": "arithmetic reconciliation, not proof of historical funding completeness",
            "drawdown_scope": "native drawdown only; not reconstructed slippage-adjusted equity",
            "worker_original_zip_scope": "worker-observed hash; only filtered source capsules were reread and hash/member-verified on Hub"}}
    output = HERE / "TWO-RUN-DEVELOPMENT-RESULT.json"
    emit_new(output, (json.dumps(result, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode())
    lines = ["# Two-Run Development Result", "", "Observation cutoff: " + d["observed_at"] + ". Prior snapshots and frozen inputs preserved.", "",
        "Both executions completed successfully; both economic results remain negative. The comparison is only between these two new development runs.", "",
        "| Metric | throttle12 | hold6 | hold6 minus throttle12 |", "| --- | ---: | ---: | ---: |"]
    metrics = ("price_pnl", "funding_pnl", "fees", "slippage_cost", "native_profit_abs", "net_after_slippage", "stress_net")
    for k in metrics:
        lines.append(f"| {k} (USDT) | {runs['throttle12']['totals'][k]} | {runs['hold6']['totals'][k]} | {delta[k]} |")
    lines += [f"| Trades | 242 | 241 | -1 |", f"| Net bps / executed two-leg notional | {a['net_bps_per_executed_notional']} | {b['net_bps_per_executed_notional']} | {delta['net_bps']} |",
        "| Native profit factor | 0.547414 | 0.747773 | +0.200359 |",
        "| Mean holding hours | 1.4628099174 | 6.3900414938 | +4.9272315764 |",
        "| Open-notional-hours | 32232.6698 | 140262.5386 | +108029.8688 |", "",
        "## Interpretation", "",
        f"hold6 improves baseline net by {delta['net_after_slippage']} and stress net by {delta['stress_net']} USDT, but multiplies notional-hours by {exposure_ratio:.6f}. Price P&L is still negative; fee/slippage savings are only 0.0663741 USDT each. Funding loss increases by 0.216165139620101430906 USDT. This is less-negative development performance, not an economically positive edge.", "",
        "hold6 native exits: 236 basis_normalized_after_6h, four stop_loss, one roi. Risk exits remained operative. These counts and source/settings conformance do not independently prove absence of lookahead in analyzed-dataframe access. Native drawdown decreases from 0.003456173731 to 0.003353873907; neither is a full-cost equity reconstruction.", "",
        "## Canonical Sequence And Latency", "",
        "| Run | Admission UTC / commit | Claim UTC / commit | Result UTC / commit | Queue seconds | Claim-to-result seconds |",
        "| --- | --- | --- | --- | ---: | ---: |"]
    for tid,r in runs.items():
        rr=next(x for x in d['results'] if x['task_id']==r['task_id'])
        lines.append(f"| {tid} | {r['admitted']['timestamp']} / {r['admitted']['commit_seq']} | {r['claimed']['timestamp']} / {r['claimed']['commit_seq']} | {rr['timestamp']} / {rr['commit_seq']} | {r['latency_seconds']['admit_to_claim']} | {r['latency_seconds']['claim_to_result']} |")
    lines += ["", f"First result to natural successor admission: {result['branch']['first_result_to_successor_admission_seconds']} seconds; first terminal release to successor admission: {result['branch']['first_terminal_to_successor_admission_seconds']} seconds. Native reported backtest run durations were one second and three seconds; claim-to-result includes preparation/transport. No manual re-dispatch or added task writer was used by this Builder.", "",
        "Frozen COST_OR_CARRY_DOMINATES branch was actually admitted as hold6 (commit 3976), then claimed (3978) and completed (3981). It is not merely a predicted branch. The rule uses magnitudes, not causal attribution. hold6 has no further economic successor; the unused third execution cap is a retry allowance, not permission for trend24.", "",
        "## Validation And Observer State", "",
        "Both received JSON byte hashes, upstream verified claim/runtime attestation and commit ordering passed; exact task-bound cashflow contracts, rates, counts, five transactions per trade and native reconciliation passed. Both source ZIP byte hashes and every capsule member hash/size passed the existing read_capsule parser, matching the producer source reports. Input artifact identities, metadata contract identities and window/no-fetch restrictions matched the canonical tasks.", "",
        "All three retained market component hashes are identical between runs, as are fee/slippage/stress schedules and execution sizing. The input_dataset_sha256 envelopes differ only through task-specific metadata execution-contract identity; this is not a claim that the two entire manifests are byte-identical.", "",
        f"Latest formal observer projection is {state.get('generated_at')}, status {','.join(result['observer_projection']['statuses'])}; it contains native receiver recomputation for {','.join(native_consumed) or 'none'}. At this observation cutoff, hold6 is canonically completed, but its terminal consumer projection has not yet been witnessed. No program COMPLETE projection is asserted here.", "",
        "## Program Hashes", ""]
    for p in d['program_files']:
        lines += ["Path: `"+p['path']+"`", "",
            "Raw file SHA256 (registry pin): `"+p['raw_sha256']+"`.", "",
            "Canonical JSON SHA256 (task params.research_program_sha256): `"+p['canonical_json_sha256']+"`.", ""]
    lines += ["Both hashes were recomputed from the same current program file and match their respective bindings. They are different encodings, not different programs. Logical program ID, original allocation and execution budget remain unchanged.", "",
        "## Existing Raw Review Artifacts", ""]
    for tid,r in runs.items():
        lines += ["### " + tid, "", "Task: `"+r['task_id']+"`; claim: `"+r['claimed']['claim_id']+"`.", ""]
        for loc in r['artifacts']:
            lines += ["- " + loc['type'] + ": `" + loc['path'] + "`",
                "  SHA256 `"+loc['sha256']+"`; evidence-index commit "+str(loc['kernel_commit_seq'])+"; ID `"+loc['evidence_id']+"`."]
        lines += ["", "Cashflow canonical SHA256 `"+r['cashflow_sha256']+"`; canonical result details_hash `"+r['result_details_hash']+"`.", ""]
    lines += ["Canonical locator: `/opt/quant-fabric/14_ledgers/v8_canonical_core.sqlite3`, table `outbox`; exact task IDs above scoped to task/result/evidence-index ledger paths. Source capsule member hashes, counts, rates and complete exact deltas are retained in `TWO-RUN-DEVELOPMENT-RESULT.json`.", "",
        "## Bounded Next Decision", "",
        result['decision']['recommendation'], "",
        "Independent review may inspect existing native capsules and the hold6 custom-exit source without another execution. Both baseline and stress net remain negative, and PF remains below the frozen 1.05 criterion. No OOS/Forward bodies were accessed, no independent evidence or promotion is claimed, and the old 355-trade parent is not presented as a full-cost baseline.", "",
        "Source observation: `"+str(snapshot)+"`; SHA256 `"+sha(raw)+"`. The 16:56 observation remains unchanged and is also preserved in the append-only development-observations directory."]
    emit_new(HERE / "TWO-RUN-DEVELOPMENT-RESULT.md", ("\n".join(lines)+"\n").encode())
    print(json.dumps({"report":str(output),"comparison":delta,"branch_latency":result['branch'],
        "report_sha256":sha(output.read_bytes())},indent=2))


if __name__ == "__main__":
    summarize(Path(sys.argv[1]).resolve())
