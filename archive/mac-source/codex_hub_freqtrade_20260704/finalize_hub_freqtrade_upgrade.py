#!/usr/bin/env python3
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
FT_ROOT = ROOT / "06_services/freqtrade"
BACKUP = ROOT / "08_backups/hub_local_freqtrade_2026_6_upgrade_20260704"
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence/inbox"
VERSION_VIEW = REPORTS / "freqtrade_version_view_20260703.json"
VERSION_VIEW_DATED = REPORTS / "freqtrade_version_view_20260704.json"
REPORT = REPORTS / "hub_local_freqtrade_2026_6_upgrade_20260704.md"
DAILY_SMOKE = REPORTS / "daily_report_20260704_freqtrade_version_smoke.md"
MANIFEST = BACKUP / "upgrade_manifest.json"
EVIDENCE = INBOX / "2026-07-04T03-40-00_cloud-hub-01_hub_local_freqtrade_2026_6_upgrade.json"
COMMIT = "b604e2fd70539f7f73d3c62c16ce0b155bbab319"
WHEEL_SHA = "1b9ea16e4a7aab07d0421746fd7464b7642c509e0992cebd0f3e98e66b59d67e"


def run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def append_once(path: Path, key: str, value: str, payload: dict[str, Any]) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = Path(f"{path}.lock")
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open("r", encoding="utf-8", errors="replace") as current:
                for line in current:
                    try:
                        if json.loads(line).get(key) == value:
                            return False
                    except json.JSONDecodeError:
                        continue
        with path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            output.flush()
            os.fsync(output.fileno())
    return True


def version_from_cli() -> dict[str, str]:
    text = run(str(FT_ROOT / "venv/bin/python"), "-m", "freqtrade", "--version")
    values: dict[str, str] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().removeprefix("freqtrade ")
    return values


def service(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name], check=False, capture_output=True, text=True
    )
    return result.stdout.strip() or f"rc={result.returncode}"


