"""Inspect exact program metadata and application source without invoking it."""
import hashlib
import json
from pathlib import Path
import re
import signal
import socket
import sqlite3
import subprocess
import time
from datetime import datetime, timezone

signal.alarm(40)
assert socket.gethostname() == "cloud-hub-01"
ROOT = Path("/opt/quant-fabric")
BASE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
out = {"observed_at": datetime.now(timezone.utc).isoformat(), "files": {}}


def raw(path):
    assert not path.is_symlink() and path.stat().st_size <= 8 * 1024 * 1024
    data = path.read_bytes()
    out["files"][str(path)] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    return data


def read(path):
    return json.loads(raw(path))


registry = read(ROOT / "09_configs/research_programs_v1.json")
out["program_registry"] = registry
out["program_contracts"] = []
for binding in registry["programs"]:
    path = ROOT / binding["path"]
    assert path.parent.name.startswith("carry-cashflow-development-20260909-v")
    doc = read(path)
    assert out["files"][str(path)]["sha256"] == binding["sha256"]
    keys = ("program_id", "owner_contract", "budget", "continuation_lineage", "review_consumer", "expires_at", "research_only", "no_real_funds", "no_automatic_promotion", "sample_class", "stop_conditions", "budget_lineage")
    out["program_contracts"].append({"path": str(path), "keys": list(doc), **{k: doc.get(k) for k in keys}})
state = read(ROOT / "14_ledgers/research_program_state.json")
out["current_program_state"] = {"generated_at": state.get("generated_at"), "task_owner": state.get("task_owner"), "programs": []}
for p in state.get("programs", []):
    if not str(p.get("program_id", "")).startswith("carry-cashflow-development-20260909-"):
        continue
    evidence = {}
    for key, value in (p.get("evidence") or {}).items():
        interp = value.get("development_interpretation") or {}
        evidence[key] = {"path": value.get("path"), "sha256": value.get("sha256"), "kernel_commit_seq": value.get("kernel_commit_seq"), "classification": interp.get("classification"), "formal_acceptance": interp.get("formal_acceptance"), "totals": (interp.get("cashflow") or {}).get("totals")}
    out["current_program_state"]["programs"].append({"program_id": p.get("program_id"), "status": p.get("status"), "next_consumer": p.get("next_consumer"), "evidence": evidence})
paths = ("09_configs/research_governance_consumer_v1.json", "09_configs/autonomous_development_v1.json", "14_ledgers/research_governance_state.json", "14_ledgers/autonomous_development_state.json", "10_scripts/research_governance_consumer.py", "10_scripts/hermes_review_once.py", "10_scripts/governance_observer_receiver.py", "09_configs/hermes/scripts/research_governance_tick.sh", "04_reports/research_governance")
out["known_governance_entries"] = {p: {"exists": (ROOT / p).exists(), "symlink": (ROOT / p).is_symlink()} for p in paths}
jobs = read(ROOT / "09_configs/hermes/cron/jobs.json")
jobs = jobs if isinstance(jobs, list) else jobs["jobs"]
out["cron_job_count"] = len(jobs)
out["matching_cron_jobs"] = []
for job in jobs:
    if re.search(r"research|governance|canonical|acceptance|root.ascent|研究|验收", str(job.get("name", "")), re.I):
        out["matching_cron_jobs"].append({k: job.get(k) for k in ("id", "name", "enabled", "paused", "last_run_at", "last_status", "next_run_at")})
db = sqlite3.connect((ROOT / "14_ledgers/v8_canonical_core.sqlite3").as_uri() + "?mode=ro", uri=True, timeout=2)
db.execute("PRAGMA query_only=ON")
db.execute("BEGIN")
deadline = time.monotonic() + 15
db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
out["canonical_max_commit"] = db.execute("SELECT MAX(commit_seq) FROM outbox").fetchone()[0]
out["canonical_program_tasks"] = []
fields = ("task_id", "status", "created_at", "claimed_at", "completed_at", "params.research_program_id", "params.research_trial_id")
cols = ",".join("json_extract(payload_json,'$." + key + "')" for key in fields)
rows = db.execute("SELECT commit_seq,ordinal,payload_sha256," + cols + " FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id') LIKE ? ORDER BY commit_seq,ordinal LIMIT 150", (str(ROOT / "14_ledgers/tasks.jsonl"), "root-ascent-20260909-%")).fetchall()
for r in rows:
    out["canonical_program_tasks"].append({"commit_seq": r[0], "ordinal": r[1], "payload_sha256": r[2], **dict(zip(fields, r[3:]))})
db.close()
runtime = (ROOT / "06_services/hermes/hermes-agent").resolve()
out["hermes_runtime"] = {"path": str(runtime), "commit": subprocess.check_output(["git", "-C", str(runtime), "rev-parse", "HEAD"], text=True, timeout=5).strip()}
out["source_excerpts"] = {}
sources = {runtime / "cli.py": [(2470, 2478), (4367, 4388)], runtime / "tools/approval.py": [(504, 537), (1090, 1102)], ROOT / "10_scripts/research_program_controller.py": [(64, 83), (189, 193)], ROOT / "10_scripts/observer_candidate_bridge.py": [(5573, 5582)], ROOT / "10_scripts/canonical_delivery_registry.py": [(118, 123), (205, 233), (38, 61)]}
for path, ranges in sources.items():
    content = raw(path)
    lines = content.decode().splitlines()
    out["source_excerpts"][str(path)] = [{"start": start, "end": end, "lines": lines[start - 1:end]} for start, end in ranges]
    if path.is_relative_to(runtime):
        tracked = subprocess.check_output(["git", "-C", str(runtime), "show", "HEAD:" + str(path.relative_to(runtime))], timeout=5)
        out["files"][str(path)]["matches_HEAD"] = content == tracked
manifest = read(BASE / "closure_R2_manifest.json")
identity_input = {"manifest_id": manifest["manifest_id"], "manifest_sha256": out["files"][str(BASE / "closure_R2_manifest.json")]["sha256"], "active_root_sha256": manifest["active_root_sha256"]}
out["derived_delivery_identity"] = hashlib.sha256(json.dumps(identity_input, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
out["identity_derivation_input"] = identity_input
out["root_pointer_sha256"] = hashlib.sha256(raw(ROOT / "00_root_seed/current_root_package.json")).hexdigest()
out["recovery_attachment"] = read(BASE / "research/post-freeze-worker-recovery.json")
out["review_started"] = read(BASE / "research/hermes-component-review-904e55b5c15a872e-native-route-r1/started.json")
out["review_receipt"] = read(BASE / "research/hermes-component-review-904e55b5c15a872e-native-route-r1/execution_receipt.json")
print(json.dumps(out, ensure_ascii=False, indent=2))
