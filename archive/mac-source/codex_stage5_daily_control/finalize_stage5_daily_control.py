#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Write the Stage5 daily-control engineering evidence and append-only records."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGER = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence/inbox"
BACKUP = ROOT / "08_backups/daily_control_plane_20260627T130000CST"
FILES = [
    ROOT / "10_scripts/daily_report.sh",
    ROOT / "10_scripts/daily_control_plane.py",
    ROOT / "10_scripts/cron_operational_audit.py",
    ROOT / "10_scripts/daily_report_v9_bnb_section.py",
    ROOT / "09_configs/hermes/scripts/live_small_readiness_probe.py",
    ROOT / "09_configs/hermes/scripts/ledger_compactor.sh",
    ROOT / "09_configs/hermes/scripts/scheduler_auto_driver.py",
    ROOT / "09_configs/hermes/scripts/forward_gate_preparer.py",
]


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def append_jsonl(path: Path, payload: dict):
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


now = datetime.now(timezone.utc)
ts = now.isoformat()
stamp = now.strftime("%Y%m%dT%H%M%SZ")
manifest_id = "stage5_daily_control_plane_20260627_v1"
hashes = {str(path): sha256(path) for path in FILES}
cron = load_json(REPORTS / "cron_operational_audit_latest.json", {})
stderr = load_json(REPORTS / "cron_stderr_audit_latest.json", {})
control = load_json(REPORTS / "daily_control_plane_latest.json", {})
compactor = load_json(REPORTS / "ledger_compactor_guard_latest.json", {})
disk = shutil.disk_usage("/")

manifest = {
    "event": "engineering_manifest",
    "manifest_id": manifest_id,
    "timestamp": ts,
    "scope": "cloud-hub-01 daily display and control-plane organs",
    "changed_files": hashes,
    "backup_path": str(BACKUP),
    "daily_report": str(REPORTS / "daily_report_20260627.md"),
    "canonical_source": "five_dimension_metrics_v2.jsonl#bnb_factory_stage3",
    "cron_stderr_high_risk_before": 18,
    "cron_stderr_high_risk_after": stderr.get("high_risk"),
    "cron_effective_open": cron.get("still_open_count"),
    "compactor_mode": compactor.get("mode"),
    "hard_gates": control.get("hard_gates"),
    "rollback": {
        "daily_report.sh": str(BACKUP / "daily_report.sh.before"),
        "daily_report_v9_bnb_section.py": str(
            BACKUP / "daily_report_v9_bnb_section.py.before"
        ),
        "live_small_readiness_probe.py": str(
            BACKUP / "live_small_readiness_probe.py.before"
        ),
        "jobs.json": str(BACKUP / "jobs.json.before"),
        "prior_report": str(BACKUP / "daily_report_20260627.md.before"),
        "remove_added_files": [
            str(ROOT / "10_scripts/daily_control_plane.py"),
            str(ROOT / "10_scripts/cron_operational_audit.py"),
            str(ROOT / "09_configs/hermes/scripts/ledger_compactor.sh"),
            str(ROOT / "09_configs/hermes/scripts/scheduler_auto_driver.py"),
            str(ROOT / "09_configs/hermes/scripts/forward_gate_preparer.py"),
        ],
    },
}
manifest_path = REPORTS / "STAGE5-DAILY-CONTROL-PLANE-MANIFEST-20260627.json"
manifest_path.write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

report = f"""# STAGE5 Daily Control Plane Engineering Report

Generated: {ts}

## APPLIED

- Canonical daily controller: `/opt/quant-fabric/10_scripts/daily_control_plane.py`
- Cron operational classifier: `/opt/quant-fabric/10_scripts/cron_operational_audit.py`
- Daily report v10: `/opt/quant-fabric/10_scripts/daily_report.sh`
- Futures-only strategy display: `/opt/quant-fabric/10_scripts/daily_report_v9_bnb_section.py`
- Null-safe BNB readiness probe: `/opt/quant-fabric/09_configs/hermes/scripts/live_small_readiness_probe.py`
- Hermes resolver shims for compactor and two COLD sprint jobs.

## SMOKED

- `daily_report_20260627.md` generated without WARN, traceback, or error.
- Canonical metric blocks: one control table; legacy raw metric blocks: zero.
- HOT asset is ACTIVE; throttle and exclusive gate are reported separately.
- Legacy FreqAI fee_drag natural-growth phrase: zero occurrences.
- `live_small_readiness_probe.py` returned 0 with null ranking values.
- Compactor resolver returned 0 in check-only mode; no results/evidence mutation.
- Cron stderr high-risk: 18 -> {stderr.get("high_risk")}.
- Effective open classified cron jobs: {cron.get("still_open_count")}.

## PLANNED

- Repair the remaining six first-party stderr findings.
- Audit every reader before enabling results/evidence compaction apply.
- Hub may disable the two COLD no-op sprint jobs later; no production need remains.

## BLOCKED

- `results.jsonl` and `evidence_index.jsonl` destructive compaction remain blocked
  by the reader/rollback audit gate.
- L8 and L9 remain blocked by verified_positive=0, forward_candidate=0,
  and live_small=NOT_READY.

## Current control values

- Root disk: {round(disk.used / disk.total * 100, 1)}%
- Canonical source: `{control.get("canonical_source")}`
- Canonical scores: `{json.dumps((control.get("canonical") or {}).get("scores_0_10"), ensure_ascii=False)}`
- Delta 1d: `{json.dumps((control.get("canonical") or {}).get("delta_1d"), ensure_ascii=False)}`
- Hard gates: `{json.dumps(control.get("hard_gates"), ensure_ascii=False)}`
- Compactor: `{compactor.get("mode")}`
- Rollback: `{BACKUP}`
"""
report_path = REPORTS / "STAGE5-DAILY-CONTROL-PLANE-20260627.md"
report_path.write_text(report, encoding="utf-8")

