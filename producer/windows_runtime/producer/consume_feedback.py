"""R41: durable result reception precedes independent, idempotent disposition.

The published sequence remains trade_id; it is not a transport sequence.  Every
poll rescans the bounded projection. Legacy per-run cursors are preserved, never
used to skip events or to assert completeness. No economic benefit is inferred
from receipt, parent linkage or successor reservation.
"""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import time
import re
import io
import zipfile
import zlib
import supply_core as S
from feedback_state import Store as FeedbackStore

ROOT = Path(r"D:\qf_thin")
MAX_SOURCE = 50000
MAX_SOURCES = 64
MAX_SOURCE_BYTES = 4 * 1024 * 1024
MAX_SOURCE_DOCUMENTS = 4096
MAX_REJECTIONS = 128
IDENTITY_FIELDS = ("event_id", "run_id", "result_type", "sequence", "trade_id",
                   "package_sha256", "strategy_class", "entry_order_id", "exit_order_id", "closed_at",
                   "entry_order_ids", "exit_order_ids", "pair", "mode")


def advance_cursor(state, run):
    """Compatibility accessor only: trade IDs do not establish a contiguous stream."""
    cursor = state.setdefault("cursor_by_run", {}).setdefault(run, 0)
    if type(cursor) is not int or cursor < 0:
        raise ValueError("historical_cursor_invalid")
    return cursor


def result_error(row):
    if type(row) is not dict:
        return "result_not_object"
    if row.get("result_type") != "ROUND_CLOSED":
        return "result_type"
    if row.get("reconcile") != "PASS":
        return "result_reconcile"
    for name in ("run_id", "package_sha256", "strategy_class", "entry_order_id", "exit_order_id", "closed_at"):
        if type(row.get(name)) is not str or not row[name]:
            return "result_missing_or_invalid_" + name
    if any(type(row.get(k)) is not int or not 0 < row[k] <= 2**53-1 for k in ("sequence", "trade_id")):
        return "result_sequence_type_or_range"
    if row["sequence"] != row["trade_id"]:
        return "result_sequence_trade_id_mismatch"
    if type(row.get("event_id")) is not str or not 0 < len(row["event_id"]) <= 256:
        return "result_event_identity"
    if not re.fullmatch(r"[0-9a-f]{64}", row["package_sha256"]):
        return "result_package_hash"
    try:
        closed = datetime.fromisoformat(row["closed_at"].replace("Z", "+00:00"))
        if closed.tzinfo is None:
            return "result_closed_at_timezone"
    except ValueError:
        return "result_closed_at"

    return None


def current_result_error(row):
    """The CURRENT_GET path verifies the existing Hub v1 shape, not legacy hints."""
    error = result_error(row)
    if error:
        return error
    if row.get("event_type") != "ROUND_CLOSED" or row.get("mode") != "DRYRUN":
        return "result_event_type_or_mode"
    if row.get("pair") not in ("ETH/USDT:USDT", "BNB/USDT:USDT", "BTC/USDT:USDT"):
        return "result_pair"
    for field in ("entry_order_ids", "exit_order_ids"):
        values = row.get(field)
        if (type(values) is not list or not 1 <= len(values) <= 128
                or any(type(x) is not str or not x.startswith("dry_run_") or len(x) > 256 for x in values)
                or len(set(values)) != len(values)):
            return "result_order_list"
    if (row["entry_order_id"] != row["entry_order_ids"][0]
            or row["exit_order_id"] != row["exit_order_ids"][-1]
            or set(row["entry_order_ids"]) & set(row["exit_order_ids"])):
        return "result_order_binding"
    expected = "round-" + S.digest({"run_id": row["run_id"], "event_type": "ROUND_CLOSED", "sequence": row["trade_id"]})
    if row["event_id"] != expected:
        return "result_canonical_event_identity"
    if (type(row.get("snapshot_sha256")) is not str
            or not re.fullmatch(r"[0-9a-f]{64}", row["snapshot_sha256"])):
        return "result_snapshot_hash"
    try:
        at = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
        closed = datetime.fromisoformat(row["closed_at"].replace("Z", "+00:00"))
        if at.tzinfo is None or closed > at:
            return "result_observation_time"
    except (ValueError, TypeError, KeyError, AttributeError):
        return "result_observation_time"
    if row.get("qualification") != "NOT_EVALUATED":
        return "result_qualification_v1"
    return None


def valid_result(row):
    return result_error(row) is None


def result_key(row):
    return S.digest([row["run_id"], "ROUND_CLOSED", row["trade_id"]])


