"""Local board adapter (13 machine records / 7+5 display views).

Read-only, incremental, stdlib only, loopback only. Station topology comes from
dashboard/PIPELINE.md only; original machine IDs and display groups stay separate.
"""
import hashlib
import http.server
import importlib.util
import json
import os
import socketserver
import sys
import threading
from datetime import datetime, timedelta, timezone

from view_contract import (pipeline_definition, machine_rows, current_registration,
                           current_execution, apply_current, fresh as observed_fresh)

ROOT = os.path.abspath(os.environ.get("QF_THIN_ROOT", os.path.join(os.path.dirname(__file__), "..")))
DASH = os.path.join(ROOT, "dashboard")
STATUS = os.path.join(DASH, "status.json")
PAGE = os.path.join(DASH, "index.html")
PIPE = os.path.join(DASH, "PIPELINE.md")
STATE = os.path.join(DASH, "board_state.json")
LOCK = os.path.join(DASH, "board.lock")
CFG = os.path.join(DASH, "board_config.json")
ITEMS = os.path.join(ROOT, "items")
HOST, PORT = "127.0.0.1", 8787
IDLE_MIN = 120
_SOURCE_HELPER = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "producer", "feedback_state.py"))
_SOURCE_READER = None


def hub_source(root):
    """Same full logical JSON/hash; modern caches use the fixed Core reader.

    This named Core helper must be an explicit fixed release dependency,
    never resolved from the data root or sys.path. Its read does not create a
    Store. The legacy identity path keeps its original 50KB/source-time rules.
    """
    global _SOURCE_READER
    feedback_path = os.path.join(root, "state", "hub_feedback.json")
    try:
        if os.path.islink(feedback_path) or os.path.islink(os.path.dirname(feedback_path)):
            raise OSError("feedback_cache_link")
        with open(feedback_path, "rb") as fh:
            meta_raw = fh.read(50001)
        if len(meta_raw) > 50000:
            return {}, {}, None
        feedback = json.loads(meta_raw)
        feedback = feedback if type(feedback) is dict else {}
    except (OSError, ValueError):
        meta_raw, feedback = None, {}
    modern = any(k in feedback for k in ("source_representation", "http_content_encoding",
        "http_wire_ref", "http_wire_bytes", "http_wire_sha256", "logical_bytes", "logical_sha256"))
    try:
        if modern:
            if _SOURCE_READER is None:
                if (os.path.islink(_SOURCE_HELPER) or os.path.islink(os.path.dirname(_SOURCE_HELPER))
                        or not os.path.isfile(_SOURCE_HELPER) or os.path.getsize(_SOURCE_HELPER) > 50000):
                    return {}, feedback, None
                spec = importlib.util.spec_from_file_location("_qf_board_feedback_source_v1", _SOURCE_HELPER)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                _SOURCE_READER = module.status_source
            doc, wire, representation, identity = _SOURCE_READER(root)
            with open(feedback_path, "rb") as fh:
                latest = fh.read(50001)
            if latest != meta_raw:
                current = json.loads(latest) if len(latest) <= 50000 else {}
                return {}, current if type(current) is dict else {}, None
            digest = (identity["logical_sha256"] if representation == "HTTP_BODY_AS_RECEIVED_GZIP"
                      else hashlib.sha256(wire).hexdigest())
            return doc, feedback, digest
        # Original pre-transport identity observations remain readable even
        # when the separate auth observation records 401/403 or REVOKED.
        path = os.path.join(root, "inbox", "hub_status.json")
        if os.path.islink(path) or os.path.islink(os.path.dirname(path)):
            return {}, feedback, None
        with open(path, "rb") as fh:
            raw = fh.read(50001)
        if not 0 < len(raw) <= 50000:
            return {}, feedback, None
        doc = json.loads(raw)
        return (doc, feedback, hashlib.sha256(raw).hexdigest()) if type(doc) is dict else ({}, feedback, None)
    except (OSError, ValueError, KeyError, AttributeError, ImportError, TypeError, SyntaxError):
        return {}, feedback, None


