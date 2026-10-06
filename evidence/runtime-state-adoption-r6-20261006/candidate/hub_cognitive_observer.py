#!/usr/bin/env python3
"""hub_cognitive_observer — auto-answer daemon self-questions every cycle.
Reads latest self_question, gathers facts from live sources, writes hub_observations.
Zero model. Pure rules + facts.
"""
# LEDGER_READER_MODE: bounded_tail
import fcntl
import hashlib
import json, os, glob, subprocess, sys
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from jsonl_safe_reader import read_jsonl_tail

ROOT = Path("/opt/quant-fabric")
PYTHON = "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
POOLS = ROOT / "pools"
ACTIVE_PRIORITY_TTL_SECONDS = int(os.environ.get("RANKING_ACTIVE_PRIORITY_TTL_SECONDS", "43200"))
FREQAI_STALE_PID = "16528"
FREQAI_STALE_STRATEGY = "FreqAIBoost005Strategy"
FREQAI_STALE_PAIR = "BNB/USDT"
FREQAI_CORRECTED_STATUS = "FREQAI_CANARY_SUCCESS_CLASS_DETECTION_GAP"
FREQAI_CORRECTED_VERDICT = "VALID_RESEARCH_EVIDENCE_PID16528_STALE_CLEARED"
CONTROL_CYCLE_LOCK = Path("/run/lock/quant-fabric-canonical-control-cycle.lock")
OBSERVATION_APPEND_STATE = LEDGERS / "hub_observation_append_state.json"


