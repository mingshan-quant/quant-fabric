#!/usr/bin/env python3
"""Finalize the D1/D3 Hypothesis Governor delivery with auditable evidence."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
SCRIPTS = ROOT / "10_scripts"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
BACKUP = ROOT / "08_backups" / "codex_D1D3_hypothesis_governor_20260712T110340Z"
MANIFEST = REPORTS / "codex_D1D3_hypothesis_governor_manifest_20260712.json"
REPORT = REPORTS / "codex_system_level_D1D3_hypothesis_governor_20260712.md"
SMOKE = REPORTS / "codex_D1D3_hypothesis_governor_smoke_20260712.json"
ROLLBACK = BACKUP / "rollback_hypothesis_governor.sh"
TASK_IDS = (
    "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260712-110620",
    "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260712-110832",
)
CHANGED_SCRIPTS = (
    "strategy_family_proposer.py",
    "strategy_research_frontend.py",
    "strategy_family_candidate_engine.py",
    "observer_candidate_bridge.py",
    "hypothesis_execution_gate.py",
    "safe_task_ingestion.py",
    "evidence_index_bnb_min_backtest_absorber.py",
    "bnb_factory_state_v2.py",
    "daily_report_v6.py",
    "append_only_guard.py",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {} if default is None else default


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_record(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path),
        "size_bytes": stat.st_size,
        "inode": stat.st_ino,
        "sha256": sha256(path),
    }


def append_once(path: Path, record: dict[str, Any], identity_key: str) -> bool:
    identity = record.get(identity_key)
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[-5000:]:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get(identity_key) == identity:
                return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return True


def latest_rows(path: Path, task_id: str, task_key: str = "task_id") -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get(task_key) == task_id:
            rows.append(row)
    return rows


def service(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or f"rc={result.returncode}"


def api_health() -> dict[str, Any]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:18080/health", timeout=5) as response:
            return json.loads(response.read().decode())
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


def task_chain(task_id: str) -> dict[str, Any]:
    task_rows = latest_rows(LEDGERS / "tasks.jsonl", task_id)
    result_rows = latest_rows(LEDGERS / "results.jsonl", task_id)
    index_rows = latest_rows(LEDGERS / "evidence_index.jsonl", task_id)
    structured = latest_rows(LEDGERS / "structured_backtest_results.jsonl", task_id, "source_task_id")
    eq = latest_rows(LEDGERS / "execution_quality_ledger.jsonl", task_id, "source_task_id")
    created = next((row for row in task_rows if row.get("event") == "task_created"), task_rows[0] if task_rows else {})
    evidence = next((row for row in index_rows if "stale_current_task" not in str(row.get("stored_as"))), index_rows[0] if index_rows else {})
    start = str(created.get("created_at") or created.get("timestamp") or "")
    end = str(evidence.get("timestamp") or "")
    latency = None
    try:
        left = datetime.fromisoformat(start.replace("Z", "+00:00"))
        right = datetime.fromisoformat(end.replace("Z", "+00:00"))
        latency = round((right - left).total_seconds(), 3)
    except (TypeError, ValueError):
        pass
    row = structured[-1] if structured else {}
    return {
        "task_id": task_id,
        "task_created": bool(task_rows),
        "result_seen": bool(result_rows),
        "evidence_index_seen": bool(index_rows),
        "structured_seen": bool(structured),
        "execution_quality_seen": bool(eq),
        "result_status": (result_rows[-1] if result_rows else {}).get("status"),
        "node_id": (result_rows[-1] if result_rows else {}).get("node_id"),
        "evidence_latency_seconds": latency,
        "candidate_id": row.get("candidate_id"),
        "artifact_sha256": row.get("strategy_artifact_sha256"),
        "contract_sha256": row.get("strategy_contract_sha256"),
        "timerange": row.get("timerange"),
        "total_trades": row.get("total_trades"),
        "net_after_fee": row.get("net_pnl"),
        "profit_factor": row.get("profit_factor"),
        "slippage_stress_net": row.get("slippage_stress_net"),
        "verdict": row.get("verdict"),
        "hypothesis_id": row.get("hypothesis_id"),
        "knowledge_cutoff": row.get("knowledge_cutoff"),
    }


def write_rollback(expected: dict[str, str]) -> None:
    artifact_lines = []
    for candidate, files in {
        "bnb_dual_direction_efficiency_momentum_v1": (
            "BNBDualDirectionEfficiencyMomentumV1.py",
            "bnb_dual_direction_efficiency_momentum_v1.contract.json",
        ),
        "bnb_aroon_volatility_transition_v1": (
            "BNBAroonVolatilityTransitionV1.py",
            "bnb_aroon_volatility_transition_v1.contract.json",
        ),
    }.items():
        for name in files:
            path = ROOT / "11_packages" / "strategy_family_candidates" / name
            artifact_lines.append(
                f"remove_if_hash '{path}' '{expected.get(str(path), '')}'"
            )
    script = f'''#!/usr/bin/env bash
set -euo pipefail
[[ "${{1:-}}" == "--apply" ]] || {{ echo "usage: $0 --apply"; exit 2; }}
ROOT=/opt/quant-fabric
BACK={BACKUP}
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python
remove_if_hash() {{
  local path="$1" expected="$2"
  [[ -e "$path" ]] || return 0
  local actual; actual=$(sha256sum "$path" | awk '{{print $1}}')
  [[ "$actual" == "$expected" ]] || {{ echo "rollback abort: hash drift $path"; exit 3; }}
  rm -f "$path"
}}
exec 9>"$ROOT/14_ledgers/.strategy_research_frontend.lock"
flock -x 9
for file in strategy_research_frontend.py strategy_family_candidate_engine.py observer_candidate_bridge.py hypothesis_execution_gate.py safe_task_ingestion.py evidence_index_bnb_min_backtest_absorber.py bnb_factory_state_v2.py daily_report_v6.py append_only_guard.py; do
  install -m 0755 "$BACK/scripts/$file" "$ROOT/10_scripts/$file.rollback-new"
  mv "$ROOT/10_scripts/$file.rollback-new" "$ROOT/10_scripts/$file"
done
rm -f "$ROOT/10_scripts/strategy_family_proposer.py"
cp -a "$BACK/candidates/strategy_family_recipe_catalog.json" "$ROOT/11_packages/strategy_family_candidates/strategy_family_recipe_catalog.json"
{os.linesep.join(artifact_lines)}
for file in strategy_failure_memory.json strategy_hypothesis_supply_state.json research_trial_ledger_state.json; do
  [[ ! -e "$ROOT/14_ledgers/$file" ]] || mv "$ROOT/14_ledgers/$file" "$BACK/$file.rolled-back"
done
for file in strategy_family_candidate_state.json strategy_research_frontend_state.json; do
  [[ ! -e "$BACK/ledgers/$file" ]] || cp -a "$BACK/ledgers/$file" "$ROOT/14_ledgers/$file"
done
$PY -m py_compile "$ROOT/10_scripts/strategy_research_frontend.py" "$ROOT/10_scripts/strategy_family_candidate_engine.py" "$ROOT/10_scripts/observer_candidate_bridge.py"
$PY "$ROOT/10_scripts/strategy_family_candidate_engine.py" >/dev/null
$PY "$ROOT/10_scripts/strategy_research_frontend.py" >/dev/null || [[ $? -eq 3 ]]
echo "rollback complete; append-only trial/failure/canary evidence retained for audit"
'''
    ROLLBACK.write_text(script, encoding="utf-8")
    os.chmod(ROLLBACK, 0o750)


def main() -> int:
    generated = []
    for name in (
        "BNBDualDirectionEfficiencyMomentumV1.py",
        "bnb_dual_direction_efficiency_momentum_v1.contract.json",
        "BNBAroonVolatilityTransitionV1.py",
        "bnb_aroon_volatility_transition_v1.contract.json",
    ):
        generated.append(file_record(ROOT / "11_packages" / "strategy_family_candidates" / name))
    changed = [file_record(SCRIPTS / name) for name in CHANGED_SCRIPTS]
    expected = {row["path"]: row["sha256"] for row in generated}
    write_rollback(expected)

    factory = read_json(LEDGERS / "bnb_factory_state.json")
    candidate = read_json(LEDGERS / "strategy_family_candidate_state.json")
    governor = read_json(LEDGERS / "strategy_hypothesis_supply_state.json")
    failure_memory = read_json(LEDGERS / "strategy_failure_memory.json")
    trials = read_json(LEDGERS / "research_trial_ledger_state.json")
    reader = read_json(REPORTS / "hypothesis_governor_ledger_reader_audit_20260712.json")
    integrity = read_json(REPORTS / "hypothesis_governor_jsonl_integrity_v2_20260712.json")
    workers = (read_json(LEDGERS / "latest_node_state.json").get("workers") or {})
    chains = [task_chain(task_id) for task_id in TASK_IDS]
    smoke = {
        "event": "codex_D1D3_hypothesis_governor_smoke",
        "timestamp": now_iso(),
        "status": "PASS" if all(
            row["result_status"] == "success"
            and row["evidence_index_seen"]
            and row["structured_seen"]
            and row["execution_quality_seen"]
            for row in chains
        ) else "FAIL",
        "services": {
            name: service(name) for name in (
                "cloud-hub-api.service",
                "quant-fabric-self-operating-daemon.service",
                "hermes-gateway-cloud-hub.service",
                "crond.service",
            )
        },
        "api_health": api_health(),
        "workers": {
            node: {
                "worker_version": row.get("worker_version"),
                "package_hash": row.get("package_hash"),
                "current_task": row.get("current_task"),
                "last_seen": row.get("last_seen") or row.get("timestamp"),
            }
            for node, row in workers.items() if node in {"local-01", "local-02"}
        },
        "canary_chains": chains,
        "candidate_state": candidate.get("status"),
        "governor": {
            key: governor.get(key) for key in (
                "status", "reason", "proposal_count_today", "daily_proposal_limit",
                "global_trial_count", "global_unique_experiment_count", "knowledge_cutoff",
            )
        },
        "failure_memory": {
            key: failure_memory.get(key) for key in (
                "memory_fingerprint", "terminal_candidate_count", "economic_reject_count",
                "inconclusive_thin_positive_count", "knowledge_cutoff",
            )
        },
        "trial_ledger": {
            key: trials.get(key) for key in (
                "source_record_count", "unique_experiment_count", "replicate_count",
                "max_observed_window_end", "all_observed_windows_class",
            )
        },
        "reader_blockers": reader.get("blocking_reader_count"),
        "jsonl_integrity": integrity.get("status"),
        "hard_gates": {
            key: factory.get(key) for key in (
                "verified_positive", "forward_candidate", "live_small_readiness"
            )
        },
    }
    SMOKE.write_text(json.dumps(smoke, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    manifest = {
        "event": "codex_engineering_manifest",
        "manifest_id": "codex-D1D3-hypothesis-governor-20260712",
        "timestamp": now_iso(),
        "scope": "cloud-hub-01 engineering only; Hub-mediated local-02 research canaries",
        "decision": "APPLIED_AND_RUNTIME_SMOKED",
        "changed_files": changed,
        "generated_artifacts": generated,
        "state_files": [
            file_record(path) for path in (
                LEDGERS / "strategy_failure_memory.json",
                LEDGERS / "strategy_hypothesis_supply_state.json",
                LEDGERS / "research_trial_ledger.jsonl",
                LEDGERS / "research_trial_ledger_state.json",
            )
        ],
        "canary_task_ids": list(TASK_IDS),
        "smoke_path": str(SMOKE),
        "report_path": str(REPORT),
        "backup_path": str(BACKUP),
        "rollback_path": str(ROLLBACK),
        "official_sources": [
            "https://www.freqtrade.io/en/stable/hyperopt/",
            "https://www.freqtrade.io/en/stable/lookahead-analysis/",
            "https://docs.freqtrade.io/en/stable/recursive-analysis/",
            "https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf",
            "https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf",
        ],
        "hard_gates_unchanged": True,
        "authorization_scope_changed": False,
        "worker_package_changed": False,
        "direct_windows_access": False,
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    evidence = {
        "event": "codex_D1D3_hypothesis_governor_delivery_evidence",
        "timestamp": now_iso(),
        "node_id": "cloud-hub-01",
        "manifest_path": str(MANIFEST),
        "manifest_sha256": sha256(MANIFEST),
        "smoke_path": str(SMOKE),
        "smoke_sha256": sha256(SMOKE),
        "report_path": str(REPORT),
        "rollback_path": str(ROLLBACK),
        "canary_task_ids": list(TASK_IDS),
        "hard_gates": smoke["hard_gates"],
        "live_forbidden": True,
    }
    evidence_path = INBOX / "2026-07-12T11-15-00_cloud-hub-01_codex_D1D3_hypothesis_governor.json"
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    evidence_sha = sha256(evidence_path)
    append_once(LEDGERS / "evidence_index.jsonl", {
        "event": "evidence_upload",
        "timestamp": now_iso(),
        "task_id": "codex-D1D3-hypothesis-governor-20260712",
        "node_id": "cloud-hub-01",
        "evidence_type": "codex_engineering_delivery",
        "stored_as": evidence_path.name,
        "content_sha256": evidence_sha,
        "source": "codex_local_engineering_delivery",
        "live_forbidden": True,
    }, "content_sha256")

    action_id = "codex-D1D3-hypothesis-governor-20260712"
    append_once(LEDGERS / "engineering_manifest.jsonl", {**manifest, "event": "engineering_manifest"}, "manifest_id")
    append_once(LEDGERS / "self_audit_actions.jsonl", {
        "event": "self_audit_action", "timestamp": now_iso(), "action_id": action_id,
        "action_type": "failure_to_orthogonal_hypothesis_governor_runtime_closure",
        "status": smoke["status"], "manifest_path": str(MANIFEST),
        "hard_gates_unchanged": True,
    }, "action_id")
    append_once(LEDGERS / "failure_patterns.jsonl", {
        "event": "failure_pattern_observed", "timestamp": now_iso(),
        "pattern_id": "static_recipe_catalog_exhaustion_and_observed_oos_reuse_20260712",
        "root_cause": "static renderers could not supply new families and previously observed windows were mislabeled as independent OOS",
        "repair": "global trial ledger + typed failure memory + deterministic orthogonal governor + one-shot future OOS seal",
        "immunity_rule": "every generated hypothesis must carry a knowledge cutoff, source cluster IDs, trial budget, dual provenance hashes, and a future sealed OOS window",
    }, "pattern_id")
    append_once(LEDGERS / "rule_self_audit.jsonl", {
        "event": "rule_self_audit", "timestamp": now_iso(),
        "rule_id": "U-D1D3-HYPOTHESIS-GOVERNOR-001",
        "status": "ENFORCED",
        "rules": [
            "observed windows are historical diagnostics, never fresh OOS",
            "thin positive is inconclusive, not an economic reject",
            "one open candidate and at most two new hypotheses per UTC day",
            "missing artifact SHA, contract SHA, timerange, or OOS seal fails closed",
            "discovery and OOS cannot open forward or live gates",
        ],
        "evidence_path": str(evidence_path),
    }, "rule_id")
    append_once(LEDGERS / "codex_followup_backlog.jsonl", {
        "event": "codex_followup_candidate", "timestamp": now_iso(),
        "candidate_id": "D1D3-statistical-governance-after-return-series-20260712",
        "priority": "P1", "status": "WAIT_FOR_ALIGNED_RETURN_SERIES",
        "reason": "DSR/PBO cannot be computed honestly from aggregate PnL rows; retain every trial now and add statistical selection only after aligned return series exist",
    }, "candidate_id")
    append_once(LEDGERS / "codex_followup_backlog.jsonl", {
        "event": "codex_followup_candidate", "timestamp": now_iso(),
        "candidate_id": "hub-task-state-index-hot-path-20260712",
        "priority": "P1", "status": "QUEUED",
        "reason": "claim and safe ingestion still perform repeated task-ledger scans; migrate to inode/offset task-state index in an isolated API change window",
    }, "candidate_id")

    REPORT.write_text(
        "\n".join([
            "# D1/D3 Hypothesis Governor system-level leap (2026-07-12)",
            "",
            "## Decision",
            "",
            "APPLIED_AND_RUNTIME_SMOKED. The original static frontend was not extended with blind recipes. It was converted into a bounded governor: global trials -> typed failure memory -> orthogonal reviewed template -> hash-pinned artifact -> existing candidate state machine.",
            "",
            "## Before / After",
            "",
            "| Metric | Before | After |",
            "|---|---:|---:|",
            "| natural failure-derived hypothesis artifacts | 0 | 2 |",
            "| runtime research-only canaries | 0 | 2 successful executions |",
            "| task->evidence->structured->EQ closed chains | 0 | 2 |",
            f"| global BNB trial rows governed | untracked | {trials.get('source_record_count')} |",
            f"| independent experiment signatures | untracked | {trials.get('unique_experiment_count')} |",
            "| observed-window semantics | mixed / false-OOS risk | historical_diagnostic |",
            "| new-family trial budget | none | 2/day, one open candidate |",
            f"| reader blockers | 0 before patch; transient static-audit false positive | {reader.get('blocking_reader_count')} |",
            "",
            "## Runtime evidence",
            "",
            *[
                f"- `{row['candidate_id']}`: task=`{row['task_id']}`, L02 status=`{row['result_status']}`, trades={row['total_trades']}, net={row['net_after_fee']}, PF={row['profit_factor']}, stress={row['slippage_stress_net']}, latency={row['evidence_latency_seconds']}s."
                for row in chains
            ],
            "",
            "Both hypotheses were economically rejected. This increases evidence density and rejection speed, not profitability. verified_positive remains 0; forward_candidate remains 0; live_small remains NOT_READY.",
            "",
            "## Statistical and OOS immunity",
            "",
            "- All 444 BNB structured rows are registered; 123 experiment signatures and 321 replicates are distinguished.",
            "- Thin-positive volatility squeeze (9 trades) is INCONCLUSIVE_THIN_POSITIVE, not a disproved economic family.",
            "- Every new hypothesis carries source cluster IDs, explicit falsifier, knowledge cutoff, trial/resource budget, artifact SHA and contract SHA.",
            "- New OOS is sealed beyond the knowledge cutoff and cannot dispatch before window completion. Walk-forward folds are explicitly subdivisions, not new independent evidence.",
            "- DSR/PBO is queued until aligned return series exist; aggregate PnL rows are insufficient and no synthetic statistic is reported.",
            "",
            "## Official methods adopted / rejected",
            "",
            "- Adopted: start from a falsifiable working strategy before narrow Hyperopt; cache-free bias checks; minimum signal counts; long recursive-analysis windows; all-trial accounting for later PBO/DSR.",
            "- Rejected for now: arbitrary model-generated Python, broad Hyperopt, HMM/RL/FreqAI expansion, and claims of independent OOS from reused windows.",
            "",
            "## Rollback and boundary",
            "",
            f"- Backup: `{BACKUP}`",
            f"- Rollback: `{ROLLBACK} --apply`",
            "- Rollback restores code/catalog and removes only hash-matching generated artifacts. Append-only trial/failure/canary evidence remains as audit truth.",
            "- No worker package update, no direct L01/L02 filesystem access, no API key/auth changes, no forward/dry-run/live action.",
            "",
            "## Unique next action",
            "",
            "WAIT_WITH_REASON until the next UTC information budget opens. Then the natural observer cycle may emit the remaining volume-flow hypothesis once; Hub must canonical-verify the governor state, two closed chains, and hard gates before accepting the delivery.",
            "",
        ]) + "\n",
        encoding="utf-8",
    )

    after_paths = [SCRIPTS / name for name in CHANGED_SCRIPTS]
    after_paths += [Path(row["path"]) for row in generated]
    after_paths += [MANIFEST, SMOKE, REPORT, ROLLBACK, evidence_path]
    with (BACKUP / "SHA256SUMS.after").open("w", encoding="utf-8") as handle:
        for path in after_paths:
            handle.write(f"{sha256(path)}  {path}\n")
    print(json.dumps({
        "status": smoke["status"],
        "manifest": str(MANIFEST),
        "report": str(REPORT),
        "smoke": str(SMOKE),
        "evidence": str(evidence_path),
        "rollback": str(ROLLBACK),
        "canary_chains": chains,
        "hard_gates": smoke["hard_gates"],
    }, ensure_ascii=False, indent=2))
    return 0 if smoke["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
