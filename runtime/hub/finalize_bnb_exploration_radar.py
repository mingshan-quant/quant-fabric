#!/usr/bin/env python3
"""Create auditable V25 radar closure artifacts from current Hub facts."""
# LEDGER_READER_MODE: legacy_cold_disabled

import hashlib
import json
import shutil
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence" / "inbox"
BACKUP = ROOT / "08_backups" / "bnb_exploration_radar_20260629"
TASK_ID = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260628-224719"
VERSION = "V1.1.23.25"
PACKAGE_HASH = (
    "d890b590abcd8007ff0f3742f07222e5e70f1026ac2ad4763aa40d8a03db13e8"
)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def recent_jsonl(path, limit_bytes=8 * 1024 * 1024):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("rb") as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - limit_bytes))
        data = fh.read()
    if size > limit_bytes:
        data = data.split(b"\n", 1)[-1]
    rows = []
    for raw in data.splitlines():
        try:
            rows.append(json.loads(raw.decode("utf-8")))
        except Exception:
            continue
    return rows


def append_once(path, event_id, record):
    path = Path(path)
    for row in recent_jsonl(path):
        if row.get("event_id") == event_id:
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {**record, "event_id": event_id},
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )
    return True


def service(name):
    result = subprocess.run(
        ["systemctl", "is-active", name],
        capture_output=True,
        text=True,
        check=False,
    )
    return (result.stdout or result.stderr).strip()


def api_health():
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:18080/health", timeout=5
        ) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return {"status": "error", "error": repr(exc)}


def find_task_record(path):
    rows = [
        row
        for row in recent_jsonl(path)
        if row.get("task_id") == TASK_ID
    ]
    return rows[-1] if rows else {}


