"""Existing single research loop: replenish finite frozen IS scope, drain, recover.

--once drains ready work and autonomous successor batches until a real wait.
The original scheduler may wake/recover this script; it does not create batches.
--resident also remains present during resource/exhaustion waits. No new scheduler.
"""
import argparse
import hashlib
from contextlib import ExitStack, nullcontext
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import supply_core as S

ROOT = Path(os.getenv("QF_THIN_ROOT", str(Path(__file__).resolve().parents[1])))
PY = os.getenv("QF_THIN_PYTHON", sys.executable)


def snapshot_writes(root):
    return S.snapshot_writes(root)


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
            with snapshot_writes(self.root):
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


def run_research(root, job, python=PY, control_poll=None, *, admission=None):
    """Persist child identity and continue finite control polling during long jobs."""
    import psutil
    root = Path(root)
    key = job["candidate_hash"]
    local = bool(job.get("local_plan_id"))
    # A partial fine reservation must never fall through to the legacy
    # launcher, which has neither local-plan validation nor a snapshot fence.
    if not local and (job.get("stage") == "FINE_ANALYSIS" or job.get("status") == "FINE_ANALYSIS_RESERVED"):
        raise ValueError("fine_analysis_missing_local_plan")
    from throughput import child_environment
    env = dict(os.environ, QF_THIN_ROOT=str(root), QF_THIN_PYTHON=python)
    if local:
        R, runner = _local_runtime(root)
        os.environ["QF_JOB_ATTEMPT"] = job["attempt_id"]
        # Fine work enters after native_iteration releases its snapshot fence.
        # Exclude capture until STARTING is durable. From there quiescent()
        # refuses the busy job, without holding a reader across the child.
        fine = job.get("stage") == "FINE_ANALYSIS"
        fence = S.snapshot_writes(root, wait=False) if fine else nullcontext()
        with fence, S.lock(root/"state/.core-write.lock"):
            state = S.state_locked(root)
            job = next(j for j in state["supply"]["jobs"] if j["candidate_hash"] == key)
            if fine != (job.get("stage") == "FINE_ANALYSIS"):
                raise ValueError("local_launch_reservation_changed")
            _local_job_binding(root,job)
            try:
                if fine:
                    if job.get('status')!='FINE_ANALYSIS_RESERVED':
                        raise ValueError('fine_analysis_not_reserved_no_replay')
                    active=R.local_pointer(state)
                    others=[j for j in state['supply']['jobs'] if j.get('candidate_hash')!=key]
                    if (any(j.get('status') in {'STARTING','RESEARCHING','RECONCILE_REQUIRED'} for j in others)
                        or type(active) is dict and any(j.get('local_plan_id')==active.get('plan_id')
                            and j.get('status')=='RESERVED' for j in others)):
                        raise BlockingIOError('fine_analysis_original_slot_busy')
                    R.loaded_execution(root,runner,analysis_job=job)
                    if S.control(root).get('pause_new') is not False:
                        raise BlockingIOError('fine_analysis_paused')
                    admission=R.execution_guard(root)
                    if not admission['ok']:
                        raise BlockingIOError('fine_analysis_resource_wait:'+str(admission.get('reason')))
                else:
                    admission = R.runner_context(root,job,runner,reservation_only=True)["guard"]
            except BlockingIOError as exc:
                # The context checker remains read-only. Only the Loop records
                # this admission decision, before any STARTING transition.
                if hasattr(exc,"guard"):
                    state["guardrails"]=exc.guard;S.save_state(root,state)
                raise
            state["guardrails"]=admission
            env.update(child_environment(root, admission=admission))
            job.update(status="STARTING",starting_at=S.now())
            S.save_state(root,state)
    else:
        env.update(child_environment(root, admission=admission))
        S.update_job(root, key, status="STARTING", starting_at=S.now())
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
        if job.get('stage')=='FINE_ANALYSIS' and job.get('pid') and job.get('born'):
            if S.process_alive(job['pid'],job['born']) is not False:return job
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


def iteration(root, *, run=None, guard=guardrails, package_fn=None):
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
            from analysis_gate_v1 import AnalysisEvidenceRequired
            try:
                receipt = package_fn(root, job["item"], job["param_id"])
                identity = ({"delivery_kind": "RESEARCH_RESULT", "result_sha256": receipt["result_sha256"]}
                            if receipt.get("delivery_kind") == "RESEARCH_RESULT"
                            else {"manifest_sha256": receipt["manifest_sha256"]})
                S.update_job(root, job["candidate_hash"], status="PACKAGED", packaged_at=S.now(), **identity)
            except AnalysisEvidenceRequired as exc:
                S.update_job(root, job["candidate_hash"], status="WAIT_ANALYSIS_EVIDENCE",
                             analysis_wait_reason=str(exc), pack_error=None, observed_at=S.now())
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
    if run is None or run is run_research:
        code = run_research(root, job, admission=resources)
    else:
        code = run(root, job)
    if code != 0:
        S.observe(root, action="RESEARCH_FAILED", failed_item=job["item"], research_exit=code)
    return "PROGRESS"


def _resident_finite_input(identity):
    # Only the dedicated original-expression publication can supply a finite
    # diagnostic. Ordinary inputs and forward experiments retain their routes.
    return (os.environ.get('QF_NATIVE_TEST_RESIDENT')=='1'
            and os.environ.get('QF_LOCAL_RESEARCH_ONLY')=='1'
            and identity.get('analysis_only') is True
            and identity.get('analysis_publication_contract')=='MULTIPARENT_FUNDING_V1')


def _fine_analysis_native(root,analysis,plan):
    """Reconstruct the existing F8 execution profile without claiming its identity."""
    from producer import runtime_context_v1 as R
    context=R.local_context(root,analysis['input_version']);catalogue=R._fresh_catalogue(root,context)
    label=plan['identity']['profile']
    members=[m for m in catalogue['identity']['members'] if m.get('legacy_param_id')==label]
    if len(members)!=1:raise ValueError('fine_analysis_native_catalogue')
    state=S.state_locked(root);native=R._fresh_candidate(root,context,catalogue,members[0],state,R._fresh_history(root))
    forward=plan['identity'].get('schema')=='qf.fine-analysis-plan.v5-forward-research'
    original_sha=plan['identity']['finite_source_sha256'] if forward else plan['identity']['strategy_sha256']
    original_source=plan['finite_strategy_source'] if forward else plan['strategy_source']
    if native['strategy_sha256']!=original_sha or native['strategy_source']!=original_source:
        raise ValueError('fine_analysis_native_source_changed')
    _,fields=R._local_fields(root,state,plan=native)
    if forward:
        fields['strategy_sha256']=plan['identity']['strategy_sha256']
        fields['analysis_strategy_class']=plan['identity']['strategy_class']
    return native,fields


