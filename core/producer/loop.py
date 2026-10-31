"""Existing single research loop: replenish finite frozen IS scope, drain, recover.

--once drains ready work and autonomous successor batches until a real wait.
The original scheduler may wake/recover this script; it does not create batches.
--resident also remains present during resource/exhaustion waits. No new scheduler.
"""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import supply_core as S

ROOT = Path(r"D:\qf_thin")
PY = os.getenv("QF_THIN_PYTHON", r"C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe")


def guardrails(root):
    from throughput import guard
    return guard(root)


def cost_source_present(root):
    from feedback_state import LOGICAL_REF, WIRE_REF
    for relative in ("state/hub_feedback.json", LOGICAL_REF, WIRE_REF):
        try:
            (Path(root) / relative).lstat()
        except FileNotFoundError:
            continue
        return True
    return False


class SideWork:
    """A bounded control/feedback/upload thread within this same loop process."""
    def __init__(self, root, *, signer=None, opener=None, native=False):
        self.root, self.stop, self.thread = Path(root), threading.Event(), None
        self.signer, self.opener, self.native = signer, opener, native

    def tick(self):
        if self.native:
            return native_sidework(self.root,self.signer,self.opener)
        from refresh_hub_status import refresh
        from consume_feedback import consume
        from pack_new import upload_once
        try:
            hub = refresh(self.root, accept_gzip=True)
            report = consume(self.root, hub)
            S.observe(self.root, hub_feedback=report)
        except Exception as exc:
            S.observe(self.root, hub_feedback={"state": "UNKNOWN", "error": type(exc).__name__, "checked_at": S.now()})
        try:
            from consume_cost_observation import consume as receive_cost
            S.observe(self.root, cost_feedback=receive_cost(self.root))
        except Exception as exc:
            try:
                S.observe(self.root, cost_feedback={"state": "COST_BRANCH_WAIT", "applied": 0,
                    "blocks_original_research": False, "error": type(exc).__name__, "checked_at": S.now()})
            except Exception:
                pass  # Optional cost persistence cannot prevent original uploads.
        try:
            from consume_cost_quote_v2 import consume as receive_quote
            S.observe(self.root, cost_quote_v2=receive_quote(self.root))
        except Exception:
            pass  # This separate optional reception cannot starve original upload/research.
        try:
            S.observe(self.root, upload=upload_once(self.root))
        except Exception as exc:
            S.observe(self.root, upload={"state": "UNKNOWN", "error": type(exc).__name__})
        try:
            from result_delivery import upload_once as upload_result
            S.observe(self.root, result_upload=upload_result(self.root))
        except Exception as exc:
            S.observe(self.root, result_upload={"state": "UNKNOWN", "error": type(exc).__name__})

    def start(self):
        def work():
            while not self.stop.is_set():
                try: self.tick()
                except Exception: pass  # status persistence failure must not kill an active research child
                self.stop.wait(30)
        self.thread = threading.Thread(target=work, name="qf-existing-loop-io", daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=45)