def _source(root, hub):
    path = root / "inbox/hub_status.json"
    raw = None
    if path.exists():
        if path.is_symlink() or path.stat().st_size > MAX_SOURCE:
            raise ValueError("feedback_source_boundary")
        raw = path.read_bytes()
        import json
        document = json.loads(raw)
        if hub is None:
            hub = document
        elif document != hub:
            raise ValueError("feedback_source_changed_retry_full_get")
    hub = {} if hub is None else hub
    if type(hub) is not dict or type(hub.get("simulation", {})) is not dict:
        raise ValueError("feedback_source_schema")
    representation = "HTTP_BODY_AS_RECEIVED" if raw is not None else "CANONICAL_CALLER_INPUT_NOT_WIRE"
    raw = S.canonical(hub) if raw is None else raw
    if len(raw) > MAX_SOURCE:
        raise ValueError("feedback_source_boundary")
    return hub, raw, representation


def _source_inventory(root):
    """Bounded immutable originals, raw or losslessly consolidated; no DB."""
    folder = root / "state/feedback_sources"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink():
        raise ValueError("feedback_source_directory")
    files = list(folder.iterdir())
    if len(files) > MAX_SOURCES + 2:  # one interrupted consolidation, not growth permission
        raise ValueError("feedback_source_budget")
    documents, locations, file_hashes = {}, {}, {}
    for path in files:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_SOURCE_BYTES:
            raise ValueError("feedback_source_directory")
        data = path.read_bytes()
        file_hashes[path] = S.digest(data)
        if re.fullmatch(r"[0-9a-f]{64}\.json", path.name):
            entries = [(path.name, data, None)]
        elif re.fullmatch(r"pack-[0-9a-f]{64}\.zip", path.name):
            if path.name != "pack-"+S.digest(data)+".zip":
                raise ValueError("feedback_source_archive_hash")
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    infos = archive.infolist()
                    if (len(infos) > MAX_SOURCE_DOCUMENTS or len({i.filename for i in infos}) != len(infos)
                            or sum(i.file_size for i in infos) > MAX_SOURCE_BYTES
                            or any(not re.fullmatch(r"[0-9a-f]{64}\.json", i.filename)
                                or not 0 < i.file_size <= MAX_SOURCE or i.flag_bits & 1
                                or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                                or ((i.external_attr >> 16) & 0o170000) not in (0, 0o100000)
                                for i in infos)):
                        raise ValueError("feedback_source_archive_boundary")
                    entries = [(i.filename, archive.read(i), S.digest(data)) for i in infos]
            except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error):
                raise ValueError("feedback_source_archive_integrity") from None
        else:
            raise ValueError("feedback_source_directory")
        for name, raw, container in entries:
            digest = name[:-5]
            if not 0 < len(raw) <= MAX_SOURCE or S.digest(raw) != digest:
                raise ValueError("feedback_source_archive_integrity")
            if digest in documents and documents[digest] != raw:
                raise ValueError("feedback_source_archive_integrity")
            documents[digest] = raw
            if len(documents)>MAX_SOURCE_DOCUMENTS or sum(map(len,documents.values()))>MAX_SOURCE_BYTES:
                raise ValueError("feedback_source_budget")
            locations[digest] = {"path": str(path.relative_to(root)), "sha256": digest, "bytes": len(raw)}
            # Pack hash is in the fixed filename; entry is original_sha+.json.
            # New refs need not repeat both64-byte identities in control state.
    if len(documents) > MAX_SOURCE_DOCUMENTS or sum(map(len, documents.values())) > MAX_SOURCE_BYTES:
        raise ValueError("feedback_source_budget")
    return documents, locations, file_hashes


def read_source(root, reference):
    """Read old raw refs and consolidated refs by original content hash.

    Frozen old pointers remain recoverable after compaction: the original
    digest is authoritative, not a now-retired container filename.
    """
    root = Path(root)
    digest = reference.get("sha256")
    size = reference.get("bytes")
    if type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}",digest) or type(size) is not int or not 0<size<=MAX_SOURCE:
        raise ValueError("feedback_source_reference_unavailable")
    folder = root/"state/feedback_sources"
    path = folder/(digest+".json")
    if path.is_file() and not path.is_symlink():
        if path.stat().st_size>MAX_SOURCE:
            raise ValueError("feedback_source_archive_integrity")
        raw = path.read_bytes()
        if len(raw)==size and S.digest(raw)==digest:
            return raw
        raise ValueError("feedback_source_archive_integrity")
    # The old container may have been superseded. Resolve the immutable
    # original hash in bounded packs, independently of unrelated unknown files.
    packs = list(folder.glob("pack-*.zip"))
    if folder.is_symlink() or len(packs)>MAX_SOURCES+2:
        raise ValueError("feedback_source_reference_unavailable")
    for pack in packs:
        if pack.is_symlink() or not pack.is_file() or pack.stat().st_size>MAX_SOURCE_BYTES:
            continue
        data=pack.read_bytes()
        if pack.name!="pack-"+S.digest(data)+".zip":
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                infos=archive.infolist()
                if len(infos)>MAX_SOURCE_DOCUMENTS or len({i.filename for i in infos})!=len(infos):
                    continue
                matches=[i for i in infos if i.filename==digest+".json"]
                if (not matches or matches[0].file_size!=size or matches[0].flag_bits&1
                        or matches[0].compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)):
                    continue
                raw=archive.read(matches[0])
                if len(raw)==size and S.digest(raw)==digest:
                    return raw
        except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error):
            continue
    raise ValueError("feedback_source_reference_unavailable")


