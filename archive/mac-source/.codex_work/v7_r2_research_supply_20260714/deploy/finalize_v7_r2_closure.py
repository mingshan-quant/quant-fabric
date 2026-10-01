#!/usr/bin/env python3
"""Prepare and finalize the V7.0-R2 production closure transaction."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
BACKUP = ROOT / "08_backups/v7_r2_research_supply_20260714"
TX = BACKUP / "phase2c_production_closure"
MANIFEST = REPORTS / "v7_r2_research_supply_final_manifest_20260714.json"
REPORT = REPORTS / "v7_r2_research_supply_final_report_20260714.md"
VERIFY = REPORTS / "v7_r2_production_closure_verification_20260714.json"
CLEANUP = REPORTS / "v7_r2_low_risk_cleanup_20260714.json"
READER_AUDIT = REPORTS / "ledger_reader_audit_latest.json"
ACCEPTANCE = REPORTS / "v7_r2_hub_canonical_acceptance_package_20260714.json"
MANIFEST_SHA = REPORTS / "v7_r2_research_supply_final_manifest_20260714.sha256"
ACCEPTANCE_SHA = REPORTS / "v7_r2_hub_canonical_acceptance_package_20260714.sha256"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_text(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def file_record(path: Path) -> dict[str, Any]:
    return {"path": str(path), "sha256": sha256(path), "size_bytes": path.stat().st_size}


def tail_contains(path: Path, needle: str, max_bytes: int = 8 * 1024 * 1024) -> bool:
    if not path.is_file():
        return False
    size = path.stat().st_size
    with path.open("rb") as handle:
        handle.seek(max(0, size - max_bytes))
        return needle.encode("utf-8") in handle.read()


def append_jsonl_once(path: Path, key: str, value: str, row: dict[str, Any]) -> bool:
    if tail_contains(path, f'"{key}": "{value}"'):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return True


def ensure_preimage() -> None:
    preimage = TX / "preimage"
    preimage.mkdir(parents=True, exist_ok=True)
    for path in (MANIFEST, REPORT):
        target = preimage / path.name
        if not target.exists():
            shutil.copy2(path, target)
    rows = [file_record(path) for path in sorted(preimage.iterdir()) if path.is_file()]
    atomic_text(
        TX / "SHA256SUMS.preimage",
        "".join(f"{row['sha256']}  {row['path']}\n" for row in rows),
    )


def prepare() -> None:
    ensure_preimage()
    timestamp = now_iso()
    append_jsonl_once(
        LEDGERS / "self_audit_actions.jsonl",
        "action_id",
        "SAA-V7-R2-PRODUCTION-CLOSURE-20260714",
        {
            "action_id": "SAA-V7-R2-PRODUCTION-CLOSURE-20260714",
            "event": "v7_r2_production_closure_verified",
            "timestamp": timestamp,
            "root_revision": "V7.0-R2-20260714",
            "root_sha256": "af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b",
            "checks": ["py_compile", "append_only", "jsonl_integrity", "reader_audit", "runtime_hash", "api_health", "isolated_restore"],
            "direct_windows_access": False,
            "trading_boundary_changed": False,
        },
    )
    append_jsonl_once(
        LEDGERS / "failure_patterns.jsonl",
        "pattern_id",
        "FP-V7-R2-LEDGER-READER-FILE-SCOPE-FALSE-POSITIVE",
        {
            "pattern_id": "FP-V7-R2-LEDGER-READER-FILE-SCOPE-FALSE-POSITIVE",
            "event": "failure_pattern_resolved",
            "timestamp": timestamp,
            "status": "resolved",
            "root_cause": "file-wide read_text detection conflated bounded JSONL readers with unrelated small JSON configuration reads",
            "resolution": "explicit audited bounded_tail markers on the two manually verified readers",
            "prevention": "ledger_reader_audit requires explicit reader ownership and keeps unmarked ambiguity blocking",
            "reader_blockers_after": 0,
        },
    )
    append_jsonl_once(
        LEDGERS / "rule_self_audit.jsonl",
        "rule_id",
        "U-V7-R2-AUDITED-BOUNDED-LEDGER-READERS",
        {
            "rule_id": "U-V7-R2-AUDITED-BOUNDED-LEDGER-READERS",
            "event": "rule_self_audit",
            "timestamp": timestamp,
            "rule": "active results/evidence readers must be bounded, streaming, or explicitly cold-disabled; ambiguous readers block compactor readiness",
            "status": "active",
            "evidence": str(READER_AUDIT),
        },
    )

    text = REPORT.read_text(encoding="utf-8")
    marker = "## 生产闭环补充验收"
    if marker not in text:
        text = text.rstrip() + f"""