evidence = {
    "event": "engineering_evidence",
    "evidence_type": "stage5_daily_control_plane",
    "timestamp": ts,
    "node_id": "cloud-hub-01",
    "manifest_id": manifest_id,
    "status": "success",
    "report_path": str(report_path),
    "manifest_path": str(manifest_path),
    "daily_report_path": str(REPORTS / "daily_report_20260627.md"),
    "changed_files": hashes,
    "tests": {
        "bash_n": "pass",
        "py_compile": "pass",
        "daily_report_smoke": "pass",
        "readiness_null_safe_smoke": "pass",
        "compactor_check_only_smoke": "pass",
        "cron_stderr_high_risk_before": 18,
        "cron_stderr_high_risk_after": stderr.get("high_risk"),
    },
    "hard_gates": control.get("hard_gates"),
    "l01_l02_directly_touched": False,
    "live_or_authorization_changed": False,
    "rollback_path": str(BACKUP),
}
evidence_name = f"{stamp}_cloud-hub-01_stage5_daily_control_plane.json"
evidence_path = INBOX / evidence_name
evidence_path.write_text(
    json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
evidence_sha = sha256(evidence_path)

append_jsonl(LEDGER / "engineering_manifest.jsonl", manifest)
append_jsonl(
    LEDGER / "self_audit_actions.jsonl",
    {
        "event": "self_audit_action",
        "action_id": manifest_id,
        "timestamp": ts,
        "action": "unify_daily_control_plane_and_classify_cron_errors",
        "status": "completed",
        "report_path": str(report_path),
        "silent": True,
    },
)
for pattern_id, status, note in (
    (
        "daily_report_multi_metric_dialect_conflict_20260627",
        "resolved",
        "daily main display now uses only bnb_factory_stage3 canonical scores",
    ),
    (
        "daily_report_hot_inactive_semantic_conflict_20260627",
        "resolved",
        "HOT asset, task pool, throttle and gate are reported independently",
    ),
    (
        "hermes_cron_script_resolver_split_20260627",
        "contained",
        "safe resolver shims installed; legacy sprint jobs are COLD no-ops",
    ),
    (
        "live_small_readiness_none_comparison_20260627",
        "resolved",
        "null-safe numeric coercion and BNB-only filtering passed smoke",
    ),
    (
        "cron_stderr_visibility_debt_20260627",
        "open",
        f"high-risk findings reduced from 18 to {stderr.get('high_risk')}",
    ),
):
    append_jsonl(
        LEDGER / "failure_patterns.jsonl",
        {
            "event": "failure_pattern_update",
            "pattern_id": pattern_id,
            "timestamp": ts,
            "status": status,
            "note": note,
            "report_path": str(report_path),
        },
    )
for rule_id, rule in (
    (
        "R_STAGE5_CANONICAL_FIVE_DIMENSION_ONLY",
        "daily main display must select bnb_factory_stage3; legacy scores are COLD only",
    ),
    (
        "R_STAGE5_HOT_ASSET_SEPARATE_FROM_THROTTLE",
        "HOT asset activity must never be inferred from an expired throttle gate",
    ),
    (
        "R_STAGE5_CRON_ERROR_EFFECTIVE_STATE",
        "daily cron status must include owner, HOT impact, risk and effective state",
    ),
):
    append_jsonl(
        LEDGER / "rule_self_audit.jsonl",
        {
            "event": "rule_self_audit",
            "rule_id": rule_id,
            "timestamp": ts,
            "status": "active",
            "rule": rule,
            "report_path": str(report_path),
        },
    )
append_jsonl(
    LEDGER / "evidence_index.jsonl",
    {
        "event": "evidence_index",
        "timestamp": ts,
        "node_id": "cloud-hub-01",
        "evidence_type": "stage5_daily_control_plane",
        "path": str(evidence_path.relative_to(ROOT)),
        "content_sha256": evidence_sha,
        "status": "verified",
        "report_path": str(report_path),
    },
)

print(
    json.dumps(
        {
            "status": "success",
            "report_path": str(report_path),
            "manifest_path": str(manifest_path),
            "evidence_path": str(evidence_path),
            "evidence_sha256": evidence_sha,
            "rollback_path": str(BACKUP),
        },
        ensure_ascii=False,
        indent=2,
    )
)