def run_github_delivery_consumer(root, python, *, runner=None):
    import hashlib, types, time
    started=time.monotonic();outer_deadline=started+50;bound=None
    try:
        if str(python)!='/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11':
            raise ValueError('ACTUAL_PARENT_ENTRY_CONFLICT')
        pp=Path(python)
        if pp.resolve(strict=True)!=pp or pp.stat().st_size!=21609352 or hashlib.sha256(pp.read_bytes()).hexdigest()!='6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e':
            raise ValueError('ACTUAL_PARENT_BINARY_PIN')
        root=Path(root);prefix=root/'10_scripts/github_delivery_state_r5'
        loader=prefix/'trusted_parent.py'
        if loader.resolve(strict=True)!=loader:raise ValueError('FIXED_PARENT_LOADER_PATH')
        raw=loader.read_bytes()
        if len(raw)>65536 or hashlib.sha256(raw).hexdigest()!='baeb9c95bae7ddc615d115bbc26e87dd2db0ed6075a540731b29680c866e4744':raise ValueError('FIXED_PARENT_LOADER_PIN')
        module=types.ModuleType('_original_observer_bound_state');module.__file__=str(loader)
        exec(compile(raw,str(loader),'exec'),module.__dict__)
        bound=module.BoundParent(root,prefix/'release.json','9951f42495abce0e9a89db5312a5647f7b2c75a085d7a14fbdffd7ae7c45113b')
        binding_path=root/'04_reports/github_delivery_receiver_install/receipt.json'
        binding=json.loads(module.read(binding_path));transaction=binding['transaction']
        if len(transaction)!=64 or any(c not in '0123456789abcdef' for c in transaction):raise ValueError('INSTALL_TRANSACTION_INVALID')
        journal=json.loads(module.read(binding_path.parent/('transaction-'+transaction+'.json')))
        if journal.get('status')!='COMMITTED' or journal.get('schema')!='quant-fabric/github-receiver-install-transaction/4':
            raise ValueError('INSTALL_RECOVERY_REQUIRED')
        observer=root/'10_scripts/hub_cognitive_observer.py'
        if Path(__file__).resolve(strict=True)!=observer or hashlib.sha256(module.read(observer)).hexdigest()!=binding['observer_sha256']:
            raise ValueError('ACTUAL_OBSERVER_SOURCE_CONFLICT')
        config=root/'09_configs/github-delivery/receiver.json'
        script=root/'10_scripts/hub_github_delivery.py'
        if hashlib.sha256(module.read(config)).hexdigest()!=binding['config_sha256'] or hashlib.sha256(module.read(script)).hexdigest()!=binding['receiver_sha256']:
            raise ValueError('INSTALL_BINDING_CONFLICT')
        parent=prefix/'parent_launch.py';parent_raw=module.read(parent)
        if hashlib.sha256(parent_raw).hexdigest()!='2c93fd9493bd350a71d47f93ad6e488b6ad3a7063aaf3d99a50b536e5d7e8bc5':raise ValueError('FIXED_PARENT_LAUNCH_PIN')
        receiver=bound.load();bound.assert_intact()
        bootstrap=("import hashlib,sys;from pathlib import Path;p=Path("+repr(str(parent))+");"
            "assert p.resolve(strict=True)==p;raw=p.read_bytes();assert len(raw)<=65536;"
            "assert hashlib.sha256(raw).hexdigest()=='2c93fd9493bd350a71d47f93ad6e488b6ad3a7063aaf3d99a50b536e5d7e8bc5';"
            "g={'__name__':'__main__','__file__':str(p)};exec(compile(raw,str(p),'exec'),g)")
        command=[str(python),'-B','-I','-S','-c',bootstrap,str(root),'9951f42495abce0e9a89db5312a5647f7b2c75a085d7a14fbdffd7ae7c45113b',str(outer_deadline)]
        env={**os.environ,'QF_DELIVERY_TRIGGER':'hub_cognitive_observer','QF_RECEIVER_SUPERVISED_GROUP':'1',
             'QF_RECEIVER_SUPERVISOR_PID':str(os.getpid())}
        remaining=outer_deadline-time.monotonic()-2
        if remaining<=0:raise ValueError('ORIGINAL_SUPERVISOR_BUDGET_EXHAUSTED')
        if runner is None:
            code,raw=receiver.bounded_process(command,env,remaining,65536)
            result=subprocess.CompletedProcess(command,code,raw.decode())
        else:
            result=runner(command,capture_output=True,text=True,timeout=remaining,env=env)
        bound.assert_intact()
        if len(result.stdout)>65536:raise ValueError('OUTPUT_LIMIT')
        payload=json.loads(result.stdout)
        if (not isinstance(payload,dict) or payload.get('status') not in ('COMPLETED','FAILED_CLOSED','POLL_INTERVAL_NOT_DUE') or
            payload.get('production_execution') is not False or payload.get('economic_evidence_created') is not False or
            payload.get('independent_acceptance',False) is not False):raise ValueError('CHILD_RECEIPT_SCOPE_INVALID')
        if result.returncode!=0 and payload.get('status')!='FAILED_CLOSED':raise ValueError('CHILD_FAILED_WITHOUT_RECEIPT')
    except Exception as exc:
        payload={'status':'CONSUMER_FAILURE','error_class':type(exc).__name__}
    finally:
        if bound is not None:bound.close()
    print('GITHUB_DELIVERY_CONSUMER '+json.dumps(payload,sort_keys=True))
    return payload

