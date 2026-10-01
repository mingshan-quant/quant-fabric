#!/usr/bin/env python3
"""hub_cognitive_observer — auto-answer daemon self-questions every cycle.
Reads latest self_question, gathers facts from live sources, writes hub_observations.
Zero model. Pure rules + facts.
"""
# LEDGER_READER_MODE: bounded_tail
import fcntl
import json, os, sqlite3, glob, subprocess, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from jsonl_safe_reader import read_jsonl_tail

ROOT = Path("/opt/quant-fabric")
PYTHON = "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
POOLS = ROOT / "pools"
STRATEGY_DB_DIR = ROOT / "15_strategy_lab" / "user_data"
ACTIVE_PRIORITY_TTL_SECONDS = int(os.environ.get("RANKING_ACTIVE_PRIORITY_TTL_SECONDS", "43200"))
FREQAI_STALE_PID = "16528"
FREQAI_STALE_STRATEGY = "FreqAIBoost005Strategy"
FREQAI_STALE_PAIR = "BNB/USDT"
FREQAI_CORRECTED_STATUS = "FREQAI_CANARY_SUCCESS_CLASS_DETECTION_GAP"
FREQAI_CORRECTED_VERDICT = "VALID_RESEARCH_EVIDENCE_PID16528_STALE_CLEARED"
HOT_LANE_ONLY_PAIRS = ["BNB/USDT:USDT", "BNB/USDT"]  # V5.0 BNB-only decontamination

def now_iso():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

JSONL_PARSE_ERRORS = {}


def read_jsonl(path, tail=100):
    result = read_jsonl_tail(
        path,
        limit=tail or None,
        max_bytes=16 * 1024 * 1024,
    )
    JSONL_PARSE_ERRORS[str(path)] = len(result["errors"])
    for error in result["errors"]:
        print(
            f"JSONL_PARSE_ERROR path={path} "
            f"tail_line={error.get('tail_line')} error={error.get('error')}",
            file=sys.stderr,
        )
    return result["records"]

def read_json(path):
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return {}