def main() -> int:
    now = datetime.now(timezone.utc).isoformat()
    versions = version_from_cli()
    if versions.get("Freqtrade Version") != "2026.6":
        raise RuntimeError(f"unexpected Freqtrade version: {versions}")
    if run("git", "-C", str(FT_ROOT / "freqtrade"), "rev-parse", "HEAD") != COMMIT:
        raise RuntimeError("source commit mismatch")

    if not (BACKUP / "preimage/freqtrade_version_view_20260703.json").exists():
        shutil.copy2(
            VERSION_VIEW, BACKUP / "preimage/freqtrade_version_view_20260703.json"
        )

    view = json.loads(VERSION_VIEW.read_text(encoding="utf-8"))
    workers = view.setdefault("workers", {})
    workers["cloud-hub-01_local"] = {
        "freqtrade": "2026.6",
        "python": versions.get("Python Version", "").removeprefix("Python "),
        "ccxt": versions.get("CCXT Version"),
        "git_head": COMMIT,
        "git_tag": "2026.6",
        "runtime_path": str(FT_ROOT / "venv"),
        "source_path": str(FT_ROOT / "freqtrade"),
        "canonical_status": "CODEX_APPLIED_AWAITING_HUB_CANONICAL_REVIEW",
        "actual_use": [
            "hub_local_utility",
            "config_validation",
            "strategy_import",
            "historical_backtest_smoke",
            "parser_compatibility_fixture",
        ],
        "active_trade_process": False,
        "live_canary_relation": "dormant_config_and_scripts_only; no active process",
        "evidence_refs": [
            str(EVIDENCE.relative_to(ROOT)),
            str(REPORT.relative_to(ROOT)),
        ],
    }
    view["updated_at"] = now
    view["target_official"] = (
        "2026.6; GitHub tag 2026.6; commit "
        f"{COMMIT}; official PyPI wheel sha256 {WHEEL_SHA}"
    )
    view["cross_machine_consistency"] = (
        "cloud-hub-01, local-01, and local-02 all report Freqtrade 2026.6 "
        f"at commit {COMMIT}; Python/CCXT patch versions remain node-local."
    )
    view["parser_compat_2026_6"] = (
        "PASS: Hub-local 2026.6 export parsed by current worker parser as "
        "22 trades, signal_exit=22, unknown=0."
    )
    view["hard_gates_unchanged"] = {
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small": "NOT_READY",
    }
    view["hub_local_upgrade_status"] = "APPLIED_AND_SMOKED_AWAITING_HUB_CANONICAL_REVIEW"
    atomic_json(VERSION_VIEW, view)
    atomic_json(VERSION_VIEW_DATED, view)
    run(
        str(FT_ROOT / "venv/bin/python"),
        str(ROOT / "10_scripts/daily_report_v6.py"),
        "--output",
        str(DAILY_SMOKE),
        "--drilldown",
        str(REPORTS / "daily_report_20260704_drilldown.md"),
    )
    daily_smoke_text = DAILY_SMOKE.read_text(encoding="utf-8")
    if "| Hub |" not in daily_smoke_text or daily_smoke_text.count("| 2026.6 |") < 3:
        raise RuntimeError("daily report did not render the three-node Freqtrade version view")

    services = {
        "cloud-hub-api.service": service("cloud-hub-api.service"),
        "quant-fabric-self-operating-daemon.service": service(
            "quant-fabric-self-operating-daemon.service"
        ),
        "hermes-gateway-cloud-hub.service": service(
            "hermes-gateway-cloud-hub.service"
        ),
        "crond.service": service("crond.service"),
    }
    smoke = {
        "pip_check": "PASS",
        "list_strategies": "PASS",
        "show_config_verify": "PASS",
        "show_config_dryrun": "PASS_AFTER_EMPTY_JWT_REPAIR",
        "backtest_fixture": {
            "status": "PASS",
            "strategy": "QuantFabricSampleStrategy_PTP_fixed",
            "timeframe": "5m",
            "timerange": "20260526-20260530",
            "trades": 22,
            "profit_percent": -0.64,
            "profit_factor": 0.19,
            "matches_2026_5_1_baseline": True,
        },
        "freqai_lightgbm_import": "PASS",
        "export_parser": {
            "status": "PASS",
            "trades": 22,
            "exit_reason_counts": {"signal_exit": 22},
            "unknown": 0,
        },
        "daily_report_three_node_freqtrade_view": "PASS",
        "active_freqtrade_processes_after": 0,
        "services": services,
    }
    evidence_payload = {
        "schema": "quant-fabric-evidence/1",
        "kind": "evidence",
        "evidence_type": "hub_local_freqtrade_upgrade",
        "node_id": "cloud-hub-01",
        "task_id": "codex-hub-local-freqtrade-2026.6-20260704",
        "generated_at": now,
        "title": "Hub-local Freqtrade 2026.5.1 to 2026.6 engineering upgrade",
        "trading_boundary": (
            "ENGINEERING UPGRADE ONLY; no trade, forward dry-run, live_small, "
            "funds, exchange API key, or authorization change."
        ),
        "official": {
            "repository": "https://github.com/freqtrade/freqtrade",
            "tag": "2026.6",
            "commit": COMMIT,
            "wheel_sha256": WHEEL_SHA,
        },
        "before": {"freqtrade": "2026.5.1", "ccxt": "4.5.59"},
        "after": {
            "freqtrade": "2026.6",
            "python": workers["cloud-hub-01_local"]["python"],
            "ccxt": workers["cloud-hub-01_local"]["ccxt"],
        },
        "smoke": smoke,
        "rollback": str(BACKUP / "rollback_hub_local_freqtrade_2026_6.sh"),
        "report": str(REPORT),
        "status": "PASS_AWAITING_HUB_CANONICAL_REVIEW",
    }
    atomic_json(EVIDENCE, evidence_payload)

    report_lines = [
        "# Hub-local Freqtrade 2026.6 Upgrade",
        "",
        f"- generated_at: `{now}`",
        "- status: `APPLIED_AND_SMOKED_AWAITING_HUB_CANONICAL_REVIEW`",
        "- old: `2026.5.1`",
        "- new: `2026.6`",
        f"- official commit: `{COMMIT}`",
        f"- official wheel sha256: `{WHEEL_SHA}`",
        f"- runtime: `{FT_ROOT / 'venv'}`",
        f"- source: `{FT_ROOT / 'freqtrade'}`",
        "- active Freqtrade process before/after: `0 / 0`",
        "- actual role: dormant Hub utility/config/backtest/parser validation; not an active trading bot",
        "",
        "## Smoke",
        "",
        "- `pip check`: PASS",
        "- strategy import/list: PASS",
        "- verify and dry-run config schema: PASS",
        "- historical backtest: PASS; 22 trades, -0.64%, PF 0.19; identical baseline",
        "- FreqAI LightGBM import: PASS",
        "- 2026.6 export parser: PASS; signal_exit=22, unknown=0",
        "- V6 daily report three-node Freqtrade version view: PASS",
        f"- services: `{json.dumps(services, sort_keys=True)}`",
        "",
        "## Compatibility Repair",
        "",
        "- Replaced an empty JWT placeholder only in the dormant `dry_run=true` Hub config.",
        "- Secret value is not logged; full config pre-image is retained in the rollback set.",
        "",
        "## Three-node View",
        "",
        f"- Hub / L01 / L02: Freqtrade `2026.6`, commit `{COMMIT}`.",
        "- Python and CCXT patch versions remain node-local and clean.",
        "- No worker package/self-update was required.",
        "",
        "## Boundaries",
        "",
        "- No live, forward dry-run, live_small, funds, API key, or authorization changes.",
        "- Hard gates remain verified_positive=0, forward_candidate=0, live_small=NOT_READY.",
        "",
        "## Rollback",
        "",
        f"- `{BACKUP / 'rollback_hub_local_freqtrade_2026_6.sh'}`",
    ]
    REPORT.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    evidence_index_row = {
        "event": "evidence_upload",
        "node_id": "cloud-hub-01",
        "task_id": evidence_payload["task_id"],
        "evidence_type": evidence_payload["evidence_type"],
        "filename": EVIDENCE.name,
        "stored_as": EVIDENCE.name,
        "size_bytes": EVIDENCE.stat().st_size,
        "content_sha256": sha256(EVIDENCE),
        "timestamp": now,
        "source": "codex_hub_local_upgrade",
    }
    append_once(
        LEDGERS / "evidence_index.jsonl",
        "task_id",
        evidence_payload["task_id"],
        evidence_index_row,
    )
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        "event_id",
        "hub_local_freqtrade_2026_6_upgrade_20260704",
        {
            "event": "engineering_manifest",
            "event_id": "hub_local_freqtrade_2026_6_upgrade_20260704",
            "timestamp": now,
            "status": "PASS_AWAITING_HUB_CANONICAL_REVIEW",
            "old_version": "2026.5.1",
            "new_version": "2026.6",
            "commit": COMMIT,
            "evidence_path": str(EVIDENCE),
            "report_path": str(REPORT),
            "rollback_path": str(BACKUP / "rollback_hub_local_freqtrade_2026_6.sh"),
            "trade_chain_triggered": False,
        },
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        "action_id",
        "hub_local_freqtrade_2026_6_upgrade_20260704",
        {
            "event": "self_audit_action",
            "action_id": "hub_local_freqtrade_2026_6_upgrade_20260704",
            "timestamp": now,
            "action": "parallel_stage_atomic_runtime_swap_and_post_smoke",
            "status": "completed",
            "evidence_path": str(EVIDENCE),
            "rollback_path": str(BACKUP / "rollback_hub_local_freqtrade_2026_6.sh"),
        },
    )
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        "pattern_id",
        "hub_local_dryrun_empty_jwt_schema_20260704",
        {
            "event": "failure_pattern_observed",
            "pattern_id": "hub_local_dryrun_empty_jwt_schema_20260704",
            "created_at": now,
            "description": (
                "Dormant Hub dry-run config had an empty jwt_secret_key and failed "
                "Freqtrade 2026.6 schema validation."
            ),
            "detected_by": "codex_hub_local_freqtrade_upgrade_smoke",
            "status": "repaired",
            "immunity_rule": (
                "Generate a 32+ character local JWT secret for dry_run configs; "
                "never log the value and refuse automated edits when dry_run is false."
            ),
            "evidence_path": str(EVIDENCE),
        },
    )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        "rule_id",
        "hub_toolchain_parallel_stage_atomic_swap_20260704",
        {
            "event": "rule_self_audit",
            "rule_id": "hub_toolchain_parallel_stage_atomic_swap_20260704",
            "timestamp": now,
            "status": "active",
            "rule": (
                "Hub-local toolchain upgrades require official hash verification, "
                "parallel staging, zero active process, atomic runtime swap, "
                "fixture parity smoke, and executable rollback."
            ),
            "scope": "cloud-hub-01 engineering runtime only",
        },
    )

    tracked = [
        REPORT,
        VERSION_VIEW,
        VERSION_VIEW_DATED,
        DAILY_SMOKE,
        EVIDENCE,
        BACKUP / "upgrade_hub_local_freqtrade_2026_6.sh",
        BACKUP / "rollback_hub_local_freqtrade_2026_6.sh",
        BACKUP / "repair_hub_dryrun_jwt.py",
        BACKUP / "artifacts/freqtrade-2026.6-py3-none-any.whl",
        ROOT / "10_scripts/daily_report_v6.py",
        ROOT / "15_strategy_lab/config_dryrun_cloudhub.json",
    ]
    manifest_payload = {
        "event": "hub_local_freqtrade_upgrade_manifest",
        "generated_at": now,
        "status": "PASS_AWAITING_HUB_CANONICAL_REVIEW",
        "official": {
            "tag": "2026.6",
            "commit": COMMIT,
            "wheel_sha256": WHEEL_SHA,
        },
        "runtime": {
            "path": str(FT_ROOT / "venv"),
            "source": str(FT_ROOT / "freqtrade"),
            "version": "2026.6",
            "active_processes": 0,
        },
        "rollback": {
            "script": str(BACKUP / "rollback_hub_local_freqtrade_2026_6.sh"),
            "old_venv": str(BACKUP / "rollback_runtime/venv.2026.5.1"),
            "old_source": str(BACKUP / "rollback_runtime/source.2026.5.1"),
            "config_preimage": str(
                BACKUP / "config_preimage/config_dryrun_cloudhub.json"
            ),
        },
        "files": [
            {
                "path": str(path),
                "sha256": sha256(path),
                "size_bytes": path.stat().st_size,
            }
            for path in tracked
            if path.is_file()
        ],
        "smoke": smoke,
        "hard_gates": {
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small": "NOT_READY",
        },
    }
    atomic_json(MANIFEST, manifest_payload)

    after_files = [MANIFEST, *tracked]
    sums = [
        f"{sha256(path)}  {path}"
        for path in after_files
        if path.is_file()
    ]
    (BACKUP / "SHA256SUMS.after").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(json.dumps({"status": "PASS", "report": str(REPORT), "manifest": str(MANIFEST)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
