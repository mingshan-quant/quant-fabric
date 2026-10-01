"""Verify captured September 30 references only; never collect or rebuild reports."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
sha = lambda raw: hashlib.sha256(raw).hexdigest()
observation = json.loads((HERE / "OBSERVATION.json").read_bytes())
n = observation["natural"]
folder = n["folder"]
files = n["files"]
checks = []

def check(name, condition):
    if not condition:
        raise AssertionError(name)
    checks.append(name)

def document(name):
    return json.loads(files[folder + "/" + name]["text"])

for path, rec in files.items():
    if "text" in rec:
        raw = rec["text"].encode("utf8")
        check("exact capture " + path, len(raw) == rec["bytes"] and sha(raw) == rec["sha256"])
seal, pointer, delivery = (document(name) for name in ("seal.json", "current.json", "delivery.json"))
report = n["report_selected"]
check("same report ID", len({x["report_id"] for x in (seal, pointer, delivery, report)}) == 1)
check("immutable seal", seal["immutable"] is True)
check("exact closed window", seal["window"] == delivery["window"] == report["window"])
check("06:00 BJT", seal["scheduled_at"] == "2026-09-29T22:00:00+00:00")
check("06:05 BJT", delivery["scheduled_at"] == "2026-09-29T22:05:00+00:00")
check("same revision", delivery["revision"] == report["revision"] == 1)
check("same source identity", pointer["source_identity"] == delivery["source_identity"] == report["source_identity"])
for kind in ("json", "md"):
    check("pointer hash " + kind, pointer[kind]["sha256"] == files[folder + "/" + pointer[kind]["path"]]["sha256"])
    check("delivered artifact " + kind, delivery["artifact"][kind + "_sha256"] == pointer[kind]["sha256"])
check("delivered seal", delivery["artifact"]["seal_sha256"] == files[folder + "/seal.json"]["sha256"])
check("delivered message", delivery["message_sha256"] == files[folder + "/delivery_message.md"]["sha256"] == pointer["md"]["sha256"])
check("source times unchanged", all(delivery["artifact"][k] == report[k] for k in ("generated_at", "source_observed_at")))
check("stored provider confirmation", delivery["status"] == "SENT" and delivery["kind"] == "MAIN" and delivery["transport_receipt"]["success"] is True and bool(delivery["transport_receipt"]["message_id"]))
check("recipient verification absent", all(delivery["transport_receipt"][k] is None for k in ("delivered", "verified", "verification_status")))
jobs = n["reserved_jobs"]
check("exact reserved no-agent job", len(jobs) == 1 and jobs[0]["id"] == delivery["job_id"] == "fa3182fe5911" and jobs[0]["enabled"] and jobs[0]["no_agent"] and jobs[0]["last_status"] == "ok")
check("seven dimensions", len(n["dimension_names"]) == 7)
check("partial not whole acceptance", report["status"] == "PARTIAL")
commit = observation["exact_canonical_commit"]
rows = {Path(r["ledger_path"]).name: r for r in commit["rows"]}
check("exact commit pair", len(commit["rows"]) == 2 and set(rows) == {"tasks.jsonl", "results.jsonl"})
task, result = rows["tasks.jsonl"], rows["results.jsonl"]
event = observation["exact_task_refs"]["matches"]["changes"][0]
check("exact task", task["fields"]["$.task_id"] == result["fields"]["$.task_id"] == event["identity"]["task_id"] == commit["task_id"])
check("exact result", result["payload_sha256"] == event["payload_sha256"])
check("exact claim", task["fields"]["$.claim_id"] == result["fields"]["$.producer_attestation.lineage.claim_id"] == event["identity"]["claim_id"])
check("exact completion", task["fields"]["$.status"] == "completed" and result["fields"]["$.status"] == "success")
check("same transaction", task["commit_sha256"] == result["commit_sha256"] and task["committed_at"] == result["committed_at"] == event["committed_at"] and commit["commit_seq"] == event["commit_seq"] == 5254)
supply = observation["exact_report_projection"]["research_supply"]
fresh = observation["exact_task_refs"]["fresh_states"]["14_ledgers/research_development_supply_state.json"]["selected"]
check("post-seal supply separated", fresh["generated_at"] > report["source_observed_at"])
check("same scoped waiting status", supply["status"] == fresh["status"] == "WAIT_SAME_CONTRACT_REPAIR" and supply["policy_id"] == fresh["policy_id"] and supply["policy_sha256"] == fresh["policy_sha256"])
check("no receipt invented", supply["task_id"] is None and supply["decision_reference"] is None and supply["consumer_execution_proven"] is False)
check("no correction observed", n["correction_directories"] == [])
baseline = HERE.parent
manifest_raw = (baseline / "MANIFEST.json").read_bytes()
check("baseline manifest unchanged", sha(manifest_raw) == "a2f2ad6d1d955c8d923b69cf1c9d0957f36354ed07971aebba3f7de3c7b12f8c")
members = json.loads(manifest_raw)["files"]
check("prior 38 files unchanged", len(members) == 38 and all(sha((baseline / m["path"]).read_bytes()) == m["sha256"] and (baseline / m["path"]).stat().st_size == m["bytes"] for m in members))
print(json.dumps({"status": "PASS", "checks": len(checks), "names": checks, "prior_closure_members": len(members), "remote_calls": 0, "renderer_calls": 0}, indent=2))
