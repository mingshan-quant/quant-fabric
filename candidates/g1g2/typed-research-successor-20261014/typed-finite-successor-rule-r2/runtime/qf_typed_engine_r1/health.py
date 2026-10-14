"""Versioned private health runner: original bounded pipes/cleanup + typed Job.

Public health is untouched. Caller must provide the adopted source-owned lease/
resource phase checker. No absent/UNKNOWN phase is treated as permission.
"""
import subprocess
import threading
import time
from . import binding
MAX_CHILD_OUTPUT_BYTES = 256 * 1024
class TypedProcessError(ValueError):
    pass

def bounded_process(argv, *, cwd, env, timeout, capture_full=True, require_tree_exit=True, before_launch=None, running_check=None):
    """Bound execution and cleanup separately; export observed Job/group exit.

    Cleanup is at most two seconds shared by scope confirmation and pipe joins.
    Optional diagnostic mode may return UNKNOWN; consumers must not call it
    success. Errors/cancellation retain safe metadata in exception.process_result.
    """
    module = binding.engine(before_launch)
    module.engine2_budget(before_launch)
    if not callable(running_check):
        raise ValueError("typed_running_check_required")
    before_launch()
    running_check()
    if type(require_tree_exit) is not bool:
        raise ValueError("require_tree_exit_must_be_boolean")
    streams = {"stdout": bytearray(), "stderr": bytearray()}
    overflow = threading.Event()
    pump_failed = threading.Event()
    scope = binding.jobs(before_launch).ProcessScope(engine2_guard=before_launch)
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
        proc = scope.launch(argv, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, before_launch=before_launch)
        for name in streams:
            thread = threading.Thread(target=pump, args=(name, getattr(proc, name)), daemon=True)
            thread.start()
            threads.append(thread)
        started = time.monotonic()
        while proc.poll() is None:
            running_check()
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

    def reject(code):
        error = TypedProcessError(code)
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
    running_check()
    return dict(metadata,
                _stdout_full=streams["stdout"].decode("utf-8", errors="replace"),
                _stderr_full=streams["stderr"].decode("utf-8", errors="replace"))
