"""Bounded per-result feedback journal; no scheduler/database/network.

Root control and EVERY journal read/write keep the same524288B boundary.
Reserved record allowances include future intent/result growth; total allowance
is bounded12MiB including root-control allowance and exact legacy preimage.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import zlib

LAYOUT='QF_FEEDBACK_RECORDS_V1'
MAX_RECORD=524288
MAX_TOTAL=12*1024*1024
MAX_RECORDS=1024
DISPOSITION_HEADROOM=8192
FIRST_META_KEY='__metadata_first_full_get__'
FIRST_META_RESERVE=4096
MAX_WIRE=50000
MAX_LOGICAL=262144
MAX_RATIO=64
GZIP_REP='HTTP_BODY_AS_RECEIVED_GZIP'
LOGICAL_REF='inbox/hub_status.json'
WIRE_REF='inbox/hub_status.http_body.gz'
MAPS=('receptions','successor_followups','result_events','rejected_results')
META=('cursor_by_run','cursor_semantics','transport','first_full_get',
      'legacy_pending_migration','rejection_identity_version','rejection_identity_index',
      'rejection_migration_unresolved')


def _bytes(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'


def _hash(raw):return hashlib.sha256(raw).hexdigest()


def _canonical_hash(value):return _hash(value if type(value) is bytes else _bytes(value)[:-1])


def decode_status_gzip(wire):
    """One complete gzip member, including CRC, with bounded expansion."""
    if type(wire) is not bytes or not 0<len(wire)<=MAX_WIRE:
        raise ValueError('feedback_source_wire_boundary')
    cap=min(MAX_LOGICAL,len(wire)*MAX_RATIO);raw=bytearray()
    stream=zlib.decompressobj(16+zlib.MAX_WBITS)
    try:
        for start in range(0,len(wire),4096):
            chunk=wire[start:start+4096]
            while chunk:
                raw.extend(stream.decompress(chunk,cap-len(raw)+1))
                if len(raw)>cap:raise ValueError('feedback_source_gzip_expansion')
                if stream.unused_data:raise ValueError('feedback_source_gzip_trailing')
                chunk=stream.unconsumed_tail
        if not stream.eof:raise ValueError('feedback_source_gzip_truncated')
    except zlib.error:raise ValueError('feedback_source_gzip_invalid') from None
    return bytes(raw)


def _cache(root,name,limit):
    path=Path(root)/name
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=limit:
        raise ValueError('feedback_source_cache_boundary')
    with path.open('rb') as stream:raw=stream.read(limit+1)
    if not 0<len(raw)<=limit:raise ValueError('feedback_source_cache_boundary')
    return raw


def _json(raw):
    def pairs(items):
        out={}
        for key,value in items:
            if key in out:raise ValueError('feedback_source_duplicate_key')
            out[key]=value
        return out
    def invalid(value):raise ValueError('feedback_source_nonfinite')
    try:return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)
    except (UnicodeError,RecursionError):raise ValueError('feedback_source_json') from None


def _logical_identity(raw,doc,metadata):
    if (type(metadata.get('logical_bytes')) is not int or metadata['logical_bytes']!=len(raw)
            or metadata.get('logical_sha256')!=_hash(raw) or metadata.get('source_sha256')!=_hash(raw)
            or metadata.get('source_generated_at')!=doc.get('generated_at','UNKNOWN')):
        raise ValueError('feedback_source_logical_identity')


def status_source(root,hub=None):
    """Return actual HTTP wire bytes separately from parsed logical JSON.

    Three cache files are individually atomic, not a transaction. Metadata
    binds both files; any torn generation fails closed instead of downgrading
    gzip to an invented identity body. Old metadata-free identity stays valid.
    """
    root=Path(root);path=root/LOGICAL_REF;meta_path=root/'state/hub_feedback.json'
    modern=False;identity={};meta_raw=None
    if meta_path.exists() or meta_path.is_symlink():
        meta_raw=_cache(root,'state/hub_feedback.json',MAX_WIRE);metadata=_json(meta_raw)
        if type(metadata) is not dict or metadata.get('state')!='RECEIVED':
            raise ValueError('feedback_source_metadata_state')
        fields=('source_representation','http_content_encoding','http_wire_bytes',
                'http_wire_sha256','logical_bytes','logical_sha256','http_wire_ref')
        modern=any(k in metadata for k in fields)
        if modern and any(k not in metadata for k in fields):raise ValueError('feedback_source_metadata_incomplete')
    else:metadata={}
    if not path.exists() and not path.is_symlink():
        if meta_raw is not None:raise ValueError('feedback_source_cache_missing')
        doc={} if hub is None else hub
        raw=_bytes(doc)[:-1]
        if len(raw)>MAX_WIRE:raise ValueError('feedback_source_boundary')
        representation='CANONICAL_CALLER_INPUT_NOT_WIRE';wire=raw
    else:
        raw=_cache(root,LOGICAL_REF,MAX_LOGICAL if modern else MAX_WIRE);doc=_json(raw)
        if type(doc) is not dict:raise ValueError('feedback_source_schema')
        wire=raw;representation='HTTP_BODY_AS_RECEIVED'
        if modern:
            coding=metadata['http_content_encoding']
            expected=WIRE_REF if coding=='gzip' else LOGICAL_REF
            rep='HTTP_CONTENT_DECODED_JSON' if coding=='gzip' else 'HTTP_BODY_AS_RECEIVED'
            if coding not in ('identity','gzip') or metadata['http_wire_ref']!=expected or metadata['source_representation']!=rep:
                raise ValueError('feedback_source_encoding_or_path')
            wire=_cache(root,expected,MAX_WIRE)
            if (type(metadata['http_wire_bytes']) is not int or metadata['http_wire_bytes']!=len(wire)
                    or metadata['http_wire_sha256']!=_hash(wire)):
                raise ValueError('feedback_source_wire_identity')
            _logical_identity(raw,doc,metadata)
            if coding=='gzip':
                if decode_status_gzip(wire)!=raw:raise ValueError('feedback_source_decoded_mismatch')
                if _bytes(doc)!=raw:raise ValueError('feedback_source_gzip_not_canonical')
                representation=GZIP_REP
            elif wire!=raw:raise ValueError('feedback_source_identity_mismatch')
            identity={k:metadata[k] for k in fields}
            identity['logical_ref']=LOGICAL_REF
        elif metadata:
            if (metadata.get('source_sha256')!=_hash(raw)
                    or metadata.get('source_generated_at')!=doc.get('generated_at','UNKNOWN')):
                raise ValueError('feedback_source_legacy_metadata_identity')
        if hub is not None and hub!=doc:raise ValueError('feedback_source_changed_retry_full_get')
    if type(doc) is not dict or type(doc.get('simulation',{})) is not dict:
        raise ValueError('feedback_source_schema')
    if meta_raw is not None and _cache(root,'state/hub_feedback.json',MAX_WIRE)!=meta_raw:
        raise ValueError('feedback_source_metadata_changed')
    return doc,wire,representation,identity


def row_evidence(hub, raw, representation, row, source_identity=None):
    """A parsed row witness, explicitly NOT the later HTTP body or signature.

    The first complete GET remains immutable separately. Later observations
    bind this actual parsed row to the exact GET hash/as_of and published
    logical ledger references, without copying unrelated whole-status bytes.
    Logical refs require Main's existing authorized Hub-ledger reader; they do
    not invent a public historical GET or guarantee an old snapshot survives.
    """
    rows=hub.get("simulation",{}).get("result_events",[])
    try:
        index=rows.index(row)
        refs=[]
        for ref in hub.get("source_list",[]):
            if type(ref) is dict and ref.get("source_id") in (
                    "hub_prepared_runs","hub_orders","hub_simulation","hub_reconcile"):
                if type(ref.get("ref")) is not str or len(ref["ref"])>512:
                    raise ValueError("feedback_source_ledger_ref_boundary")
                refs.append({k:ref[k] for k in ("source_id","ref","source_at") if k in ref})
        witness={"schema_version":1, "evidence_kind":"STATUS_RESULT_ROW_CANONICAL_V1",
            "event":row, "event_canonical_sha256":_canonical_hash(row),
            "source_get":{"path":"/api/research/status", "body_sha256":_canonical_hash(raw),
                "body_bytes":len(raw), "body_representation":representation,
                "as_of":hub.get("generated_at","UNKNOWN"),
                "producer_id":hub.get("producer_id","UNKNOWN"),
                "row_pointer":"/simulation/result_events/"+str(index),
                "response_signature":"NOT_PROVIDED_BY_STATUS_V1",
                "retained_form":"PARSED_ROW_ONLY_NOT_ORIGINAL_HTTP_BODY"},
            "hub_ledger_refs":refs,
            "ledger_resolution":"MAIN_AUTHORIZED_HUB_LEDGER_ACCESS_REQUIRED" if refs else "UNKNOWN_NOT_PROVIDED",
            "historical_snapshot_replay":"NOT_GUARANTEED_BY_STATUS_V1"}
        witness["source_get"].update(source_identity or {})
        return _bytes(witness)[:-1]
    except (TypeError,ValueError) as exc:
        if str(exc).startswith("feedback_source_"):
            raise
        raise ValueError("feedback_source_row_evidence_encoding") from None


def original_document(raw,reference):
    """Archived gzip is wire evidence; decoding is an explicit read operation."""
    if reference.get('representation')==GZIP_REP:
        logical=decode_status_gzip(raw);doc=_json(logical)
        if (reference.get('http_wire_sha256')!=_hash(raw) or reference.get('http_wire_bytes')!=len(raw)
                or reference.get('logical_sha256')!=_hash(logical) or reference.get('logical_bytes')!=len(logical)
                or reference.get('http_content_encoding')!='gzip' or reference.get('http_wire_ref')!=WIRE_REF
                or reference.get('logical_ref')!=LOGICAL_REF
                or reference.get('source_representation')!='HTTP_CONTENT_DECODED_JSON' or _bytes(doc)!=logical):
            raise ValueError('feedback_source_archive_gzip_identity')
        return doc
    return _json(raw)


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_RECORD:
        raise ValueError('feedback_record_read_boundary')
    return json.loads(path.read_bytes())


def _folder(root):
    folder=Path(root)/'state/feedback_records_v1'
    if folder.is_symlink():raise ValueError('feedback_record_directory')
    return folder


def _filename(key):return 'key-'+_hash(key.encode())+'.json'


def _scan(root,errors=None):
    folder=_folder(root)
    if not folder.exists():return {}
    files=list(folder.glob('key-*.json'))
    if len(files)>MAX_RECORDS:raise ValueError('feedback_record_count_boundary')
    fixed=MAX_RECORD+sum(p.stat().st_size for p in folder.glob('legacy-*.json'))
    reserved=fixed;records={}
    for path in files:
        try:
            record=_read(path);key=record.get('result_key')
            if (type(key) is not str or path.name!=_filename(key) or type(record.get('schema_version')) is not int or record.get('schema_version')!=1
                    or type(record.get('reserved_bytes')) is not int
                    or not len(_bytes(record))<=record['reserved_bytes']<=MAX_RECORD):
                raise ValueError('feedback_record_identity_or_reservation')
        except (ValueError,OSError,AttributeError) as exc:
            if errors is None:raise
            errors.append({'file':path.name,'reason':type(exc).__name__});continue
        reserved+=record['reserved_bytes']
        if reserved>MAX_TOTAL:raise ValueError('feedback_record_total_read_boundary')
        records[key]=record
    return records


def load(root,control=None):
    """Compatible read facade: original pending/maps/keys are restored in memory.

    No archive constructor/writes on a read. The large virtual view is NEVER
    written as one control object; only the original bounded records are saved.
    """
    root=Path(root);control=_read(root/'state/feedback_consumed.json') if control is None else control
    if type(control) is not dict or control.get('feedback_layout')!=LAYOUT:return control
    ref=control.get('legacy_root_ref',{})
    path=_folder(root)/ref.get('filename','INVALID')
    if path.name!='legacy-'+ref.get('sha256','')+'.json':raise ValueError('feedback_legacy_ref')
    if path.is_symlink() or not path.is_file() or path.stat().st_size!=ref.get('bytes') or path.stat().st_size>MAX_RECORD:
        raise ValueError('feedback_legacy_read_boundary')
    raw=path.read_bytes()
    if _hash(raw)!=ref['sha256']:raise ValueError('feedback_legacy_hash')
    state=json.loads(raw)
    for name in MAPS:state[name]={}
    state.update(control.get('metadata',{}))
    if control.get('pending_cleared') is True:state.pop('pending_result',None)
    plans={}
    errors=[]
    for key,record in _scan(root,errors).items():
        if key==FIRST_META_KEY:
            state.update(record.get('metadata_overlay',{}))
            continue
        for name in MAPS:
            if record.get(name) is not None:state[name][key]=record[name]
        if record.get('ack_plan') is not None:plans[key]=record['ack_plan']
    state['_feedback_ack_plans']=plans
    state['_feedback_record_errors']=errors
    return state


class Store:
    def __init__(self,root):
        self.root=Path(root);self.path=self.root/'state/feedback_consumed.json';self.folder=_folder(root)
        self.folder.mkdir(parents=True,exist_ok=True)
        # Called by consume under the ORIGINAL process/file lock. Only known
        # unpublished atomic-write temporaries in this private folder qualify;
        # authoritative key/legacy files and unknown objects are never removed.
        for temporary in self.folder.iterdir():
            if re.fullmatch(r'\.core-(?:freeze-)?[A-Za-z0-9_-]{8}',temporary.name):
                info=temporary.lstat()
                if (stat.S_ISREG(info.st_mode) and info.st_nlink==1
                        and info.st_uid==self.folder.stat().st_uid and not info.st_mode&0o077):
                    temporary.unlink()
        self.control=_read(self.path) if self.path.exists() else {'consumed':[]}
        if self.control.get('feedback_layout')!=LAYOUT:self._migrate()
        self.original=_read(self.folder/self.control['legacy_root_ref']['filename'])

    def _migrate(self):
        import supply_core as S
        old=self.control
        raw=self.path.read_bytes() if self.path.exists() else _bytes(old)
        if len(raw)>MAX_RECORD:raise ValueError('feedback_legacy_read_boundary')
        digest=_hash(raw);filename='legacy-'+digest+'.json'
        keys=set().union(*(old.get(name,{}) for name in MAPS))
        proposed={key:self._payload(old,key) for key in keys}
        for record in proposed.values():record['reserved_bytes']=self._allowance(record)
        if FIRST_META_KEY in proposed:raise ValueError('feedback_reserved_key_conflict')
        proposed[FIRST_META_KEY]={'schema_version':1,'result_key':FIRST_META_KEY,'ack_plan':None,
            **{name:None for name in MAPS},'reserved_bytes':FIRST_META_RESERVE,
            'metadata_overlay':({'first_full_get':old['first_full_get']} if 'first_full_get' in old else {})}
        existing=_scan(self.root)
        for key,record in proposed.items():
            if key in existing:
                record['reserved_bytes']=existing[key]['reserved_bytes']
                if record!=existing[key]:raise ValueError('feedback_record_migration_conflict')
        all_records={**existing,**proposed}
        legacy_bytes=sum(p.stat().st_size for p in self.folder.glob('legacy-*.json'))
        if not (self.folder/filename).exists():legacy_bytes+=len(raw)
        if (len(all_records)>MAX_RECORDS or MAX_RECORD+legacy_bytes+sum(r['reserved_bytes'] for r in all_records.values())>MAX_TOTAL):
            raise ValueError('feedback_record_migration_capacity')
        # Exact original, once. No old control/maps are erased before ALL keyed
        # records exist and a small root pointer commits this layout.
        S.exclusive(self.folder/filename,raw)
        for key,record in proposed.items():
            target=self.folder/_filename(key)
            if target.exists():
                existing=_read(target)
                record['reserved_bytes']=existing['reserved_bytes']
                if existing!=record:raise ValueError('feedback_record_migration_conflict')
            if not target.exists():S.atomic(target,record)
        control={'feedback_layout':LAYOUT,'legacy_root_ref':{'filename':filename,'sha256':digest,'bytes':len(raw)},
                 'metadata':{k:old[k] for k in META if k in old},'pending_cleared':'pending_result' not in old,
                 'limits':{'root_and_single_record':MAX_RECORD,'total_reserved':MAX_TOTAL,
                           'records':MAX_RECORDS,'disposition_headroom':DISPOSITION_HEADROOM}}
        S.atomic(self.path,control);self.control=control

    @staticmethod
    def _payload(state,key):
        return {'schema_version':1,'result_key':key,'ack_plan':None,
                **{name:copy.deepcopy(state.get(name,{}).get(key)) for name in MAPS}}

    @staticmethod
    def _allowance(record):
        row=(record.get('receptions') or (record.get('ack_plan') or {}).get('record') or {}).get('event',record.get('result_events') or {})
        parent=(record.get('successor_followups') or {}).get('parent',{})
        identity={k:row.get(k) for k in ('event_id','run_id','package_sha256','trade_id','sequence')}
        reserve=len(_bytes(record))+DISPOSITION_HEADROOM+4*len(_bytes(parent or identity))
        if reserve>MAX_RECORD:raise ValueError('feedback_record_single_capacity')
        return reserve

    def record(self,key):
        path=self.folder/_filename(key)
        return _read(path) if path.exists() else None

    def _write(self,key,record,*,new=False):
        import supply_core as S
        old=self.record(key)
        if old is not None:
            record['reserved_bytes']=old['reserved_bytes']
        else:
            record['reserved_bytes']=self._allowance(record)
            records=_scan(self.root)
            if (len(records)>=MAX_RECORDS or MAX_RECORD+sum(p.stat().st_size for p in self.folder.glob('legacy-*.json'))
                    +sum(r['reserved_bytes'] for r in records.values())+record['reserved_bytes']>MAX_TOTAL):
                raise ValueError('feedback_record_total_capacity')
        if len(_bytes(record))>record['reserved_bytes'] or len(_bytes(record))>MAX_RECORD:
            raise ValueError('feedback_record_reserved_capacity')
        if old!=record:S.atomic(self.folder/_filename(key),record)

    def prepare_ack(self,key,plan):
        record=self.record(key)
        if record is not None and (record.get('receptions') is not None or record.get('ack_plan') is not None):
            return record.get('ack_plan')
        record=record or {'schema_version':1,'result_key':key,**{n:None for n in MAPS}}
        record['ack_plan']=copy.deepcopy(plan)
        self._write(key,record,new=True)
        return record['ack_plan']

    def commit_key(self,state,key):
        record=self._payload(state,key)
        prior=self.record(key)
        # The ACK plan is cleared only with the durable complete reception.
        if not any(record.get(name) is not None for name in MAPS) and prior:
            record['ack_plan']=prior.get('ack_plan')
        self._write(key,record)

    def restore_key(self,state,key):
        record=self.record(key)
        for name in MAPS:
            if record and record.get(name) is not None:state.setdefault(name,{})[key]=copy.deepcopy(record[name])
            else:state.setdefault(name,{}).pop(key,None)

    def commit_metadata(self,state):
        import supply_core as S
        before=_read(self.path)
        control=copy.deepcopy(before)
        if 'first_full_get' in state:
            first=self.record(FIRST_META_KEY)
            desired={**first,'metadata_overlay':{'first_full_get':copy.deepcopy(state['first_full_get'])}}
            if desired!=first:self._write(FIRST_META_KEY,desired)
        original=self.original
        control['metadata']={k:v for k,v in state.items()
            if k not in MAPS and k!='pending_result' and not k.startswith('_feedback_')
            and (k in META or k not in original or v!=original[k])}
        if 'pending_result' in state and state['pending_result']!=original.get('pending_result'):
            control['metadata']['pending_result']=state['pending_result']
        control['pending_cleared']='pending_result' not in state
        # Root storage was fully reserved up front; existing dispositions never
        # compete with newly admitted keys for root/record update capacity.
        if control!=before:S.atomic(self.path,control)
        self.control=copy.deepcopy(control)

    def commit_all(self,state):
        for key in set().union(*(state.get(name,{}) for name in MAPS)):self.commit_key(state,key)
        self.commit_metadata(state)

    def usage(self):
        records=_scan(self.root)
        return {'records':len(records),'reserved_bytes':MAX_RECORD+sum(p.stat().st_size for p in self.folder.glob('legacy-*.json'))
                +sum(r['reserved_bytes'] for r in records.values()),'total_limit':MAX_TOTAL,
                'root_bytes':self.path.stat().st_size}


def successor_observation(root, followup, jobs):
    """Join the original reservation, result and authenticated receipt; never G2.

    This observes the light-result route only. Old whole-package reservations
    remain incomplete rather than acquiring a new receipt.
    No execution, queue mutation, re-signing or qualification occurs here.
    """
    import supply_core as S
    import contract_v1 as C
    import result_delivery as D
    candidates = followup.get("successor_candidates")
    batches = followup.get("successor_batches")
    if (type(candidates) is not list or not 1 <= len(candidates) <= 3
            or any(type(k) is not str or not re.fullmatch(r"[0-9a-f]{64}", k) for k in candidates)
            or len(set(candidates)) != len(candidates)):
        return {"state": "UNKNOWN", "reason": "reservation_candidates"}
    if (type(batches) is not list or not batches
            or any(type(b) is not str or not b for b in batches)):
        return {"state": "UNKNOWN", "reason": "reservation_batches"}
    progress = []
    for candidate in candidates:
        matches = [j for j in jobs if j.get("candidate_hash") == candidate]
        if (len(matches) != 1 or matches[0].get("parent_feedback") != followup.get("parent")
                or matches[0].get("batch_id") not in batches):
            return {"state": "UNKNOWN", "reason": "reservation_job_binding"}
        job = matches[0]
        item = job.get("item")
        if type(item) is not str or not item.isdigit():
            return {"state": "UNKNOWN", "reason": "reservation_item"}
        proof = {"candidate_sha256": candidate, "item": item, "job_status": job.get("status")}
        if job.get("status") == "FAILED":
            proof["state"] = "EXECUTION_FAILED"
        elif job.get("status") not in ("RESULT_READY", "PACK_ERROR", "PACKAGED"):
            proof["state"] = "NOT_YET_COMPLETED"
        else:
            result_path = root / "items" / item / "result.json"
            result = S.load(result_path, {})
            if type(result) is not dict:
                return {"state": "UNKNOWN", "reason": "successor_result_not_object"}
            if (result.get("research_status") != "COMPLETE"
                    or any(result.get(k) != job.get(k) for k in
                           ("item", "param_id", "candidate_hash", "stage", "timerange"))):
                return {"state": "UNKNOWN", "reason": "successor_result_binding"}
            proof.update(state="RESULT_PRESENT_RECEIPT_UNVERIFIED", result_file_sha256=S.file_hash(result_path))
            identity = job.get("result_sha256")
            if job.get("delivery_kind") == "RESEARCH_RESULT" and type(identity) is str and re.fullmatch(r"[0-9a-f]{64}", identity):
                row = S.load(root / "outbox" / ("result-" + identity + ".result-queued"), {})
                if type(row) is not dict:
                    return {"state": "UNKNOWN", "reason": "successor_outbox_not_object"}
                doc = row.get("result", {})
                handoff = S.load(root / "handoff/HANDOFF.json", {})
                if type(handoff) is not dict:
                    return {"state": "UNKNOWN", "reason": "successor_handoff_not_object"}
                if type(doc) is not dict:
                    return {"state": "UNKNOWN", "reason": "successor_document_not_object"}
                producer = handoff.get("producer_id")
                if (type(producer) is not str or not producer
                        or row.get("schema_version") != 1 or row.get("delivery_kind") != "RESEARCH_RESULT"
                        or row.get("producer_id") != producer or row.get("item") != item
                        or row.get("param_id") != job.get("param_id")
                        or row.get("result_sha256") != identity or S.digest(C.canonical_bytes(doc)) != identity
                        or doc.get("candidate_sha256") != candidate
                        or doc.get("result_file_sha256") != proof["result_file_sha256"]
                        or doc.get("original_ref") != "items/" + item + "/result.json"):
                    return {"state": "UNKNOWN", "reason": "successor_outbox_binding"}
                if row.get("status") == "VERIFIED":
                    receipt_hash = row.get("receipt_sha256")
                    if type(receipt_hash) is not str or not re.fullmatch(r"[0-9a-f]{64}", receipt_hash):
                        return {"state": "UNKNOWN", "reason": "successor_receipt_reference"}
                    ref = "outbox/result_receipts/" + receipt_hash + ".json"
                    receipt_path = root / ref
                    receipt = S.load(receipt_path, {})
                    if type(receipt) is not dict:
                        return {"state": "UNKNOWN", "reason": "successor_receipt_not_object"}
                    if (row.get("receipt_ref") not in (ref, ref.replace("/", "\\")) or receipt != row.get("receipt")
                            or S.file_hash(receipt_path) != receipt_hash):
                        return {"state": "UNKNOWN", "reason": "successor_receipt_bytes"}
                    policy = S.load(root / "freeze/result_delivery.json", {})
                    if type(policy) is not dict:
                        raise ValueError("receipt_producer_scope")
                    allowed = D._allowed_receipt_producers(policy.get("allowed_receipt_producers", []))
                    D.validate_receipt(receipt, row, allowed_receipt_producers=allowed)
                    proof.update(state="HUB_VERIFIED", result_sha256=identity,
                                 receipt_id=receipt["receipt_id"], receipt_sha256=receipt_hash)
        progress.append(proof)
    states = {p["state"] for p in progress}
    state = ("ALL_HUB_VERIFIED" if states == {"HUB_VERIFIED"} else
             "EXECUTION_FAILED" if "EXECUTION_FAILED" in states else "INCOMPLETE")
    return {"state": state, "candidates": progress, "G2_improvement": False}
