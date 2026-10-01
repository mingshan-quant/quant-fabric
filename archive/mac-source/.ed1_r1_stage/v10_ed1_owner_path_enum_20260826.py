#!/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
"""Exact enumeration of every Owner-facing cron delivery path + gate coverage."""
import json
import subprocess
import time
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
OUT = ROOT / "04_reports" / "v10_ed1_owner_path_enumeration_20260826.json"
JOBS = ROOT / "09_configs/hermes/cron/jobs.json"

POLICY = ROOT / "09_configs/hermes/notification_policy.json"
POLICY_DATA = json.loads(POLICY.read_text(encoding="utf-8"))
GATE_SCOPE = list((POLICY_DATA.get("owner_attention_gate") or {}).get("scope") or [])
DIRECT_ALLOWED = set((POLICY_DATA.get("owner_attention_gate") or {}).get("direct_allowed_owner_paths") or [])

data = json.loads(JOBS.read_text(encoding="utf-8"))
jobs = data.get("jobs") if isinstance(data, dict) else data
if isinstance(jobs, dict):
    jobs = list(jobs.values())

rows = []
for j in jobs or []:
    if not isinstance(j, dict):
        continue
    rows.append({
        "name": j.get("name"), "id": j.get("id"), "script": j.get("script"),
        "no_agent": j.get("no_agent"), "enabled": j.get("enabled"),
        "deliver": j.get("deliver"), "schedule": (j.get("schedule") or {}).get("display") if isinstance(j.get("schedule"), dict) else j.get("schedule"),
        "last_run_at": j.get("last_run_at"), "last_status": j.get("last_status"),
        "completed": (j.get("repeat") or {}).get("completed") if isinstance(j.get("repeat"), dict) else None,
    })

owner_facing = [x for x in rows if str(x.get("deliver") or "").lower() not in ("local", "none", "", "null")]
enabled_owner_facing = [x for x in owner_facing if x.get("enabled")]
outside_gate = [x for x in enabled_owner_facing if x.get("name") not in GATE_SCOPE and x.get("name") not in DIRECT_ALLOWED]
disabled_unregistered = [x for x in owner_facing if not x.get("enabled") and x.get("name") not in GATE_SCOPE and x.get("name") not in DIRECT_ALLOWED]


def run(cmd, timeout=40):
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return (p.stdout or "").strip()[:2500]
    except Exception as exc:
        return f"ERR:{exc}"


res = {
    "schema_version": "v10_ed1_owner_path_enumeration_v1",
    "task_id": "V10-ED1-ATTENTION-INDEPENDENT-ACCEPTANCE-20260826",
    "observed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "observed_at_cst": time.strftime("%Y-%m-%dT%H:%M:%S+08:00", time.localtime()),
    "total_jobs": len(rows),
    "declared_gate_scope_from_notification_policy": GATE_SCOPE,
    "declared_direct_allowed_from_notification_policy": sorted(DIRECT_ALLOWED),
    "gate_scope_size": len(GATE_SCOPE),
    "ALL_owner_facing_jobs": owner_facing,
    "owner_facing_count": len(owner_facing),
    "enabled_owner_facing_count": len(enabled_owner_facing),
    "ENABLED_OWNER_FACING_OUTSIDE_GATE": outside_gate,
    "outside_gate_count": len(outside_gate),
    "DISABLED_OWNER_FACING_UNREGISTERED": disabled_unregistered,
    "disabled_unregistered_count": len(disabled_unregistered),
    "gate_coverage_complete": len(outside_gate) == 0,
    "reenable_safe": len(disabled_unregistered) == 0,
    "scripts_actually_invoking_gate": run(
        f"grep -l 'owner_attention_gate' {ROOT}/09_configs/hermes/scripts/*.py "
        f"{ROOT}/09_configs/hermes/scripts/*.sh "
        f"{ROOT}/10_scripts/*.py {ROOT}/06_services/cloud-hub-api/*.py "
        f"{ROOT}/10_scripts/*.sh "
        f"/etc/systemd/system/cloud-hub*.service 2>/dev/null || true"),
    "gate_invocation_lines": run(
        f"grep -rn 'owner_attention_gate' {ROOT}/09_configs/hermes/scripts {ROOT}/10_scripts 2>/dev/null | head -20 || echo NONE"),
    "dual_machine_flow_script_body": run(
        f"cat {ROOT}/09_configs/hermes/scripts/dual_machine_flow.py 2>/dev/null | head -45 || echo NOT_FOUND"),
    "dual_machine_flow_last_output": run(
        f"ls -1t {ROOT}/09_configs/hermes/cron/output/40c9f5ae2eaa/ 2>/dev/null | head -3"),
}
last_dir = ROOT / "09_configs/hermes/cron/output/40c9f5ae2eaa"
if last_dir.exists():
    files = sorted(last_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    if files:
        res["dual_machine_flow_last_delivered_text"] = files[0].read_text(errors="replace")[:1200]
        res["dual_machine_flow_last_file"] = str(files[0])

OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
print("OWNER_PATH_ENUM_WRITTEN " + str(OUT))
print(json.dumps({
    "total_jobs": res["total_jobs"],
    "owner_facing_count": res["owner_facing_count"],
    "gate_scope_size": res["gate_scope_size"],
        "outside_gate_count": res["outside_gate_count"],
        "disabled_unregistered_count": res["disabled_unregistered_count"],
        "gate_coverage_complete": res["gate_coverage_complete"],
        "reenable_safe": res["reenable_safe"],
    "ENABLED_OWNER_FACING_OUTSIDE_GATE": outside_gate,
    "scripts_actually_invoking_gate": res["scripts_actually_invoking_gate"],
}, ensure_ascii=False, indent=2)[:4000])