def _consolidate_sources(root, state, documents, old_files):
    """Publish lossless pack, commit live refs, then remove redundant copies.

    Logical originals and retained bytes remain bounded. Transient duplication
    during atomic replacement is at most twice MAX_SOURCE_BYTES. Real capacity
    exhaustion is explicit backpressure, never silent deletion of originals.
    """
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for digest, raw in sorted(documents.items()):
            info = zipfile.ZipInfo(digest+".json", date_time=(1980,1,1,0,0,0))
            info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, raw)
    data = blob.getvalue()
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("feedback_source_budget")
    container = S.digest(data)
    target = root/"state/feedback_sources"/("pack-"+container+".zip")
    S.exclusive(target, data)
    if target.is_symlink() or target.read_bytes()!=data:
        raise ValueError("feedback_source_archive_integrity")
    def migrate(value):
        if isinstance(value, dict):
            if (type(value.get("path")) is str and value["path"].startswith("state/feedback_sources/")
                    and value.get("sha256") in documents):
                digest = value["sha256"]
                if value.get("bytes") != len(documents[digest]):
                    raise ValueError("feedback_source_archive_integrity")
                value.update(path=str(target.relative_to(root)))
                # Preserve v5 reference fields if already present, without
                # adding redundant derived fields to new compact references.
                if "entry" in value:
                    value["entry"]=digest+".json"
                if "container_sha256" in value:
                    value["container_sha256"]=container
            for child in list(value.values()):
                migrate(child)
        elif isinstance(value, list):
            for child in value:
                migrate(child)
    migrate(state)
    # No old file is removed before the durable state points at the complete,
    # hash-verified immutable pack. Interrupted old+pack duplicates are resumable.
    try:
        FeedbackStore(root).commit_all(state)
    except (ValueError,OSError):
        raise ValueError("feedback_source_reference_commit_failed") from None
    for path, before_hash in old_files.items():
        if path != target:
            if path.is_symlink() or S.file_hash(path) != before_hash:
                raise ValueError("feedback_source_changed_during_consolidation")
            path.unlink()
    return {d:{"path":str(target.relative_to(root)), "sha256":d, "bytes":len(raw)}
            for d,raw in documents.items()}


def _save_source(root, raw, representation, state=None):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_SOURCE:
        raise ValueError("feedback_source_boundary")
    documents, locations, files = _source_inventory(root)
    digest = S.digest(raw)
    if digest in documents and len(files)>MAX_SOURCES and state is not None:
        locations = _consolidate_sources(root,state,documents,files)
    if digest not in documents:
        if len(documents) >= MAX_SOURCE_DOCUMENTS or sum(map(len, documents.values()))+len(raw) > MAX_SOURCE_BYTES:
            raise ValueError("feedback_source_budget")
        if len(files) >= MAX_SOURCES or sum(p.stat().st_size for p in files)+len(raw) > MAX_SOURCE_BYTES:
            if state is None:
                raise ValueError("feedback_source_budget")
            documents[digest] = raw
            locations = _consolidate_sources(root, state, documents, files)
        else:
            path = root/"state/feedback_sources"/(digest+".json")
            S.exclusive(path, raw)
            locations[digest] = {"path":str(path.relative_to(root)), "sha256":digest, "bytes":len(raw)}
    return {**locations[digest], "representation":representation}


def rejection_key(row, reason):
    """Volatile observations never create another invalid business event.

    No complete run/trade identity means an explicit rejection-class bucket,
    not a claimed business event. This is finite even for malicious changing IDs.
    """
    if (type(row) is dict and type(row.get("run_id")) is str
            and 0 < len(row["run_id"]) <= 256 and row["run_id"].isascii()
            and type(row.get("trade_id")) is int and 0 < row["trade_id"] <= 2**53-1
            and row.get("event_id") == "round-"+S.digest({"run_id":row["run_id"],
                "event_type":"ROUND_CLOSED", "sequence":row["trade_id"]})):
        return S.digest(["INVALID_ROUND", row["run_id"], row["trade_id"]]), "BOUND_RUN_TRADE"
    return S.digest(["INVALID_UNIDENTIFIED_CLASS", reason]), "REJECTION_CLASS_NOT_BUSINESS_IDENTITY"