def main():
    timestamp = now_iso()
    manifest = read_json(
        ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"
    )
    node_state = read_json(LEDGERS / "latest_node_state.json")
    workers = node_state.get("workers", {})
    task = find_task_record(LEDGERS / "tasks.jsonl")
    result = find_task_record(LEDGERS / "results.jsonl")
    evidence = find_task_record(LEDGERS / "evidence_index.jsonl")
    eq_rows = [
        row
        for row in recent_jsonl(LEDGERS / "execution_quality_ledger.jsonl")
        if row.get("source_task_id") == TASK_ID
    ]
    structured_rows = [
        row
        for row in recent_jsonl(LEDGERS / "structured_backtest_results.jsonl")
        if row.get("source_task_id") == TASK_ID
    ]
    eq = eq_rows[-1] if eq_rows else {}
    structured = structured_rows[-1] if structured_rows else {}
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    daily = read_json(REPORTS / "daily_control_plane_latest.json")
    jobs = read_json(
        ROOT / "09_configs/hermes/cron/jobs.json", {"jobs": []}
    ).get("jobs", [])
    llm_observer = next(
        (job for job in jobs if job.get("id") == "bef7bacec462"), {}
    )
    deterministic_cron = subprocess.run(
        ["crontab", "-l"], capture_output=True, text=True, check=False
    ).stdout
    workers_ok = all(
        str(workers.get(node, {}).get("worker_version", "")).endswith(
            "1.1.23.25"
        )
        and workers.get(node, {}).get("package_hash") == PACKAGE_HASH
        and "radar_sample_expansion_v1123_25"
        in (workers.get(node, {}).get("capabilities") or [])
        for node in ("local-01", "local-02")
    )
    hard_gates = {
        "verified_positive": factory.get("verified_positive", 0),
        "forward_candidate": factory.get("forward_candidate", 0),
        "live_small_readiness": factory.get(
            "live_small_readiness", "NOT_READY"
        ),
    }
    files = [
        ROOT / "10_scripts/observer_candidate_bridge.py",
        ROOT / "10_scripts/evidence_index_parameter_matrix_absorber.py",
        ROOT / "10_scripts/bnb_factory_state_v2.py",
        ROOT / "10_scripts/daily_control_plane.py",
        ROOT / "10_scripts/worker_capability_reconciler.py",
        ROOT / "10_scripts/ranking_post_gate_guard.py",
        ROOT / "09_configs/hermes/scripts/manifest_version_check.py",
        ROOT / "09_configs/schemas/bnb_exploration_radar_task_v1.schema.json",
        ROOT / "11_packages/local-worker-client_windows_v1.zip",
        ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
    ]
    file_hashes = {
        str(path): sha(path) for path in files if path.exists()
    }
    smoke = {
        "event": "bnb_exploration_radar_v25_smoke",
        "timestamp": timestamp,
        "api": api_health(),
        "services": {
            name: service(name)
            for name in (
                "cloud-hub-api",
                "quant-fabric-self-operating-daemon",
                "hermes-gateway-cloud-hub",
            )
        },
        "workers_v25": workers_ok,
        "workers": {
            node: {
                key: workers.get(node, {}).get(key)
                for key in (
                    "worker_version",
                    "package_hash",
                    "last_seen",
                    "current_task",
                )
            }
            for node in ("local-01", "local-02")
        },
        "task": {
            "task_id": TASK_ID,
            "status": task.get("status"),
            "result_status": task.get("result_status"),
            "research_only": (task.get("params") or {}).get(
                "research_only"
            ),
            "live_forbidden": (task.get("params") or {}).get(
                "live_forbidden"
            ),
            "deploy_forbidden": (task.get("params") or {}).get(
                "deploy_forbidden"
            ),
            "dry_run_forbidden": (task.get("params") or {}).get(
                "dry_run_forbidden"
            ),
        },
        "result_present": bool(result),
        "evidence": {
            "present": bool(evidence),
            "stored_as": evidence.get("stored_as"),
            "content_sha256": evidence.get("content_sha256"),
        },
        "absorption": {
            "eq_present": bool(eq),
            "structured_present": bool(structured),
            "verdict": eq.get("verdict"),
            "promotion_decision": structured.get("promotion_decision"),
            "total_trades": eq.get("total_trades"),
            "net_pnl": eq.get("net_pnl"),
            "profit_factor": eq.get("profit_factor"),
            "cost_adjusted_net": eq.get("radar_cost_adjusted_net"),
            "candidate_gate": eq.get("candidate_gate"),
        },
        "hard_gates": hard_gates,
        "observer": {
            "llm_cron_enabled": llm_observer.get("enabled"),
            "llm_cron_state": llm_observer.get("state"),
            "deterministic_cron_present": (
                "hub_cognitive_observer.py" in deterministic_cron
            ),
        },
        "package": {
            "version": manifest.get("worker_version"),
            "package_hash": manifest.get("package_hash"),
            "source_hash": manifest.get("source_hash"),
        },
        "ok": bool(
            api_health().get("status") == "ok"
            and workers_ok
            and task.get("status") == "completed"
            and bool(result)
            and bool(evidence)
            and eq.get("verdict") == "RADAR_SAMPLE_EXPANSION_REJECT"
            and structured.get("promotion_decision") == "cold_archive"
            and hard_gates
            == {
                "verified_positive": 0,
                "forward_candidate": 0,
                "live_small_readiness": "NOT_READY",
            }
        ),
    }
    smoke_path = REPORTS / "V5_BNB_EXPLORATION_RADAR_SMOKE_20260629.json"
    smoke_path.write_text(
        json.dumps(smoke, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )

    engineering_manifest = {
        "event": "engineering_manifest",
        "event_id": "bnb_exploration_radar_v25_20260629",
        "timestamp": timestamp,
        "scope": "cloud-hub engineering and Hub-mediated worker self-update",
        "worker_version": VERSION,
        "package_hash": PACKAGE_HASH,
        "changed_file_hashes": file_hashes,
        "task_id": TASK_ID,
        "evidence_ref": evidence.get("stored_as"),
        "smoke_path": str(smoke_path),
        "backup_path": str(BACKUP),
        "rollback_path": str(
            BACKUP / "rollback_bnb_exploration_radar_v25.sh"
        ),
        "live_or_authorization_changed": False,
    }
    manifest_path = (
        REPORTS / "V5_BNB_EXPLORATION_RADAR_MANIFEST_20260629.json"
    )
    manifest_path.write_text(
        json.dumps(
            engineering_manifest,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    report = f"""# V5.0 BNB-only Exploration Radar Engineering Closure

Generated: {timestamp}

## APPLIED

- V25 worker package with bounded strategy-family radar and one-variant sample expansion.
- Deterministic chain: discovery -> sample expansion -> OOS. No stage may open forward/live.
- Manifest check accepts either ZIP package hash or explicit source hash, with version equality required.
- Ranking guard derives its required version from the ranking producer.
- Radar evidence no longer inherits the fee-aware axis target.
- The duplicate model-driven observer cron is paused; deterministic system cron remains.

## SMOKED

- Services: {json.dumps(smoke['services'], ensure_ascii=False)}
- Workers V25 and capability loaded: {workers_ok}
- Task: `{TASK_ID}` -> {task.get('status')} / {task.get('result_status')}
- Evidence: `{evidence.get('stored_as')}` sha256 `{evidence.get('content_sha256')}`
- Result: trades={eq.get('total_trades')}, net={eq.get('net_pnl')}, PF={eq.get('profit_factor')}, cost-adjusted={eq.get('radar_cost_adjusted_net')}
- Verdict: `{eq.get('verdict')}`; promotion=`{structured.get('promotion_decision')}`
- Hard gates: {json.dumps(hard_gates, ensure_ascii=False)}
- Full smoke: `{smoke_path}`

## Engineering Meaning

The original 92-day discovery found one profitable but six-trade 1h seed.
The fixed 365-day expansion still produced only six trades, so sample thickness
did not improve. It is cold-archived and cannot become a positive ranking,
forward candidate, dry-run candidate, or live candidate.

## Simplification

- One LLM observer cron was removed from production scheduling.
- One deterministic observer owns task creation.
- One thin-positive variant was expanded; the other five rejected variants were not rerun.
- FreqAI and Hyperopt remain COLD until a deterministic parent survives sample and OOS gates.

## Official Constraints Used

- Freqtrade backtesting fee semantics and limitations: https://docs.freqtrade.io/en/latest/backtesting/
- Lookahead analysis gate: https://docs.freqtrade.io/en/2026.5/lookahead-analysis/
- Recursive analysis gate: https://docs.freqtrade.io/en/stable/recursive-analysis/
- Hyperopt search cost and loss functions: https://docs.freqtrade.io/en/2026.5/hyperopt/
- FreqAI operational model: https://docs.freqtrade.io/en/2026.5/freqai-running/

## PLANNED

- No further radar task is planned for this window.
- A future parent may proceed only from a new hypothesis/window or thicker native data.

## BLOCKED

- OOS and walk-forward are blocked because no sample-thick parent passed.
- Real slippage, fill quality and position liquidation distance require forward/exchange evidence.
- live_small remains blocked by verified-positive and forward-candidate hard gates.

## Rollback

- Backup: `{BACKUP}`
- Rollback: `{BACKUP / 'rollback_bnb_exploration_radar_v25.sh'}`
"""
    report_path = REPORTS / "V5_BNB_EXPLORATION_RADAR_20260629.md"
    report_path.write_text(report, encoding="utf-8")

    evidence_doc = {
        "event": "codex_engineering_evidence",
        "timestamp": timestamp,
        "task_id": "codex-bnb-exploration-radar-v25-20260629",
        "scope": "Hub-only engineering closure",
        "report_path": str(report_path),
        "manifest_path": str(manifest_path),
        "smoke_path": str(smoke_path),
        "smoke_ok": smoke["ok"],
        "worker_version": VERSION,
        "package_hash": PACKAGE_HASH,
        "research_task_id": TASK_ID,
        "research_evidence_ref": evidence.get("stored_as"),
        "research_verdict": eq.get("verdict"),
        "hard_gates": hard_gates,
        "live_forbidden": True,
        "authorization_scope_unchanged": True,
    }
    evidence_path = (
        INBOX
        / (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            + "_cloud-hub-01_bnb_exploration_radar_v25.json"
        )
    )
    evidence_path.write_text(
        json.dumps(evidence_doc, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    evidence_hash = sha(evidence_path)
    append_once(
        LEDGERS / "evidence_index.jsonl",
        "bnb_exploration_radar_v25_evidence_index_20260629",
        {
            "event": "evidence_upload",
            "timestamp": timestamp,
            "node_id": "cloud-hub-01",
            "task_id": "codex-bnb-exploration-radar-v25-20260629",
            "evidence_type": "codex_engineering_evidence",
            "filename": evidence_path.name,
            "stored_as": evidence_path.name,
            "size_bytes": evidence_path.stat().st_size,
            "content_sha256": evidence_hash,
        },
    )
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        "bnb_exploration_radar_v25_20260629",
        engineering_manifest,
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        "bnb_exploration_radar_v25_closed_20260629",
        {
            "event": "self_audit_action",
            "timestamp": timestamp,
            "action": "close_bounded_radar_and_cold_archive_thin_seed",
            "task_id": TASK_ID,
            "result": eq.get("verdict"),
            "evidence_ref": evidence_path.name,
        },
    )
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        "radar_thin_positive_sample_not_expanded_20260629",
        {
            "event": "failure_pattern",
            "timestamp": timestamp,
            "pattern": "radar_thin_positive_sample_not_expanded",
            "root_cause": (
                "365-day requested window retained only six trades; "
                "thin profitability cannot establish a parent edge"
            ),
            "immunity_rule": (
                "require sample thickness plus cost-adjusted positive before OOS"
            ),
            "task_id": TASK_ID,
        },
    )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        "U013_bounded_parent_radar_20260629",
        {
            "event": "rule_self_audit",
            "timestamp": timestamp,
            "rule_id": "U013",
            "rule": (
                "A thin positive discovery receives one fixed sample expansion; "
                "failure to thicken cold-archives it without blind retry"
            ),
            "status": "active",
            "evidence_ref": evidence_path.name,
        },
    )
    print(
        json.dumps(
            {
                "ok": smoke["ok"],
                "report_path": str(report_path),
                "manifest_path": str(manifest_path),
                "smoke_path": str(smoke_path),
                "evidence_path": str(evidence_path),
                "evidence_sha256": evidence_hash,
                "hard_gates": hard_gates,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
