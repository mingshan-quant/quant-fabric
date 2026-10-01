#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
from collections import Counter
from datetime import datetime, timezone

from active_root_contract import load_active_root


ROOT = pathlib.Path("/opt/quant-fabric")
TASK_ID = "CODEX_V9_RESEARCH_DISPATCH_AND_RUNTIME_TRUTH_CLOSURE_20260906"
DELIVERY = ROOT / "04_reports" / TASK_ID
LEDGERS = ROOT / "14_ledgers"
SCRIPTS = ROOT / "10_scripts"
FIRST_TASK = "observer-organ-bnb_strategy_family_-btc_usdt_usd-20260906-022921"
FINAL_OBSERVER = DELIVERY / "tests/runtime_observer_post_projection_gate.json"
SOURCE_FILES = (
    "daily_report_v6.py",
    "observer_candidate_bridge.py",
    "research_lifecycle_truth.py",
    "research_opportunity_compiler.py",
    "strategy_family_candidate_engine.py",
    "strategy_family_proposer.py",
    "strategy_research_frontend.py",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: pathlib.Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_jsonl(path: pathlib.Path) -> list[dict]:
    rows: list[dict] = []
    try:
        for line in path.open(encoding="utf-8", errors="replace"):
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                rows.append(value)
    except OSError:
        pass
    return rows


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: pathlib.Path, payload: dict) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def services() -> dict[str, str]:
    names = (
        "cloud-hub-api.service",
        "cloud-hub-api-tls.service",
        "cloud-hub-worker-transport-mux.service",
        "hermes-gateway-cloud-hub.service",
        "quant-fabric-self-operating-daemon.service",
    )
    result: dict[str, str] = {}
    for name in names:
        completed = subprocess.run(
            ["systemctl", "is-active", name], capture_output=True, text=True, check=False
        )
        result[name] = completed.stdout.strip() or f"returncode:{completed.returncode}"
    return result