def z(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_z(s):
    """Tolerant parser: accepts both '...Z' and '+00:00' (with or without microseconds)."""
    s = str(s).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def mtime_z(p):
    return z(datetime.fromtimestamp(os.path.getmtime(p), timezone.utc)) if os.path.exists(p) else None


def read_json(p, default=None):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return default


def tail(path, offset):
    if not os.path.exists(path):
        return offset, []
    size = os.path.getsize(path)
    if size < offset:
        offset = 0
    with open(path, "rb") as fh:
        fh.seek(offset)
        chunk = fh.read()
    return size, [l for l in chunk.decode("utf-8", "replace").splitlines() if l.strip()]


def stations():
    return pipeline_definition(PIPE)["views"]


def build():
    now = datetime.now(timezone.utc)
    definition = pipeline_definition(PIPE)
    cfg = read_json(CFG, {}) or {}
    idle_limit = int(cfg.get("idle_minutes", IDLE_MIN))

    state = read_json(STATE, {}) or {}
    offsets = state.get("offsets", {})
    events = state.get("events", [])
    seen = {e["event_id"] for e in events}

    off, lines = tail(os.path.join(ROOT, "records", "qfthin_research.jsonl"), offsets.get("research", 0))
    offsets["research"] = off
    for line in lines:
        try:
            r = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        eid = "res:%s" % (r.get("package_id") or r.get("classification"))
        if eid not in seen:
            events.append({"event_id": eid, "kind": "research",
                           "at": r.get("recorded_at_utc"), "item": r.get("item")})
            seen.add(eid)

    roff, rlines = tail(os.path.join(ROOT, "handoff", "receipts.jsonl"), offsets.get("receipts", 0))
    offsets["receipts"] = roff
    for line in rlines:
        try:
            r = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        eid = "up:%s:%s" % (r.get("tag") or r.get("probe"), r.get("status"))
        if eid not in seen:
            events.append({"event_id": eid, "kind": "upload", "at": r.get("recorded_at"),
                           "status": r.get("status")})
            seen.add(eid)

    poff, plines = tail(os.path.join(ROOT, "handoff", "pairing_receipts.jsonl"), offsets.get("pairing", 0))
    offsets["pairing"] = poff
    pairing_state = state.get("pairing", {})
    for line in plines:
        try:
            r = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        resp = r.get("response") or {}
        if resp.get("status") == "CHALLENGED":
            pairing_state["challenged_at"] = r.get("at")
        if resp.get("status") == "RECEIVED":
            pairing_state["received_at"] = r.get("at")
            pairing_state["receipt_id"] = resp.get("receipt_id")
            pairing_state["registered"] = bool(resp.get("registered"))
    state["pairing"] = pairing_state

    events.sort(key=lambda e: e.get("at") or "")
    research = [e for e in events if e["kind"] == "research"]
    uploads = [e for e in events if e["kind"] == "upload"]
    last_research = research[-1]["at"] if research else None
    last_upload = uploads[-1]["at"] if uploads else None

    # Hub-side VERIFIED receipts (same source feeds P5)
    hub_verified_at = None
    v3 = os.path.join(ROOT, "handoff", "upload_log_v3.jsonl")
    if os.path.exists(v3):
        with open(v3, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except Exception:  # noqa: BLE001
                    continue
                if r.get("state") == "VERIFIED" or any(
                        isinstance(x, dict) and "VERIFIED" in str(x.get("body", ""))
                        for x in r.get("responses", [])):
                    hub_verified_at = r.get("at") or hub_verified_at

    n_research = 0
    rec_rows = []
    _rel = os.path.join(ROOT, "records", "qfthin_research.jsonl")
    if os.path.exists(_rel):
        with open(_rel, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    rec_rows.append(json.loads(line))
                except Exception:  # noqa: BLE001
                    continue
    n_research = sum(1 for r in rec_rows if r.get("classification") == "RESEARCH_ITEM")
    uniq_research = len({(r.get("param_id"), r.get("timerange"))
                         for r in rec_rows if r.get("classification") == "RESEARCH_ITEM"})
    replay_n = sum(1 for r in rec_rows if r.get("classification") == "DETERMINISM_REPLAY")
    diag_n = 1 if os.path.exists(os.path.join(ROOT, "handoff", "diag_receipt.json")) else 0

    pk_ok = pk_all = 0
    if os.path.exists(v3):
        with open(v3, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except Exception:  # noqa: BLE001
                    continue
                if r.get("state") or r.get("responses"):
                    pk_all += 1
                    if r.get("state") == "VERIFIED" or "VERIFIED" in json.dumps(r.get("responses", [])):
                        pk_ok += 1

    # resources: local measured, Hub side unknown
    try:
        import psutil
        cpu = psutil.cpu_percent(interval=0.3)
        mem = psutil.virtual_memory()
        dsk = psutil.disk_usage(ROOT)
        resources = {"local": {"cpu_pct": round(cpu, 1),
                               "mem_avail_pct": round(100 * mem.available / mem.total, 1),
                               "disk_free_gb": round(dsk.free / (1024 ** 3), 2),
                               "sampled_at": z(now)},
                     "hub": {"state": "待核", "note": "Hub-side resource counters are not exposed"},
                     "disk_forecast": {"sample_days": "<7", "state": "暂估/待核",
                                       "note": "no 7-day history yet; no 7-day trend is claimed"},
                     "slo": {"intake_99pct_7d": "待核（样本不足）",
                             "sim_slot_95pct_7d": "待核（样本及分母未齐）",
                             "definition_source": "Main SLO v1（目标非当前成绩）"},
                     "pass_rate": {"packages_verified": pk_ok, "packages_attempted": pk_all,
                                   "window": "累计原上传日志（非今日窗口）",
                                   "economics": "UNKNOWN（经济资格源未绑定）"}}
    except Exception:  # noqa: BLE001
        resources = {"local": {"cpu_pct": None, "mem_avail_pct": None, "disk_free_gb": None,
                               "sampled_at": z(now), "note": "psutil unavailable"},
                     "hub": {"state": "待核"}}

    hub_status, _hb, _source_sha = hub_source(ROOT)
    eng = {"last_at": None, "count": 0}
    _eng_p = os.path.join(ROOT, "records", "engineering_events.jsonl")
    if os.path.exists(_eng_p):
        with open(_eng_p, encoding="utf-8") as fh:
            for _line in fh:
                if not _line.strip():
                    continue
                try:
                    _e = json.loads(_line)
                except Exception:  # noqa: BLE001
                    continue
                eng["count"] += 1
                eng["last_at"] = _e.get("at") or eng["last_at"]

    hub_intake = hub_status.get("intake", {})
    hub_sim = hub_status.get("simulation", {})
    hub_orders = hub_status.get("orders", {})
    hub_rec = hub_status.get("reconcile", {})
    hub_intake = hub_intake if type(hub_intake) is dict else {}
    hub_sim = hub_sim if type(hub_sim) is dict else {}
    hub_orders = hub_orders if type(hub_orders) is dict else {}
    hub_rec = hub_rec if type(hub_rec) is dict else {}
    _prepared_runs = hub_sim.get("prepared_runs")
    if type(_prepared_runs) is not list or any(type(row) is not dict for row in _prepared_runs):
        _prepared_runs = []
    published_hash = (read_json(os.path.join(ROOT, "producer", "artifact_adoption.json"), {}) or {}).get("fetched", {}).get("PIPELINE.md", {}).get("sha256")
    pipeline = {"path": "dashboard/PIPELINE.md", "sha256": definition["sha256"],
                "bytes": definition["bytes"], "kind": definition["kind"],
                "published_sha256": published_hash,
                "definition_hash_matches_publication": bool(published_hash and published_hash == definition["sha256"]),
                "adoption_evidence": "EXTERNAL_RECEIPT_REQUIRED",
                "note": "已加载的定义原字节；采用须另核固定发布hash与现场回执"}


    cont = read_json(os.path.join(ROOT, "state", "continuation.json"), {}) or {}
    vv = read_json(os.path.join(ROOT, "producer", "vector_verify.json"), {}) or {}
    fa = read_json(os.path.join(ROOT, "probe", "funding_audit.json"), {}) or {}
    led = read_json(os.path.join(ROOT, "records", "data_ledger.json"), {}) or {}
    reg = read_json(os.path.join(ROOT, "inbox", "producer_registration.json"), {}) or {}
    pkg = os.path.join(ROOT, "packages")

    # stall detection
    active_jobs = [j for j in (cont.get("supply") or {}).get("jobs", [])
                   if j.get("status") == "RESEARCHING" and j.get("pid") and j.get("born")]
    running = bool(active_jobs and observed_fresh(cont.get("control_observed_at"), now))
    idle_minutes = None
    if last_research:
        idle_minutes = round((now - parse_z(last_research)).total_seconds() / 60, 1)
    wait_reason = cont.get("wait_reason") if isinstance(cont.get("wait_reason"), str) else None
    stall = {"threshold_minutes": idle_limit, "idle_minutes": idle_minutes,
             "running": running, "state": "unknown", "detail": ""}
    # adopt Main's official classifier when it accepts our snapshot; never guess
    official = None
    try:
        sys.path.insert(0, os.path.join(ROOT, "inbox", "main"))
        import research_activity_v1 as ra  # noqa: E402

        snap = cont.get("research_activity_snapshot")
        if not isinstance(snap, dict):
            raise ValueError("original_activity_snapshot_unavailable")
        official = ra.evaluate_research_activity(snap, now=z(now), previous=state.get("official_activity"))
        state["official_activity"] = official
    except Exception as e:  # noqa: BLE001
        official = {"state": "unavailable", "error": "%s: %s" % (type(e).__name__, e)}
    if official and official.get("state") == "unavailable":
        stall["official_error"] = official.get("error")
    if official and official.get("state") not in (None, "unavailable"):
        stall["official"] = {k: official.get(k) for k in
                             ("state", "color", "activity", "blocker", "first_blocker", "alarm_eligible")}
        # adopt Main's state name verbatim instead of re-mapping it
        stall["state"] = official.get("state") or stall["state"]
        stall["color"] = official.get("color")
        if official.get("blocker"):
            stall["detail"] = official["blocker"]
    if running:
        stall.update(state="running", detail="长任务有进度，不判空闲")
    elif wait_reason:
        stall.update(state="waiting", detail=wait_reason)
    elif idle_minutes is not None and idle_minutes <= idle_limit:
        stall.update(state="healthy", detail="在阈值内")
    else:
        stall.update(state="stalled",
                     detail="研究停摆：原因未知／已空闲 %s 分钟／负责者 local-01-qfthin／"
                            "下一动作：声明新批次或记录有效等待原因" % (idle_minutes if idle_minutes is not None else "未知"))

    # official verdict has the last word over the local fallback chain above
    if official and official.get("state") not in (None, "unavailable"):
        stall["state"] = official.get("state") or stall["state"]
        stall["color"] = official.get("color")
        if official.get("blocker"):
            stall["detail"] = official["blocker"]

    if not official or official.get("state") in (None, "unavailable"):
        # A collector failure is not a stopped producer. Preserve a confirmed
        # fault until a fresh original running/wait/recovery observation resolves it.
        source_at = cont.get("control_observed_at") or cont.get("checked_at")
        source_fresh = observed_fresh(source_at, now)
        previous_stall = state.get("last_stall", {})
        if not source_fresh:
            if previous_stall.get("color") == "red":
                stall = dict(previous_stall, source_stale=True)
            else:
                stall.update(state="unknown", color="gray", detail="待核：研究状态源缺失或陈旧，不推断停机")
        elif running:
            stall.update(state="running_observed", color="yellow", detail="在途子进程身份及控制轮询已观测；研究进度另验")
        elif wait_reason:
            nxt = cont.get("next_check_utc")
            try:
                bounded_next = 0 < (parse_z(nxt)-now).total_seconds() <= 86400
            except (ValueError, TypeError):
                bounded_next = False
            if cont.get("release_condition") and cont.get("waiting_owner") and bounded_next:
                stall.update(state="waiting", color="yellow", detail=wait_reason,
                             source_at=source_at, release_condition=cont["release_condition"], next_check_at=nxt)
            else:
                overdue = idle_minutes is not None and idle_minutes > idle_limit
                stall.update(state="stalled" if overdue else "unknown", color="red" if overdue else "yellow",
                             detail="研究停摆：无有效等待条件" if overdue else "待核：等待缺解除条件/责任程序/有效下次检查")
        else:
            stall["color"] = "red" if stall["state"] == "stalled" else "green" if stall["state"] == "healthy" else "gray"
    state["last_stall"] = dict(stall)

    ev = {
        "P1-data": (led.get("generated_at_utc"), "records/data_ledger.json", None,
                    "extend the three-pair ledger incrementally"),
        "P2-cost-bt": (last_research, "records/qfthin_research.jsonl", None,
                       "keep the declared grid running"),
        "P3-quality": (last_research, "records/qfthin_research.jsonl", None,
                       "apply frozen keep criteria per item"),
        "P4-pack-sign": (mtime_z(os.path.join(pkg, "local-01-qfthin-item5-P5.zip")),
                         "packages/*.zip", None, "re-sign from source when a package expires"),
        "P5-hub-accept": (hub_verified_at or last_upload or pairing_state.get("received_at"),
                          "handoff/upload_log_v3.jsonl", None,
                          "isolated DRYRUN is Main-side; wait for run/order feedback"),
        "P6-sim": ((_prepared_runs or [{}])[0].get("prepared_at") or hub_sim.get("source_at"),
                   "inbox/hub_status.json:simulation.prepared_runs",
                   None,
                   ("DRYRUN %s run=%s pkg=%s isolation=%s" % (
                       (_prepared_runs or [{}])[0].get("status"),
                       str((_prepared_runs or [{}])[0].get("run_id"))[:20],
                       str((_prepared_runs or [{}])[0].get("package_sha256"))[:16],
                       (_prepared_runs or [{}])[0].get("isolation"))
                    if _prepared_runs else
                    "待核：中枢尚未产出 prepared_runs")),
        "P7-recon": (hub_rec.get("source_at"), "inbox/hub_status.json:reconcile",
                     None if hub_rec.get("events") else
                     "待核：reconcile.state=%s，events 为空" % hub_rec.get("state"),
                     "有对账事件后一次消费并回写"),
        "M1-intake": (mtime_z(os.path.join(ROOT, "inbox", "endpoints.json")), "inbox/endpoints.json",
                      None, "receive Main's fixed PIPELINE/status_v1 sample"),
        "M2-build": (eng.get("last_at"), "records/engineering_events.jsonl",
                     None if eng.get("last_at") else "待核：无真实施工开始/结束事件（禁止用看板刷新充施工）",
                     "记录真实开工/结束/部署事件后再标绿"),
        "M3-audit": (None, None,
                     "待核：仅有合同自测（离线向量 15/15），无独审回执",
                     "等 Main 独立审计回执"),
        "M4-release": (None, None, None, "Main publishes; Git commit is not deployment"),
        "M5-knowledge": (None, None, None, "summaries go to Main's knowledge stream"),
    }

    out = []
    for st in definition["views"]:
        source_key = st.get("source_key", st["station_id"])
        at, ref, blocker, nxt = ev.get(source_key, (None, None, None, "no source"))
        stale = False
        if at:
            try:
                stale = (now - parse_z(at)).total_seconds() / 60 > st["stale_after_minutes"]
            except Exception:  # noqa: BLE001
                stale = True
        if blocker and str(blocker).startswith("待核"):
            color = "gray"          # missing source is not a confirmed fault
        elif blocker:
            color = "red"
        elif at is None:
            color = "gray"
        elif stale:
            color = "yellow"
        else:
            color = "green"
        if source_key == "P2-cost-bt" and stall["state"] == "stalled":
            color = "red"
            blocker = stall["detail"]
        activity = "running" if source_key == "P2-cost-bt" and running else (
            "idle" if at else "unknown")
        out.append({**st, "station_id": st["station_id"], "station_name": st["station_name"],
                    "line": st["line"], "color": color, "color_kind": st["color_kind"],
                    "owner": st["owner"], "last_evidence_at": at, "evidence_ref": ref,
                    "blocker": blocker or "", "next_action": nxt,
                    "stale_after_minutes": st["stale_after_minutes"], "activity": activity,
                    "stale": stale})

    items_done = 0
    for d in os.listdir(ITEMS):
        if os.path.exists(os.path.join(ITEMS, d, "result.json")):
            items_done += 1

    pkg_verified = hub_verified_at is not None
    summary_verified = False
    sr = os.path.join(ROOT, "handoff", "summary_receipts.jsonl")
    if os.path.exists(sr):
        with open(sr, encoding="utf-8") as fh:
            summary_verified = any("VERIFIED" in l for l in fh if l.strip())

    floor_items = [
        {"id": 1, "name": "自动续研",
         "history": 0,
         "health": "red" if stall["state"] == "stalled" else ("yellow" if stall["state"] == "waiting" else "green"),
         "note": "已证两次真实耗尽/16件自动后继；长作业通信与在途恢复未全部通过 => 完整性未达，记 0。当前%s" % (
             (stall["state"],))},
        {"id": 2, "name": "策略包成功接收", "history": 1 if pkg_verified else 0,
         "health": "green" if pkg_verified else "red",
         "note": "VERIFIED 回执；日摘要 %s" % ("VERIFIED" if summary_verified else "待核")},
        {"id": 3, "name": "真实策略模拟开平仓", "history": 1, "health": "red",
         "note": "历史两轮模拟已过=1；当前取同一原生运行/对账源，R40十轮进度另验"},
        {"id": 4, "name": "中枢脱离上传独立运行", "history": 0, "health": "gray", "note": "原完整独立运行验收未通过；部分观察见原回证"},
        {"id": 5, "name": "本人真实交易回执", "history": 0, "health": "gray", "note": "不下真单"},
    ]

    previous_current = state.get("current", {})
    live_reg = current_registration(_hb, _source_sha, now, previous_current.get("registration"))
    live_execution = current_execution(hub_status, now, previous_current.get("execution"))
    effective = apply_current(out, floor_items, live_reg, live_execution, stall)
    state["current"] = effective
    status = {
        "schema_version": 1,
        "generated_at": z(now),
        "source_list": [
            {"source_id": "research-jsonl", "source_at": last_research, "ref": "records/qfthin_research.jsonl"},
            {"source_id": "upload-receipts", "source_at": last_upload, "ref": "handoff/receipts.jsonl"},
            {"source_id": "pairing-receipts", "source_at": pairing_state.get("received_at"),
             "ref": "handoff/pairing_receipts.jsonl"},
            {"source_id": "contract-vectors", "source_at": mtime_z(os.path.join(ROOT, "inbox", "schema_v1.json")),
             "ref": "inbox/schema_v1.json"},
            {"source_id": "pipeline-definition", "source_at": mtime_z(PIPE), "ref": "dashboard/PIPELINE.md"},
        ],
        "stations": machine_rows(out, definition),
        "display_stations": out,
        "current": effective,
        "dispatch": {"instruction_id": "R34-diff", "receiver": "local-01-qfthin",
                     "sent": 1, "ack": "session_text_only", "execution": "partial"},
        "floor": {"items": floor_items, "history_score": sum(i["history"] for i in floor_items), "total": 5},
        "stall": stall,
        "supply": {
            "latest_result": (("%s @ %s → %s 笔 / %s" % (
                (rec_rows[-1].get("param_id") or "?"), (rec_rows[-1].get("timerange") or "?"),
                rec_rows[-1].get("metrics", {}).get("trades"),
                rec_rows[-1].get("metrics", {}).get("absolute_profit_usdt"))) if rec_rows else "无"),
            "next_candidate": (cont.get("next") or ["无"])[0] if cont.get("next") else "无（队列耗尽）",
            "ready_candidates": len(cont.get("pending") or []),
            "wait_reason": cont.get("wait_reason") or "无",
            "release": cont.get("release_condition") or "无",
            "next_auto": cont.get("next_check_utc") or "无",
            "natural_triggers": cont.get("natural_trigger_count", "UNKNOWN"),
        },
        "counts": {"research_records": n_research, "unique_candidates": uniq_research,
                   "determinism_replays": replay_n, "diagnostic_packages": diag_n,
                   "package_receipts": pk_all, "package_verified": pk_ok,
                   "note": "研究记录数 ≠ 唯一候选数：同一候选在不同批次/重封下会留多条记录"},
        "resources": resources,
        "pipeline": pipeline,
        "hub": {"projection_kind": hub_status.get("projection_kind"),
                "generated_at": hub_status.get("generated_at"),
                "state": "待核" if not hub_status else "已读"},
        "pairing": {"receipt_id": pairing_state.get("receipt_id"),
                    "received_at": pairing_state.get("received_at"),
                    "registered": live_reg.get("registered"),
                    "live_observed_at": live_reg.get("observed_at"),
                    "live_state": live_reg.get("state"), "color": live_reg.get("color")},
        "registration_consistency": {
            "inbox_status": reg.get("registration_status"),
            "inbox_receipt": reg.get("receipt_id"),
            "hub_projection_has_receipt": bool(reg.get("receipt_id") and reg["receipt_id"] in json.dumps(hub_status)),
            "current": effective["registration"],
            "verdict": ("HISTORICAL_RECEIPT_PRESENT" if reg.get("receipt_id") and reg["receipt_id"] in json.dumps(hub_status)
                        else "HISTORICAL_RECEIPT_UNCONFIRMED"),
        },
        "contract": {"vectors_sha256": vv.get("vector_sha256"), "vectors_ok": vv.get("ok"),
                     "contract_vectors_sha256": (read_json(os.path.join(ROOT, "producer", "pairing_spec_raw.json"), {}) or {}).get("contract_vectors_sha256")},
    }

    state["offsets"] = offsets
    state["events"] = events[-400:]
    tmp = STATUS + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(status, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, STATUS)
    with open(STATE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(state, fh, indent=2)
    write_page(status)
    return status


COLORS = {"green": "#1f9d55", "yellow": "#b7791f", "red": "#c53030", "gray": "#718096"}
LABEL = {"green": "正常", "yellow": "陈旧/等待", "red": "故障", "gray": "待核（缺源）"}
LABEL_ITEM = {"green": "正常", "yellow": "陈旧/等待", "red": "故障", "gray": "未启用"}


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def write_page(st):
    def card(s):
        return ('<div class="card" style="border-left:6px solid %s">'
                '<div class="hd">%s <span class="tag">%s</span></div>'
                '<div class="nm">%s</div>'
                '<div class="kv">负责：%s</div><div class="kv">证据：%s</div>'
                '<div class="kv">引用：%s</div><div class="kv">阻塞：%s</div>'
                '<div class="kv">下一步：%s</div><div class="kv">活动：%s%s</div></div>' % (
                    COLORS.get(s["color"], "#718096"), esc(s["station_id"]),
                    esc(LABEL.get(s["color"], s["color"])), esc(s["station_name"]),
                    esc(s["owner"]), esc(s["last_evidence_at"] or "—"),
                    esc(s["evidence_ref"] or "—"), esc(s["blocker"] or "无"),
                    esc(s["next_action"]), esc(s["activity"]),
                    "（陈旧）" if s.get("stale") else ""))

    prod = [card(s) for s in st.get("display_stations", st["stations"]) if s["line"] == "生产"]
    mgmt = [card(s) for s in st.get("display_stations", st["stations"]) if s["line"] == "管理"]
    rows = []
    for i in st["floor"]["items"]:
        rows.append('<tr><td>%d</td><td>%s</td><td>%s</td><td><b style="color:%s">%s</b></td><td>%s</td></tr>' % (
            i["id"], esc(i["name"]), "通过" if i["history"] else "未通过",
            COLORS.get(i["health"], "#718096"), esc(LABEL_ITEM.get(i["health"], i["health"])), esc(i["note"])))
    stl = st["stall"]
    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>qf_thin 工位看板</title><style>
body{font-family:"Microsoft YaHei",system-ui,sans-serif;margin:16px;background:#f7f8fa;color:#1a202c}
h1{font-size:18px;margin:0 0 6px}h2{font-size:14px;margin:14px 0 8px;color:#4a5568}
.row{display:flex;gap:10px;flex-wrap:wrap}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:10px;width:236px}
.hd{font-size:12px;color:#4a5568}.tag{font-size:11px;background:#edf2f7;border-radius:4px;padding:1px 5px}
.nm{font-size:15px;font-weight:600;margin:4px 0 6px}
.kv{font-size:12px;color:#4a5568;margin:1px 0;word-break:break-all}
table{border-collapse:collapse;background:#fff;font-size:13px}
td,th{border:1px solid #e2e8f0;padding:5px 8px;text-align:left}
.meta{font-size:12px;color:#718096;margin-top:10px}
.stall{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:10px;font-size:13px;margin:8px 0}
</style></head><body>
<h1>qf_thin 工位看板</h1>
<div class="meta">生成 %s · schema_v1 · 来源 PIPELINE.md（原机器ID与展示分组分列；发布采用另验）· 主线=技术，盈亏另列</div>
<div class="stall">停摆判定：<b style="color:%s">%s</b> · 阈值 %s 分钟 · 已空闲 %s 分钟 · %s</div>
<div class="stall">供给：最近结果 %s ｜ 下一候选 %s ｜ 就绪 %s ｜ 等待原因 %s ｜ 解除 %s ｜ 下次自动 %s ｜ 自然触发 %s</div>
<div class="stall">资源：工蜂 CPU %s%% · 内存余量 %s%% · D 余 %s GB（采样 %s）｜Hub：%s · 投影 %s @ %s
<br>通过率：%s/%s（窗口 %s，经济 %s）｜SLO：收包 %s · 模拟槽 %s（%s）｜磁盘预测：%s（样本 %s 天）</div>
<h2>生产线</h2><div class="row">%s</div>
<h2>管理线</h2><div class="row">%s</div>
<h2>五项（历史通过 / 当前健康分列）</h2>
<table><tr><th>#</th><th>项目</th><th>历史通过</th><th>当前健康</th><th>说明</th></tr>%s</table>
<div class="meta">指令 %s → %s · ACK %s · 执行 %s · 配对回执 %s · 当前登记 %s（与卡片/五项同源；历史回执不代当前）· R40十轮进度见中枢原生账，缺源 UNKNOWN</div>
</body></html>""" % (
        esc(st["generated_at"]),
        COLORS.get(stl.get("color") or ("red" if stl["state"] in ("stopped", "fault", "stalled")
                                        else "yellow" if stl["state"] in ("waiting", "pending", "idle")
                                        else "green"), "#b7791f"),
        esc(stl["state"]), stl["threshold_minutes"], esc(stl["idle_minutes"]),
        esc(stl["detail"]),
        esc(st["supply"]["latest_result"]), esc(st["supply"]["next_candidate"]),
        esc(st["supply"]["ready_candidates"]), esc(st["supply"]["wait_reason"]),
        esc(st["supply"]["release"]), esc(st["supply"]["next_auto"]),
        esc(st["supply"]["natural_triggers"]),
        esc(st["resources"]["local"].get("cpu_pct")), esc(st["resources"]["local"].get("mem_avail_pct")),
        esc(st["resources"]["local"].get("disk_free_gb")), esc(st["resources"]["local"].get("sampled_at")),
        esc(st["resources"]["hub"].get("state")), esc(st["hub"].get("projection_kind") or "—"),
        esc(st["hub"].get("generated_at") or "—"),
        esc(st["resources"]["pass_rate"]["packages_verified"]),
        esc(st["resources"]["pass_rate"]["packages_attempted"]),
        esc(st["resources"]["pass_rate"]["window"]), esc(st["resources"]["pass_rate"]["economics"]),
        esc(st["resources"]["slo"]["intake_99pct_7d"]), esc(st["resources"]["slo"]["sim_slot_95pct_7d"]),
        esc(st["resources"]["slo"]["definition_source"]),
        esc(st["resources"]["disk_forecast"]["state"]), esc(st["resources"]["disk_forecast"]["sample_days"]),
        "".join(prod), "".join(mgmt), "".join(rows),
        esc(st["dispatch"]["instruction_id"]), esc(st["dispatch"]["receiver"]),
        esc(st["dispatch"]["ack"]), esc(st["dispatch"]["execution"]),
        esc(st.get("pairing", {}).get("receipt_id") or "—"),
        ("是" if st["current"]["registration"]["registered"] is True else "否" if st["current"]["registration"]["registered"] is False else "待核"))
    tmp = PAGE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(html)
    os.replace(tmp, PAGE)


ALLOW = {"/": PAGE, "/index.html": PAGE, "/status.json": STATUS}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "qfthin-board"

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path not in ALLOW:
            self.send_error(404, "not found")
            return
        try:
            data = open(ALLOW[path], "rb").read()
        except Exception:  # noqa: BLE001
            self.send_error(500, "read error")
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if path.endswith(".json") else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        return


def loop(stop):
    while not stop.is_set():
        try:
            build()
        except Exception as e:  # noqa: BLE001
            print("build error", type(e).__name__, e, flush=True)
        stop.wait(60)


def main():
    os.makedirs(DASH, exist_ok=True)
    if "--once" in sys.argv:
        st = build()
        print(json.dumps({"generated_at": st["generated_at"], "stall": st["stall"]["state"],
                          "floor_history": st["floor"]["history_score"],
                          "stations": len(st["stations"])}, ensure_ascii=False))
        return
    if os.path.exists(LOCK):
        try:
            os.kill(int(open(LOCK).read().strip()), 0)
            print("already running")
            return
        except Exception:  # noqa: BLE001
            pass
    open(LOCK, "w").write(str(os.getpid()))
    build()
    stop = threading.Event()
    threading.Thread(target=loop, args=(stop,), daemon=True).start()
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer((HOST, PORT), Handler) as httpd:
        print("board on http://%s:%d" % (HOST, PORT), flush=True)
        try:
            httpd.serve_forever()
        finally:
            stop.set()
            try:
                os.remove(LOCK)
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    main()
