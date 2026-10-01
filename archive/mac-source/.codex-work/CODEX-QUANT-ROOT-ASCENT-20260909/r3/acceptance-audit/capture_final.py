"""Final exact-entry readback after Main reported the R3 receipt deployment."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
SOURCE = r'''
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import signal
import socket
signal.alarm(20)
assert socket.gethostname() == "cloud-hub-01"
R = Path("/opt/quant-fabric")
B = R / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
identity = "a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd"
out = {"observed_at": datetime.now(timezone.utc).isoformat(), "files": {}}
def raw(path):
    assert not path.is_symlink() and path.stat().st_size < 16 * 1024 * 1024
    data = path.read_bytes()
    out["files"][str(path)] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    return data
receipt = json.loads(raw(B / "knowledge/r3-received/receipt.json"))
out["r3_receipt"] = {k: receipt.get(k) for k in ("task_id", "continuation", "received_at", "receiver", "authorization", "status", "new_mission", "new_root", "independent_acceptance", "frozen_R2_sha256", "supersede_scope")}
out["r3_text_sha256"] = hashlib.sha256(raw(B / "knowledge/r3-received/OWNER_CONTINUATION_R3.txt")).hexdigest()
state = json.loads(raw(R / "14_ledgers/canonical_delivery_registry_state.json"))
out["registry_generated_at"] = state.get("generated_at")
out["delivery"] = [{k: row.get(k) for k in ("delivery_identity", "manifest_sha256", "status", "canonical_accepted", "acceptance_evidence_path", "acceptance_evidence_sha256", "canonical_decision", "recorded_at", "event_id")} for row in state.get("deliveries", []) if row.get("delivery_identity") == identity]
out["exact_registry_events"] = []
for number, line in enumerate(raw(R / "14_ledgers/canonical_delivery_registry.jsonl").splitlines(), 1):
    if identity.encode() in line:
        row = json.loads(line)
        if row.get("delivery_identity") == identity:
            out["exact_registry_events"].append({"line": number, **{k: row.get(k) for k in ("event_id", "event_type", "recorded_at", "canonical_accepted", "source")}})
program_state = json.loads(raw(R / "14_ledgers/research_program_state.json"))
out["program_state"] = {"generated_at": program_state.get("generated_at"), "programs": [{k: p.get(k) for k in ("program_id", "status", "next_consumer")} for p in program_state.get("programs", []) if str(p.get("program_id", "")).startswith("carry-cashflow-development-20260909-")]}
out["program_registry"] = json.loads(raw(R / "09_configs/research_programs_v1.json"))
known = ("09_configs/research_governance_consumer_v1.json", "09_configs/autonomous_development_v1.json", "14_ledgers/research_governance_state.json", "10_scripts/research_governance_consumer.py", "10_scripts/hermes_review_once.py", "10_scripts/governance_observer_receiver.py", "09_configs/hermes/scripts/research_governance_tick.sh")
out["known_consumer_entries"] = {p: (R / p).exists() for p in known}
out["root_pointer_sha256"] = hashlib.sha256(raw(R / "00_root_seed/current_root_package.json")).hexdigest()
out["r2_manifest_sha256"] = hashlib.sha256(raw(B / "closure_R2_manifest.json")).hexdigest()
print(json.dumps(out, ensure_ascii=False, indent=2))
'''
compile(SOURCE, "read_final_remote", "exec")
result = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10", "-o", "LogLevel=ERROR", "-i", str(Path.home() / ".ssh/aliyun_cloud_hub_01"), "root@47.239.19.85", "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -"], input=SOURCE.encode(), capture_output=True, timeout=30)
assert result.returncode == 0, result.stderr.decode(errors="replace")[-1500:]
evidence = json.loads(result.stdout)
assert evidence["r2_manifest_sha256"] == "96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469"
assert evidence["r3_text_sha256"] == "04b04bdfca5de94bb5698f56fe548dacef06e9eff1f8aed3aafc89bcc8811243"
with (HERE / "FINAL_CHECK.json").open("xb") as handle:
    handle.write(result.stdout)
print(json.dumps({"sha256": hashlib.sha256(result.stdout).hexdigest(), "evidence": evidence}, ensure_ascii=False, indent=2))
