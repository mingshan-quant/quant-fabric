"""Fixed L0 file adapter for the original loop's FT-venv child.

No scheduler/queue/network/trading. All large records stay under items/l0/.
The original parent owns .core-loop.lock; its child has a direct PID/birth
binding in the original small state pointer. Standalone use takes that lock.
Missing intent results reconcile; committed results replay without calculation.
"""
import importlib
import ast
import io
import json
import math
import ntpath
import os
from pathlib import Path, PurePosixPath
import sys
import time
from datetime import datetime, timezone

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import l0_vectorized_v1 as L
    import l0_refinement_v1 as R
else:
    from producer import l0_vectorized_v1 as L
    from producer import l0_refinement_v1 as R

VERSION = "R41-L0-file-adapter-v1"
BLOCK_SIZE = 32
MAX_FILE_BYTES = 16 * 1024**2
FT_LAUNCHER = r"C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe" if os.name == "nt" else sys.executable
PINS = {'supply_core.py': 'ee58b43e6667c1df1055a00fd830f9b04410fbf14dc0eb470da64f5b47c4460f', 'historical_research_v1.py': '997d6d1e0e5c0c20f313478822c31140cfdda9e7f3ffd75e84d37531f7cc2c09', 'throughput.py': '580d18f46d60185aa46c6ef4aef53d3f0161a4f7e6f96ac1f5dd25202ceb3707'}
LEGACY_71_RUN = "12b2dd539828c312f768488a039d53b7706b7b6712dab3d5c8aa65bb40607d97"
LEGACY_71_HEADER_SHA256 = "f923449c33d78d61c78c48a2b283a0433f01c3feab741cf4d483dab907a13515"
LEGACY_71_IDENTITY = {
    "version":"R41-L0-file-adapter-v1",
    "plan_sha256":"be71c524177bce9b576f3b9c3c5107dd79c93c95145fd284b9cc991374c04b2b",
    "inputs_sha256":"2c9daa411c4749a7c05b85ab4cfafac5d8c30d13b2f84c2fc135bbcded298da3",
    "selector_sha256":"31270ccb991e222bd2372b71b38d56ffa0b9aab1f0aa2c05875da27862d6c55e",
    "runtime_sources":{
        "supply_core.py":"735ebc4afc4e4119072eccf054e2b43cdd9b889d4a6fc89635012e2ffb0f2ee0",
        "historical_research_v1.py":"997d6d1e0e5c0c20f313478822c31140cfdda9e7f3ffd75e84d37531f7cc2c09",
        "throughput.py":"ddd64655a7a213cc793fea91f37e4b12a70f1d638608c6d7ca4937941a411b52"},
    "l0_sources":{
        "l0_vectorized_v1.py":"f4c048c190f1733661b01307e4c9cfa461d1791f661a803a98eb74d1a88e0f55",
        "l0_refinement_v1.py":"38d92572d10cab84f1c827ab64839140d4461bbbb90cb3081ebc5ed263130e11",
        "l0_run_files_v1.py":"916e589f4fd6350c54e4f6287dd1a61de6a9faff5cdace328e2e3212895f855e"},
    "block_size":32}
_S_FUNCTIONS={"canonical","digest","family","render","semantic_hash"}
_S_CONSTANTS={"DATA_NAMES","MAX_STATE","TEMPLATES","VERSION"}
_R_FUNCTIONS={"_hex","_policy","freeze_selector","native_identity","select_next"}
_R_CONSTANTS={"EXECUTABLE_PAIR","HEX","MAX_STATE","VERSION"}
_SCIENCE_S="8a80c1c1229201527c4d4ee827250d038cf7d42f68f02917850d636e7f4d9510"
_SCIENCE_R="0979226f2213d0b010edcc95798c09cb1dcf34bf8ddb7f1c05b9563c73e60416"


def _path(base, relative):
    if type(relative) is not str or not relative or "\\" in relative or ":" in relative:
        raise ValueError("l0_fixed_relative_path")
    parts = PurePosixPath(relative)
    if parts.is_absolute() or any(p in ("..", ".", "") for p in relative.split("/")):
        raise ValueError("l0_fixed_relative_path")
    base = Path(base).absolute(); path = base / relative
    if not path.resolve().is_relative_to(base.resolve()):
        raise ValueError("l0_path_escape")
    for item in [path, *path.parents]:
        if item.is_symlink(): raise ValueError("l0_symlink")
        if item == base: break
    return path


def _file(path, maximum=50_000):
    path = Path(path); st = path.lstat()
    if path.is_symlink() or not path.is_file() or st.st_nlink != 1 or not 0 < st.st_size <= maximum:
        raise ValueError("l0_file_bound_or_kind")
    raw = path.read_bytes()
    if len(raw) != st.st_size or path.stat().st_mtime_ns != st.st_mtime_ns:
        raise ValueError("l0_source_changed")
    return raw


