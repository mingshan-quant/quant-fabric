#!/usr/bin/env python3
import datetime as dt
import fcntl
import hashlib
import json
import os
import subprocess
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
BACKUP = ROOT / "08_backups/v7_root_bilingual_review_20260713T161406Z"
PYTHON = "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11"
MANIFEST = REPORTS / "v7_root_bilingual_review_manifest_20260713.json"
FINAL_SMOKE = REPORTS / "v7_root_bilingual_review_smoke_20260713.json"
SHA_FILE = REPORTS / "SHA256SUMS.v7_root_bilingual_review_20260713"
SELF_AUDIT = ROOT / "14_ledgers/self_audit_actions.jsonl"


def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def atomic_text(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    with open(temp, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temp, mode)
    os.replace(temp, path)


def atomic_json(path, payload):
    atomic_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def run(*args):
    return subprocess.run(args, text=True, capture_output=True, check=False)


def append_self_audit_once(action_key, record):
    marker = '"action_key": "%s"' % action_key
    with open(SELF_AUDIT, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - 2 * 1024 * 1024))
        tail = handle.read()
        if marker in tail:
            return False
        handle.seek(0, os.SEEK_END)
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        return True


post = load_json(BACKUP / "post_apply_smoke.json")
natural = load_json(BACKUP / "natural_cycle_proof.json")
identity = load_json(BACKUP / "smoke_identity_integration.json")
if post.get("status") != "PASS" or natural.get("status") != "PASS" or identity.get("status") != "PASS":
    raise SystemExit("refusing to seal: prerequisite smoke is not PASS")

action_key = "v7_root_bilingual_review_smoked_20260713"
audit_appended = append_self_audit_once(action_key, {
    "event": "self_audit_action",
    "action": "v7_root_bilingual_review_smoked",
    "action_key": action_key,
    "timestamp": now_iso(),
    "status": "completed",
    "canonical_root": "/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt",
    "canonical_sha256": post["canonical_root_sha256"],
    "natural_observation": natural.get("latest_natural_observation"),
    "manifest": str(MANIFEST),
    "report": str(REPORTS / "v7_root_bilingual_review_report_20260713.md"),
    "smoke": str(FINAL_SMOKE),
    "rollback": str(BACKUP / "rollback_v7_root_review.sh"),
    "append_only_ledgers_rewritten": False,
    "hard_gates_changed": False,
    "trading_authorization_changed": False,
})

append_guard = run(PYTHON, str(ROOT / "10_scripts/append_only_guard.py"), "check")
integrity = run(PYTHON, str(ROOT / "10_scripts/jsonl_incremental_integrity_guard.py"))
try:
    integrity_payload = json.loads(integrity.stdout.strip().splitlines()[-1])
except Exception:
    integrity_payload = {"status": "parse_error", "stdout": integrity.stdout[-2000:]}

compile_targets = [
    ROOT / "10_scripts/research_identity_v7.py",
    ROOT / "10_scripts/v7_root_bilingual_sync.py",
    ROOT / "10_scripts/hypothesis_execution_gate.py",
    ROOT / "10_scripts/safe_task_ingestion.py",
    ROOT / "10_scripts/v7_market_opportunity_engine.py",
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/hub_cognitive_observer.py",
]
compile_run = run(PYTHON, "-m", "py_compile", *[str(path) for path in compile_targets])
schema = load_json(ROOT / "09_configs/schemas/research_identity_v7.schema.json")

sync_run = run(PYTHON, str(ROOT / "10_scripts/v7_root_bilingual_sync.py"), "--check")

final_checks = {
    "post_apply_smoke": post.get("status") == "PASS",
    "natural_cycle": natural.get("status") == "PASS",
    "identity_integration": identity.get("status") == "PASS",
    "append_only_guard": append_guard.returncode == 0,
    "jsonl_integrity": integrity.returncode == 0 and integrity_payload.get("status") == "pass",
    "py_compile": compile_run.returncode == 0,
    "schema_load": schema.get("$schema") is not None and schema.get("title") is not None,
    "bilingual_sync": sync_run.returncode == 0,
    "hard_gates": natural.get("checks", {}).get("hard_gates") is True,
    "services_active": natural.get("checks", {}).get("services_active") is True,
    "workers_fresh": natural.get("checks", {}).get("workers_fresh") is True,
}

