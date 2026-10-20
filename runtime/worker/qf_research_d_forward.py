"""2026.9 task routing inside the original D owner/checkpoint lifecycle.

Legacy modules and all Cloud/native cost arithmetic remain byte-identical.
No admission is invented: the original complete-scope sampler, pending index,
source-backed allocated bounds, recovery reserve, claim and ACK still decide.
"""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path, PureWindowsPath

from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain
from qf_d_terminal_metadata import MetadataCheckpoint
from qf_research_d_io import ResearchDIO, d_path, within, input_identity
from qf_research_d_live import LiveResearchDIO

PROFILE="freqtrade-2026.9-staged-v1"
INSTALL_ID="e31076b6e307a26c14a7cf6df12bdfb4992a5f3aea2f8199a6219513cd0a1506"
ROUTE_FIELD="original_D_task_runtime_route_r2"


def derive_binding(old, plan, old_raw_sha256):
    c.require(c.scope_identity(old["scope"])==plan["base_scope_sha256"]
              and old["scope_sha256"]==plan["base_scope_sha256"],"forward_original_binding_scope")
    binding=deepcopy(old)
    binding.update(scope=deepcopy(plan["scope"]),scope_sha256=plan["scope_sha256"])
    binding["forward_scope"]={"schema":"original_D_forward_binding_r2",
        "old_binding_raw_sha256":old_raw_sha256,"old_binding_sha256":c.digest(old),
        "base_scope_sha256":plan["base_scope_sha256"],"scope_sha256":plan["scope_sha256"],
        "extension_sha256":plan["extension_sha256"],"original_adopted_at":old["adopted_at"],
        "runtime_profile":PROFILE,"candidate_request_identity":INSTALL_ID}
    # Same checkpoint path, all roots, prior runtime, dates and monetary fields.
    for key in old:
        if key not in ("scope","scope_sha256"):
            c.require(binding[key]==old[key],"forward_binding_history_changed")
    return binding


def readonly_route(worker, task_id):
    import qf_freqtrade_candidate_observation as observation
    import qf_freqtrade_runtime_binding as binding
    import qf_freqtrade_staged_upgrade as staged
    reads=observation._Reads()
    policy,request,receipt,contract,candidate,files=observation._package_inputs(worker,reads)
    observed=observation._candidate_observation(policy,request,receipt,contract,candidate,files,reads)
    state,_=reads.document(staged._local_path(str(candidate))/"state.json",1024**2,
                          expected=observed["ready_sha256"])
    route=binding.resolve_runtime_binding(PROFILE,policy=policy,request=request,receipt=receipt,
                                          ready_state=state,task_id=task_id)
    c.require(route["request_identity"]==INSTALL_ID,"forward_fixed_candidate_required")
    return route


def route_record(task_id, fingerprint):
    import qf_freqtrade_runtime_binding as binding
    return {"schema":ROUTE_FIELD,"runtime_profile":PROFILE,"request_identity":INSTALL_ID,
        "task_id":task_id,"input_sha256":fingerprint,
        "workspace":str(binding._workspace(INSTALL_ID,task_id))}


class RoutingCheckpoint(MetadataCheckpoint):
    def mark_started(self, task):
        # Add routing custody in the same original durable STARTED transaction.
        with self.owned() as boundary:
            state,head=self.load();record=state["reservations"][task]
            c.require(boundary["task_id"]==task and record["status"]=="RESERVED"
                and record["claim_id"]==boundary["claim_id"]
                and record["generation"]==boundary["generation"],"original_start_boundary_required")
            route=self.routing(task,record["request"]["input_sha256"])
            if route is not None:
                c.require(ROUTE_FIELD not in record,"forward_route_already_started")
                record[ROUTE_FIELD]=route
            record["status"]="STARTED"
            self.commit(state,head,boundary,"start:"+task)


