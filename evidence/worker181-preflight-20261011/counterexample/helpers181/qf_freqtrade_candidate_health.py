"""Fixed installed-candidate health check; no installer or research admission.

Run only isolated import, version, pip check and freeze against the original
candidate already bound by the packaged observation contract. Raw child output
is hashed, not exported. This is not an OS sandbox or economic verification.
"""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import threading
import time

import qf_freqtrade_candidate_observation as observation
import qf_freqtrade_runtime_binding as binding
import qf_freqtrade_staged_upgrade as staged
from qf_process_scope import ProcessScope

CONTRACT = "freqtrade-2026.9-onsite-001-health-v1"
MAX_CHILD_OUTPUT_BYTES = 256 * 1024
MAX_HEALTH_SECONDS = 300


def bounded_process(argv, *, cwd, env, timeout, capture_full=True, require_tree_exit=True, before_launch=None):
    """Bound execution and cleanup separately; export observed Job/group exit.

    Cleanup is at most two seconds shared by scope confirmation and pipe joins.
    Optional diagnostic mode may return UNKNOWN; consumers must not call it
    success. Errors/cancellation retain safe metadata in exception.process_result.
    """
    if type(require_tree_exit) is not bool:
        raise ValueError("require_tree_exit_must_be_boolean")
    if before_launch is not None and not callable(before_launch):
        raise ValueError("before_launch_must_be_callable")
    streams = {"stdout": bytearray(), "stderr": bytearray()}
    overflow = threading.Event()
    pump_failed = threading.Event()
    # Exact sealed guard provenance selects the independent engine2 budget.
    # Ordinary callbacks/attributes never supply RAM or slot authority.
    from qf_deterministic_preengine import is_engine2_launch_guard
    scope = (ProcessScope(engine2_guard=before_launch)
             if is_engine2_launch_guard(before_launch) else ProcessScope())
    proc = None
    threads = []
    timed_out = False
    drain_forced = False
    failure = None
    threads_alive = False

    def pump(name, stream):
        try:
            while True:
                block = stream.read(8192)
                if not block:
                    break
                remaining = MAX_CHILD_OUTPUT_BYTES - len(streams[name])
                streams[name].extend(block[:remaining])
                if len(block) > remaining:
                    overflow.set()
                    break
        except (OSError, ValueError):
            pump_failed.set()

    try:
        launch_cwd = str(cwd)
        if before_launch is not None:
            before_launch()
        launch_options = {} if before_launch is None else {"before_launch": before_launch}
        proc = scope.launch(argv, cwd=launch_cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, **launch_options)
        for name in streams:
            thread = threading.Thread(target=pump, args=(name, getattr(proc, name)), daemon=True)
            thread.start()
            threads.append(thread)
        started = time.monotonic()
        while proc.poll() is None:
            if overflow.is_set() or pump_failed.is_set():
                break
            if time.monotonic() - started >= timeout:
                timed_out = True
                break
            time.sleep(.02)
    except BaseException as exc:
        failure = exc
    finally:
        cleanup_deadline = time.monotonic() + 2.0
        try:
            if proc is not None and proc.poll() is not None:
                for thread in threads:
                    thread.join(timeout=min(.05, max(0, cleanup_deadline - time.monotonic())))
                drain_forced = any(thread.is_alive() for thread in threads)
        except BaseException as exc:
            if failure is None:
                failure = exc
        try:
            scope.finish(timeout=max(0, cleanup_deadline - time.monotonic()))
        except BaseException as exc:
            if failure is None:
                failure = exc
            try:
                scope.close()
            except BaseException as exc:
                if failure is None:
                    failure = exc
        finally:
            # Every final cleanup failure must reach receipt assembly below.
            for thread in threads:
                try:
                    thread.join(timeout=max(0, cleanup_deadline - time.monotonic()))
                except BaseException as exc:
                    if failure is None:
                        failure = exc
            for thread in threads:
                try:
                    threads_alive = thread.is_alive() or threads_alive
                except BaseException as exc:
                    threads_alive = True
                    if failure is None:
                        failure = exc
            if proc is not None and not threads_alive:
                for stream in (proc.stdout, proc.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except BaseException as exc:
                            pump_failed.set()
                            if failure is None:
                                failure = exc
    receipt = scope.exit_receipt
    metadata = {
        "returncode": proc.returncode if proc is not None else (
            scope.proc.returncode if scope.proc is not None else None),
        "timeout": timed_out,
        "tree_exit_confirmed": bool(receipt and receipt.get("tree_exit_confirmed") is True),
        "tree_exit_receipt": receipt,
    }

    if is_engine2_launch_guard(before_launch):
        metadata["engine_limits"] = dict(scope.engine2_limits)
        metadata["engine_limit_readback"] = scope.engine2_limit_readback
        # Parent-owned lifecycle evidence only; registry snapshot remains an
        # independent read of real handles, never this child result dictionary.
        metadata["live_job_registration"] = (dict(scope._registry_record)
            if scope._registry_record is not None else None)

    def reject(code):
        error = observation.ObservationError(code)
        error.process_result = dict(metadata)
        raise error

    if failure is not None:
        failure.process_result = dict(metadata)
        raise failure
    if type(metadata["returncode"]) is not int or threads_alive:
        reject("health_process_exit_unconfirmed")
    if overflow.is_set():
        reject("child_output_bound")
    if drain_forced:
        reject("health_descendant_or_pipe_unconfirmed")
    if pump_failed.is_set():
        reject("child_output_capture_failed")
    if require_tree_exit and not metadata["tree_exit_confirmed"]:
        reject("health_process_tree_exit_unconfirmed")
    if not receipt or receipt.get("close_succeeded") is not True:
        reject("health_process_scope_close_failed")
    return dict(metadata,
                _stdout_full=streams["stdout"].decode("utf-8", errors="replace"),
                _stderr_full=streams["stderr"].decode("utf-8", errors="replace"))


def _need(condition, code):
    if not condition:
        raise observation.ObservationError(code)


def _child(run_process, argv, *, cwd, env, timeout, name, steps):
    record = {"step": name, "status": "STARTED"}
    steps.append(record)
    start = time.monotonic()
    result = run_process(argv, cwd=cwd, env=env, timeout=timeout, capture_full=True)
    record["elapsed_seconds"] = round(time.monotonic() - start, 6)
    record["returncode"] = result.get("returncode")
    record["timeout"] = bool(result.get("timeout")) or result.get("returncode") == 124
    outputs = {}
    for channel in ("stdout", "stderr"):
        value = result.get("_" + channel + "_full", result.get(channel, ""))
        _need(isinstance(value, str), "invalid_child_output")
        raw = value.encode("utf-8")
        _need(len(raw) <= MAX_CHILD_OUTPUT_BYTES, "child_output_bound")
        record[channel + "_bytes"] = len(raw)
        record[channel + "_sha256"] = hashlib.sha256(raw).hexdigest()
        outputs[channel] = value
    record["status"] = "FINISHED"
    _need(not record["timeout"] and result.get("returncode") == 0, "child_failed:" + name)
    return outputs["stdout"].strip()


def collect_candidate_health(params, *, worker, run_process, run_health_process=None):
    evidence = {"contract": CONTRACT, "status_ok": False, "phase": "VALIDATING",
                "installer_run": False, "engine_run": False, "production_switched": False,
                "research_admission": False, "candidate_state_written": False, "steps": []}
    started = time.monotonic()
    run_health_process = run_health_process or bounded_process
    try:
        _need(isinstance(params, dict) and set(params) <=
              {"candidate_health", "live_forbidden", "deploy_forbidden"} and
              params.get("candidate_health") == CONTRACT, "fixed_health_contract_required")
        _need(all(params[key] is True for key in ("live_forbidden", "deploy_forbidden")
                  if key in params), "boolean_true_envelope_guards_required")
        before = observation.collect_candidate_observation(
            {"candidate_observation": observation.CONTRACT}, worker=worker, run_process=run_process)
        _need(before.get("status_ok") is True, "candidate_custody_precheck_failed")
        reads = observation._Reads()
        policy, request, receipt, contract, candidate, files = observation._package_inputs(worker, reads)
        local = staged._local_path(str(candidate))
        state, ready_info = reads.document(local / "state.json", 1024 * 1024,
                                            expected=before["candidate"]["ready_sha256"])
        observation._no_lock(local)
        python = str(candidate / ".venv/Scripts/python.exe")
        env = staged._environment(local)
        for name in ("TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            directory = Path(env[name])
            staged._assert_plain(directory)
            _need(directory.is_dir(), "candidate_environment_directory_missing")
        def check_critical_files():
            for record in before["candidate"]["executables"].values():
                reads.file(staged._local_path(record["path"]), 32 * 1024 ** 2,
                           expected=record["sha256"])
            reads.file(local / ".venv/pyvenv.cfg", 65536,
                       expected=before["candidate"]["venv_config"]["sha256"])
            reads.file(local / "state.json", 1024 * 1024, expected=ready_info["sha256"])
            observation._no_lock(local)
        evidence.update(phase="CHECKING_INSTALLED_RUNTIME", request_identity=observation.IDENTITY,
                        original_install_receipt_sha256=observation.RECEIPT_SHA256,
                        ready_sha256=ready_info["sha256"], volume=before["volume"],
                        source_files_verified=before["candidate"]["verified_source_files"])
        def run(name, args):
            reads.started = time.monotonic()
            check_critical_files()
            remaining = MAX_HEALTH_SECONDS - (time.monotonic() - started)
            _need(remaining >= 1, "health_total_time_limit")
            output = _child(run_health_process, [python, "-I", "-B"] + args,
                            cwd=local, env=env, timeout=min(60, remaining), name=name,
                            steps=evidence["steps"])
            reads.started = time.monotonic()
            check_critical_files()
            return output
        loaded = json.loads(run("loaded_identity", ["-c", staged._LOAD_PROBE]))
        binding._loaded_identity(loaded, candidate)
        _need(loaded == state["loaded"], "current_loaded_identity_changed")
        run("pip_check", ["-m", "pip", "check"])
        version = run("cli_version", ["-m", "freqtrade", "--version"])
        _need(re.search(r"(?im)^Freqtrade Version:\s*freqtrade\s+" +
                        re.escape(staged.TAG) + r"\s*$", version), "cli_version_mismatch")
        frozen = run("pip_freeze", ["-m", "pip", "freeze", "--all"])
        _need(bool(frozen), "empty_dependency_freeze")
        # The original installer wrote its text-mode freeze on Windows. Accept
        # only the two newline encodings of this exact current freeze content.
        variants = {(frozen.replace("\r\n", "\n") + "\n").encode("utf-8"),
                    (frozen.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n").encode("utf-8")}
        _need(state["pip_freeze_sha256"] in {hashlib.sha256(raw).hexdigest() for raw in variants},
              "current_dependency_freeze_changed")
        reads.started = time.monotonic()
        observation._candidate_observation(policy, request, receipt, contract, candidate, files, reads)
        reads.file(local / "state.json", 1024 * 1024, expected=ready_info["sha256"])
        observation._no_lock(local)
        _need(time.monotonic() - started <= MAX_HEALTH_SECONDS, "health_total_time_limit")
        evidence.update(status_ok=True, phase="INSTALLED_HEALTH_VERIFIED_NOT_RESEARCH_ACCEPTED",
                        loaded=loaded, pip_check_ok=True, cli_version=staged.TAG,
                        pip_freeze_sha256=state["pip_freeze_sha256"],
                        temp_path=env["TEMP"], home_path=env["HOME"],
                        elapsed_seconds=round(time.monotonic() - started, 6),
                        full_backtest=False, daily_capacity="NOT_MEASURED")
    except observation.ObservationError as exc:
        evidence["failure_reason"] = str(exc)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, RuntimeError):
        evidence["failure_reason"] = "HEALTH_READ_OR_VALIDATION_FAILED"
    return evidence