def _decode(raw):
    def pairs(rows):
        result = {}
        for key, value in rows:
            if key in result: raise ValueError("l0_duplicate_json_key")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs)


def _json(path):return _decode(_file(path))


def load_native(root):
    """Fixed installed modules only; refuse an incompatible already-loaded name.

    A forward Core release must update these pins under Main's normal release
    review. A caller-supplied module/path/key never overrides them.
    """
    directory = Path(root) / "producer"
    for name, pin in PINS.items():
        source = _path(directory, name)
        if L._hash(_file(source)) != pin: raise ValueError("l0_runtime_source_pin:" + name)
        module = sys.modules.get(Path(name).stem)
        if module is not None and Path(module.__file__).resolve() != source.resolve():
            raise ValueError("l0_existing_module_conflict")
    sys.path.insert(0, str(directory))
    return tuple(importlib.import_module(Path(name).stem) for name in PINS)


def manifest(value, plan):
    body = L._plan(plan)
    if (type(value) is not dict or set(value) != {"schema_version", "plan_sha256", "source_kind", "as_of_ms", "data"}
            or value["schema_version"] != 1 or type(value["schema_version"]) is not int
            or value["plan_sha256"] != plan["plan_sha256"] or value["source_kind"] != body["mode"]
            or type(value["as_of_ms"]) is not int or type(value["data"]) is not dict
            or set(value["data"]) != set(L.PAIRS)):
        raise ValueError("l0_input_manifest_scope")
    for pair, entry in value["data"].items():
        if (type(entry) is not dict or set(entry) != {"storage", "path", "format", "bytes", "sha256"}
                or entry["storage"] not in {"QF_THIN_DATA", "FT_USERDATA"}
                or entry["format"] not in {"JSON", "FEATHER"} or not R._hex(entry["sha256"])
                or type(entry["bytes"]) is not int or not 0 < entry["bytes"] <= MAX_FILE_BYTES):
            raise ValueError("l0_input_manifest_entry")
        suffix = ".json" if entry["format"] == "JSON" else ".feather"
        expected = pair.split("/")[0] + "_USDT_USDT-1h-futures" + suffix
        if PurePosixPath(entry["path"]).name != expected:
            raise ValueError("l0_ohlcv_filename_binding")
    return value


def _ft_data_root(root):
    configured = os.environ.get("QF_THIN_DATA_DIR")
    if configured:
        path = Path(configured)
        if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir():
            raise ValueError("l0_explicit_data_root")
        return path
    if os.name == "nt" or os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1":
        # Historical source_ref identity on a non-executing reader; the real
        # Linux factory always has LOCAL_RESEARCH_ONLY=1 and needs explicit data.
        return Path(root).parent/"quant-fabric/userdata/data"
    raise ValueError("l0_explicit_data_root_required")