def _fine_analysis_fields(root,analysis):
    """Rebuild a scoped original-terminal analysis reservation, without granting it."""
    from producer import fine_analysis_bridge as Bridge
    from producer import fine_analysis_plan_v1 as A
    base={'experiment_id','input_version','pit_manifest_path'}
    if (type(analysis) is not dict or not base <= set(analysis) <= base|{'plan_schema','selection_sha256'}
        or any(type(analysis[k]) is not str or not analysis[k] for k in analysis)):
        raise ValueError('fine_analysis_reservation_spec')
    version=analysis.get('plan_schema')
    selection=analysis.get('selection_sha256')
    options={'minimum_trades':Bridge.RESIDENT_MINIMUM_TRADES} if selection is not None else {}
    forward=version=='qf.fine-analysis-plan.v5-forward-research'
    if version is not None and version!='qf.fine-analysis-plan.v4-research' and not forward:
        raise ValueError('fine_analysis_plan_schema')
    if version is not None:
        if forward and selection is not None:
            # Forward plans have a separate scientific request. Never substitute a finite receipt.
            raise ValueError('fine_analysis_forward_selection_scope')
        if os.environ.get('QF_NATIVE_TEST_OFFLINE_ONCE')!='1':
            from producer import runtime_context_v1 as R
            if forward or selection is None or not R.native_mode():
                raise ValueError('fine_analysis_v4_isolation_required')
            # Re-resolve the immutable input on every reload. Discovery alone
            # cannot authorize an unbound, ordinary or forward request.
            try:
                context=R.local_context(root,analysis['input_version'])
            except ValueError as error:
                raise ValueError('fine_analysis_v4_isolation_required') from error
            if not _resident_finite_input(context['manifest']['identity']):
                raise ValueError('fine_analysis_v4_isolation_required')
        from producer import fine_analysis_plan_v4_research as V4
        import research_item as Runner
        build=V4.prepare_forward if forward else V4.prepare
        plan=build(root,analysis['experiment_id'],analysis['input_version'],runner=Runner,**options)
    else:plan=A.prepare(root,analysis['experiment_id'],analysis['input_version'],**options)
    if selection is not None:
        request=Bridge.published_request(root,plan['identity']['terminal_record_id'],plan['identity']['request_id'])
        if version is None and request!=dict(plan['request'],request_id=plan['identity']['request_id']):
            raise ValueError('fine_analysis_request_changed')
        if Bridge.require_request_selection(root,request,**options)!=selection:
            raise ValueError('fine_analysis_selection_changed')
    proof=A.verify_pit(root,analysis['experiment_id'],analysis['input_version'],analysis['pit_manifest_path'],**options)
    evidence=('PACKET_BOUND' if version is not None or plan['identity'].get('schema') in
              ('qf.fine-analysis-plan.v2','qf.fine-analysis-plan.v3') else 'VERIFIED')
    proof_plan=plan['identity']['legacy_plan_id'] if version is not None else plan['plan_id']
    if proof.get('plan_id')!=proof_plan or proof.get('pit_projection')!=evidence:
        raise ValueError('fine_analysis_pit_plan_changed')
    identity=plan['identity'];native,fields=_fine_analysis_native(root,analysis,plan)
    fields=dict(fields,stage='FINE_ANALYSIS',local_plan_id=plan['plan_id'],continuing_plan_id=plan['plan_id'],
        analysis_plan_id=plan['plan_id'],analysis_native_plan_id=native['plan_id'],
        analysis_request_id=identity['request_id'],analysis_terminal_id=identity['terminal_record_id'],
        analysis_experiment_id=analysis['experiment_id'],analysis_input_version=analysis['input_version'],
        analysis_pit_manifest_path=analysis['pit_manifest_path'],analysis_execution_timerange=identity['timerange'],
        candidate_hash=S.digest({'schema':'qf.fine-analysis-candidate.v1','plan_id':plan['plan_id']}))
    if evidence=='PACKET_BOUND':fields['analysis_input_evidence']='PACKET_BOUND'
    if version is not None:
        fields['analysis_plan_schema']=version
    if selection is not None:fields['analysis_selection_sha256']=selection
    return dict(plan,strategy_sha256=identity['strategy_sha256']),fields


def _fine_analysis_job_spec(job):
    """Rebuild the reservation for the writer, native child and loaded source check."""
    spec={'experiment_id':job.get('analysis_experiment_id'),'input_version':job.get('analysis_input_version'),
          'pit_manifest_path':job.get('analysis_pit_manifest_path')}
    if 'analysis_plan_schema' in job:spec['plan_schema']=job['analysis_plan_schema']
    if 'analysis_selection_sha256' in job:spec['selection_sha256']=job['analysis_selection_sha256']
    return spec


def _local_job_binding(root,job):
    """Closed job keys and exact persistent lifecycle, before any local route."""
    from producer import runtime_context_v1 as R
    if type(job)is not dict:raise ValueError("local_full_persistent_job_binding")
    state=S.state_locked(root)
    if job.get('stage')=='FINE_ANALYSIS':
        spec=_fine_analysis_job_spec(job)
        _,expected=_fine_analysis_fields(root,spec)
        rows=[row for row in state['supply']['jobs'] if row.get('candidate_hash')==expected['candidate_hash']]
        lifecycle={'item','batch_id','attempt_id','status','reserved_at','starting_at','pid','born','started_at',
                   'research_exit','ended_at','result_sha256','reason','observed_at'}
        if (len(rows)!=1 or job!=rows[0] or set(job)-set(expected)-lifecycle
            or any(type(job.get(k)) is not type(v) or job.get(k)!=v for k,v in expected.items())
            or not {'item','batch_id','attempt_id','status','reserved_at'}<=set(job)
            or job['status'] not in {'FINE_ANALYSIS_RESERVED','STARTING','RESEARCHING','RECONCILE_REQUIRED',
                'FINE_ANALYSIS_RESULT_READY','FINE_ANALYSIS_FAILED'}
            or job['attempt_id']!=S.digest({'candidate_hash':job['candidate_hash'],'item':job['item'],'batch_id':job['batch_id']})):
            raise ValueError('fine_analysis_job_binding')
        # Check the frozen candidate even if a selected job lost its selection field.
        # Older unselected jobs keep their original batch and do not acquire a new pin.
        batch=R.C._safe(root,'freeze/batch'+job['batch_id'][1:]+'.json')
        candidate=dict(expected,item=job['item'],attempt_id=job['attempt_id'])
        if S.load(batch).get('candidates')!=[candidate]:
            raise ValueError('fine_analysis_frozen_candidate_changed')
        return rows[0]
    _,expected=R._local_fields(root,state,plan=R.frozen_job_plan(root,state,job))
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


LATE_REJECTIONS="records/research_late_receipt_rejections.jsonl"


def _late_receipt(root, job):
    """The original attempt's own result or refusal file is present: validate it, never isolate it.

    Bytes already refused once by _refuse_late_receipt are not a pending receipt;
    different bytes at the same path are validated again."""
    if not job.get("local_plan_id"):return False
    item=Path(root)/"items"/job["item"];refusal=item/"worker_refusal.json"
    if refusal.exists() or refusal.is_symlink():return True
    path=item/"result.json"
    # A link at the receipt path, dangling or not, is a receipt to resolve, never "no receipt".
    if path.is_symlink():return True
    if not path.is_file():return False
    book=Path(root)/LATE_REJECTIONS
    if not book.is_file():return True
    rejection=str(job.get("attempt_id"))+":"+S.file_hash(path)
    return not any(r.get("rejection_id")==rejection for r in S.journal_rows(book))


def _refuse_late_receipt(root, job):
    """A late result.json of an exactly isolated attempt whose child is still gone, and
    whose bytes are not JSON, is refused once: bytes and isolation stay, the queue moves on.

    Returns False (caller re-raises) for anything else: no isolation on record for this
    attempt, a child not provably gone, a symlink, or bytes that parse (a decodable
    result is judged by the original validator, whose identity checks stay in force).
    I/O errors propagate from here unchanged."""
    import json
    path=Path(root)/"items"/job["item"]/"result.json"
    if path.is_symlink() or not path.is_file():return False
    with S.lock(Path(root)/"state/.core-write.lock"):
        state=S.state_locked(root)
        current=next((j for j in state["supply"]["jobs"] if j.get("candidate_hash")==job.get("candidate_hash")),None)
        if (current is None or current.get("attempt_id")!=job.get("attempt_id")
                or not S._child_gone(current) or S.isolation_event(state,current) is None):
            return False
        raw=path.read_bytes()
        try:
            json.loads(raw);return False
        except ValueError:
            pass
        digest=S.file_hash(path)
        if hashlib.sha256(raw).hexdigest()!=digest:return False   # changed while read: not settled
        event=S.isolation_event(state,current)
        S.append_once(Path(root)/LATE_REJECTIONS,{"rejection_id":current["attempt_id"]+":"+digest,
            "classification":"LATE_RECEIPT_UNDECODABLE","at":S.now(),"item":current["item"],
            "candidate_hash":current["candidate_hash"],"attempt_id":current["attempt_id"],
            "pid":current["pid"],"born":current["born"],"isolated_at":event["at"],
            "result_path":str(path.relative_to(Path(root))),"result_sha256":digest,"result_bytes":len(raw),
            "economic_evidence":"UNKNOWN","counts_as_executed_research":False,
            "global_total_trials":"UNKNOWN_NOT_RESET"},"rejection_id",current["attempt_id"]+":"+digest)
    return True