class ForwardResearchDIO(LiveResearchDIO):
    def __init__(self, worker, binding, binding_sha256, owner, *, _filesystem=None):
        f=binding.get("forward_scope") or {}
        c.require(f.get("schema")=="original_D_forward_binding_r2"
            and f["scope_sha256"]==binding["scope_sha256"]
            and f["original_adopted_at"]==binding["adopted_at"]
            and f["runtime_profile"]==PROFILE and f["candidate_request_identity"]==INSTALL_ID,
            "forward_binding_required")
        self._selected_routes={}
        # Keep the qualified C/2026.8 recovery verifier and old source pins.
        # 2026.9 has its own original installed-candidate verifier below.
        super().__init__(worker,binding,binding_sha256,owner,_filesystem=_filesystem)
        state,_=self.checkpoint.load()
        transitions=state.get("scope_transitions") or []
        c.require(transitions and transitions[-1]["extension_sha256"]==f["extension_sha256"]
            and transitions[-1]["old_binding_sha256"]==f["old_binding_raw_sha256"]
            and transitions[-1]["original_adopted_at"]==binding["adopted_at"],
            "forward_committed_transition_required")
        c.require(not (self.checkpoint.path/"pending.json").exists(),"forward_pending_transition")
        self.checkpoint=RoutingCheckpoint(self.checkpoint.path,self.scope,self._guard)
        self.checkpoint.routing=self._routing

    def _routing(self, task_id, fingerprint):
        if task_id in self._selected_routes:
            return route_record(task_id,fingerprint)
        state,_=self.checkpoint.load()
        record=state["reservations"].get(task_id,{})
        route=record.get(ROUTE_FIELD)
        if route is not None:
            c.require(route==route_record(task_id,fingerprint),"forward_record_route_changed")
        return route

    def _sample(self):
        from qf_d_native_pages import NativePages
        from qf_d_paged_sampling import stage,current_sample
        if self._task is None:
            # Original idle boundary/ACK path may reuse only a recent complete
            # sample under a genuine fence spanning observation to this moment.
            # It cannot allocate new sampling writes without the original claim.
            from qf_research_d_io import utc
            sample=current_sample(self.checkpoint)
            context=getattr(self,"_settlement_context",None)
            if context is None:context=self._idle_context()
            fence=context.get("all_writer_fence")
            now=utc()
            c.require(0<=(c.instant(now)-c.instant(sample["observed_at"])).total_seconds()<=300
                and fence and fence.get("writers_closed_or_usn_flushed") is True
                and c.fence_covers(fence,self.scope,sample["started_at"],now),
                "forward_idle_fenced_sample_not_available")
            after=getattr(self,"_settlement_after",None)
            c.require(after is None or c.instant(sample["started_at"])>=c.instant(after),
                      "forward_post_ACK_sample_required")
            self.owner.note_sample(sample)
            return sample
        context=self._task.get("params",{}).get("D_storage_context") or {}
        sample=stage(self.checkpoint,NativePages(self.binding["temp_root"]),
            context.get("all_writer_fence"),
            control_allowance=self.forward_intent["maintenance_control_allocation_bytes"])
        self.owner.note_sample(sample)
        return sample

    def _idle_context(self):
        from qf_d_paged_sampling import FIELD
        state,_=self.checkpoint.load()
        meta=state.get(FIELD) or {}
        # Persist only original fence evidence from a claimed sampling call.
        # The old binding stays byte-identical; this is not a generated fence.
        fence=meta.get("sample_fence")
        return ({"all_writer_fence":deepcopy(fence)} if fence is not None
                else self.binding.get("idle_storage_context") or {})

    def _settle_metadata(self,task_id,context=None):
        state,_=self.checkpoint.load()
        record=state["reservations"].get(task_id)
        if record is None or record.get("ack") is None or record["status"]=="TERMINAL":
            return super()._settle_metadata(task_id,context)
        try:
            receipt=self.checkpoint.ack(record)
            after=receipt["finished_at"]
            c.instant(after)
        except (ValueError,KeyError,TypeError):
            return {"storage_settled":False,"reason":"ORIGINAL_ACK_TIME_UNPROVEN",
                    "metadata_reconciliation_available":True,"new_execution_permission":False}
        # The original metadata guard/ACK checks remain in the inherited path.
        # Context exists only for this synchronous settlement; no claim is minted.
        self._settlement_context=deepcopy(context if context is not None else self._idle_context())
        self._settlement_after=after
        try:
            return super()._settle_metadata(task_id,self._settlement_context)
        finally:
            del self._settlement_context
            del self._settlement_after

    def _validate_task(self, task):
        import qf_freqtrade_cost_consumer as cost
        p=task["params"]
        if not cost.requested(p):
            c.require(p.get("runtime_profile") is None,"explicit_profile_requires_native_cost_contract")
            return super()._validate_task(task)
        cost.validate_request(p)
        c.require(str(task["task_type"]).lower().replace("-","_") in {
            "freqtrade_min_backtest","freqtrade_structured_backtest","structured_backtest"},
            "forward_selected_branch_only")
        c.require(p.get("runtime_profile")==PROFILE and p.get("research_only") is True
            and p.get("live_forbidden") is True and p.get("dry_run_forbidden") is True
            and p.get("candidate_stage")=="discovery" and p.get("auto_download_missing_data") is False
            and isinstance(p.get("research_input_artifact"),dict),"forward_offline_research_only")
        forbidden=("install_path","venv_path","python_exe","user_data_path","data_path",
            "logs_path","reports_path","strategy_path","strategy_file","strategy_file_name",
            "strategy_file_url","strategy_url","strategy_file_content","strategy_file_base64",
            "strategy_file_content_base64","freqai_model_path","freqai_config_path",
            "config_path_override","config_override","runtime_binding","argv","runtime_records")
        c.require(not any(key in p for key in forbidden),"forward_task_path_override")
        c.require(not any(v for k,v in p.items() if k.startswith("freqai"))
            and not p.get("oos_timerange") and "initial_balance" in p
            and p.get("backtest_cache_policy","none")=="none"
            and type(p.get("timeout_seconds")) is int and 1<=p["timeout_seconds"]<=1800,
            "forward_bounded_cost_scope")
        self._selected_routes[task["task_id"]]=readonly_route(self.worker,task["task_id"])

    def paths(self, task_id, fingerprint):
        route=self._routing(task_id,fingerprint)
        if route is None:
            return super().paths(task_id,fingerprint)
        task=d_path(route["workspace"])
        key=c.digest({"task_id":task_id,"input_sha256":fingerprint})[:24]
        evidence=d_path(self.binding["evidence_root"])/key
        paths={"task":task,"userdir":task/"user_data","cache":task/"cache",
            "logs":task/"logs","reports":task/"reports","temp":task/"temp",
            "home":task/"home","roaming":task/"home/roaming","local":task/"home/local",
            "evidence":evidence,"artifact":d_path(self.binding["artifact_root"]),
            "evidence_outbox":evidence/"outbox/evidence","result_outbox":evidence/"outbox/results"}
        return {name:self.fs.check(within(str(path),self.scope["persistent_roots"]))
                for name,path in paths.items()}

    def layout(self, params):
        task_id=self.active["task_id"]
        if task_id not in self._selected_routes:
            return super().layout(params)
        route=self._selected_routes[task_id]
        layout={key:Path(value) for key,value in route["layout"].items()}
        if params.get("_prepared_research_input_artifact"):
            data=Path(params["data_path"])
            c.require(self.active["paths"]["artifact"] in data.parents,"artifact_data_outside_D_cache")
            plain(data);layout["data_path"]=data
        return layout

    @contextmanager
    def execution(self, task):
        try:
            # Original sample -> advisory -> reserve -> STARTED -> mkdir order.
            with super().execution(task) as decision:
                yield decision
        finally:
            self._selected_routes.pop(task["task_id"],None)


