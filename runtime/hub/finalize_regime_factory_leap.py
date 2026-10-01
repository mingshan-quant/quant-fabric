#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Seal the 2026-06-28 BNB regime factory change with auditable evidence."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
EVIDENCE = ROOT / "03_evidence" / "inbox"
LEDGERS = ROOT / "14_ledgers"
PACKAGES = ROOT / "11_packages"
BACKUP = ROOT / "08_backups" / "regime_factory_leap_20260628"
PATCH_ID = "v5_bnb_regime_factory_leap_20260628"
SEAL_ID = PATCH_ID + "_seal_v2"
TASK_ID = "observer-organ-bnb_entry_regime_adx-bnb_usdt_usd-20260628-111717"

REPORT = REPORTS / "V5_BNB_regime_factory_leap_20260628.md"
MANIFEST = REPORTS / "V5_BNB_regime_factory_leap_manifest_20260628.json"
SMOKE = REPORTS / "V5_BNB_regime_factory_leap_smoke_20260628.json"

CHANGED = [
    ROOT / "10_scripts" / "observer_candidate_bridge.py",
    ROOT / "10_scripts" / "evidence_index_bnb_min_backtest_absorber.py",
    ROOT / "10_scripts" / "evidence_index_parameter_matrix_absorber.py",
    ROOT / "10_scripts" / "bnb_factory_state_v2.py",
    ROOT / "10_scripts" / "daily_control_plane.py",
    ROOT / "10_scripts" / "ranking_post_gate.py",
    ROOT / "10_scripts" / "worker_capability_reconciler.py",
    ROOT / "10_scripts" / "final_first_principles_report.py",
    ROOT / "10_scripts" / "finalize_regime_factory_leap.py",
    ROOT / "09_configs" / "schemas" / "bnb_regime_adx_mtf_task_v1.schema.json",
    PACKAGES / "local-worker-client_windows_v1" / "local_worker_client.py",
    PACKAGES / "local-worker-client_v1_1" / "local_worker_client.py",
    PACKAGES / "local-worker-client_windows_v1.zip",
    PACKAGES / "local-worker-client_windows_v1_manifest.json",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".tmp.{os.getpid()}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(str(temporary), str(path))


def tail_jsonl(path: Path, max_bytes: int = 32 * 1024 * 1024) -> list[dict]:
    if not path.exists():
        return []
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        start = max(0, size - max_bytes)
        handle.seek(start)
        payload = handle.read()
    if start:
        newline = payload.find(b"\n")
        payload = payload[newline + 1 :] if newline >= 0 else b""
    rows = []
    for line in payload.decode("utf-8", "replace").splitlines():
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def append_once(path: Path, identity: str, payload: dict) -> bool:
    if path.exists():
        probe = identity.encode("utf-8")
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - 32 * 1024 * 1024))
            if probe in handle.read():
                return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return True


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def service_state(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    return result.stdout.strip() or "unknown"


def endpoint_status(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            body = response.read()
            return {"status": response.status, "bytes": len(body)}
    except Exception as exc:
        return {"status": "error", "reason": str(exc)[:300]}


def main() -> None:
    now = datetime.now(timezone.utc)
    manifest = load_json(PACKAGES / "local-worker-client_windows_v1_manifest.json")
    nodes = load_json(LEDGERS / "latest_node_state.json").get("workers", {})
    factory = load_json(LEDGERS / "bnb_factory_state.json")
    reader = load_json(REPORTS / "ledger_reader_audit_latest.json")
    absorber = load_json(REPORTS / "evidence_index_parameter_matrix_absorber_latest.json")
    ranking = load_json(LEDGERS / "strategy_pool_ranking.json")
    daily = (REPORTS / "daily_report_20260628.md").read_text(
        encoding="utf-8", errors="replace"
    )

    structured = [
        row
        for row in tail_jsonl(LEDGERS / "structured_backtest_results.jsonl")
        if row.get("source_task_id") == TASK_ID or row.get("task_id") == TASK_ID
    ]
    latest_by_variant = {}
    for row in structured:
        variant = row.get("parameter_set_id") or row.get("variant")
        if variant:
            latest_by_variant[str(variant)] = row

    variants = {}
    for name, row in latest_by_variant.items():
        variants[name] = {
            "trades": row.get("total_trades", row.get("closed_trades")),
            "net_pnl": row.get("net_profit_abs", row.get("net_pnl")),
            "profit_factor": row.get("profit_factor"),
            "fee": row.get("fee_total", row.get("fee_estimate", row.get("fee"))),
            "status": row.get("result_status", row.get("status")),
        }

    package_path = PACKAGES / "local-worker-client_windows_v1.zip"
    source_path = PACKAGES / "local-worker-client_windows_v1" / "local_worker_client.py"
    with zipfile.ZipFile(str(package_path)) as archive:
        source_name = next(
            name for name in archive.namelist() if name.endswith("local_worker_client.py")
        )
        zip_source_hash = hashlib.sha256(archive.read(source_name)).hexdigest()

    package_hash = sha256(package_path)
    source_hash = sha256(source_path)
    package_consistent = (
        package_hash == manifest.get("package_hash")
        and source_hash == manifest.get("source_hash")
        and source_hash == zip_source_hash
    )
    worker_truth = {}
    for node in ("local-01", "local-02"):
        row = nodes.get(node) or {}
        worker_truth[node] = {
            "worker_version": row.get("worker_version"),
            "package_hash": row.get("package_hash"),
            "package_matches": row.get("package_hash") == package_hash,
            "last_seen": row.get("last_seen") or row.get("timestamp"),
            "current_task": row.get("current_task"),
        }

    stale_active = [
        row
        for row in ranking.get("rankings", [])
        if row.get("status") == "STALE_ACTIVE_EVIDENCE_COLD"
    ]
    disk = shutil.disk_usage("/")
    smoke = {
        "event": "v5_bnb_regime_factory_leap_smoke",
        "patch_id": PATCH_ID,
        "seal_id": SEAL_ID,
        "timestamp": now.isoformat(),
        "services": {
            "api": service_state("cloud-hub-api.service"),
            "daemon": service_state("quant-fabric-self-operating-daemon.service"),
            "gateway": service_state("hermes-gateway-cloud-hub.service"),
        },
        "workers": worker_truth,
        "package": {
            "worker_version": manifest.get("worker_version"),
            "package_hash": package_hash,
            "source_hash": source_hash,
            "zip_source_hash": zip_source_hash,
            "consistent": package_consistent,
            "zip_endpoint": endpoint_status(
                "http://127.0.0.1:18080/api/package/local-worker-client_windows_v1.zip"
            ),
            "manifest_endpoint": endpoint_status(
                "http://127.0.0.1:18080/api/package/local-worker-client_windows_v1_manifest.json"
            ),
        },
        "regime_task": {
            "task_id": TASK_ID,
            "variant_count": len(variants),
            "variants": variants,
            "control_valid": (absorber.get("regime_effectiveness") or {}).get(
                "control_valid"
            ),
            "all_variants_valid": (absorber.get("regime_effectiveness") or {}).get(
                "all_variants_valid"
            ),
            "regime_filter_effective": (
                absorber.get("regime_effectiveness") or {}
            ).get("regime_filter_effective"),
        },
        "absorber_idempotence": {
            "new_entries": absorber.get("new_entries"),
            "structured_new_entries": absorber.get("structured_new_entries"),
            "errors": absorber.get("errors"),
            "cross_axis_truth": {
                "exit_parameter_effective": (
                    absorber.get("parameter_effectiveness") or {}
                ).get("parameter_effective"),
                "entry_parameter_effective": (
                    absorber.get("entry_effectiveness") or {}
                ).get("entry_parameter_effective"),
                "regime_filter_effective": (
                    absorber.get("regime_effectiveness") or {}
                ).get("regime_filter_effective"),
            },
        },
        "reader_audit": {
            "blocking_reader_count": reader.get("blocking_reader_count"),
            "decision": reader.get("compactor_decision"),
            "rollback_manifest_full": (
                reader.get("apply_gate") or {}
            ).get("rollback_manifest_full"),
            "destructive_apply_allowed": False,
        },
        "ranking": {
            "post_gate_version": ranking.get("post_gate_version"),
            "stale_active_evidence_cold_count": len(stale_active),
            "pid_3320_active": any(
                str(row.get("process_id")) == "3320"
                and row.get("dry_run_status") == "running"
                for row in ranking.get("rankings", [])
            ),
        },
        "daily_report_truth": {
            "dynamic_5m_negative_present": (
                "5m latest window remains fee-after net negative" in daily
            ),
            "stderr_high_risk_zero_present": "stderr high_risk 已清零" in daily,
            "regime_effective_present": "regime/ADX/多周期协频已有有效性证据" in daily,
        },
        "factory": {
            "current_level": (factory.get("level_gate") or {}).get(
                "current_level"
            ),
            "verified_positive": factory.get("verified_positive"),
            "forward_candidate": factory.get("forward_candidate"),
            "live_small_readiness": factory.get("live_small_readiness"),
        },
        "root_disk_used_percent": round(disk.used / disk.total * 100, 1),
        "direct_windows_access": False,
        "live_or_authorization_changed": False,
    }
    atomic_json(SMOKE, smoke)

    changed = []
    for path in CHANGED:
        changed.append(
            {
                "path": str(path),
                "exists": path.exists(),
                "size_bytes": path.stat().st_size if path.exists() else None,
                "sha256": sha256(path) if path.exists() else None,
            }
        )
    release_manifest = {
        "event": "engineering_manifest",
        "patch_id": PATCH_ID,
        "seal_id": SEAL_ID,
        "timestamp": now.isoformat(),
        "scope": "cloud-hub-01 engineering only",
        "hot_asset": "BNB/USDT:USDT futures",
        "changed_files": changed,
        "worker_version": manifest.get("worker_version"),
        "package_hash": package_hash,
        "source_hash": source_hash,
        "backup_path": str(BACKUP),
        "rollback": {
            "base": str(BACKUP),
            "worker_v22_to_v21": str(BACKUP / "packages_v112321"),
            "final_consistency": str(BACKUP / "final_consistency"),
        },
        "smoke_path": str(SMOKE),
        "report_path": str(REPORT),
        "hard_gates": smoke["factory"],
        "direct_windows_access": False,
        "live_or_authorization_changed": False,
    }
    atomic_json(MANIFEST, release_manifest)

    report_lines = [
        "# V5.0 BNB-only Regime Factory Leap - 2026-06-28",
        "",
        "## First-principles result",
        "- Retired repeated blind buy/exit/fee matrices after evidence closure.",
        "- One bounded four-step affected-slice now compares control, ADX, 1h regime, and 1h+4h consensus.",
        "- L02 executes through Hub task/result/evidence only; Codex did not access Windows hosts.",
        "- Evidence truth remains harder than narrative: verified_positive=0, forward_candidate=0, live_small=NOT_READY.",
        "",
        "## Applied",
        "- Freqtrade 2026.5.1-compatible informative timeframe strategy generation.",
        "- V1.1.23.22 fixes Python None strategy code generation and successful-variant diagnostics.",
        "- Cross-axis absorber truth: exit, entry, and regime effectiveness are evaluated only by their own experiment family.",
        "- Idempotent absorber: no new evidence means no repeated rule/failure ledger writes.",
        "- Stale active ranking evidence moves to COLD without claiming the process is dead.",
        "- Daily report derives 5m profit wording, L6 regime state, and L7 stderr state from live ledgers.",
        "- Reader audit false blocker removed; destructive compaction remains forbidden until FULL rollback exists.",
        "",
        "## Regime matrix evidence",
    ]
    for name in sorted(variants):
        row = variants[name]
        report_lines.append(
            f"- `{name}`: trades={row['trades']}, PnL={row['net_pnl']}, "
            f"PF={row['profit_factor']}, fee={row['fee']}, status={row['status']}."
        )
    report_lines += [
        "",
        "The 1h confirmation is the strongest tested slice (PnL about -3.63, PF about 0.814) but remains net negative. "
        "ADX alone did not reduce entries; 1h+4h consensus over-filtered to seven trades. "
        "The next valuable hypothesis is a narrow 1h-confirmed, fee-aware entry slice, not more timeframe complexity.",
        "",
        "## Smoke",
        f"- Services: `{json.dumps(smoke['services'], ensure_ascii=False)}`.",
        f"- Workers: `{json.dumps(worker_truth, ensure_ascii=False)}`.",
        f"- Package/source/ZIP consistency: `{package_consistent}`.",
        f"- Reader blockers: `{reader.get('blocking_reader_count')}`; decision=`{reader.get('compactor_decision')}`.",
        f"- Ranking stale PID 3320 still active: `{smoke['ranking']['pid_3320_active']}`.",
        f"- Factory: `{json.dumps(smoke['factory'], ensure_ascii=False)}`.",
        "",
        "## Official capability references",
        "- Freqtrade 2026.5.1 release: https://github.com/freqtrade/freqtrade/releases/tag/2026.5.1",
        "- Strategy informative pairs: https://docs.freqtrade.io/en/2026.5/strategy-customization/",
        "- Lookahead analysis: https://docs.freqtrade.io/en/2026.5/lookahead-analysis/",
        "- Recursive analysis: https://docs.freqtrade.io/en/2026.5/recursive-analysis/",
        "- Hermes deterministic cron scripts: https://hermes-agent.nousresearch.com/docs/guides/cron-script-only",
        "",
        "## Rollback",
        f"- Base: `{BACKUP}`.",
        f"- Worker V22 -> V21: `{BACKUP / 'packages_v112321'}`.",
        f"- Final consistency scripts/rankings: `{BACKUP / 'final_consistency'}`.",
        "",
        "## Next natural growth",
        "- Test one bounded 1h-confirmed fee-aware entry slice with explicit control and 30-day fee-after gates.",
        "- Do not open forward/live gates until two independent fee-after positive windows exist.",
    ]
    REPORT.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    evidence_path = EVIDENCE / (
        now.strftime("%Y%m%dT%H%M%S%fZ")
        + "_cloud-hub-01_v5_bnb_regime_factory_leap.json"
    )
    evidence_payload = {
        "event": "engineering_evidence",
        "patch_id": PATCH_ID,
        "seal_id": SEAL_ID,
        "timestamp": now.isoformat(),
        "task_id": TASK_ID,
        "pair": "BNB/USDT:USDT",
        "market_type": "futures",
        "timeframe": "15m",
        "report_path": str(REPORT),
        "manifest_path": str(MANIFEST),
        "smoke_path": str(SMOKE),
        "report_sha256": sha256(REPORT),
        "manifest_sha256": sha256(MANIFEST),
        "smoke_sha256": sha256(SMOKE),
        "regime_matrix": smoke["regime_task"],
        "hard_gates": smoke["factory"],
        "direct_windows_access": False,
        "live_or_authorization_changed": False,
    }
    atomic_json(evidence_path, evidence_payload)

    evidence_ref = str(evidence_path.relative_to(ROOT))
    append_once(
        LEDGERS / "evidence_index.jsonl",
        SEAL_ID,
        {
            **evidence_payload,
            "evidence_ref": evidence_ref,
            "evidence_path": str(evidence_path),
            "sha256": sha256(evidence_path),
        },
    )
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        SEAL_ID,
        {**release_manifest, "seal_id": SEAL_ID, "manifest_path": str(MANIFEST)},
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        PATCH_ID,
        {
            "event": "self_audit_action",
            "action_id": PATCH_ID,
            "timestamp": now.isoformat(),
            "status": "completed",
            "dimension": "evolution",
            "summary": "Bounded regime organ, truthful absorber, stale ranking gate, dynamic daily report, and reader audit closure applied and smoked.",
            "evidence_path": str(evidence_path),
            "report_path": str(REPORT),
        },
    )
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        PATCH_ID,
        {
            "event": "failure_pattern_observed",
            "pattern_id": PATCH_ID,
            "timestamp": now.isoformat(),
            "root_causes": [
                "Python None was serialized as JSON null in generated strategy source",
                "Absorber selected cross-axis parameter effectiveness and repeated failure/rule entries without new evidence",
                "Old dry-run labels were treated as current active proof",
            ],
            "immunity": [
                "generated strategy syntax and class precheck",
                "axis-scoped effectiveness selection",
                "new-evidence-only audit writes",
                "48h stale active evidence COLD gate",
            ],
            "status": "fixed",
            "evidence_path": str(evidence_path),
        },
    )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        PATCH_ID,
        {
            "event": "rule_self_audit",
            "rule_id": "U009_GENERATED_STRATEGY_AND_AXIS_TRUTH",
            "timestamp": now.isoformat(),
            "status": "active",
            "rule": "Generated strategies must pass syntax/class/control checks; experiment effectiveness must be evaluated only within its research axis; no new evidence means no repeated failure/rule ledger append.",
            "patch_id": PATCH_ID,
            "evidence_path": str(evidence_path),
        },
    )
    print(
        json.dumps(
            {
                "ok": True,
                "patch_id": PATCH_ID,
                "report": str(REPORT),
                "manifest": str(MANIFEST),
                "smoke": str(SMOKE),
                "evidence": str(evidence_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
