#!/usr/bin/env python3
"""State-change gate for the existing Owner-facing QQ cron projections."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGER = ROOT / "14_ledgers" / "owner_attention_delivery.jsonl"
STATE = ROOT / "14_ledgers" / "owner_attention_delivery_state.json"
LOCK = ROOT / "14_ledgers" / ".owner_attention_delivery.lock"
ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")
HEX_RE = re.compile(r"\b[0-9a-f]{12,64}\b", re.IGNORECASE)
PROJECTION_MAX_AGE_SECONDS = 20 * 60  # Existing writer runs every ten minutes.
DISCONNECT_CONFIRM_SECONDS = 35 * 60  # Existing consumer runs every thirty minutes.
ACTIVE_OWNER_JOB_IDS = ("563b243b25f1", "a0d694f41de7", "d7c1113abe6a", "40c9f5ae2eaa", "fa3182fe5911")


def read_owner_delivery_failures(root=ROOT, *, row_limit=100, timeout_seconds=1.0):
    """Read retained native failures, independent of a later job's quiet/ok status.

    No writes, queue imports, sends, ACKs or message/config output. Counts cover
    retained, attributable native rows, not unlimited history or receipt acceptance.
    Pruned payload hashes stay unknown; a cron document hash is a different field.
    """
    root = Path(root).resolve()
    cron = root / "09_configs/hermes/cron"
    row_limit = max(1, min(int(row_limit), 200))
    budget = max(0.01, min(float(timeout_seconds), 2.0))
    deadline = time.monotonic() + budget
    scan_limit = 10000
    result = {
        "schema_version": "owner_native_delivery_failures_v1",
        "projection_role": "DERIVED_READ_ONLY",
        "observed_at": now_iso(),
        "status": "UNKNOWN",
        "counts": None,
        "counts_lower_bound": None,
        "counts_complete": False,
        "records": [],
        "records_truncated": False,
        "unattributed_terminal_count": None,
        "active_owner_job_ids": list(ACTIVE_OWNER_JOB_IDS),
        "source": {"deliveries_db": str(cron / "deliveries.db"),
                   "executions_db": str(cron / "executions.db"),
                   "sqlite_mode": "ro", "query_only": True,
                   "coverage": "retained_native_failed_unknown_including_tombstones"},
        "limits": {"rows": row_limit, "matched_rows_scanned": scan_limit,
                   "timeout_seconds": budget, "output_files_per_job": 256,
                   "output_hash_bytes_total": 2 * 1024 * 1024},
        "automatic_resend_allowed": False,
        "confirmed_sent_receipt": False,
    }
    conn = None
    try:
        conn = sqlite3.connect((cron / "deliveries.db").as_uri() + "?mode=ro",
                               uri=True, timeout=min(0.2, budget))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 100)
        conn.execute("ATTACH DATABASE ? AS runs", ((cron / "executions.db").as_uri() + "?mode=ro",))
        conn.execute("BEGIN")
        conn.create_function("payload_sha256", 1, lambda text: hashlib.sha256(text.encode("utf-8")).hexdigest())
        # Terminal pruning erases job_json/content; execution metadata is the attribution source.
        native = """WITH native AS (
            SELECT execution_id, status, created_at, finished_at, content, 'deliveries' AS store
            FROM deliveries WHERE status IN ('failed', 'unknown')
            UNION ALL
            SELECT t.execution_id, t.terminal_status, NULL, t.finished_at, '', 'delivery_tombstones'
            FROM delivery_tombstones t WHERE t.terminal_status IN ('failed', 'unknown')
            AND NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.execution_id=t.execution_id)
        ) """
        placeholders = ",".join("?" for _ in ACTIVE_OWNER_JOB_IDS)
        query = native + """SELECT n.execution_id, e.job_id, n.status, n.store,
            n.created_at, n.finished_at, e.started_at, e.finished_at AS execution_finished_at,
            CASE WHEN length(CAST(n.content AS BLOB)) BETWEEN 1 AND 65536
                 THEN payload_sha256(n.content) END AS payload_sha256,
            CASE WHEN length(CAST(n.content AS BLOB)) > 65536
                 THEN 'UNKNOWN_SIZE_LIMIT' ELSE 'UNKNOWN_NATIVE_QUEUE_PRUNED' END AS missing_hash_reason
            FROM native n JOIN runs.executions e ON e.id=n.execution_id
            WHERE e.job_id IN (""" + placeholders + ") LIMIT ?"
        rows = conn.execute(query, ACTIVE_OWNER_JOB_IDS + (scan_limit + 1,)).fetchall()
        orphans = conn.execute(native + """SELECT COUNT(*) FROM (
            SELECT n.execution_id FROM native n LEFT JOIN runs.executions e ON e.id=n.execution_id
            WHERE e.id IS NULL LIMIT ?
        )""", (scan_limit + 1,)).fetchone()[0]
        if time.monotonic() >= deadline:
            raise TimeoutError
        capped = len(rows) > scan_limit
        rows = rows[:scan_limit]
        counts = {status: sum(row["status"] == status for row in rows) for status in ("failed", "unknown")}
        counts["unresolved_total"] = counts["failed"] + counts["unknown"]
        complete = not capped and orphans == 0
        result.update(status="OK" if complete else "PARTIAL", counts=counts if complete else None,
                      counts_lower_bound=counts, counts_complete=complete,
                      unattributed_terminal_count=min(orphans, scan_limit),
                      unattributed_count_capped=orphans > scan_limit,
                      records_truncated=capped or len(rows) > row_limit)
        if not complete:
            result["reason"] = "SOURCE_ROW_LIMIT" if capped else "EXECUTION_ATTRIBUTION_MISSING"
        rows.sort(key=lambda row: (row["finished_at"] or row["created_at"] or "", row["execution_id"]), reverse=True)
        for row in rows[:row_limit]:
            result["records"].append({
                "execution_id": row["execution_id"], "job_id": row["job_id"],
                "native_status": row["status"], "native_store": row["store"],
                "queued_at": row["created_at"], "finished_at": row["finished_at"],
                "payload_sha256": row["payload_sha256"],
                "payload_hash_status": "QUEUE_CONTENT_SHA256" if row["payload_sha256"] else row["missing_hash_reason"],
                "cron_output_directory": str(cron / "output" / row["job_id"]),
                "output_window": {"start": row["started_at"],
                                  "end": row["created_at"] or row["execution_finished_at"]},
                "cron_output_refs": [], "output_ref_status": "NOT_LOCATED",
                "delivery_claim": "NOT_CONFIRMED", "automatic_resend_allowed": False,
            })
    except (OSError, sqlite3.Error, TimeoutError, ValueError):
        result.update(status="UNKNOWN", counts=None, counts_complete=False,
                      reason="TIME_BUDGET_EXCEEDED" if time.monotonic() >= deadline else "NATIVE_STORE_UNAVAILABLE_OR_SCHEMA")
        return result
    finally:
        if conn is not None:
            conn.close()

    # Filenames are only locator candidates: native execution rows have no output_file binding.
    cache = {}
    remaining_bytes = 2 * 1024 * 1024
    for record in result["records"]:
        if time.monotonic() >= deadline:
            record["output_ref_status"] = "TIME_BUDGET_EXCEEDED"
            continue
        job_id = record["job_id"]
        directory = Path(record["cron_output_directory"])
        if job_id not in cache:
            files, bounded = [], False
            try:
                with os.scandir(directory) as entries:
                    for index, entry in enumerate(entries):
                        if index >= 256 or time.monotonic() >= deadline:
                            bounded = True
                            break
                        if (re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.md", entry.name)
                                and entry.is_file(follow_symlinks=False)):
                            files.append(Path(entry.path))
                cache[job_id] = (files, bounded, None)
            except OSError:
                cache[job_id] = ([], False, "DIRECTORY_UNAVAILABLE")
        files, bounded, error = cache[job_id]
        start = parsed_time(record["output_window"]["start"])
        end = parsed_time(record["output_window"]["end"])
        record["output_ref_status"] = error or ("SCAN_LIMIT" if bounded else "NOT_LOCATED")
        if start is None or end is None:
            record["output_ref_status"] = "UNKNOWN_EXECUTION_TIME_WINDOW"
            continue
        matches = []
        for path in files:
            try:
                stamp = datetime.strptime(path.stem, "%Y-%m-%d_%H-%M-%S").replace(tzinfo=end.tzinfo)
            except ValueError:
                continue
            if start.replace(microsecond=0) <= stamp <= end:
                matches.append(path)
        for path in sorted(matches)[:3]:
            ref = {"path": str(path), "sha256": None,
                   "binding": "CANDIDATE_BY_JOB_AND_EXECUTION_TIME_NOT_EXPLICIT_ID"}
            try:
                if time.monotonic() >= deadline or remaining_bytes <= 0:
                    ref["hash_status"] = "TIME_OR_BYTE_LIMIT"
                else:
                    limit = min(65536, remaining_bytes)
                    with path.open("rb") as handle:
                        raw = handle.read(limit + 1)
                    remaining_bytes -= len(raw)
                    if len(raw) > limit:
                        ref["hash_status"] = "SIZE_LIMIT"
                    else:
                        ref.update(sha256=hashlib.sha256(raw).hexdigest(), hash_status="CRON_DOCUMENT_SHA256_NOT_PAYLOAD")
            except OSError:
                ref["hash_status"] = "FILE_UNAVAILABLE"
            record["cron_output_refs"].append(ref)
        if record["cron_output_refs"]:
            record["output_ref_status"] = "LOCATED_CANDIDATE" if not bounded and len(matches) == 1 else "PARTIAL_OR_AMBIGUOUS_CANDIDATES"
    result["reader_fingerprint"] = hashlib.sha256(json.dumps({
        "counts": result["counts"], "lower_bound": result["counts_lower_bound"],
        "records": [{k: row[k] for k in ("execution_id", "job_id", "native_status", "payload_sha256")}
                    for row in result["records"]],
    }, sort_keys=True).encode()).hexdigest()
    return result


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalized(text: str) -> str:
    value = ISO_RE.sub("<timestamp>", text or "")
    value = re.sub(r"(?:generated_at|next_check|writer_time|timestamp)=\S+", lambda m: m.group(0).split("=", 1)[0] + "=<volatile>", value)
    value = HEX_RE.sub("<hex>", value)
    return re.sub(r"\s+", " ", value).strip()


def autonomy_fields(text: str, category: str) -> dict:
    if category == "autonomy" and text.startswith("AUTONOMY_READ_ONLY_ALERT "):
        return dict(re.findall(r"\b([a-z_]+)=(\S+)", text))
    return {}


def parsed_time(value: str):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else None
    except (ValueError, TypeError, AttributeError):
        return None


def severity(text: str, category: str = "") -> str:
    upper = (text or "").upper()
    if any(token in upper for token in ("CRITICAL", "ERROR", "FAILED", "FAILURE", "断链", "异常", "OWNER_ACTION_REQUIRED")):
        return "ERROR"
    fields = autonomy_fields(text or "", category)
    if fields:
        condition = fields.get("runtime_condition")
        # Runtime/action truth precedes supply WAIT and the legacy RECOVER substring.
        if (condition in {"IDENTITY_MISMATCH", "HUMAN_RECOVERY_REQUIRED", "ENGINEERING_FAULT_OR_UNKNOWN"}
                or fields.get("mode") in {"BLOCKED_EXTERNAL", "ENGINEERING_DEGRADED"}):
            return "ERROR"
        if fields.get("research_supply_attention") == "true":
            return "ATTENTION"
        if condition == "WORKER_UNREACHABLE":
            return "TRANSIENT_DISCONNECT"
        dispatch_allowed = fields.get("worker_dispatch_allowed") == "true"
        try:
            blocker_count = int(fields.get("worker_dispatch_blocker_count", "-1"))
        except ValueError:
            blocker_count = -1
        if condition == "DURABLE_PROOF_PENDING" and dispatch_allowed and blocker_count == 0:
            return "NORMAL_WAIT"
        if condition != "RUNTIME_HEALTHY":
            return "ATTENTION"
    if any(token in upper for token in ("RECOVER", "RECOVERY", "恢复", "VERIFIED_POSITIVE", "NEW_EVIDENCE", "PROMOT")):
        return "RECOVERY_OR_POSITIVE"
    # Research-supply health is emitted by the existing autonomy projection.
    # Only an explicit detector escalation may override an otherwise routine
    # LOW_COST_WAIT; eligible and healthy states remain internal.
    if "RESEARCH_SUPPLY_ATTENTION=TRUE" in upper:
        return "ATTENTION"
    if any(token in upper for token in (
        "RESEARCH_SUPPLY_STATE=HEALTHY_WAIT",
        "RESEARCH_SUPPLY_STATE=HEALTHY_EVIDENCE_WAIT",
        "RESEARCH_SUPPLY_STATE=HISTORICAL_DEPTH_WAIT",
        "RESEARCH_SUPPLY_STATE=TRIAL_ELIGIBLE",
        "RESEARCH_SUPPLY_STATE=ACTIVE_RESEARCH",
    )):
        return "NORMAL_WAIT"
    # Routine wait and read-only projections may change counters or timestamps
    # without becoming actionable Owner attention.
    if "ORTHOGONAL_SAMPLE_WAIT" in upper or "NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY" in upper:
        return "NORMAL_WAIT"
    if category == "dual_machine_flow" and upper.startswith("WROTE /TMP/DUAL_MACHINE_FLOW.TXT LINES "):
        return "NORMAL_INTERNAL"
    if category == "cfb025_evidence_absorption" and upper.startswith("=== CFB-025 4H ABSORPTION @ ") and "WARN" not in upper and "ERROR" not in upper:
        return "NORMAL_INTERNAL"
    if "AUTONOMY_READ_ONLY_ALERT" in upper and "LOW_COST_WAIT" in upper and "RUNTIME_HEALTHY" in upper:
        return "NORMAL_WAIT"
    lines = [line.strip() for line in upper.splitlines() if line.strip()]
    if (lines and all(line.startswith("[COLD_SILENT]") for line in lines)) or not lines:
        return "NORMAL_INTERNAL"
    return "ATTENTION"


def _load_state() -> dict:
    try:
        payload = json.loads(STATE.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _atomic_state(payload: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=STATE.parent, delete=False) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
        temporary = Path(handle.name)
    os.replace(temporary, STATE)


def _append(row: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def should_deliver(job_id: str, text: str, category: str = "owner_cron", *, decision=None) -> bool:
    """Return whether stdout should be exposed to the existing QQ delivery.

    Normal projections stay quiet; actionable changes and one recovery are exposed.
    A disconnected worker requires two distinct fresh writer observations (or the
    bounded confirmation deadline). This records eligibility, not a transport ACK.
    On audit/state failure this fails open to delivery.
    """
    content = text or ""
    if category == "evolution" and content.startswith("EVOLUTION_MONITOR "):
        # Structured evolution lifecycle reuses this module's existing audit store.
        # It does not change worker, routine WAIT, daily-report or other categories.
        import sys
        from evolution_sentinel import should_deliver as evolution_should_deliver
        return evolution_should_deliver(json.loads(content[len("EVOLUTION_MONITOR "):]),
                                        sys.modules[__name__], decision if decision is not None else {})
    fingerprint = hashlib.sha256(normalized(content).encode("utf-8")).hexdigest()
    level = severity(content, category)
    fields = autonomy_fields(content, category)
    observed_at = now_iso()
    observed = parsed_time(observed_at)
    source_time = parsed_time(fields.get("generated_at"))
    stale_projection = bool(fields) and (source_time is None or
        not -60 <= (observed - source_time).total_seconds() <= PROJECTION_MAX_AGE_SECONDS)
    if fields:
        stable_keys = {
            "mode", "reason", "runtime_condition", "research_supply_state",
            "research_supply_attention", "research_supply_action",
            "worker_dispatch_allowed", "worker_dispatch_decision",
            "worker_dispatch_blocker_count",
        }
        stable = {k: fields.get(k) for k in sorted(stable_keys)}
        stable["literal_alerts"] = [token for token in (
            "CRITICAL", "ERROR", "FAILED", "FAILURE", "OWNER_ACTION_REQUIRED"
        ) if token in content.upper()]
        if stale_projection:
            level = "ERROR"
            stable = {"projection": "stale_or_invalid", "severity": severity(content, category),
                      "runtime_condition": fields.get("runtime_condition"), "reason": fields.get("reason")}
        elif level == "TRANSIENT_DISCONNECT":
            stable = {"runtime_condition": "WORKER_UNREACHABLE"}
        # Keep material identity for actionable changes; do not erase every hex ID.
        fingerprint = hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()
    key = f"{category}:{job_id}"
    try:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            state = _load_state()
            observations = state.setdefault("observations", {})
            previous = observations.get(key) or {}
            same = previous.get("fingerprint") == fingerprint
            previous_level = previous.get("severity")
            normal_level = level in {"NORMAL_WAIT", "NORMAL_INTERNAL"}
            recovering = normal_level and (previous_level in {"ERROR", "ATTENTION"} or
                (previous_level == "TRANSIENT_DISCONNECT" and previous.get("disconnect_confirmed")))
            deliver = recovering or (not normal_level and not same)
            pending = {}
            confirmed = False
            if recovering:
                reason = "recovery_to_normal"
            elif normal_level:
                reason = "normal_projection_suppressed"
            else:
                reason = "first_attention" if not previous else ("state_changed" if deliver else "unchanged_state")
            if level == "TRANSIENT_DISCONNECT":
                pending = (previous.get("disconnect_pending") or {}) if same else {}
                if not pending:
                    pending = {"first_observed_at": observed_at, "source_observed_at": fields.get("generated_at")}
                first = parsed_time(pending.get("first_observed_at"))
                first_source = parsed_time(pending.get("source_observed_at"))
                confirmed = bool(previous.get("disconnect_confirmed") and same) or (
                    first_source is not None and source_time > first_source) or (
                    first is not None and (observed - first).total_seconds() >= DISCONNECT_CONFIRM_SECONDS)
                deliver = confirmed and not (same and previous.get("disconnect_confirmed"))
                reason = "disconnect_confirmed" if deliver else (
                    "unchanged_disconnect" if confirmed else "disconnect_pending_confirmation")
            if stale_projection and deliver:
                reason = "autonomy_projection_stale_or_invalid"
            row = {
                "schema_version": "v10_ed1_owner_attention_delivery_v1",
                "event": "owner_attention_delivery_decision",
                "timestamp": observed_at,
                "job_id": job_id,
                "category": category,
                "severity": level,
                "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "normalized_fingerprint": fingerprint,
                "action": "DELIVER" if deliver else "SUPPRESS",
                "reason": reason,
                "source_generated_at": fields.get("generated_at"),
                "runtime_condition": fields.get("runtime_condition"),
                "event_class": level,
                "receiver": "owner_attention_gate:worker-sleep-sentinel",
                "handling": reason,
                # Alerts have no proof of a target, authorization, or owner-only platform action.
                "owner_action_required": False,
                "worker_dispatch_allowed": fields.get("worker_dispatch_allowed"),
                "worker_dispatch_decision": fields.get("worker_dispatch_decision"),
                "worker_dispatch_blocker_count": fields.get("worker_dispatch_blocker_count"),
                "monitoring_preserved": True,
                "observation_count": previous.get("observation_count", 0) + 1,
                "suppressed_count": previous.get("suppressed_count", 0) + int(not deliver),
            }
            _append(row)
            observations[key] = {
                "fingerprint": fingerprint,
                "severity": level,
                "last_decision": row["action"],
                "observed_at": row["timestamp"],
                "observation_count": row["observation_count"],
                "suppressed_count": row["suppressed_count"],
                "disconnect_pending": pending,
                "disconnect_confirmed": confirmed,
            }
            state["schema_version"] = "v10_ed1_owner_attention_state_v1"
            state["updated_at"] = row["timestamp"]
            _atomic_state(state)
            if decision is not None:
                decision.update(row)
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            return deliver
    except Exception:
        # Never hide an error because the notification audit projection is
        # unavailable.  Delivery is the fail-open side of this projection.
        if decision is not None:
            decision["reason"] = "audit_failed"
        return True


def owner_message(text: str, category: str) -> str:
    fields = autonomy_fields(text, category)
    if not fields:
        return text
    condition = fields.get("runtime_condition")
    source = parsed_time(fields.get("generated_at"))
    now = parsed_time(now_iso())
    if source is None or not -60 <= (now - source).total_seconds() <= PROJECTION_MAX_AGE_SECONDS:
        return "工蜂监测快照已陈旧或时间无效，当前健康状态无法确认。需工程接收者检查既有状态写入任务；本次没有重启或恢复工蜂。"
    if condition == "HUMAN_RECOVERY_REQUIRED" or fields.get("mode") == "BLOCKED_EXTERNAL":
        return "工蜂本机恢复尚未完成，相关执行受阻。需工程接收者核对可执行恢复步骤及平台限制。已保留监测和阻塞记录。"
    # Wording only: delivery eligibility, severity and deduplication stay in
    # their original functions. Missing authentication evidence stays UNKNOWN.
    if fields.get("worker_auth_http_status") == "401":
        return "工蜂请求被 Hub 以 401 拒绝，属于鉴权受阻；这项证据不表示机器离线。需工程接收者核对既有凭据处置和实际进程采用；本次未重启、未改凭据，也未恢复旧证。"
    if condition == "IDENTITY_MISMATCH":
        current = fields.get("worker_current_version") or "UNKNOWN"
        desired = fields.get("worker_desired_version") or "UNKNOWN"
        if current != "UNKNOWN" and desired != "UNKNOWN" and current != desired:
            return f"工蜂目标版本待采用（采样执行者 {current}，Hub 目标 {desired}），派发因身份不一致受阻。这条告警不是断线证据；鉴权状态未由本快照证明。需 Main 沿原发布链核验采用，本次只读、未重启。"
        return "工蜂当前身份与 Hub 目标发布不一致，派发受阻；版本差异细节为 UNKNOWN，不能据此判定断线或 401。需工程接收者核对原发布采用回证；本次只读、未重启。"
    if condition == "WORKER_UNREACHABLE":
        return "工蜂持续不可达，已完成有界重复确认；快照未单独证明是机器离线、客户端停止还是鉴权失败。现有调度门会阻止新的执行权授予并等待有效心跳恢复；本次未重复派工。"
    if condition == "ENGINEERING_FAULT_OR_UNKNOWN":
        return "工蜂状态采集或工程检查尚未给出确定结果；连接与鉴权原因为 UNKNOWN，不能据此判为断线或 401。需工程接收者检查既有采集回证；本次未执行恢复。"
    if severity(text, category) == "ERROR":
        return "工蜂工程检查异常，相关执行可能受阻；具体连接或鉴权原因尚未证明。需工程接收者核对当前阻塞；本次只读监测，未执行恢复。详情见 Hub autonomy_sleep_wake_state.json。"
    if fields.get("research_supply_attention") == "true":
        return "研究供给检查要求关注，当前等待已需处理。需核对既有供给阻塞和下一动作；本次未增加预算或启动研究。详情见 Hub autonomy_sleep_wake_state.json。"
    if severity(text, category) in {"NORMAL_WAIT", "NORMAL_INTERNAL"}:
        return "工蜂监测已恢复正常，当前为常规研究等待。无需操作，重复健康状态不再通知。"
    return "工蜂监测出现新的待处理状态，需工程接收者核对既有阻塞；本次未执行恢复。详情见 Hub autonomy_sleep_wake_state.json。"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--category", default="owner_cron")
    parser.add_argument("--text", default="")
    parser.add_argument("--emit", action="store_true")
    args = parser.parse_args()
    decision = {}
    if not should_deliver(args.job_id, args.text, args.category, decision=decision):
        return 10
    if args.emit:
        if decision.get("reason") == "audit_failed":
            print("通知去重记录写入失败，本次无法保证静默或去重；需工程接收者检查记录存储。")
            if severity(args.text, args.category) in {"ERROR", "ATTENTION"}:
                print(owner_message(args.text, args.category))
        else:
            print(owner_message(args.text, args.category))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
