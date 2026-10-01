#!/usr/bin/env python3
"""Absorb freqtrade_dry_run_lifecycle evidence into strategy/equality ledgers.

This is a small Hub-side organ.  It reads local evidence files only, appends
derived facts to append-only ledgers, and refreshes ranking when new evidence
was absorbed.  It never starts/stops trading or edits worker state.
"""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple


ROOT = Path("/opt/quant-fabric")
INBOX = ROOT / "03_evidence" / "inbox"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
STRATEGY_POOL = LEDGERS / "strategy_pool.jsonl"
EXECUTION_QUALITY = LEDGERS / "execution_quality_ledger.jsonl"
MANIFEST = LEDGERS / "dry_run_lifecycle_absorption_manifest.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
RANKING = LEDGERS / "strategy_pool_ranking.json"
REPORT = REPORTS / "dry_run_lifecycle_absorber_latest.json"

# Default to future-facing operation.  Historical backfill is opt-in so the
# cron organ cannot accidentally flood strategy_pool with old dry-run snapshots.
MAX_BACKFILL_SECONDS = int(os.environ.get("DRYRUN_ABSORBER_MAX_BACKFILL_SECONDS", "7200"))
ALLOW_BACKFILL = os.environ.get("DRYRUN_ABSORBER_BACKFILL", "").lower() in {"1", "true", "yes"}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_jsonl(path):
    rows = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
    return rows


def append_jsonl(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def atomic_write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    with os.fdopen(fd, "wb") as fh:
        fh.write(raw)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_name, path)


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def evidence_files():
    if not INBOX.exists():
        return []
    files = []
    for path in INBOX.glob("*.json"):
        name = path.name.lower()
        if "freqtrade_dry_run_lifecycle" in name:
            files.append(path)
    return sorted(files, key=lambda p: p.stat().st_mtime)


def already_absorbed_keys():
    keys = set()
    for row in read_jsonl(MANIFEST):
        key = row.get("absorption_key") or row.get("content_sha256") or row.get("evidence_ref")
        if key and row.get("status") in {"absorbed", "skipped_duplicate"}:
            keys.add(str(key))
    for row in read_jsonl(STRATEGY_POOL):
        for ref in row.get("evidence_refs") or []:
            keys.add(str(ref))
        if row.get("content_sha256"):
            keys.add(str(row.get("content_sha256")))
    return keys


def verdict_for(pnl, closed, dry_status):
    if closed <= 0:
        status = "DRY_RUN_AWAITING_TRADES" if dry_status == "running" else "DRY_RUN_NO_CLOSED_TRADES"
        return status, "DRY_RUN_AWAITING_EVIDENCE", 4.0
    if pnl > 0:
        return "DRY_RUN_POSITIVE_OBSERVE", "DRY_RUN_NET_POSITIVE", 6.0
    if pnl < 0:
        return "DRY_RUN_NET_NEGATIVE_OBSERVE", "DRY_RUN_NET_NEGATIVE", 3.0
    return "DRY_RUN_FLAT_OBSERVE", "DRY_RUN_FLAT", 4.0


def build_records(path, data, content_sha):
    strategy = data.get("strategy")
    pair = data.get("pair")
    timeframe = data.get("timeframe")
    dry_status = str(data.get("dry_run_status") or "").lower()
    if not strategy or not pair or not timeframe or not dry_status:
        return None
    rel_ref = str(path.relative_to(ROOT))
    ts = data.get("timestamp") or data.get("finished_at") or data.get("created_at")
    if not ts:
        ts = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()
    node_id = data.get("node_id") or ""
    closed = int(data.get("closed_trades_count") or 0)
    open_trades = int(data.get("open_trades_count") or 0)
    trades = int(data.get("simulated_orders_count") or (closed + open_trades) or 0)
    pnl = float(data.get("profit_abs") or data.get("pnl") or 0.0)
    pnl_pct = float(data.get("profit_pct") or 0.0)
    status, verdict, score = verdict_for(pnl, closed, dry_status)
    absorbed_at = now_iso()
    pool = {
        "event": "strategy_pool_candidate",
        "timestamp": ts,
        "absorbed_at": absorbed_at,
        "absorbed_by": "dry_run_lifecycle_absorber_v1",
        "strategy": strategy,
        "pair": pair,
        "timeframe": timeframe,
        "source": f"{node_id}_dry_run" if node_id else "dry_run",
        "type": "live_dry_run_active",
        "node_id": node_id,
        "process_id": str(data.get("process_id") or ""),
        "dry_run_status": dry_status,
        "trades": trades,
        "closed_trades": closed,
        "open_trades": open_trades,
        "net_pnl": pnl,
        "pnl_pct": pnl_pct,
        "stake_amount": data.get("stake_amount", ""),
        "dry_run_wallet": data.get("dry_run_wallet", ""),
        "status": status,
        "score": score,
        "verdict": verdict,
        "evidence_refs": [rel_ref],
        "content_sha256": content_sha,
        "dry_run_only_confirmed": bool(data.get("dry_run_only_confirmed") or data.get("no_live_started")),
        "auto_absorbed": True,
    }
    eq = {
        "event": "execution_quality_snapshot",
        "timestamp": ts,
        "absorbed_at": absorbed_at,
        "absorbed_by": "dry_run_lifecycle_absorber_v1",
        "strategy": strategy,
        "pair": pair,
        "timeframe": timeframe,
        "node_id": node_id,
        "pid": str(data.get("process_id") or ""),
        "closed_trades": closed,
        "open_trades": open_trades,
        "pnl": pnl,
        "pnl_pct": pnl_pct,
        "dry_run_status": dry_status,
        "verdict": verdict,
        "evidence_ref": rel_ref,
        "content_sha256": content_sha,
        "auto_absorbed": True,
    }
    return pool, eq


