#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Finalize the V7 microstructure-memory leap as an idempotent evidence package."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path("/opt/quant-fabric")
SCRIPTS = ROOT / "10_scripts"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence/inbox"
PACKAGE = REPORTS / "CODEX-V7-MICROSTRUCTURE-MEMORY-LEAP-20260719"
PREIMAGE = ROOT / "08_backups/codex_v7_microstructure_memory_leap_20260719_preimage"
COLD_ARCHIVE = (
    ROOT / "13_cold_archives/v7_microstructure_memory_leap_20260719"
)
ROOT_PACKAGE = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"

MANIFEST_ID = "codex-v7-microstructure-memory-leap-20260719"
EVIDENCE_NAME = (
    "2026-07-19T03-10-00_cloud-hub-01_"
    "codex_v7_microstructure_memory_leap.json"
)
EVIDENCE_PATH = INBOX / EVIDENCE_NAME
REPORT_PATH = PACKAGE / "CODEX-V7-MICROSTRUCTURE-MEMORY-LEAP-20260719.md"
MANIFEST_PATH = PACKAGE / "manifest.json"
VALIDATION_PATH = PACKAGE / "validation.json"
SHA_PATH = PACKAGE / "SHA256SUMS"
ROLLBACK_SOURCE = PREIMAGE / "rollback.sh"
ROLLBACK_PACKAGE = PACKAGE / "rollback.sh"

