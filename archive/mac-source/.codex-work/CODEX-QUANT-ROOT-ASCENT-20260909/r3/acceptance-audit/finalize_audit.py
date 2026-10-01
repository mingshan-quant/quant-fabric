"""Derive the local audit summary and verify its evidence before final inventory."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MISSION = HERE.parent.parent
a = json.loads((HERE / "read_acceptance_evidence.json").read_bytes())
g = json.loads((HERE / "read_governance_evidence.json").read_bytes())
d = json.loads((HERE / "read_details_evidence.json").read_bytes())
expected = "a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd"
assert g["derived_delivery_identity"] == expected
assert d["manifest_sha256"] == "96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469"
assert a["root_pointer_sha256"] == g["root_pointer_sha256"] == d["root_pointer_sha256"]
assert all(r["canonical_accepted"] is False for r in a["registry_rows"])
assert len(a["session"]["denied_calls"]) == len(d["historical_commands"]) == 4
assert {r["arguments_sha256"] for r in a["session"]["denied_calls"]} == {r["arguments_sha256"] for r in d["historical_commands"]}
latest = {}
first = {}
for row in g["canonical_program_tasks"]:
    if not str(row.get("params.research_program_id") or "").startswith("carry-cashflow-development-20260909-"):
        continue
    first.setdefault(row["task_id"], row["commit_seq"])
    latest[row["task_id"]] = row
assert len(latest) == 6
assert all(r["status"] in ("failed", "completed") for r in latest.values())
assert len(g["canonical_program_tasks"]) < 150
assert g["current_program_state"]["programs"][0]["status"] == "BUDGET_COMPLETE"
assert g["recovery_attachment"]["budget"]["charged"] == len(latest)
assert all(not v["exists"] for v in g["known_governance_entries"].values())
assert d["cron_reference_matches"] == []
summary = {
    "schema": "bounded_r3_sidecar_audit_v1",
    "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
    "continuation": "R3",
    "created_at": datetime.now(timezone.utc).isoformat(),
    "observation_window_end": d["observed_at"],
    "delivery_identity": expected,
    "manifest_sha256": d["manifest_sha256"],
    "root_pointer_sha256": d["root_pointer_sha256"],
    "formal_acceptance": False,
    "audit_status": "COMPLETE_NOT_FORMAL_ACCEPTANCE",
    "registry_status": "NEW_UNREVIEWED",
    "canonical_accepted": False,
    "charged_attempts": [{"task_id": tid, "program_id": row["params.research_program_id"], "first_commit": first[tid], "terminal_commit": row["commit_seq"], "status": row["status"]} for tid, row in latest.items()],
    "old_budget": {"ceiling": 6, "charged": 6, "remaining": 0},
    "new_plan_execution_authority": "NOT_ESTABLISHED_IN_INSPECTED_OWNER_TEXTS_AND_CANONICAL_ENTRIES",
    "next_consumer_label_proves_live_review": False,
    "acceptance_route": "EXISTING_HERMES_REAL_INTERACTIVE_SESSION_WITH_NORMAL_PER_ACTION_HUMAN_APPROVAL_AND_UNAFFECTED_EVALUATOR_FOR_CONTROL_SURFACE_CONFLICTS",
    "acceptance_route_executed": False,
    "minimum_budget_request_if_no_existing_delegation": {"development_executions": 1, "max_task_seconds": 1800, "worker_concurrency": 1, "automatic_retries": 0, "authorized_by_this_audit": False},
    "scope": {"remote_application_writes": 0, "hermes_invocations": 0, "signer_invocations": 0, "research_executions": 0, "approval_changes": 0, "new_tasks": 0, "secret_reads": 0, "protected_oos_reads": 0},
    "unknown": ["two_specific_historical_tirith_findings", "current_credentials_and_effective_config", "actual_live_approval", "full_frozen_file_and_original_zip_acceptance", "uninspected_delegation_or_alternative_scheduler"],
}
with (HERE / "SUMMARY.json").open("x") as handle:
    json.dump(summary, handle, indent=2)
    handle.write("\n")
inputs = ["knowledge/r3-received/OWNER_CONTINUATION_R3.txt", "MISSION.md", "R2_FROZEN/README.md", "R2_FROZEN/scope.json", "knowledge/r2-received/R2.txt", "knowledge/r2-received/OWNER_INTENT_20260909.md", "autonomous-discovery/HANDOFF.md", "autonomous-discovery/policy.template.json", "governance-consumer/HANDOFF_STATUS.md", "governance-consumer/consumer_policy_candidate.json"]


def fingerprint(path):
    data = path.read_bytes()
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


inventory = {"generated_at": datetime.now(timezone.utc).isoformat(), "audit_files": {p.name: fingerprint(p) for p in sorted(HERE.iterdir()) if p.is_file() and p.name != "FILES_SHA256.json"}, "input_references": {str(MISSION / p): fingerprint(MISSION / p) for p in inputs}}
with (HERE / "FILES_SHA256.json").open("x") as handle:
    json.dump(inventory, handle, indent=2)
    handle.write("\n")
for name, spec in inventory["audit_files"].items():
    assert fingerprint(HERE / name) == spec
print(json.dumps({"verification": "PASS", "charged_attempts": len(latest), "audit_files": len(inventory["audit_files"]), "summary_sha256": fingerprint(HERE / "SUMMARY.json")["sha256"], "readme_sha256": fingerprint(HERE / "README.md")["sha256"]}, indent=2))
