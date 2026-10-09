"""Task-scoped D I/O adapter. No claim allocator, scheduler, fee gate or network.

The integration caller supplies the EXISTING storage owner's guard/facts and
runtime verifier. Task params cannot supply those capabilities or shrink scope.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path, PureWindowsPath

from qf_d_storage import consumer as c, sampler
from qf_d_storage.checkpoint import Checkpoint, plain, decode

OWNER_SOURCE_SHA256 = "96e2f567e331aeaf83fc66bc0be9603a8677e54b4655a0a10a13872bc337ddb2"
BASE_WORKER_SHA256 = "e411093f824c03cb6947c05cbf26f0c8f85e1451907ac22f13eb78b9d97efba6"
TASK_TYPES = frozenset({"freqtrade_min_backtest", "freqtrade_structured_backtest",
                        "structured_backtest"})
WRITE_KEYS = ("user_data_path", "strategies_path", "data_path",
              "backtest_results_path", "logs_path", "reports_path", "config_path")


def utc():
    return datetime.now(timezone.utc).isoformat()


def input_identity(task):
    # Claim/token/time/task-id do not redefine the original computation intent.
    return c.digest({"task_type": str(task["task_type"]).lower().replace("-", "_"),
                     "params": task["params"]})


def d_path(value):
    c.require(isinstance(value, str) and value and "/" not in value, "D_path_required")
    path = PureWindowsPath(value)
    c.require(path.is_absolute() and path.drive.upper() == "D:"
              and not value.startswith(("\\\\", "\\?"))
              and str(path).lower() == value.lower(), "D_path_not_canonical")
    for part in path.parts[1:]:
        c.require(part not in ("", ".", "..") and ":" not in part
                  and not part.endswith((".", " "))
                  and not PureWindowsPath(part).is_reserved(), "D_path_ambiguous")
    c.require(len(value.encode("utf-16-le")) // 2 <= 240, "D_path_budget")
    return path


def within(value, roots):
    target = d_path(value)
    c.require(any(target == d_path(root) or d_path(root) in target.parents
                  for root in roots), "D_path_outside_original_scope")
    return target


def sha256_identity(value):
    return isinstance(value, str) and len(value) == 64 and all(
        char in "0123456789abcdef" for char in value)


class WindowsFilesystem:
    def __init__(self):
        c.require(os.name == "nt", "native_windows_required")

    def path(self, windows_path):
        return Path(str(windows_path))

    def check(self, windows_path):
        path = self.path(windows_path)
        plain(path)
        # Checkpoint.plain rejects ancestor/file reparse points and hardlinks.
        return path


class ResearchDIO:
    def __init__(self, worker, binding, binding_sha256, owner, *, _filesystem=None):
        c.require(c.digest(binding) == binding_sha256, "D_binding_hash_changed")
        self.binding = deepcopy(binding)
        self.worker, self.owner = worker, owner
        self.fs = _filesystem if _filesystem is not None else WindowsFilesystem()
        self.scope = deepcopy(binding["scope"])
        self.scope_hash = c.scope_identity(self.scope)
        c.require(self.scope == owner.scope, "original_owner_scope_changed")
        c.require(binding["scope_sha256"] == self.scope_hash, "D_scope_hash_changed")
        c.require(binding["owner_source_sha256"] == OWNER_SOURCE_SHA256,
                  "owner_source_not_current")
        c.require(binding["base_worker_sha256"] == BASE_WORKER_SHA256, "worker_base_changed")
        c.require(binding.get("policy_source") and sha256_identity(binding.get("policy_sha256"))
                  and binding.get("source"), "sourced_D_policy_required")
        c.require(binding["policy_sha256"] == owner.policy_sha256, "original_D_policy_changed")
        # Fixed adoption time survives restarts; never use now as a fresh budget.
        c.instant(binding["adopted_at"])
        self.active = None
        self._held_boundary = None
        self.last_decision = None
        for key in ("artifact_root", "task_root", "temp_root", "evidence_root", "checkpoint_root"):
            within(binding[key], self.scope["persistent_roots"])
            self.fs.check(d_path(binding[key]))
        c.require(self.fs.path(d_path(binding["temp_root"])).is_dir(),
                  "existing_sampler_D_temp_directory_required")
        runtime = binding["runtime"]
        c.require(runtime["version"] == "2026.8" and runtime.get("source")
                  and sha256_identity(runtime.get("identity_sha256")), "existing_2026_8_runtime_required")
        c.require(owner.verify_runtime(runtime) is True, "runtime_identity_unproven")
        checkpoint_path = self.fs.check(d_path(binding["checkpoint_root"]))
        c.require(checkpoint_path.is_dir(), "existing_consumer_checkpoint_directory_required")
        self.checkpoint = Checkpoint(checkpoint_path, self.scope, self._guard)
        self._task = None

    @contextmanager
    def _guard(self):
        c.require(self._task is not None, "original_task_boundary_required")
        task = self._task
        context = self.worker._claim_context_for_task(task["task_id"])
        c.require(context.get("task_id") == task["task_id"] and context.get("lease_token")
                  and context.get("claim_id") == task.get("claim_id")
                  and context.get("worker_generation") == task.get("worker_generation"),
                  "original_claim_custody_required")
        if self._held_boundary is not None:
            c.require(self._held_boundary["task_id"] == task["task_id"]
                      and c.instant(self._held_boundary["lease_expires_at"]) > c.instant(utc()),
                      "nested_original_boundary_changed")
            yield self._held_boundary
            return
        with self.owner.guard(task) as boundary:
            c.require(boundary.get("scope_sha256") == self.scope_hash
                      and boundary.get("task_id") == task["task_id"]
                      and boundary.get("claim_id") == context["claim_id"]
                      and boundary.get("generation") == context["worker_generation"]
                      and boundary.get("source")
                      and c.instant(boundary["lease_expires_at"]) > c.instant(utc()),
                      "live_original_lease_boundary_required")
            # Never persist lease_token in storage/evidence records.
            c.require("lease_token" not in boundary, "secret_in_storage_boundary")
            self._held_boundary = boundary
            try:
                yield boundary
            finally:
                self._held_boundary = None

    def paths(self, task_id, fingerprint):
        key = c.digest({"task_id": task_id, "input_sha256": fingerprint})[:24]
        b = self.binding
        task = d_path(b["task_root"]) / key
        evidence = d_path(b["evidence_root"]) / key
        raw = {"task": task, "userdir": task / "user_data", "cache": task / "cache",
               "logs": task / "logs", "reports": task / "reports",
               "temp": d_path(b["temp_root"]) / key, "evidence": evidence,
               "artifact": d_path(b["artifact_root"]),
               "evidence_outbox": evidence / "outbox" / "evidence",
               "result_outbox": evidence / "outbox" / "results"}
        return {name: self.fs.check(within(str(value), self.scope["persistent_roots"]))
                for name, value in raw.items()}

    def _sample(self, *, seconds=8):
        # Bounded metadata only, no task-supplied backend or roots.
        return sampler.bounded_native_sample(self.scope, seconds=seconds,
                                             temp_directory=self.binding["temp_root"])

    def _decision(self, state, task, request, sample, facts):
        at = facts["at"]
        c.require(facts["adopted_at"] == self.binding["adopted_at"], "adoption_reset_forbidden")
        merged = c.owner_inputs(state, self.scope, at=at,
            volume_id=(sample.get("volume") or {}).get("volume_id"),
            excluding_task=task["task_id"], external_pending=facts.get("external_pending"),
            external_index=facts.get("external_index"))
        baseline, witness, fence = None, None, None
        ref = state.get("active_boundary")
        window = c.v2.business_window(at, self.binding["adopted_at"])
        if ref is not None and c.instant(ref["boundary_at"]) == c.instant(window["start"]):
            baseline = decode(self.checkpoint.read(ref["sample"]["path"]))
            witness = decode(self.checkpoint.read(ref["witness"]["path"]))
            c.require(c.digest(baseline) == ref["sample"]["sha256"]
                      and c.digest(witness) == ref["witness"]["sha256"], "boundary_hash_changed")
            fence = witness["fence"]
        managed_kwargs = ({"managed_context": facts["managed_context"]}
                          if "managed_context" in facts else {})
        result = c.evaluate(baseline_original=baseline, current_original=sample,
            scope=self.scope, baseline_fence=fence, current_fence=facts.get("current_fence"),
            boundary=witness, at=at, adopted_at=self.binding["adopted_at"],
            recovery=facts.get("recovery"), request=request, **{
                key: merged[key] for key in ("pending", "input_index")}, **managed_kwargs)
        if not result["admission_allowed"] and result["net_bytes"] is None and (
                {"day_start_persistent_measurement_unknown", "persistent_net_growth_unknown"}
                .intersection(result["blockers"])):
            result["first_window_status"] = "FIRST_WINDOW_UNPROVEN"
        result["next_original_consumer_boundary_at"] = window["end"]
        return result

    def _validate_strategy_artifact(self, p):
        # Payload consistency only; original claim/body and manifest checks remain.
        c.require(not any(key in p for key in (
            "strategy_file_base64", "strategy_file_content_base64", "sha256")),
            "strategy_artifact_alternate_payload_forbidden")
        name, strategy = p.get("strategy_file_name"), p.get("strategy_class")
        c.require(isinstance(strategy, str) and bool(strategy)
                  and self.worker._safe_identifier(strategy) == strategy
                  and p.get("strategy") == strategy
                  and ("class_name" not in p or p["class_name"] == strategy),
                  "strategy_artifact_class_changed")
        c.require(isinstance(name, str) and name == strategy + ".py"
                  and not PureWindowsPath(name).is_reserved()
                  and self.worker._safe_strategy_filename(name, strategy) == name,
                  "strategy_artifact_basename_required")
        content = p.get("strategy_file_content")
        c.require(isinstance(content, str) and bool(content) and content.endswith("\n"),
                  "strategy_artifact_exact_content_required")
        try:
            raw = content.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("strategy_artifact_exact_content_required") from None
        expected = p.get("strategy_artifact_sha256")
        c.require(sha256_identity(expected) and p.get("strategy_file_sha256") == expected
                  and hashlib.sha256(raw).hexdigest() == expected,
                  "strategy_artifact_content_changed")
        spec = p.get("research_input_artifact")
        c.require(isinstance(spec, dict) and spec.get("source_mode") == "hub_prepared_offline"
                  and all(sha256_identity(spec.get(key)) for key in (
                      "bundle_sha256", "manifest_sha256", "research_identity_sha256")),
                  "strategy_artifact_input_identity_required")
        candidate = p.get("candidate_id")
        c.require(isinstance(candidate, str) and bool(candidate)
                  and p.get("strategy_artifact_id") == spec.get("artifact_id") == candidate,
                  "strategy_artifact_candidate_changed")
        c.require(all(sha256_identity(p.get(key)) for key in (
                      "strategy_contract_sha256", "execution_contract_sha256")),
                  "strategy_artifact_contract_identity_required")
        identity = self.worker._research_artifact_identity_from_params(p)
        c.require(set(identity) == {
                      "candidate_id", "strategy_artifact_sha256", "strategy_contract_sha256",
                      "execution_contract_sha256", "pair", "pairs", "timeframe", "timerange"}
                  and spec.get("research_identity") == identity
                  and hashlib.sha256(self.worker._research_artifact_canonical_json(identity)
                                     ).hexdigest() == spec["research_identity_sha256"],
                  "strategy_artifact_research_identity_changed")

    def _validate_task(self, task):
        p = task["params"]
        c.require(str(task["task_type"]).lower().replace("-", "_") in TASK_TYPES,
                  "D_research_branch_not_covered")
        c.require(p.get("research_only") is True and p.get("live_forbidden") is True
                  and p.get("dry_run_forbidden") is True, "research_only_required")
        c.require(p.get("freqtrade_version", "2026.8") == "2026.8"
                  and (p.get("cashflow_contract") or {}).get("schema") != "cashflow_evidence_v2"
                  and (p.get("native_execution_contract") or {}).get("schema")
                  != "qf_native_execution_contract_v3", "2026_9_branch_not_covered")
        # No task override can redirect writes or select a different runtime.
        forbidden = ("install_path", "venv_path", "user_data_path", "data_path", "logs_path",
            "reports_path", "strategy_path", "strategy_file",
            "strategy_file_url", "strategy_url", "freqai_model_path", "freqai_config_path",
            "config_path_override", "config_override")
        c.require(not any(p.get(key) for key in forbidden), "task_path_override_forbidden")
        c.require(not any(value for key, value in p.items() if key.startswith("freqai")),
                  "freqai_writer_not_covered")
        c.require(isinstance(p.get("research_input_artifact"), dict)
                  and p.get("auto_download_missing_data") is False, "offline_artifact_required")
        if any(key in p for key in ("strategy_file_name", "strategy_file_content",
                                    "strategy_file_base64", "strategy_file_content_base64")):
            self._validate_strategy_artifact(p)

    @contextmanager
    def execution(self, task):
        c.require(self.active is None, "D_research_reentrant_execution")
        self._validate_task(task)
        self._task = task
        try:
            self.last_decision = None
            request = deepcopy(self.owner.request(task))
            c.require(request["task_id"] == task["task_id"]
                      and request["input_sha256"] == input_identity(task), "storage_input_changed")
            c.require(self.owner.bounds_cover(task, request, self.binding) is True,
                      "all_task_io_and_checkpoint_bounds_required")
            paths = self.paths(task["task_id"], request["input_sha256"])
            # The original allocation section covers sample, external facts and
            # durable reserve/start, not just a racy evaluate-then-write pair.
            with self._guard():
                sample = self._sample()
                state, _ = self.checkpoint.load()
                facts = self.owner.facts(task, sample, state)
                decision = self._decision(state, task, request, sample, facts)
                if not decision["admission_allowed"]:
                    self.last_decision = decision
                    raise ValueError(decision.get("first_window_status", "TASK_STORAGE_BACKPRESSURE"))
                self.checkpoint.save_sample(sample)
                reservation = self.checkpoint.reserve(request, lambda current:
                    self._decision(current, task, request, sample, facts))
                c.require(reservation["replay"] is False, "existing_reservation_no_auto_reexecution")
                self.checkpoint.mark_started(task["task_id"])
                self.active = {"task_id": task["task_id"], "paths": paths, "decision": decision}
                # Only after RESERVED and STARTED are durable may data appear.
                for path in paths.values():
                    plain(path)
                    path.mkdir(parents=True, exist_ok=True)
                    plain(path)
            yield decision
        finally:
            # Failure/timeout does not refund or mark TERMINAL.
            self.active = None
            self._task = None

    def active_path(self, name):
        c.require(self.active is not None, "D_execution_not_started")
        path = self.active["paths"][name]
        plain(path)
        return path

    def layout(self, params):
        from_paths = self.active["paths"]
        runtime = self.binding["runtime"]["layout"]
        out = {key: Path(value) for key, value in runtime.items()}
        user = from_paths["userdir"]
        out.update(user_data_path=user, strategies_path=user / "strategies",
            data_path=user / "data", backtest_results_path=user / "backtest_results",
            config_path=user / "config_quant_fabric_public.json",
            logs_path=from_paths["logs"], reports_path=from_paths["reports"])
        # Internal artifact preparation may point datadir into the verified D cache.
        if params.get("_prepared_research_input_artifact"):
            data = Path(params["data_path"])
            c.require(from_paths["artifact"] in data.parents, "artifact_data_outside_D_cache")
            plain(data)
            out["data_path"] = data
        return out

    def ensure_dirs(self, layout):
        for key in WRITE_KEYS:
            path = layout[key] if key != "config_path" else layout[key].parent
            c.require(any(root == path or root in path.parents for root in self.active["paths"].values()),
                      "D_layout_write_escape")
            plain(path)
            path.mkdir(parents=True, exist_ok=True)
            plain(path)
        # Never mkdir install_base/repo/venv on readonly C runtime.

    def child_environment(self, env=None):
        out = dict(os.environ if env is None else env)
        tmp, cache = str(self.active_path("temp")), str(self.active_path("cache"))
        out.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp, PYTHONDONTWRITEBYTECODE="1",
                   XDG_CACHE_HOME=cache, MPLCONFIGDIR=cache, NUMBA_CACHE_DIR=cache,
                   JOBLIB_TEMP_FOLDER=tmp)
        return out

    def outbox_dirs(self, kind):
        state = self.checkpoint.recovery()
        return [self.paths(task_id, record["request"]["input_sha256"])[kind + "_outbox"]
                for task_id, record in state["reservations"].items()]

    def outbox_for(self, task_id, kind, default):
        state = self.checkpoint.recovery()
        record = state["reservations"].get(task_id)
        if record is None:
            return default
        c.require(record["status"] in ("STARTED", "TERMINAL"), "D_outbox_without_started_reserve")
        path = self.paths(task_id, record["request"]["input_sha256"])[kind + "_outbox"]
        c.require(path.is_dir(), "D_outbox_missing_no_C_fallback")
        return path

    def observe_ack(self, payload, reply):
        """Called only AFTER the existing authenticated lifecycle.post_result."""
        state, _ = self.checkpoint.load()
        record = state["reservations"].get(payload["task_id"])
        if record is None or payload.get("status") != "success":
            return
        from qf_worker_lifecycle import require_result_ack
        require_result_ack(reply, payload)
        c.require(payload.get("claim_id") == record["claim_id"]
                  and payload.get("worker_generation") == record["generation"],
                  "D_ack_claim_changed")
        receipt = {"original_hub_ack_verified": True, "source": "original_lifecycle.post_result",
            "task_id": payload["task_id"], "claim_id": record["claim_id"],
            "worker_generation": record["generation"],
            "input_sha256": record["request"]["input_sha256"],
            "result_sha256": c.digest(payload), "result_status": "success",
            "finished_at": utc(), "reply_sha256": c.digest(reply)}
        self._task = payload
        try:
            self.checkpoint.save_success_ack(payload["task_id"], receipt)
        finally:
            self._task = None
        # The hash, never the result payload/lease_token, enters the checkpoint.

    def settle_before_release(self, task):
        """A failed/missing/deferred ACK or sample keeps storage occupied."""
        state, _ = self.checkpoint.load()
        record = state["reservations"].get(task["task_id"])
        if record is None or record.get("ack") is None:
            return {"storage_settled": False, "reason": "NO_PROVEN_SUCCESS_ACK"}
        if record["status"] == "TERMINAL":
            return {"storage_settled": True, "replay": True, "new_execution_permission": False}
        self._task = task
        try:
            receipt = decode(self.checkpoint.read(record["ack"]["path"]))
            c.require(c.digest(receipt) == record["ack"]["sha256"], "success_ack_hash_changed")
            with self._guard():
                sample = self._sample()
                state, _ = self.checkpoint.load()
                facts = self.owner.facts(task, sample, state)
                c.require(c.measurement_input(sample, self.scope, facts.get("current_fence"))
                          ["persistent_bytes"] is not None, "terminal_full_coherent_sample_required")
                self.checkpoint.accept_terminal(task["task_id"], receipt, sample)
            return {"storage_settled": True}
        except Exception:
            return {"storage_settled": False, "reason": "ACK_SAMPLE_OR_BOUNDARY_UNPROVEN"}
        finally:
            self._task = None

    def observe_original_boundary(self, task, boundary_at):
        """Existing consumer's 06:00 wake calls this; no new timer/scheduler."""
        self._task = task
        try:
            with self._guard():
                sample = self._sample()
                state, _ = self.checkpoint.load()
                facts = self.owner.facts(task, sample, state)
                c.require(facts["adopted_at"] == self.binding["adopted_at"], "adoption_reset_forbidden")
                window = c.v2.business_window(facts["at"], self.binding["adopted_at"])
                c.require(c.instant(boundary_at) == c.instant(window["start"]), "business_boundary_required")
                witness = c.boundary_witness(sample, self.scope, facts.get("current_fence"), boundary_at)
                return self.checkpoint.save_boundary(sample, witness)
        finally:
            self._task = None

    def tick_original_consumer(self):
        """One bounded near-06 probe in the existing idle Worker loop, no claim."""
        if self.active is not None or self.worker.config.get("current_task"):
            return {"status": "ORIGINAL_WORKER_BUSY_NO_NEW_OBSERVER"}
        at = utc()
        window = c.v2.business_window(at, self.binding["adopted_at"])
        offset = (c.instant(at) - c.instant(window["start"])).total_seconds()
        if not 0 <= offset < 120:
            return {"status": "OUTSIDE_NATURAL_06_WAKE"}
        prior = getattr(self, "_last_natural_probe", None)
        if prior is not None and (c.instant(at) - c.instant(prior)).total_seconds() < 60:
            return {"status": "BOUNDED_PROBE_BACKOFF"}
        self._last_natural_probe = at
        try:
            state, _ = self.checkpoint.load()
            observed = state.get("last_native_observation")
            if observed is not None and observed["window_start"] == window["start"]:
                if observed["qualification"] == "BOUNDARY_PROVEN":
                    return {"status": "NATURAL_BOUNDARY_ALREADY_PRESERVED"}
            with self.owner.observation_guard():
                sample = self._sample()
                facts = self.owner.observation_facts()
                witness = None
                try:
                    witness = c.boundary_witness(sample, self.scope, facts.get("current_fence"),
                                                 window["start"])
                except (ValueError, KeyError, TypeError):
                    pass
                return self.checkpoint.record_native_observation(
                    sample, window["start"], witness, self.owner.observation_guard)
        except Exception:
            return {"status": "FIRST_WINDOW_UNPROVEN", "reservation_unchanged": True,
                    "automatic_retry_of_research": False}


def bind_worker(worker, binding, binding_sha256, existing_owner):
    """Integration before polling, not a task-param dynamic import or dispatch."""
    c.require(not getattr(worker, "_research_d_io", None), "D_binding_already_installed")
    io = ResearchDIO(worker, binding, binding_sha256, existing_owner)
    worker._research_d_io = io
    worker.config["research_d_io_required"] = True
    return io