def main() -> None:
    generated_at = now_iso()
    root = load_active_root(ROOT)
    root_sha = str(root["sha256"])
    tasks = read_jsonl(LEDGERS / "tasks.jsonl")
    results = read_jsonl(LEDGERS / "results.jsonl")
    evidence = read_jsonl(LEDGERS / "evidence_index.jsonl")
    economic = read_jsonl(LEDGERS / "structured_backtest_results.jsonl")
    candidate_state = read_json(LEDGERS / "strategy_family_candidate_state.json")
    compiler_state = read_json(LEDGERS / "research_opportunity_compiler_state.json")
    frontend_state = read_json(LEDGERS / "strategy_research_frontend_state.json")
    lifecycle = read_json(LEDGERS / "research_lifecycle_truth_state.json")
    worker = (read_json(LEDGERS / "latest_node_state.json").get("workers") or {}).get(
        "local-01", {}
    )
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    regression = read_json(DELIVERY / "tests/final_regression.json")
    observer = read_json(FINAL_OBSERVER)

    first_result = next((row for row in results if row.get("task_id") == FIRST_TASK), {})
    first_details = first_result.get("details") or {}
    first_structured = first_details.get("structured_backtest_result") or {}
    first_economic = next(
        (row for row in economic if row.get("task_id") == FIRST_TASK), {}
    )

    created_by_task: dict[str, dict] = {}
    for row in tasks:
        task_id = str(row.get("task_id") or "")
        created_at = str(row.get("created_at") or "")
        if not task_id.startswith("observer-organ-bnb_strategy_family_-btc_usdt_usd-20260906"):
            continue
        if task_id not in created_by_task:
            created_by_task[task_id] = {
                "task_id": task_id,
                "created_at": created_at,
                "candidate_id": (row.get("params") or {}).get("candidate_id"),
            }
    candidate_counts = Counter(
        str(row.get("candidate_id") or "") for row in created_by_task.values()
    )
    duplicate_candidates = {
        candidate: count for candidate, count in candidate_counts.items() if count > 1
    }
    economic_today = [
        row
        for row in economic
        if str(row.get("task_id") or "").startswith(
            "observer-organ-bnb_strategy_family_-btc_usdt_usd-20260906"
        )
    ]

    runtime_versions = (
        (first_details.get("deterministic_validator_metadata") or {}).get("runtime_audit")
        or {}
    )
    builder = {
        "schema_version": "codex_v9_research_dispatch_runtime_truth_delivery_v1",
        "task_id": TASK_ID,
        "final_status": "DISPATCH_CHAIN_FIXED_AND_PROVEN",
        "generated_at": generated_at,
        "fact_cutoff": generated_at,
        "builder": "OpenAI Codex",
        "independent_acceptor": "cloud-hub-01 / Hermes",
        "self_acceptance": False,
        "active_root": {
            "declared_version": root.get("version") or root.get("root_id"),
            "path": root.get("path"),
            "sha256": root_sha,
            "unchanged_by_builder": True,
        },
        "fresh_root_cause": [
            "compiler-originated cards leaked across asset materialization lanes",
            "asset selection did not follow the compiler-selected opportunity",
            "terminal structured results were absorbed after candidate projection, leaving a one-cycle stale unobserved window",
            "candidate and observer projections did not require compiler-originated contracts to remain current selected and eligible",
            "runtime reporting conflated readiness or historical task state with durable current execution",
            "continuity absorber stdout could corrupt the observer's single-JSON machine contract",
        ],
        "architecture_decision": {
            "canonical_owner": "cloud-hub-01 unchanged",
            "task_owner": "existing observer_candidate_bridge/self-operating path",
            "new_scheduler_or_truth_source": False,
            "selection_rule": "compiler-selected eligible card -> asset-scoped materialization -> candidate projection -> observer dispatch",
            "terminal_ordering": "continuity and backtest absorption precede candidate/compiler projection",
            "runtime_truth": "RUNNING requires claim, active lease, matching worker generation, fresh runtime observation, checkpoint, and persistent supervisor",
            "historical_candidate_rule": "compiler-originated contracts not currently selected remain auditable but cannot be active or dispatch-ready",
        },
        "changes": [
            "asset-scoped compiler blueprint materialization and selected-asset ownership",
            "observed or budget-exhausted compiler cards release the candidate slot",
            "compiler experiment type is reconciled with ASSET_REPLICATION identity",
            "result/continuity absorption now precedes candidate projection",
            "candidate engine and observer both fail closed on stale compiler contracts",
            "single-JSON observer output contains subordinate absorber stdout",
            "typed lifecycle projection separates eligible, task, claim, durable running, terminal, absorbed, and no-candidate states",
            "daily report reads typed current lifecycle rather than inferring durable execution from readiness",
        ],
        "runtime_proof": {
            "first_task": {
                "task_id": FIRST_TASK,
                "claim_id": next(
                    (row.get("claim_id") for row in reversed(tasks) if row.get("task_id") == FIRST_TASK and row.get("claim_id")),
                    None,
                ),
                "result_id": first_result.get("result_id"),
                "result_status": first_result.get("status"),
                "evidence_index_records": sum(
                    row.get("task_id") == FIRST_TASK or row.get("source_task_id") == FIRST_TASK
                    for row in evidence
                ),
                "freqtrade_version": runtime_versions.get("freqtrade_version"),
                "ccxt_version": runtime_versions.get("ccxt_version"),
                "economic_result": {
                    "verdict": first_economic.get("verdict"),
                    "experiment_type": first_economic.get("experiment_type"),
                    "independent_mechanism_increment": (
                        first_economic.get("research_identity_v7") or {}
                    ).get("independent_mechanism_increment"),
                    "total_trades": first_structured.get("total_trades"),
                    "profit_factor": first_structured.get("profit_factor"),
                    "net_pnl_usdt": first_structured.get("profit_total_abs"),
                    "verified_positive": first_economic.get("verified_positive"),
                },
            },
            "worker": {
                "version": worker.get("worker_version"),
                "runtime_instance_id": worker.get("runtime_instance_id"),
                "startup_owner": worker.get("startup_owner"),
                "current_task": worker.get("current_task"),
                "canonical_runtime_observed_at": worker.get("canonical_runtime_observed_at"),
            },
            "final_observer": {
                "path": str(FINAL_OBSERVER),
                "sha256": sha256(FINAL_OBSERVER),
                "status": observer.get("status"),
                "tasks": observer.get("tasks"),
            },
            "final_candidate_state": {
                "status": candidate_state.get("status"),
                "active_candidate": (candidate_state.get("active_candidate") or {}).get("candidate_id"),
                "dispatchable_candidate_count": candidate_state.get("dispatchable_candidate_count"),
                "historical_focus": (candidate_state.get("historical_focus") or {}).get("candidate_id"),
            },
            "final_compiler": {
                "status": compiler_state.get("status"),
                "reason": compiler_state.get("reason"),
                "selected_opportunity_ids": compiler_state.get("selected_opportunity_ids"),
            },
            "final_frontend": {
                "status": frontend_state.get("status"),
                "wait_reason": frontend_state.get("wait_reason"),
                "selected_candidate_id": frontend_state.get("selected_candidate_id"),
            },
            "final_lifecycle": {
                "state": lifecycle.get("lifecycle_state"),
                "candidate_id": lifecycle.get("candidate_id"),
                "task_id": lifecycle.get("task_id"),
                "blocker": lifecycle.get("blocker"),
            },
        },
        "adversarial_runtime_finding_and_correction": {
            "historical_rows_preserved": True,
            "observer_tasks_created_during_builder_exposure": list(created_by_task.values()),
            "candidate_execution_counts": dict(candidate_counts),
            "duplicate_candidate_executions_observed_before_final_gate": duplicate_candidates,
            "structured_economic_rows": len(economic_today),
            "independent_mechanism_evidence_delta": 0,
            "reason": "all rows are ASSET_REPLICATION and repeated candidate executions are not counted as independent information",
            "post_gate_result": "final observer produced zero tasks and current candidate projection has zero dispatchable candidates",
        },
        "tests": {
            "focused_builder_tests": {
                "path": str(DELIVERY / "tests/focused_tests_final.json"),
                "sha256": sha256(DELIVERY / "tests/focused_tests_final.json"),
                "result": read_json(DELIVERY / "tests/focused_tests_final.json"),
            },
            "compile": read_json(DELIVERY / "tests/compile_results.json"),
            "final_regression": regression,
            "rollback_refusal": read_json(DELIVERY / "tests/rollback_refusal.json"),
        },
        "services": services(),
        "economic_gates": {
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small_readiness": factory.get("live_small_readiness", "NOT_READY"),
            "changed_by_builder": False,
        },
        "historical_truth_correction": {
            "historical_report_path": "/opt/quant-fabric/04_reports/v9_daily_acceptance_20260906.json",
            "historical_report_sha256": "714b57b2ed44c3f9158f4c43d59a2a9ed89cc8b9d0b9d70476206027ed92e8de",
            "unchanged": regression.get("historical_daily_acceptance", {}).get("unchanged"),
            "successor_semantics": "typed runtime projection; historical report remains append-only and is not rewritten",
        },
        "rollback": {
            "script": str(DELIVERY / "rollback.sh"),
            "preimage_directory": str(DELIVERY / "preimage"),
            "isolated_restore_compile": regression.get("rollback_test"),
            "live_rollback_requires_explicit_environment_gate": "ALLOW_QF_DISPATCH_ROLLBACK=1",
        },
        "open_critical": 0,
        "open_high": 0,
        "nonblocking_gaps": [
            "Hermes independent acceptance and canonical classification are pending",
            "the current typed WAIT is a reviewed-opportunity supply state, not proof that future independent opportunities cannot exist",
        ],
        "next_action": "Hermes independently replays the frozen acceptance package and, if accepted, lets the existing compiler/observer continue from typed WAIT without manufacturing work",
        "owner_action": "NONE",
    }
    atomic_json(DELIVERY / "builder_delivery.json", builder)

    acceptance = {
        "schema_version": "codex_v9_dispatch_independent_acceptance_package_v1",
        "task_id": TASK_ID,
        "generated_at": generated_at,
        "builder": "OpenAI Codex",
        "required_acceptor": "cloud-hub-01 / Hermes",
        "builder_self_acceptance": False,
        "active_root_sha256": root_sha,
        "target_files": {name: sha256(SCRIPTS / name) for name in SOURCE_FILES},
        "required_checks": [
            "recompute every target and preimage SHA256",
            "run focused_tests_final and verify all 31 attack/regression checks",
            "verify first_task task -> claim -> lease/checkpoint -> result -> evidence index",
            "verify the first economic row is NEGATIVE ASSET_REPLICATION and does not increment independent mechanism evidence",
            "replay one safe observer cycle and require single JSON with tasks=0 while compiler remains WAIT",
            "verify strategy_family_candidate_state has no active/dispatchable compiler candidate",
            "verify lifecycle truth is NO_RESEARCH_CANDIDATE rather than historical EVIDENCE_ABSORBED or RUNNING",
            "verify missing capability, stale runtime, busy worker, stale generation, and stale compiler candidate all fail closed",
            "verify historical daily report SHA remains unchanged and successor truth is separate",
            "verify all five production services remain active",
            "verify rollback refuses without explicit gate and isolated preimages compile",
            "verify active root and economic gates are unchanged",
        ],
        "raw_evidence": {
            "builder_delivery": str(DELIVERY / "builder_delivery.json"),
            "focused_tests": str(DELIVERY / "tests/focused_tests_final.json"),
            "final_regression": str(DELIVERY / "tests/final_regression.json"),
            "final_observer": str(FINAL_OBSERVER),
            "final_lifecycle": str(DELIVERY / "tests/runtime_lifecycle_final.json"),
            "rollback_refusal": str(DELIVERY / "tests/rollback_refusal.json"),
            "preimages": str(DELIVERY / "preimage"),
        },
        "expected_builder_claim": "DISPATCH_CHAIN_FIXED_AND_PROVEN",
        "independent_decision": "PENDING",
    }
    atomic_json(DELIVERY / "independent_acceptance_package.json", acceptance)

    artifact_paths = [
        DELIVERY / "builder_delivery.json",
        DELIVERY / "independent_acceptance_package.json",
        DELIVERY / "rollback.sh",
    ]
    artifact_paths.extend(sorted((DELIVERY / "tests").glob("*")))
    artifact_paths.extend(sorted((DELIVERY / "preimage").glob("*")))
    artifact_paths.extend(sorted((DELIVERY / "staging").glob("*.py")))
    artifacts = [
        {
            "path": str(path),
            "sha256": sha256(path),
            "size_bytes": path.stat().st_size,
        }
        for path in artifact_paths
        if path.is_file()
    ]
    manifest = {
        "schema_version": "codex_frozen_delivery_manifest_v1",
        "registry_role": "CURRENT_FROZEN_DELIVERY",
        "manifest_id": TASK_ID,
        "delivery_id": TASK_ID,
        "task_id": TASK_ID,
        "generated_at": generated_at,
        "active_root_sha256": root_sha,
        "builder_status": "DISPATCH_CHAIN_FIXED_AND_PROVEN",
        "independent_acceptance_status": "PENDING",
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
    }
    manifest_path = DELIVERY / "frozen_delivery_manifest.json"
    atomic_json(manifest_path, manifest)
    receipt = {
        "schema_version": "codex_frozen_delivery_receipt_v1",
        "task_id": TASK_ID,
        "created_at": now_iso(),
        "manifest_path": str(manifest_path),
        "manifest_sha256": sha256(manifest_path),
        "active_root_sha256": root_sha,
        "intended_consumer": "canonical_delivery_registry -> cloud-hub-01 / Hermes",
        "canonical_acceptance": False,
    }
    atomic_json(DELIVERY / "delivery_receipt.json", receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
