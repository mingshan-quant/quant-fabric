"""Bounded read-only capture; raw native messages remain on the Hub."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
HERE = Path(__file__).resolve().parent

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def ref(path):
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": digest(path)}

def command(argv):
    r = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True, timeout=15)
    return {"argv": argv, "exit_code": r.returncode,
            "stdout": r.stdout, "stderr": r.stderr}

def save(name, value):
    with (HERE / name).open("x", encoding="utf-8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
        out.write("\n")

def main():
    now = datetime.now(timezone.utc)
    native = []
    for name in (".", "inspection-02", "attempt-02", "attempt-03"):
        folder = HERE / name
        start = folder / "native-start.json"
        result = folder / "native-result.json"
        outbound = folder / "outbound.jsonl"
        row = {"directory": str(folder), "economic_result": False, "grant": False}
        for p in (start, result, outbound):
            if p.exists():
                row[p.name + "_reference"] = ref(p)
        if start.exists():
            v = json.loads(start.read_text())
            row["start"] = {k: v.get(k) for k in (
                "observed_at_utc", "session_id", "request_sha256", "model",
                "reasoning_config", "tool_count", "max_iterations",
                "max_output_tokens", "run_budget_seconds", "source_identities")}
        if result.exists():
            value = json.loads(result.read_text())
            v = value.get("result", {})
            row["terminal"] = {k: v.get(k) for k in (
                "completed", "failed", "partial", "interrupted", "turn_exit_reason",
                "api_calls", "cost_status", "cost_source", "session_id", "turn_id",
                "served_model", "model", "provider")}
            row["captured_message_count"] = len(v.get("messages", []))
            row["length_fragment_count"] = sum(
                bool(m.get("_length_continuation_fragment"))
                for m in v.get("messages", []))
            row["completed_at_utc"] = value.get("completed_at_utc")
        row["actual_outbound_reservations"] = (
            len(outbound.read_text().splitlines()) if outbound.exists() else 0)
        native.append(row)
    fs = os.statvfs("/")
    policy_path = ROOT / "11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/policy.json"
    sys.path.insert(0, str(ROOT / "10_scripts"))
    from research_development_supply import rounds_at
    policy = json.loads(policy_path.read_text())
    rounds = rounds_at(ROOT, policy)
    research = {"policy": ref(policy_path), "policy_id": policy["policy_id"],
                "expires_at": policy["expires_at"], "budget": policy["budget"],
                "remaining_is_not_qualified_admission": True, "rounds": []}
    for r in rounds:
        d = r.get("decision") or {}
        source = d.get("source_reference") or {}
        research["rounds"].append({
            "status": d.get("status"), "reason": d.get("reason"),
            "resolved_at": d.get("resolved_at"),
            "source": {k: source.get(k) for k in (
                "task_id", "claim_id", "commit_seq", "path", "sha256")},
            "economic_evidence": source.get("economic_evidence")})
    node_path = ROOT / "14_ledgers/latest_node_state.json"
    node = {"path": str(node_path), "online_not_inferred_from_old_heartbeat": True}
    if node_path.exists():
        v = json.loads(node_path.read_text())
        node["reference"] = ref(node_path)
        node["top_level_keys"] = list(v)[:16] if isinstance(v, dict) else []
        if isinstance(v, dict):
            n = v.get("local-01")
            if not n and isinstance(v.get("nodes"), dict):
                n = v["nodes"].get("local-01")
            if n:
                node["local-01"] = {k: n.get(k) for k in (
                    "node_id", "last_seen", "timestamp", "last_heartbeat",
                    "worker_version", "worker_source_hash", "status",
                    "current_task", "generation", "runtime_generation")}
    units = [
        "qf-onsite-governance-probe-20261005-r1.service",
        "qf-onsite-governance-inspection-20261005-r1.service",
        "qf-onsite-governance-inspection2-20261005-r1.service",
        "qf-onsite-governance-probe-20261005-r2.service",
        "qf-onsite-governance-probe-20261005-r3.service"]
    journals = [command(["journalctl", "-u", u, "-n", "18",
                         "--no-pager", "-o", "json"]) for u in units]
    services = command(["systemctl", "show"] + units + [
        "hermes-gateway-cloud-hub.service", "cloud-hub-api.service",
        "quant-fabric-self-operating-daemon.service",
        "-p", "Id", "-p", "ActiveState", "-p", "MainPID",
        "-p", "Result", "-p", "ExecMainStatus"])
    value = {
        "cutoff_utc": now.isoformat(),
        "cutoff_bjt": now.astimezone(timezone(timedelta(hours=8))).isoformat(),
        "native": native, "research": research, "worker_snapshot": node,
        "systemd": services,
        "filesystem": {"mount": "/", "total_bytes": fs.f_blocks*fs.f_frsize,
                       "used_bytes": (fs.f_blocks-fs.f_bfree)*fs.f_frsize,
                       "available_bytes": fs.f_bavail*fs.f_frsize,
                       "reserved_free_bytes": (fs.f_bfree-fs.f_bavail)*fs.f_frsize,
                       "total_inodes": fs.f_files, "free_inodes": fs.f_ffree},
        "no_acceptance_signed": True, "no_machine_grant_created": True,
        "no_economic_dispatch": True}
    save("runtime-evidence.json", value)
    save("transient-unit-journals.json", journals)
    print(json.dumps({"saved": ["runtime-evidence.json", "transient-unit-journals.json"],
                      "native_requests": sum(n["actual_outbound_reservations"] for n in native),
                      "actual_signed_decisions": 0}, ensure_ascii=False))

if __name__ == "__main__":
    main()