def run_research(root, job, python=PY, control_poll=None):
    """Persist child identity and continue finite control polling during long jobs."""
    import psutil
    root = Path(root)
    key = job["candidate_hash"]
    local = bool(job.get("local_plan_id"))
    if local:
        R, runner = _local_runtime(root)
        os.environ["QF_JOB_ATTEMPT"] = job["attempt_id"]
        with S.lock(root/"state/.core-write.lock"):
            state = S.state_locked(root)
            job = next(j for j in state["supply"]["jobs"] if j["candidate_hash"] == key)
            _local_job_binding(root,job)
            R.runner_context(root,job,runner,reservation_only=True)
            job.update(status="STARTING",starting_at=S.now())
            S.save_state(root,state)
    else:
        S.update_job(root, key, status="STARTING", starting_at=S.now())
    env = dict(os.environ, QF_THIN_ROOT=str(root), QF_THIN_PYTHON=python)
    from throughput import child_environment
    env.update(child_environment(root))
    if local:
        env.update(QF_LOCAL_RESEARCH_ONLY="1",QF_RESEARCH_CONCURRENCY="1",QF_JOB_ATTEMPT=job["attempt_id"])
    logdir = root/"items"/job["item"]
    logdir.mkdir(parents=True, exist_ok=True)
    with (logdir/"runner.stdout.txt").open("xb" if local else "ab") as out, (logdir/"runner.stderr.txt").open("xb" if local else "ab") as err:
        argv=([python,"-B","-u",str(root/"producer/node_runtime_v1.py"),"--inside-worker","--root",str(root),"--item",job["item"]]
            if local else [python,"-u",str(root/"runner/research_item.py"),"--item",job["item"],
                "--param",job["param_id"],"--stage",job["stage"],"--timerange",job["timerange"],"--skip-extra"])
        with ExitStack() as launch_lock:
            if local:
                launch_lock.enter_context(S.lock(root/"state/.core-write.lock"))
                state=S.state_locked(root)
                current=next(j for j in state["supply"]["jobs"]if j["candidate_hash"]==key)
                _local_job_binding(root,current)
                if current.get("attempt_id")!=job["attempt_id"]or current["status"]!="STARTING":
                    raise ValueError("local_launch_reservation_changed")
            proc = subprocess.Popen(argv,
                cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try: born = psutil.Process(proc.pid).create_time()
            except psutil.NoSuchProcess: born = None
            if local:
                current.update(status="RESEARCHING",pid=proc.pid,born=born,started_at=S.now())
                S.save_state(root,state)
            else:
                S.update_job(root, key, status="RESEARCHING", pid=proc.pid, born=born, started_at=S.now())
        last_control, last_write = None, 0.0
        while proc.poll() is None:
            # A pause requests no new work. It never kills the current child or closes the account.
            control = S.control(root)
            if control_poll:
                control_poll(control)
            if control != last_control or time.monotonic()-last_write >= 30:
                S.observe(root, control_observed_at=S.now(), pause_new=control["pause_new"], pause_upload=control["pause_upload"])
                last_control, last_write = dict(control), time.monotonic()
            time.sleep(1)
        code = proc.wait()
    if local:
        job=next(j for j in S.jobs(root)if j["candidate_hash"]==key)
    finish_research(root, job, code)
    return code


def finish_research(root, job, code):
    if job.get("local_plan_id"):
        return _local_finish(root,job,code)
    current = next(j for j in S.jobs(root) if j["candidate_hash"] == job["candidate_hash"])
    unresolved = bool(current.get("historical_version") and current.get("history_stage_reservation"))
    status = "RECONCILE_REQUIRED" if unresolved else "RESULT_READY" if code == 0 else "FAILED"
    return S.update_job(root, job["candidate_hash"], status=status, research_exit=code, ended_at=S.now())


def recover(root, job):
    """Reattach observation to the original child; never use a stale PID or rerun an uncertain exit."""
    if job.get("local_plan_id"):
        refusal=Path(root)/"items"/job["item"]/"worker_refusal.json"
        if (Path(root)/"items"/job["item"]/"result.json").is_file() or refusal.exists() or refusal.is_symlink():
            return _local_finish(root,job,None)
        return S.update_job(root,job["candidate_hash"],status="RECONCILE_REQUIRED",
                            reason="local_runner_exit_unknown_no_recompute",observed_at=S.now())
    result = S.load(Path(root)/"items"/job["item"]/"result.json", {})
    if result:
        matches = (result.get("candidate_hash") == job["candidate_hash"] and result.get("param_id") == job["param_id"])
        if not matches:
            raise ValueError("recovery_result_identity")
        if job.get("history_stage_reservation"):
            return S.update_job(root, job["candidate_hash"], status="RECONCILE_REQUIRED",
                                reason="result_present_with_unsettled_history_stage")
        return S.update_job(root, job["candidate_hash"], status="RESULT_READY" if result.get("research_status") == "COMPLETE" else "FAILED", recovered_at=S.now())
    if job.get("pid") and job.get("born"):
        alive = S.process_alive(job["pid"], job["born"])
        if alive is not False:
            return job
        reservation = job.get("history_stage_reservation") if job.get("historical_version") else None
        if reservation:
            import history_runtime as H
            if H.recover_exited_stage(root, job):
                return S.update_job(root, job["candidate_hash"], status="RESERVED",
                    recovery="EXACT_EXIT_RECEIPT_SETTLED_NO_RECOMPUTE", recovered_at=S.now())
    return S.update_job(root, job["candidate_hash"], status="RECONCILE_REQUIRED", reason="previous_runner_exit_unknown_no_recompute", observed_at=S.now())


def ready_job(root, pending):
    for candidate in pending:
        if candidate.get("cost_context"):
            import cost_application_runtime_v1 as Cost
            wait = candidate.get("cost_wait", {})
            item = candidate.get("item")
            if type(wait) is not dict or type(item) is not str or not item.isdigit():
                raise Cost.FrozenStateError("cost_completed_result_wait_changed")
            result_path = Path(root)/"items"/item/"result.json"
            completed = (result_path.exists() or "research_exit" in candidate or "ended_at" in candidate
                         or "recovered_at" in candidate or wait.get("operation") == "PACKAGE_EXISTING_RESULT")
            if completed:
                # Existing result/exit evidence is independent of a mutable wait
                # marker. Losing either never grants permission to run again.
                if (candidate.get("status") != "WAIT_HISTORY_BINDING"
                        or wait.get("operation") != "PACKAGE_EXISTING_RESULT"
                        or not result_path.is_file() or result_path.is_symlink()
                        or S.file_hash(result_path) != wait.get("result_sha256")):
                    raise Cost.FrozenStateError("cost_completed_result_wait_changed")
                continue
            try:admission=Cost.admission(root,candidate)
            except Cost.OriginalSourceUnavailable as exc:
                # Keep the original reservation/slot, but do not let an optional
                # unavailable cost context occupy the ordinary ready queue.
                S.update_job(root,candidate["candidate_hash"],status="WAIT_HISTORY_BINDING",
                    cost_wait=Cost.source_wait(exc),observed_at=S.now())
                admission={"ok":False,"reason":str(exc),"source":"UNKNOWN"}
            except Cost.SourceError as exc:admission={"ok":False,"reason":str(exc)}
            if not admission["ok"]:
                S.observe(root,cost_application={"state":"COST_BRANCH_WAIT","applied":0,"admission":admission})
                continue
            return candidate
        if candidate.get("historical_version"):
            try:
                import history_runtime as H
                admission = H.admission(root, candidate)
            except (ValueError, OSError, KeyError, ImportError) as exc:
                admission = {"ok":False, "reason":str(exc), "error":type(exc).__name__}
            if not admission["ok"]:
                terminal = admission.get("reason") == "HISTORY_BUDGET_EXHAUSTED"
                S.update_job(root, candidate["candidate_hash"],
                    status="WAIT_HISTORY_BUDGET" if terminal else "WAIT_HISTORY_BINDING",
                    history_wait=admission, next_check_seconds=60, observed_at=S.now())
                continue
        return candidate


def iteration(root, *, run=run_research, guard=guardrails, package_fn=None):
    root = Path(root)
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY")=="1"or S.load(root/"state/continuation.json",{}).get("local_development")is not None:
        raise ValueError("local_profile_requires_explicit_local_once")
    if package_fn is None:
        from pack_new import package as package_fn
    current = S.jobs(root)
    # Recovery precedes generation, resource gates, and upload work.
    for job in current:
        if job.get("history_stage_reservation") and job["status"] == "FAILED":
            S.update_job(root, job["candidate_hash"], status="RECONCILE_REQUIRED",
                         reason="historical_reservation_preserved_no_recompute")
            return "WAIT_RECONCILIATION"
        if job["status"] in ("STARTING", "RESEARCHING", "RECONCILE_REQUIRED"):
            try:
                updated = recover(root, job)
            except (ValueError, OSError, KeyError, BlockingIOError) as exc:
                S.observe(root, action="WAIT_RECONCILIATION", recovery_error=str(exc), checked_at=S.now())
                return "WAIT_RECOVERY"
            if updated["status"] in ("STARTING", "RESEARCHING", "RECONCILE_REQUIRED"):
                return "WAIT_RECOVERY"
    for job in S.jobs(root):
        if job["status"] == "RESULT_READY" or (job["status"] == "PACK_ERROR" and job.get("next_pack_attempt_epoch", 0) <= time.time()):
            try:
                receipt = package_fn(root, job["item"], job["param_id"])
                identity = ({"delivery_kind": "RESEARCH_RESULT", "result_sha256": receipt["result_sha256"]}
                            if receipt.get("delivery_kind") == "RESEARCH_RESULT"
                            else {"manifest_sha256": receipt["manifest_sha256"]})
                S.update_job(root, job["candidate_hash"], status="PACKAGED", packaged_at=S.now(), **identity)
            except Exception as exc:
                if job.get("cost_context"):
                    import cost_application_runtime_v1 as Cost
                    if isinstance(exc, Cost.OriginalSourceUnavailable):
                        wait = Cost.source_wait(exc)
                        wait.update(operation="PACKAGE_EXISTING_RESULT",
                            result_sha256=S.file_hash(root/"items"/job["item"]/"result.json"))
                        S.update_job(root, job["candidate_hash"], status="WAIT_HISTORY_BINDING",
                            cost_wait=wait, observed_at=S.now())
                        return "PROGRESS"
                    raise
                attempts = job.get("pack_attempts", 0) + 1
                S.update_job(root, job["candidate_hash"], status="PACK_ERROR", pack_error=type(exc).__name__,
                             pack_attempts=attempts, next_pack_attempt_epoch=int(time.time()+min(3600,30*2**min(attempts,7))))
                # Preserve result; a packaging failure cannot masquerade as completed delivery.
            return "PROGRESS"
    control = S.control(root)
    if control["pause_new"]:
        S.observe(root, action="PAUSED_NEW_RESEARCH", checked_at=S.now())
        return "WAIT_PAUSE"
    resources = guard(root)
    S.observe(root, guardrails=resources, checked_at=S.now())
    if not resources["ok"]:
        S.observe(root, action="IDLE_RESOURCE_GUARD", next_check_seconds=30)
        return "WAIT_RESOURCE"
    cost_report={"state":"COST_SOURCE_WAIT","reason":"WAIT_EXISTING_MODERN_STATUS_ACQUISITION",
        "applied":0,"reserve_allowed":False,"G2":"UNPROVEN"}
    if cost_source_present(root):
        import cost_application_runtime_v1 as Cost
        try:
            cost_report=Cost.poll(root)
        except Cost.OriginalSourceUnavailable as exc:
            cost_report=Cost.source_wait(exc)
        except Cost.SourceError as exc:
            cost_report={"state":"COST_BRANCH_WAIT","applied":0,
                "error":type(exc).__name__,"reason":str(exc),"checked_at":S.now()}
    S.observe(root,cost_application=cost_report)
    input_states = {"DOWNLOAD_STARTING", "DOWNLOAD_RUNNING", "DOWNLOAD_RECONCILE_REQUIRED"}
    input_checked = False
    if S.load(root/"state/continuation.json", {}).get("input_update", {}).get("state") in input_states:
        import input_versions as I
        try:
            incoming = I.advance(root, PY)
            input_checked = True
            S.observe(root, input_update_observation=incoming)
        except Exception as exc:
            S.observe(root, action="WAIT_INPUT_RECOVERY", input_recovery_error=type(exc).__name__, checked_at=S.now())
            return "WAIT_INPUT_RECOVERY"
        if incoming.get("state") in input_states:
            S.observe(root, action="WAIT_INPUT_RECOVERY", checked_at=S.now())
            return "WAIT_INPUT_RECOVERY"
    pending = [j for j in S.jobs(root) if j["status"] in ("RESERVED", "WAIT_HISTORY_BINDING") or
        (j["status"] == "WAIT_HISTORY_BUDGET" and j.get("history_wait", {}).get("reason") != "HISTORY_BUDGET_EXHAUSTED")]
    job = ready_job(root, pending)
    if job is None:
        # Give the existing closed-data branch its original opportunity before
        # falling back to another development plan. Otherwise a continuing
        # catalogue could indefinitely starve I.advance at the next UTC boundary.
        pending = S.replenish(root, limit=resources.get("batch_size", 2), include_continuing=False)
        incoming = {}
        if not pending and not input_checked and S.load(root/"state/continuation.json", {}).get("action") == "IDLE_FROZEN_RANGE_EXHAUSTED":
            import input_versions as I
            try:
                incoming = I.advance(root, PY)
                S.observe(root, input_update_observation=incoming)
                if incoming.get("state") == "PUBLISHED":
                    pending = S.replenish(root, limit=resources.get("batch_size", 2), include_continuing=False)
            except Exception as exc:
                incoming = S.load(root/"state/continuation.json", {}).get("input_update", {})
                S.observe(root, input_update_observation={"state": "DATA_REJECTED", "error": type(exc).__name__,
                              "checked_at": S.now(), "next_check_seconds": 900})
        if not pending and incoming.get("state") not in {
                "DOWNLOAD_STARTING", "DOWNLOAD_RUNNING", "DOWNLOAD_RECONCILE_REQUIRED"}:
            pending = S.replenish(root, limit=resources.get("batch_size", 2), include_continuing=True)
        job = ready_job(root, pending)
    if job is None:
        waiting = any(j["status"] in ("WAIT_HISTORY_BINDING", "WAIT_HISTORY_BUDGET") for j in S.jobs(root))
        return "WAIT_HISTORY_BINDING" if waiting else "WAIT_FROZEN_RANGE"
    # A ready job is not permission to overlap an unresolved input transaction.
    if S.load(root/"state/continuation.json", {}).get("input_update", {}).get("state") in input_states:
        S.observe(root, action="WAIT_INPUT_RECOVERY", checked_at=S.now())
        return "WAIT_INPUT_RECOVERY"
    S.observe(root, action="RUN", next=[job["param_id"], job["stage"], job["timerange"]], active_item=job["item"])
    code = run(root, job)
    if code != 0:
        S.observe(root, action="RESEARCH_FAILED", failed_item=job["item"], research_exit=code)
    return "PROGRESS"


def _local_job_binding(root,job):
    """Closed job keys and exact persistent lifecycle, before any local route."""
    from producer import runtime_context_v1 as R
    state=S.state_locked(root);_,expected=R._local_fields(root,state)
    rows=[row for row in state["supply"]["jobs"]if row.get("candidate_hash")==expected["candidate_hash"]]
    lifecycle={"item","batch_id","attempt_id","status","reserved_at","starting_at","pid","born","started_at",
        "research_exit","ended_at","result_sha256","economic_evidence","reason","observed_at"}
    if (len(rows)!=1 or type(job)is not dict or set(job)!=set(rows[0])or set(job)-set(expected)-lifecycle
            or any(type(job[k])is not type(rows[0][k])or job[k]!=rows[0][k]for k in job)
            or any(type(job.get(k))is not type(v)or job.get(k)!=v for k,v in expected.items())
            or not {"item","batch_id","attempt_id","status","reserved_at"}<=set(job)
            or job["status"]not in{"RESERVED","STARTING","RESEARCHING","RECONCILE_REQUIRED","LOCAL_RESULT_READY","FAILED"}):
        raise ValueError("local_full_persistent_job_binding")
    return rows[0]


def _local_runtime(root):
    """Original runner object, fixed optional adapter; no SideWork or keys."""
    root = Path(root).resolve()
    sys.path[:0]=[str(root/"runner"),str(root)]
    from producer import runtime_context_v1 as R
    import research_item as runner
    R.loaded_execution(root,runner)
    if S is not R.S or runner.S is not S or Path(runner.ROOT).resolve() != root:
        raise ValueError("local_original_runner_binding")
    return R,runner


def _local_freeze(path,raw):
    if path.exists():
        if path.read_bytes()!=raw:raise ValueError("local_frozen_bytes_changed")
    else:S.exclusive(path,raw)


def _local_reserve(root,R):
    """One frozen-plan reservation under the original writer/queue protocol."""
    import re
    root = Path(root)
    with S.lock(root/"state/.core-write.lock"):
        state = S.state_locked(root);supply = state["supply"]
        plan,fields = R._local_fields(root,state)
        jobs = supply["jobs"];local = R.local_pointer(state)
        if type(local) is not dict:
            raise ValueError("local_predeclared_pointer_required")
        intent = local.get("reservation_intent")
        matches = [j for j in jobs if j.get("candidate_hash") == fields["candidate_hash"]]
        if len(matches)>1:raise ValueError("local_duplicate_candidate")
        if matches:
            if intent is not None:raise ValueError("local_committed_intent_requires_reconciliation")
            if any(matches[0].get(k)!=v for k,v in fields.items()):raise ValueError("local_committed_identity_changed")
            return matches[0]
        if any(j.get("status") in {"STARTING","RESEARCHING","RECONCILE_REQUIRED"} for j in jobs):
            raise BlockingIOError("local_existing_child_requires_reconciliation")
        if state.get("input_update",{}).get("state") in {"DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"}:
            raise BlockingIOError("local_input_transaction_requires_reconciliation")
        source = R.C._safe(root,"strategies/qfthin_"+fields["param_id"].lower()+".py")
        if intent is None:
            if source.exists():raise ValueError("local_orphan_source_no_new_reservation")
            batches=[];items=[]
            def batch(value):
                if value is None:return
                if type(value)is not str or not re.fullmatch(r"B[1-9][0-9]{0,8}",value):raise ValueError("local_batch_highwater")
                batches.append(int(value[1:]))
            batch(supply.get("last_batch"))
            for job in jobs:
                batch(job.get("batch_id",job.get("batch")))
                if type(job.get("item"))is not str or not job["item"].isdigit():raise ValueError("local_item_highwater")
                items.append(int(job["item"]))
            frozen=list((root/"freeze").glob("batch*.json"))
            if len(frozen)>4096:raise ValueError("local_batch_scan_bound")
            for path in frozen:
                R.C._safe(root,str(path.relative_to(root)))
                match=re.fullmatch(r"batch([1-9][0-9]{0,8})\.json",path.name)
                if not match:raise ValueError("local_batch_filename")
                value=S.load(path);batch(value.get("batch_id"));batches.append(int(match[1]))
                if any(c.get("candidate_hash")==fields["candidate_hash"]for c in value.get("candidates",[])):
                    raise ValueError("local_orphan_batch_no_new_reservation")
            directories=list((root/"items").iterdir())if(root/"items").exists()else[]
            if len(directories)>100000:raise ValueError("local_item_scan_bound")
            for path in directories:
                R.C._safe(root,str(path.relative_to(root)))
                if path.name.isdigit():items.append(int(path.name))
            ledger=R.C._safe(root,"records/qfthin_research.jsonl")
            if ledger.exists():
                if ledger.stat().st_size>16_000_000:raise ValueError("local_ledger_scan_bound")
                with ledger.open(encoding="utf-8")as stream:
                    for line in stream:
                        if len(line.encode())>16384:raise ValueError("local_ledger_row_bound")
                        row=__import__('json').loads(line)
                        if row.get("classification")!="RESEARCH_ITEM":continue
                        if type(row.get("item"))is not str or not row["item"].isdigit():raise ValueError("local_ledger_item")
                        items.append(int(row["item"]))
            item=str(max(items+[0])+1);number=max(batches+[9])+1
            if int(item)>999999999 or number>999999999:raise ValueError("local_allocation_bound")
            job=dict(fields,item=item,batch_id="B"+str(number),status="RESERVED",reserved_at=S.now())
            job["attempt_id"]=S.digest({"candidate_hash":fields["candidate_hash"],"item":item,"batch_id":job["batch_id"]})
            intent={"plan_id":plan["plan_id"],"job":job,"number":number,"source_sha256":plan["strategy_sha256"]}
            if len(S.canonical(intent))>16384:raise ValueError("local_reservation_intent_bound")
            local["reservation_intent"]=intent;S.save_state(root,state)
        job=intent["job"]
        if (set(intent)!={"plan_id","job","number","source_sha256"}or intent["plan_id"]!=plan["plan_id"]
                or set(job)!=set(fields)|{"item","batch_id","attempt_id","status","reserved_at"}
                or any(job.get(k)!=v for k,v in fields.items())or job.get("status")!="RESERVED"
                or intent["source_sha256"]!=plan["strategy_sha256"]or job["batch_id"]!="B"+str(intent["number"])
                or job["attempt_id"]!=S.digest({"candidate_hash":fields["candidate_hash"],"item":job["item"],"batch_id":job["batch_id"]})):
            raise ValueError("local_reservation_intent_changed")
        raw=plan["strategy_source"].encode()
        _local_freeze(source,raw)
        freeze=R.C._safe(root,"freeze/batch"+str(intent["number"])+".json")
        value={"batch_id":job["batch_id"],"generator":"R53_LOCAL_UNSIGNED_EXISTING_PLAN",
            "declared_before_execution":True,"candidates":[dict(fields,item=job["item"],attempt_id=job["attempt_id"])],
            "budget":{"single_job":True,"max_items_per_batch":1}}
        frozen=S.canonical(value)+b"\n"
        _local_freeze(freeze,frozen)
        supply["jobs"].append(job);supply["last_batch"]=job["batch_id"];local.pop("reservation_intent")
        S.save_state(root,state)
        return job


def _local_finish(root,job,code):
    R,runner=_local_runtime(root)
    _local_job_binding(root,job)
    path=R.C._safe(root,"items/"+job["item"]+"/result.json")
    import node_runtime_v1 as node
    refusal_exit=code if code is not None else job.get("research_exit")
    try:refusal=node.local_worker_refusal(root,job,refusal_exit)
    except ValueError:
        return S.update_job(root,job["candidate_hash"],status="RECONCILE_REQUIRED",research_exit=refusal_exit,
            reason="local_worker_refusal_invalid_no_recompute",observed_at=S.now())
    if refusal is not None:
        record={"classification":"RESOURCE_ADMISSION_REFUSAL","at":refusal["created_at"],
            "item":job["item"],"candidate_hash":job["candidate_hash"],"attempt_id":job["attempt_id"],
            "param_id":job["param_id"],"stage":job["stage"],"timerange":job["timerange"],
            "research_exit":refusal_exit,"refusal_sha256":refusal["receipt_sha256"],
            "counts_as_executed_research":False,"research_purpose":"DEVELOPMENT_ONLY",
            "first_discovery_countable":False,"global_total_trials":"UNKNOWN_NOT_RESET"}
        with S.lock(Path(root)/"state/.core-write.lock"):
            state=S.state_locked(root)
            current=next(j for j in state["supply"]["jobs"]if j["candidate_hash"]==job["candidate_hash"])
            _local_job_binding(root,current)
            if current.get("attempt_id")!=job["attempt_id"]:raise ValueError("local_refusal_attempt_changed")
            S.append_once(Path(root)/"records/local_worker_refusals.jsonl",record,"attempt_id",job["attempt_id"])
            current.update(status="FAILED",research_exit=refusal_exit if refusal_exit is not None else current.get("research_exit"),ended_at=refusal["created_at"],
                reason="local_worker_refused_before_execution",economic_evidence="UNKNOWN",observed_at=S.now())
            S.save_state(root,state);return current
    if not path.is_file():
        return S.update_job(root,job["candidate_hash"],status="RECONCILE_REQUIRED",research_exit=code,
            reason="local_missing_result_no_recompute",observed_at=S.now())
    import node_runtime_v1 as node
    result=node.validate_local_result(root,job)
    complete=result["research_status"]=="LOCAL_UNSIGNED_COMPLETE"
    digest=S.file_hash(path)
    record={"classification":"RESEARCH_ITEM","at":result["completed_at"],"item":job["item"],
        "candidate_hash":job["candidate_hash"],"attempt_id":job["attempt_id"],"param_id":job["param_id"],
        "stage":job["stage"],"timerange":job["timerange"],"research_status":result["research_status"],
        "result_sha256":digest,"result_path":str(path.relative_to(Path(root))),"research_purpose":"DEVELOPMENT_ONLY",
        "first_discovery_countable":False,"global_total_trials":"UNKNOWN_NOT_RESET","economic_evidence":result["economic_evidence"]}
    with S.lock(Path(root)/"state/.core-write.lock"):
        state=S.state_locked(root);current=next(j for j in state["supply"]["jobs"]if j["candidate_hash"]==job["candidate_hash"])
        if current.get("attempt_id")!=job["attempt_id"]:raise ValueError("local_result_attempt_changed")
        S.append_once(Path(root)/"records/qfthin_research.jsonl",record,"attempt_id",job["attempt_id"])
        current.update(status="LOCAL_RESULT_READY"if complete else"FAILED",research_exit=code,
            result_sha256=digest,ended_at=result["completed_at"],economic_evidence=result["economic_evidence"])
        S.save_state(root,state);return current


def local_once(root,python):
    """Exactly one original-queue job; exhaustion is WAIT, never a new plan."""
    import node_runtime_v1 as node
    if not hasattr(node,"_inside_local_once"):raise ValueError("local_host_bootstrap_not_installed")
    root=Path(root).resolve()
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY")!="1"or str(Path(python).resolve())!=str(Path(sys.executable).resolve()):
        raise ValueError("local_explicit_fixed_engine_required")
    with S.lock(root/"state/.core-loop.lock",wait=False):
        R,runner=_local_runtime(root);job=_local_reserve(root,R)
        _local_job_binding(root,job)
        if job["status"]in{"STARTING","RESEARCHING","RECONCILE_REQUIRED"}:
            updated=recover(root,job)
            return "WAIT_RECOVERY"if updated["status"]in{"STARTING","RESEARCHING","RECONCILE_REQUIRED"}else"WAIT_PLAN_EXHAUSTED"
        if job["status"]!="RESERVED":return "WAIT_PLAN_EXHAUSTED"
        if S.control(root)["pause_new"]:return "WAIT_PAUSE"
        try:code=run_research(root,job,python)
        except BlockingIOError:
            status=next(j["status"]for j in S.jobs(root)if j["candidate_hash"]==job["candidate_hash"])
            return "WAIT_RESOURCE"if status=="RESERVED"else"WAIT_RECOVERY"
        status=next(j["status"]for j in S.jobs(root)if j["candidate_hash"]==job["candidate_hash"])
        return "LOCAL_UNSIGNED_COMPLETE"if status=="LOCAL_RESULT_READY"else"LOCAL_UNSIGNED_FAILED"if status=="FAILED"else"WAIT_RECOVERY"


def native_sidework(root, signer, opener):
    """Native status observation and light delivery; no fake full-stream ACK."""
    from refresh_hub_status import refresh
    import result_delivery as D
    root=Path(root)
    if signer is None or opener is None:
        raise ValueError("native_RAM_signer_and_trusted_opener_required")
    try:
        refresh(root,accept_gzip=True,signer=signer,opener_factory=opener)
        S.observe(root,hub_feedback={"state":"STATUS_OBSERVED_NOT_FULL_STREAM_ACK",
                                    "global_coverage":"UNKNOWN", "checked_at":S.now()})
    except Exception as exc:
        S.observe(root,hub_feedback={"state":"UNKNOWN","error":type(exc).__name__,"checked_at":S.now()})
    # An interrupted POST may already be committed remotely. Keep its exact
    # request/row and hold only that result until Main inspects the receipt.
    with S.lock(root/"state/.core-result-upload.lock",wait=False):
        capacity=D._capacity(root)
        if capacity is False or capacity is None:
            return {"state":"WAIT_RESULT_CAPACITY_POLICY"}
        requests=list((root/"outbox/result_transports").glob("*.json"))
        rows=list((root/"outbox").glob("*.result-queued"))
        if len(requests)>capacity["transports"] or len(rows)>capacity["results"]:
            raise ValueError("native_outbox_inspect_bound")
        sent={S.load(raw).get("result_sha256") for raw in requests}
        for path in rows:
            row=S.load(path)
            if row.get("status") in {"VERIFIED","NEEDS_REPAIR"}:
                continue
            if row.get("attempts",0)>0:
                row.update(status="NEEDS_REPAIR",hold_reason="UNKNOWN_RECEIPT_INSPECT_BEFORE_RESIGN")
                S.atomic(path,row)
            elif row.get("result_sha256") in sent:
                row.update(status="NEEDS_REPAIR",hold_reason="SAVED_TRANSPORT_INSPECT_BEFORE_RESIGN")
                S.atomic(path,row)
    result=D.upload_once(root,signer=signer,opener=opener)
    S.observe(root,result_upload=result)
    return result


def native_iteration(root, *, python=PY, run=run_research):
    """Original queue, exactly one native child; no replay of original96."""
    from producer import runtime_context_v1 as R
    import input_versions as I
    import result_delivery as D
    root=Path(root);R.native_policy(root)
    jobs=S.jobs(root)
    for job in jobs[96:]:
        if job["status"] in {"STARTING","RESEARCHING","RECONCILE_REQUIRED"}:
            updated=recover(root,job)
            if updated["status"] in {"STARTING","RESEARCHING","RECONCILE_REQUIRED"}:
                return "WAIT_RECOVERY"
    queued={S.load(p).get("item") for p in (root/"outbox").glob("*.result-queued")}
    for job in S.jobs(root)[96:]:
        if job["status"] in {"LOCAL_RESULT_READY","FAILED"} and job.get("result_sha256") and job["item"] not in queued:
            path=R.C._safe(root,"items/"+job["item"]+"/result.json")
            if S.file_hash(path)!=job["result_sha256"]:
                raise ValueError("native_completed_result_changed")
            if D.queue(root,job["item"],job["param_id"],S.load(path),"TEST") is None:
                return "WAIT_RESULT_DELIVERY_POLICY"
            return "PROGRESS"
    if S.control(root)["pause_new"]:
        return "WAIT_PAUSE"
    capacity=D._capacity(root)
    if capacity is False or capacity is None:
        return "WAIT_RESULT_CAPACITY_POLICY"
    D._budget(root,capacity,add_results=1)
    # Existing active work precedes calendar advancement, including a reserved
    # job after a crash. Input acquisition never creates another dispatcher.
    pointer=R.local_pointer(S.state_locked(root))
    existing=[] if pointer is None else [j for j in S.jobs(root) if j.get("local_plan_id")==pointer["plan_id"]]
    if not existing or existing[0]["status"] in {"LOCAL_RESULT_READY","FAILED","PACKAGED"}:
        incoming=I.advance(root,python)
        if incoming.get("state") in {"DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"}:
            return "WAIT_INPUT_RECOVERY"
        version=S.state_locked(root).get("input_version_current")
        registered=R.preregister_native(root,version)
        if registered["state"]=="WAIT_NATIVE_NEW_FROZEN_INPUT":
            return "WAIT_NATIVE_NEW_FROZEN_INPUT"
    _local_runtime(root)
    job=_local_reserve(root,R)
    if job["status"]!="RESERVED":
        return "WAIT_NATIVE_NEW_FROZEN_INPUT"
    run(root,job,python)
    return "PROGRESS"


def native_resident(root, *, signer, opener, python=PY, stop=None):
    from producer import runtime_context_v1 as R
    root=Path(root);stop=stop or threading.Event()
    if not R.native_mode() or signer is None or opener is None:
        raise ValueError("native_explicit_TEST_node_entry_required")
    with S.lock(root/"state/.core-loop.lock",wait=False):
        R.bootstrap_native(root)
        worker=SideWork(root,signer=signer,opener=opener,native=True);worker.start()
        try:
            while not stop.is_set():
                try:
                    result=native_iteration(root,python=python)
                except (BlockingIOError,ValueError,OSError) as exc:
                    result="WAIT_NATIVE_REPAIR"
                    S.observe(root,action=result,native_error=type(exc).__name__,native_reason=str(exc)[:256])
                if result!="PROGRESS":
                    S.observe(root,action=result,next_check_seconds=30,checked_at=S.now())
                    stop.wait(30)
        finally:
            worker.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--once", action="store_true", help="drain existing and autonomously replenished work until a real wait")
    ap.add_argument("--resident", action="store_true")
    ap.add_argument("--native-resident",action="store_true",help="TEST resident requires the fixed Node entry and RAM signer")
    ap.add_argument("--local-once",action="store_true",help="one predeclared unsigned local job; no SideWork or new plan")
    # Legacy argument kept only for exact frozen-range compatibility.
    ap.add_argument("--range", default="20250601-20260228")
    args = ap.parse_args()
    root = Path(args.root)
    if args.native_resident:
        raise ValueError("native_resident_requires_fixed_Node_RAM_entry")
    if args.local_once:
        if args.resident:raise ValueError("local_once_not_resident")
        result=local_once(root,PY);print(result)
        return 1 if result in{"LOCAL_UNSIGNED_FAILED","WAIT_RECOVERY"}else 0
    if (os.environ.get("QF_LOCAL_RESEARCH_ONLY")=="1"or S.load(root/"state/continuation.json",{}).get("local_development")is not None):
        raise ValueError("local_legacy_route_forbidden")
    if args.range != S.load(root/"freeze/rules.json")["ranges"]["in_sample"]:
        raise ValueError("range_not_frozen")
    try:
        with ExitStack() as loop_lock:
            try:
                loop_lock.enter_context(S.lock(root/"state/.core-loop.lock", wait=False))
            except BlockingIOError:
                print("existing_loop_already_running")
                return 0
            worker = SideWork(root)
            worker.start()
            try:
                while True:
                    result = iteration(root)
                    if result == "PROGRESS":
                        continue
                    if not args.resident:
                        return 0
                    # Control/feedback/upload thread remains active while this waits.
                    time.sleep(30)
            finally:
                worker.close()
    except BlockingIOError as exc:
        S.observe(root, action="LOOP_ERROR", loop_error=type(exc).__name__,
                  loop_error_reason=str(exc), checked_at=S.now())
        raise


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("loop_error", type(exc).__name__)
        raise SystemExit(1)