def _row_evidence(hub, raw, representation, row):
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
            "event":row, "event_canonical_sha256":S.digest(row),
            "source_get":{"path":"/api/research/status", "body_sha256":S.digest(raw),
                "body_bytes":len(raw), "body_representation":representation,
                "as_of":hub.get("generated_at","UNKNOWN"),
                "producer_id":hub.get("producer_id","UNKNOWN"),
                "row_pointer":"/simulation/result_events/"+str(index),
                "response_signature":"NOT_PROVIDED_BY_STATUS_V1",
                "retained_form":"PARSED_ROW_ONLY_NOT_ORIGINAL_HTTP_BODY"},
            "hub_ledger_refs":refs,
            "ledger_resolution":"MAIN_AUTHORIZED_HUB_LEDGER_ACCESS_REQUIRED" if refs else "UNKNOWN_NOT_PROVIDED",
            "historical_snapshot_replay":"NOT_GUARANTEED_BY_STATUS_V1"}
        return S.canonical(witness)
    except (TypeError,ValueError) as exc:
        if str(exc).startswith("feedback_source_"):
            raise
        raise ValueError("feedback_source_row_evidence_encoding") from None


def _migrate_rejection_index(root, state):
    """Index old rejection originals in place; never erase/rewrite their proof."""
    if state.get("rejection_identity_version") == 2:
        return
    import json
    index = state.setdefault("rejection_identity_index", {})
    for old_key, record in state.get("rejected_results",{}).items():
        if type(record) is not dict:
            state["rejection_migration_unresolved"] = True
            continue
        if record.get("reason") in ("SOURCE_BOUND_UNRESOLVED", "source_identity_conflict", "historical_identity_conflict"):
            continue
        try:
            original = json.loads(read_source(root, record["source_ref"]))
            if type(original) is dict and original.get("evidence_kind")=="STATUS_RESULT_ROW_CANONICAL_V1":
                rows=[original["event"]]
            else:
                rows = original.get("simulation",{}).get("result_events",[]) if type(original) is dict and "simulation" in original else [original]
            for row in rows:
                if S.digest(row) == record.get("raw_sha256"):
                    key,_ = rejection_key(row,record["reason"])
                    index.setdefault(key,old_key)
                    break
        except (ValueError, OSError, KeyError, TypeError):
            # Missing old evidence stays untouched/unresolved. Do not fabricate
            # an old identity from current rows or rewrite the original hash.
            state["rejection_migration_unresolved"] = True
    state["rejection_identity_version"] = 2


def _diagnostic_policy(root, row):
    """Only a fixed Main-issued exact binding permits diagnostic no-action."""
    policy = S.load(root / "freeze/feedback_policy.json", {})
    if not policy:
        return None
    if (type(policy) is not dict or policy.get("schema_version") != 1
            or type(policy.get("diagnostic_packages")) is not list):
        raise ValueError("feedback_policy_schema")
    for binding in policy["diagnostic_packages"]:
        if (type(binding) is not dict or set(binding) != {
                "package_sha256", "strategy_class", "reason", "evidence_ref"}
                or any(type(v) is not str or not v for v in binding.values())):
            raise ValueError("feedback_policy_binding")
        if (binding["package_sha256"] == row["package_sha256"]
                and binding["strategy_class"] == row["strategy_class"]):
            return binding
    return None