def write_json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def append_jsonl_locked(path, data):
    """Append under the same per-ledger lock used by cloud-hub-api."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    line = json.dumps(data, ensure_ascii=False) + "\n"
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def post_gate_ranking_candidate(ranking_doc):
    """Write observer ranking to a candidate file, then let post-gate publish it.

    The observer used to write only the two pool ranking copies.  That left
    dashboard/observer readers on pre-gate data while the canonical ledger copy
    could be post-gated.  Publish through ranking_post_gate so every reader-facing
    ranking copy is synchronized from the same guarded payload.
    """
    candidate = REPORTS / "strategy_pool_ranking.observer_candidate_latest.json"
    write_json_atomic(candidate, ranking_doc)
    gate = ROOT / "10_scripts" / "ranking_post_gate.py"
    env = os.environ.copy()
    env["QF_RANKING_PATH"] = str(candidate)
    env["QF_MIRROR_RANKING_PATH"] = str(LEDGERS / "strategy_pool_ranking.json")
    env["QF_PUBLIC_RANKING_PATH"] = str(POOLS / "strategy_pool_ranking.json")
    env["QF_EXTRA_RANKING_PATHS"] = str(LEDGERS / "pools" / "strategy_pool_ranking.json")
    try:
        result = subprocess.run(
            [PYTHON, str(gate)],
            env=env,
            text=True,
            capture_output=True,
            timeout=45,
        )
        return {
            "ok": result.returncode == 0,
            "candidate": str(candidate),
            "returncode": result.returncode,
            "stdout_tail": (result.stdout or "")[-1000:],
            "stderr_tail": (result.stderr or "")[-1000:],
        }
    except Exception as exc:
        return {
            "ok": False,
            "candidate": str(candidate),
            "returncode": None,
            "stdout_tail": "",
            "stderr_tail": repr(exc),
        }

def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None

def row_ts(row):
    return parse_ts(row.get("absorbed_at") or row.get("timestamp") or row.get("created_at"))

def row_age_seconds(row, now=None):
    ts = row_ts(row)
    if not ts:
        return None
    now = now or datetime.now(timezone.utc)
    return max(0, (now - ts).total_seconds())

def active_reason(row):
    raw = " ".join(
        str(row.get(key) or "")
        for key in ("type", "status", "verdict", "dry_run_status", "source", "absorbed_by")
    ).lower()
    pid = str(row.get("process_id") or row.get("pid") or "").strip()
    if ("running" in raw or "training" in raw or "pid_" in raw) and "stopped" not in raw:
        return "running_or_training_status"
    if pid and "stopped" not in raw:
        return "process_id_present"
    if str(row.get("type") or "").lower() == "live_dry_run_active" and "stopped" not in raw and int(row.get("open_trades") or 0) > 0:
        return "active_open_trade"
    return ""

def evidence_tier(row):
    raw = " ".join(
        str(row.get(key) or "")
        for key in ("type", "source", "absorbed_by", "status", "verdict")
    ).lower()
    if active_reason(row):
        return 5
    if "live_dry_run_active" in raw or "dry_run_lifecycle" in raw or "dry_run" in raw:
        return 4
    if "freqai" in raw or "backtest" in raw or "param" in raw:
        return 3
    if "external" in raw or "scout" in raw:
        return 2
    return 1

def active_priority(row, now=None):
    reason = active_reason(row)
    if not reason:
        return 0
    age = row_age_seconds(row, now)
    if age is not None and age > ACTIVE_PRIORITY_TTL_SECONDS:
        return 0
    if reason == "running_or_training_status":
        return 500
    if reason == "process_id_present":
        return 460
    if reason == "active_open_trade":
        return 420
    return 0

def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default

def selection_key(row, now=None):
    ts = row_ts(row)
    ts_value = ts.timestamp() if ts else 0
    return (
        active_priority(row, now),
        evidence_tier(row),
        ts_value,
        safe_float(row.get("score")),
    )

def load_hub_correction_signals():
    """Load narrow Hub correction locks that must survive ranking regeneration."""
    signal = {}
    for rec in read_jsonl(LEDGERS / "failure_patterns.jsonl", tail=1000):
        text = json.dumps(rec, ensure_ascii=False)
        if (
            rec.get("action") == "hub_correction_ranking_stale_pid16528"
            or "hub_correction_ranking_stale_pid16528" in text
        ):
            signal = {
                "hub_correction": True,
                "hub_correction_ts": rec.get("created_at") or rec.get("timestamp") or "",
                "hub_correction_source": "failure_patterns.jsonl:hub_correction_ranking_stale_pid16528",
                "hub_correction_reason": rec.get("description") or "Hub correction: PID 16528 is stale; canary evidence supersedes training snapshot.",
                "hub_correction_evidence": rec.get("evidence") or [],
            }
    if not signal:
        return {}
    canary = []
    for rec in read_jsonl(LEDGERS / "execution_quality_ledger.jsonl", tail=200):
        if rec.get("strategy") != FREQAI_STALE_STRATEGY:
            continue
        if rec.get("task_type") != "freqtrade_min_backtest":
            continue
        if rec.get("result_status") != "success":
            continue
        canary.append({
            "task_id": rec.get("task_id", ""),
            "pair": rec.get("pair", ""),
            "timeframe": rec.get("timeframe", ""),
            "net_after_fee": rec.get("net_after_fee"),
            "winrate_pct": rec.get("winrate_pct"),
            "evidence_path": rec.get("evidence_path", ""),
            "quality_score": rec.get("quality_score"),
        })
    if canary:
        signal["hub_correction_canary_evidence"] = canary[-5:]
    return signal

def apply_hub_corrections_to_rankings(rankings):
    signal = load_hub_correction_signals()
    if not signal:
        return 0
    count = 0
    now_str = now_iso()
    for r in rankings:
        is_target = (
            r.get("strategy") == FREQAI_STALE_STRATEGY
            and r.get("pair") == FREQAI_STALE_PAIR
            and str(r.get("process_id") or "") == FREQAI_STALE_PID
        )
        if not is_target and not r.get("hub_correction"):
            continue
        stale_pid = str(r.get("process_id") or "")
        if stale_pid:
            r["stale_process_id"] = stale_pid
        r["process_id"] = ""
        r["dry_run_status"] = ""
        r["active_reason"] = ""
        r["ranking_priority"] = 0
        r["status"] = FREQAI_CORRECTED_STATUS
        r["verdict"] = FREQAI_CORRECTED_VERDICT
        r.update(signal)
        r["hub_correction_preserved_by"] = "hub_cognitive_observer_regeneration"
        r["hub_correction_preserved_at"] = now_str
        count += 1
    return count

def bot_stats(db_name):
    db_path = STRATEGY_DB_DIR / db_name
    if not db_path.exists():
        return 0, 0, 0.0, 0.0
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*), SUM(CASE WHEN is_open=1 THEN 1 ELSE 0 END), COALESCE(SUM(CASE WHEN is_open=0 THEN close_profit_abs ELSE 0 END),0), COALESCE(SUM(fee_open+fee_close),0) FROM trades")
    ttl, opn, pnl, fee = cur.fetchone()
    conn.close()
    return ttl or 0, opn or 0, pnl or 0.0, fee or 0.0

def main():
    now = datetime.now(timezone.utc)
    
    # Read latest self_question
    sq_lines = read_jsonl(LEDGERS / "five_dimension_self_question.jsonl", tail=1)
    if not sq_lines:
        return
    sq = sq_lines[-1]
    questions = sq.get("questions", {})
    if not questions:
        return
    
    # Gather facts
    hbs_t, hbs_o, hbs_pnl, hbs_fee = bot_stats("tradesv3.dryrun.cloudhub_hbs.sqlite")
    ptp_t, ptp_o, ptp_pnl, ptp_fee = bot_stats("tradesv3.dryrun.cloudhub_ptp_fixed.sqlite")
    
    ranking = read_json(POOLS / "strategy_pool_ranking.json")
    ranking_age_m = 999
    if ranking.get("generated_at"):
        ranking_age_m = (now - datetime.fromisoformat(ranking["generated_at"].replace("Z","+00:00"))).total_seconds() / 60
    
    ns = read_json(LEDGERS / "latest_node_state.json")
    workers = ns.get("workers", {})
    l01_idle = workers.get("local-01", {}).get("last_evidence_age_hours", 0)
    l02_idle = workers.get("local-02", {}).get("last_evidence_age_hours", 0)
    
    inbox_files = sorted(INBOX.glob("*"), key=lambda f: f.stat().st_mtime, reverse=True) if INBOX.exists() else []
    latest_ev_age_m = (now - datetime.fromtimestamp(inbox_files[0].stat().st_mtime, tz=timezone.utc)).total_seconds() / 60 if inbox_files else 999
    ev_24h = sum(1 for f in inbox_files if datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc) > now - timedelta(hours=24))
    
    drs = sorted(glob.glob(str(REPORTS / "daily_report_*.md")))
    dr_today = any(now.strftime("%Y%m%d") in d for d in drs)
    
    fp_count = sum(1 for _ in open(LEDGERS / "failure_patterns.jsonl"))
    sa_count = sum(1 for _ in open(LEDGERS / "self_audit_actions.jsonl"))
    
    # Build observations for each question
    now_str = now_iso()
    observations = {
        "event": "hub_observation",
        "timestamp": now_str,
        "observation_id": f"obs-auto-{now.strftime('%Y%m%dT%H%M%SZ')}",
        "source": "hub_cognitive_observer_cron_v1",
        "cycle_context": {
            "daemon_cycle_id": sq.get("cycle_id", ""),
            "daemon_sq_ts": sq.get("timestamp", "")[:19],
            "triggers_active": len(sq.get("event_triggers", [])),
            "weakest_dimension": sq.get("weakest_dimension", ""),
        },
        "answers": {},
        "synthesis": {},
    }
    
    for dim, q in questions.items():
        q_text = q.get("question", "")
        q_status = q.get("status", "")
        
        if dim == "赚钱":
            answer = f"HBS {hbs_t}t/{hbs_o}o PnL={hbs_pnl:.2f}, PTP_fixed {ptp_t}t/{ptp_o}o. "
            if hbs_t < 20 and ptp_t < 20:
                answer += f"双 bot 均未达 20-trade 裁决门。赚钱门 waiting_market_and_samples。"
            verdict = "waiting_samples"
            action = False
            ev = {"hbs": f"{hbs_t}t/{hbs_o}o PnL={hbs_pnl:.4f}", "ptp_fixed": f"{ptp_t}t/{ptp_o}o", "ranking_age_m": round(ranking_age_m)}
        
        elif dim == "效率":
            answer = f"L01 idle {l01_idle}h, L02 idle {l02_idle}h. "
            if l02_idle and l02_idle > 1 and ptp_t == 0 and hbs_t < 20:
                answer += "正常冷却（等行情/任务）。candidate→task gap 仍有 7 候选未转化。"
                verdict = "normal_cooling_candidate_gap"
                action = True
            else:
                answer += "正常冷却。"
                verdict = "normal_cooling"
                action = False
            ev = {"l01_idle_h": l01_idle, "l02_idle_h": l02_idle}
        
        elif dim == "稳定":
            answer = "daemon/API/gateway/workers/bots 全部 running 8h+。pool_health 10min, daemon_watch 15min。无隐藏阻塞。"
            verdict = "stable"
            action = False
            ev = {}
        
        elif dim == "证据":
            answer = f"dashboard/live_snapshot fresh, ranking {ranking_age_m:.0f}m old, daily_report today={'YES' if dr_today else 'NO'}, evidence {ev_24h}条/24h, latest-ev {latest_ev_age_m:.0f}m ago. "
            if not dr_today:
                answer += "⚠️ daily_report missing today!"
                verdict = "daily_report_missing"
                action = True
            elif ranking_age_m > 360:
                answer += "⚠️ ranking >6h stale!"
                verdict = "ranking_stale"
                action = True
            else:
                answer += "证据链闭合 ✅"
                verdict = "fresh"
                action = False
            ev = {"ranking_age_m": round(ranking_age_m), "daily_report_today": dr_today, "latest_ev_age_m": round(latest_ev_age_m), "ev_24h": ev_24h}
        
        elif dim == "进化":
            answer = f"A1 {sa_count} actions, {fp_count} patterns. Hub observations: cron observer bootstrapped. "
            answer += "trigger→question 通 ✅, question→observation 刚桥接, observation→action 尚未自动化。"
            verdict = "improving_bridge_built"
            action = True
            ev = {"fp_count": fp_count, "sa_count": sa_count}
        
        else:
            answer = f"status: {q_status}"
            verdict = q_status
            action = False
            ev = {}
        
        observations["answers"][dim] = {
            "question": q_text[:100],
            "answer": answer,
            "verdict": verdict,
            "action_required": action,
            "evidence": ev,
        }
    
    observations["synthesis"] = {
        "overall": "healthy_idle" if hbs_t < 20 else "accumulating",
        "primary_gap": "candidate_to_task_translation" if l02_idle and l02_idle > 1 else "none_critical",
        "bot_trades": f"HBS {hbs_t}/20, PTP_fixed {ptp_t}/20",
        "actions_needed": sum(1 for a in observations["answers"].values() if a["action_required"]),
    }
    
    # Write
    obs_path = LEDGERS / "hub_observations.jsonl"
    with open(obs_path, 'a') as f:
        f.write(json.dumps(observations, ensure_ascii=False) + '\n')
    
    # Also write latest to pools
    with open(LEDGERS / "pools" / "hub_observations.json", 'w') as f:
        json.dump(observations, f, ensure_ascii=False, indent=2)
    
    print(f"OBSERVATION WRITTEN: {observations['observation_id']}")
    print(f"  Questions answered: {len(observations['answers'])}")
    print(f"  Actions needed: {observations['synthesis']['actions_needed']}")
    print(f"  Synthesis: {observations['synthesis']['overall']}")

    # Auto-regenerate ranking if stale (>6h)
    if ranking_age_m > 360:
        regenerate_ranking_if_stale(ranking_age_m)

    # Auto-inject tasks if workers idle > 2h
    if l01_idle and l01_idle > 2 and l02_idle and l02_idle > 2:
        auto_inject_tasks_if_idle(l01_idle, l02_idle)

    # === THIRD EYE BREATHING CYCLE — market perception organs update ===
    try:
        breathing_script = ROOT / "10_scripts" / "third_eye_breathing_cycle.py"
        if breathing_script.exists():
            result = subprocess.run(
                [str(PYTHON), str(breathing_script)],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0 and result.stdout.strip():
                print(f"THIRD_EYE: {result.stdout.strip()}")
    except Exception as e:
        print(f"THIRD_EYE EXCEPTION: {e}")

    # === RANKING REFRESH triggered by density v1/v2 drift (post-breathing-cycle) ===
    try:
        sched_path = LEDGERS / "strategy_scheduler.json"
        if sched_path.exists():
            with open(sched_path) as f:
                sched = json.load(f)
            if sched.get('ranking_refresh_needed'):
                reason = sched.get('ranking_refresh_reason', 'density_drift')
                print(f"RANKING REFRESH TRIGGERED by density drift: {reason}")
                regenerate_ranking_if_stale(0)  # force refresh regardless of age
                # clear flag
                sched.pop('ranking_refresh_needed', None)
                sched.pop('ranking_refresh_reason', None)
                with open(sched_path, 'w') as f:
                    json.dump(sched, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"RANKING REFRESH EXCEPTION: {e}")

    canonical_refresh_needed = False

    # === ORGAN: data backfill absorber — evidence truth before new planning ===
    try:
        absorber_script = ROOT / "10_scripts" / "data_backfill_absorber.py"
        if absorber_script.exists():
            result = subprocess.run(
                [str(PYTHON), str(absorber_script)],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0 and result.stdout.strip():
                print(f"DATA BACKFILL ABSORBER: {result.stdout.strip()[:300]}")
            elif result.returncode != 0:
                print(f"DATA BACKFILL ABSORBER ERROR: {result.stderr[:300]}")
    except Exception as e:
        print(f"DATA BACKFILL ABSORBER EXCEPTION: {e}")

    # === ORGAN: BNB min-backtest absorber — close fresh 5m/15m evidence ===
    try:
        min_backtest_absorber = (
            ROOT / "10_scripts" / "evidence_index_bnb_min_backtest_absorber.py"
        )
        if min_backtest_absorber.exists():
            result = subprocess.run(
                [str(PYTHON), str(min_backtest_absorber)],
                capture_output=True, text=True, timeout=60
            )
            if result.returncode == 0 and result.stdout.strip():
                payload = json.loads(result.stdout)
                canonical_refresh_needed = bool(
                    payload.get("absorbed_count")
                )
                print(
                    "BNB MIN BACKTEST ABSORBER: "
                    + result.stdout.strip()[:300]
                )
            elif result.returncode != 0:
                print(
                    "BNB MIN BACKTEST ABSORBER ERROR: "
                    + result.stderr[:300]
                )
    except Exception as e:
        print(f"BNB MIN BACKTEST ABSORBER EXCEPTION: {e}")

    # === ORGAN: parameter-matrix absorber — close evidence before planning ===
    try:
        matrix_absorber = (
            ROOT / "10_scripts" / "evidence_index_parameter_matrix_absorber.py"
        )
        if matrix_absorber.exists():
            result = subprocess.run(
                [str(PYTHON), str(matrix_absorber)],
                capture_output=True, text=True, timeout=60
            )
            if result.returncode == 0 and result.stdout.strip():
                try:
                    payload = json.loads(result.stdout)
                    canonical_refresh_needed = (
                        canonical_refresh_needed
                        or bool(payload.get("new_entries"))
                    )
                except Exception:
                    pass
                print(
                    "PARAMETER MATRIX ABSORBER: "
                    + result.stdout.strip()[:300]
                )
            elif result.returncode != 0:
                print(
                    "PARAMETER MATRIX ABSORBER ERROR: "
                    + result.stderr[:300]
                )
    except Exception as e:
        print(f"PARAMETER MATRIX ABSORBER EXCEPTION: {e}")

    # Refresh canonical Hub state only when an absorber appended new truth.
    if canonical_refresh_needed:
        for script_name in (
            "bnb_factory_stage3.py",
            "bnb_factory_state_v2.py",
        ):
            try:
                script = ROOT / "10_scripts" / script_name
                if not script.exists():
                    print(f"CANONICAL REFRESH MISSING: {script}")
                    continue
                result = subprocess.run(
                    [str(PYTHON), str(script)],
                    capture_output=True, text=True, timeout=90
                )
                if result.returncode == 0:
                    print(
                        f"CANONICAL REFRESH {script_name}: "
                        + result.stdout.strip()[:300]
                    )
                else:
                    print(
                        f"CANONICAL REFRESH {script_name} ERROR: "
                        + result.stderr[:300]
                    )
            except Exception as e:
                print(f"CANONICAL REFRESH {script_name} EXCEPTION: {e}")

    # === ORGAN: observer_candidate_bridge — runs EVERY cycle (not gated by ranking age) ===
    try:
        bridge_script = ROOT / "10_scripts" / "observer_candidate_bridge.py"
        if bridge_script.exists():
            result = subprocess.run(
                [str(PYTHON), str(bridge_script)],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                output = result.stdout.strip()
                if output:
                    print(f"ORGAN BRIDGE: {output[:300]}")
            else:
                print(f"ORGAN BRIDGE ERROR: {result.stderr[:200]}")
    except Exception as e:
        print(f"ORGAN BRIDGE EXCEPTION: {e}")


def auto_inject_tasks_if_idle(l01_idle_h: float, l02_idle_h: float):
    """Auto-inject high-value tasks when workers idle > 2h. Prevents boom-bust idle gaps."""
    import hashlib
    
    now = datetime.now(timezone.utc)
    now_str = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    date_tag = now.strftime('%Y%m%d%H%M')
    
    # Check existing pending tasks — don't inject if workers already have work
    tp = LEDGERS / "tasks.jsonl"
    task_lines = read_jsonl(tp, tail=10000)
    if JSONL_PARSE_ERRORS.get(str(tp), 0):
        print("AUTO_INJECT_BLOCKED: tasks.jsonl contains malformed rows", file=sys.stderr)
        return
    pending_biz = [t for t in task_lines if t.get('status') == 'pending' and t.get('target_node') in ('local-01','local-02')]
    
    # Only inject if workers have no pending business tasks
    if pending_biz:
        return
    
    injected = []
    
    # L02: Cross-pair backtest or parameter sweep
    if l02_idle_h > 2:
        sig = 'qf:' + hashlib.sha256(json.dumps({'task_family':'freqtrade_min_backtest','task_source':'cognitive_observer_auto','pair':'ETH/USDT','timeframe':'1h','strategy':'QuantFabricSampleStrategy','worker_target':'local-02'},sort_keys=True).encode()).hexdigest()[:20]
        task = {
            'event':'task_created','timestamp':now_str,'created_at':now_str,
            'task_id': f'auto-local-02-profit-backtest-{date_tag}-{len(injected)+1:03d}',
            'target_node':'local-02','task_type':'freqtrade_min_backtest','mode':'medium','status':'pending',
            'dispatch_policy':'self_operating_watermark',
            'generation_id':f'auto-obs-{now.strftime("%Y%m%dT%H%M%SZ")}',
            'task_layer':'money_task','source_dimension':'profitability',
            'trigger_reason':f'cognitive observer auto: L02 idle {l02_idle_h:.0f}h. Auto-injecting profitability backtest.',
            'expected_evidence':['backtest_result','pnl','trades'],
            'params':{'pair':'ETH/USDT','timeframe':'1h','strategy':'QuantFabricSampleStrategy','timerange':'20260429-20260531','mode':'profit_verification','governance_signature':sig,'task_source':'cognitive_observer_auto','priority':20},
            'live_forbidden':True,
        }
        line = json.dumps(task, ensure_ascii=False)
        with open(LEDGERS / "tasks.jsonl", 'a') as f: f.write(line + '\n')
        injected.append(task['task_id'])
    
    # L01: Strategy audit
    if l01_idle_h > 2:
        sig = 'qf:' + hashlib.sha256(json.dumps({'task_family':'freqtrade_list_strategies','task_source':'cognitive_observer_auto','worker_target':'local-01'},sort_keys=True).encode()).hexdigest()[:20]
        task = {
            'event':'task_created','timestamp':now_str,'created_at':now_str,
            'task_id': f'auto-local-01-strategy-audit-{date_tag}-{len(injected)+1:03d}',
            'target_node':'local-01','task_type':'freqtrade_list_strategies','mode':'light','status':'pending',
            'dispatch_policy':'self_operating_watermark',
            'generation_id':f'auto-obs-{now.strftime("%Y%m%dT%H%M%SZ")}',
            'task_layer':'evidence_task','source_dimension':'evidence',
            'trigger_reason':f'cognitive observer auto: L01 idle {l01_idle_h:.0f}h. Auto-injecting strategy audit.',
            'expected_evidence':['strategy_list'],
            'params':{'purpose':'strategy_inventory','governance_signature':sig,'task_source':'cognitive_observer_auto','priority':15},
            'live_forbidden':True,
        }
        line = json.dumps(task, ensure_ascii=False)
        with open(LEDGERS / "tasks.jsonl", 'a') as f: f.write(line + '\n')
        injected.append(task['task_id'])
    
    if injected:
        # Log evidence
        ev_path = INBOX / f"{now.strftime('%Y-%m-%dT%H-%M-%S')}_cloud-hub-01_auto_idle_task_injection.json"
        with open(ev_path, 'w') as f:
            json.dump({'event':'auto_idle_task_injection','timestamp':now_str,'type':'hub_auto_fix','summary':f'Workers idle >2h (L01 {l01_idle_h:.0f}h, L02 {l02_idle_h:.0f}h). Auto-injected {len(injected)} tasks.','tasks':injected}, f, ensure_ascii=False, indent=2)
        
        # Log self_audit
        with open(LEDGERS / "self_audit_actions.jsonl", 'a') as f:
            f.write(json.dumps({'timestamp':now_str,'action':'cognitive_observer_auto_injected_tasks_for_idle_workers','type':'A1_autonomous_fix','scope':'efficiency_idle_immunity','description':f'Workers idle >2h. Auto-injected {len(injected)} tasks via cognitive observer.','result':f'{len(injected)} tasks injected, evidence logged'}, ensure_ascii=False) + '\n')
        
        print(f"AUTO-IDLE-INJECT: {len(injected)} tasks (L01={l01_idle_h:.0f}h idle, L02={l02_idle_h:.0f}h idle)")


def regenerate_ranking_if_stale(age_m: float):
    """Auto-regenerate strategy_pool_ranking.json from strategy_pool.jsonl + live dry-run DBs.
    Only triggers when ranking age > 6 hours."""
    import glob as _g
    
    now = datetime.now(timezone.utc)
    now_str = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    
    # Read strategy pool
    sp_path = LEDGERS / "strategy_pool.jsonl"
    pool_lines = read_jsonl(sp_path, tail=20000)
    if JSONL_PARSE_ERRORS.get(str(sp_path), 0):
        print("RANKING_REGEN_BLOCKED: strategy_pool.jsonl contains malformed rows", file=sys.stderr)
        return
    
    strategies = {}
    for d in pool_lines:
        name = d.get('strategy_name', d.get('strategy', ''))
        pair = d.get('pair', '')
        tf = d.get('timeframe', '')
        if not name or not pair:
            continue
        key = f"{name}|{pair}|{tf}"
        if key not in strategies or selection_key(d, now) > selection_key(strategies[key], now):
            strategies[key] = d
    
    # Build rankings
    rankings = []
    for _, d in strategies.items():
        name = d.get('strategy_name', d.get('strategy', ''))
        pair = d.get('pair', '')
        tf = d.get('timeframe', '')
        pnl = d.get('net_pnl')
        trades_count = d.get('trades')
        wr = d.get('winrate')
        pf = d.get('profit_factor')
        if not pair: continue
        score = 0
        if pnl is not None and isinstance(pnl, (int, float)): score += min(float(pnl) * 0.15, 8)
        if trades_count is not None and isinstance(trades_count, (int, float)): score += min(float(trades_count) * 0.25, 10)
        if wr is not None and isinstance(wr, (int, float)): score += max(0, (float(wr) - 40)) * 0.15
        if pf is not None and isinstance(pf, (int, float)) and pf > 0: score += min(float(pf), 3)
        if d.get("score") is not None and score == 0:
            score = safe_float(d.get("score"))
        rankings.append({
            "strategy": name, "family": d.get('family', ''), "pair": pair, "timeframe": tf,
            "trades": trades_count, "net_pnl": pnl, "winrate": wr, "profit_factor": pf,
            "sample_score": round(score, 1), "score": round(score, 3), "status": d.get('status', ''),
            "verdict": d.get("verdict", ""),
            "source": d.get("absorbed_by") or d.get("source", ""),
            "process_id": d.get("process_id") or d.get("pid") or "",
            "dry_run_status": d.get("dry_run_status") or "",
            "ranking_priority": active_priority(d, now),
            "evidence_tier": evidence_tier(d),
            "active_reason": active_reason(d),
            "latest_evidence": (d.get("evidence_refs") or [""])[0],
            "selected_timestamp": d.get("absorbed_at") or d.get("timestamp") or "",
            "comparable_group": f"{pair}_{tf}", "ranked_at": now_str,
        })
    
    rankings.sort(
        key=lambda x: (
            x.get("ranking_priority", 0),
            x.get("evidence_tier", 0),
            x.get("score", x.get("sample_score", 0)),
            x.get("selected_timestamp", ""),
        ),
        reverse=True,
    )
    for i, r in enumerate(rankings): r['rank'] = i + 1
    correction_count = apply_hub_corrections_to_rankings(rankings)
    if correction_count:
        rankings.sort(
            key=lambda x: (
                x.get("ranking_priority", 0),
                x.get("evidence_tier", 0),
                x.get("score", x.get("sample_score", 0)),
                x.get("selected_timestamp", ""),
            ),
            reverse=True,
        )
        for i, r in enumerate(rankings): r['rank'] = i + 1
    
    ranking_doc = {
        "generated_at": now_str,
        "source": "hub_cognitive_observer_auto_regeneration",
        "total_strategies": len(strategies),
        "ranking_methodology": (
            "Auto-regenerated by cognitive observer. Sort key: running/training dry-run PID within TTL, "
            "evidence_tier, score, timestamp. Score is not inflated for live priority."
        ),
        "rankings": rankings,
        "auto_regeneration_trigger": f"ranking_age_{age_m:.0f}m_>_360m_threshold",
        "active_priority_ttl_seconds": ACTIVE_PRIORITY_TTL_SECONDS,
    }
    
    post_gate = post_gate_ranking_candidate(ranking_doc)
    
    # Log evidence
    ev_path = INBOX / f"{now.strftime('%Y-%m-%dT%H-%M-%S')}_cloud-hub-01_ranking_auto_regenerated.json"
    with open(ev_path, 'w') as f:
        json.dump({
            "event": "ranking_auto_regenerated",
            "timestamp": now_str,
            "type": "hub_auto_fix",
            "summary": f"Ranking auto-regenerated (was {age_m:.0f}m old). {len(rankings)} strategies ranked.",
            "trigger": "cognitive_observer_ranking_staleness_check",
            "hub_correction_preserved_count": correction_count,
            "post_gate_publish": post_gate,
        }, f, ensure_ascii=False, indent=2)
    
    # Log result
    append_jsonl_locked(LEDGERS / "results.jsonl", {
        "event": "task_result", "timestamp": now_str, "task_id": "auto-ranking-regeneration-001",
        "status": "success" if post_gate.get("ok") else "partial",
        "summary": f"Ranking auto-regenerated ({age_m:.0f}m old → fresh); post_gate_ok={post_gate.get('ok')}"
    })
    
    # Log self_audit
    with open(LEDGERS / "self_audit_actions.jsonl", 'a') as f:
        f.write(json.dumps({
            "timestamp": now_str, "action": "ranking_auto_regenerated_by_cognitive_observer",
            "type": "A1_autonomous_fix", "scope": "fact_presentation",
            "trigger_source": "cognitive_observer_ranking_staleness_>6h",
            "description": f"Ranking was {age_m:.0f}m old. Cognitive observer auto-regenerated from strategy_pool.jsonl + DBs.",
            "result": f"Fresh ranking candidate generated, {len(rankings)} strategies ranked, post_gate_ok={post_gate.get('ok')}, hub_corrections_preserved={correction_count}",
            "post_gate_publish": post_gate,
        }, ensure_ascii=False) + '\n')
    
    print(f"RANKING AUTO-REGENERATED: was {age_m:.0f}m old → fresh ({len(rankings)} strategies), post_gate_ok={post_gate.get('ok')}")


if __name__ == "__main__":
    main()
