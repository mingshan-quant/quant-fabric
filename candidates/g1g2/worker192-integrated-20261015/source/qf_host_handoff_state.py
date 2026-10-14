"""Finite Host handoff state machine; no OS, network, task ingestion or model calls.

The adapter owns fixed native operations. Events are written ONLY by the existing
Worker ACK/release hooks, never accepted from task parameters or a caller receipt.
"""
import hashlib
import json
import re

CONTRACT = "worker_host_handoff_local_v1"
MAX_START_SECONDS = 600
MAX_RECOVERY_SECONDS = 300
READY_LEASE_SECONDS = 30
TERMINAL = {"ADOPTED", "ABORTED_OLD_HEALTHY", "ABORTED_BEFORE_ACTIVATION"}
CLAIM_BLOCKING = {"DISABLE_INTENT", "DISABLED", "MARKER_STAGED", "ARMED",
                  "EXIT_ALLOWED", "RECOVERING", "START_UNKNOWN", "WAIT_NEW", "HELD"}
EVENTS = {"prep_ack", "prep_settled", "canary_request", "canary_ack", "canary_settled"}


class Held(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise Held(code)


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def task_ids(nonce):
    require(type(nonce) is str and re.fullmatch("[0-9a-f]{32}", nonce), "intent_id")
    prefix = "qf-host-handoff-" + nonce
    return prefix + "-prepare", prefix + "-canary"


def reconcile_task_id(nonce, attempt):
    task_ids(nonce)
    require(type(attempt) is int and 1 <= attempt <= 3, "reconciliation_attempt_bound")
    return "qf-host-handoff-" + nonce + "-reconcile-%02d" % attempt


def validate_intent(intent):
    keys = {"contract", "intent_id", "prepare_task_id", "canary_task_id", "created_at",
            "admit_until", "recovery_seconds", "node_id", "generation", "prepare_claim_id",
            "source_hash", "package_hash", "binding"}
    require(type(intent) is dict and set(intent) == keys, "intent_schema")
    require(intent["contract"] == CONTRACT and intent["node_id"] == "local-01", "intent_scope")
    require((intent["prepare_task_id"], intent["canary_task_id"]) == task_ids(intent["intent_id"]),
            "fixed_task_ids")
    require(type(intent["created_at"]) is int and type(intent["admit_until"]) is int
            and 0 < intent["admit_until"] - intent["created_at"] <= MAX_START_SECONDS, "start_deadline")
    require(type(intent["recovery_seconds"]) is int
            and 30 <= intent["recovery_seconds"] <= MAX_RECOVERY_SECONDS, "recovery_bound")
    for key in ("source_hash", "package_hash"):
        require(type(intent[key]) is str and re.fullmatch("[0-9a-f]{64}", intent[key]), "source_identity")
    for key in ("generation", "prepare_claim_id"):
        require(type(intent[key]) is str and re.fullmatch("[A-Za-z0-9_.-]{1,128}", intent[key]),
                "original_claim_identity")
    require(type(intent["binding"]) is dict, "native_binding")
    return intent


def valid_event(intent, event, role, claim_id=None):
    task = intent["prepare_task_id"] if role == "prep" else intent["canary_task_id"]
    require(type(event) is dict and set(event) == {
        "intent_sha256", "task_id", "claim_id", "generation", "node_id", "status", "payload_sha256"
    }, "event_schema")
    require(event["intent_sha256"] == digest(intent) and event["task_id"] == task
            and event["node_id"] == "local-01" and event["generation"] == intent["generation"],
            "event_binding")
    require(type(event["claim_id"]) is str and re.fullmatch("[A-Za-z0-9_.-]{1,128}", event["claim_id"]),
            "event_claim")
    require(event["claim_id"] == (intent["prepare_claim_id"] if role == "prep" else claim_id),
            "event_claim_changed")
    require(event["status"] in {"success", "failed", "partial"}, "event_status")
    require(type(event["payload_sha256"]) is str and re.fullmatch("[0-9a-f]{64}", event["payload_sha256"]),
            "event_payload_hash")
    return event


class Transaction:
    """A single tick has fixed, journal-before-effect operations and bounded replay."""
    def __init__(self, intent, store, native):
        self.intent = validate_intent(intent)
        self.store, self.native = store, native
        self.state = store.state() or {
            "phase": "PREPARED", "intent_sha256": digest(intent), "seq": 0,
            "marker": None, "canary_claim": None, "start_attempted": False,
            "scheduler_owned": False,
            "recovery_started_at": None, "reason": None,
        }
        require(self.state["intent_sha256"] == digest(intent), "journal_intent_conflict")

    def save(self, phase, **updates):
        value = dict(self.state, phase=phase, seq=self.state["seq"] + 1, **updates)
        require(value["seq"] <= 48, "phase_journal_bound")
        self.store.save(self.state["seq"], value)
        self.state = value

    def settled(self, role):
        ack = self.store.event(role + "_ack")
        settled = self.store.event(role + "_settled")
        if ack is None or settled is None:
            return False
        claim = self.state["canary_claim"]
        valid_event(self.intent, ack, role, claim)
        valid_event(self.intent, settled, role, claim)
        require(ack == settled, "settlement_ack_mismatch")
        if ack["status"] != "success":
            raise Held(role + "_result_not_success")
        return True

    def live_proof(self, now):
        proof = self.native.prove_independent(self.intent)
        required = {"intent_sha256", "helper_pid", "helper_created", "helper_sha256",
                    "owner_sid", "session_id", "in_job", "engine_pid", "task_instance",
                    "launcher_exited", "outside_old_chain", "recovery_registered"}
        require(type(proof) is dict and set(proof) == required, "native_READY_schema")
        require(proof["intent_sha256"] == digest(self.intent)
                and proof["helper_sha256"] == self.intent["binding"]["helper_sha256"]
                and proof["owner_sid"] == "S-1-5-18"
                and type(proof["helper_pid"]) is int and proof["helper_pid"] > 0
                and type(proof["engine_pid"]) is int and proof["engine_pid"] > 0
                and bool(proof["helper_created"]) and bool(proof["task_instance"])
                and proof["launcher_exited"] is True and proof["outside_old_chain"] is True
                and proof["recovery_registered"] is True
                and type(proof["session_id"]) is int and type(proof["in_job"]) is bool,
                "independent_READY_not_proven")
        self.store.heartbeat({"at": now, "intent_sha256": digest(self.intent),
                              "phase": self.state["phase"], "native": proof})
        return proof

    def begin_recovery(self, now, reason):
        if self.state["recovery_started_at"] is None:
            self.save("RECOVERING", recovery_started_at=now, reason=reason)
        self.recover(now)

    def recover(self, now):
        # The staged file object was pinned BEFORE publication to the public marker.
        # Recovery never substitutes same bytes with a different file identity.
        marker = self.state["marker"]
        marker_error = None
        try:
            if marker:
                self.native.remove_owned_marker(self.intent, marker)
            else:
                require(self.native.marker_absent(), "foreign_marker_recovery_hold")
        except Exception as error:
            marker_error = error
        # A foreign marker must not stop restoration of an independent scheduler
        # bit we own. Conversely, never flip a bit we did not plan to change.
        self.native.restore_existing_task(self.intent, owned=self.state["scheduler_owned"])
        if marker_error is not None:
            raise marker_error
        require(self.native.controls_restored(self.intent), "controls_not_restored")
        if self.native.old_host_alive(self.intent):
            if self.native.old_worker_alive(self.intent):
                self.save("ABORTED_OLD_HEALTHY")
                self.native.retire_recovery(self.intent)
                return
            # Old Host can restart a child after marker cleanup; do not launch a duplicate.
            return
        if self.native.old_worker_alive(self.intent):
            raise Held("orphan_child_preserved_no_kill")
        if self.native.new_lineage_verified(self.intent):
            self.save("ADOPTED")
            self.native.retire_recovery(self.intent)
            return
        if self.state["start_attempted"]:
            # The intent is written BEFORE Run(). Failure/timeout is not proof of no start.
            if self.state["phase"] != "START_UNKNOWN":
                self.save("START_UNKNOWN")
            return
        if self.native.existing_task_running(self.intent):
            if self.state["phase"] != "WAIT_NEW":
                self.save("WAIT_NEW")
            return
        require(self.native.binding_unchanged(self.intent), "start_binding_drift")
        self.save("START_UNKNOWN", start_attempted=True)
        self.native.start_existing_task_once(self.intent)
        self.save("WAIT_NEW")

    def tick(self, now):
        require(type(now) is int and now >= self.intent["created_at"] - 5, "clock_rollback")
        if self.state["phase"] in TERMINAL:
            # Terminal cleanup is idempotent; crash before retire must be recoverable.
            self.native.retire_recovery(self.intent)
            return self.state
        self.live_proof(now)
        if self.state["recovery_started_at"] is not None:
            self.recover(now)
            return self.state
        if now >= self.intent["admit_until"]:
            self.begin_recovery(now, "admission_expired_no_new_work")
            return self.state
        require(self.native.binding_unchanged(self.intent), "binding_changed_before_effect")
        phase = self.state["phase"]
        if phase == "PREPARED":
            self.save("READY")
        elif phase == "READY":
            if self.settled("prep"):
                self.save("WAIT_CANARY")
        elif phase == "WAIT_CANARY":
            request = self.store.event("canary_request")
            if request:
                require(type(request) is dict and set(request) == {
                    "intent_sha256", "task_id", "claim_id", "generation", "node_id"
                }, "canary_request_schema")
                require(request["intent_sha256"] == digest(self.intent)
                        and request["task_id"] == self.intent["canary_task_id"]
                        and request["generation"] == self.intent["generation"]
                        and request["node_id"] == "local-01"
                        and type(request["claim_id"]) is str
                        and re.fullmatch("[A-Za-z0-9_.-]{1,128}", request["claim_id"]),
                        "canary_request_binding")
                require(self.settled("prep"), "preparation_not_settled")
                require(self.native.canary_claim_is_current(self.intent, request),
                        "original_canary_claim_not_current")
                self.save("DISABLE_INTENT", canary_claim=request["claim_id"], scheduler_owned=True)
        elif phase == "DISABLE_INTENT":
            self.native.disable_existing_task(self.intent)
            self.save("DISABLED")
        elif phase == "DISABLED":
            marker = self.native.stage_owned_marker(self.intent)
            self.save("MARKER_STAGED", marker=marker)
        elif phase == "MARKER_STAGED":
            self.native.publish_owned_marker(self.intent, self.state["marker"])
            self.save("ARMED")
        elif phase == "ARMED":
            if self.settled("canary"):
                self.save("EXIT_ALLOWED")
        elif phase == "EXIT_ALLOWED":
            if not self.native.old_host_alive(self.intent) and not self.native.old_worker_alive(self.intent):
                self.begin_recovery(now, "settled_canary_old_chain_gone")
        else:
            raise Held("unknown_phase")
        return self.state


def exit_permitted(intent, state, heartbeat, now):
    validate_intent(intent)
    require(state["intent_sha256"] == digest(intent)
            and heartbeat["intent_sha256"] == digest(intent), "exit_intent_binding")
    require(state["phase"] == "EXIT_ALLOWED" and heartbeat["phase"] == "EXIT_ALLOWED",
            "exit_not_authorized")
    require(intent["created_at"] <= now < intent["admit_until"]
            and 0 <= now - heartbeat["at"] <= READY_LEASE_SECONDS, "READY_or_admission_expired")
    require(heartbeat["native"]["helper_sha256"] == intent["binding"]["helper_sha256"],
            "live_helper_source_changed")
    return True
