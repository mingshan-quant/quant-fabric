"""Immutable closed-job shards; logical original jobs/charges are never pruned.

Candidate only. Original S core-write owner supplies atomic/exclusive writers.
load returns a PLAIN original job list; save keeps only live/unaccepted jobs
inline. It needs explicit S.load/save and L0 size-projection adoption together.
No queue, network, database, secret/key loading, record deletion or PID control.
"""
import hashlib
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import stat

LAYOUT="QF_CLOSED_JOB_SHARDS_V1"
KEY="closed_jobs_v1"
STATUS="closed_jobs_status"
CONTROL_BOUND="closed_jobs_control_bound_no_truncation"
ACCEPTED_RESULT="ACCEPTED_DEVELOPMENT_LIGHT_RESULT_V1"
UNSIGNED_QUEUED_RESULT="DURABLE_UNSIGNED_QUEUED_RESULT_V1"
CLOSURE_POLICIES=(ACCEPTED_RESULT,UNSIGNED_QUEUED_RESULT)
CONTEXT="__closed_jobs_control_sha256"
MAX_FILE=524288
MAX_JOBS=65536
MAX_LOGICAL=64*1024*1024
BUCKET_SIZE=64
COMPACT_AT=192*1024
HEX=re.compile(r"[0-9a-f]{64}\Z")


class ClosureUnavailable(ValueError):
    """Only per-job closure evidence; never catches committed shard failures."""
    pass


def encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()+b"\n"


def digest(raw):return hashlib.sha256(raw).hexdigest()


def decoded(raw):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError("closed_jobs_duplicate_key")
            result[key]=value
        return result
    def invalid(_):raise ValueError("closed_jobs_nonfinite")
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)


def _hex(value):return type(value) is str and HEX.fullmatch(value) is not None


def _path(root,relative):
    if type(relative) is not str or not re.fullmatch(r"[A-Za-z0-9_./-]+",relative):
        raise ValueError("closed_jobs_fixed_path")
    parts=relative.split("/")
    if any(x in ("", ".", "..") for x in parts):raise ValueError("closed_jobs_fixed_path")
    root=Path(root).resolve();path=root/relative
    if not path.resolve().is_relative_to(root):raise ValueError("closed_jobs_path_escape")
    current=path
    while current!=root:
        if current.is_symlink():raise ValueError("closed_jobs_path_symlink")
        current=current.parent
    return path


def _read(path,limit=MAX_FILE):
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or not 0<info.st_size<=limit:
        raise ValueError("closed_jobs_file_boundary")
    raw=path.read_bytes();after=path.stat()
    if len(raw)!=info.st_size or after.st_size!=info.st_size or after.st_mtime_ns!=info.st_mtime_ns:
        raise ValueError("closed_jobs_file_changed")
    return raw


def _reference(root,ref,kind):
    if (type(ref) is not dict or set(ref)!={"filename","sha256","bytes"}
        or not _hex(ref.get("sha256")) or type(ref.get("bytes")) is not int
        or not 0<ref["bytes"]<=MAX_FILE):raise ValueError("closed_jobs_reference_schema")
    expected=kind+"-"+ref["sha256"]+".json"
    if ref["filename"]!=expected:raise ValueError("closed_jobs_reference_path")
    path=_path(root,"state/closed_jobs_v1/"+kind+"/"+expected);raw=_read(path)
    if len(raw)!=ref["bytes"] or digest(raw)!=ref["sha256"]:
        raise ValueError("closed_jobs_reference_identity")
    return raw


def _identity(job):
    if (type(job) is not dict or not _hex(job.get("candidate_hash"))
        or type(job.get("item")) is not str or not re.fullmatch(r"[1-9][0-9]{0,11}",job["item"])
        or type(job.get("param_id")) is not str or not re.fullmatch(r"[A-Za-z0-9_]{1,80}",job["param_id"])):
        raise ValueError("closed_jobs_job_identity")
    return job["candidate_hash"],job["item"],job["param_id"]


def _jobs_hash(jobs):
    result=hashlib.sha256();result.update(b"[");size=2
    for index,job in enumerate(jobs):
        raw=encoded(job)[:-1]
        if len(raw)>MAX_FILE:raise ValueError("closed_jobs_single_job_bound")
        if index:result.update(b",");size+=1
        result.update(raw);size+=len(raw)
        if size>MAX_LOGICAL:raise ValueError("closed_jobs_logical_restore_budget")
    result.update(b"]")
    return result.hexdigest()