def run_third_eye_consumer(root, python, *, runner=subprocess.run):
    """Keep the existing invocation, but bind and expose its scoped read receipt."""
    script = Path(root)/'10_scripts/third_eye_breathing_cycle.py'
    request_id = uuid.uuid4().hex
    started = datetime.now(timezone.utc)
    try:
        expected = hashlib.sha256(script.read_bytes()).hexdigest()
        result = runner([str(python), str(script)], capture_output=True, text=True, timeout=30,
                        env={**os.environ, 'QF_THIRD_EYE_REQUEST_ID': request_id})
        if result.returncode != 0:
            raise ValueError('CHILD_EXIT_'+str(result.returncode))
        if len(result.stdout) > 65536:
            raise ValueError('OUTPUT_EXCEEDS_BOUND')
        marker = 'THIRD_EYE_OPERATING_REPORT '
        records = [json.loads(line[len(marker):]) for line in result.stdout.splitlines() if line.startswith(marker)]
        if len(records) != 1:
            raise ValueError('CONSUMER_RECEIPT_MISSING_OR_DUPLICATE')
        receipt = records[0]
        observed = datetime.fromisoformat(receipt['observed_at'].replace('Z', '+00:00'))
        if (receipt.get('schema') != 'third_eye_operating_report_receipt_v1' or
                receipt.get('request_id') != request_id or receipt.get('consumer_source_sha256') != expected or
                hashlib.sha256(script.read_bytes()).hexdigest() != expected or
                observed.tzinfo is None or not started-timedelta(seconds=1) <= observed <= datetime.now(timezone.utc)+timedelta(seconds=1) or
                receipt.get('model_call_executed') is not False or receipt.get('economic_evidence_created') is not False or
                receipt.get('persistence_action') not in ('state_change', 'six_hour_heartbeat', 'unchanged_skip') or
                receipt.get('status') != receipt.get('operating_report', {}).get('status') or
                receipt.get('observation_id') != receipt.get('operating_report', {}).get('observation_id') or
                receipt.get('status') not in ('SOURCE_OR_COVERAGE_UNKNOWN', 'PENDING_NEXT_NATURAL_SEAL',
                    'NO_EVALUABLE_DEVELOPMENT_RESULT_IN_WINDOW', 'DEVELOPMENT_RESULTS_OBSERVED')):
            raise ValueError('CONSUMER_RECEIPT_BINDING_INVALID')
        print('THIRD_EYE: '+result.stdout.strip())
        outcome = {'event':'third_eye_report_consumed', 'request_id':request_id,
                   'status':receipt['status'], 'observation_id':receipt['observation_id'],
                   'consumer_source_sha256':expected, 'persistence_action':receipt['persistence_action'],
                   'economic_acceptance':False}
    except Exception as exc:
        # Existing observer/log consumer keeps running; failure is never "healthy".
        outcome = {'event':'third_eye_report_consumption_failed', 'request_id':request_id,
                   'status':'UNKNOWN_CONSUMER_FAILURE', 'error_class':type(exc).__name__,
                   'reason':str(exc) if isinstance(exc, ValueError) else 'CHILD_OR_RECEIPT_UNAVAILABLE',
                   'economic_acceptance':False}
        print('THIRD_EYE_FAILED '+json.dumps(outcome, sort_keys=True), file=sys.stderr)
    print('THIRD_EYE_CONSUMER '+json.dumps(outcome, sort_keys=True))
    return outcome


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