def refresh_ranking():
    latest = {}
    for row in read_jsonl(STRATEGY_POOL):
        strategy = row.get("strategy") or row.get("strategy_name")
        pair = row.get("pair")
        timeframe = row.get("timeframe")
        if not strategy or not pair:
            continue
        key = f"{strategy}|{pair}|{timeframe}"
        ts = str(row.get("absorbed_at") or row.get("timestamp") or "")
        if key not in latest or ts > str(latest[key].get("absorbed_at") or latest[key].get("timestamp") or ""):
            latest[key] = row
    rankings = []
    for row in latest.values():
        pnl = row.get("net_pnl", row.get("pnl"))
        trades = row.get("closed_trades", row.get("trades"))
        score = float(row.get("score") or 0)
        if isinstance(pnl, (int, float)):
            score += max(min(float(pnl) * 0.2, 5), -5)
        if isinstance(trades, (int, float)):
            score += min(float(trades) * 0.15, 4)
        rankings.append({
            "strategy": row.get("strategy") or row.get("strategy_name"),
            "pair": row.get("pair"),
            "timeframe": row.get("timeframe"),
            "net_pnl": pnl,
            "closed_trades": row.get("closed_trades"),
            "status": row.get("status"),
            "verdict": row.get("verdict"),
            "score": round(score, 3),
            "source": row.get("absorbed_by") or row.get("source"),
            "latest_evidence": (row.get("evidence_refs") or [""])[0],
        })
    rankings.sort(key=lambda x: x.get("score", 0), reverse=True)
    for idx, item in enumerate(rankings, start=1):
        item["rank"] = idx
    doc = {
        "generated_at": now_iso(),
        "source": "dry_run_lifecycle_absorber_v1",
        "total_strategies": len(rankings),
        "rankings": rankings[:50],
        "ranking_methodology": "Latest strategy/pair/timeframe state; dry-run evidence absorbed append-only.",
    }
    atomic_write_json(RANKING, doc)
    return doc


def main() -> int:
    seen = already_absorbed_keys()
    absorbed = 0
    skipped = 0
    skipped_old = 0
    errors = []
    min_mtime = datetime.now(timezone.utc).timestamp() - MAX_BACKFILL_SECONDS
    for path in evidence_files():
        rel_ref = str(path.relative_to(ROOT))
        content_sha = sha256_file(path)
        key = content_sha
        if key in seen or rel_ref in seen:
            skipped += 1
            continue
        if not ALLOW_BACKFILL and path.stat().st_mtime < min_mtime:
            skipped_old += 1
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
            built = build_records(path, data, content_sha)
            if not built:
                append_jsonl(MANIFEST, {
                    "event": "dry_run_lifecycle_absorption",
                    "timestamp": now_iso(),
                    "status": "skipped_incomplete",
                    "evidence_ref": rel_ref,
                    "content_sha256": content_sha,
                    "reason": "missing strategy/pair/timeframe/dry_run_status",
                })
                skipped += 1
                seen.add(key)
                continue
            pool, eq = built
            append_jsonl(STRATEGY_POOL, pool)
            append_jsonl(EXECUTION_QUALITY, eq)
            append_jsonl(MANIFEST, {
                "event": "dry_run_lifecycle_absorption",
                "timestamp": now_iso(),
                "status": "absorbed",
                "evidence_ref": rel_ref,
                "content_sha256": content_sha,
                "strategy": pool["strategy"],
                "pair": pool["pair"],
                "timeframe": pool["timeframe"],
                "closed_trades": pool["closed_trades"],
                "net_pnl": pool["net_pnl"],
            })
            absorbed += 1
            seen.add(key)
            seen.add(rel_ref)
        except Exception as exc:
            errors.append({"file": rel_ref, "error": str(exc)})
    ranking_refreshed = False
    if absorbed:
        refresh_ranking()
        ranking_refreshed = True
        append_jsonl(SELF_AUDIT, {
            "event": "self_audit_action",
            "timestamp": now_iso(),
            "organ": "dry_run_lifecycle_absorber_v1",
            "action": "absorbed_dry_run_lifecycle_evidence",
            "absorbed": absorbed,
            "skipped": skipped,
            "ranking_refreshed": True,
            "status": "completed",
            "silent": True,
        })
    summary = {
        "generated_at": now_iso(),
        "organ": "dry_run_lifecycle_absorber_v1",
        "absorbed": absorbed,
        "skipped": skipped,
        "skipped_old": skipped_old,
        "max_backfill_seconds": MAX_BACKFILL_SECONDS,
        "backfill_enabled": ALLOW_BACKFILL,
        "errors": errors[-20:],
        "ranking_refreshed": ranking_refreshed,
    }
    atomic_write_json(REPORT, summary)
    if errors:
        print(json.dumps(summary, ensure_ascii=False))
    elif absorbed:
        print(f"dry_run_lifecycle_absorber: absorbed={absorbed} skipped={skipped} ranking_refreshed={ranking_refreshed}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