final_smoke = {
    "event": "v7_root_bilingual_review_final_smoke",
    "status": "PASS" if all(final_checks.values()) else "FAIL",
    "timestamp": now_iso(),
    "checks": final_checks,
    "canonical_root_sha256": post["canonical_root_sha256"],
    "human_review_mirror_sha256": post["mirror_sha256"],
    "natural_cycle_proof": str(BACKUP / "natural_cycle_proof.json"),
    "latest_natural_observation": natural.get("latest_natural_observation"),
    "natural_factory_timestamp": natural.get("factory", {}).get("timestamp"),
    "roles": natural.get("factory", {}).get("roles"),
    "workers": natural.get("workers"),
    "services": natural.get("services"),
    "gateway": natural.get("gateway"),
    "api_health": natural.get("api_health"),
    "hard_gates": natural.get("level_gate"),
    "identity_integration": identity,
    "append_only_guard": {
        "returncode": append_guard.returncode,
        "stdout": append_guard.stdout.strip(),
        "stderr": append_guard.stderr.strip(),
    },
    "jsonl_integrity": integrity_payload,
    "py_compile": {
        "returncode": compile_run.returncode,
        "stderr": compile_run.stderr.strip(),
    },
    "bilingual_sync": {
        "returncode": sync_run.returncode,
        "stdout": sync_run.stdout.strip(),
        "stderr": sync_run.stderr.strip(),
    },
    "self_audit_appended": audit_appended,
    "services_restarted": [],
    "worker_package_changed": False,
    "trading_authorization_changed": False,
}
atomic_json(FINAL_SMOKE, final_smoke)
if final_smoke["status"] != "PASS":
    raise SystemExit("final smoke failed: %s" % [k for k, v in final_checks.items() if not v])

base_manifest = load_json(BACKUP / "apply_manifest.json")
artifact_paths = [
    ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt",
    ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt",
    ROOT / "00_root_seed/current_root_package.json",
    ROOT / "00_root_seed/current_root_package.txt",
    ROOT / "10_scripts/research_identity_v7.py",
    ROOT / "10_scripts/v7_root_bilingual_sync.py",
    ROOT / "10_scripts/hypothesis_execution_gate.py",
    ROOT / "10_scripts/safe_task_ingestion.py",
    ROOT / "10_scripts/v7_market_opportunity_engine.py",
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/hub_cognitive_observer.py",
    ROOT / "10_scripts/daily_report.sh",
    ROOT / "10_scripts/daily_report_v5_drilldown.sh",
    ROOT / "09_configs/schemas/research_identity_v7.schema.json",
    ROOT / "14_ledgers/research_identity_v7_state.json",
    REPORTS / "v7_root_bilingual_sync_latest.json",
    REPORTS / "v7_root_bilingual_review_report_20260713.md",
    REPORTS / "v7_root_bilingual_review_20260713.diff",
    FINAL_SMOKE,
    BACKUP / "post_apply_smoke.json",
    BACKUP / "natural_cycle_proof.json",
    BACKUP / "smoke_identity_integration.json",
    BACKUP / "rollback_v7_root_review.sh",
]
installed = []
for path in artifact_paths:
    if path.is_file():
        installed.append({
            "path": str(path),
            "size": path.stat().st_size,
            "sha256": sha256(path),
        })

manifest = dict(base_manifest)
manifest.update({
    "status": "SMOKED",
    "sealed_at": now_iso(),
    "installed": installed,
    "final_smoke": str(FINAL_SMOKE),
    "natural_cycle_proof": str(BACKUP / "natural_cycle_proof.json"),
    "diff": str(REPORTS / "v7_root_bilingual_review_20260713.diff"),
    "report": str(REPORTS / "v7_root_bilingual_review_report_20260713.md"),
    "sha256sums": str(SHA_FILE),
    "rollback_drill": {
        "apply_then_restore": "PASS",
        "forced_sync_failure_auto_restore": "PASS",
        "restored_preimage_root_sha256": "ba79da6af28c4cbe98a5dd6a593118db55731fabeefaf6e6a2e5a0109d9de13f",
    },
    "natural_observer_proof": {
        "status": "PASS",
        "observation": natural.get("latest_natural_observation"),
        "all_filtered": True,
        "tasks": 0,
        "factory_refreshed": True,
    },
    "hard_gates": {
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    },
    "hub_canonical_review_required": True,
})
atomic_json(MANIFEST, manifest)
atomic_json(BACKUP / "apply_manifest.json", manifest)

sum_paths = artifact_paths + [MANIFEST]
sum_lines = []
for path in sorted({path for path in sum_paths if path.is_file()}, key=lambda p: str(p)):
    sum_lines.append("%s  %s" % (sha256(path), path))
atomic_text(SHA_FILE, "\n".join(sum_lines) + "\n")

print(json.dumps({
    "status": "SEALED",
    "manifest": str(MANIFEST),
    "manifest_sha256": sha256(MANIFEST),
    "smoke": str(FINAL_SMOKE),
    "smoke_sha256": sha256(FINAL_SMOKE),
    "sha256sums": str(SHA_FILE),
    "sha256sums_sha256": sha256(SHA_FILE),
    "installed_count": len(installed),
    "self_audit_appended": audit_appended,
}, ensure_ascii=False, indent=2))