def service_status(name):
    result = subprocess.run(
        ["systemctl", "is-active", name],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    return result.stdout.strip() or f"rc={result.returncode}"


def worker_heartbeat_ok(row, reference, max_age_seconds=1800):
    explicit = row.get("heartbeat_ok")
    if explicit is not None:
        return bool(explicit)
    try:
        timestamp = datetime.fromisoformat(
            str(row.get("timestamp") or row.get("last_seen") or "").replace(
                "Z", "+00:00"
            )
        ).astimezone(timezone.utc)
    except Exception:
        return False
    return (reference - timestamp).total_seconds() <= max_age_seconds


def append_observation_on_change_or_heartbeat(path, observation):
    stable = {
        "answers": {
            key: {
                "verdict": value.get("verdict"),
                "action_required": value.get("action_required"),
            }
            for key, value in sorted((observation.get("answers") or {}).items())
        },
        "synthesis": observation.get("synthesis") or {},
    }
    fingerprint = hashlib.sha256(
        json.dumps(stable, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    previous = read_json(OBSERVATION_APPEND_STATE)
    try:
        last_at = datetime.fromisoformat(
            str(previous.get("last_appended_at") or "").replace("Z", "+00:00")
        ).astimezone(timezone.utc)
    except Exception:
        last_at = None
    heartbeat_due = bool(
        not last_at or datetime.now(timezone.utc) - last_at >= timedelta(hours=6)
    )
    changed = fingerprint != previous.get("fingerprint")
    if changed or heartbeat_due:
        append_jsonl_locked(path, observation)
        write_json_atomic(OBSERVATION_APPEND_STATE, {
            "fingerprint": fingerprint,
            "last_appended_at": observation.get("timestamp"),
            "write_reason": "state_change" if changed else "heartbeat",
        })
        return "state_change" if changed else "heartbeat"
    return "unchanged"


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

def main():
    CONTROL_CYCLE_LOCK.parent.mkdir(parents=True, exist_ok=True)
    cycle_lock = CONTROL_CYCLE_LOCK.open("a+", encoding="utf-8")
    try:
        fcntl.flock(cycle_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("CONTROL_CYCLE_SKIPPED: canonical observer cycle already running")
        return
    now = datetime.now(timezone.utc)
    run_github_delivery_consumer(ROOT, PYTHON)
    
    # Read latest self_question
    sq_lines = read_jsonl(LEDGERS / "five_dimension_self_question.jsonl", tail=1)
    if not sq_lines:
        return
    sq = sq_lines[-1]
    questions = sq.get("questions", {})
    if not questions:
        return
    
    # Gather facts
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
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    level_gate = factory.get("level_gate") if isinstance(factory.get("level_gate"), dict) else {}
    supply = read_json(LEDGERS / "strategy_hypothesis_supply_state.json")
    eligible_candidates = sum(
        1 for row in supply.get("blueprint_evaluations") or []
        if row.get("eligible") is True
    )
    hard_gates = {
        "verified_positive": int(factory.get("verified_positive") or 0),
        "forward_candidate": int(factory.get("forward_candidate") or 0),
        "live_small_readiness": factory.get("live_small_readiness") or "NOT_READY",
    }
    services = {
        "api": service_status("cloud-hub-api.service"),
        "daemon": service_status("quant-fabric-self-operating-daemon.service"),
        "gateway": service_status("hermes-gateway-cloud-hub.service"),
        "crond": service_status("crond.service"),
    }
    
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
            answer = (
                f"BNB HOT canonical level={level_gate.get('current_level', 'UNKNOWN')}; "
                f"verified_positive={hard_gates['verified_positive']}, "
                f"forward_candidate={hard_gates['forward_candidate']}, "
                f"live_small={hard_gates['live_small_readiness']}."
            )
            verdict = "canonical_hard_gates_blocked"
            action = False
            ev = dict(hard_gates, current_level=level_gate.get("current_level"))
        
        elif dim == "效率":
            answer = (
                f"L01 idle {l01_idle}h, L02 idle {l02_idle}h; "
                f"eligible research candidates={eligible_candidates}; "
                f"supply={supply.get('status', 'UNKNOWN')}/{supply.get('reason', 'NONE')}."
            )
            verdict = (
                "eligible_candidate_waiting_dispatch"
                if eligible_candidates and supply.get("selected_candidate_id")
                else "healthy_wait"
            )
            action = verdict == "eligible_candidate_waiting_dispatch"
            ev = {
                "l01_idle_h": l01_idle,
                "l02_idle_h": l02_idle,
                "eligible_candidates": eligible_candidates,
                "selected_candidate_id": supply.get("selected_candidate_id"),
            }
        
        elif dim == "稳定":
            workers_ok = all(
                worker_heartbeat_ok(workers.get(node) or {}, now)
                for node in ("local-01", "local-02")
            )
            services_ok = all(value == "active" for value in services.values())
            verdict = "stable" if services_ok and workers_ok else "degraded"
            answer = f"services={services}; worker_heartbeats_ok={workers_ok}."
            action = verdict != "stable"
            ev = {"services": services, "worker_heartbeats_ok": workers_ok}
        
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
        "overall": "healthy_wait" if not any(a["action_required"] for a in observations["answers"].values()) else "action_required",
        "primary_gap": (
            "eligible_candidate_to_task_translation"
            if eligible_candidates and supply.get("selected_candidate_id")
            else "none_critical"
        ),
        "hard_gates": hard_gates,
        "actions_needed": sum(1 for a in observations["answers"].values() if a["action_required"]),
    }
    
    # Write
    obs_path = LEDGERS / "hub_observations.jsonl"
    append_reason = append_observation_on_change_or_heartbeat(
        obs_path, observations
    )
    
    # Also write latest to pools
    write_json_atomic(LEDGERS / "pools" / "hub_observations.json", observations)
    
    print(f"OBSERVATION {append_reason.upper()}: {observations['observation_id']}")
    print(f"  Questions answered: {len(observations['answers'])}")
    print(f"  Actions needed: {observations['synthesis']['actions_needed']}")
    print(f"  Synthesis: {observations['synthesis']['overall']}")

    # Auto-regenerate ranking if stale (>6h)
    if ranking_age_m > 360:
        regenerate_ranking_if_stale(ranking_age_m)

    # Worker idleness is healthy when no gated, high-information candidate is
    # available. Task creation belongs exclusively to observer_candidate_bridge;
    # the retired idle injector emitted ungoverned ETH spot work and generic
    # strategy audits that could reintroduce COLD lineages.

    # === THIRD EYE BREATHING CYCLE — market perception organs update ===
    run_third_eye_consumer(ROOT, PYTHON)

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

    # === ORGAN: exact-window futures continuity absorber ===
    try:
        continuity_absorber = (
            ROOT / "10_scripts" / "futures_data_continuity_absorber.py"
        )
        if continuity_absorber.exists():
            result = subprocess.run(
                [str(PYTHON), str(continuity_absorber)],
                capture_output=True, text=True, timeout=60
            )
            if result.returncode == 0 and result.stdout.strip():
                payload = json.loads(result.stdout)
                canonical_refresh_needed = (
                    canonical_refresh_needed
                    or bool(payload.get("absorbed_count"))
                )
                print(
                    "FUTURES CONTINUITY ABSORBER: "
                    + result.stdout.strip()[:300]
                )
            elif result.returncode != 0:
                print(
                    "FUTURES CONTINUITY ABSORBER ERROR: "
                    + (result.stderr or result.stdout)[-1000:]
                )
    except Exception as e:
        print(f"FUTURES CONTINUITY ABSORBER EXCEPTION: {e}")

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
                canonical_refresh_needed = (
                    canonical_refresh_needed
                    or bool(payload.get("absorbed_count"))
                )
                print(
                    "BNB MIN BACKTEST ABSORBER: "
                    + result.stdout.strip()[:300]
                )
            elif result.returncode != 0:
                diagnostic = result.stderr.strip()
                if not diagnostic and result.stdout.strip():
                    try:
                        payload = json.loads(result.stdout)
                        diagnostic = json.dumps(
                            {
                                "status": payload.get("status"),
                                "errors": payload.get("errors") or [],
                            },
                            ensure_ascii=False,
                        )
                    except (TypeError, ValueError, json.JSONDecodeError):
                        diagnostic = result.stdout.strip()[-1000:]
                print(
                    "BNB MIN BACKTEST ABSORBER ERROR: "
                    + diagnostic[:1000]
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
            "strategy_family_candidate_engine.py",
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

    # Task generation has one owner.  The dedicated 10-minute cron invokes the
    # bridge under a process lock; this observer only consumes its latest state.
    print("ORGAN BRIDGE OWNER: dedicated quant-fabric-research-observer cron")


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
    
    # This projection is observer output, not a worker task result. Keep it in
    # self-audit so results.jsonl has one acceptance owner.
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
