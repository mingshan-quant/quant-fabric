"""Bounded current source/state custody via the authorized Hub console."""
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tarfile
import urllib.request

EXPECTED = {"instance-id": "i-j6c5p1lit9c8w4oq4wlr", "region-id": "cn-hongkong", "eipv4": "47.239.19.85"}
assert socket.gethostname() == "cloud-hub-01"
assert {k: urllib.request.urlopen("http://100.100.100.200/latest/meta-data/" + k, timeout=3).read().decode().strip() for k in EXPECTED} == EXPECTED
R = Path("/opt/quant-fabric")
B = R / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926"
B.mkdir(parents=True, exist_ok=True)
STAMP = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = B / ("fresh-p0-" + STAMP)
OUT.mkdir()
report = {"at_utc": STAMP, "identity": EXPECTED, "files": [], "gaps": [], "commands": {}, "production_mutations": False}
total = 0

def save_json(name, value):
    with (OUT / name).open("x") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)

def read_json(relative):
    p = R / relative
    if not p.is_file() or p.stat().st_size > 2000000:
        report["gaps"].append(relative + ": absent or >2MB")
        return {}
    return json.loads(p.read_text())

def capture(relative):
    global total
    p = R / relative
    if not p.is_file() or p.stat().st_size > 1000000:
        report["gaps"].append(relative + ": absent or >1MB")
        return None
    before = p.stat()
    raw = p.read_bytes()
    after = p.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        report["gaps"].append(relative + ": changed during capture")
        return None
    if total + len(raw) > 20000000:
        raise RuntimeError("bounded snapshot exceeds 20MB")
    target = OUT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as f:
        f.write(raw)
    total += len(raw)
    report["files"].append({"path": str(p), "relative": relative, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    return raw

for relative in [
    "00_root_seed/current_root_package.json",
    "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/MISSION.md",
    "14_ledgers/research_development_supply_state.json",
    "14_ledgers/research_program_state.json",
    "09_configs/research_programs_v1.json",
    "04_reports/child05_successor_work/r70_dual_machine_tailfix_verification.md",
    "04_reports/child05_successor_work/r70_daily_calibrations_verification.md",
    "09_configs/hermes/scripts/dual_machine_flow.py",
    "10_scripts/hermes_gateway_cloud_hub_run.sh",
    "06_services/cloud-hub-api/run.sh",
]:
    capture(relative)

queue = ["research_material_projection", "research_development_supply_contract", "research_development_supply", "research_development_material_reopen", "research_development_governance", "research_development_materializer", "research_program_controller", "research_program_review", "observer_candidate_bridge", "deterministic_hypothesis_dsl"]
seen = set()
while queue:
    name = queue.pop(0)
    if name in seen or len(seen) >= 80:
        continue
    seen.add(name)
    raw = capture("10_scripts/" + name + ".py")
    if raw is None:
        continue
    try:
        parsed = ast.parse(raw.decode())
    except (SyntaxError, UnicodeError) as exc:
        report["gaps"].append(name + ": local Python parser cannot inspect imports: " + type(exc).__name__)
        continue
    for node in ast.walk(parsed):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else ([node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
        for module in names:
            module = module.split(".")[0]
            if (R / "10_scripts" / (module + ".py")).is_file() and module not in seen:
                queue.append(module)

state = read_json("14_ledgers/latest_node_state.json")
node = state.get("workers", {}).get("local-01", {})
save_json("worker-visible.json", {k: node.get(k) for k in ["timestamp", "worker_version", "runtime_source_hash", "package_hash", "manifest_identity_hash", "current_task", "startup_owner", "worker_generation", "runtime_instance_id"]})
jobs = read_json("09_configs/hermes/cron/jobs.json")
save_json("job-summary.json", [{k: j.get(k) for k in ["id", "name", "enabled", "state", "schedule", "next_run_at", "last_run_at", "last_status", "script", "no_agent"]} for j in jobs.get("jobs", [])])
for path in [R / "09_configs/hermes/config.yaml", R / "09_configs/hermes/.env"]:
    if path.exists():
        s = path.stat()
        report.setdefault("sensitive_metadata_only", []).append({"path": str(path), "mode": oct(s.st_mode & 511), "uid": s.st_uid, "gid": s.st_gid, "bytes": s.st_size})

commands = {
    "services": ["systemctl", "show", "hermes-gateway-cloud-hub.service", "cloud-hub-api.service", "cloud-hub-api-tls.service", "-p", "Id", "-p", "ExecStart", "-p", "WorkingDirectory", "-p", "MainPID", "-p", "ActiveState", "-p", "NRestarts"],
    "capacity": ["df", "-B1", str(R)],
    "memory": ["free", "-b"],
    "listeners": ["ss", "-lnt"],
    "runtime_links": ["ls", "-l", str(R / "06_services/hermes/hermes-agent/venv/bin/python"), str(R / "06_services/hermes/hermes-agent/venv/bin/python3"), str(R / "06_services/hermes/hermes-agent/venv/bin/python3.11")],
    "core_revision": ["git", "-C", str(R / "06_services/hermes/hermes-agent"), "rev-parse", "HEAD"],
    "core_status": ["git", "-C", str(R / "06_services/hermes/hermes-agent"), "status", "--porcelain", "--untracked-files=no"],
}
for key, cmd in commands.items():
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=12)
        report["commands"][key] = {"returncode": p.returncode, "output": p.stdout[:12000]}
    except Exception as exc:
        report["commands"][key] = {"error": repr(exc)}
report["total_source_bytes"] = total
save_json("manifest.json", report)
archive = OUT.with_suffix(".tar.gz")
with tarfile.open(str(archive), "x:gz") as tar:
    tar.add(str(OUT), arcname=OUT.name)
print(json.dumps({"archive": str(archive), "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(), "files": len(report["files"]), "source_bytes": total, "gaps": report["gaps"]}, ensure_ascii=False))
