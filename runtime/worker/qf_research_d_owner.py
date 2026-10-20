"""Concrete local receiver for original node-config/source-pinned budget facts.

No grant, fabricated claim, new allocator lock, network, or baseline generator.
The original Worker instance lock excludes THIS Worker's writers only. An
external all-writer witness remains required for a coherent complete sample.
"""
import ast
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import os
from pathlib import Path, PureWindowsPath

from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import decode, plain
from qf_research_d_io import (ResearchDIO, WindowsFilesystem, d_path, input_identity,
                              sha256_identity, utc, within)

MAX_FACT_BYTES = 512 * 1024


def read_plain(path, limit=MAX_FACT_BYTES):
    path = Path(path)
    plain(path)
    before = path.stat()
    c.require(path.is_file() and before.st_size <= limit, "source_record_bound")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        c.require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                  "source_record_open_changed")
        raw = stream.read(limit + 1)
    after = path.stat()
    plain(path)
    c.require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
              == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
              and len(raw) == before.st_size, "source_record_read_changed")
    return raw


def read_reference(reference, fs=None, roots=None):
    c.require(type(reference) is dict and sha256_identity(reference.get("sha256")),
              "sourced_reference_required")
    if roots is not None:
        path = fs.path(within(reference["path"], roots))
    else:
        path = Path(reference["path"])
        c.require(path.is_absolute(), "absolute_binding_reference_required")
    raw = read_plain(path)
    c.require(hashlib.sha256(raw).hexdigest() == reference["sha256"], "source_reference_hash_changed")
    return decode(raw)


