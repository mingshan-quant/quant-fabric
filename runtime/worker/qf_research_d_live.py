"""R2 on-demand local producer. No external facts-inbox fiction or network."""
from contextlib import contextmanager
from copy import deepcopy
import os
import threading
import time

from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import decode
from qf_research_d_io import ResearchDIO, WindowsFilesystem, input_identity, utc
from qf_research_d_owner import LocalStorageOwner, read_plain, read_reference
from qf_d_process_observation import bounded_process_observation
from qf_d_terminal_metadata import MetadataCheckpoint


class OnDemandStorageOwner(LocalStorageOwner):
    def __init__(self, worker, binding, fs):
        # No original_facts_index_path is required or asserted to exist.
        self.worker, self.binding, self.fs = worker, deepcopy(binding), fs
        self.scope = deepcopy(binding["scope"])
        self.policy_sha256 = binding["policy_sha256"]
        self.scope_hash = c.scope_identity(self.scope)
        self.sample = None
        self.renewed_lease = None
        self.last_local_facts = None

    @contextmanager
    def metadata_guard(self, task_id):
        """Original protected ACK/booking custody, NOT a live execution lease."""
        self._instance_owned()
        state, _ = self.io.checkpoint.load()
        record = state["reservations"][task_id]
        c.require(record["status"] in ("STARTED", "TERMINAL"),
                  "original_started_reservation_required")
        yield {"schema": "original_ACK_metadata_finalizer_owner_r2",
            "scope_sha256": self.scope_hash, "task_id": task_id,
            "claim_id": record["claim_id"], "generation": record["generation"],
            "consumer_node_id": self.worker.node_id,
            "consumer_generation": self.worker._runtime_instance_id,
            "source": "original_protected_checkpoint_ACK_and_current_Worker_instance_owner",
            "metadata_only": True, "new_execution_permission": False,
            "live_lease_issued": False}

    def note_sample(self, sample):
        c.require(sample["scope_sha256"] == self.scope_hash, "local_sample_scope_changed")
        self.sample = deepcopy(sample)

    def note_original_lease_renewal(self, reply, sent):
        renewal = reply.get("lease_renewal") or {}
        if renewal.get("renewed") is not True:
            return False
        context = self.worker._claim_context_for_task(str(sent.get("current_task") or ""))
        expiry = renewal.get("lease_expires_at")
        c.require(reply.get("status") == "ack"
                  and not reply.get("stale_current_task_recovered")
                  and not reply.get("current_task_terminal_released")
                  and reply.get("node_id") == sent.get("node_id") == self.worker.node_id
                  and renewal.get("task_id") == sent.get("current_task") == context.get("task_id")
                  and sent.get("current_claim_id") == context.get("claim_id")
                  and sent.get("worker_generation") == context.get("worker_generation")
                  and sent.get("lease_token") == context.get("lease_token")
                  and bool(sent.get("lease_token"))
                  and expiry and c.instant(expiry) > c.instant(utc()),
                  "original_heartbeat_renewal_identity_required")
        with self.worker._research_d_state_lock:
            state = decode(read_plain(self.worker._active_task_state_path))
            task = state.get("task") or {}
            c.require(self.worker.config.get("current_task") == task.get("task_id") == context["task_id"]
                      and self.worker._current_claim_context == context
                      and task.get("claim_id") == context["claim_id"]
                      and task.get("worker_generation") == context["worker_generation"]
                      and task.get("lease_token") == sent["lease_token"]
                      and state.get("phase") in {"CLAIMED", "RUNNING", "RUNNING_CHECKPOINT",
                                                "COMMITTING", "RESULT_QUEUED"}
                      and c.instant(task["lease_expires_at"]) > c.instant(utc())
                      and c.instant(expiry) >= c.instant(task["lease_expires_at"]),
                      "expired_conflicting_or_terminal_lease_cannot_be_extended")
            receipt = {"task_id": context["task_id"], "claim_id": context["claim_id"],
                "generation": context["worker_generation"], "lease_expires_at": expiry,
                "received_at": utc(), "source": "original_authenticated_heartbeat_lease_renewal"}
            updated = deepcopy(state)
            updated["task"]["lease_expires_at"] = expiry
            updated["lease_renewal_observation"] = deepcopy(receipt)
            # The original atomic writer/path, not a new lease store or issuer.
            self.worker._research_d_atomic_active_state(updated)
            c.require(decode(read_plain(self.worker._active_task_state_path)) == updated,
                      "original_lease_state_readback_failed")
            self.renewed_lease = receipt
        return True

    def preserve_received_lease(self, payload):
        """Avoid RUNNING/COMMITTING replacing a genuine renewal with old task."""
        try:
            previous = decode(read_plain(self.worker._active_task_state_path))
        except FileNotFoundError:
            return payload
        old, incoming = previous.get("task") or {}, payload.get("task") or {}
        receipt = previous.get("lease_renewal_observation")
        if receipt is None:
            return payload
        identity = ("task_id", "claim_id", "worker_generation", "lease_token")
        if not all(old.get(k) and old.get(k) == incoming.get(k) for k in identity):
            return payload
        if input_identity(old) != input_identity(incoming):
            return payload
        if receipt.get("source") != "original_authenticated_heartbeat_lease_renewal":
            return payload
        if old.get("lease_expires_at") != receipt.get("lease_expires_at"):
            return payload
        if (receipt.get("task_id"), receipt.get("claim_id"), receipt.get("generation")) != (
                old.get("task_id"), old.get("claim_id"), old.get("worker_generation")):
            return payload
        if c.instant(old["lease_expires_at"]) <= c.instant(utc()):
            return payload
        if c.instant(incoming["lease_expires_at"]) > c.instant(old["lease_expires_at"]):
            return payload
        payload = deepcopy(payload)
        payload["task"]["lease_expires_at"] = old["lease_expires_at"]
        payload["lease_renewal_observation"] = deepcopy(receipt)
        return payload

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
            c.require(input_identity(task) == input_identity(original), "original_claimed_task_body_changed")
        expiry, source = original.get("lease_expires_at"), "original_claim_reply_in_active_state"
        renewal = self.renewed_lease
        if renewal is not None and (renewal["task_id"], renewal["claim_id"], renewal["generation"]) == (
                task["task_id"], context["claim_id"], context["worker_generation"]):
            if 0 <= (c.instant(utc()) - c.instant(renewal["received_at"])).total_seconds() <= 300:
                expiry, source = renewal["lease_expires_at"], renewal["source"]
        c.require(expiry and c.instant(expiry) > c.instant(utc()), "original_lease_expired_or_unknown")
        yield {"scope_sha256": self.scope_hash, "task_id": task["task_id"],
               "claim_id": original["claim_id"], "generation": original["worker_generation"],
               "lease_expires_at": expiry, "source": source}
        c.require(self.worker._claim_context_for_task(task["task_id"]) == context,
                  "original_claim_changed_during_storage_boundary")

    def _original_task(self, task):
        original = (decode(read_plain(self.worker._active_task_state_path)).get("task") or {})
        c.require(original.get("task_id") == task["task_id"]
                  and input_identity(original) == input_identity(task), "original_task_bounds_identity_required")
        return original

    def request(self, task):
        original = self._original_task(task)
        from qf_typed_migration_r2 import namespace
        if namespace.selected(self.io): return namespace.original_request(self.io,original)
        spec = original["params"].get("D_storage_request")
        c.require(isinstance(spec, dict) and spec.get("schema") == "worker_D_storage_request_r2"
                  and spec.get("scope_sha256") == self.scope_hash, "original_task_storage_bounds_missing")
        keys = ("persistent_growth_bound_bytes", "temp_peak_bound_bytes", "peak_bound_bytes",
                "bounds_source", "bounds_basis")
        request = {key: spec.get(key) for key in keys}
        request.update(task_id=task["task_id"], input_sha256=input_identity(original))
        return request

    def bounds_cover(self, task, request, binding):
        from qf_typed_migration_r2 import namespace
        if namespace.selected(self.io): return namespace.original_bounds_cover(self.io,self._original_task(task),request,binding)
        cover = self._original_task(task)["params"]["D_storage_request"].get("coverage") or {}
        return (cover.get("source") and cover.get("scope_sha256") == self.scope_hash
                and cover.get("all_task_paths_and_control_overhead") is True
                and cover.get("retained_failure_and_unknown_files") is True
                and cover.get("runtime_dynamic_writers") == "QUALIFIED_WITHIN_BOUND")

    def _produce(self, context, state):
        c.require(self.sample is not None, "current_native_D_sample_required")
        sample = self.sample
        at = utc()
        age = (c.instant(at) - c.instant(sample["observed_at"])).total_seconds()
        c.require(0 <= age <= 300, "native_D_sample_stale_or_future")
        census = bounded_process_observation(os.getpid(), self.binding["temp_root"])
        census_age = (c.instant(utc()) - c.instant(census["observed_at"])).total_seconds()
        c.require(0 <= census_age <= 300, "native_process_observation_stale_or_future")
        c.require(0 <= (c.instant(utc()) - c.instant(sample["observed_at"])).total_seconds() <= 300,
                  "native_D_sample_expired_during_process_probe")
        # Never treat an ordinary process enumeration as an all-writer fence.
        # Original sourced exclusion evidence is passed unchanged, not minted.
        context = context if isinstance(context, dict) else {}
        own_pid = os.getpid()
        parents = {row["pid"]: row["parent_pid"] for row in census.get("records", [])}
        descendants = {own_pid}
        for _ in range(len(parents)):
            updated = descendants | {pid for pid, parent in parents.items() if parent in descendants}
            if updated == descendants:
                break
            descendants = updated
        attribution = [{"pid": pid,
            "role": ("CURRENT_WORKER_PROCESS" if pid == own_pid else
                     "OBSERVED_WORKER_DESCENDANT_POTENTIAL_WRITER" if pid in descendants else
                     "UNATTRIBUTED_PROCESS_NOT_ASSERTED_PROJECT_WRITER")}
            for pid in parents]
        diagnostic = {"schema": "Worker_D_local_facts_on_demand_r2", "observed_at": utc(),
            "source": "original_Worker_local_native_sample_process_census_checkpoint_readback",
            "scope_sha256": self.scope_hash, "allocated_sample_sha256": c.digest(sample),
            "allocated_sample_observed_at": sample["observed_at"],
            "allocated_sample_status": sample["status"], "native_PID_observation": census,
            "observed_process_attribution": attribution,
            "checkpoint_state_sha256": c.digest(state),
            "local_reservations": {task_id: {"status": record["status"],
                "input_sha256": record["request"]["input_sha256"],
                "growth_bound_bytes": record["request"].get("persistent_growth_bound_bytes"),
                "peak_bound_bytes": record["request"].get("peak_bound_bytes")}
                for task_id, record in state["reservations"].items()},
            "independent_writer_coverage": "UNKNOWN_NOT_INFERRED_FROM_PID_CENSUS",
            "external_pending_producer": "original_task_resource_context_if_actually_supplied",
            "external_pending_unknown": context.get("external_pending") is None,
            "external_index_unknown": context.get("external_index") is None,
            "whole_volume_free_is_project_growth": False}
        self.last_local_facts = diagnostic
        return {"at": utc(), "adopted_at": self.binding["adopted_at"],
            "current_fence": context.get("all_writer_fence"),
            "external_pending": context.get("external_pending"),
            "external_index": context.get("external_index"), "recovery": context.get("recovery")}

    def facts(self, task, sample, state):
        self.note_sample(sample)
        original = (decode(read_plain(self.worker._active_task_state_path)).get("task") or {})
        c.require(original.get("task_id") == task["task_id"], "original_context_task_changed")
        return self._produce(original.get("params", {}).get("D_storage_context"), state)

    def observation_facts(self):
        state, _ = self.io.checkpoint.load()
        return self._produce(self.binding.get("idle_storage_context"), state)


