#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import re
import shutil
import fcntl
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
BACKUPS = ROOT / "08_backups" / "ledgers"
AUTH = LEDGERS / "authorization_scopes.jsonl"
STRATEGY = LEDGERS / "strategy_pool.jsonl"
MANIFEST = LEDGERS / "ledger_integrity_manifest.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURE = LEDGERS / "failure_patterns.jsonl"
REPORT = REPORTS / "cloud-hub-01_jsonl_ledger_repair_001.md"
TS = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
ISO = datetime.now(timezone.utc).isoformat()


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return sha_bytes(path.read_bytes())


def line_count(path):
    return sum(1 for _ in path.open(errors="ignore")) if path.exists() else 0


def meta(path):
    st = path.stat()
    return {
        "path": str(path),
        "lines": line_count(path),
        "size": st.st_size,
        "sha256": sha_file(path),
        "mtime_utc": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
    }


def append_jsonl(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())
        fcntl.flock(lock, fcntl.LOCK_UN)


def atomic_write(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp.%s" % os.getpid())
    with tmp.open("w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def validate_jsonl(path):
    bad = []
    valid = 0
    for no, line in enumerate(path.open(errors="replace"), 1):
        if not line.strip():
            continue
        try:
            json.loads(line)
            valid += 1
        except Exception as exc:
            bad.append({"line": no, "error": str(exc), "sample": line[:300]})
    return {"valid": valid, "bad": bad, "bad_count": len(bad)}


def extract_simple(line, key):
    m = re.search(r"(^|[,{\s])%s:\s*(.*?)(?=,\s*[A-Za-z_][A-Za-z0-9_]*:\s|}$)" % re.escape(key), line)
    if not m:
        return ""
    return m.group(2).strip()


def scalar(value):
    v = str(value).strip()
    if v in {"true", "false"}:
        return v == "true"
    if v == "null":
        return None
    if re.match(r"^-?\d+$", v):
        try:
            return int(v)
        except Exception:
            pass
    if re.match(r"^-?\d+\.\d+$", v):
        try:
            return float(v)
        except Exception:
            pass
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        if not inner:
            return []
        return [scalar(x.strip()) for x in inner.split(",")]
    return v


def recover_authorization_literal(line, line_no):
    keys = [
        "event", "scope_id", "mode", "status", "supersedes", "generated_by",
        "generated_at", "root_version",
    ]
    rec = {
        "event": "authorization_scope_candidate",
        "recovered_from_nonstandard_jsonl": True,
        "original_line_number": line_no,
        "legacy_literal_sha256": sha_bytes(line.encode("utf-8")),
        "legacy_literal": line,
        "recovery_note": "Original row was a non-standard JS-like object literal. Key fields were extracted; full raw literal preserved for audit. This does not activate live_small or change authorization status.",
        "live_small_activation_effect": "none",
    }
    for key in keys:
        val = extract_simple(line, key)
        if val:
            rec[key] = scalar(val)
    if "scope_id" not in rec:
        rec["scope_id"] = "recovered_authorization_scope_%s" % line_no
    rec["authorization_status_semantics"] = "candidate_only_not_active"
    return rec


def recover_strategy_literal(line, line_no):
    keys = [
        "event", "strategy_name", "market_type", "pair", "timeframe", "margin_mode",
        "trade_count", "win_rate", "pnl_gross", "fee_rate", "profit_factor",
        "exit_reasons", "status", "futures_capability", "futures_data_ok",
        "futures_config_ok", "handler_blocker", "V1_1_21_still_needed",
        "timestamp", "execution_node", "orchestration_node",
    ]
    rec = {
        "event": "strategy_record",
        "recovered_from_nonstandard_jsonl": True,
        "original_line_number": line_no,
        "legacy_literal_sha256": sha_bytes(line.encode("utf-8")),
        "legacy_literal": line,
        "recovery_note": "Original row was a non-standard JS-like object literal. Strategy key fields extracted; raw row preserved for audit.",
    }
    for key in keys:
        val = extract_simple(line, key)
        if val:
            rec[key] = scalar(val)
    if "strategy_name" not in rec:
        rec["strategy_name"] = "recovered_strategy_record_%s" % line_no
    return rec


def repair_file(path):
    before = meta(path)
    backup = BACKUPS / ("%s.pre_jsonl_repair_%s.jsonl" % (path.name, TS))
    BACKUPS.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup)
    repaired = []
    bad_before = []
    for no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            repaired.append(obj)
            continue
        except Exception as exc:
            bad_before.append({"line": no, "error": str(exc), "sample": line[:300]})
        if path.name == "authorization_scopes.jsonl":
            repaired.append(recover_authorization_literal(line, no))
        elif path.name == "strategy_pool.jsonl":
            repaired.append(recover_strategy_literal(line, no))
        else:
            raise RuntimeError("unsupported ledger %s" % path)
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in repaired)
    atomic_write(path, text)
    after = meta(path)
    validation = validate_jsonl(path)
    return {
        "ledger": str(path),
        "backup": str(backup),
        "before": before,
        "after": after,
        "bad_before": bad_before,
        "validation_after": validation,
        "repaired_nonstandard_rows": len(bad_before),
    }


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def downstream_checks(before_related):
    checks = {}
    strategy_rows = []
    for line in STRATEGY.open(errors="replace"):
        if line.strip():
            strategy_rows.append(json.loads(line))
    checks["strategy_pool_rows"] = len(strategy_rows)
    checks["strategy_pool_recovered_rows"] = sum(1 for r in strategy_rows if r.get("recovered_from_nonstandard_jsonl"))
    ranking = read_json(LEDGERS / "strategy_pool_ranking.json", {})
    checks["strategy_pool_ranking_readable"] = isinstance(ranking, dict)
    checks["strategy_pool_ranking_keys"] = list(ranking.keys())[:20] if isinstance(ranking, dict) else []
    live_small = read_json(REPORTS / "live_small_readiness.json", {})
    checks["live_small_readiness_readable"] = isinstance(live_small, dict)
    checks["live_small_status"] = live_small.get("status") if isinstance(live_small, dict) else None
    dashboard_sha = sha_file(REPORTS / "dashboard_public_snapshot.json")
    readiness_sha = sha_file(REPORTS / "live_small_readiness.json")
    root_sha = sha_file(ROOT / "00_root_seed" / "current_root_package.json")
    checks["dashboard_public_snapshot_unchanged"] = dashboard_sha == before_related["dashboard_public_snapshot_sha"]
    checks["live_small_readiness_unchanged"] = readiness_sha == before_related["live_small_readiness_sha"]
    checks["current_root_package_unchanged"] = root_sha == before_related["current_root_package_sha"]
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()

    targets = [AUTH, STRATEGY]
    before_related = {
        "dashboard_public_snapshot_sha": sha_file(REPORTS / "dashboard_public_snapshot.json"),
        "live_small_readiness_sha": sha_file(REPORTS / "live_small_readiness.json"),
        "current_root_package_sha": sha_file(ROOT / "00_root_seed" / "current_root_package.json"),
    }
    if args.validate_only:
        result = {str(p): validate_jsonl(p) for p in targets}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    repairs = [repair_file(p) for p in targets]
    checks = downstream_checks(before_related)
    event = {
        "event": "jsonl_ledger_repair",
        "timestamp": ISO,
        "target_ledgers": [str(p) for p in targets],
        "repairs": repairs,
        "downstream_checks": checks,
        "scope": "authorization_scopes.jsonl and strategy_pool.jsonl only",
        "no_daemon_restart": True,
        "no_worker_change": True,
        "no_trade_chain_change": True,
    }
    append_jsonl(MANIFEST, event)
    append_jsonl(SELF_AUDIT, {
        "event": "self_audit_action",
        "timestamp": ISO,
        "action_id": "jsonl_strict_repair_authorization_strategy_pool_20260602",
        "status": "completed",
        "summary": "Repaired non-standard JSONL rows in authorization_scopes.jsonl and strategy_pool.jsonl with backups and strict validation.",
        "manifest": str(MANIFEST),
        "report_path": str(REPORT),
    })
    append_jsonl(FAILURE, {
        "event": "failure_pattern_registered",
        "timestamp": ISO,
        "pattern_id": "nonstandard_jsonl_object_literal_in_append_only_ledger",
        "pattern_name": "nonstandard_jsonl_object_literal_in_append_only_ledger",
        "severity": "P1",
        "category": "ledger_integrity",
        "root_cause": "Some append-only ledgers contained JS-like object literals with unquoted keys/values, so strict JSONL readers skipped them.",
        "immunity_rule": "use strict JSONL validator before/after ledger repair, preserve raw literal and sha, and append repair manifest; do not treat malformed authorization scope rows as active authorization.",
        "detected_by": "codex_jsonl_ledger_repair_20260602",
    })

    report_lines = [
        "# cloud-hub-01 JSONL ledger repair 001",
        "",
        "- generated_at: %s" % ISO,
        "- scope: authorization_scopes.jsonl + strategy_pool.jsonl only",
        "- no daemon restart, no worker update, no trade/live chain change",
        "",
        "## Repairs",
    ]
    for r in repairs:
        report_lines.extend([
            "",
            "### %s" % r["ledger"],
            "- backup: %s" % r["backup"],
            "- before_lines: %s" % r["before"]["lines"],
            "- before_size: %s" % r["before"]["size"],
            "- before_sha256: %s" % r["before"]["sha256"],
            "- after_lines: %s" % r["after"]["lines"],
            "- after_size: %s" % r["after"]["size"],
            "- after_sha256: %s" % r["after"]["sha256"],
            "- repaired_nonstandard_rows: %s" % r["repaired_nonstandard_rows"],
            "- strict_validation_bad_after: %s" % r["validation_after"]["bad_count"],
            "- bad_lines_before: %s" % json.dumps(r["bad_before"], ensure_ascii=False),
        ])
    report_lines.extend([
        "",
        "## Downstream checks",
        "",
        "```json",
        json.dumps(checks, ensure_ascii=False, indent=2, sort_keys=True),
        "```",
        "",
        "## Verdict",
        "",
        "Both ledgers are strict JSONL after repair. Nonstandard rows were preserved as recovered JSON records with original raw literal and SHA. live_small readiness/current root/dashboard files were not changed.",
    ])
    REPORT.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(json.dumps(event, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