class LocalStorageOwner:
    """Instantiable receiver; missing original facts mean UNKNOWN, never zero."""
    def __init__(self, worker, binding, fs):
        self.worker, self.binding, self.fs = worker, deepcopy(binding), fs
        self.scope = deepcopy(binding["scope"])
        self.policy_sha256 = binding["policy_sha256"]
        self.scope_hash = c.scope_identity(self.scope)
        # Mutable index is an operator-controlled original consumer receipt
        # inbox. Every payload it references is immutable and SHA-bound.
        self.index_path = fs.path(within(binding["original_facts_index_path"],
                                       self.scope["persistent_roots"]))

    def _index(self):
        index = decode(read_plain(self.index_path))
        c.require(index.get("schema") == "original_storage_fact_index_v1"
                  and index.get("scope_sha256") == self.scope_hash
                  and index.get("policy_sha256") == self.policy_sha256
                  and index.get("source")
                  and type(index.get("task_records")) is dict
                  and len(index["task_records"]) <= 256, "original_fact_index_identity_required")
        return index

    def _record(self, task=None):
        index = self._index()
        ref = (index.get("observation_reference") if task is None
               else index["task_records"].get(task["task_id"]))
        c.require(ref is not None, "original_budget_fact_record_missing")
        record = read_reference(ref, self.fs, self.scope["persistent_roots"])
        c.require(record.get("schema") == "original_storage_budget_facts_v1"
                  and record.get("scope_sha256") == self.scope_hash
                  and record.get("policy_sha256") == self.policy_sha256
                  and record.get("source"), "original_budget_fact_identity_required")
        c.require(0 <= (c.instant(utc()) - c.instant(record["observed_at"])).total_seconds() <= 300
                  and c.instant(utc()) < c.instant(record["expires_at"]),
                  "original_budget_facts_stale_or_future")
        if task is not None:
            c.require(record.get("task_id") == task["task_id"]
                      and record.get("input_sha256") == input_identity(task),
                      "original_budget_task_identity_changed")
        return record

    def _instance_owned(self):
        handle = getattr(self.worker, "_instance_lock_handle", None)
        c.require(handle is not None and not handle.closed, "original_worker_instance_lock_required")

    @contextmanager
    def guard(self, task):
        self._instance_owned()
        state = decode(read_plain(self.worker._active_task_state_path))
        original = state.get("task") or {}
        context = self.worker._claim_context_for_task(task["task_id"])
        c.require(original.get("task_id") == task["task_id"]
                  and original.get("claim_id") == context.get("claim_id") == task.get("claim_id")
                  and original.get("worker_generation") == context.get("worker_generation")
                      == task.get("worker_generation")
                  and original.get("lease_token") == context.get("lease_token")
                  and bool(original.get("lease_token"))
                  and state.get("phase") in {"CLAIMED", "RUNNING", "RUNNING_CHECKPOINT",
                                            "COMMITTING", "RESULT_QUEUED"},
                  "original_active_claim_record_required")
        if "params" in task:
            c.require(input_identity(original) == input_identity(task),
                      "original_claimed_task_body_changed")
        expiry = original.get("lease_expires_at")
        c.require(expiry and c.instant(expiry) > c.instant(utc()), "original_lease_expired_or_unknown")
        yield {"scope_sha256": self.scope_hash, "task_id": task["task_id"],
               "claim_id": original["claim_id"], "generation": original["worker_generation"],
               "lease_expires_at": expiry, "source": "original_Worker_active_task_state_and_instance_lock"}
        # A heartbeat fence may revoke custody while the task is executing.
        c.require(self.worker._claim_context_for_task(task["task_id"]) == context,
                  "original_claim_changed_during_storage_boundary")

    @contextmanager
    def observation_guard(self):
        self._instance_owned()
        c.require(not self.worker.config.get("current_task"), "consumer_observation_worker_busy")
        if self.worker._active_task_state_path.exists():
            state = decode(read_plain(self.worker._active_task_state_path))
            c.require(state.get("phase") in {"ACKED", "ABANDONED_BY_FENCE"},
                      "original_active_state_blocks_idle_observation")
        yield {"schema": "original_worker_storage_observation_owner_v1",
               "scope_sha256": self.scope_hash, "node_id": self.worker.node_id,
               "generation": self.worker._runtime_instance_id, "pid": os.getpid(),
               "source": "original_Worker_instance_lock_idle_loop"}

    def request(self, task):
        return deepcopy(self._record(task)["request"])

    def bounds_cover(self, task, request, binding):
        record = self._record(task)
        cover = record.get("bounds_coverage") or {}
        # This is sourced original budget input, NOT a machine grant or builder ACK.
        return (cover.get("source") and cover.get("request_sha256") == c.digest(request)
                and cover.get("scope_sha256") == self.scope_hash
                and cover.get("all_task_paths_and_control_overhead") is True
                and cover.get("retained_failure_and_unknown_files") is True
                and cover.get("runtime_dynamic_writers") == "QUALIFIED_WITHIN_BOUND")

    def facts(self, task, sample, state):
        record = self._record(task)
        return {"at": utc(), "adopted_at": self.binding["adopted_at"],
                "current_fence": record.get("all_writer_fence"),
                "external_pending": record.get("external_pending"),
                "external_index": record.get("external_index"),
                "recovery": record.get("recovery")}

    def observation_facts(self):
        try:
            record = self._record()
        except (ValueError, OSError, KeyError):
            return {"at": utc(), "current_fence": None,
                    "source_status": "ORIGINAL_ALL_WRITER_FACTS_UNKNOWN"}
        return {"at": utc(), "current_fence": record.get("all_writer_fence"),
                "source_status": "ORIGINAL_REFERENCE_READ"}

    def verify_runtime(self, runtime):
        if runtime.get("version") == "2026.9":
            import qf_d_ft9_first_native_profile_r1 as ft9
            return ft9.verify_runtime(runtime, self.fs, read_plain,
                "82a006a27308153cfd0372387c0b1e18181784db3b3140a13d0c6a3ff6c4cc00")
        pins = runtime.get("pins")
        if not isinstance(pins, list) or not 2 <= len(pins) <= 16:
            return False
        expected = c.digest({"version": runtime["version"], "layout": runtime["layout"], "pins": pins})
        if runtime["identity_sha256"] != expected:
            return False
        verified = set()
        for pin in pins:
            p = PureWindowsPath(pin["path"])
            if not p.is_absolute() or p.drive.upper() != "C:" or ".." in p.parts:
                return False
            raw = read_plain(self.fs.path(p), 32 * 1024 * 1024)
            if not sha256_identity(pin.get("sha256")) or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
                return False
            verified.add(p)
        layout = runtime["layout"]
        python = PureWindowsPath(layout["python_exe"])
        init = PureWindowsPath(layout["repo_dir"]) / "freqtrade" / "__init__.py"
        if python not in verified or init not in verified:
            return False
        tree = ast.parse(read_plain(self.fs.path(init), 65536).decode("utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__"
                                                  for t in node.targets):
                return ast.literal_eval(node.value) == "2026.8"
        return False


def install_from_node_config(worker, *, _filesystem=None):
    """Called by actual run() after original instance lock/state restoration."""
    ref = worker.config.get("research_d_io_binding_ref")
    if ref is None:
        if worker.config.get("research_d_io_required"):
            worker.logger.warning("Research D binding missing; covered research fails closed")
        return None
    worker.config["research_d_io_required"] = True
    try:
        binding = read_reference(ref)
        fs = _filesystem if _filesystem is not None else WindowsFilesystem()
        owner = LocalStorageOwner(worker, binding, fs)
        io = ResearchDIO(worker, binding, c.digest(binding), owner, _filesystem=fs)
        worker._research_d_io = io
        return io
    except Exception:
        worker.logger.warning("Research D binding invalid; covered research fails closed")
        return None