class LiveResearchDIO(ResearchDIO):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.checkpoint = MetadataCheckpoint(self.checkpoint.path, self.scope, self._guard)

    def observe_ack(self, payload, reply):
        state, _ = self.checkpoint.load()
        record = state["reservations"].get(payload["task_id"])
        if record is None or payload.get("status") != "success":
            return
        from qf_worker_lifecycle import require_result_ack
        require_result_ack(reply, payload)
        c.require(payload.get("claim_id") == record["claim_id"]
                  and payload.get("worker_generation") == record["generation"]
                  and payload.get("node_id") == self.worker.node_id, "original_ACK_claim_or_node_changed")
        receipt = {"original_hub_ack_verified": True, "source": "original_lifecycle.post_result",
            "task_id": payload["task_id"], "claim_id": record["claim_id"],
            "worker_generation": record["generation"], "node_id": self.worker.node_id,
            "input_sha256": record["request"]["input_sha256"], "result_sha256": c.digest(payload),
            "result_status": "success", "finished_at": utc(), "reply_sha256": c.digest(reply)}
        self.checkpoint.save_original_success_ack(payload["task_id"], receipt, self.owner.metadata_guard)

    def _settle_metadata(self, task_id, context=None):
        state, _ = self.checkpoint.load()
        record = state["reservations"].get(task_id)
        if record is None or record.get("ack") is None:
            return {"storage_settled": False, "reason": "NO_PROVEN_SUCCESS_ACK"}
        if record["status"] == "TERMINAL":
            return {"storage_settled": True, "replay": True, "new_execution_permission": False}
        try:
            receipt = self.checkpoint.ack(record)
            c.require(receipt.get("node_id", self.worker.node_id) == self.worker.node_id,
                      "original_ACK_node_changed")
            self.checkpoint.ensure_settlement_custody(task_id, self.owner.metadata_guard)
            sample = self._sample()
            state, _ = self.checkpoint.load()
            facts = self.owner._produce(context if context is not None
                                       else self.binding.get("idle_storage_context"), state)
            c.require(c.measurement_input(sample, self.scope, facts.get("current_fence"))
                      ["persistent_bytes"] is not None, "full_coherent_post_ACK_sample_required")
            return self.checkpoint.accept_terminal_metadata(task_id, sample, self.owner.metadata_guard)
        except Exception:
            return {"storage_settled": False, "reason": "ACK_METADATA_OR_POSTSAMPLE_UNPROVEN",
                    "metadata_reconciliation_available": True, "new_execution_permission": False}

    def settle_before_release(self, task):
        return self._settle_metadata(task["task_id"], task.get("params", {}).get("D_storage_context"))

    def reconcile_idle_once(self):
        if self.worker.config.get("current_task") or self.active is not None:
            return {"status": "BUSY_NO_EXTRA_OBSERVER"}
        now = time.monotonic()
        if now - getattr(self, "_last_metadata_probe", -float("inf")) < 60:
            return {"status": "BOUNDED_METADATA_BACKOFF"}
        self._last_metadata_probe = now
        state, _ = self.checkpoint.load()
        candidates = [tid for tid, r in state["reservations"].items()
                      if r["status"] == "STARTED" and r.get("ack") is not None]
        if not candidates:
            return {"status": "NO_ACK_METADATA_PENDING"}
        cursor = getattr(self, "_metadata_cursor", 0) % len(candidates)
        self._metadata_cursor = cursor + 1
        return self._settle_metadata(candidates[cursor])

    def tick_original_consumer(self):
        try:
            self.last_metadata_reconciliation = self.reconcile_idle_once()
        except Exception:
            self.last_metadata_reconciliation = {"status": "CHECKPOINT_UNKNOWN_NO_REFUND"}
        return super().tick_original_consumer()

    def preserve_received_lease(self, payload):
        return self.owner.preserve_received_lease(payload)

    def _sample(self):
        sample = super()._sample()
        self.owner.note_sample(sample)
        return sample

    def _decision(self, *args):
        decision = super()._decision(*args)
        decision["worker_local_storage_facts"] = deepcopy(self.owner.last_local_facts)
        return decision

    def note_original_lease_renewal(self, reply, sent):
        try:
            return self.owner.note_original_lease_renewal(reply, sent)
        except (ValueError, KeyError, TypeError, OSError):
            return False

    def run_local_readonly_diagnostic(self, task):
        """Original system-observability dispatch, no engine/admission/retry."""
        c.require(task.get("params", {}).get("D_storage_readonly") == "worker_D_local_facts_r2",
                  "explicit_D_readonly_contract_required")
        with self.owner.guard(task):
            sample = self._sample()
            recovery = self.checkpoint.recovery()
            state, _ = self.checkpoint.load()
            self.owner._produce(task["params"].get("D_storage_context"), state)
            report = {"schema": "worker_D_readonly_diagnostic_r2", "task_id": task["task_id"],
                "observed_at": utc(), "local_facts": self.owner.last_local_facts,
                "full_original_D_sample": sample, "checkpoint_recovery": {
                    key: value for key, value in recovery.items() if key != "pending"},
                "first_window_status": ("BOUNDARY_REFERENCE_AVAILABLE_NOT_ADMISSION"
                    if state.get("active_boundary") is not None else "FIRST_WINDOW_UNPROVEN"),
                "read_only": True, "bounded_control_receipt_only": True,
                "engine_started": False, "admission_issued": False,
                "new_claim_or_lease": False, "no_model_no_Provider": True}
            ref = self.checkpoint.immutable("d-local-diagnostic", report)
        return {"status": "success", "summary": "D_local_readonly_observation_not_admission",
                "evidence_file": str(self.checkpoint.path / ref["path"]),
                "details": report, "evidence_count": 1}


def install_from_node_config(worker, *, _filesystem=None):
    if not hasattr(worker, "_research_d_state_lock"):
        worker._research_d_state_lock = threading.RLock()
    ref = worker.config.get("research_d_io_binding_ref")
    if ref is None:
        return None
    worker.config["research_d_io_required"] = True
    try:
        binding = read_reference(ref)
        fs = _filesystem if _filesystem is not None else WindowsFilesystem()
        owner = OnDemandStorageOwner(worker, binding, fs)
        io = LiveResearchDIO(worker, binding, c.digest(binding), owner, _filesystem=fs)
        owner.io = io
        worker._research_d_io = io
        return io
    except Exception:
        worker.logger.warning("D local producer binding invalid; research remains held")
        return None