{marker}

- 断连根因: OpenAI Codex 所在 MacBook 的 Shadowrocket `utun4` 路由使 SSH 连接间歇超时；固定可信物理接口 `en0` 后恢复。未修改 VPN 或系统路由。
- reader audit: 两个已验证的 bounded-tail reader 静态误报已闭合，blockers `2 -> 0`；业务逻辑未改变。
- rollback drill: 所有 pre-image SHA 通过，并在隔离临时目录完成逐字节恢复校验；生产文件未被恢复演练覆盖。
- integrity: production py_compile、append-only、JSONL incremental、root bilingual sync、daemon runtime hash、API health、systemd services 全部 PASS。
- 清污: 仅删除 AppleDouble、Python bytecode cache 和完成后的临时镜像树；保留 pre-image、rollback、manifest、evidence、active ledgers、root 与 worker package。
- canonical 状态: 本报告是 OpenAI Codex 工程候选回证，仍需阿里云中枢 cloud-hub-01 / Hermes canonical 复验。
"""
        atomic_text(REPORT, text)
    atomic_text(
        TX / "prepare_receipt.json",
        json.dumps({"event": "v7_r2_closure_prepare", "timestamp": timestamp, "status": "APPLIED"}, ensure_ascii=False, indent=2) + "\n",
    )


def finalize() -> None:
    ensure_preimage()
    verify = json.loads(VERIFY.read_text(encoding="utf-8"))
    if verify.get("status") != "PASS" or not all(verify.get("checks", {}).values()):
        raise SystemExit("production closure verification is not PASS")
    reader = json.loads(READER_AUDIT.read_text(encoding="utf-8"))
    if reader.get("blocking_reader_count") != 0:
        raise SystemExit("ledger reader blockers remain")
    cleanup = json.loads(CLEANUP.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    additions = [
        ROOT / "10_scripts/daily_report_v6.py",
        ROOT / "10_scripts/v7_market_opportunity_engine.py",
        BACKUP / "apply_phase1f.sh",
        BACKUP / "rollback_phase1f.sh",
        BACKUP / "verify_v7_r2_closure.py",
        BACKUP / "finalize_v7_r2_closure.py",
        BACKUP / "rollback_phase2c.sh",
        BACKUP / "phase1f_bounded_reader_audit/phase1f_applied.json",
        VERIFY,
        CLEANUP,
        READER_AUDIT,
        REPORT,
    ]
    records = {row["path"]: row for row in manifest.get("files", [])}
    for path in additions:
        records[str(path)] = file_record(path)
    manifest.update(
        {
            "canonical_status": "FINAL_CLOSURE_VERIFIED",
            "closure_verified_at": now_iso(),
            "closure_verification": str(VERIFY),
            "closure_checks": verify.get("checks"),
            "reader_blocking_count": reader.get("blocking_reader_count"),
            "cleanup_released_bytes": cleanup.get("released_bytes", 0),
            "runtime_canonical_acceptance": "PENDING_HUB_CANONICAL_REVALIDATION",
            "files": [records[key] for key in sorted(records)],
            "rollback_paths": sorted(set(manifest.get("rollback_paths", []) + [
                str(BACKUP / "rollback_phase1f.sh"),
                str(BACKUP / "rollback_phase2c.sh"),
            ])),
        }
    )
    atomic_text(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    manifest_hash = sha256(MANIFEST)
    atomic_text(MANIFEST_SHA, f"{manifest_hash}  {MANIFEST}\n")

    smoke = json.loads((REPORTS / "v7_r2_research_supply_final_smoke_20260714.json").read_text(encoding="utf-8"))
    package = {
        "event": "v7_r2_hub_canonical_acceptance_candidate",
        "timestamp": now_iso(),
        "status": "CANDIDATE_FOR_HUB_CANONICAL_ACCEPTANCE",
        "active_root": verify.get("root"),
        "source_manifest": file_record(MANIFEST),
        "engineering_report": file_record(REPORT),
        "smoke": file_record(REPORTS / "v7_r2_research_supply_final_smoke_20260714.json"),
        "production_closure": file_record(VERIFY),
        "reader_audit": {
            "artifact": file_record(READER_AUDIT),
            "blocking_reader_count": reader.get("blocking_reader_count"),
        },
        "hard_gates": verify.get("hard_gates"),
        "services": verify.get("services"),
        "task_status_counts": verify.get("task_status_counts"),
        "resources": verify.get("resources"),
        "workers": smoke.get("workers"),
        "natural_research_proof": [
            row for row in smoke.get("research_flow", [])
            if row.get("candidate_id") in {
                "bnb_cross_asset_residual_momentum_v1",
                "bnb_realized_volatility_persistence_v1",
            } and row.get("structured_consumed") is True
        ],
        "information_budget_state": "DAILY_INFORMATION_BUDGET_EXHAUSTED",
        "next_action": "WAIT_WITH_REASON until the next Asia/Shanghai factory day; then the next eligible orthogonal mechanism may be materialized naturally",
        "direct_windows_access": False,
        "trading_boundary_changed": False,
        "canonical_checks_requested": [
            "root and pointer hash",
            "worker V1.1.23.34 heartbeat and package hash",
            "two independent candidate evidence rows in structured/EQ",
            "reader blockers zero",
            "append-only and JSONL integrity pass",
            "hard gates unchanged",
            "next natural observer day produces at most the bounded information budget",
        ],
    }
    atomic_text(ACCEPTANCE, json.dumps(package, ensure_ascii=False, indent=2) + "\n")
    atomic_text(ACCEPTANCE_SHA, f"{sha256(ACCEPTANCE)}  {ACCEPTANCE}\n")

    rollback = f"""#!/usr/bin/env bash
