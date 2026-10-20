"""Native qualification subprobe, not an install/dispatch/Host control entry.

The caller supplies the exact renamed R3 subject, real WindowsFiles restricted
to a new scratch directory, and the one synthetic Scheduler object's fixed
retire/status operations. Original Host/Scheduler operations are never called.
Terminal histories/claims/control observations are explicitly synthetic.
"""
from contextlib import ExitStack, nullcontext
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def run(a, c, fs, root, retire, status):
    a.require(root.is_absolute() and root.name == "terminal-boundary" and not root.exists(), "new_scratch_required")
    root.mkdir()
    outcomes = []
    for phase, nonce in (("ADOPTED", "a" * 32), ("ABORTED_OLD_HEALTHY", "b" * 32)):
        control = root / phase
        control.mkdir()
        intent = {"contract": a.CONTRACT, "intent_id": nonce,
            "prepare_task_id": c.task_ids(nonce)[0], "canary_task_id": c.task_ids(nonce)[1],
            "created_at": 100, "admit_until": 700, "recovery_seconds": 300, "node_id": "local-01",
            "generation": "synthetic-native-old", "prepare_claim_id": "synthetic-native-prep",
            "source_hash": "a" * 64, "package_hash": "b" * 64,
            "binding": {"helper_sha256": a.sha(Path(a.__file__).read_bytes())}}
        (control / nonce).mkdir()
        fs.immutable(control / nonce / "intent.json", a.enc(intent))
        fs.immutable(control / "active.json", a.enc({"intent_id": nonce, "intent_sha256": c.digest(intent)}))
        failures = []
        calls = []

        class FaultFiles:
            def __getattr__(self, name): return getattr(fs, name)
            def delete(self, path, expected):
                if path == control / "active.json" and not failures:
                    # Confirmed unregister precedes the injected local storage error.
                    observed = status()
                    a.require(observed["status"] == "ABSENT", "fault_requires_native_absence")
                    failures.append({"injected": "AFTER_CONFIRMED_UNREGISTER_BEFORE_ACTIVE_DELETE",
                                     "native_observation": observed})
                    raise PermissionError("injected_terminal_active_delete")
                return fs.delete(path, expected)

        files = FaultFiles()

        class Native(a.Native):
            def __init__(self, store=None):
                self.fs, self.store = files, store
                self.enabled, self.marker, self.current = True, None, True
                self.host = self.worker = True
                self.verified_new = False
            def ps(self, operation, nonce=None, pid=None):
                calls.append(operation)
                if operation == "retire":
                    a.require(retire() == {"retired": True}, "synthetic_retirement_UNKNOWN")
                    return {"retired": True}
                if operation == "registration_status":
                    obs = status()
                    return {"schema": "host_handoff_registration_observation_v1", "intent_id": nonce,
                        "intent_sha256": c.digest(self.store.intent()), "status": obs["status"],
                        "instance_count": obs["count"], "definition_verified": obs["definition_verified"]}
                raise AssertionError("production_native_operation_forbidden:" + operation)
            def prove_independent(self, i):
                return {"intent_sha256": c.digest(i), "helper_pid": 300, "helper_created": "30",
                    "helper_sha256": i["binding"]["helper_sha256"], "owner_sid": "S-1-5-18",
                    "session_id": 0, "in_job": False, "engine_pid": 299, "task_instance": "synthetic",
                    "launcher_exited": True, "outside_old_chain": True, "recovery_registered": True}
            def binding_unchanged(self, i): return True
            def canary_claim_is_current(self, i, request): return self.current
            def disable_existing_task(self, i): self.enabled = False
            def restore_existing_task(self, i, owned):
                if owned: self.enabled = True
                else: c.require(self.enabled, "foreign_disabled")
            def marker_absent(self): return self.marker is None
            def stage_owned_marker(self, i): return {"file_id": "synthetic-marker"}
            def publish_owned_marker(self, i, marker): self.marker = deepcopy(marker)
            def remove_owned_marker(self, i, marker):
                if self.marker is not None:
                    c.require(self.marker == marker, "foreign_marker")
                    self.marker = None
            def controls_restored(self, i): return self.enabled and self.marker is None
            def old_host_alive(self, i): return self.host
            def old_worker_alive(self, i): return self.worker
            def new_lineage_verified(self, i): return self.verified_new
            def existing_task_running(self, i): return False
            def start_existing_task_once(self, i): raise AssertionError("no_production_start")

        def event(role):
            return {"intent_sha256": c.digest(intent), "task_id": intent["prepare_task_id" if role == "prep" else "canary_task_id"],
                "claim_id": intent["prepare_claim_id"] if role == "prep" else "synthetic-native-canary",
                "generation": intent["generation"], "node_id": "local-01", "status": "success", "payload_sha256": "d" * 64}

        with ExitStack() as stack:
            stack.enter_context(patch.multiple(a, _CORE=c, CONTROL=control, WindowsFiles=lambda: files,
                locked=lambda: nullcontext(), package=lambda: ({"source_hash": "a" * 64, "package_hash": "b" * 64}, "e" * 64)))
            store = a.Store(nonce, files)
            native = Native(store)
            def native_for(store=None):
                if store is not None: native.store = store
                return native
            stack.enter_context(patch.object(a, "Native", native_for))
            c.Transaction(intent, store, native).tick(101)
            for name in ("prep_ack", "prep_settled"): store.put_event(name, event("prep"))
            c.Transaction(intent, store, native).tick(102)
            store.put_event("canary_request", {k:v for k,v in event("canary").items() if k not in {"status", "payload_sha256"}})
            for tick in range(103, 107): c.Transaction(intent, store, native).tick(tick)
            a.require(store.state()["phase"] == "ARMED", "synthetic_arm_failed")
            now = 700
            if phase == "ADOPTED":
                for name in ("canary_ack", "canary_settled"): store.put_event(name, event("canary"))
                c.Transaction(intent, store, native).tick(107)
                native.host = native.worker = False
                native.verified_new, now = True, 108
            stack.enter_context(patch.object(a, "time", SimpleNamespace(time=lambda: now,
                monotonic=lambda: 0, sleep=lambda seconds: (_ for _ in ()).throw(AssertionError("unexpected_wait")))))
            a.require(a.run(nonce) == 2, "injected_failure_not_preserved")
            a.require(store.state()["phase"] == phase and len(failures) == 1, "terminal_not_preserved")
            protected = ["intent.json", "first_failure.json"] + ["phase-%02d.json" % n for n in range(1, store.state()["seq"] + 1)]
            protected += [name + ".json" for name in c.EVENTS if store.event(name) is not None]
            before = {name: a.sha(a.read(store.root / name)) for name in protected}
            task = c.reconcile_task_id(nonce, 1)
            worker = SimpleNamespace(node_id="local-01", _startup_owner="task_scheduler_worker_host",
                _runtime_source_hash="a" * 64, _runtime_instance_id="synthetic-native-current",
                _package_identity_cache={"identity_proven": True, "disk_source_hash": "a" * 64, "package_hash": "b" * 64},
                _task_outbox_pending=lambda task: False, config={"current_task": task},
                _current_claim_context={"task_id": task, "claim_id": "synthetic-native-cleanup", "lease_token": "SYNTHETIC_ONLY",
                    "worker_generation": "synthetic-native-current"})
            params = {"worker_lifecycle_maintenance": a.CONTRACT, "operation": "reconcile", "intent_id": nonce,
                "admit_until": 700, "reconcile_attempt": 1, "live_forbidden": True, "deploy_forbidden": True}
            result = a.prepare(worker, task, params)
            a.require(result["phase"] == "TERMINAL_CLEANUP_CONFIRMED" and a.active() is None, "original_cleanup_failed")
            before_replay = len(calls)
            replay = a.prepare(worker, task, params)
            a.require(calls[before_replay:] == ["registration_status"], "replay_had_mutation")
            a.require(replay["phase"] == result["phase"] and store.state()["phase"] == phase, "replay_not_idempotent")
            a.require(before == {name:a.sha(a.read(store.root / name)) for name in protected}, "prior_evidence_changed")
            item = {"terminal": phase, "initial_helper_exit": 2, "fault": failures[0], "cleanup": result,
                "same_claim_read_only_replay": True, "protected_sha256": before, "calls": calls,
                "real": ["WindowsFiles", "NTFS active delete", "synthetic Scheduler retire/absence"],
                "synthetic": ["claim", "terminal history", "Host observations", "delete fault"],
                "production_Host_controlled": False}
            fs.immutable(control / "RESULT.json", a.enc(item))
            outcomes.append(item)
    return {"cases": outcomes, "new_Scheduler_objects": 0, "original_claim_code_used": True,
            "real_Hub_claim_issued_for_inner_cases": False, "native_boundary_pass": True}