def read_inputs(root, plan, inputs, *, admit):
    inputs = manifest(inputs, plan); body = L._plan(plan); result = {}; receipts = {}
    start = body["start_ms"] - body["warmup_bars"] * L.HOUR_MS
    for pair, entry in inputs["data"].items():
        if admit() is not True: raise BlockingIOError("l0_resource_wait_before_input")
        base = Path(root) / "data" if entry["storage"] == "QF_THIN_DATA" else _ft_data_root(root)
        path = _path(base, entry["path"]); raw = _file(path, MAX_FILE_BYTES)
        if len(raw) != entry["bytes"] or L._hash(raw) != entry["sha256"]:
            raise ValueError("l0_original_data_pin")
        if entry["format"] == "JSON":
            original = json.loads(raw)
            if type(original) is not list: raise ValueError("l0_original_json_rows")
            rows = []
            for row in original:
                if type(row) is not list or len(row) not in (6, 12) or type(row[0]) is not int:
                    raise ValueError("l0_original_json_schema")
                if start <= row[0] < body["end_ms"]: rows.append(row[:6])
        else:
            try:
                import pandas as pd
                frame = pd.read_feather(io.BytesIO(raw), columns=["date", "open", "high", "low", "close", "volume"])
            except ImportError as exc:
                raise RuntimeError("l0_feather_dependency_missing_no_install") from exc
            date = pd.to_datetime(frame["date"], utc=True, errors="raise")
            rows = []
            for i, stamp in enumerate(date):
                ms = int(stamp.value // 1_000_000)
                if start <= ms < body["end_ms"]:
                    rows.append([ms] + [float(frame.iloc[i][k]) for k in ("open", "high", "low", "close", "volume")])
        # Read back full raw hash after selection; do not bind a changed source.
        if L._hash(_file(path, MAX_FILE_BYTES)) != entry["sha256"]:
            raise ValueError("l0_original_data_changed_during_read")
        selected = L._raw(rows)
        result[pair] = L.input_rows(selected, pair=pair, source_kind=inputs["source_kind"],
            source_ref=str(path), as_of_ms=inputs["as_of_ms"])
        receipts[pair] = {"original_file_sha256": entry["sha256"], "original_file_bytes": entry["bytes"],
                          "selected_json_sha256": result[pair].raw_sha256, "selected_rows": len(rows),
                          "selection_start_ms": start, "selection_end_ms": body["end_ms"]}
    return result, receipts


def experiment(plan, inputs, policy):
    manifest(inputs, plan); R._policy(policy)
    # A direct CLI is __main__, while the parent imports producer.*. Identity
    # keys are filenames, never interpreter-dependent module names.
    local_sources = {Path(module.__file__).name: L._hash(_file(Path(module.__file__))) for module in (L, R)}
    local_sources[Path(__file__).name] = L._hash(_file(Path(__file__)))
    body = {"version": VERSION, "plan_sha256": plan["plan_sha256"],
            "inputs_sha256": L._hash(inputs), "selector_sha256": policy["policy_sha256"],
            "runtime_sources": PINS, "l0_sources": local_sources, "block_size": BLOCK_SIZE}
    return {"run_id": L._hash(body), "identity": body}


def _science_ast(source,functions,constants):
    nodes=[];found_functions=set();found_constants=set()
    for node in ast.parse(source).body:
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in functions:
            if node.name in found_functions:raise ValueError("l0_science_duplicate_definition")
            found_functions.add(node.name);nodes.append(node)
        elif isinstance(node,ast.Assign):
            names={target.id for target in node.targets if isinstance(target,ast.Name)}&constants
            if names:
                if names&found_constants:raise ValueError("l0_science_duplicate_definition")
                found_constants.update(names);nodes.append(node)
    if found_functions!=functions or found_constants!=constants:raise ValueError("l0_science_definition_missing")
    def normalize(value):
        if isinstance(value,ast.AST):
            return {"node":type(value).__name__,"fields":{key:normalize(item)
                for key,item in ast.iter_fields(value) if key!="type_params" or item}}
        if isinstance(value,list):return [normalize(item) for item in value]
        return value
    return L._hash(normalize(ast.Module(body=nodes,type_ignores=[])))


def _legacy_science(root):
    """Storage-only changes cannot silently alter old numeric/native meaning."""
    source=_file(_path(root,"producer/supply_core.py"))
    if L._hash(source)!=PINS["supply_core.py"] or _science_ast(source,_S_FUNCTIONS,_S_CONSTANTS)!=_SCIENCE_S:
        raise ValueError("l0_legacy_native_mapping_changed")
    for name in ("historical_research_v1.py","throughput.py"):
        if L._hash(_file(_path(root,"producer/"+name)))!=LEGACY_71_IDENTITY["runtime_sources"][name]:
            raise ValueError("l0_legacy_native_dependency_changed")
    if L._hash(_file(Path(L.__file__)))!=LEGACY_71_IDENTITY["l0_sources"]["l0_vectorized_v1.py"]:
        raise ValueError("l0_legacy_numeric_source_changed")
    if _science_ast(_file(Path(R.__file__)),_R_FUNCTIONS,_R_CONSTANTS)!=_SCIENCE_R:
        raise ValueError("l0_legacy_selector_or_mapping_changed")


def legacy_header(root,run_id,*,plan=None,inputs=None,selector=None):
    """Only the exact frozen71 scientific request, never an arbitrary old tuple."""
    if run_id!=LEGACY_71_RUN:raise ValueError("l0_legacy_run_not_allowed")
    raw=_file(_path(root,"items/l0/"+run_id+"/RUN.json"));header=_decode(raw)
    if (L._hash(raw)!=LEGACY_71_HEADER_SHA256 or type(header) is not dict
        or set(header)!={"run_id","identity","plan","inputs","selector"}
        or header["run_id"]!=run_id or header["identity"]!=LEGACY_71_IDENTITY
        or L._hash(header["identity"])!=run_id):raise ValueError("l0_legacy_header_not_allowed")
    L._plan(header["plan"]);manifest(header["inputs"],header["plan"]);R._policy(header["selector"])
    for key,value in (("plan",plan),("inputs",inputs),("selector",selector)):
        if value is not None and L._raw(header[key])!=L._raw(value):
            raise ValueError("l0_legacy_scientific_request_changed")
    _legacy_science(root)
    return header


def legacy_binding(root,run_id):
    prefix="freeze/l0/"+run_id+"/"
    args=[str(_path(root,"producer/l0_run_files_v1.py")),"--root",str(Path(root)),
        "--plan",prefix+"plan.json","--inputs",prefix+"inputs.json","--selector",prefix+"selector.json","--delegated"]
    return L._hash({"argv":args,"python":FT_LAUNCHER,
        "input_binding":{"kind":"R41-original-loop-L0-v1","run_id":run_id},
        "auxiliary_limits":{"wall_seconds":300,"cpu_seconds":400}})


def _legacy_exit(root,run_id,proof,supply):
    if (type(proof) is not dict or proof.get("run_id")!=run_id
        or proof.get("state") not in {"COMPLETE","NATIVE_PLAN_ACTIVE","WAIT_L0_SCOPE_EXHAUSTED"}
        or not R._hex(proof.get("summary_sha256")) or not R._hex(proof.get("execution_sha256"))
        or supply is None):raise ValueError("l0_legacy_completed_proof_required")
    directory=_path(root,"items/l0/"+run_id)
    raw=_file(directory/"l0.execution.json");receipt=_decode(raw)
    if L._hash(raw)!=proof["execution_sha256"] or L._hash(_file(directory/"SUMMARY.json"))!=proof["summary_sha256"]:
        raise ValueError("l0_legacy_completed_proof_hash")
    result=receipt.get("result",{})
    if (receipt.get("binding")!=legacy_binding(root,run_id) or receipt.get("status")!="EXITED"
        or type(result.get("exit_code")) is not int or result["exit_code"]!=0
        or result.get("timed_out") is not False or result.get("resource_stop","UNKNOWN") is not None
        or type(receipt.get("pid")) is not int or receipt["pid"]<=0 or not _birth(receipt.get("born"))
        or supply.process_alive(receipt["pid"],receipt["born"]) is not False):
        raise ValueError("l0_legacy_exit_not_confirmed")


def completed_legacy(root,run_id,*,plan,inputs,selector,proof,supply):
    legacy_header(root,run_id,plan=plan,inputs=inputs,selector=selector)
    _legacy_exit(root,run_id,proof,supply)
    # Exhaust every block now, before a parent changes its pointer or reserves.
    for _ in result_rows(root,run_id,legacy_proof=proof,supply=supply):pass
    return run_id


def _pointer(root, supply, run_id, **updates):
    with supply.lock(Path(root)/"state/.core-write.lock"):
        state = supply.load(Path(root)/"state/continuation.json", {})
        old = state.get("l0_refinement", {})
        if old and old.get("run_id") != run_id and old.get("state") not in {"COMPLETE", "PROPOSAL_READY"}:
            raise ValueError("l0_other_run_unresolved")
        pointer = dict(old) if old.get("run_id") == run_id else {"run_id": run_id}
        pointer.update(updates); state["l0_refinement"] = pointer
        if len(L._raw(pointer)) > 2048: raise ValueError("l0_pointer_bound")
        R.check_state_bound(state,root=root); supply.save_state(root, state)


def _admission_state(root, supply):
    state = supply.load(Path(root)/"state/continuation.json", {})
    if supply.control(root).get("pause_new") is not False:
        raise BlockingIOError("l0_original_pause_new")
    namespace = state.get("supply")
    if type(namespace) is not dict or type(namespace.get("jobs")) is not list:
        raise ValueError("l0_original_job_ledger_unknown")
    if namespace.get("pending_batch"):
        raise BlockingIOError("l0_original_batch_intent_pending")
    for job in namespace["jobs"]:
        if (type(job) is not dict or job.get("status") not in
                {"RESERVED", "RESULT_READY", "PACKAGED", "FAILED", "WAIT_HISTORY_BUDGET"}
                or job.get("history_stage_reservation")):
            raise BlockingIOError("l0_original_work_unresolved_no_recompute")
    if state.get("input_update", {}).get("state") in {
            "DOWNLOAD_STARTING", "DOWNLOAD_RUNNING", "DOWNLOAD_RECONCILE_REQUIRED"}:
        raise BlockingIOError("l0_original_input_unresolved")
    R.check_state_bound(state,root=root)
    return True


def admission(root, supply):
    """Original task-boundary safety only; no reservation/refund/new authority."""
    with supply.lock(Path(root)/"state/.core-write.lock"):
        return _admission_state(root, supply)


def _birth(value):
    return type(value) in (int,float) and math.isfinite(value) and value>0


def _executable(value):
    if os.name != "nt":
        return type(value) is str and Path(value).is_absolute() and Path(value).is_file() and not Path(value).is_symlink()
    return (type(value) is str and len(value)<=1024 and ntpath.isabs(value)
        and len(ntpath.splitdrive(value)[0])==2 and ntpath.splitdrive(value)[0][1]==":"
        and value.lower().endswith(".exe"))


def _same_executable(a,b):
    # Preserves the adopted C->D junction's actual file identity; no string-only
    # normalization or basename acceptance grants an arbitrary interpreter.
    try:return os.path.samefile(a,b) is True
    except (OSError,ValueError,TypeError):return False


def _process_snapshot(pid):
    import psutil
    process=psutil.Process(pid)
    if process.status() in ("zombie","dead"):raise ValueError("l0_delegation_process_dead")
    return {"pid":process.pid,"born":process.create_time(),"ppid":process.ppid(),"exe":process.exe()}


class _ParentPending(Exception):pass


def _authority(pointer):
    return {k:pointer.get(k) for k in ("run_id","parent_pid","parent_born","state",
        "execution_receipt","runtime_identity")}


def _parent_once(root,supply,run_id):
    pointer=supply.load(Path(root)/"state/continuation.json",{}).get("l0_refinement",{})
    owner_pid,owner_born=pointer.get("parent_pid"),pointer.get("parent_born")
    if (pointer.get("run_id")!=run_id or pointer.get("state")!="CHILD_STARTING"
        or type(owner_pid) is not int or owner_pid<=0 or not _birth(owner_born)):
        raise ValueError("l0_original_parent_delegation_unknown")
    target=pointer.get("execution_receipt")
    identities=pointer.get("runtime_identity")
    if target is None or identities is None:raise _ParentPending()
    if (type(target) is not dict or set(target)!={"relative","binding","sha256"}
        or target.get("relative")!="items/l0/"+run_id+"/l0.execution.json"
        or not R._hex(target.get("binding"))):
        raise ValueError("l0_execution_receipt_binding")
    if (type(identities) is not dict or set(identities)!={"owner_executable","launcher_executable","base_executable"}
        or any(not _executable(value) for value in identities.values())
        or not _same_executable(identities["launcher_executable"],FT_LAUNCHER)
        or not _same_executable(sys.executable,FT_LAUNCHER)):
        raise ValueError("l0_ft_interpreter_identity")
    if target["sha256"] is None:raise _ParentPending()
    if not R._hex(target["sha256"]):raise ValueError("l0_execution_receipt_hash")
    path=_path(root,target["relative"])
    try:raw=_file(path)
    except FileNotFoundError:raise _ParentPending()
    if L._hash(raw)!=target["sha256"]:raise ValueError("l0_execution_receipt_hash")
    receipt=_decode(raw)
    if L._hash(_file(path))!=target["sha256"]:raise ValueError("l0_execution_receipt_changed")
    if receipt.get("binding")!=target["binding"]:raise ValueError("l0_execution_receipt_binding")
    if receipt.get("status")=="STARTING":raise _ParentPending()
    fresh_pid,fresh_born=receipt.get("pid"),receipt.get("born")
    if (receipt.get("status")!="RUNNING" or type(fresh_pid) is not int or fresh_pid<=0
        or fresh_pid==owner_pid or not _birth(fresh_born)):
        raise ValueError("l0_execution_receipt_not_fresh_running")
    try:
        started=datetime.fromisoformat(receipt["started_at"].replace("Z","+00:00"))
        if started.tzinfo is None or started.utcoffset()!=timezone.utc.utcoffset(started):raise ValueError()
        started_epoch=started.timestamp()
    except (KeyError,ValueError,TypeError,AttributeError):raise ValueError("l0_execution_started_at_unknown")
    if fresh_born<started_epoch-.01 or owner_born>fresh_born+.01:
        raise ValueError("l0_execution_birth_order")
    this_pid=os.getpid()
    if this_pid==owner_pid:raise ValueError("l0_owner_cannot_be_child")
    observed={pid:_process_snapshot(pid) for pid in {owner_pid,fresh_pid,this_pid}}
    owner,fresh,this=[observed[pid] for pid in (owner_pid,fresh_pid,this_pid)]
    for pid,born in ((owner_pid,owner_born),(fresh_pid,fresh_born),(this_pid,this["born"])):
        current=observed[pid]
        if (current.get("pid")!=pid or not _birth(current.get("born")) or abs(current["born"]-born)>=.01
            or supply.process_alive(pid,born) is not True):
            raise ValueError("l0_delegation_birth_unconfirmed")
    if not _same_executable(owner["exe"],identities["owner_executable"]):
        raise ValueError("l0_delegation_owner_path")
    if this_pid==fresh_pid:
        if this["ppid"]!=owner_pid or not any(_same_executable(this["exe"],identities[key])
            for key in ("launcher_executable","base_executable")):
            raise ValueError("l0_delegation_direct_chain")
    elif (this["ppid"]!=fresh_pid or fresh["ppid"]!=owner_pid
        or not _same_executable(fresh["exe"],identities["launcher_executable"])
        or not _same_executable(this["exe"],identities["base_executable"])
        or this["born"]<fresh_born-.01):
        raise ValueError("l0_delegation_wrapper_chain")
    # Detect PID recycling, reparenting, changed identity or a changed permit
    # during the read. Only these finite observed PIDs are queried, never an
    # arbitrary ancestor search or an arbitrary process-control API.
    for pid,first in observed.items():
        after=_process_snapshot(pid)
        if (after.get("pid")!=pid or after.get("ppid")!=first["ppid"]
            or not _birth(after.get("born")) or abs(after["born"]-first["born"])>=.01
            or not _same_executable(after.get("exe"),first["exe"])):
            raise ValueError("l0_delegation_chain_changed")
    latest=supply.load(Path(root)/"state/continuation.json",{}).get("l0_refinement",{})
    if _authority(latest)!=_authority(pointer):raise ValueError("l0_delegation_permit_changed")
    return _admission_state(root,supply)


def verify_parent(root,supply,run_id):
    deadline=time.monotonic()+2
    for _ in range(41):
        try:return _parent_once(root,supply,run_id)
        except _ParentPending:
            if time.monotonic()>=deadline:break
            time.sleep(.05)
    raise ValueError("l0_parent_spawn_receipt_not_ready")


class ResourceGuard:
    """Existing full guard <=5s old, with nonblocking current pressure checks.

    This does not replace the parent's actual process-tree Job/CPU/wall limits.
    Missing psutil is a precise existing guard failure, never an install request.
    """
    def __init__(self, root, throughput, clock=time.monotonic):
        self.root, self.throughput, self.clock = root, throughput, clock
        self.expires, self.last = 0, None

    def __call__(self):
        stamp = self.clock()
        if self.last is None or stamp >= self.expires:
            self.last = self.throughput.guard(self.root); self.expires = stamp + 5
        if self.last.get("ok") is not True: return False
        try:
            import psutil
            memory, disk = psutil.virtual_memory(), psutil.disk_usage(str(self.root))
            freq = psutil.cpu_freq()
            current = dict(self.last, cpu_pct=psutil.cpu_percent(interval=None),
                memory_available_fraction=memory.available/memory.total,
                disk_free_bytes=disk.free, disk_total_bytes=disk.total,
                frequency_mhz=freq.current if freq else "UNKNOWN",
                frequency_max_mhz=freq.max if freq and freq.max > 0 else "UNKNOWN")
            return self.throughput.decide(current, self.last,
                self.last["requested_level"]).get("ok") is True
        except (ImportError, OSError, AttributeError, TypeError, ValueError, ZeroDivisionError):
            return False


def run_files(root, plan, inputs, policy, *, supply, history, admit, state_owner="SELF"):
    """Called ONLY by standalone original-lock owner or verified direct child.

    No jobs/charges are removed. Core's actual state size remains checked before
    every small-pointer replace. Completed D blocks are the scientific records.
    """
    root = Path(root)
    prior=_path(root,"items/l0/"+LEGACY_71_RUN+"/RUN.json")
    if prior.exists():
        old=legacy_header(root,LEGACY_71_RUN)
        if all(L._raw(old[key])==L._raw(value) for key,value in (("plan",plan),("inputs",inputs),("selector",policy))):
            raise ValueError("l0_legacy_run_read_only_no_recompute")
    exp = experiment(plan, inputs, policy); run_id = exp["run_id"]
    if state_owner not in {"SELF", "PARENT"}: raise ValueError("l0_state_owner")
    def check():
        return verify_parent(root, supply, run_id) if state_owner == "PARENT" else admission(root, supply)
    def update(**value):
        if state_owner == "SELF": _pointer(root, supply, run_id, **value)
    check(); update(state="INPUT_CHECK")
    directory = _path(root, "items/l0/" + run_id); directory.mkdir(parents=True, exist_ok=True)
    header = {**exp, "plan": plan, "inputs": inputs, "selector": policy}
    supply.exclusive(directory/"RUN.json", L._raw(header)+b"\n")
    try:
        sources, source_receipts = read_inputs(root, plan, inputs, admit=admit)
    except BlockingIOError as exc:
        if str(exc) != "l0_resource_wait_before_input": raise
        update(state="WAIT_RESOURCE", processed=0, phase="INPUT")
        return {"state": "WAIT_RESOURCE", "run_id": run_id, "processed": 0, "phase": "INPUT"}
    supply.exclusive(directory/"DATA_RECEIPT.json", L._raw(source_receipts)+b"\n")
    body = L._plan(plan); cache = {}; index = 0; processed = 0; chain = L._hash(header)
    import numpy as np  # FT child only; never imported by prepare/select/UV loop.
    for pair in L.PAIRS:
        source = sources[pair]; stream = (row for row in L.candidates(plan) if row["pair"] == pair)
        features = values = mask = None
        while True:
            chunk = list(__import__("itertools").islice(stream, BLOCK_SIZE))
            if not chunk: break
            intent = {"run_id": run_id, "block_index": index, "previous_sha256": chain,
                      "candidate_ids": [r["candidate_id"] for r in chunk]}
            intent_path = directory / ("block-%05d.intent.json" % index)
            result_path = directory / ("block-%05d.result.json" % index)
            if result_path.exists():
                stored = _json(result_path)
                if (_json(intent_path) != intent or stored.get("intent_sha256") != L._hash(intent)
                        or stored.get("result_sha256") != L._hash(stored.get("result"))
                        or [r.get("candidate_id") for r in stored["result"]["results"]] != intent["candidate_ids"]):
                    raise ValueError("l0_committed_block_binding")
                chain = stored["result_sha256"]
            else:
                if intent_path.exists():
                    update(state="RECONCILE_REQUIRED", block_index=index,
                           reason="block_intent_without_result_no_recompute")
                    raise ValueError("l0_unknown_block_exit_no_recompute")
                if admit() is not True:
                    update(state="WAIT_RESOURCE", processed=processed, block_index=index)
                    return {"state": "WAIT_RESOURCE", "run_id": run_id, "processed": processed}
                check()
                if features is None:
                    n = len(source.timestamps)
                    estimate = n * (240 * 8 + BLOCK_SIZE * 24) + 1_048_576
                    if estimate > L.DEFAULT_WORKSPACE: raise ValueError("l0_workspace_budget_before_allocation")
                    stamps = np.asarray(source.timestamps, dtype=np.int64)
                    if (n <= body["warmup_bars"] or stamps[0] != body["start_ms"]-body["warmup_bars"]*L.HOUR_MS
                            or stamps[-1]+L.HOUR_MS != body["end_ms"]):
                        raise ValueError("l0_exact_frozen_window")
                    values = np.asarray(source.values, dtype=np.float64)
                    try:
                        with np.errstate(over="raise", invalid="raise", divide="raise"):
                            features = L._features(np, values)
                    except FloatingPointError as exc:
                        raise ValueError("l0_derived_numeric_overflow") from exc
                    mask = (stamps >= body["start_ms"]) & (stamps < body["end_ms"])
                update(state="COMPUTING", block_index=index,
                       processed=processed, previous_sha256=chain)
                supply.exclusive(intent_path, L._raw(intent)+b"\n")
                result = next(L._block(np, plan, body, source, features, mask, chunk, processed, estimate, None))
                for row in result["results"]:
                    row.update(R.native_identity(row, supply=supply, history=history, cache=cache))
                wrapped = {"intent_sha256": L._hash(intent), "result": result, "result_sha256": L._hash(result)}
                encoded = L._raw(wrapped)+b"\n"
                if len(encoded) > 50_000: raise ValueError("l0_block_file_bound_no_truncation")
                supply.exclusive(result_path, encoded); chain = wrapped["result_sha256"]
            processed += len(chunk); index += 1
            update(state="BLOCK_COMMITTED", processed=processed,
                   completed_blocks=index, last_result_sha256=chain)
        del features, values, mask
    summary = {"schema_version": 1, "run_id": run_id, "state": "COMPLETE_L0_NOT_NATIVE_RESEARCH",
               "plan_sha256": plan["plan_sha256"], "selector_sha256": policy["policy_sha256"],
               "inputs_sha256": L._hash(inputs), "source_kind": body["mode"],
               "candidate_count": processed, "block_count": index, "last_result_sha256": chain,
               "native_research_runs": 0, "qualification": "NOT_GRANTED", "data_receipts": source_receipts}
    if processed != body["candidate_limit"]: raise ValueError("l0_incomplete_stream")
    supply.exclusive(directory/"SUMMARY.json", L._raw(summary)+b"\n")
    update(state="COMPLETE", processed=processed, completed_blocks=index,
           summary_sha256=L._hash(summary), relative="items/l0/"+run_id+"/SUMMARY.json")
    return summary


def result_rows(root, run_id, *, legacy_proof=None, supply=None):
    if not R._hex(run_id): raise ValueError("l0_run_identity")
    directory = _path(root, "items/l0/"+run_id); header = _json(directory/"RUN.json"); summary = _json(directory/"SUMMARY.json")
    if run_id==LEGACY_71_RUN:
        legacy_header(root,run_id)
        _legacy_exit(root,run_id,legacy_proof,supply)
        expected={"run_id":run_id,"identity":LEGACY_71_IDENTITY}
    else:
        expected = experiment(header["plan"],header["inputs"],header["selector"])
    body = L._plan(header["plan"])
    expected_blocks = sum((sum(row["pair"] == pair for row in L.candidates(header["plan"])) + BLOCK_SIZE-1)//BLOCK_SIZE for pair in L.PAIRS)
    if (header.get("run_id") != run_id or summary.get("run_id") != run_id
            or {k:header[k] for k in ("run_id","identity")} != expected
            or type(summary.get("block_count")) is not int or summary["block_count"] != expected_blocks
            or type(summary.get("candidate_count")) is not int or summary["candidate_count"] != body["candidate_limit"]
            or summary.get("source_kind") != body["mode"]
            or summary.get("state") != "COMPLETE_L0_NOT_NATIVE_RESEARCH"
            or summary.get("plan_sha256") != header["plan"]["plan_sha256"]
            or summary.get("inputs_sha256") != L._hash(header["inputs"])
            or summary.get("selector_sha256") != header["selector"]["policy_sha256"]):
        raise ValueError("l0_summary_identity")
    wanted={"block-%05d"%i for i in range(expected_blocks)}
    if ({p.name[:-12] for p in directory.glob("block-*.intent.json")}!=wanted
        or {p.name[:-12] for p in directory.glob("block-*.result.json")}!=wanted):
        raise ValueError("l0_complete_block_set_identity")
    receipts=summary.get("data_receipts")
    if type(receipts) is not dict or set(receipts)!=set(L.PAIRS):raise ValueError("l0_complete_data_receipts")
    for pair,data in receipts.items():
        source=header["inputs"]["data"][pair]
        if (type(data) is not dict or data.get("original_file_sha256")!=source["sha256"]
            or data.get("original_file_bytes")!=source["bytes"] or not R._hex(data.get("selected_json_sha256"))
            or data.get("selected_rows")!=(body["end_ms"]-body["start_ms"])//L.HOUR_MS+body["warmup_bars"]
            or data.get("selection_start_ms")!=body["start_ms"]-body["warmup_bars"]*L.HOUR_MS
            or data.get("selection_end_ms")!=body["end_ms"]):raise ValueError("l0_complete_data_receipts")
    import itertools
    expected_chunks=[]
    for pair in L.PAIRS:
        source=(row for row in L.candidates(header["plan"]) if row["pair"]==pair)
        while True:
            chunk=list(itertools.islice(source,BLOCK_SIZE))
            if not chunk:break
            expected_chunks.append(chunk)
    chain, count = L._hash(header), 0
    for index in range(summary["block_count"]):
        intent = _json(directory/("block-%05d.intent.json"%index)); result = _json(directory/("block-%05d.result.json"%index))
        chunk=expected_chunks[index]
        expected_intent={"run_id":run_id,"block_index":index,"previous_sha256":chain,
            "candidate_ids":[row["candidate_id"] for row in chunk]}
        if (intent!=expected_intent
                or result.get("intent_sha256") != L._hash(intent) or result.get("result_sha256") != L._hash(result.get("result"))):
            raise ValueError("l0_block_chain_identity")
        block=result["result"];rows = block["results"]
        if [r["candidate_id"] for r in rows] != intent["candidate_ids"]: raise ValueError("l0_block_candidate_identity")
        pair=chunk[0]["pair"];data=header["inputs"]["data"][pair]
        base=Path(root)/"data" if data["storage"]=="QF_THIN_DATA" else _ft_data_root(root)
        if (block.get("state")!="L0_BLOCK_CALCULATED" or block.get("plan_sha256")!=header["plan"]["plan_sha256"]
            or block.get("source_kind")!=body["mode"] or block.get("processed_before_block")!=count
            or block.get("raw_source_sha256")!=receipts[pair]["selected_json_sha256"]
            or block.get("source_ref")!=str(_path(base,data["path"]))
            or block.get("evaluation_bars")!=(body["end_ms"]-body["start_ms"])//L.HOUR_MS):
            raise ValueError("l0_block_data_binding")
        for expected_row,row in zip(chunk,rows):
            if (any(row.get(key)!=value for key,value in expected_row.items())
                or any(type(row.get(key)) is not int or not 0<=row[key]<=block["evaluation_bars"]
                    for key in ("entry_signal_bars","exit_signal_bars"))):raise ValueError("l0_result_row_identity")
        yield from rows; count += len(rows); chain = result["result_sha256"]
    if count != summary["candidate_count"] or chain != summary["last_result_sha256"]:
        raise ValueError("l0_complete_chain_identity")


def main():
    import argparse
    parser = argparse.ArgumentParser(); parser.add_argument("--root", required=True)
    parser.add_argument("--plan", required=True); parser.add_argument("--inputs", required=True)
    parser.add_argument("--selector", required=True); parser.add_argument("--delegated", action="store_true")
    parser.add_argument("--identity-only", action="store_true")
    args = parser.parse_args(); root = Path(args.root).absolute()
    plan, inputs, policy = [_json(_path(root, name)) for name in (args.plan, args.inputs, args.selector)]
    exp = experiment(plan, inputs, policy)
    if args.identity_only:
        return {"state":"L0_IDENTITY_ONLY_NOT_RUN", "run_id":exp["run_id"]}
    supply, history, throughput = load_native(root)
    if args.delegated:
        verify_parent(root, supply, exp["run_id"])
        return run_files(root, plan, inputs, policy, supply=supply, history=history,
                         admit=ResourceGuard(root, throughput), state_owner="PARENT")
    with supply.lock(root/"state/.core-loop.lock", wait=False):
        return run_files(root, plan, inputs, policy, supply=supply, history=history,
                         admit=ResourceGuard(root, throughput))


if __name__ == "__main__":
    try:
        result = main(); print(json.dumps({k: result[k] for k in ("state", "run_id", "candidate_count", "processed") if k in result}))
    except Exception as exc:
        print(json.dumps({"state": "L0_NOT_COMPLETED", "error": type(exc).__name__}))
        raise SystemExit(1)