def consume(root=ROOT, hub=None, replenish=S.replenish):
    root = Path(root)
    source_fault = None
    try:
        hub, raw, representation = _source(root, hub)
    except (ValueError, OSError) as exc:
        source_fault = str(exc) if str(exc).startswith("feedback_") else "feedback_source_unavailable"
        hub, raw, representation = {}, None, None
    sim = hub.get("simulation") or {}
    rows = sim.get("result_events") or []
    if type(rows) is not list:
        source_fault, rows = "feedback_results_schema", []
    path = root / "state/feedback_consumed.json"
    report = {"checked_at": S.now(), "result_events": len(rows), "new_results": 0,
              "durably_received": 0, "received_from_current_get": 0, "received_from_legacy_pending": 0,
              "invalid_results": 0, "resumed_results": 0, "source_bound_unresolved": [],
              "source_unavailable_results": 0, "source_fault": source_fault,
              "legacy_pending_unresolved": None,
              "invalid_unretained": 0, "record_write_failures":[], "record_capacity_waits":0,
              "metadata_write_failed":False,
              "applied_results": 0, "diagnostic_no_action": 0, "successors": [],
              "source_identity_conflicts": [], "prepared_runs_are_observations": True}
    with S.lock(root / "state/.core-feedback.lock"):
        store=FeedbackStore(root)
        state = S.load(path, {"consumed": []})
        def metadata():
            try:store.commit_metadata(state);return True
            except (ValueError,OSError):
                report["metadata_write_failed"]=True;return False
        def commit(key):
            try:store.commit_key(state,key)
            except (ValueError,OSError) as exc:
                try:store.restore_key(state,key)
                except (ValueError,OSError):
                    for name in ('receptions','successor_followups','result_events','rejected_results'):
                        state.get(name,{}).pop(key,None)
                report["record_write_failures"].append({"result_key":key,"stage":"KEY_COMMIT",
                    "reason":str(exc) if isinstance(exc,ValueError) else "feedback_record_io"})
                return False
            metadata()
            return True
        state.setdefault("result_events", {})
        state.setdefault("cursor_by_run", {})
        if any(type(c) is not int or c < 0 for c in state["cursor_by_run"].values()):
            raise ValueError("historical_cursor_invalid")
        receptions = state.setdefault("receptions", {})
        rejected = state.setdefault("rejected_results", {})
        followups = state.setdefault("successor_followups", {})
        _migrate_rejection_index(root,state)
        state["cursor_semantics"] = "LEGACY_PRESERVED_NOT_A_TRANSPORT_WATERMARK"
        pending_value = state.get("pending_result")
        pending = pending_value if type(pending_value) is dict and type(pending_value.get("event")) is dict else None
        blocked_legacy = set()
        if pending_value is not None and pending is None:
            report["legacy_pending_unresolved"] = {"state":"LEGACY_PENDING_TYPE_UNRESOLVED",
                "type":type(pending_value).__name__, "value_sha256":S.digest(pending_value)}
        if pending and pending.get("parent") is not None and type(pending["parent"]) is not dict:
            report["legacy_pending_unresolved"] = {"state":"LEGACY_PENDING_PARENT_TYPE_UNRESOLVED",
                "type":type(pending["parent"]).__name__, "value_sha256":S.digest(pending["parent"])}
            if valid_result(pending["event"]):
                blocked_legacy.add(result_key(pending["event"]))
            pending = {**pending, "parent":{}}  # original pending_result is never overwritten
        if report["legacy_pending_unresolved"]:
            state["legacy_pending_migration"] = report["legacy_pending_unresolved"]
        legacy_rows = [pending["event"]] if pending and type(pending.get("event")) is dict else []
        snapshot_ref = None
        snapshot_error = source_fault
        legacy_refs = {}
        def source_ref():
            nonlocal snapshot_ref, snapshot_error
            if snapshot_ref is None and snapshot_error is None:
                try:
                    snapshot_ref = _save_source(root, raw, representation, state)
                except (ValueError,OSError) as exc:
                    error = str(exc) if isinstance(exc,ValueError) else "feedback_source_io"
                    if not error.startswith("feedback_source_"):
                        raise
                    snapshot_error = error
            if snapshot_error:
                report["source_fault"] = snapshot_error
            return snapshot_ref
        def finish_plan(key,plan):
            try:
                source=plan['source']
                if 'reference' in source:
                    ref=source['reference'];read_source(root,ref)
                else:
                    ref=_save_source(root,S.canonical(source['document']),source['representation'],state)
            except (ValueError,OSError) as exc:
                report['source_fault']=str(exc) if isinstance(exc,ValueError) else 'feedback_source_io'
                report['source_unavailable_results']+=1
                return False
            record={**plan['record'],'source_ref':ref}
            target='receptions' if plan['kind']=='RECEPTION' else 'rejected_results'
            state[target][key]=record
            if not commit(key):return False
            state.get('_feedback_ack_plans',{}).pop(key,None)
            if plan['kind']=='RECEPTION':
                report['durably_received']+=1
                report['received_from_current_get' if plan['record']['origin']=='CURRENT_GET'
                       else 'received_from_legacy_pending']+=1
            return True
        attempted_ack_keys=set()
        def stage(key,row,origin,record,kind='RECEPTION'):
            if key in attempted_ack_keys:return False
            attempted_ack_keys.add(key)
            try:
                if origin=='LEGACY_PENDING':source={'reference':legacy_refs[S.digest(row)]}
                elif state.get('first_full_get',{}).get('sha256')==S.digest(raw):
                    source={'reference':state['first_full_get']}
                else:source={'document':__import__('json').loads(_row_evidence(hub,raw,representation,row)),
                             'representation':'CANONICAL_PARSED_RESULT_ROW_NOT_HTTP_BODY'}
                plan=store.prepare_ack(key,{'kind':kind,'record':record,'source':source})
                if plan is None:
                    store.restore_key(state,key);return True
                state.setdefault('_feedback_ack_plans',{})[key]=plan
            except (ValueError,OSError) as exc:
                report['record_capacity_waits']+=1
                report['record_write_failures'].append({'result_key':key,'stage':'ACK_PREPARE',
                    'reason':str(exc) if isinstance(exc,ValueError) else 'feedback_record_io'})
                return False
            return finish_plan(key,plan)
        if "first_full_get" not in state:
            first = source_ref()
            if first is not None:
                state["first_full_get"] = first
                metadata()
        # A failed ACK retains its exact first row/source plan. Resume it even
        # with an empty/new GET, before observing a changed row of the same key.
        for key,plan in list(state.get('_feedback_ack_plans',{}).items()):
            attempted_ack_keys.add(key)
            finish_plan(key,plan)
        # Phase 1 is durable reception of ALL rows, independent of available work.
        for row, origin in [(r, "LEGACY_PENDING") for r in legacy_rows] + [(r, "CURRENT_GET") for r in rows]:
            if origin == "LEGACY_PENDING":
                legacy_raw = S.canonical(row)
                legacy_hash = S.digest(legacy_raw)
                try:
                    legacy_refs[legacy_hash] = _save_source(
                        root, legacy_raw, "CANONICAL_LEGACY_PENDING_EVENT_NOT_HTTP", state)
                except (ValueError,OSError) as exc:
                    error = str(exc) if isinstance(exc,ValueError) else "feedback_source_io"
                    if not error.startswith("feedback_source_"):
                        raise
                    # Keep the existing pending field intact. It remains the
                    # recoverable original, but is NOT an immutable source copy
                    # or a received event. This one row cannot starve new GETs.
                    old = rejected.setdefault(legacy_hash, {
                        "reason": "SOURCE_BOUND_UNRESOLVED", "origin": origin,
                        "first_seen_at": S.now(), "attempts": 0,
                        "raw_sha256": legacy_hash,
                        "source_ref": {"path": "state/feedback_consumed.json",
                            "state_field": "pending_result.event", "event_sha256": legacy_hash,
                            "bytes": len(legacy_raw),
                            "representation": "PRESERVED_PENDING_FIELD_NOT_IMMUTABLE_SOURCE_COPY"}})
                    old.update(attempts=old.get("attempts", 0)+1, last_seen_at=S.now(),
                               source_error=error, acknowledged=False)
                    report["source_bound_unresolved"].append({
                        "raw_sha256": legacy_hash, "origin": origin,
                        "reason": "SOURCE_BOUND_UNRESOLVED", "source_error": error})
                    commit(legacy_hash)
                    continue
            reason = current_result_error(row) if origin == "CURRENT_GET" else result_error(row)
            if reason:
                key, rejection_scope = rejection_key(row, reason)
                key = state.get("rejection_identity_index",{}).get(key,key)
                report["invalid_results"] += 1
                old = rejected.get(key)
                if old is None:
                    if len(rejected) >= MAX_REJECTIONS:
                        report["invalid_unretained"] += 1
                        continue
                    record = {"reason": reason, "first_seen_at": S.now(), "attempts": 1,
                        "raw_sha256": S.digest(row), "origin": origin, "identity_version":2,
                        "rejection_scope":rejection_scope}
                    stage(key,row,origin,record,'REJECTION')
                else:
                    old["attempts"] = old.get("attempts",1)+1
                    old["last_seen_at"] = S.now()
                    old["last_observed_sha256"] = S.digest(row)
                    old["last_reason"] = reason
                    commit(key)
                continue
            key = result_key(row)
            stable = {k: row.get(k) for k in IDENTITY_FIELDS}
            original = receptions.get(key)
            if original:
                conflicts = [k for k in IDENTITY_FIELDS if original["identity"].get(k) != stable[k]]
                if conflicts:
                    conflict_key = S.digest(stable)
                    old = rejected.get(conflict_key)
                    if old is None:
                        if len(rejected)>=MAX_REJECTIONS:
                            report["invalid_unretained"]+=1
                            report["source_identity_conflicts"].append({"result_key":key,"fields":conflicts})
                            continue
                        record = {"reason": "source_identity_conflict", "fields": conflicts,
                            "result_key": key, "first_seen_at": S.now(), "raw_sha256": S.digest(row),
                            "attempts": 1}
                        stage(conflict_key,row,origin,record,'REJECTION')
                    else:
                        old.update(attempts=old.get("attempts", 1)+1, last_seen_at=S.now())
                        commit(conflict_key)
                    report["source_identity_conflicts"].append({"result_key": key, "fields": conflicts})
                continue
            legacy_parent = (pending.get("parent", {}) if pending and valid_result(pending.get("event"))
                             and result_key(pending["event"]) == key else {})
            known = [state["result_events"].get(key, {}), followups.get(key, {}).get("parent", {}), legacy_parent]
            conflicts = sorted({field for old in known for field in IDENTITY_FIELDS
                                if field in old and old[field] != stable[field]})
            if conflicts:
                conflict_key = S.digest(stable)
                old = rejected.get(conflict_key)
                if old is None:
                    if len(rejected)>=MAX_REJECTIONS:
                        report["invalid_unretained"]+=1
                        report["source_identity_conflicts"].append({"result_key":key,"fields":conflicts})
                        continue
                    record = {"reason": "historical_identity_conflict", "fields": conflicts,
                        "result_key": key, "first_seen_at": S.now(), "raw_sha256": S.digest(row),
                        "attempts": 1}
                    stage(conflict_key,row,origin,record,'REJECTION')
                else:
                    old.update(attempts=old.get("attempts", 1)+1, last_seen_at=S.now())
                    commit(conflict_key)
                report["source_identity_conflicts"].append({"result_key": key, "fields": conflicts})
                continue
            record = {"identity": stable, "event": row, "received_at": S.now(),
                "origin": origin, "first_event_sha256": S.digest(row),
                "status": "DURABLY_RECEIVED", "application": "NOT_APPLIED"}
            stage(key,row,origin,record)
        # Existing status v1 bounds both runs and results without a full-stream
        # coverage proof/pagination. This records only VISIBLE projection receipt;
        # it is never a no-loss transport watermark or a per-run trade cursor.
        sources = sim.get("result_sources")
        complete = (sim.get("consumer_source") == "AVAILABLE"
                    and sim.get("result_truncated") is False and type(sources) is list
                    and all(type(s) is dict and s.get("state") == "OBSERVED" for s in sources)
                    and {r["run_id"] for r in rows if valid_result(r)} <= {s.get("run_id") for s in sources}
                    and type(hub.get("generated_at")) is str
                    and not report["invalid_results"] and not report["source_identity_conflicts"]
                    and not report["source_bound_unresolved"] and not report["source_fault"]
                    and not report["source_unavailable_results"] and not report["legacy_pending_unresolved"]
                    and not report['record_write_failures'] and not state.get('_feedback_record_errors'))
        transport = state.setdefault("transport", {})
        transport.update(mode="FULL_PROJECTION_RESCAN_NO_SEQUENCE_SKIP",
                         last_checked_at=S.now(), last_snapshot_sha256=S.digest(raw) if raw is not None else None,
                         needs_rescan=True, global_coverage="UNKNOWN_NO_FULL_STREAM_PAGINATION_V1",
                         visible_snapshot_complete=complete)
        report["reception_status"] = ("SOURCE_BOUND_UNRESOLVED" if (report["source_bound_unresolved"]
                                      or report["source_fault"] or report["source_unavailable_results"]
                                      or report["legacy_pending_unresolved"] or report["invalid_unretained"])
                                      else "VISIBLE_ROWS_DURABLY_CLASSIFIED")
        if complete:
            try:
                at = datetime.fromisoformat(hub["generated_at"].replace("Z", "+00:00"))
                if at.tzinfo is None:
                    raise ValueError("source_time_timezone")
                old_at = transport.get("last_visible_snapshot", {}).get("generated_at")
                newer = old_at is None or at >= datetime.fromisoformat(old_at.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                newer = False
            if newer:
                transport["last_visible_snapshot"] = {"generated_at": hub["generated_at"],
                    "sha256": S.digest(raw), "event_ids": sorted({S.event_identity(r) for r in rows})}
            else:
                transport["visible_snapshot_complete"] = False
        metadata()
        # Phase 2: retry durable per-event intents; no wait breaks this traversal.
        for key, received in list(receptions.items()):
            row = received["event"]
            advance_cursor(state, row["run_id"])
            if key in blocked_legacy:
                followups[key] = {**followups.get(key,{}), "status":"WAITING_IDENTITY_EVIDENCE",
                    "reason":"legacy_pending_parent_type", "checked_at":S.now()}
                commit(key)
                continue
            original = state["result_events"].get(key)
            historical_wait = bool(original and original.get("result") == "NO_UNTRIED_FROZEN_IS_CANDIDATE")
            if original and not historical_wait:
                received["status"] = ("SUCCESSOR_RESERVED" if followups.get(key, {}).get("status") == "SUCCESSOR_RESERVED"
                                      else "HISTORICAL_DISPOSITION_PRESERVED")
                received["historical_result_key"] = key
                received["application"] = original.get("application", "HISTORICAL_APPLICATION_UNKNOWN")
                if commit(key) and pending and valid_result(pending.get('event')) and result_key(pending['event'])==key:
                    if original.get('result')=='SUCCESSOR_RESERVED':
                        state.pop('pending_result',None);metadata()
                continue
            if followups.get(key, {}).get("status") in ("SUCCESSOR_RESERVED", "NO_ACTION_DIAGNOSTIC"):
                if pending and valid_result(pending.get('event')) and result_key(pending['event'])==key:
                    state.pop('pending_result',None);metadata()
                continue
            binding = _diagnostic_policy(root, row)
            parent = {"event_id": S.event_identity(row), "result_key": key, "run_id": row["run_id"],
                      "package_sha256": row["package_sha256"], "trade_id": row["trade_id"],
                      "result_type": "ROUND_CLOSED", "sequence": row["sequence"]}
            # A legacy reservation owns its exact parent; never repair it by substitution.
            legacy_parent = (pending.get("parent") if pending and valid_result(pending.get("event"))
                             and result_key(pending["event"]) == key else None)
            parent = followups.get(key, {}).get("parent", legacy_parent or parent)
            previous = followups.get(key, {})
            if historical_wait:
                missing = [field for field in ("event_id", "run_id", "sequence")
                           if original.get(field) in (None, "")]
                if missing:
                    followups[key] = {**previous, "status": "WAITING_IDENTITY_EVIDENCE", "parent": parent,
                        "reason": "historical_identity_missing", "fields": missing, "checked_at": S.now(),
                        "responsible_program": "Main original evidence reconciliation / producer.loop.SideWork rescan",
                        "next_check_utc": datetime.fromtimestamp(time.time()+30, timezone.utc).isoformat().replace("+00:00", "Z"),
                        "release_condition": "Original evidence corroborates missing legacy identity; no source substitution."}
                    report["source_identity_conflicts"].append({"result_key": key,
                        "reason": "historical_identity_missing", "fields": missing})
                    commit(key)
                    continue
            if binding:
                followups[key] = {**previous, "status": "NO_ACTION_DIAGNOSTIC", "parent": parent,
                    "reason": binding["reason"], "evidence_ref": binding["evidence_ref"],
                    "disposed_at": S.now(), "application": "NO_RESEARCH_ACTION", "G2_improvement": False}
                received["status"] = "DISPOSED_NO_ACTION"
                if commit(key):report["diagnostic_no_action"] += 1
                continue
            intent = {**previous, "status": "RESERVATION_INTENT", "parent": parent,
                      "intent_at": previous.get("intent_at", S.now()),
                      "historical_consumption_preserved": historical_wait}
            followups[key] = intent
            if not commit(key):continue  # durable intent before original supply side effect
            try:
                created = replenish(root, parent_feedback=parent, limit=1)
                wait = "WAITING_LEGAL_CANDIDATE" if not created else None
            except BlockingIOError:
                created, wait = [], "WAITING_READY_CAPACITY"
            if wait:
                followups[key] = {**intent, "status": wait,
                    "waiting_since": previous.get("waiting_since", S.now()), "checked_at": S.now(),
                    "next_check_utc": datetime.fromtimestamp(time.time()+30, timezone.utc).isoformat().replace("+00:00", "Z"),
                    "responsible_program": "producer.loop.SideWork",
                    "release_condition": "Original finite replenish returns an untried authorized candidate; no replay or OOS tuning."}
                report["waiting"] = "NO_UNTRIED_FROZEN_IS_CANDIDATE" if wait == "WAITING_LEGAL_CANDIDATE" else "bounded_ready_queue_full"
                commit(key)
                continue
            entry = {"event_id": S.event_identity(row), "run_id": row["run_id"], "sequence": row["sequence"],
                     "trade_id": row["trade_id"], "package_sha256": row["package_sha256"],
                     "consumed_at": S.now(), "successor_batches": sorted({j["batch_id"] for j in created}),
                     "successor_candidates": [j["candidate_hash"] for j in created],
                     "result": "SUCCESSOR_RESERVED", "application": "RESERVED_NOT_YET_APPLIED",
                     "successor_completion": "NOT_YET_OBSERVED", "G2_improvement": False}
            followups[key] = {**intent, **entry, "status": "SUCCESSOR_RESERVED", "parent": parent}
            if not historical_wait:
                state["result_events"][key] = entry
            received["status"] = "SUCCESSOR_RESERVED"
            if not commit(key):continue
            if pending and valid_result(pending.get("event")) and result_key(pending["event"]) == key:
                state.pop("pending_result", None);metadata()
            report["resumed_results" if historical_wait else "new_results"] += 1
            report["successors"].extend(entry["successor_batches"])
        report["truncated_source"] = bool(sim.get("result_truncated"))
        report["unverified_observations"] = len(sim.get("prepared_runs") or [])
        report["unresolved_historical_results"] = sum(
            e.get("result") == "NO_UNTRIED_FROZEN_IS_CANDIDATE"
            and followups.get(k, {}).get("status") not in ("SUCCESSOR_RESERVED", "NO_ACTION_DIAGNOSTIC")
            for k, e in state["result_events"].items())
        report["durable_total"] = len(receptions)
        report["rejected_total"] = len(rejected)
        report["diagnostic_no_action_total"] = sum(f.get("status") == "NO_ACTION_DIAGNOSTIC" for f in followups.values())
        report["waiting_legal_total"] = sum(f.get("status") == "WAITING_LEGAL_CANDIDATE" for f in followups.values())
        report["waiting_capacity_total"] = sum(f.get("status") == "WAITING_READY_CAPACITY" for f in followups.values())
        report["reserved_total"] = sum(f.get("status") == "SUCCESSOR_RESERVED" for f in followups.values())
        report["application_state"] = "RESERVATION_OR_NO_ACTION_ONLY_NOT_G2_EVIDENCE"
        report["cursor_semantics"] = state["cursor_semantics"]
        metadata()
        try:report['record_store']=store.usage()
        except (ValueError,OSError):report['record_store']={'state':'UNKNOWN_BLOCK_NEW_ACK'}
        report['record_read_failures']=state.get('_feedback_record_errors',[])
        if report['record_write_failures'] or report['record_read_failures']:
            report['reception_status']='CONTROL_RECORD_WAIT'
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args()
    try:
        print(S.canonical(consume(args.root)).decode())
        return 0
    except (ValueError, OSError, KeyError) as exc:
        print("feedback_error", type(exc).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