def prepare_cost(worker, task_id, params):
    """Before the FIRST cost workspace/request write, not just the CLI launch."""
    import qf_freqtrade_cost_consumer as cost
    io=getattr(worker,"_research_d_io",None)
    c.require(isinstance(io,ForwardResearchDIO) and io.active and io._task
        and io.active["task_id"]==io._task["task_id"]==task_id,"forward_cost_DIO_not_started")
    with io._guard():
        state,_=io.checkpoint.load()
        record=state["reservations"][task_id]
        expected=route_record(task_id,input_identity(io._task))
        c.require(record["status"]=="STARTED" and record.get(ROUTE_FIELD)==expected
            and record["claim_id"]==io._task["claim_id"]
            and record["generation"]==io._task["worker_generation"]
            and record["request"]["input_sha256"]==expected["input_sha256"]
            and io.active["decision"]["admission_allowed"] is True
            and io._task["params"]==params,"forward_original_started_custody_changed")
        selected=io._selected_routes[task_id]
        c.require(str(io.active_path("task"))==selected["workspace"]==expected["workspace"],
                  "forward_workspace_changed")
        # Cloud cost module is called unchanged, exactly once, under this same
        # original owner critical section and already durable reservation.
        plan=cost.prepare_producer(worker,task_id,params)
        c.require(all(plan["route"].get(k)==selected[k] for k in (
                "runtime_profile","task_id","request_identity","candidate_path","workspace","cwd","layout")),
            "forward_cost_route_mismatch")
        c.require(PureWindowsPath(str(plan["root"])).parent==PureWindowsPath(expected["workspace"]),
                  "forward_cost_root_mismatch")
        return plan
