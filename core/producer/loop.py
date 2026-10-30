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
    def __init__(self, root):
        self.root, self.stop, self.thread = Path(root), threading.Event(), None

    def tick(self):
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
    S.update_job(root, key, status="STARTING", starting_at=S.now())
    env = dict(os.environ, QF_THIN_ROOT=str(root), QF_THIN_PYTHON=python)
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1":
        from producer.runtime_context_v1 import validate_job
        validate_job(root, job)
        env["QF_JOB_ATTEMPT"] = job["attempt_id"]
    from throughput import child_environment
    env.update(child_environment(root))
    logdir = root/"items"/job["item"]
    logdir.mkdir(parents=True, exist_ok=True)
    with (logdir/"runner.stdout.txt").open("ab") as out, (logdir/"runner.stderr.txt").open("ab") as err:
        proc = subprocess.Popen([python, "-u", str(root/"runner/research_item.py"), "--item", job["item"],
            "--param", job["param_id"], "--stage", job["stage"], "--timerange", job["timerange"], "--skip-extra"],
            cwd=root, env=env, stdout=out, stderr=err, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try: born = psutil.Process(proc.pid).create_time()
        except psutil.NoSuchProcess: born = None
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
    finish_research(root, job, code)
    return code


def finish_research(root, job, code):
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1":
        from producer.runtime_context_v1 import jobs
        current = next(j for j in jobs(root) if j["candidate_hash"] == job["candidate_hash"])
    else:
        current = next(j for j in S.jobs(root) if j["candidate_hash"] == job["candidate_hash"])
    unresolved = bool(current.get("historical_version") and current.get("history_stage_reservation"))
    status = "RECONCILE_REQUIRED" if unresolved else "RESULT_READY" if code == 0 else "FAILED"
    return S.update_job(root, job["candidate_hash"], status=status, research_exit=code, ended_at=S.now())


def recover(root, job):
    """Reattach observation to the original child; never use a stale PID or rerun an uncertain exit."""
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


def iteration(root, *, run=run_research, guard=guardrails, package_fn=None, local=None):
    root = Path(root)
    if local is not None:
        package_fn = local.local_result
        if guard is guardrails:
            guard = local.guard
    elif package_fn is None:
        from pack_new import package as package_fn
    current = S.jobs(root) if local is None else local.jobs(root)
    # Recovery precedes generation, resource gates, and upload work.
    for job in current:
        if job.get("history_stage_reservation") and job["status"] == "FAILED":
            S.update_job(root, job["candidate_hash"], status="RECONCILE_REQUIRED",
                         reason="historical_reservation_preserved_no_recompute")
            return "WAIT_RECONCILIATION"
        if job["status"] in ("STARTING", "RESEARCHING", "RECONCILE_REQUIRED"):
            try:
                updated = recover(root, job) if local is None else local.recover(root, job)
            except (ValueError, OSError, KeyError, BlockingIOError) as exc:
                S.observe(root, action="WAIT_RECONCILIATION", recovery_error=str(exc), checked_at=S.now())
                return "WAIT_RECOVERY"
            if updated["status"] in ("STARTING", "RESEARCHING", "RECONCILE_REQUIRED"):
                return "WAIT_RECOVERY"
    for job in S.jobs(root) if local is None else local.jobs(root):
        if job["status"] == "RESULT_READY" or (job["status"] == "PACK_ERROR" and job.get("next_pack_attempt_epoch", 0) <= time.time()):
            try:
                if local is not None:
                    local.local_result(root, job)
                    return "PROGRESS"
                receipt = package_fn(root, job["item"], job["param_id"])
                identity = ({"delivery_kind": "RESEARCH_RESULT", "result_sha256": receipt["result_sha256"]}
                            if receipt.get("delivery_kind") == "RESEARCH_RESULT"
                            else {"manifest_sha256": receipt["manifest_sha256"]})
                S.update_job(root, job["candidate_hash"], status="PACKAGED", packaged_at=S.now(), **identity)
            except Exception as exc:
                if local is not None:
                    S.update_job(root, job["candidate_hash"], status="RECONCILE_REQUIRED",
                                 reason="local_original_result_unverified_no_recompute", observed_at=S.now())
                    return "WAIT_RECOVERY"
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
    if local is not None:
        # Same original iteration and run callback, with a strictly local
        # supply/output boundary. None of the Cost/Hub/download/OOS branches
        # below is reachable in this explicit mode.
        if not local.admit(root):
            return "WAIT_LOCAL_CAPACITY"
        pending = local.replenish(root)
        job = ready_job(root, pending)
        if job is None:
            S.observe(root, action="WAIT_NEXT_FROZEN_INPUT_OR_DEV_CONTRACT", checked_at=S.now(),
                      history="UNKNOWN", first_discovery_countable=False)
            return "WAIT_FROZEN_RANGE"
        local.before_run(root, job)
        S.observe(root, action="RUN_LOCAL_UNSIGNED", active_item=job["item"], checked_at=S.now())
        code = run(root, job)
        if code != 0:
            S.observe(root, action="RESEARCH_FAILED", failed_item=job["item"], research_exit=code)
        return "PROGRESS"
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--once", action="store_true", help="drain existing and autonomously replenished work until a real wait")
    ap.add_argument("--resident", action="store_true")
    # Legacy argument kept only for exact frozen-range compatibility.
    ap.add_argument("--range", default="20250601-20260228")
    args = ap.parse_args()
    root = Path(args.root)
    if args.range != S.load(root/"freeze/rules.json")["ranges"]["in_sample"]:
        raise ValueError("range_not_frozen")
    local = None
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY", "0") != "0":
        sys.path.insert(0,str(root))
        try:
            from producer import runtime_context_v1 as local
            local.require_mode(root)
        except (ImportError,ValueError):
            print("local_adapter_mode_or_fixed_manifest_rejected")
            raise
    try:
        with ExitStack() as loop_lock:
            try:
                loop_lock.enter_context(S.lock(root/"state/.core-loop.lock", wait=False))
            except BlockingIOError:
                print("existing_loop_already_running")
                return 0
            worker = SideWork(root) if local is None else None
            if worker is not None:
                worker.start()
            try:
                while True:
                    result = iteration(root) if local is None else iteration(root, local=local, run=local.run)
                    if result == "PROGRESS":
                        continue
                    if not args.resident:
                        return 0
                    # Control/feedback/upload thread remains active while this waits.
                    time.sleep(30)
            finally:
                if worker is not None:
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
