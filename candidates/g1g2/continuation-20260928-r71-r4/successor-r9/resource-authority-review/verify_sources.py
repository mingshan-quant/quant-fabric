"""Read-only exact-file custody/semantic probes. No allocation or decision issuance."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
G = D.parent
H = D / "successor-r9/handoff-r9-settlement-20260929"
S = H / "sources"
R = Path("04_reports/CODEX-QUANT-ROOT-ASCENT-20260909")
I = R / "g1g2-ascent-20260926/r71-integration"
E = R / "economic-loop-ascent-20260919/continuation-01"
O = G / "continuation-20260927-r71/hub-governance"
P = S / "11_packages/research_supply/economic-loop-c01-governed-successor-07"
A = D / "successor-r8/shadow04/adapter"
HM = D / "successor-r9/handoff-material-r9-20260929"
SM = HM / "sources"
MC = SM / I / "material-contract-r9/governance-correction"
CAP = MC / "capture/a3b33742a3e086ea6c74950100342c094d6cf7a9926b0faa00e5c56639c63ba9/eec5e0c37644f58b47d0d71fdac65ffaf09c023cff4867d94c1c6dc9e2f26be3"
ATTEMPTS = {"network": 0, "subprocess": 0, "write": 0}


def audit(event, args):
    kind = None
    if event.startswith("socket."):
        kind = "network"
    elif event in {"subprocess.Popen", "os.system", "os.posix_spawn"}:
        kind = "subprocess"
    elif event == "open":
        _, mode, flags = args
        if (mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024):
            kind = "write"
    elif event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink"}:
        kind = "write"
    if kind:
        ATTEMPTS[kind] += 1
        raise RuntimeError("review forbids " + kind)


sys.addaudithook(audit)

SOURCES = {
    "S01_owner_g1g2": (G / "inputs/owner-mission.txt", [(6, 9), (16, 18), (26, 27), (44, 48)]),
    "S02_owner_r48": (O / E / "r48-continuation/OWNER.received.txt", [(1, 5)]),
    "S03_owner_20260922_excerpt": (O / E / "successor-allocation-01/OWNER.2026-09-22.received.txt", [(1, 6)]),
    "S04_expired_r48_envelope": (O / E / "r48-continuation/parent-allocation/envelope.json", [(6, 19), (63, 90)]),
    "S05_r48_governance": (O / E / "r48-continuation/governance-correction/decision.json", [(66, 71), (106, 126), (129, 135)]),
    "S06_r71_governance_for_06": (D / "handoff-r7-20260928T1233Z/sources" / I / "governance/decision.json", [(108, 122), (129, 144), (174, 206), (209, 240)]),
    "S07_r8_governance_for_07": (D / "successor06-settlement-governance/decision.json", [(102, 120), (121, 172), (219, 237)]),
    "S08_r8_delegation": (D / "successor06-settlement-governance/delegation.json", [(1, 8)]),
    "S09_r8_receiving": (D / "successor06-settlement-governance/receiving.json", []),
    "S10_07_policy": (P / "policy.json", [(2, 42), (43, 68), (100, 104)]),
    "S11_07_publication": (P / "publication.json", [(1, 39)]),
    "S12_07_registration_intent": (P / "registration-intent.json", [(9, 12), (55, 78), (2640, 2641)]),
    "S13_07_decision_001": (P / "requests/001/decision.json", [(1, 2), (17, 55), (99, 99)]),
    "S14_07_decision_002": (P / "requests/002/decision.json", [(1, 2), (17, 55), (99, 99)]),
    "S15_07_governance": (S / I / "successor07-settlement-governance/decision.json", [(134, 168), (201, 220)]),
    "S16_07_delegation": (S / I / "successor07-settlement-governance/delegation.json", [(1, 8)]),
    "S17_07_governance_sources": (S / I / "successor07-settlement-governance/source-snapshot.json", [(29, 52)]),
    "S18_r8_successor07_adapter": (A / "research_development_successor07.py", [(17, 28), (49, 75), (192, 219)]),
    "S19_r8_registration_engine": (A / "research_development_operational_allocation.py", [(87, 107), (312, 350), (389, 399), (425, 430), (452, 466)]),
    "S20_correction_handoff_not_result": (D / "successor-r9/handoff_material_correction_r9.py", [(9, 12), (42, 53)]),
    "S21_07_local_supply_state": (S / "14_ledgers/research_development_supply_state.json", [(1, 16)]),
    "S22_handoff_snapshot": (H / "snapshot.json", []),
    "S23_new_correction": (MC / "correction.json", [(1, 27), (49, 89)]),
    "S24_new_delegation": (MC / "delegation.json", [(1, 8)]),
    "S25_new_source_index": (MC / "source-index.json", []),
    "S26_new_request": (MC / "request.txt", [(1, 7)]),
    "S27_native_execution": (CAP / "execution.json", [(1, 1)]),
    "S28_native_result": (CAP / "result.jsonl", [(1, 1)]),
    "S29_native_summary": (CAP / "summary.json", [(1, 1)]),
    "S30_new_handoff_snapshot": (HM / "snapshot.json", []),
    "S31_native_stdout": (CAP / "stdout.raw", [(2, 3)]),
    "S32_wrapper_stdout": (MC / "wrapper.stdout", [(1, 1)]),
}

raw = {key: path.read_bytes() for key, (path, _) in SOURCES.items()}
hashes = {key: hashlib.sha256(value).hexdigest() for key, value in raw.items()}
data = {key: json.loads(value) for key, value in raw.items() if SOURCES[key][0].suffix in {".json", ".jsonl"}}
checks = []


def check(name, condition):
    checks.append({"name": name, "passed": bool(condition)})
    assert condition, name


policy = data["S10_07_policy"]
publication = data["S11_07_publication"]
native = data["S07_r8_governance_for_07"]
check("07 policy binds exact R8 finite decision", policy["operational_allocation"]["decision"]["sha256"] == hashes["S07_r8_governance_for_07"])
check("07 policy binds exact R8 receiving", policy["operational_allocation"]["receiving"]["sha256"] == hashes["S09_r8_receiving"])
check("07 Owner source matches original R48 bytes", policy["operational_allocation"]["owner_source"]["sha256"] == hashes["S02_owner_r48"])
check("07 mission source matches recorded Owner excerpt", policy["mission_source"]["sha256"] == hashes["S03_owner_20260922_excerpt"])
check("07 predecessor pin matches expired envelope", policy["operational_allocation"]["predecessor_envelope"]["sha256"] == hashes["S04_expired_r48_envelope"])
check("r48 envelope binds historical governance", data["S04_expired_r48_envelope"]["governance_decision"]["sha256"] == hashes["S05_r48_governance"])
check("R8 continues exact R71 decision", native["continues"]["prior_decision"]["sha256"] == hashes["S06_r71_governance_for_06"])
check("07 publication binds policy and registration intent", publication["policy"]["sha256"] == hashes["S10_07_policy"] and publication["intent_sha256"] == hashes["S12_07_registration_intent"])
snapshot = {row["member"]: row for row in data["S22_handoff_snapshot"]["sources"]}
for key, (path, _) in SOURCES.items():
    if path.is_relative_to(S):
        member = str(path.relative_to(H))
        check("handoff snapshot hash and size: " + key, snapshot[member]["sha256"] == hashes[key] and snapshot[member]["bytes"] == len(raw[key]))

expiry = datetime.fromisoformat(data["S04_expired_r48_envelope"]["expires_at"])
decision_time = datetime.fromisoformat(data["S06_r71_governance_for_06"]["at_utc"].replace("Z", "+00:00"))
check("old numeric envelope expired before successor06 decision", expiry < decision_time)
check("R8 numeric decision precedes 07 registration", datetime.fromisoformat(native["at_utc"].replace("Z", "+00:00")) < datetime.fromisoformat(publication["registered_at"]))
decisions = [data[key] for key in ("S13_07_decision_001", "S14_07_decision_002")]
check("both 07 proposals are terminal pre-execution rejections", all(row["status"] == "PROPOSAL_REJECTED" and row["source_reference"]["economic_evidence"] is False for row in decisions))
calls = sum(row["source_reference"]["completion_verification"]["wire_requests"] for row in decisions)
tokens = sum(row["source_reference"]["completion_verification"]["usage"]["total_tokens"] for row in decisions)
check("07 actual two calls and 17828 reported tokens", calls == 2 and tokens == 17828)
check("07 no remaining model call budget", calls == policy["operational_allocation"]["max_model_calls"] == policy["budget"]["max_proposals"])
check("07 stop rules match originating decision", policy["operational_allocation"]["stop_rules"] == native["stop_rules"])
check("W5 is the prior settlement condition, not the later unrelated operator condition", data["S06_r71_governance_for_06"]["registration_and_wake_consumer_conditions"][4]["id"] == "W5" and "settlement consumption" in data["S06_r71_governance_for_06"]["registration_and_wake_consumer_conditions"][4]["condition"])

new_snapshot = {row["member"]: row for row in data["S30_new_handoff_snapshot"]["sources"]}
for key, (path, _) in SOURCES.items():
    if path.is_relative_to(SM):
        member = str(path.relative_to(HM))
        check("new handoff snapshot hash and size: " + key, new_snapshot[member]["sha256"] == hashes[key] and new_snapshot[member]["bytes"] == len(raw[key]))
correction = data["S23_new_correction"]
execution = data["S27_native_execution"]
result = data["S28_native_result"]
check("correction and delegation bind source-index bytes", correction["source_index"]["sha256"] == data["S24_new_delegation"]["source_index_sha256"] == hashes["S25_new_source_index"])
check("correction binds exact previous settlement decision", correction["corrected_decision"]["sha256"] == hashes["S15_07_governance"])
check("native execution ended by timeout with -9", execution["reason"] == "timeout" and execution["native_exit_code"] == -9)
check("matching session native result interrupted 130", result["session_id"] == correction["this_session"]["session_id"] and result["exit_code"] == 130 and result["error"] == "Interrupted")
check("correction timestamp is still a literal placeholder", correction["at_utc"] == "@AT_UTC@")

# Project only event metadata; never execute captured tool requests or outputs.
events = [(i, json.loads(line)) for i, line in enumerate(raw["S31_native_stdout"].decode().splitlines(), 1) if line.strip()]
searches = [(i, row) for i, row in events if row.get("name") == "search_files"]
uses = [(i, row) for i, row in searches if row["type"] == "tool_use"][:3]
results = [(i, row) for i, row in searches if row["type"] == "tool_result"][:3]
search_wall_ms = max(row["timestamp"] for _, row in results) - min(row["timestamp"] for _, row in uses)
check("first three searches returned without tool permission errors", len(results) == 3 and all(row["is_error"] is False for _, row in results))
check("first three searches spanned 107877 ms, with overlap", search_wall_ms == 107877)
check("request omitted the absolute source-index path", ("/opt/quant-fabric/" + str(I / "material-contract-r9/governance-correction/source-index.json")) not in raw["S26_new_request"].decode())
check("all reviewed files unchanged during probe", all(hashlib.sha256(path.read_bytes()).hexdigest() == hashes[key] for key, (path, _) in SOURCES.items()))

rows = []
for key, (path, ranges) in SOURCES.items():
    lines = raw[key].decode("utf-8").splitlines()
    excerpts = [{"start_line": start, "end_line": min(end, len(lines)),
                 "lines": [{"line": i + 1, "text": lines[i]} for i in range(start - 1, min(end, len(lines)))]}
                for start, end in ranges]
    rows.append({"id": key, "local_path": str(path), "sha256": hashes[key], "bytes": len(raw[key]),
                 "line_count": len(lines), "excerpts": excerpts})

report = {
    "mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "scope": "LOCAL_READ_ONLY_RESOURCE_SEMANTICS_NOT_A_DECISION_OR_ALLOCATION",
    "sources": rows, "checks": checks, "checks_passed": len(checks), "forbidden_attempts": ATTEMPTS,
    "settlement": {"actual_model_calls": calls, "reported_total_tokens": tokens,
                   "economic_runs": data["S15_07_governance"]["consumed_settlement_facts_originals_backed"]["economic_runs"],
                   "remaining_07_model_calls": 0, "reserved_worker_seconds_cap_not_actual_usage": 2400},
    "new_hermes_correction": {"status": "LANDED_BYTES_VERIFIED_NOT_SIGNED_OR_ACCEPTED",
                              "sha256": hashes["S23_new_correction"],
                              "native_execution": execution, "native_result": result,
                              "at_utc": correction["at_utc"],
                              "wrapper_exit_124": "USER_REPORTED_NOT_ASSERTED_BY_SELECTED_CAPTURE_FILES",
                              "history_9984": "BUILDER_CORROBORATION_ONLY_NOT_INDEPENDENTLY_REPRODUCED_HERE",
                              "no_global_absence_claim": True},
    "native_search_observation": {"stdout_source": "S31_native_stdout",
                                  "first_three_wall_ms": search_wall_ms,
                                  "individual_durations_sum_ms_not_wall": sum(row["duration_ms"] for _, row in results),
                                  "events": [{"line": i, **{k: row[k] for k in ("type", "name", "input", "duration_ms", "is_error", "timestamp") if k in row}} for i, row in uses + results],
                                  "claim_boundary": "No permission error on these searches; no claim about every unobserved operation."},
    "new_positive_allocation_or_current_live_parent_cap": "NOT_ESTABLISHED_BY_THIS_LOCAL_REVIEW",
    "live_registry_freshness_and_current_resource_headroom": "NOT_CHECKED_NO_PRODUCTION_ACCESS",
    "reviewer_selected_new_quantities": None, "not_acceptance": True, "not_authorization": True,
}
if "--compact" in sys.argv:
    for row in rows:
        row["line_ranges"] = [[part["start_line"], part["end_line"]] for part in row.pop("excerpts")]
print(json.dumps(report, ensure_ascii=False, indent=2))