def _manifest(root,pointer):
    raw=_reference(root,pointer["manifest"],"manifests");body=decoded(raw)
    if (type(body) is not dict or set(body)!={"schema_version","layout","legacy","chunks"}
        or body.get("schema_version")!=1 or type(body["schema_version"]) is not int
        or body.get("layout")!=LAYOUT or type(body.get("chunks")) is not list
        or len(body["chunks"])>(MAX_JOBS+BUCKET_SIZE-1)//BUCKET_SIZE):
        raise ValueError("closed_jobs_manifest_schema")
    _reference(root,body["legacy"],"legacy")
    records={};seen_buckets=set();read_bytes=0
    for descriptor in body["chunks"]:
        if (type(descriptor) is not dict or set(descriptor)!={"bucket","count","reference"}
            or type(descriptor.get("bucket")) is not int or not 0<=descriptor["bucket"]<MAX_JOBS//BUCKET_SIZE
            or descriptor["bucket"] in seen_buckets or type(descriptor.get("count")) is not int
            or not 1<=descriptor["count"]<=BUCKET_SIZE):raise ValueError("closed_jobs_chunk_descriptor")
        seen_buckets.add(descriptor["bucket"])
        data=_reference(root,descriptor["reference"],"chunks");read_bytes+=len(data)
        if read_bytes>MAX_LOGICAL:raise ValueError("closed_jobs_logical_restore_budget")
        chunk=decoded(data)
        if (type(chunk) is not dict or set(chunk)!={"schema_version","bucket","records"}
            or type(chunk.get("schema_version")) is not int or chunk["schema_version"]!=1
            or chunk.get("bucket")!=descriptor["bucket"] or type(chunk.get("records")) is not list
            or len(chunk["records"])!=descriptor["count"]):raise ValueError("closed_jobs_chunk_schema")
        for record in chunk["records"]:
            if (type(record) is not dict or set(record)!={"position","job","closure"}
                or type(record.get("position")) is not int or record["position"]//BUCKET_SIZE!=descriptor["bucket"]
                or record["position"] in records or type(record.get("closure")) is not dict
                or record["closure"].get("policy") not in CLOSURE_POLICIES):
                raise ValueError("closed_jobs_record_schema")
            _identity(record["job"]);records[record["position"]]=record
    return body,records


def _loaded(root,raw):
    """One validated operation view; no cache survives this call."""
    if type(raw) is not bytes or not 0<len(raw)<=MAX_FILE:raise ValueError("closed_jobs_control_bound")
    state=decoded(raw)
    if type(state) is not dict or CONTEXT in state:raise ValueError("closed_jobs_control_schema")
    supply=state.get("supply",{});jobs=supply.get("jobs",[])
    if type(jobs) is not list:raise ValueError("closed_jobs_plain_list_required")
    manifest,records=None,{}
    if KEY in supply:
        pointer=supply[KEY]
        if (type(pointer) is not dict or set(pointer)!={"layout","manifest","total_count","archived_count","inline_positions","full_jobs_sha256"}
            or pointer.get("layout")!=LAYOUT or type(pointer.get("total_count")) is not int
            or not 0<=pointer["total_count"]<=MAX_JOBS or type(pointer.get("archived_count")) is not int
            or not 0<=pointer["archived_count"]<=pointer["total_count"]
            or type(pointer.get("inline_positions")) is not list or not _hex(pointer.get("full_jobs_sha256"))):
            raise ValueError("closed_jobs_pointer_schema")
        manifest,records=_manifest(root,pointer)
        if len(records)!=pointer["archived_count"] or len(jobs)!=len(pointer["inline_positions"]):
            raise ValueError("closed_jobs_count_identity")
        joined=[None]*pointer["total_count"]
        for position,record in records.items():
            if not 0<=position<len(joined):raise ValueError("closed_jobs_position")
            joined[position]=record["job"]
        for position,job in zip(pointer["inline_positions"],jobs):
            if type(position) is not int or not 0<=position<len(joined) or joined[position] is not None:
                raise ValueError("closed_jobs_position")
            joined[position]=job
        if any(job is None for job in joined) or _jobs_hash(joined)!=pointer["full_jobs_sha256"]:
            raise ValueError("closed_jobs_full_identity")
        supply["jobs"]=joined
    jobs=supply.get("jobs",[])
    identities=[_identity(job) for job in jobs]
    if (len(jobs)>MAX_JOBS or len(set(identities))!=len(jobs)
        or len({row[0] for row in identities})!=len(jobs) or len({row[1] for row in identities})!=len(jobs)):
        raise ValueError("closed_jobs_duplicate_or_count")
    state[CONTEXT]=digest(raw)
    return state,manifest,records


def load(root,raw):
    """Validate every referenced byte; absence/corruption is UNKNOWN/error, not []."""
    return _loaded(root,raw)[0]


class ActivePlanView:
    """Read the worker's plan scope without repeatedly reconstructing closed jobs."""

    def __init__(self, root):
        self._root = Path(root).resolve()
        self._verified = None

    def read(self, root, supply_version):
        if Path(root).resolve() != self._root:
            raise ValueError("closed_jobs_plan_view_root")
        control = self._root / "state/continuation.json"
        if not control.exists():
            self._verified = None
            return None
        if control.is_symlink() or control.stat().st_size > MAX_FILE:
            raise ValueError("control_file_boundary")
        raw = control.read_bytes()
        identity = (digest(raw), supply_version)
        previous = self._verified
        if previous is not None and previous[0] == identity:
            for kind, filename, size, sha in previous[2]:
                _reference(self._root, {"filename": filename, "bytes": size, "sha256": sha}, kind)
            return decoded(previous[1])

        # A changed control requires full validation. On reuse, every physical
        # leaf is re-read and checked by the same reference reader as load().
        state, manifest, _ = _loaded(self._root, raw)
        supply = state.get("supply", {"version": supply_version})
        if supply.get("version") != supply_version:
            raise ValueError("supply_state_version")
        refs = []
        if manifest is not None:
            refs = [("manifests", supply[KEY]["manifest"]), ("legacy", manifest["legacy"])]
            refs.extend(("chunks", chunk["reference"]) for chunk in manifest["chunks"])
        plan = state.get("native_test", {}).get("active_plan")
        self._verified = (identity, encoded(plan), tuple(
            (kind, ref["filename"], ref["bytes"], ref["sha256"]) for kind, ref in refs))
        return plan


def _current_snapshot(root):
    path=_path(root,"state/continuation.json")
    if not path.exists():return None,{},{},None
    raw=_read(path);state,manifest,records=_loaded(root,raw)
    return raw,state,records,manifest


def _current(root):
    raw,state,records,_=_current_snapshot(root)
    return raw,state,records


def _validate_view(state,current_raw,current):
    if type(state) is not dict:raise ValueError("closed_jobs_state_schema")
    if current_raw is not None and state.get(CONTEXT)!=digest(current_raw):
        raise ValueError("closed_jobs_stale_or_unbound_control")
    jobs=state.get("supply",{}).get("jobs",[]);previous=current.get("supply",{}).get("jobs",[])
    if type(jobs) is not list or len(jobs)>MAX_JOBS or len(jobs)<len(previous):
        raise ValueError("closed_jobs_no_history_removal")
    identities=[_identity(job) for job in jobs]
    if (len(set(identities))!=len(identities) or len({row[0] for row in identities})!=len(identities)
        or len({row[1] for row in identities})!=len(identities)):raise ValueError("closed_jobs_duplicate_identity")
    if identities[:len(previous)]!=[_identity(job) for job in previous]:
        raise ValueError("closed_jobs_original_identity_or_order_changed")
    return jobs


def projected(root,state):
    """Read-only physical projection; only already-committed unchanged shards.

    R/F/CL0 must use this instead of serializing expanded jobs for the control
    limit. It never anticipates new eligibility or signs a compaction decision.
    """
    raw,current,records=_current(root);jobs=_validate_view(state,raw,current)
    kept={position:record for position,record in records.items() if encoded(record["job"])==encoded(jobs[position])}
    # Changed archived jobs require a new manifest before projection is valid;
    # do not pretend old archived bytes represent new status/charges.
    if len(kept)!=len(records):raise ValueError("closed_jobs_changed_archive_requires_save")
    result=dict(state);result.pop(CONTEXT,None);supply=dict(result.get("supply",{}));result["supply"]=supply
    supply["jobs"]=[job for index,job in enumerate(jobs) if index not in kept]
    if records or current.get("supply",{}).get(KEY):
        pointer=dict(current["supply"][KEY]);pointer.update(total_count=len(jobs),archived_count=len(records),
            inline_positions=[index for index in range(len(jobs)) if index not in kept],full_jobs_sha256=_jobs_hash(jobs))
        supply[KEY]=pointer
    else:supply.pop(KEY,None)
    body=encoded(result)
    return {"bytes":len(body),"limit_bytes":MAX_FILE,"remaining_bytes":MAX_FILE-len(body),"document":result}


def _native_closed_candidate(job):
    return (job.get("status")=="LOCAL_RESULT_READY" and job.get("stage")=="LOCAL_DEV_L1"
        and _hex(job.get("local_plan_id")) and _hex(job.get("research_config_sha256"))
        and type(job.get("research_pair"))is str and not job.get("native_h9_version"))


def _native_transport_identity(root,job,canonical_bytes):
    raw=_read(_path(root,"items/"+job["item"]+"/result.json"));value=decoded(raw)
    if (digest(raw)!=job["result_sha256"] or type(value)is not dict
        or value.get("research_status")!="LOCAL_UNSIGNED_COMPLETE"
        or any(value.get(k)!=job.get(k)for k in("item","attempt_id","candidate_hash","research_config_sha256","local_plan_id"))
        or value.get("pair")!=job.get("research_pair")
        or value.get("input_binding",{}).get("data_sha256")!=job.get("data_sha256")
        or value.get("input_binding",{}).get("evaluation_sha256")!=job.get("evaluation_sha256")):
        raise ValueError("closed_jobs_original_result_identity")
    completed=datetime.fromisoformat(value["completed_at"].replace("Z","+00:00"))
    if completed.tzinfo is None or completed.utcoffset()!=timedelta(0):
        raise ValueError("closed_jobs_original_result_identity")
    doc={"candidate_sha256":job["candidate_hash"],"input_sha256":digest(canonical_bytes(job["data_sha256"])),
        "evaluation_sha256":job["evaluation_sha256"],"original_decision":"TEST",
        "result_file_sha256":job["result_sha256"],"completed_at":completed.isoformat().replace("+00:00","Z"),
        "original_ref":"items/"+job["item"]+"/result.json"}
    return digest(canonical_bytes(doc)),doc


def _accepted_light_result(root,job,*,process_alive,receipt_validator,canonical_bytes,allow_unsigned_queued):
    """Conservative first policy: other terminal/UNKNOWN/full-payload jobs stay inline.

    Caller holds ORIGINAL core-write AND original core-result-upload locks.
    The receipt validator is the original D validator. The explicitly
    unsigned recovery path can also archive the complete job while retaining
    its durable local queue row for the original delivery path.
    """
    if (not _closed_candidate(job)
        or type(job.get("pid")) is not int or type(job.get("born")) not in (int,float)
        or not math.isfinite(job["born"]) or job["born"]<=0
        or process_alive(job["pid"],job["born"]) is not False):return None
    _identity(job)
    native=_native_closed_candidate(job)
    transport,expected=_native_transport_identity(root,job,canonical_bytes)if native else(job["result_sha256"],None)
    row_path=_path(root,"outbox/result-"+transport+".result-queued")
    try:row_raw=_read(row_path);row=decoded(row_raw)
    except FileNotFoundError:return None
    handoff=decoded(_read(_path(root,"handoff/HANDOFF.json")))
    document=row.get("result",{})
    verified=row.get("status")=="VERIFIED"
    queued=(allow_unsigned_queued and native and row.get("status")=="QUEUED"
        and type(row.get("attempts")) is int and row["attempts"]==0
        and not ({"receipt","receipt_ref","receipt_sha256","transport_ref","transport_sha256","pending_transport"} & row.keys()))
    if (row.get("schema_version")!=1 or type(row["schema_version"]) is not int
        or not (verified or queued) or row.get("delivery_kind")!="RESEARCH_RESULT"
        or row.get("item")!=job["item"] or row.get("param_id")!=job["param_id"]
        or type(handoff.get("producer_id")) is not str or not handoff["producer_id"]
        or row.get("producer_id")!=handoff["producer_id"] or type(document) is not dict
        or row.get("result_sha256")!=transport
        or document.get("candidate_sha256")!=job["candidate_hash"]
        or document.get("original_ref")!="items/"+job["item"]+"/result.json"
        or digest(canonical_bytes(document))!=transport
        or native and document!=expected):return None
    proof={"policy":ACCEPTED_RESULT if verified else UNSIGNED_QUEUED_RESULT,
        "outbox_ref":str(row_path.relative_to(Path(root).resolve())),"outbox_sha256":digest(row_raw),
        "result_ref":document["original_ref"]}
    if verified:
        sha=row.get("receipt_sha256")
        ref="outbox/result_receipts/"+str(sha)+".json"
        if not _hex(sha) or row.get("receipt_ref") not in (ref,ref.replace("/","\\")):return None
        try:receipt_raw=_read(_path(root,ref))
        except FileNotFoundError:return None
        if digest(receipt_raw)!=sha or decoded(receipt_raw)!=row.get("receipt"):
            raise ValueError("closed_jobs_accepted_receipt_identity")
        receipt_validator(row["receipt"],row)
        proof.update(receipt_ref=ref,receipt_sha256=sha)
    result_raw=_read(_path(root,proof["result_ref"]))
    if digest(result_raw)!=document.get("result_file_sha256"):
        raise ValueError("closed_jobs_original_result_identity")
    if _read(row_path)!=row_raw:raise ValueError("closed_jobs_outbox_changed")
    proof["result_file_sha256"]=digest(result_raw)
    return proof


def accepted_light_result(root,job,*,process_alive,receipt_validator,canonical_bytes,allow_unsigned_queued=False):
    try:return _accepted_light_result(root,job,process_alive=process_alive,receipt_validator=receipt_validator,
        canonical_bytes=canonical_bytes,allow_unsigned_queued=allow_unsigned_queued)
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as error:
        allowed={"closed_jobs_accepted_receipt_identity","closed_jobs_original_result_identity",
            "closed_jobs_outbox_changed","closed_jobs_job_identity","closed_jobs_file_boundary",
            "closed_jobs_file_changed","closed_jobs_fixed_path","closed_jobs_path_escape",
            "closed_jobs_path_symlink","closed_jobs_duplicate_key","closed_jobs_nonfinite",
            "receipt_schema","receipt_identity"}
        reason=str(error) if str(error) in allowed else "closed_jobs_closure_source_unknown"
        raise ClosureUnavailable(reason) from None


def _closed_candidate(job):
    return ((job.get("status")=="PACKAGED" and job.get("delivery_kind")=="RESEARCH_RESULT"or _native_closed_candidate(job))
        and job.get("research_purpose")=="DEVELOPMENT_ONLY" and _hex(job.get("continuing_plan_id"))
        and _hex(job.get("result_sha256")) and not job.get("history_stage_reservation")
        and not job.get("history_stage_charges")
        and job.get("parent_feedback") is None and not job.get("historical_version")
        and type(job.get("research_exit")) is int and job["research_exit"]==0)


def save(root,state,*,atomic,exclusive,eligible=None,compact_at=COMPACT_AT):
    """Original single writer only. Publish children before atomic control CAS.

    eligible=None preserves committed shards without creating new ones. Use
    this when result-upload lock is busy; live journal writes must not wait.
    Exact original legacy control is preserved ONCE, not on every checkpoint.
    """
    if type(compact_at) is not int or not 1<=compact_at<=MAX_FILE:raise ValueError("closed_jobs_compaction_threshold")
    raw,current,previous,manifest=_current_snapshot(root);jobs=_validate_view(state,raw,current)
    result=dict(state);result.pop(CONTEXT,None);supply=dict(result.get("supply",{}));result["supply"]=supply
    records={position:record for position,record in previous.items() if encoded(record["job"])==encoded(jobs[position])}
    # Active pending intent and every candidate in it are protected.
    pending={row.get("candidate_hash") for row in supply.get("pending_batch",{}).get("jobs",[])} if supply.get("pending_batch") else set()
    legacy=current.get("supply",{}).get(KEY)
    estimated=len(encoded({**result,"supply":{**supply,"jobs":[job for index,job in enumerate(jobs) if index not in records]}}))
    protected=[];protected_count=0;new_count=0;unsigned_count=0;capacity=[];capacity_count=0
    # Calculate exact canonical size only for buckets receiving a new record.
    bucket_sizes={}
    bucket_counts={}
    if eligible is not None and estimated>=compact_at:
        for position,job in enumerate(jobs):
            if position in records or job["candidate_hash"] in pending or not _closed_candidate(job):continue
            try:proof=eligible(job)
            except ClosureUnavailable as error:
                protected_count+=1
                if len(protected)<16:protected.append({"candidate_hash":job["candidate_hash"],"reason":str(error)})
                continue
            if proof is None:continue
            if type(proof) is not dict or proof.get("policy") not in CLOSURE_POLICIES:
                raise ValueError("closed_jobs_closure_proof_schema")
            record={"position":position,"job":job,"closure":proof}
            bucket=position//BUCKET_SIZE
            if bucket not in bucket_sizes:
                beginning=bucket*BUCKET_SIZE
                kept=[records[index] for index in range(beginning,beginning+BUCKET_SIZE) if index in records]
                bucket_sizes[bucket]=len(encoded({"schema_version":1,"bucket":bucket,"records":kept}))
                bucket_counts[bucket]=len(kept)
            count=bucket_counts[bucket]
            proposed=bucket_sizes[bucket]+len(encoded(record))-1+int(count>0)
            if proposed>MAX_FILE:
                capacity_count+=1
                if len(capacity)<16:capacity.append({"candidate_hash":job["candidate_hash"],"reason":"closed_jobs_full_chunk_capacity"})
                continue
            records[position]=record
            bucket_sizes[bucket]=proposed;bucket_counts[bucket]=count+1
            new_count+=1
            unsigned_count+=proof["policy"]==UNSIGNED_QUEUED_RESULT
        supply[STATUS]={"policy":ACCEPTED_RESULT,"new_archived_jobs":new_count,
            "protected_evidence_unknown_count":protected_count,"protected_evidence_unknown":protected,
            "protected_chunk_capacity_count":capacity_count,"protected_chunk_capacity":capacity,
            "scope":"LAST_ELIGIBILITY_CHECK_NOT_BUSINESS_COMPLETION"}
        if unsigned_count:
            supply[STATUS]["unsigned_queued_archived_jobs"]=unsigned_count
    # The current control already references this validated immutable graph.
    # Keep it when the exact records are unchanged, including prior imports.
    unchanged=(legacy is not None and len(records)==len(previous)
               and all(records.get(position) is record for position,record in previous.items()))
    if unchanged:
        ref=legacy["manifest"]
    elif records or legacy:
        if legacy:
            legacy_ref=manifest["legacy"]
        else:
            # Initial creation with no previous control is a valid new state,
            # but only an exact existing legacy byte string is a migration.
            original=raw if raw is not None else encoded(current)
            legacy_ref={"filename":"legacy-"+digest(original)+".json","sha256":digest(original),"bytes":len(original)}
            exclusive(_path(root,"state/closed_jobs_v1/legacy/"+legacy_ref["filename"]),original)
        buckets={}
        for position,record in records.items():buckets.setdefault(position//BUCKET_SIZE,[]).append(record)
        references=[];total=0
        for bucket,rows in sorted(buckets.items()):
            data=encoded({"schema_version":1,"bucket":bucket,"records":sorted(rows,key=lambda row:row["position"])})
            if len(data)>MAX_FILE:raise ValueError("closed_jobs_chunk_bound")
            total+=len(data)
            if total>MAX_LOGICAL:raise ValueError("closed_jobs_logical_restore_budget")
            sha=digest(data);reference={"filename":"chunks-"+sha+".json","sha256":sha,"bytes":len(data)}
            exclusive(_path(root,"state/closed_jobs_v1/chunks/"+reference["filename"]),data)
            references.append({"bucket":bucket,"count":len(rows),"reference":reference})
        manifest=encoded({"schema_version":1,"layout":LAYOUT,"legacy":legacy_ref,"chunks":references})
        if len(manifest)>MAX_FILE:raise ValueError("closed_jobs_manifest_bound")
        sha=digest(manifest);ref={"filename":"manifests-"+sha+".json","sha256":sha,"bytes":len(manifest)}
        exclusive(_path(root,"state/closed_jobs_v1/manifests/"+ref["filename"]),manifest)
    if records or legacy:
        supply[KEY]={"layout":LAYOUT,"manifest":ref,"total_count":len(jobs),"archived_count":len(records),
            "inline_positions":[index for index in range(len(jobs)) if index not in records],"full_jobs_sha256":_jobs_hash(jobs)}
    else:supply.pop(KEY,None)
    supply["jobs"]=[job for position,job in enumerate(jobs) if position not in records]
    output=encoded(result)
    if len(output)>MAX_FILE:raise ValueError(CONTROL_BOUND)
    path=_path(root,"state/continuation.json")
    if (raw is None and path.exists()) or raw is not None and _read(path)!=raw:
        raise ValueError("closed_jobs_control_cas_changed")
    atomic(path,result)
    # Keep the caller's full live view usable for a second save in the same
    # original transaction. No archived job/charge object is removed in memory.
    state[CONTEXT]=digest(_read(path));state.setdefault("supply",{})[KEY]=supply.get(KEY)
    if KEY not in supply:state["supply"].pop(KEY,None)
    if STATUS in supply:state["supply"][STATUS]=supply[STATUS]
    return {"inline_jobs":len(supply["jobs"]),"archived_jobs":len(records),"control_bytes":len(output)}
