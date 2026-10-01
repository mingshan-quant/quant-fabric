#!/usr/bin/env python3
"""Verify only the local, frozen audit and emit a reproducible file manifest."""
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name).read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


checks = []


def check(name, condition):
    assert condition, name
    checks.append(name)


funnel = read("funnel.json")
tasks = funnel["tasks"]
check("44_unique_task_ids", len(tasks) == len({r["task_id"] for r in tasks}) == 44)
check("all_cohort_tasks_development", all(r["stage"] in ("discovery", "development", "developmental") for r in tasks))
check("44_unique_claim_ids", len({c for r in tasks for c in r["claim_ids"]}) == 44)
for name, expected in [("preceding_7d", (8, 4, 1, 1, 6)), ("last_7d", (36, 18, 17, 13, 18))]:
    p = funnel[name]
    fields = ("admitted_backtest_tasks", "actual_engine_command_tasks", "engine_export_tasks", "effective_economic_terminal_tasks", "engineering_failure_tasks")
    check(name + "_headline_counts", tuple(p[k] for k in fields) == expected)
    check(name + "_admission_receipts", p["admitted_backtest_tasks"] == p["independent_admission_receipt_tasks"])
    check(name + "_returned_partition", p["completed_result_tasks"] == p["engineering_failure_tasks"] + p["engine_export_tasks"])
    check(name + "_invocation_partition", p["completed_result_tasks"] == p["actual_engine_command_tasks"] + p["preflight_blocked_tasks"] + p["engine_invocation_unknown_result_tasks"])
    check(name + "_export_partition", p["engine_export_tasks"] == p["effective_economic_terminal_tasks"] + p["zero_trade_tasks"] + p["data_inconclusive_tasks"])
    check(name + "_consumption_complete", p["engine_export_tasks"] == p["canonically_consumed_execution_tasks"] == p["trial_receipted_tasks"])
check("csv_one_row_per_task", len(list(csv.DictReader((HERE / "task_funnel.csv").open()))) == 44)
check("no_positive_verdicts", all(r["verdict"] != "POSITIVE" for r in tasks))
check("sample_qualified_one_candidate", funnel["last_7d"]["sample_qualified_unique_candidates"] == 1)
check("twelve_replicate_receipts", funnel["last_7d"]["canonical_trial_replicates"] == 12)

extra = read("enrichment.json")
check("protected_summaries_withheld", all("development_summary" not in r and "total_trades" not in r for r in extra["structured"] if not r["development_metrics_permitted"]))
check("all_44_cost_payloads_same_rates", len(extra["task_contracts"]) == 44 and all(r["params"].get("fee") == 0.0005 and r["params"].get("slippage_assumption") == 0.0005 for r in extra["task_contracts"]))
check("funding_rate_not_requested", all("funding_rate_assumption" not in r["params"] for r in extra["task_contracts"]))
check("no_exact_carry_short_named_parent_in_structured_index", not any("carry" in str(r.get("candidate_id", "")).lower() or "short" in str(r.get("candidate_id", "")).lower() for r in extra["structured"]))
cards = extra["states"]["research_opportunity_compiler_state"]["data"]["cards"]
reserved = [c for c in cards if c.get("blocked_by") == "mechanism_family_reserved_by_materialized_artifact"]
check("eight_reserved_also_budget_exhausted", len(reserved) == 8 and all("mechanism_family_trial_budget_exhausted" in c["blocked_reasons"] for c in reserved))

active = read("active_source.json")
worker = HERE / "source/active_local_worker_client.py"
expected_source = "82f6b776878bbf9056012b3e3c1b0738b642b81f6569851876fa758843fc4f33"
expected_package = "5b2bc34214b1f1278a2ef417324c501125d17210ecf49aaa35b3e6cc414a079a"
check("active_source_exact_hash", digest(worker) == expected_source)
check("active_package_exact_hash", active["package_sha256"] == expected_package)
node = read("diagnostics.json")["node_identity"]
check("runtime_source_hash_matches", node.get("runtime_source_hash", node.get("source_hash")) == expected_source)
check("synthetic_semantics_passed", read("semantic_probes.json")["all_assertions_passed"] is True)
for path, sha in read("semantic_probes.json")["source_hashes"].items():
    check("synthetic_source_" + Path(path).name, digest(Path(path)) == sha)

jobs = read("governance.json")["jobs"]
enabled = [j for j in jobs if j.get("enabled")]
check("hermes_38_jobs_34_enabled", len(jobs) == 38 and len(enabled) == 34)
check("all_enabled_hermes_jobs_no_agent", all(j["no_agent"] is True for j in enabled))
byid = {j["id"]: j for j in jobs}
check("notification_observer_10m", byid["d786d873fc34"]["schedule"]["minutes"] == 10)
check("legacy_bridge_paused", byid["bef7bacec462"]["enabled"] is False and byid["bef7bacec462"]["state"] == "paused")
chain = read("governance_chain.json")
check("crond_and_hermes_active", all(v == "active" for v in chain["active_services"].values()))
cron = next(f for f in chain["files"] if f["path"] == "/etc/cron.d/quant-fabric-research-observer")
check("existing_os_observer_10m", cron["source"].startswith("4-59/10 * * * * root flock") and "observer_candidate_bridge.py" in cron["source"])

for receipt_path in sorted(HERE.glob("*.receipt.json")):
    receipt = json.loads(receipt_path.read_text())
    output = HERE / (receipt_path.name.removesuffix(".receipt.json") + ".json")
    check("receipt_" + output.name, digest(output) == receipt["output_sha256"])
    for source in read(output.name).get("files", []):
        if "source" not in source:
            continue
        check("collected_source_" + source["path"], hashlib.sha256(source["source"].encode()).hexdigest() == source["sha256"])
        local = HERE / "source" / Path(source["path"]).name
        check("local_source_" + local.name, digest(local) == source["sha256"])

verification = {"scope": str(HERE), "all_checks_passed": True, "check_count": len(checks), "checks": checks,
    "qualification": "Local frozen-data consistency, source/receipt integrity and synthetic code semantics only; no new economic or remote execution evidence."}
(HERE / "verification.json").write_text(json.dumps(verification, indent=2) + "\n")
manifest = {"scope": str(HERE), "files": [{"path": str(p.relative_to(HERE)), "size": p.stat().st_size, "sha256": digest(p)}
    for p in sorted(HERE.rglob("*")) if p.is_file() and p.name != "manifest.json"]}
(HERE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(json.dumps({"all_checks_passed": True, "check_count": len(checks), "manifest_files": len(manifest["files"])}, indent=2))