set -euo pipefail
TX={TX}
sha256sum -c "$TX/SHA256SUMS.preimage"
install -m 0644 "$TX/preimage/{MANIFEST.name}" "{MANIFEST}"
install -m 0644 "$TX/preimage/{REPORT.name}" "{REPORT}"
echo 'V7.0-R2 closure metadata rollback complete; append-only audit rows intentionally remain.'
"""
    atomic_text(BACKUP / "rollback_phase2c.sh", rollback, mode=0o750)
    records = [file_record(MANIFEST), file_record(REPORT), file_record(VERIFY), file_record(ACCEPTANCE), file_record(BACKUP / "rollback_phase2c.sh")]
    atomic_text(
        TX / "phase2c_applied.json",
        json.dumps(
            {
                "event": "v7_r2_production_closure_finalized",
                "timestamp": now_iso(),
                "status": "APPLIED",
                "artifacts": records,
                "manifest_sha256": manifest_hash,
                "canonical_status": "PENDING_HUB_CANONICAL_REVALIDATION",
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
    )
    print(json.dumps({"status": "APPLIED", "manifest_sha256": manifest_hash, "acceptance_package": str(ACCEPTANCE)}, ensure_ascii=False))


parser = argparse.ArgumentParser()
mode = parser.add_mutually_exclusive_group(required=True)
mode.add_argument("--prepare", action="store_true")
mode.add_argument("--finalize", action="store_true")
args = parser.parse_args()
prepare() if args.prepare else finalize()