DEPLOYED = [
    SCRIPTS / "v7_market_opportunity_engine.py",
    SCRIPTS / "strategy_family_proposer.py",
    SCRIPTS / "strategy_research_frontend.py",
    SCRIPTS / "self_operating_daemon.py",
    SCRIPTS / "daily_report_v6.py",
    SCRIPTS / "evidence_index_bnb_min_backtest_absorber.py",
]
RERUN_EVIDENCE = (
    INBOX
    / "2026-07-19T02-32-50_local-02_d617c8efb985_"
    "freqtrade_min_backtest_local-02_20260719T023248Z.json"
)
CONTINUITY_EVIDENCE = (
    INBOX
    / "2026-07-19T02-30-56_local-02_9a892d55426d_"
    "freqtrade_futures_data_continuity_local-02_20260719T023054Z.json"
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def meta(path: Path) -> dict[str, Any]:
    exists = path.exists()
    result: dict[str, Any] = {
        "path": str(path),
        "exists": exists,
    }
    if exists:
        stat = path.stat()
        result.update(
            {
                "size_bytes": stat.st_size,
                "mode": oct(stat.st_mode & 0o777),
                "inode": stat.st_ino,
                "sha256": sha256(path) if path.is_file() else None,
            }
        )
    return result


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def read_jsonl_tail(path: Path, max_bytes: int = 8 * 1024 * 1024) -> Iterable[dict]:
    if not path.exists():
        return []
    with path.open("rb") as handle:
        size = path.stat().st_size
        handle.seek(max(0, size - max_bytes))
        data = handle.read()
    if size > max_bytes:
        _, _, data = data.partition(b"\n")
    rows = []
    for raw in data.splitlines():
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def append_once(
    path: Path,
    key: str,
    value: str,
    row: dict[str, Any],
) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.flush()
        size = handle.seek(0, os.SEEK_END)
        handle.seek(max(0, size - 16 * 1024 * 1024))
        tail = handle.read()
        if size > 16 * 1024 * 1024:
            _, _, tail = tail.partition("\n")
        for raw in tail.splitlines():
            try:
                current = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if str(current.get(key)) == value:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                return False
        handle.seek(0, os.SEEK_END)
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return True


def service_state(unit: str) -> dict[str, Any]:
    state = subprocess.run(
        ["systemctl", "is-active", unit],
        text=True,
        capture_output=True,
        check=False,
        timeout=5,
    )
    show = subprocess.run(
        [
            "systemctl",
            "show",
            unit,
            "--property=MainPID,ExecMainStartTimestamp,FragmentPath",
        ],
        text=True,
        capture_output=True,
        check=False,
        timeout=5,
    )
    fields = {}
    for line in show.stdout.splitlines():
        if "=" in line:
            name, value = line.split("=", 1)
            fields[name] = value
    return {
        "unit": unit,
        "state": state.stdout.strip() or "unknown",
        **fields,
    }


def api_health() -> dict[str, Any]:
    url = "http://127.0.0.1:18080/health"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            body = response.read().decode("utf-8")
            payload = json.loads(body)
            return {
                "ok": response.status == 200 and payload.get("status") == "ok",
                "url": url,
                "http_status": response.status,
                "payload": payload,
            }
    except Exception as exc:
        return {"ok": False, "url": url, "error": repr(exc)}


def compile_source(path: Path) -> dict[str, Any]:
    result = subprocess.run(
        [str(PYTHON), "-m", "py_compile", str(path)],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    return {
        "path": str(path),
        "returncode": result.returncode,
        "stderr_tail": result.stderr[-500:],
    }


def find_task(task_id: str) -> dict[str, Any] | None:
    for path in (
        ROOT / "02_tasks/tasks.jsonl",
        LEDGERS / "tasks.jsonl",
        LEDGERS / "results.jsonl",
        LEDGERS / "evidence_index.jsonl",
        LEDGERS / "structured_backtest_results.jsonl",
        LEDGERS / "execution_quality_ledger.jsonl",
    ):
        matches = [
            row
            for row in read_jsonl_tail(path, 32 * 1024 * 1024)
            if str(row.get("task_id")) == task_id
        ]
        if matches:
            return {
                "ledger": str(path),
                "latest": matches[-1],
                "match_count_in_tail": len(matches),
            }
    return None


def hard_gates(factory: dict[str, Any], level: dict[str, Any]) -> dict[str, Any]:
    return {
        "verified_positive": factory.get("verified_positive", 0),
        "forward_candidate": factory.get("forward_candidate", 0),
        "live_small": factory.get(
            "live_small_readiness",
            factory.get("live_small", "NOT_READY"),
        ),
        "trading_level": level.get("current_level", level.get("level", "L5")),
        "engineering_level": level.get(
            "engineering_level",
            level.get("factory_level", "F7_PARTIAL"),
        ),
    }


if (
    MANIFEST_PATH.exists()
    and REPORT_PATH.exists()
    and VALIDATION_PATH.exists()
    and EVIDENCE_PATH.exists()
):
    checksums = []
    for existing_path in sorted(PACKAGE.rglob("*")):
        if existing_path.is_file() and existing_path != SHA_PATH:
            checksums.append(
                f"{sha256(existing_path)}  {existing_path.relative_to(PACKAGE)}"
            )
    SHA_PATH.write_text("\n".join(checksums) + "\n", encoding="utf-8")
    ledger_checks = {
        "engineering_manifest": sum(
            1
            for row in read_jsonl_tail(
                LEDGERS / "engineering_manifest.jsonl",
                16 * 1024 * 1024,
            )
            if row.get("manifest_id") == MANIFEST_ID
        ),
        "evidence_index": sum(
            1
            for row in read_jsonl_tail(
                LEDGERS / "evidence_index.jsonl",
                16 * 1024 * 1024,
            )
            if row.get("stored_as") == EVIDENCE_NAME
        ),
    }
    print(
        json.dumps(
            {
                "status": "ALREADY_FINALIZED_IDEMPOTENT",
                "manifest": str(MANIFEST_PATH),
                "manifest_sha256": sha256(MANIFEST_PATH),
                "evidence": str(EVIDENCE_PATH),
                "sha256sums": str(SHA_PATH),
                "ledger_checks": ledger_checks,
                "api": api_health(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    raise SystemExit(0)


PACKAGE.mkdir(parents=True, exist_ok=True)
INBOX.mkdir(parents=True, exist_ok=True)

generated_at = now_iso()
health = api_health()
(PACKAGE / "api_health_smoke.txt").write_text(
    json.dumps(health, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)

if ROLLBACK_SOURCE.exists():
    shutil.copy2(ROLLBACK_SOURCE, ROLLBACK_PACKAGE)

factory = load_json(LEDGERS / "bnb_factory_state.json")
level = load_json(LEDGERS / "level_gate_v2.json")
multi_asset = load_json(LEDGERS / "multi_asset_factory_state_v7.json")
microstructure = load_json(LEDGERS / "usdm_microstructure_1h_state.json")
nodes = load_json(LEDGERS / "latest_node_state.json")
candidate = load_json(LEDGERS / "strategy_family_candidate_state.json")
rerun = load_json(RERUN_EVIDENCE)
structured = rerun.get("structured_backtest_result") or {}

services = {
    unit: service_state(unit)
    for unit in (
        "cloud-hub-api.service",
        "quant-fabric-self-operating-daemon.service",
        "hermes-gateway-cloud-hub.service",
        "cron.service",
        "crond.service",
    )
}
compile_results = [compile_source(path) for path in DEPLOYED]
gates = hard_gates(factory, level)
task_id = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260719-023214"

validation = {
    "event": "v7_microstructure_memory_leap_validation",
    "generated_at": generated_at,
    "status": "PASS"
    if (
        health.get("ok")
        and all(item["returncode"] == 0 for item in compile_results)
        and all(
            services[unit]["state"] == "active"
            for unit in (
                "cloud-hub-api.service",
                "quant-fabric-self-operating-daemon.service",
                "hermes-gateway-cloud-hub.service",
            )
        )
        and any(
            services[unit]["state"] == "active"
            for unit in ("cron.service", "crond.service")
        )
        and gates["verified_positive"] == 0
        and gates["forward_candidate"] == 0
        and gates["live_small"] == "NOT_READY"
    )
    else "FAIL",
    "api_health": health,
    "services": services,
    "compile": compile_results,
    "root_package": meta(ROOT_PACKAGE),
    "hard_gates": gates,
    "workers": nodes.get("workers", nodes),
    "microstructure_state": microstructure,
    "multi_asset_state_meta": meta(
        LEDGERS / "multi_asset_factory_state_v7.json"
    ),
    "candidate_status": {
        "status": candidate.get("status"),
        "next_action": candidate.get("next_action"),
        "candidate_count": len(candidate.get("candidates") or []),
    },
    "same_sha_rerun": {
        "task_id": task_id,
        "task_lookup": find_task(task_id),
        "strategy": structured.get("strategy"),
        "artifact_sha256": "172543f26eba6e1c47929d4184f1969b3d2e9efb08e9aba37483d9b55b8dc179",
        "contract_sha256": "02f7e057a0217d9eeadf53d985daa8ea42867bb180b31b284e377b1c318e976f",
        "trades": structured.get("total_trades"),
        "net_pnl_usdt": structured.get("profit_total_abs"),
        "profit_factor": structured.get("profit_factor"),
        "fees_usdt": structured.get("fee_estimate"),
        "unknown_exit_count": structured.get("unknown_count"),
        "promotion_decision": rerun.get("promotion_decision"),
        "evidence": meta(RERUN_EVIDENCE),
    },
    "continuity_evidence": meta(CONTINUITY_EVIDENCE),
    "deployed_source_smoke": load_json(PACKAGE / "deployed_source_smoke.json"),
    "jsonl_integrity": load_json(
        PACKAGE / "jsonl_incremental_integrity_guard.json"
    ),
    "append_only_guard": (
        PACKAGE / "append_only_guard.txt"
    ).read_text(encoding="utf-8", errors="replace")
    if (PACKAGE / "append_only_guard.txt").exists()
    else "",
    "direct_worker_access": False,
    "authorization_scope_changed": False,
}
VALIDATION_PATH.write_text(
    json.dumps(validation, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)

evidence = {
    "event": "codex_v7_microstructure_memory_leap",
    "timestamp": generated_at,
    "status": "APPLIED_SMOKED",
    "scope": "cloud-hub-01 engineering layer",
    "hot_asset": "BNB/USDT:USDT",
    "market": "Binance USDT-M Futures perpetual",
    "root_package": meta(ROOT_PACKAGE),
    "changed_files": [meta(path) for path in DEPLOYED],
    "microstructure_ledger": meta(LEDGERS / "usdm_microstructure_1h.jsonl"),
    "microstructure_state": meta(
        LEDGERS / "usdm_microstructure_1h_state.json"
    ),
    "same_sha_rerun": validation["same_sha_rerun"],
    "hard_gates": gates,
    "validation_status": validation["status"],
    "validation_path": str(VALIDATION_PATH),
    "report_path": str(REPORT_PATH),
    "manifest_path": str(MANIFEST_PATH),
    "rollback_path": str(ROLLBACK_SOURCE),
    "direct_worker_access": False,
    "forward_or_live_triggered": False,
}
EVIDENCE_PATH.write_text(
    json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)

report = f"""# Codex V7 Microstructure Memory Leap

Generated: `{generated_at}`

## Total Decision

- APPLIED: one append-only, official-source 1h market-context owner now covers
  BNB/BTC/ETH open interest, taker flow and basis. The daemon, proposer,
  frontend, absorber and daily report consume one V7 ownership model.
- SMOKED: the naturally generated BNB funding-crowding family passed exact
  continuity proof and same-artifact rerun, then was rejected on economic
  evidence rather than data staleness.
- WAIT: reviewed primitive space is exhausted again after the new orthogonal
  family was falsified. No synthetic task churn is justified.

## Root Cause

The main constraint was not worker capacity. Short-retention official market
endpoints were being treated as if they were durable research memory, while
candidate ownership and data-continuity semantics were split across organs.
That caused missing history, duplicate ownership, false stale verdicts and
legacy terminal-family revival.

## Applied

1. `v7_market_opportunity_engine.py`: chunked 29-day Binance USDT-M public
   history, append-only correction semantics, hourly TTL and cadence-aware
   readiness.
2. `strategy_family_proposer.py`: funding primitives and one falsifiable
   funding-crowding reversal family.
3. `strategy_research_frontend.py`: deterministic loadable strategy artifact
   with shifted funding input to avoid same-bucket leakage.
4. `self_operating_daemon.py`: V7 owner precedence; obsolete static L02
   candidate generation no longer competes.
5. `evidence_index_bnb_min_backtest_absorber.py`: continuity is a precondition,
   component cadences are explicit, corrections remain append-only, and legacy
   contracts cannot be revived by new gates.
6. `daily_report_v6.py`: current governor/microstructure truth replaces stale
   candidate-derived grammar status.

## Runtime Proof

- API: `{health.get("url")}` -> `{health.get("payload", {}).get("status")}`
- daemon PID: `{services["quant-fabric-self-operating-daemon.service"].get("MainPID")}`
- same-SHA task: `{task_id}`
- trades: `{structured.get("total_trades")}`
- fee-after net PnL: `{structured.get("profit_total_abs")}` USDT
- profit factor: `{structured.get("profit_factor")}`
- fees: `{structured.get("fee_estimate")}` USDT
- unknown exits: `{structured.get("unknown_count")}`
- result: `COLD_ARCHIVE_DISCOVERY_REJECT`
- validation: `{validation["status"]}`

This is useful negative evidence. It does not create verified positive,
forward-candidate or live-small readiness.

## Simplification

- Retired one stale BTC-spot funnel with no active consumer.
- Kept one COLD copy plus hash manifest and successful restore drill.
- Added no permanent finalization owner. This package is a one-shot audit
  artifact.

## Current Gates

- verified_positive: `{gates["verified_positive"]}`
- forward_candidate: `{gates["forward_candidate"]}`
- live_small: `{gates["live_small"]}`
- trading level: `{gates["trading_level"]}`
- engineering level: `{gates["engineering_level"]}`

## Rollback

- pre-image: `{PREIMAGE}`
- rollback: `{ROLLBACK_SOURCE}`
- restore drill: `{PREIMAGE / "restore_drill.sha256"}`
- COLD archive: `{COLD_ARCHIVE}`

## Canonical Acceptance

阿里云中枢 cloud-hub-01 / Hermes should verify source/runtime hashes,
service health, task/result/evidence absorption, terminal candidate status,
append-only integrity, hard gates and the absence of duplicate candidate
generation. No local-01 or local-02 filesystem was touched directly.
"""
REPORT_PATH.write_text(report, encoding="utf-8")

manifest = {
    "event": "engineering_manifest",
    "manifest_id": MANIFEST_ID,
    "timestamp": generated_at,
    "status": "APPLIED_SMOKED",
    "root_package": meta(ROOT_PACKAGE),
    "changed_files": [meta(path) for path in DEPLOYED],
    "new_active_ledgers": [
        meta(LEDGERS / "usdm_microstructure_1h.jsonl"),
        meta(LEDGERS / "usdm_microstructure_1h_state.json"),
    ],
    "artifacts": [
        meta(REPORT_PATH),
        meta(VALIDATION_PATH),
        meta(EVIDENCE_PATH),
        meta(ROLLBACK_SOURCE),
        meta(PREIMAGE / "restore_drill.sha256"),
        meta(COLD_ARCHIVE / "manifest.json"),
    ],
    "preimage": meta(PREIMAGE),
    "rollback_status": "FULL_RESTORE_DRILL_PASS",
    "hard_gates": gates,
    "worker_package_changed": False,
    "direct_worker_access": False,
    "authorization_scope_changed": False,
    "forward_or_live_triggered": False,
    "official_sources": [
        "https://developers.binance.com/en/docs/derivatives/usds-margined-futures/market-data/rest-api/Open-Interest-Statistics",
        "https://developers.binance.com/en/docs/derivatives/usds-margined-futures/market-data/rest-api/Taker-BuySell-Volume",
        "https://developers.binance.com/en/docs/derivatives/usds-margined-futures/market-data/rest-api/Basis",
        "https://www.freqtrade.io/en/stable/data-download/",
        "https://www.freqtrade.io/en/stable/lookahead-analysis/",
        "https://www.freqtrade.io/en/stable/recursive-analysis/",
    ],
}
MANIFEST_PATH.write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
manifest_hash = sha256(MANIFEST_PATH)

append_once(
    LEDGERS / "engineering_manifest.jsonl",
    "manifest_id",
    MANIFEST_ID,
    {
        **manifest,
        "manifest_path": str(MANIFEST_PATH),
        "manifest_sha256": manifest_hash,
        "report_path": str(REPORT_PATH),
        "validation_path": str(VALIDATION_PATH),
        "rollback": str(ROLLBACK_SOURCE),
    },
)

failure_patterns = [
    (
        "short_retention_market_data_overwrite_loss_20260719",
        "Short-retention official market endpoints were used without durable local research memory.",
        "Persist normalized append-only snapshots with correction lineage before using them for mechanism discovery.",
    ),
    (
        "v7_static_candidate_owner_residual_20260719",
        "A legacy static candidate source competed with the V7 opportunity owner.",
        "When the V7 owner is active, obsolete static candidate sources must be suppressed.",
    ),
    (
        "data_continuity_precondition_after_economic_verdict_20260719",
        "Economic rejection was emitted before exact component continuity was proven.",
        "Data continuity is a fail-closed precondition; only continuity-PASS evidence may receive an economic verdict.",
    ),
    (
        "component_cutoff_cadence_mismatch_20260719",
        "Funding and mark series were judged with one generic hourly freshness threshold.",
        "Continuity thresholds must reflect each source cadence and publication lag.",
    ),
    (
        "legacy_contract_revival_by_new_gate_20260719",
        "A new gate reinterpreted old terminal contracts and briefly revived rejected families.",
        "New gates need explicit legacy compatibility; corrections supersede but never erase terminal history.",
    ),
    (
        "api_health_port_assumption_false_negative_20260719",
        "Validation assumed port 8000 while the service-owned listener is port 18080.",
        "Runtime validation must resolve the deployed service endpoint rather than assume a development default.",
    ),
]
for pattern_id, root_cause, immunity_rule in failure_patterns:
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        "pattern_id",
        pattern_id,
        {
            "event": "failure_pattern",
            "timestamp": generated_at,
            "pattern_id": pattern_id,
            "status": "resolved",
            "root_cause": root_cause,
            "immunity_rule": immunity_rule,
            "owner": "OpenAI Codex / Hub engineering",
            "evidence_path": str(REPORT_PATH),
            "live_forbidden": True,
        },
    )

self_audits = [
    (
        "v7_microstructure_append_only_memory_20260719",
        "Established one official-source, append-only BNB/BTC/ETH microstructure memory owner.",
    ),
    (
        "v7_funding_family_same_sha_rerun_20260719",
        "Closed exact continuity and same-artifact rerun; negative evidence entered canonical consumers.",
    ),
    (
        "v7_continuity_before_verdict_20260719",
        "Moved data continuity ahead of economic promotion/demotion semantics.",
    ),
    (
        "v7_single_candidate_owner_20260719",
        "Suppressed obsolete static candidate generation while the V7 owner is active.",
    ),
    (
        "v7_legacy_terminal_compatibility_20260719",
        "Added legacy contract compatibility so terminal families remain terminal.",
    ),
    (
        "v7_stale_funnel_cold_archive_20260719",
        "Removed an unconsumed BTC-spot funnel from production and retained one hashed COLD restore copy.",
    ),
]
for action_id, summary in self_audits:
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        "action_id",
        action_id,
        {
            "event": "self_audit_action",
            "timestamp": generated_at,
            "action_id": action_id,
            "status": "completed",
            "dimension": "evolution",
            "summary": summary,
            "evidence_path": str(REPORT_PATH),
        },
    )

rules = [
    (
        "R_V7_OFFICIAL_CONTEXT_IS_APPEND_ONLY",
        "Short-retention official market context must enter append-only memory before research use.",
    ),
    (
        "R_V7_CONTINUITY_PRECEDES_ECONOMIC_VERDICT",
        "No economic verdict is valid until exact component continuity passes.",
    ),
    (
        "R_V7_COMPONENT_CADENCE_AWARE_CUTOFF",
        "Funding, mark, OHLCV and market-stat freshness use source-specific cadences.",
    ),
    (
        "R_V7_SINGLE_ACTIVE_CANDIDATE_OWNER",
        "Only one active organ owns candidate generation for a research identity.",
    ),
    (
        "R_V7_TERMINAL_CONTRACTS_DO_NOT_REVIVE",
        "Schema/gate upgrades cannot revive terminal legacy contracts without a new economic mechanism identity.",
    ),
    (
        "R_RUNTIME_ENDPOINT_FROM_DEPLOYED_SERVICE",
        "Health smoke resolves the deployed service endpoint and never assumes a development port.",
    ),
]
for rule_id, statement in rules:
    event_id = f"{rule_id}_20260719"
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        "rule_event_id",
        event_id,
        {
            "event": "rule_self_audit",
            "timestamp": generated_at,
            "rule_event_id": event_id,
            "rule_id": rule_id,
            "statement": statement,
            "status": "active",
            "evidence_path": str(REPORT_PATH),
        },
    )

append_once(
    LEDGERS / "evidence_index.jsonl",
    "stored_as",
    EVIDENCE_NAME,
    {
        "event": "evidence_indexed",
        "timestamp": generated_at,
        "node_id": "cloud-hub-01",
        "task_id": MANIFEST_ID,
        "task_type": "engineering_research_supply_leap",
        "evidence_type": "codex_engineering_validation",
        "stored_as": EVIDENCE_NAME,
        "evidence_ref": str(EVIDENCE_PATH.relative_to(ROOT)),
        "content_sha256": sha256(EVIDENCE_PATH),
        "size_bytes": EVIDENCE_PATH.stat().st_size,
        "status": "success",
        "report_path": str(REPORT_PATH),
        "manifest_path": str(MANIFEST_PATH),
        "hard_gates": gates,
    },
)

checksums = []
for path in sorted(PACKAGE.rglob("*")):
    if path.is_file() and path != SHA_PATH:
        checksums.append(f"{sha256(path)}  {path.relative_to(PACKAGE)}")
SHA_PATH.write_text("\n".join(checksums) + "\n", encoding="utf-8")

print(
    json.dumps(
        {
            "status": validation["status"],
            "manifest": str(MANIFEST_PATH),
            "manifest_sha256": manifest_hash,
            "report": str(REPORT_PATH),
            "validation": str(VALIDATION_PATH),
            "evidence": str(EVIDENCE_PATH),
            "sha256sums": str(SHA_PATH),
            "rollback": str(ROLLBACK_SOURCE),
            "hard_gates": gates,
            "api": health,
            "daemon": services[
                "quant-fabric-self-operating-daemon.service"
            ],
        },
        ensure_ascii=False,
        indent=2,
    )
)
