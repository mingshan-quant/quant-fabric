#!/usr/bin/env python3
"""Generate traceable ED_2-style builder delivery material for this EC task.

This helper does not call a scheduler, alter a task, accept a canonical result,
or read protected credentials.  It creates a compact delivery candidate and an
independent re-acceptance procedure from the active read-only projections.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


TASK_ID = "CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826"
ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups" / TASK_ID
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
SCRIPTS = ROOT / "10_scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from active_root_contract import load_active_root  # noqa: E402


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path, default: object) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def sha_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def latest_task_states(path: Path) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return latest
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest[task_id] = row
    return latest


def write_json(path: Path, value: object) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return sha_file(path) or ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--builder-test-reference", required=True)
    parser.add_argument("--verification-reference", required=True)
    parser.add_argument("--output-prefix", default="ec_research_supply_counting_basis_and_starvation")
    args = parser.parse_args()

    controller_state = read_json(LEDGERS / "v81_information_gain_state.json", {})
    controller_report = read_json(REPORTS / "v81_information_gain_latest.json", {})
    autonomy_state = read_json(LEDGERS / "autonomy_sleep_wake_state.json", {})
    starvation_projection = read_json(REPORTS / "research_supply_starvation_latest.json", {})
    level_gate = read_json(LEDGERS / "level_gate_v2.json", {})
    try:
        root_contract = load_active_root(ROOT)
    except Exception as exc:  # keep the delivery explicit if P0 is unreadable
        root_contract = {"status": "UNKNOWN", "error": type(exc).__name__}
    tasks = latest_task_states(LEDGERS / "tasks.jsonl")
    active_tasks = sorted(
        task_id for task_id, row in tasks.items()
        if str(row.get("state") or row.get("status") or "") in {"pending", "claimed", "running", "need_worker_upgrade"}
    )
    policy_task_id = "hermes-policy-challenge-counting-basis-20260826-001"
    policy_task = tasks.get(policy_task_id, {})

    current_files = {
        "controller": SCRIPTS / "v81_information_gain_controller.py",
        "starvation_detector": SCRIPTS / "research_supply_starvation_detector.py",
        "autonomy_projection": SCRIPTS / "autonomy_sleep_wake.py",
        "owner_attention_gate": SCRIPTS / "owner_attention_gate.py",
        "worker_sleep_sentinel": SCRIPTS / "worker_sleep_sentinel.sh",
    }
    preimage_files = {
        "controller": BACKUP / "preimage" / "v81_information_gain_controller.py",
        "autonomy_projection": BACKUP / "preimage" / "autonomy_sleep_wake.py",
        "owner_attention_gate": BACKUP / "preimage" / "owner_attention_gate.py",
        "worker_sleep_sentinel": BACKUP / "preimage" / "worker_sleep_sentinel.control-plane.sh",
    }
    manifest = {
        "schema_version": "ec_research_supply_delivery_manifest_v1",
        "task_id": TASK_ID,
        "created_at": now_iso(),
        "active_path_hashes": {name: sha_file(path) for name, path in current_files.items()},
        "preimage_hashes": {name: sha_file(path) for name, path in preimage_files.items()},
        "stage_hashes": {
            path.name: sha_file(path)
            for path in sorted((BACKUP / "stage").glob("*"))
            if path.is_file()
        },
        "rollback": {
            "script": str(SCRIPTS / "rollback_ec_research_supply_counting_basis_and_starvation_20260826.sh"),
            "script_sha256": sha_file(SCRIPTS / "rollback_ec_research_supply_counting_basis_and_starvation_20260826.sh"),
            "preimage_directory": str(BACKUP / "preimage"),
            "semantics": "refuses rollback if an independent or later change altered the delivered live hashes",
        },
    }

    correction = {
        "schema_version": "ec_research_supply_counting_basis_correction_v1",
        "task_id": TASK_ID,
        "created_at": now_iso(),
        "append_only_semantics": True,
        "supersedes_interpretation": "visible 96-row model packet counted as historical sample-power denominator",
        "correction": "historical trial eligibility uses a versioned, point-in-time, deduplicated pre-registered operator-event basis; the 96-row packet remains a prompt-size constraint and diagnostic only",
        "historical_economic_outcomes_recomputed": False,
        "economic_hard_gates_changed": False,
        "failed_policy_challenge": {
            "task_id": policy_task_id,
            "latest_state": policy_task.get("state") or policy_task.get("status") or "UNKNOWN",
            "resolution": "retain terminal failure and do not redispatch; its governance-policy payload did not satisfy the market-observation receiver contract of deepseek_harness_real_research",
        },
        "controller_state_reference": str(LEDGERS / "v81_information_gain_state.json"),
        "controller_events_reference": str(LEDGERS / "v81_information_gain_events.jsonl"),
    }

    delivery = {
        "schema_version": "ec_research_supply_delivery_candidate_v1",
        "task_id": TASK_ID,
        "builder_delivery_status": "DELIVERY_CANDIDATE_NOT_INDEPENDENTLY_ACCEPTED",
        "created_at": now_iso(),
        "scope": [
            "EC_1 versioned historical research counting basis",
            "EC_2 read-only research supply starvation detector",
        ],
        "explicit_non_scope": [
            "V10 activation", "root switch", "trading gate change", "capital change", "credential root change", "manual research task creation",
        ],
        "runtime": {
            "active_root_contract": root_contract,
            "controller_phase": controller_state.get("phase"),
            "controller_frontier": controller_state.get("orthogonal_frontier"),
            "controller_count_basis": (controller_state.get("metadata") or {}).get("sample_count_basis"),
            "controller_report_status": controller_report.get("status"),
            "autonomy_mode": autonomy_state.get("mode"),
            "research_supply": starvation_projection or autonomy_state.get("research_supply"),
            "active_task_ids": active_tasks,
            "hard_gates": {
                "current_level": level_gate.get("current_level"),
                "verified_positive": level_gate.get("verified_positive"),
                "forward_candidate": level_gate.get("forward_candidate"),
                "live_small": level_gate.get("live_small_readiness"),
            },
        },
        "builder_test_reference": args.builder_test_reference,
        "verification_reference": args.verification_reference,
        "manifest_reference": str(REPORTS / f"{args.output_prefix}_manifest_20260826.json"),
        "correction_reference": str(REPORTS / f"{args.output_prefix}_correction_20260826.json"),
        "independent_acceptance_required": True,
        "builder_is_not_final_acceptor": True,
    }

    acceptance = {
        "schema_version": "ec_research_supply_independent_acceptance_package_v1",
        "task_id": TASK_ID,
        "prepared_at": now_iso(),
        "builder_is_not_final_acceptor": True,
        "safe_procedures": [
            {
                "name": "reproduce_count_basis",
                "command": "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 /opt/quant-fabric/10_scripts/v81_information_gain_controller.py --build-precommit",
                "expected": "the versioned sample_count_basis reports full valid historical counts separately from the 96-row visible prompt counts",
            },
            {
                "name": "attack_count_boundary",
                "command": "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 /opt/quant-fabric/08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/stage/test_research_supply_counting_and_starvation.py",
                "expected": "59 does not qualify, 60 qualifies, duplicate rows cannot promote eligibility, completed rejects stay terminal",
            },
            {
                "name": "observe_normal_controller_cycle",
                "command": "inspect the next existing observer_candidate_bridge cron record; do not invoke it solely for acceptance",
                "expected": "a naturally eligible untested operator is materialized at most once through the existing observer owner, or the reported non-materialization has a concrete bounded reason",
            },
            {
                "name": "verify_starvation_semantics",
                "command": "inspect /opt/quant-fabric/04_reports/research_supply_starvation_latest.json and the existing owner_attention_gate ledger",
                "expected": "healthy waits stay silent; structural starvation requires fresh data, worker capability, idle capacity, no active task, no eligible trial and exhaustion evidence",
            },
            {
                "name": "verify_hard_gates_and_rollback",
                "command": "run rollback script with --verify-only and compare level_gate_v2.json with pre-delivery reference",
                "expected": "rollback is hash-fenced and no trading, capital, root, or credential gate changed",
            },
        ],
        "prohibited_acceptance_actions": ["do not create a synthetic research task", "do not promote engineering evidence to economic evidence", "do not self-accept canonical status"],
    }

    prefix = args.output_prefix
    output_hashes = {
        "manifest": write_json(REPORTS / f"{prefix}_manifest_20260826.json", manifest),
        "correction": write_json(REPORTS / f"{prefix}_correction_20260826.json", correction),
        "delivery_candidate": write_json(REPORTS / f"{prefix}_delivery_candidate_20260826.json", delivery),
        "independent_acceptance_package": write_json(REPORTS / f"{prefix}_independent_acceptance_package_20260826.json", acceptance),
    }
    print(json.dumps({"outputs": output_hashes, "task_id": TASK_ID}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
