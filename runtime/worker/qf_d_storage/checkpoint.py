"""Small existing-consumer checkpoint, not a ledger, allocator or execution grant.

The mandatory guard is the original claim/lease allocation critical section.
This candidate never acquires a competing owner lock or invents a lease. Local
paths must be operator-controlled; this is not a hostile-administrator sandbox.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import uuid

from .consumer import digest, encoded, require, scope_identity

MAX_RECORD = 512 * 1024
MAX_TASKS = 256


def plain(path):
    for part in [*reversed(path.parents), path]:
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "checkpoint_reparse_rejected")
        require(not stat.S_ISREG(info.st_mode) or info.st_nlink == 1, "checkpoint_hardlink_rejected")


def decode(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, "duplicate_checkpoint_key")
            out[key] = value
        return out
    return json.loads(raw, object_pairs_hook=unique)


class Checkpoint:
    def __init__(self, directory, scope, owner_guard, fault=lambda phase: None):
        self.path = Path(directory).absolute()
        self.scope = scope
        self.scope_hash = scope_identity(scope)
        require(callable(owner_guard), "original_owner_guard_required")
        self.guard, self.fault = owner_guard, fault
        plain(self.path)
        self.path.mkdir(parents=True, exist_ok=True)
        plain(self.path)

    def read(self, name):
        require(Path(name).name == name, "checkpoint_leaf_required")
        path = self.path / name
        plain(path)
        before = path.stat()
        require(stat.S_ISREG(before.st_mode) and before.st_size <= MAX_RECORD, "checkpoint_record_bound")
        with path.open("rb") as stream:
            current = os.fstat(stream.fileno())
            require((before.st_dev, before.st_ino) == (current.st_dev, current.st_ino), "checkpoint_read_changed")
            raw = stream.read(MAX_RECORD + 1)
        plain(path)
        after = path.stat()
        require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "checkpoint_read_changed")
        require(len(raw) == before.st_size, "checkpoint_read_size")
        return raw

    def sync_directory(self):
        if os.name != "nt":
            fd = os.open(self.path, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def immutable(self, kind, value):
        raw = encoded(value)
        require(len(raw) <= MAX_RECORD, "checkpoint_record_bound")
        name = kind + "-" + digest(value) + ".json"
        target = self.path / name
        plain(target)
        try:
            with target.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            self.sync_directory()
        except FileExistsError:
            require(self.read(name) == raw, "immutable_original_conflict")
        return {"path": name, "sha256": digest(value)}

    def load(self):
        head = self.path / "checkpoint.json"
        plain(head)
        if not head.exists():
            return {"schema": "original_consumer_storage_checkpoint_v1", "scope_sha256": self.scope_hash,
                    "sequence": 0, "latest_sample": None, "active_boundary": None, "reservations": {}}, None
        reference = decode(self.read("checkpoint.json"))
        raw = self.read(reference["path"])
        state = decode(raw)
        require(digest(state) == reference["sha256"] and encoded(state) == raw, "checkpoint_hash_mismatch")
        require(state["scope_sha256"] == self.scope_hash, "checkpoint_project_changed")
        return state, digest(reference)

    @contextmanager
    def owned(self):
        # Authentication, live lease expiry and exclusion of all affected writers
        # remain the original consumer's responsibility, not a boolean capability.
        with self.guard() as boundary:
            require(boundary["scope_sha256"] == self.scope_hash and boundary.get("source")
                    and all(boundary.get(k) for k in ("task_id", "claim_id", "generation")),
                    "original_boundary_binding_required")
            plain(self.path / "pending.json")
            require(not (self.path / "pending.json").exists(), "unreconciled_checkpoint_intent")
            yield boundary

    def commit(self, state, old_head, boundary, operation):
        require(self.load()[1] == old_head, "checkpoint_cas_conflict")
        state["sequence"] += 1
        state["previous_head_sha256"] = old_head
        state["last_boundary"] = boundary
        state["last_operation"] = operation
        reference = {"path": "state-" + digest(state) + ".json", "sha256": digest(state)}
        intent = {"schema": "storage_checkpoint_intent_v1", "before_head": old_head,
                  "after": reference, "operation": operation, "boundary": boundary,
                  "proposed_state": state}
        self.immutable("intent", intent)
        pending = self.path / "pending.json"
        plain(pending)
        with pending.open("xb") as stream:
            stream.write(encoded(intent))
            stream.flush()
            os.fsync(stream.fileno())
        self.sync_directory()
        self.fault("intent_durable")
        self.immutable("state", state)
        self.fault("state_durable")
        require(self.load()[1] == old_head, "checkpoint_cas_conflict")
        temp = self.path / (".head-" + uuid.uuid4().hex + ".tmp")
        with temp.open("xb") as stream:
            stream.write(encoded(reference))
            stream.flush()
            os.fsync(stream.fileno())
        self.fault("head_prepared")
        plain(self.path / "checkpoint.json")
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
            move.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
            require(move(str(temp), str(self.path / "checkpoint.json"), 9) != 0,
                    "checkpoint_move_unknown")  # REPLACE_EXISTING | WRITE_THROUGH
        else:
            os.replace(temp, self.path / "checkpoint.json")
            self.sync_directory()
        self.fault("head_durable")
        require(self.load()[1] == digest(reference), "checkpoint_readback_failed")
        require(self.read("pending.json") == encoded(intent), "pending_changed")
        pending.unlink()
        self.sync_directory()
        return reference

    def save_sample(self, original):
        require(original["scope_sha256"] == self.scope_hash, "sample_scope_changed")
        with self.owned() as boundary:
            state, head = self.load()
            ref = self.immutable("sample", original)
            if state["latest_sample"] == ref:
                return ref
            state["latest_sample"] = ref
            self.commit(state, head, boundary, "sample")
            return ref

    def reserve(self, request, decide):
        """Evaluation runs INSIDE the original guard with the actual checkpoint.

        decide must merge this pending set with the original owner/canonical
        complete index and other D peak reservations; it is not an empty index.
        """
        task, fingerprint = request["task_id"], request["input_sha256"]
        require(re.fullmatch("[0-9a-f]{64}", fingerprint) is not None, "input_fingerprint_required")
        with self.owned() as boundary:
            require(boundary["task_id"] == task, "task_boundary_conflict")
            state, head = self.load()
            prior = state["reservations"].get(task)
            if prior is not None:
                require(prior["request"] == request, "task_input_or_bounds_conflict")
                return {"replay": True, "reservation": prior, "new_execution_permission": False}
            require(not any(x["request"]["input_sha256"] == fingerprint
                    for x in state["reservations"].values()), "duplicate_computation_intent")
            require(len(state["reservations"]) < MAX_TASKS, "checkpoint_task_bound")
            decision = decide(json.loads(encoded(state)))
            require(decision.get("admission_allowed") is True and decision.get("task_id") == task
                    and decision.get("input_sha256") == fingerprint, "task_storage_not_qualified")
            require(state["latest_sample"] is not None and state["latest_sample"]["sha256"] ==
                    decision.get("original_sample_sha256"), "decision_sample_changed")
            state["reservations"][task] = {"request": request, "status": "RESERVED",
                "claim_id": boundary["claim_id"], "generation": boundary["generation"],
                "decision": self.immutable("decision", decision), "terminal": None}
            ref = self.commit(state, head, boundary, "reserve:" + task)
            return {"replay": False, "checkpoint": ref, "new_execution_permission": False}

    def save_boundary(self, original, witness):
        from .consumer import boundary_witness
        require(witness == boundary_witness(original, self.scope, witness["fence"],
                                            witness["boundary_at"]), "boundary_identity_changed")
        with self.owned() as owner:
            state, head = self.load()
            value = {"sample": self.immutable("sample", original),
                     "witness": self.immutable("boundary", witness),
                     "boundary_at": witness["boundary_at"]}
            prior = state["active_boundary"]
            if prior is not None and prior["boundary_at"] == value["boundary_at"]:
                require(prior == value, "same_boundary_original_conflict")
                return value
            if prior is not None:
                from .consumer import instant
                require(instant(value["boundary_at"]) > instant(prior["boundary_at"]), "boundary_rollback")
            state["active_boundary"] = value
            self.commit(state, head, owner, "boundary")
            return value

    def mark_started(self, task):
        with self.owned() as boundary:
            state, head = self.load()
            record = state["reservations"][task]
            require(boundary["task_id"] == task and record["status"] == "RESERVED"
                    and record["claim_id"] == boundary["claim_id"]
                    and record["generation"] == boundary["generation"], "original_start_boundary_required")
            record["status"] = "STARTED"
            self.commit(state, head, boundary, "start:" + task)

    def recovery(self):
        """Read only. Started or uncommitted intent stays occupied and unknown."""
        state, head = self.load()
        plain(self.path / "pending.json")
        pending = decode(self.read("pending.json")) if (self.path / "pending.json").exists() else None
        status = "RECONCILIATION_REQUIRED" if pending else "READBACK_ONLY"
        reservations = json.loads(encoded(state["reservations"]))
        if pending:
            require(pending["proposed_state"]["scope_sha256"] == self.scope_hash, "pending_scope_changed")
            for task, value in pending["proposed_state"]["reservations"].items():
                reservations.setdefault(task, value)
        for value in reservations.values():
            if value["status"] == "STARTED" or pending:
                value["recovery_class"] = "UNKNOWN_OCCUPIED_NO_RETRY_OR_REFUND"
        return {"status": status, "head_sha256": head, "pending": pending,
                "reservations": reservations, "auto_replay": False,
                "global_stop_authorized": False, "new_execution_permission": False}

    def reconcile_committed_marker(self):
        """Explicit metadata-only reconciliation of a PROVEN committed head.

        Never replay an uncommitted intent or change its reservation. Native
        result/UNKNOWN reconciliation still belongs to the original finalizer.
        """
        with self.guard() as boundary:
            require(boundary.get("scope_sha256") == self.scope_hash and boundary.get("source"),
                    "original_boundary_binding_required")
            intent = decode(self.read("pending.json"))
            state, head = self.load()
            require(head == digest(intent["after"]) and state == intent["proposed_state"],
                    "uncommitted_intent_requires_original_reconciliation")
            require(self.read(intent["after"]["path"]) == encoded(state), "committed_original_missing")
            (self.path / "pending.json").unlink()
            self.sync_directory()
            return {"marker_reconciled": True, "reservation_unchanged": True,
                    "new_execution_permission": False}

    def accept_terminal(self, task, receipt, observed_original):
        """The ORIGINAL finalizer supplies authenticated ACK; this does not fetch it."""
        require(receipt.get("original_hub_ack_verified") is True and receipt.get("source")
                and receipt.get("result_sha256") and receipt.get("finished_at"), "original_terminal_ack_required")
        require(receipt.get("result_status") == "success", "non_success_reservation_retained")
        from .consumer import instant
        require(observed_original.get("status") == "COMPLETE" and
                instant(observed_original["started_at"]) >= instant(receipt["finished_at"]),
                "post_terminal_allocation_sample_required")
        with self.owned() as boundary:
            state, head = self.load()
            record = state["reservations"][task]
            require(receipt.get("task_id") == task and boundary["task_id"] == task
                    and receipt.get("claim_id") == record["claim_id"]
                    and boundary["claim_id"] == record["claim_id"]
                    and boundary["generation"] == record["generation"]
                    and receipt.get("worker_generation") == record["generation"]
                    and receipt.get("input_sha256") == record["request"]["input_sha256"],
                    "original_terminal_identity_mismatch")
            require(observed_original["scope_sha256"] == self.scope_hash, "terminal_sample_scope_changed")
            if record["status"] == "TERMINAL":
                require(record["terminal"]["sha256"] == digest(receipt)
                        and self.read(record["terminal"]["path"]) == encoded(receipt), "terminal_conflict")
                return
            require(record["status"] == "STARTED", "terminal_without_original_start")
            terminal = self.immutable("terminal", receipt)
            sample = self.immutable("sample", observed_original)
            record.update(status="TERMINAL", terminal=terminal, post_terminal_sample=sample)
            state["latest_sample"] = sample
            self.commit(state, head, boundary, "terminal:" + task)

    def save_success_ack(self, task, receipt):
        """Persist the original verified ACK without releasing the reservation."""
        require(receipt.get("original_hub_ack_verified") is True
                and receipt.get("result_status") == "success", "original_success_ack_required")
        with self.owned() as boundary:
            state, head = self.load()
            record = state["reservations"][task]
            require(receipt.get("task_id") == task and boundary["task_id"] == task
                    and boundary["claim_id"] == record["claim_id"]
                    and boundary["generation"] == record["generation"]
                    and receipt.get("claim_id") == record["claim_id"]
                    and receipt.get("worker_generation") == record["generation"]
                    and receipt.get("input_sha256") == record["request"]["input_sha256"],
                    "original_success_ack_identity_changed")
            if record.get("ack") is not None:
                prior = decode(self.read(record["ack"]["path"]))
                require(digest(prior) == record["ack"]["sha256"]
                        and prior["result_sha256"] == receipt["result_sha256"]
                        and prior["reply_sha256"] == receipt["reply_sha256"], "success_ack_conflict")
                return prior
            require(record["status"] == "STARTED", "ack_without_original_start")
            record["ack"] = self.immutable("ack", receipt)
            self.commit(state, head, boundary, "success_ack:" + task)
            return receipt

    def record_native_observation(self, original, window_start, witness, observer_guard):
        """Idle-loop observation custody is not a fabricated claim/lease."""
        from .consumer import boundary_witness, instant
        require(original["scope_sha256"] == self.scope_hash, "sample_scope_changed")
        if witness is not None:
            require(witness == boundary_witness(original, self.scope, witness["fence"], window_start),
                    "boundary_identity_changed")
        with observer_guard() as boundary:
            require(boundary.get("schema") == "original_worker_storage_observation_owner_v1"
                    and boundary.get("scope_sha256") == self.scope_hash
                    and boundary.get("node_id") and boundary.get("generation") and boundary.get("pid")
                    and boundary.get("source") and "claim_id" not in boundary,
                    "original_native_observation_owner_required")
            plain(self.path / "pending.json")
            require(not (self.path / "pending.json").exists(), "unreconciled_checkpoint_intent")
            state, head = self.load()
            sample = self.immutable("sample", original)
            state["latest_sample"] = sample
            state["last_native_observation"] = {
                "window_start": window_start, "sample": sample,
                "qualification": "BOUNDARY_PROVEN" if witness is not None else "FIRST_WINDOW_UNPROVEN"}
            if witness is not None:
                prior = state["active_boundary"]
                require(prior is None or instant(window_start) >= instant(prior["boundary_at"]),
                        "boundary_rollback")
                value = {"sample": sample, "witness": self.immutable("boundary", witness),
                         "boundary_at": window_start}
                if prior is not None and prior["boundary_at"] == window_start:
                    require(prior == value, "same_boundary_original_conflict")
                state["active_boundary"] = value
            self.commit(state, head, boundary, "native_boundary_observation")
            return state["last_native_observation"]