def _quarantined(state, job):
    """An unknown job whose original child is provably gone isolates only its own candidate.

    Its outcome stays unresolved: no recompute, no release, its holdout stays
    reserved as unconfirmed. Every other RECONCILE_REQUIRED job still blocks,
    because a child that may still run must not share the queue with a new one.
    """
    return S.isolated(state, job)


def _local_reserve(root,R,*,analysis=None):
    """One frozen-plan reservation under the original writer/queue protocol."""
    import re
    root = Path(root)
    fence = S.snapshot_writes(root, wait=False) if analysis is not None else nullcontext()
    with fence, S.lock(root/"state/.core-write.lock"):
        state = S.state_locked(root);supply = state["supply"]
        jobs=supply["jobs"];native=R.local_pointer(state)
        if any([S.record_isolation(state,j) for j in jobs[96:] if not _late_receipt(root,j)]):S.save_state(root,state)
        native_book=state.get('native_test',{})
        if type(native_book) is not dict:raise ValueError('native_test_state')
        analysis_book=native_book.get('fine_analysis')
        if analysis is None:
            if type(analysis_book) is dict and analysis_book.get('reservation_intent') is not None:
                raise BlockingIOError('fine_analysis_intent_requires_reconciliation')
            plan,fields=R._local_fields(root,state);local=native;reserved_status='RESERVED'
        else:
            if type(native) is dict and native.get('reservation_intent') is not None:
                raise BlockingIOError('local_intent_requires_reconciliation')
            plan,fields=_fine_analysis_fields(root,analysis)
            if analysis_book is None:
                analysis_book={};state.setdefault('native_test',{})['fine_analysis']=analysis_book
            if type(analysis_book) is not dict:raise ValueError('fine_analysis_reservation_state')
            local=analysis_book;reserved_status='FINE_ANALYSIS_RESERVED'
        if type(local) is not dict:
            raise ValueError("local_predeclared_pointer_required")
        intent = local.get("reservation_intent")
        matches = [j for j in jobs if j.get("candidate_hash") == fields["candidate_hash"]]
        if len(matches)>1:raise ValueError("local_duplicate_candidate")
        if matches:
            if intent is not None:raise ValueError("local_committed_intent_requires_reconciliation")
            if (any(matches[0].get(k)!=v for k,v in fields.items())
                    or (analysis is not None and matches[0].get('analysis_selection_sha256')!=fields.get('analysis_selection_sha256'))):
                raise ValueError("local_committed_identity_changed")
            return matches[0]
        if analysis is not None and any(j.get('status')=='FINE_ANALYSIS_RESERVED' for j in jobs):
            raise BlockingIOError('fine_analysis_existing_reservation')
        if any(j.get("status") in {"STARTING","RESEARCHING","FINE_ANALYSIS_RUNNING","FINE_ANALYSIS_RECONCILE_REQUIRED"}
               or (j.get("status")=="RECONCILE_REQUIRED" and not _quarantined(state,j)) for j in jobs):
            raise BlockingIOError("local_existing_child_requires_reconciliation")
        if state.get("input_update",{}).get("state") in {"DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"}:
            raise BlockingIOError("local_input_transaction_requires_reconciliation")
        h9=plan.get('native_profile')==R.NATIVE_H9_PROFILE
        source = R.C._safe(root,('freeze/fine-analysis-sources/'+plan['plan_id']+'.py') if analysis is not None
            else ('freeze/native_h9_inputs/'+fields['native_h9_version']+'/strategy.py')
            if h9 else "strategies/qfthin_"+fields["param_id"].lower()+".py")
        if h9 and (not source.is_file()or S.file_hash(source)!=plan['strategy_sha256']
                   or source.read_bytes()!=plan['strategy_source'].encode()):
            raise ValueError('native_h9_frozen_source_changed')
        if intent is None:
            if not h9 and source.exists():raise ValueError("local_orphan_source_no_new_reservation")
            batch_highwater=9;item_highwater=0
            def batch(value):
                nonlocal batch_highwater
                if value is None:return
                if type(value)is not str or not re.fullmatch(r"B[1-9][0-9]{0,8}",value):raise ValueError("local_batch_highwater")
                batch_highwater=max(batch_highwater,int(value[1:]))
            batch(supply.get("last_batch"))
            for job in jobs:
                batch(job.get("batch_id",job.get("batch")))
                if type(job.get("item"))is not str or not job["item"].isdigit():raise ValueError("local_item_highwater")
                item_highwater=max(item_highwater,int(job["item"]))
            with os.scandir(root/"freeze") as frozen:
                for entry in frozen:
                    if not(entry.name.startswith("batch") and entry.name.endswith(".json")):continue
                    path=Path(entry.path)
                    R.C._safe(root,str(path.relative_to(root)))
                    match=re.fullmatch(r"batch([1-9][0-9]{0,8})\.json",path.name)
                    if not match:raise ValueError("local_batch_filename")
                    value=S.load(path);batch(value.get("batch_id"));batch_highwater=max(batch_highwater,int(match[1]))
                    if any(c.get("candidate_hash")==fields["candidate_hash"]for c in value.get("candidates",[])):
                        raise ValueError("local_orphan_batch_no_new_reservation")
            with ExitStack() as scans:
                directories=scans.enter_context(os.scandir(root/"items"))if(root/"items").exists()else()
                for entry in directories:
                    path=Path(entry.path)
                    R.C._safe(root,str(path.relative_to(root)))
                    if path.name.isdigit():item_highwater=max(item_highwater,int(path.name))
            ledger=R.C._safe(root,"records/qfthin_research.jsonl")
            if ledger.exists():
                for row in S.journal_rows(ledger):
                    if row.get("classification")!="RESEARCH_ITEM":continue
                    if type(row.get("item"))is not str or not row["item"].isdigit():raise ValueError("local_ledger_item")
                    item_highwater=max(item_highwater,int(row["item"]))
            item=str(item_highwater+1);number=batch_highwater+1
            if int(item)>999999999 or number>999999999:raise ValueError("local_allocation_bound")
            job=dict(fields,item=item,batch_id="B"+str(number),status=reserved_status,reserved_at=S.now())
            job["attempt_id"]=S.digest({"candidate_hash":fields["candidate_hash"],"item":item,"batch_id":job["batch_id"]})
            intent={"plan_id":plan["plan_id"],"job":job,"number":number,"source_sha256":plan["strategy_sha256"]}
            if len(S.canonical(intent))>16384:raise ValueError("local_reservation_intent_bound")
            local["reservation_intent"]=intent;S.save_state(root,state)
        job=intent["job"]
        if (set(intent)!={"plan_id","job","number","source_sha256"}or intent["plan_id"]!=plan["plan_id"]
                or set(job)!=set(fields)|{"item","batch_id","attempt_id","status","reserved_at"}
                or any(job.get(k)!=v for k,v in fields.items())or job.get("status")!=reserved_status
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
    if job.get('stage')=='FINE_ANALYSIS':
        if not path.is_file():
            return S.update_job(root,job['candidate_hash'],status='RECONCILE_REQUIRED',research_exit=code,
                reason='fine_analysis_unknown_no_replay',observed_at=S.now())
        import node_runtime_v1 as node
        try:result=node.validate_fine_analysis_result(root,job,runner)
        except (ValueError,OSError,KeyError,TypeError):
            return S.update_job(root,job['candidate_hash'],status='RECONCILE_REQUIRED',research_exit=code,
                reason='fine_analysis_result_invalid_no_replay',observed_at=S.now())
        if code is not None and (type(code)is not int or (code==0)!=(result['execution_status']=='COMPLETE')):
            return S.update_job(root,job['candidate_hash'],status='RECONCILE_REQUIRED',research_exit=code,
                reason='fine_analysis_exit_result_conflict',observed_at=S.now())
        state='FINE_ANALYSIS_RESULT_READY' if result['execution_status']=='COMPLETE' else 'FINE_ANALYSIS_FAILED'
        return S.update_job(root,job['candidate_hash'],status=state,research_exit=code,
            result_sha256=S.file_hash(path),ended_at=S.now(),reason='FINE_ANALYSIS_NOT_GRANTED')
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
    if 'parent_feedback'in job:record['parent_feedback']=job['parent_feedback']
    if job.get('research_pair') is not None:
        record.update({k:result[k] for k in ('research_config_sha256','research_question_sha256','pair','main_trade_count',
            'counts_as_effective_research','counts_as_trial','economic_candidate_criteria_passed','funding_raw_sha256')})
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
    """The fixed cursor contract owns reconnect ordering; research stays separate."""
    from refresh_hub_status import native_cycle
    from producer import live_retirement_signer_v1 as retire

    if signer is None or opener is None:
        raise ValueError("native_RAM_signer_and_trusted_opener_required")
    try:
        retirement = retire.retain_request(root, signer)
    except S.LockBusy:
        retirement = {"state": "RETIREMENT_SIGNING_WAIT_LOCAL_LOCK"}
    except retire.wire.ContractError as exc:
        retirement = {"state": "RETIREMENT_SIGNING_INSPECT", "reason": str(exc)}
    except (OSError, ValueError, TypeError) as exc:
        retirement = {"state": "RETIREMENT_SIGNING_INSPECT", "reason": type(exc).__name__}
    try:
        result=native_cycle(root,signer=signer,opener_factory=opener)
    except Exception as exc:
        result = {"state":"UNKNOWN_RETAIN_ORIGINALS","error":type(exc).__name__,
                  "source_ref":"state/native_transport_io.json","checked_at":S.now()}
        if retirement is not None:
            result["live_retirement"] = retirement
        S.observe(root,native_transport=result)
        raise
    if retirement is not None:
        result["live_retirement"] = retirement
    S.observe(root,native_transport=result)
    return result


def _native_bo2_preheat(root, version, python):
    """One frozen BO2 input lane inside the existing loop; never global current."""
    from producer import runtime_context_v1 as R
    import input_versions as I
    from datetime import datetime
    root=Path(root);state=S.state_locked(root)
    if state.get("input_update",{}).get("state") in {
            "DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"}:
        return {"state":"WAIT_EXISTING_INPUT_RECOVERY","blocks_input":False}
    previous=state["native_test"].get("bo2_preheat")
    if previous is not None and (type(previous)is not dict or previous.get("scope")!=I.BO2_PREHEAT
            or previous.get("state")not in{"DECLARED","FAILED","PUBLISHED","REGISTERED","DONE","WAIT_REPAIR","UNKNOWN"}):
        raise ValueError("native_BO2_progress_inspect")
    if previous is not None:
        required={"scope","source_input_version","plan_id","execution_id","attempt","state"}
        if (not required.issubset(previous) or type(previous["attempt"])is not int
                or previous["attempt"]not in(1,2) or any(type(previous[k])is not str
                or len(previous[k])!=64 or any(c not in"0123456789abcdef"for c in previous[k])
                for k in("source_input_version","plan_id"))
                or previous["execution_id"]!=previous["plan_id"]+"-%04d"%previous["attempt"]
                or previous["state"]in{"PUBLISHED","DONE"}and (type(previous.get("input_version"))is not str
                    or len(previous["input_version"])!=64 or any(c not in"0123456789abcdef"for c in previous["input_version"]))
                or previous["state"]=="REGISTERED"and (type(previous.get("registered_plan_id"))is not str
                    or len(previous["registered_plan_id"])!=64 or any(c not in"0123456789abcdef"for c in previous["registered_plan_id"]))
                or previous["state"]=="FAILED"and (type(previous.get("receipt_sha256"))is not str
                    or len(previous["receipt_sha256"])!=64 or type(previous.get("next_attempt_epoch"))not in(int,float))
                or previous["state"]=="WAIT_REPAIR"and not (type(previous.get("reason"))is str
                    or type(previous.get("receipt_sha256"))is str)):
            raise ValueError("native_BO2_progress_inspect")
    terminal={"REGISTERED","DONE","WAIT_REPAIR"}
    if previous and previous["state"]in terminal and previous["source_input_version"]==version:
        return {"state":"WAIT_NATIVE_BO2_"+previous["state"],"blocks_input":False}
    progress=previous if previous and previous["state"]not in terminal else None
    if progress is None and not any(w.get("legacy_param_id")=="BO2"
            and w.get("reason")=="WAIT_FROZEN_PREHEAT" and w.get("missing_hours")==7
            for w in state["native_test"].get("fresh_waits",[])):
        return {"state":"WAIT_NATIVE_NO_BO2_PREHEAT","blocks_input":False}
    source=progress["source_input_version"]if progress else version
    attempt=progress["attempt"]if progress else 1
    plan=R.prepare_bo2_preheat(root,source,attempt)
    def save(value):
        nonlocal previous,progress
        with S.lock(root/"state/.core-write.lock"):
            current=S.state_locked(root)
            if current["native_test"].get("bo2_preheat")!=previous:
                raise ValueError("native_BO2_progress_changed_inspect")
            current["native_test"]["bo2_preheat"]=value;S.save_state(root,current)
        previous=progress=value
    def declare(p):
        path=I.safe(root,"state/input_download/"+p["execution_id"]+".plan.json")
        S.exclusive(path,S.canonical(p)+b"\n")
        save({"scope":I.BO2_PREHEAT,"source_input_version":source,"plan_id":p["plan_id"],
              "execution_id":p["execution_id"],"attempt":p["attempt"],"state":"DECLARED"})
    def retry_at(receipt):
        stamp=receipt.get("exited_at")
        if type(stamp)is not str:raise ValueError("native_BO2_failure_time_inspect")
        parsed=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        if parsed.tzinfo is None:raise ValueError("native_BO2_failure_time_inspect")
        return parsed.timestamp()+min(3600,900*plan["attempt"])
    if progress is None:
        declare(plan)
    elif any(progress.get(k)!=plan[k]for k in("plan_id","execution_id","attempt")):
        raise ValueError("native_BO2_frozen_progress_changed")
    receipt_path=I.safe(root,"state/input_download/"+plan["execution_id"]+".receipt.json")
    receipt=S.load(receipt_path)
    if progress["state"]=="UNKNOWN" and receipt is None:
        return {"state":"WAIT_NATIVE_BO2_INPUT_RECOVERY","blocks_input":True}
    if progress["state"]=="FAILED" and (receipt is None or
            S.file_hash(receipt_path)!=progress["receipt_sha256"]):
        return {"state":"WAIT_NATIVE_BO2_TERMINAL_RECEIPT_CHANGED","blocks_input":True}
    if receipt is not None:
        if (type(receipt)is not dict or receipt.get("plan_id")!=plan["plan_id"]
                or receipt.get("execution_id")!=plan["execution_id"]):
            return {"state":"WAIT_NATIVE_BO2_RECEIPT_IDENTITY_INSPECT","blocks_input":True}
        if receipt.get("status")=="EXITED" and (receipt.get("exit_code")!=0 or receipt.get("resource_stop")):
            if type(receipt.get("exit_code"))is not int:
                return {"state":"WAIT_NATIVE_BO2_EXIT_UNKNOWN","blocks_input":True}
            deadline=retry_at(receipt)
            failure=dict(progress,state="WAIT_REPAIR"if attempt>=2 else"FAILED",
                receipt_sha256=S.file_hash(receipt_path),next_attempt_epoch=deadline)
            if failure!=progress:save(failure)
            if attempt>=2 or time.time()<deadline:
                return {"state":"WAIT_NATIVE_BO2_REPAIR"if attempt>=2 else"WAIT_NATIVE_BO2_RETRY","blocks_input":False}
            plan=R.prepare_bo2_preheat(root,source,attempt+1);declare(plan)
    # Existing complete owns the input lock, first child/stage, receipt and
    # idempotent publish recovery. It never spawns over an unknown receipt/stage.
    if progress["state"]=="PUBLISHED":
        result={"state":"PREHEAT_PUBLISHED_NOT_GLOBAL_CURRENT","input_version":progress["input_version"]}
    else:
        if (S.load(I.safe(root,"state/input_download/"+plan["execution_id"]+".receipt.json"))is None
                and not I.stage_path(root,plan).exists() and I.managed_bytes(root)>=I.DOWNLOAD_LIMIT):
            return {"state":"WAIT_NATIVE_BO2_DOWNLOAD_LIMIT","blocks_input":False}
        try:
            result=I.complete_native_preheat(root,plan,python)
        except ValueError as exc:
            settled=S.load(I.safe(root,"state/input_download/"+plan["execution_id"]+".receipt.json"))
            if (type(settled)is dict and settled.get("status")=="EXITED"
                    and settled.get("execution_id")==plan["execution_id"]
                    and settled.get("plan_id")==plan["plan_id"]):
                save(dict(progress,state="WAIT_REPAIR",reason=str(exc)[:128]))
                return {"state":"WAIT_NATIVE_BO2_REPAIR","blocks_input":False}
            raise
    if result["state"]=="WAIT_INPUT_RESOURCES":
        return {"state":"WAIT_NATIVE_BO2_RESOURCES","blocks_input":False}
    if result["state"]=="DOWNLOAD_RECONCILE_REQUIRED":
        value=dict(progress,state="UNKNOWN")
        if value!=progress:save(value)
        return {"state":"WAIT_NATIVE_BO2_INPUT_RECOVERY","blocks_input":True}
    if result["state"]=="DOWNLOAD_FAILED":
        receipt=result["receipt"]
        if (receipt.get("status")!="EXITED"or receipt.get("execution_id")!=plan["execution_id"]
                or receipt.get("plan_id")!=plan["plan_id"]or type(receipt.get("exit_code"))is not int):
            return {"state":"WAIT_NATIVE_BO2_EXIT_UNKNOWN","blocks_input":True}
        save(dict(progress,state="WAIT_REPAIR"if plan["attempt"]>=2 else"FAILED",
                  receipt_sha256=S.file_hash(I.safe(root,"state/input_download/"+plan["execution_id"]+".receipt.json")),
                  next_attempt_epoch=retry_at(receipt)))
        return {"state":"WAIT_NATIVE_BO2_REPAIR"if plan["attempt"]>=2 else"WAIT_NATIVE_BO2_RETRY","blocks_input":False}
    if result["state"]!="PREHEAT_PUBLISHED_NOT_GLOBAL_CURRENT":
        return {"state":"WAIT_NATIVE_BO2_PAUSE","blocks_input":True}
    published=result["input_version"]
    value=dict(progress,state="PUBLISHED",input_version=published)
    if value!=progress:save(value)
    registered=R.preregister_fresh(root,published)
    if registered["state"].startswith("WAIT_"):
        save(dict(progress,state="DONE"))
        return {"state":"WAIT_NATIVE_BO2_DONE","blocks_input":False}
    save(dict(progress,state="REGISTERED",registered_plan_id=registered["plan_id"]))
    return {"state":"PREHEAT_NATIVE_PLAN_PREDECLARED","registration":registered,"blocks_input":False}


def _native_before_registered(root, python):
    from producer import runtime_context_v1 as R
    import result_delivery as D
    # A receipt of the same attempt that arrived after it was marked unknown
    # goes through the existing validation first, isolated or not.
    jobs=S.jobs(root)
    late=[j for j in jobs[96:] if j["status"]=="RECONCILE_REQUIRED" and _late_receipt(root,j)]
    for job in late:
        try:recover(root,job)
        except ValueError:
            if not _refuse_late_receipt(root,job):raise
    if late:jobs=S.jobs(root)
    isolated=set()
    if any(j["status"]=="RECONCILE_REQUIRED" and not _late_receipt(root,j) for j in jobs[96:]):
        with S.lock(root/"state/.core-write.lock"):
            state=S.state_locked(root);later=state["supply"]["jobs"][96:]
            if any([S.record_isolation(state,j) for j in later if not _late_receipt(root,j)]):S.save_state(root,state)
            isolated={j.get("candidate_hash") for j in later if _quarantined(state,j)}
    for job in jobs[96:]:
        if job["status"] in {"STARTING","RESEARCHING"} or (job["status"]=="RECONCILE_REQUIRED" and job.get("candidate_hash") not in isolated):
            updated=recover(root,job)
            if updated["status"] in {"STARTING","RESEARCHING","RECONCILE_REQUIRED"}:
                return "WAIT_RECOVERY", None
    from consume_feedback import advance_bar_replay
    try:replay=advance_bar_replay(root,python=python)
    except (ValueError,OSError,RuntimeError)as exc:
        S.observe(root,feedback_replay={'state':'INCOMPLETE','error_type':type(exc).__name__,'independent_supply_continues':True})
        replay=None
    if replay is not None:return replay, None
    # Finish attribution even when no successor is available or new work pauses.
    with S.lock(root/"state/.core-write.lock"):
        state=S.state_locked(root);pointer=R.local_pointer(state)
        if pointer is not None:
            plan=R.native_active_plan(root,state)
            parents=[j for j in state['supply']['jobs']if j.get('local_plan_id')==pointer['plan_id']]
            if (plan.get('research_configuration',{}).get('value',{}).get('schema_version')==2
                    and len(parents)==1 and (parents[0]['status']in {'LOCAL_RESULT_READY','FAILED','PACKAGED'}
                        or S.isolation_event(state,parents[0]) is not None)):
                decision=R.C.research_followup(root,state,pointer['plan_id'])
                R.C.validate_research_followup(root,state,decision)
                previous=state['native_test'].get('terminal_research_decision')
                if previous!=decision:
                    if previous is not None and previous!=plan.get('research_decision'):
                        raise ValueError('research_terminal_decision_unconsumed')
                    state['native_test']['terminal_research_decision']=decision
                    S.save_state(root,state)
    queued={S.load(p).get("item") for p in (root/"outbox").glob("*.result-queued")};delivery_wait=None
    for job in S.jobs(root)[96:]:
        if job["status"] in {"LOCAL_RESULT_READY","FAILED"} and job.get("result_sha256") and job["item"] not in queued:
            path=R.C._safe(root,"items/"+job["item"]+"/result.json")
            if S.file_hash(path)!=job["result_sha256"]:
                raise ValueError("native_completed_result_changed")
            if D.queue(root,job["item"],job["param_id"],S.load(path),"TEST") is None:
                delivery_wait='WAIT_RESULT_DELIVERY_POLICY'
                break
            return "PROGRESS", None
    return None, delivery_wait


def _native_registered_evaluation(root):
    revisited={}
    while True:
        result=_native_registered_once(root,revisited)
        if type(result) is not tuple:return result
        name,reason=result
        if name in revisited:return None
        revisited[name]=reason


def _native_registered_once(root,revisited):
    # Cached NR evaluations use the SAME trial journal and research slot. They
    # do not need Hub result capacity and never replace the transport SideWork.
    from producer import freqai_research as F
    try:
        observations=[dict(experiment_id=name,state=revisited[name]) for name in sorted(revisited)[:3]]
        registered=(F.next_registered_evaluation(root,observations=observations,skip=revisited,
                    skip_history_ready=any(reason in ('WAIT_HOST_CHILD_CAPACITY','WAIT_PRIOR_NATIVE_RUNNING')
                                           for reason in revisited.values()))
            if revisited else F.next_registered_evaluation(root,observations=observations))
        if registered is None and not revisited and not S.control(root)['pause_new']:
            if F.register_nr_feedback_diagnostic(root, observations=observations) is not None:
                registered=F.next_registered_evaluation(root,observations=observations)
            elif os.environ.get("QF_LOCAL_RESEARCH_ONLY")=="1":
                try:
                    from producer import generated_history_supply
                except ImportError as exc:
                    with snapshot_writes(root):S.observe_changed(root,nr_evaluation={
                        "state":"GENERATED_SUPPLY_UNAVAILABLE","error":exc.name})
                    return None
                try:
                    supplied=generated_history_supply.refill(root)
                except FileNotFoundError as exc:
                    with snapshot_writes(root):S.observe_changed(root,nr_evaluation={
                        "state":"WAIT_GENERATED_INPUT","file":Path(exc.filename).name if exc.filename else None})
                    return None
                if supplied==generated_history_supply.SCAN_ADVANCED:
                    return supplied
                if supplied==generated_history_supply.COARSE_WAIT:
                    return None  # The supply reader persisted this specific wait.
                if supplied is not None:
                    registered=F.next_registered_evaluation(root,observations=observations)
        if registered is not None and (registered['state']in('RESULT','RUNNING')or not S.control(root)['pause_new']):
            resources=guardrails(root)if registered['state']=='READY'else{'ok':True}
            if resources['ok']:
                evaluated=F.run_registered_batch(root,[registered['experiment_id']],
                    parent_decision_record_id=registered.get('parent_decision_record_id'))
                if observations:evaluated['bounded_observations']=observations
                with snapshot_writes(root):S.observe(root,nr_evaluation=evaluated)
                states={r['state'] for r in evaluated['experiments']}
                if states & {'DECIDED','FAILED','HOST_REQUESTED'}:return 'PROGRESS'
                if registered['state']=='RUNNING' and 'INSPECT_RUNNING_UNKNOWN' in states:
                    return (registered['experiment_id'],'INSPECT_RUNNING_UNKNOWN')
                if registered['state']=='READY':
                    for wait in ('WAIT_HOST_CHILD_CAPACITY','WAIT_PRIOR_NATIVE_RUNNING'):
                        if wait in states:return (registered['experiment_id'],wait)
            else:
                with snapshot_writes(root):
                    S.observe_changed(root,nr_evaluation=dict(registered,state='WAIT_RESOURCE',
                        resource_admission=resources,bounded_observations=observations))
        else:
            waiting={'state':'NO_READY_EVALUATION','bounded_observations':observations}
            if registered is not None:waiting.update(registered,state='WAIT_PAUSE')
            with snapshot_writes(root):
                S.observe_changed(root,nr_evaluation=waiting)
    except (ValueError,OSError,KeyError,TypeError)as error:
        with snapshot_writes(root):
            S.observe(root,nr_evaluation={'state':'INCOMPLETE','error_type':type(error).__name__,
                'independent_supply_continues':True})


def _run_catalogue_job(root,job,python,run):
    if job['status']!='RESERVED':return 'WAIT_NATIVE_NEW_FROZEN_INPUT'
    if S.control(root)['pause_new']:return 'WAIT_PAUSE'
    from producer import freqai_historical_run as history
    if history.history_compute_active(root,S.state_locked(root)):
        return 'WAIT_NATIVE_HISTORY_RUNNING'
    run(root,job,python)
    return 'PROGRESS'


def _native_after_registered(root, delivery_wait, python, run):
    from producer import runtime_context_v1 as R
    import input_versions as I
    import result_delivery as D
    if delivery_wait is not None:return delivery_wait
    if S.control(root)["pause_new"]:
        return "WAIT_PAUSE"
    capacity=D._capacity(root)
    if capacity is False or capacity is None:
        return "WAIT_RESULT_CAPACITY_POLICY"
    D._budget(root,capacity,add_results=1)
    # Existing active work precedes calendar advancement, including a reserved
    # job after a crash. Input acquisition never creates another dispatcher.
    with S.lock(root/"state/.core-write.lock"):
        state=S.state_locked(root)
        pointer=R.local_pointer(state)
        if pointer is not None:
            S._finish_intent(root,state)
    existing=[] if pointer is None else [j for j in state["supply"]["jobs"] if j.get("local_plan_id")==pointer["plan_id"]]
    active_h9=pointer is not None and R.native_active_plan(root,state).get('native_profile')==R.NATIVE_H9_PROFILE
    version=state.get("input_version_current")
    # A dead unknown parent that is isolated is settled for the queue (UNKNOWN, no inference).
    finished=bool(existing and (existing[0]["status"] in {"LOCAL_RESULT_READY","FAILED","PACKAGED"}
                                or S.isolated(state,existing[0])))
    if pointer is None or finished:
        # A reserved diagnostic is already in the planner's "seen" set. Replanning
        # would replace its publication before the original attempt can resume.
        # The wait handler still revalidates the publication and all start guards.
        if (state.get("input_update", {}).get("state") == "WAIT_FINE_ANALYSIS"
                and any(j.get("stage") == "FINE_ANALYSIS" and j.get("status") == "FINE_ANALYSIS_RESERVED"
                        for j in state["supply"]["jobs"])):
            return "WAIT_FINE_ANALYSIS"
        configuration=R.C.node_research(root)
        if configuration is not None and not R.C.matches_node_research(root,
                I.resolve(root,{"input_version":version})['manifest']['identity'].get('research_configuration')):
            incoming=I.advance(root,python)
            newer=S.state_locked(root).get("input_version_current")
            if newer==version:return incoming.get('state','WAIT_CONFIGURED_INPUT')
            version=newer
    if (not existing and not active_h9) or finished:
        registered=R.preregister_fresh(root,version)
        if registered["state"].startswith("WAIT_"):
            if R.local_context(root,version).get('research_configuration') is not None:
                if registered.get("waiting") and R.C.research_queue(root) is not None:
                    # A blocked original/result is not exhaustion of this arm.
                    return registered["waiting"][0]["reason"]
                incoming=I.advance(root,python)
                newer=S.state_locked(root).get("input_version_current")
                if newer==version:return incoming.get('state',incoming.get('reason',registered['state']))
                registered=R.preregister_fresh(root,newer)
                if registered['state'].startswith('WAIT_'):return registered['state']
                _local_runtime(root)
                job=_local_reserve(root,R)
                return _run_catalogue_job(root,job,python,run)
            # A blocked catalogue member is not factory exhaustion. Preserve its
            # WAIT and check the already authorized independent calendar arm.
            preheat=_native_bo2_preheat(root,version,python)
            if preheat.get("blocks_input"):
                return preheat["state"]
            if preheat["state"]=="PREHEAT_NATIVE_PLAN_PREDECLARED":
                registered=preheat["registration"]
            else:
                incoming=I.advance(root,python)
                if incoming.get("state") in {"DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"}:
                    return "WAIT_INPUT_RECOVERY"
                newer=S.state_locked(root).get("input_version_current")
                if newer==version:
                    return registered["state"]
                registered=R.preregister_native(root,newer)
                if registered["state"]=="WAIT_NATIVE_NEW_FROZEN_INPUT":
                    return "WAIT_NATIVE_NEW_FROZEN_INPUT"
    _local_runtime(root)
    job=_local_reserve(root,R)
    return _run_catalogue_job(root,job,python,run)


def _fine_jobs(root):
    # S.jobs can finish a pending batch intent even during discovery.
    with S.snapshot_writes(root, wait=False):
        return S.jobs(root)


def _fine_analysis_pending(root):
    """One analysis reservation shares the original resident's wait slot."""
    rows=[j for j in _fine_jobs(root) if j.get('stage')=='FINE_ANALYSIS' and j.get('status')=='FINE_ANALYSIS_RESERVED']
    if len(rows)>1:raise ValueError('fine_analysis_multiple_reservations')
    return rows[0] if rows else None


def _fine_analysis_cancel_unstarted(root,item,attempt):
    """Terminally record a known unstarted reservation; never replay a child."""
    import re
    root=Path(root)
    if type(item)is not str or not item.isdigit() or type(attempt)is not str or not re.fullmatch('[0-9a-f]{64}',attempt):
        raise ValueError('fine_analysis_cancel_identity')
    with S.snapshot_writes(root, wait=False), S.lock(root/'state/.core-write.lock'):
        state=S.state_locked(root);matches=[j for j in state['supply']['jobs'] if j.get('item')==item]
        if len(matches)!=1 or matches[0].get('attempt_id')!=attempt:raise ValueError('fine_analysis_cancel_identity')
        job=matches[0]
        if job.get('status')=='FINE_ANALYSIS_CANCELLED':return job
        if job.get('stage')!='FINE_ANALYSIS' or job.get('status')!='FINE_ANALYSIS_RESERVED':
            raise ValueError('fine_analysis_cancel_not_unstarted')
        book=state.get('native_test',{}).get('fine_analysis',{})
        if type(book) is not dict or book.get('reservation_intent') is not None:
            raise ValueError('fine_analysis_cancel_unknown_intent')
        if any(k in job for k in ('starting_at','pid','born','started_at','research_exit','result_sha256')):
            raise ValueError('fine_analysis_cancel_execution_evidence')
        if (root/'items'/item).exists() or (root/'items'/item).is_symlink():
            raise ValueError('fine_analysis_cancel_execution_evidence')
        plan_id=job.get('analysis_plan_id')
        if (type(plan_id)is not str or not re.fullmatch('[0-9a-f]{64}',plan_id)
                or job.get('candidate_hash')!=S.digest({'schema':'qf.fine-analysis-candidate.v1','plan_id':plan_id})
                or attempt!=S.digest({'candidate_hash':job['candidate_hash'],'item':item,'batch_id':job.get('batch_id')})):
            raise ValueError('fine_analysis_cancel_identity')
        source=root/'freeze/fine-analysis-sources'/(plan_id+'.py')
        if source.is_symlink() or source.resolve()!=source or not source.is_file() or S.file_hash(source)!=job.get('strategy_sha256'):
            raise ValueError('fine_analysis_cancel_source_changed')
        job.update(status='FINE_ANALYSIS_CANCELLED',reason='UNSTARTED_DIAGNOSTIC_IDENTITY_SUPERSEDED',ended_at=S.now())
        S.save_state(root,state)
        return job


def _fine_analysis_discover(root, *, publication=None):
    """Find an original request with a matching published analysis input."""
    import json,re
    from producer import fine_analysis_bridge as Bridge
    from producer import freqai_research as F
    root=Path(root);requests=root/'freeze/fine-analysis-requests';versions=root/'state/native_input_versions'
    manifest=root/'freeze/expression-b-originals/pit_manifest.json'
    if not requests.is_dir() or not versions.is_dir():return None
    jobs=_fine_jobs(root);seen={j.get('analysis_request_id') for j in jobs if j.get('stage')=='FINE_ANALYSIS'}
    candidates=[]
    for path in sorted(requests.glob('*.json')):
        if path.is_symlink() or not path.is_file() or path.stat().st_size>50000:continue
        try:request=json.loads(path.read_bytes())
        except (ValueError,OSError):continue
        rid=request.get('request_id') if type(request)is dict else None
        if publication is not None and rid!=publication[1]:continue
        if (type(rid)is not str or re.fullmatch('[0-9a-f]{64}',rid) is None or rid in seen
            or request.get('economic_qualification')!='NOT_GRANTED'):continue
        if F.digest({k:v for k,v in request.items() if k!='request_id'})!=rid:continue
        try:
            selection=Bridge.require_request_selection(root,request,minimum_trades=Bridge.RESIDENT_MINIMUM_TRADES)
        except (OSError,ValueError,KeyError):
            continue
        candidates.append((request,selection))
    current=S.state_locked(root).get('input_version_current');items=sorted(versions.iterdir(),key=lambda p:(p.name!=current,p.name))
    if publication is not None:items=[p for p in items if p.name==publication[0]]
    for request,selection in candidates:
        for folder in items:
            if not folder.is_dir() or folder.is_symlink() or re.fullmatch('[0-9a-f]{64}',folder.name) is None:continue
            path=folder/'MANIFEST.json'
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size>16000000:continue
                value=json.loads(path.read_bytes());identity=value['identity'];config=identity['research_configuration']['value']
                generic=config.get('research_expression_generic')
                if type(generic) is dict:
                    originals=identity['expression_analysis_originals']
                    index=generic['funding_index_path']
                    if (type(index) is not str or not index or Path(index).is_absolute() or '..' in Path(index).parts):continue
                    source=root/index
                    if source.is_symlink() or not source.is_file() or source.resolve()!=source:continue
                    if (generic.get('experiment_id')==request.get('experiment_id')
                        and generic.get('packet_sha256')==request.get('packet_sha256')
                        and originals.get('request_id')==request.get('request_id')
                        and originals.get('terminal_record_id')==request.get('terminal_record_id')
                        and originals.get('packet_sha256')==request.get('packet_sha256')
                        and originals.get('original_config_sha256')==request.get('execution_config_sha256')):
                        spec={'experiment_id':request['experiment_id'],'input_version':folder.name,
                              'pit_manifest_path':str(source),'selection_sha256':selection}
                        if (_resident_finite_input(identity) or
                                (identity.get('analysis_only') is True and os.environ.get('QF_NATIVE_TEST_OFFLINE_ONCE')=='1')):
                            spec['plan_schema']='qf.fine-analysis-plan.v4-research'
                        return spec
                    continue
                originals=identity['expression_originals']
                if (manifest.is_file() and not manifest.is_symlink() and config.get('research_expression_b') is True and config.get('research_expression_variant')=='F8_DECISION_ONLY_V1'
                    and originals['packet']['sha256']==request.get('packet_sha256')
                    and originals['config']['sha256']==request.get('execution_config_sha256')):
                    return {'experiment_id':request['experiment_id'],'input_version':folder.name,
                            'pit_manifest_path':str(manifest),'selection_sha256':selection}
            except (ValueError,OSError,KeyError,TypeError):continue
    return None


def _fine_publication(root):
    # A wait string alone is not a handoff. Bind the original publisher's
    # durable intent, receipt, funding parents and dedicated version.
    import re
    from producer import runtime_context_v1 as R
    state=S.state_locked(root)
    update=state.get('input_update',{})
    if update.get('state')!='WAIT_FINE_ANALYSIS':return None
    version=update.get('input_version')
    plan=update.get('plan_id')
    if not all(type(x)is str and re.fullmatch('[0-9a-f]{64}',x) for x in (version,plan)):
        return None
    receipt=S.load(R.C._safe(root,'state/input_download/'+plan+'.publish.json'))
    manifest=R.local_context(root,version)['manifest']
    data=manifest['identity']
    download=manifest['download_receipt']
    if (manifest['version']!=version or data.get('analysis_only') is not True
            or data.get('analysis_publication_contract')!='MULTIPARENT_FUNDING_V1'
            or download.get('status')!='EXITED' or download.get('plan_id')!=plan
            or not download.get('execution_id') or download['execution_id']!=update.get('execution_id')
            or receipt!={'version':version,'publication_mode':'ANALYSIS_ONLY',
                         'manifest_sha256':S.digest(S.canonical(manifest)+b'\n'),
                         'funding_parent_bindings_sha256':S.digest(data['funding_parent_bindings'])}):
        return None
    return version,data['expression_analysis_originals']['request_id']


def _run_fine_when_waiting(root, action, *, publication=None):
    pending = _fine_analysis_pending(root)
    if pending is None:
        spec = (_fine_analysis_discover(root) if publication is None
                else _fine_analysis_discover(root,publication=publication))
        if spec is None:
            return None
        from producer import runtime_context_v1 as R
        if publication is not None and (spec.get('plan_schema')!='qf.fine-analysis-plan.v4-research'
                or not spec.get('selection_sha256') or spec.get('input_version')!=publication[0]):
            return action
        pending = _local_reserve(root, R, analysis=spec)
        if pending.get('status') != 'FINE_ANALYSIS_RESERVED':
            return action
    if publication is not None and (
            (pending.get('analysis_input_version'),pending.get('analysis_request_id'))!=publication
            or pending.get('analysis_plan_schema')!='qf.fine-analysis-plan.v4-research'
            or not pending.get('analysis_selection_sha256')):
        return action
    from producer import freqai_historical_run as history
    if history.history_compute_active(root, S.state_locked(root)):
        return action
    run_research(root, pending, os.environ.get('QF_THIN_PYTHON', PY))
    return 'FINE_ANALYSIS_PROGRESS|'+action


def _fine_when_waiting(root, action, *, prepare_only=False):
    """Prepare one diagnostic request only while the original research waits."""
    if (os.environ.get('QF_LOCAL_RESEARCH_ONLY') != '1'
            or type(action) is not str or not action.startswith('WAIT_')):
        return action
    try:
        if S.control(root).get('pause_new') is not False or guardrails(root).get('ok') is not True:
            return action
        if prepare_only and action=='WAIT_FINE_ANALYSIS':
            publication=_fine_publication(root)
            if publication is None:return action
            return _run_fine_when_waiting(root,action,publication=publication) or action
        if not prepare_only:
            result = _run_fine_when_waiting(root, action)
            if result is not None:
                return result
        from producer import fine_analysis_bridge
        result = fine_analysis_bridge.advance_one(root, minimum_trades=fine_analysis_bridge.RESIDENT_MINIMUM_TRADES)
        try:
            with snapshot_writes(root):
                S.observe_changed(root,fine_status=result.get('state'),
                                  fine_candidates=result.get('candidates'))
        except Exception as error:
            print('fine_analysis_observe_error:',type(error).__name__,file=sys.stderr,flush=True)
        if result.get('state') in ('CREATED_OR_RECOVERED', 'EXISTING'):
            return 'FINE_PROGRESS|'+action
    except Exception as error:
        # A diagnostic preparation failure never replaces the original wait.
        # The resident's managed stderr preserves the failure class for review.
        reason=(type(error).__name__+': '+str(error)[:256]).encode('utf-8','backslashreplace').decode('utf-8')
        print('fine_analysis_prepare_error:', reason, file=sys.stderr, flush=True)
    return action


def native_iteration(root, *, python=PY, run=run_research, research_only=False):
    """Keep queue order; registered evaluation owns its own slot and write fences."""
    from producer import runtime_context_v1 as R
    root=Path(root);R.native_policy(root)
    with snapshot_writes(root):
        result,delivery_wait=_native_before_registered(root,python)
    if result is not None:return result
    # A registered child needs its own snapshot reader. Keep only F's original
    # research slot across its execution/wait; fence observations separately.
    result=_native_registered_evaluation(root)
    scan_advanced=result=="SCAN_ADVANCED"
    if result is not None and not scan_advanced:return result
    with snapshot_writes(root):
        action=_native_after_registered(root,delivery_wait,python,run)
    if scan_advanced and action=="WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED":
        return "PROGRESS"
    if research_only:
        return _fine_when_waiting(root, action)
    if os.environ.get('QF_NATIVE_TEST_RESIDENT') == '1':
        # Ordinary waits only prepare requests. A completed dedicated publication
        # can use the same single slot and the existing unsigned worker.
        return _fine_when_waiting(root, action, prepare_only=True)
    return action


def _observe_native_failure(root, error, *, research_only):
    with snapshot_writes(root):
        if research_only and isinstance(error, ValueError) and str(error) == S._job_store().CONTROL_BOUND:
            try:
                with S.lock(root / "state/.core-write.lock"):
                    state = S.state_locked(root)
                    previous = state["supply"].get(S._job_store().KEY, {}).get("archived_count", 0)
                    recovery = S.save_state(root, state, allow_unsigned_queued=True)
                if recovery["archived_jobs"] > previous:
                    return "PROGRESS"
            except (BlockingIOError, ValueError, OSError) as repair_error:
                error = repair_error
        action = "WAIT_NATIVE_REPAIR"
        S.observe(root, action=action, native_error=type(error).__name__, native_reason=str(error)[:256])
        return action


def native_resident(root, *, signer=None, opener=None, python=PY, stop=None, research_only=False):
    from producer import runtime_context_v1 as R
    from producer import native_daily_summary as daily
    root=Path(root);stop=stop or threading.Event()
    measurement_session=os.urandom(16).hex()
    invalid_transport = (signer is not None or opener is not None) if research_only else (signer is None or opener is None)
    if not R.native_mode() or invalid_transport:
        raise ValueError("native_explicit_TEST_node_entry_required")
    with S.lock(root/"state/.core-loop.lock",wait=False):
        with snapshot_writes(root):
            R.bootstrap_native(root)
        worker=None
        if not research_only:
            worker=SideWork(root,signer=signer,opener=opener,native=True);worker.start()
        next_observation=0.0
        def observe_research(action):
            nonlocal next_observation
            if not research_only or time.monotonic() < next_observation:return
            next_observation=time.monotonic()+30
            try:
                daily.write_operational_snapshot(root,session=measurement_session,action=action)
            except Exception:
                pass  # Optional local projection cannot interrupt an existing owner.
        try:
            observe_research("BEFORE_FIRST_ITERATION")
            while not stop.is_set():
                try:
                    result=native_iteration(root,python=python,research_only=research_only)
                except (BlockingIOError,ValueError,OSError) as exc:
                    result=_observe_native_failure(root,exc,research_only=research_only)
                fine_progress = type(result) is str and result.startswith('FINE_PROGRESS|WAIT_')
                visible_result = result.split('|',1)[1] if fine_progress else result
                observation = dict(action=visible_result, checked_at=S.now(),
                                   next_check_seconds=0 if result == 'PROGRESS' or fine_progress else 30)
                if result == 'PROGRESS':
                    observation.update(native_error=None, native_reason=None)
                if research_only:
                    observation['fine_preparation'] = 'PREPARED' if fine_progress else None
                with snapshot_writes(root):
                    S.observe(root, **observation)
                observe_research(visible_result)
                if result!="PROGRESS" and not fine_progress:
                    try:
                        queue_source=daily.queue_wait_source(root)
                        classification=daily.queue_wait_class(root,result)
                    except Exception:
                        queue_source=None;classification="UNKNOWN"
                    started_at=S.now();started_tick=time.monotonic_ns()
                    stop.wait(30)
                    elapsed_ms=(time.monotonic_ns()-started_tick)//1_000_000
                    ended_at=S.now()
                    try:
                        daily.record_queue_wait(root,session=measurement_session,action=result,
                            classification=classification,started_at=started_at,ended_at=ended_at,
                            elapsed_ms=elapsed_ms,queue_source=queue_source)
                    except Exception:
                        pass  # Optional measurement never stops the existing research owner.
        finally:
            if worker is not None:worker.close()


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
