"""R41: durable result reception precedes independent, idempotent disposition.

The published sequence remains trade_id; it is not a transport sequence.  Every
poll rescans the bounded projection. Legacy per-run cursors are preserved, never
used to skip events or to assert completeness. No economic benefit is inferred
from receipt, parent linkage or successor reservation.
"""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import re
import io
import zipfile
import zlib
from decimal import Decimal, InvalidOperation
import supply_core as S
from feedback_state import Store as FeedbackStore, status_source as _source, original_document, row_evidence as _row_evidence, successor_observation

ROOT = Path(__import__('os').getenv('QF_THIN_ROOT',str(Path(__file__).resolve().parents[1])))
MAX_SOURCE = 50000
MAX_SOURCES = 64
MAX_SOURCE_BYTES = 8 * 1024 * 1024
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
    if row.get("event_type") != "ROUND_CLOSED" or row.get("mode") not in ("DRYRUN","LIVE"):
        return "result_event_type_or_mode"
    if type(row.get('pair'))is not str or not re.fullmatch(r'[A-Z0-9]{1,20}/USDT:USDT',row['pair']):
        return "result_pair"
    for field in ("entry_order_ids", "exit_order_ids"):
        values = row.get(field)
        if (type(values) is not list or not 1 <= len(values) <= 128
                or any(type(x) is not str or len(x)>256 or not (x.startswith('dry_run_')if row['mode']=='DRYRUN'else re.fullmatch(r'[1-9][0-9]{0,39}',x)) for x in values)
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
            original = original_document(read_source(root, record["source_ref"]),record["source_ref"])
            if type(original) is dict and original.get("evidence_kind")=="STATUS_RESULT_ROW_CANONICAL_V1":
                rows=[original["event"]]
            else:
                rows = original.get("simulation",{}).get("result_events",[]) if type(original) is dict and "simulation" in original else [original]
            for row in rows:
                if S.digest(row) == record.get("raw_sha256"):
                    key,_ = rejection_key(row,record["reason"])
                    index.setdefault(key,old_key)
                    break
        except (ValueError, OSError, KeyError, TypeError) as exc:
            state.setdefault("rejection_migration_errors",{})[old_key] = (str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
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
        hub, raw, representation, source_identity = _source(root, hub)
    except (ValueError, OSError) as exc:
        source_fault = str(exc) if str(exc).startswith("feedback_") else "feedback_source_unavailable"
        hub, raw, representation, source_identity = {}, None, None, {}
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
                    snapshot_ref = {**_save_source(root, raw, representation, state),**source_identity}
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
                else:source={'document':__import__('json').loads(_row_evidence(hub,raw,representation,row,source_identity)),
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
            if received.get('origin') == 'SIGNED_CURSOR_TRANSPORT_V1':
                continue  # Remote cursor dispositions never enter snapshot replay.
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
        # Independently observe reserved successors, including when the current
        # Hub projection no longer contains their parent. Original ownership and
        # disposition stay unchanged; an accepted result does not prove effect.
        reserved = [(k, f) for k, f in followups.items() if f.get("status") == "SUCCESSOR_RESERVED"]
        report["successor_hub_verified_total"] = 0
        if reserved:
            jobs_fault = None
            try:
                # S.jobs() also finishes a pending batch intent. Observation
                # must leave that recovery to the original supply executor.
                with S.lock(root / "state/.core-write.lock"):
                    jobs = [dict(j) for j in S.state_locked(root)["supply"]["jobs"]]
            except (ValueError, OSError, KeyError, TypeError):
                jobs = []
                jobs_fault = {"state": "UNKNOWN", "reason": "successor_supply_state_unavailable"}
            for key, followup in reserved:
                try:
                    observed = jobs_fault or successor_observation(root, followup, jobs)
                except (ValueError, OSError, KeyError, TypeError):
                    observed = {"state": "UNKNOWN", "reason": "successor_evidence_unavailable"}
                if followup.get("successor_observation") != observed:
                    followup["successor_observation"] = observed
                    followup["successor_completion"] = observed["state"]
                    followup["completion_observed_at"] = S.now()
                    if observed["state"] == "ALL_HUB_VERIFIED" and "first_verified_successor" not in followup:
                        followup["first_verified_successor"] = {
                            "observed_at": followup["completion_observed_at"], "evidence": observed}
                    if not commit(key):
                        continue
                report["successor_hub_verified_total"] += observed["state"] == "ALL_HUB_VERIFIED"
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


# Signed cursor transport is a separate source from the legacy latest snapshot.
# It reuses the original keyed Store/lock, preserving all old maps and cursors.
TRANSPORT_OWNERS = ('local-01-qfthin', 'research-01')
NATIVE_ROUND_SOURCES = ('native_round_v1','native_round_details_v1')
TRANSPORT_EVENT_FIELDS = frozenset(('event_id','event_type','result_type','sequence','trade_id',
    'run_id','package_sha256','strategy_class','pair','mode','entry_order_id','exit_order_id',
    'entry_order_ids','exit_order_ids','closed_at','observed_at','reconcile','snapshot_sha256','qualification'))


def _round_execution(payload):
    if 'round_execution'not in payload:return None
    value=payload['round_execution']
    fields={'schema_version','kind','run_id','trade_id','event_id','package_sha256','source_sha256',
        'engine','timeframe_minutes','direction','currency','opened_at','closed_at','holding_seconds',
        'fills','fees','net_profit','funding_fees','stake_amount','net_profit_basis','fee_basis'}
    row=payload['event']
    live=row.get('mode')=='LIVE'
    if (type(value)is not dict or set(value)-{'entry_request_evidence'}not in(fields,fields|{'diagnostic_entry_id'}) or type(value['schema_version'])is not int
            or 'diagnostic_entry_id'in value and (type(value['diagnostic_entry_id'])is not str
                or re.fullmatch(r'qf-dp-[0-9a-f]{24}',value['diagnostic_entry_id'])is None)
            or value['schema_version']!=1 or value['kind']!=('NATIVE_LIVE_ROUND_EXECUTION_V1'if live else'NATIVE_DRYRUN_ROUND_EXECUTION_V1')
            or any(value[k]!=row[k]for k in('run_id','trade_id','event_id','package_sha256','closed_at'))
            or value['source_sha256']!=payload['source_ref']['sha256']
            or value['direction']not in('LONG','SHORT')or value['currency']!='USDT'
            or value['engine']not in('2026.9','2026.10','2026.11','UNKNOWN')
            or not(value['timeframe_minutes']=='UNKNOWN'or type(value['timeframe_minutes'])is int and 0<value['timeframe_minutes']<=1440)
            or value['net_profit_basis']!=('EXCHANGE_FILLS_MINUS_USDT_FEES_PLUS_FUNDING'if live else'NATIVE_CLOSE_PROFIT_ABS_INCLUDES_FEES_AND_FUNDING')
            or value['fee_basis']!=('EXCHANGE_ORDER_TRADES_AND_INCOME_RECEIPTS'if live else'NATIVE_DRYRUN_RECORDED_COST_NOT_EXCHANGE_CASH_FEE')):
        raise ValueError('feedback_round_execution_binding')
    def number(v,signed=False):
        if v=='UNKNOWN':return None
        if type(v)is not str or not 0<len(v)<=96:raise ValueError('feedback_round_execution_number')
        try:n=Decimal(v)
        except InvalidOperation:raise ValueError('feedback_round_execution_number')from None
        if not n.is_finite()or not signed and n<0 or len(n.as_tuple().digits)>64 or n and not -24<=n.adjusted()<=24:
            raise ValueError('feedback_round_execution_number')
        return n
    for name in('holding_seconds','stake_amount','net_profit','funding_fees'):
        number(value[name],signed=name in('net_profit','funding_fees'))
    if value['opened_at']!='UNKNOWN':
        at=datetime.fromisoformat(value['opened_at'].replace('Z','+00:00'))
        if at.tzinfo is None or at>datetime.fromisoformat(row['closed_at'].replace('Z','+00:00')):
            raise ValueError('feedback_round_execution_time')
        duration=datetime.fromisoformat(row['closed_at'].replace('Z','+00:00'))-at
        exact=Decimal(duration.days*86400+duration.seconds)+Decimal(duration.microseconds)/1000000
        if number(value['holding_seconds'])!=exact:raise ValueError('feedback_round_execution_time')
    if type(value['fees'])is not dict or set(value['fees'])!={'open','close'}:
        raise ValueError('feedback_round_execution_fee')
    for leg in value['fees'].values():
        if (type(leg)is not dict or set(leg)!={'amount','currency'}or type(leg['currency'])is not str
                or not (re.fullmatch(r'[A-Z0-9]{1,16}',leg['currency'])if live else leg['currency']in('USDT','UNKNOWN'))):
            raise ValueError('feedback_round_execution_fee')
        if leg['currency']=='UNKNOWN'and leg['amount']!='UNKNOWN':raise ValueError('feedback_round_execution_fee')
        number(leg['amount'])
    expected=[(leg.upper(),oid)for leg in('entry','exit')for oid in row[leg+'_order_ids']]
    if type(value['fills'])is not list or len(value['fills'])!=len(expected):raise ValueError('feedback_round_execution_fills')
    for fill,(leg,oid) in zip(value['fills'],expected):
        if type(fill)is not dict or set(fill)!={'leg','order_id','price','quantity'}or(fill['leg'],fill['order_id'])!=(leg,oid):
            raise ValueError('feedback_round_execution_fills')
        for k in('price','quantity'):
            n=number(fill[k])
            if n is not None and n<=0:raise ValueError('feedback_round_execution_fills')
    return value


FLAT_WITNESS = 'flat_entry_account_v1'
REQUEST_EXTENSIONS = {'nr_peer_inputs', FLAT_WITNESS}


def _without_flat_witness(execution):
    evidence = execution.get('entry_request_evidence')
    if type(evidence) is dict and FLAT_WITNESS in evidence:
        return dict(execution, entry_request_evidence={k:v for k,v in evidence.items() if k != FLAT_WITNESS})
    return execution


def _flat_entry_witness(payload, execution, request, body):
    """Read the Hub's bounded assertion against the already verified original entry request."""
    evidence = execution['entry_request_evidence']
    try:
        from producer.freqai_research import _commission_utc
        proof = evidence[FLAT_WITNESS]
        if (payload['source'] != 'native_round_v1' or payload['owner_producer_id'] != 'research-01'
                or payload['event']['mode'] != 'LIVE' or evidence['reason'] != 'COMPLETE'
                or len(S.canonical(execution)) > 12000 or type(proof) is not dict):
            return None
        plan = body['position_plan']
        policy = plan['policy']
        size = proof['source_bytes']
        expected = dict(request_sha256=request['body_sha256'], source_sha256=plan['source_sha256'],
            source_bytes=size, observed_at=plan['observed_at'], signal_at=body['signal_at'],
            reconciled=True, open_positions=0, open_orders=0)
        if (S.canonical(proof) != S.canonical(expected) or type(size) is not int or not 0 < size <= 4_000_000
                or not re.fullmatch(r'[0-9a-f]{64}', expected['source_sha256'])
                or plan['algorithm'] != policy['algorithm'] or policy['algorithm'] != 'FORECAST_HORIZON_EXPOSURE_V1'
                or type(policy['horizon_minutes']) is not int or policy['horizon_minutes'] != 60
                or type(policy['signal_ttl_seconds']) is not int or not 1 <= policy['signal_ttl_seconds'] <= 120):
            return None
        slot = _commission_utc(body['signal_at'])
        observed = _commission_utc(plan['observed_at'])
        filled = datetime.fromisoformat(execution['opened_at'].replace('Z','+00:00'))
        equity, available, reserved = (Decimal(str(plan[k])) for k in ('equity','available_before','unreflected_reservations'))
        if (all(n.is_finite() for n in (equity, available, reserved)) and min(equity,available) > 0 and reserved == 0
                and -20 <= (observed-slot).total_seconds() < policy['signal_ttl_seconds']
                and observed <= filled and 0 <= (filled-slot).total_seconds() <= 60):
            return expected
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, ImportError, RecursionError):
        pass
    return None


def _entry_request_evidence(payload):
    """Read optional original request text; never change signed input or disposition."""
    import hashlib,json
    kind='NATIVE_ENTRY_REQUEST_ORIGINALS_V1'
    def unknown(reason):
        return dict(schema_version=1,kind=kind,status='UNKNOWN',reason=reason,requests=[])
    try:
        execution=_round_execution(payload)
        if execution is None or 'entry_request_evidence'not in execution:
            return unknown('NOT_PROVIDED')
        value=execution['entry_request_evidence']
        if (type(value)is not dict or set(value)-REQUEST_EXTENSIONS!={'schema_version','kind','status','reason','requests'}
                or type(value['schema_version'])is not int or value['schema_version']!=1
                or value['kind']!=kind or value['status']not in('AVAILABLE','PARTIAL','UNKNOWN')
                or type(value['reason'])is not str or type(value['requests'])is not list):
            return unknown('EVIDENCE_SCHEMA_INVALID')
        base={key:item for key,item in value.items() if key not in REQUEST_EXTENSIONS}
        if len(S.canonical(dict(execution,entry_request_evidence=base)))>12000:
            return unknown('PROJECTION_BYTE_BUDGET')
        event=payload['event'];expected=set(event['entry_order_ids']);seen=set();requests=[]
        if len(value['requests'])>len(expected):return unknown('REQUEST_COVERAGE_INVALID')
        def unique(rows):
            result={}
            for key,item in rows:
                if key in result:raise ValueError('duplicate_json_key')
                result[key]=item
            return result
        def nonfinite(_):raise ValueError('nonfinite_json_number')
        for request in value['requests']:
            if (type(request)is not dict or set(request)!={'pair','order_id','client_id','body','body_sha256'}
                    or type(request['order_id'])is not str or request['order_id']not in expected
                    or request['order_id']in seen):
                return unknown('REQUEST_SCHEMA_OR_ORDER_INVALID')
            if (request['pair']!=event['pair'] or type(request['client_id'])is not str
                    or not request['client_id'] or type(request['body'])is not str):
                return unknown('REQUEST_IDENTITY_INVALID')
            raw=request['body'].encode('utf-8')
            if len(raw)>16384:return unknown('BODY_BYTE_BUDGET')
            if (type(request['body_sha256'])is not str
                    or hashlib.sha256(raw).hexdigest()!=request['body_sha256']):
                return unknown('BODY_SHA256_INVALID')
            try:
                body=json.loads(request['body'],object_pairs_hook=unique,parse_constant=nonfinite)
                # Ordinary finite floats/null inside original JSON are legal;
                # this also catches exponent overflow (1e999 -> inf).
                json.dumps(body,allow_nan=False)
                if type(body)is not dict:return unknown('BODY_JSON_INVALID')
            except (ValueError,TypeError,RecursionError):
                return unknown('BODY_JSON_INVALID')
            if (body.get('pair')!=event['pair'] or body.get('run_id')!=event['run_id']
                    or body.get('package_sha256')!=event['package_sha256']
                    or any(body.get(key)!=request['client_id']for key in('intent_id','client_order_id'))
                    or body.get('strategy_id')!=event['strategy_class']):
                return unknown('REQUEST_IDENTITY_INVALID')
            seen.add(request['order_id']);requests.append(dict(request))
        status=value['status']
        if (status=='AVAILABLE'and seen!=expected
                or status=='PARTIAL'and not(seen and seen<expected)
                or status=='UNKNOWN'and seen):
            return unknown('REQUEST_COVERAGE_INVALID')
        result = dict(schema_version=1,kind=kind,status=status,reason=value['reason'],requests=requests)
        if FLAT_WITNESS in value and status == 'AVAILABLE' and len(requests) == 1:
            proof = _flat_entry_witness(payload, execution, requests[0], body)
            if proof is not None:
                result[FLAT_WITNESS] = proof
        return result
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
        # Optional retained evidence cannot prevent the original fee/ACK path.
        # That path still independently enforces _round_execution's base fields.
        return unknown('ENTRY_REQUEST_EVIDENCE_INVALID')



# A package declares one prospective, fixed first-30 comparison. It does not
# grant economic qualification or change an already committed ACK/decision.
COMPARISON_RULE = 'FIRST30_NET_STAKE_SAME_FROZEN_CANDIDATE_V1'
TRANSPORT_APPLICATIONS = {'NO_CHANGE':'NO_RESEARCH_CHANGE',
    'NO_ACTION_DIAGNOSTIC':'NO_RESEARCH_CHANGE',
    'FOLLOWUP_REQUESTED':'DERIVE_UNTRIED_COMPARABLE',
    'DOWNGRADE_CANDIDATE':'BLOCK_CANDIDATE_PACKAGE',
    'REPLAY_PENDING':'REPLAY_BEFORE_FOLLOWUP'}


def _comparison_path(root, package):
    if type(package)is not str or re.fullmatch('[0-9a-f]{64}',package)is None:
        raise ValueError('feedback_comparison_package')
    import continuing_plan as C
    return C._safe(root,'freeze/feedback_comparisons/'+package+'.json')



def _comparison_funding(root, result, context):
    """Derive new evidence without rewriting an original UNKNOWN field."""
    from feedback_state import _json
    import continuing_plan as C
    raw={n:h for n,h in context['data_sha256'].items()if n.endswith('-funding_rate.json')}
    if not raw:return None
    base=Path(root).resolve();datadir=Path(context['config']['datadir'])
    def scoped(path):
        for prefix in(Path(root),base):
            try:relative=path.relative_to(prefix)
            except ValueError:continue
            return C._safe(root,str(relative))
        raise ValueError('feedback_comparison_source_outside_root')
    for name,digest in raw.items():
        source=scoped(datadir/'futures'/name)
        if not source.is_file()or S.file_hash(source)!=digest:
            raise ValueError('feedback_comparison_funding_source_changed')
    pairs=context['config'].get('exchange',{}).get('pair_whitelist',[])
    if len(pairs)!=1:return None
    verified=[]
    for row in result.get('runs',[]):
        evidence=row.get('metrics_evidence',{});artifact=evidence.get('artifact',{})
        path=Path(artifact.get('path',''))
        if not path.is_absolute()or not any(path.is_relative_to(prefix/'items'/result['item'])for prefix in(Path(root),base)):return None
        path=scoped(path)
        if (not path.is_file()or path.stat().st_size!=artifact.get('bytes')
                or not 0<path.stat().st_size<=16_000_000 or S.file_hash(path)!=artifact.get('sha256')):
            raise ValueError('feedback_comparison_original_ZIP_changed')
        with zipfile.ZipFile(path)as z:
            names=[v.filename for v in z.infolist()]
            if len(names)!=len(set(names))or sum(v.file_size for v in z.infolist())>64_000_000:
                raise ValueError('feedback_comparison_ZIP_boundary')
            name=evidence.get('report_member')
            if name not in names:return None
            report=z.read(name)
        if S.digest(report)!=evidence.get('report_sha256'):
            raise ValueError('feedback_comparison_original_report_changed')
        trades=_json(report).get('strategy',{}).get(result['strategy_class'],{}).get('trades')
        if type(trades)is not list or len(trades)!=row.get('metrics',{}).get('trades'):return None
        for trade in trades:
            if trade.get('pair')!=pairs[0]:return None
            for key in('funding_fees','fee_open','fee_close','profit_abs','stake_amount'):
                value=trade.get(key)
                if type(value)not in(int,float)or not Decimal(str(value)).is_finite():return None
            if trade['stake_amount']<=0 or trade['fee_open']<0 or trade['fee_close']<0:return None
        verified.append({'tag':row['tag'],'report_sha256':S.digest(report),
            'native_funding_total':str(sum(Decimal(str(v['funding_fees']))for v in trades))})
    return {'raw_funding_sha256':raw,'native_export_reports':verified}if len(verified)==7 else None


def freeze_package_comparison(root, result, package, context):
    """Called after real analysis gate, before a new full package is queued."""
    from feedback_state import _json
    from analysis_gate_v1 import require_pass
    require_pass(root,result)
    original=Path(root)/'items'/result['item']/'result.json'
    configured=result.get('configured_test_profile')=='R55_CONFIGURED_STUDY_TEST_V1'
    field='configured_result_sha256'if configured else'native_h9_result_sha256'
    if S.file_hash(original)!=result[field]:
        raise ValueError('feedback_comparison_original_result')
    stages=[result['main'],result['cost2x'],*result['walk_forward']]
    # Thirty closes alone never suffice: the frozen research reference also
    # needs all five folds, doubled costs, real analysis, and known funding.
    def enough(row):
        m=row.get('metrics',{})
        return (row.get('exit_code')==0 and row.get('resource_stop')is None
            and type(m.get('trades'))is int and m['trades']>=30
            and type(m.get('Absolute profit'))in(int,float)
            and Decimal(str(m['Absolute profit'])).is_finite()
            and Decimal(str(m['Absolute profit']))>0)
    reference_positive=(len(stages)==7 and all(enough(r)for r in stages)
        and result.get('actual_engine',{}).get('freqtrade')=='2026.10')
    funding=_comparison_funding(root,result,context)if reference_positive else None
    eligible=reference_positive and funding is not None
    pair=context.get('pair')
    if pair is None:
        cfg=S.load(context['config_path']);pairs=cfg.get('exchange',{}).get('pair_whitelist',[])
        if len(pairs)!=1:raise ValueError('feedback_comparison_pair')
        pair=pairs[0]
    expected={'schema_version':1,'rule':COMPARISON_RULE,'package_sha256':package,
        'producer_id':'research-01','family':context['family']if configured else S.family(result['param_id']),
        'pair':pair,'strategy_class':result['strategy_class'],'engine':'2026.10',
        'timeframe_minutes':60,'direction':'LONG','minimum_comparable_rounds':30,
        'reference_result_sha256':S.file_hash(original),'item':result['item'],
        'baseline_economic_sufficient':bool(eligible),'funding_provenance':funding,'expected_net_direction':'POSITIVE',
        'qualification':'NOT_GRANTED','family_elimination':False}
    path=_comparison_path(root,package)
    if path.exists():
        prior=_comparison(root,package)
        if {k:v for k,v in prior.items()if k not in('declared_at','after_cursor')}!=expected:
            raise ValueError('feedback_comparison_frozen_conflict')
        return prior
    # A new package is declared before it can reach Hub. A lost declaration
    # from an old published package must be restored, never recreated late.
    with S.lock(Path(root)/'state/.core-write.lock'):
        ledger=Path(root)/'records/qfthin_research.jsonl'
        if ledger.exists():
            for row in S.journal_rows(ledger,decode=_json):
                if row.get('classification')=='RESEARCH_PACKAGE'and row.get('manifest_idempotency_hash')==package:
                    raise ValueError('feedback_comparison_prior_package_requires_original')
    value=dict(expected,declared_at=S.now(),after_cursor=transport_cursor(root)['fetch_cursor'])
    S.exclusive(path,S.canonical(value)+b'\n');return value


def _comparison(root, package):
    path=_comparison_path(root,package)
    if not path.exists():return None
    value=S.load(path)
    if (type(value)is not dict or value.get('schema_version')!=1
            or value.get('rule')!=COMPARISON_RULE or value.get('package_sha256')!=package
            or value.get('producer_id')!='research-01' or value.get('engine')!='2026.10'
            or value.get('timeframe_minutes')!=60 or value.get('direction')!='LONG'
            or value.get('minimum_comparable_rounds')!=30
            or value.get('family')not in('trend','breakout','mean_reversion')
            or type(value.get('baseline_economic_sufficient'))is not bool
            or value.get('expected_net_direction')!='POSITIVE'
            or value.get('qualification')!='NOT_GRANTED' or value.get('family_elimination')is not False
            or type(value.get('after_cursor'))is not int or value['after_cursor']<0
            or type(value.get('declared_at'))is not str):
        raise ValueError('feedback_comparison_frozen_schema')
    proof=value.get('funding_provenance')
    if value['baseline_economic_sufficient'] and (type(proof)is not dict
            or not proof.get('raw_funding_sha256') or type(proof.get('native_export_reports'))is not list
            or [r.get('tag')for r in proof['native_export_reports']]!=['main','cost2x','wf1','wf2','wf3','wf4','wf5']):
        raise ValueError('feedback_comparison_funding_provenance')
    at=datetime.fromisoformat(value['declared_at'].replace('Z','+00:00'))
    if at.tzinfo is None:raise ValueError('feedback_comparison_time')
    return value


def _economic_disposition(root, payload, sequence, state):
    execution=_round_execution(payload)
    if execution.get('diagnostic_entry_id'):
        return {'status':'NO_ACTION_DIAGNOSTIC','application':'NO_RESEARCH_CHANGE',
            'reason':'DAILY_DIAGNOSTIC_COST_ONLY','G2_improvement':False,'comparable_rounds':0,
            'native_net_profit':execution['net_profit'],'holding_seconds':execution['holding_seconds'],
            'execution_sha256':S.digest(execution)}
    replay = _bar_replay_disposition(root, payload, sequence)
    if replay is not None:return replay
    execution=_round_execution(payload);row=payload['event']
    rule=_comparison(root,row['package_sha256'])
    base={'native_net_profit':execution['net_profit'],'holding_seconds':execution['holding_seconds'],
        'execution_sha256':S.digest(execution),'minimum_comparable_rounds':30,
        'baseline_economic_qualification':'NOT_ESTABLISHED','comparable_rounds':0}
    if rule is None:
        # Preserve observed comparable counts on the old NO_CHANGE path;
        # absence of a prospective declaration still forbids any decision.
        def observed(p):
            x=p.get('round_execution');e=p.get('event',{})
            return (type(x)is dict and not x.get('diagnostic_entry_id')
                and p.get('owner_producer_id')==payload['owner_producer_id']
                and p.get('source')in NATIVE_ROUND_SOURCES
                and all(e.get(k)==row[k]for k in('package_sha256','strategy_class','pair'))
                and all(x.get(k)==execution[k]for k in('engine','timeframe_minutes','direction'))
                and all(x.get(k)!='UNKNOWN'for k in('net_profit','stake_amount','holding_seconds'))
                and Decimal(x['stake_amount'])>0
                and all(f[k]!='UNKNOWN'for f in x['fills']for k in('price','quantity'))
                and all(f['amount']!='UNKNOWN'and f['currency']=='USDT'for f in x['fees'].values()))
        candidates=[payload]+[r.get('payload',{})for r in state.get('receptions',{}).values()]
        base['comparable_rounds']=len({(p['owner_producer_id'],p['event']['package_sha256'],p['event']['run_id'],p['event']['trade_id'])
            for p in candidates if observed(p)})
        return dict(base,reason='FROZEN_COMPARISON_NOT_REGISTERED')
    ref={'package_sha256':row['package_sha256'],'sha256':S.file_hash(_comparison_path(root,row['package_sha256']))}
    base.update(comparison_ref=ref,baseline_economic_qualification='REFERENCE_READY'if rule['baseline_economic_sufficient']else'INSUFFICIENT')
    def comparable(p,seq):
        x=_round_execution(p) if 'round_execution'in p else None;e=p.get('event',{})
        return (x is not None and not x.get('diagnostic_entry_id') and seq>rule['after_cursor']
            and p.get('owner_producer_id')==rule['producer_id'] and p.get('source')in NATIVE_ROUND_SOURCES
            and all(e.get(k)==rule[k]for k in('package_sha256','strategy_class','pair'))
            and all(x.get(k)==rule[k]for k in('engine','timeframe_minutes','direction'))
            and datetime.fromisoformat(x['closed_at'].replace('Z','+00:00'))>=datetime.fromisoformat(rule['declared_at'].replace('Z','+00:00'))
            and all(x[k]!='UNKNOWN'for k in('net_profit','stake_amount','holding_seconds','funding_fees','opened_at'))
            and Decimal(x['stake_amount'])>0
            and all(f[k]!='UNKNOWN'for f in x['fills']for k in('price','quantity'))
            and all(f['amount']!='UNKNOWN'and f['currency']=='USDT'for f in x['fees'].values()))
    if not comparable(payload,sequence):return dict(base,reason='COMPARABLE_NATIVE_FIELDS_INSUFFICIENT')
    candidates=[(r.get('transport_sequence',0),r.get('payload',{}))for r in state.get('receptions',{}).values()]
    candidates.append((sequence,payload));unique={};samples=[]
    for seq,p in sorted(candidates,key=lambda v:v[0]):
        if not comparable(p,seq):continue
        x=p['round_execution'];identity=(p['owner_producer_id'],x['package_sha256'],x['run_id'],x['trade_id'])
        if identity in unique:continue
        unique[identity]=seq;samples.append((seq,p))
    base['comparable_rounds']=len(samples)
    if len(samples)<30 or not rule['baseline_economic_sufficient']:
        return dict(base,reason='COMPARABLE_ECONOMIC_EVIDENCE_INSUFFICIENT')
    # Exactly the first fixed sample decides once. Later closes cannot turn a
    # losing first sample into a winning one or request repeated children.
    if sequence!=samples[29][0]:return dict(base,reason='FROZEN_FIRST_SAMPLE_ALREADY_DECIDED')
    first=samples[:30];mean=sum(Decimal(p['round_execution']['net_profit'])/Decimal(p['round_execution']['stake_amount'])for _,p in first)/30
    base.update(sample_events=[{'sequence':seq,'event_id':p['event']['event_id']}for seq,p in first],
        mean_net_stake=str(mean),family=rule['family'],pair=rule['pair'],family_elimination=False)
    if mean>0:return dict(base,status='FOLLOWUP_REQUESTED',application='DERIVE_UNTRIED_COMPARABLE',reason='FROZEN_COMPARABLE_NET_SAME_DIRECTION')
    if mean<0:return dict(base,status='DOWNGRADE_CANDIDATE',application='BLOCK_CANDIDATE_PACKAGE',reason='FROZEN_COMPARABLE_NET_OPPOSITE_DIRECTION')
    return dict(base,reason='FROZEN_COMPARABLE_NET_ZERO')


def _disposition_valid(root, decision, scope):
    if (type(scope)is not list or len(scope)!=4 or scope[0]not in TRANSPORT_OWNERS
            or scope[1]not in NATIVE_ROUND_SOURCES or any(type(v)is not str for v in scope)
            or type(decision)is not dict or decision.get('scope_identity')!=scope
            or decision.get('application')!=TRANSPORT_APPLICATIONS.get(decision.get('status'))
            or decision.get('G2_improvement')is not False):return False
    replay_ref=decision.get('replay_rule_ref')
    if decision.get('status')=='REPLAY_PENDING':
        if not isinstance(replay_ref,dict):return False
        rule=_bar_replay_rule(root,replay_ref.get('package_sha256'))
        return rule is not None and S.file_hash(_bar_rule_path(root,rule['package_sha256']))==replay_ref.get('sha256')
    ref=decision.get('comparison_ref')
    if ref is not None:
        rule=_comparison(root,ref.get('package_sha256'))
        if rule is None or S.file_hash(_comparison_path(root,rule['package_sha256']))!=ref.get('sha256'):
            raise ValueError('feedback_comparison_original_changed')
    if decision.get('status')in('FOLLOWUP_REQUESTED','DOWNGRADE_CANDIDATE'):
        if (ref is None or rule['baseline_economic_sufficient']is not True
                or decision.get('comparable_rounds')<30 or len(decision.get('sample_events',[]))!=30
                or decision.get('family')!=rule['family']or decision.get('pair')!=rule['pair']
                or decision.get('family_elimination')is not False):return False
    return True


def native_followup_requests(root, *, errors=None):
    state=S.load(Path(root)/'state/feedback_consumed.json',{})
    errors=[]if errors is None else errors
    errors.extend(dict(e,source='feedback_records_v1')for e in state.get('_feedback_record_errors',[]))
    out=[]
    for key,d in state.get('successor_followups',{}).items():
        try:
            if d.get('status')!='FOLLOWUP_REQUESTED':continue
            reception=state.get('receptions',{}).get(key,{})
            saved=FeedbackStore(root).record(key)
            scope=d.get('scope_identity')
            if (not _disposition_valid(root,d,scope) or key!='signed-cursor-'+S.digest(scope)
                    or reception.get('scope_identity')!=scope
                    or reception.get('payload_sha256')!=S.digest(reception.get('payload',{}))
                    or type(saved)is not dict or saved.get('ack_plan')is not None
                    or any(saved.get(k)!=state.get(k,{}).get(key)for k in('receptions','successor_followups','result_events'))):
                raise ValueError('feedback_native_parent_not_durable')
            raw=_transport_read(root,reception['source_ref'])
            from feedback_state import _json
            doc=_json(raw);validate_transport_page(doc,doc.get('after_cursor'),128)
            if not any(e['sequence']==reception['transport_sequence']and e['payload']==reception['payload']for e in doc['events']):
                raise ValueError('feedback_native_parent_original_missing')
            out.append({'feedback_key':key,'scope_identity':scope,'decision_sha256':S.digest(d),
                'family':d['family'],'pair':d['pair'],'event_id':d['event_id'],'run_id':d['run_id']})
        except (ValueError,KeyError,TypeError,AttributeError)as exc:
            errors.append({'feedback_key':key,'reason':str(exc)[:256]})
    out.extend(_replay_followup_requests(root,errors=errors))
    return sorted(out,key=lambda v:v['feedback_key'])


def candidate_downgraded(root, item, result_sha):
    state=S.load(Path(root)/'state/feedback_consumed.json',{})
    if state.get('_feedback_record_errors'):raise ValueError('feedback_record_inspect_required')
    for decision in state.get('successor_followups',{}).values():
        if decision.get('status')!='DOWNGRADE_CANDIDATE':continue
        if not _disposition_valid(root,decision,decision.get('scope_identity')):
            raise ValueError('feedback_downgrade_not_durable')
        rule=_comparison(root,decision['comparison_ref']['package_sha256'])
        if rule['item']==item and rule['reference_result_sha256']==result_sha:return True
    return False


def validate_native_parent(root, parent, family, pair):
    if parent not in native_followup_requests(root) or parent.get('family')!=family or parent.get('pair')!=pair:
        raise ValueError('feedback_native_parent_binding')
    return parent


def _transport_state(root):
    store = FeedbackStore(root)
    state = S.load(Path(root)/'state/feedback_consumed.json', {'consumed':[]})
    if state.get('_feedback_record_errors'):
        raise ValueError('feedback_record_inspect_required')
    transport = state.setdefault('transport', {})
    if type(transport) is not dict:
        raise ValueError('feedback_transport_metadata')
    meta = transport.setdefault('signed_cursor_v1', {'schema_version':1,'actor':'research-01',
        'handled_cursor':0,'fetch_cursor':0,'remote_ack_cursor':0,'pending_ack':None})
    if (type(meta) is not dict or type(meta.get('schema_version')) is not int or meta['schema_version']!=1
            or meta.get('actor')!='research-01' or any(type(meta.get(k)) is not int or not 0<=meta[k]<2**63
            for k in ('handled_cursor','fetch_cursor','remote_ack_cursor'))
            or meta['fetch_cursor']>meta['handled_cursor']):
        raise ValueError('feedback_transport_cursor')
    return store,state,meta


def _transport_file(root, kind, raw):
    root=Path(root);folder=root/'state/feedback_transport_v1'
    for current in (folder,folder.parent):
        if current.is_symlink():raise ValueError('feedback_transport_symlink')
    folder.mkdir(parents=True,exist_ok=True)
    files=list(folder.iterdir())
    if len(files)>=MAX_SOURCE_DOCUMENTS or any(p.is_symlink()or not p.is_file()for p in files):
        raise ValueError('feedback_transport_storage_bound')
    target=folder/(kind+'-'+S.digest(raw)+'.json')
    if len(raw)>MAX_SOURCE or sum(p.stat().st_size for p in files)+(0 if target.exists()else len(raw))>MAX_SOURCE_BYTES:
        raise ValueError('feedback_transport_storage_bound')
    S.exclusive(target,raw)
    return {'path':str(target.relative_to(root)),'sha256':S.digest(raw),'bytes':len(raw),
            'representation':'SIGNED_CURSOR_HTTP_BODY_AS_RECEIVED'}


def _transport_read(root, ref):
    if (type(ref) is not dict or type(ref.get('path')) is not str
            or not re.fullmatch(r'state/feedback_transport_v1/(?:page|ack|receipt)-[0-9a-f]{64}\.json',ref['path'])):
        raise ValueError('feedback_transport_reference')
    path=Path(root)/ref['path']
    if path.parent.is_symlink()or path.is_symlink()or not path.is_file()or path.stat().st_size!=ref.get('bytes')or path.stat().st_size>MAX_SOURCE:
        raise ValueError('feedback_transport_reference')
    raw=path.read_bytes()
    if S.digest(raw)!=ref.get('sha256'):raise ValueError('feedback_transport_reference_hash')
    return raw


def transport_cursor(root):
    with S.lock(Path(root)/'state/.core-feedback.lock'):
        _,_,meta=_transport_state(root)
        return dict(meta)


def transport_rewind_ack(root, server_cursor):
    """A restored Hub ACK is replayed from durable local records, never skipped."""
    with S.lock(Path(root)/'state/.core-feedback.lock'):
        store,state,meta=_transport_state(root)
        if meta['pending_ack'] is not None:raise ValueError('feedback_ack_pending_before_rewind')
        if type(server_cursor)is not int or not 0<=server_cursor<meta['remote_ack_cursor']:
            raise ValueError('feedback_ack_rewind_scope')
        meta.update(fetch_cursor=min(server_cursor,meta['handled_cursor']),remote_ack_cursor=server_cursor,
            recovery='SERVER_ACK_ROLLBACK_REPLAY_DURABLE_KEYS',recovery_at=S.now())
        store.commit_metadata(state)


def validate_transport_page(doc, after, limit=64):
    keys={'schema_version','producer_id','after_cursor','next_cursor','events','has_more',
          'ack_cursor','ack_allowed','deletion_enabled','unacknowledged_retention_days_at_least'}
    if (type(doc)is not dict or set(doc)!=keys or type(doc.get('schema_version'))is not int
            or doc['schema_version']!=1 or doc.get('producer_id')!='research-01'
            or type(doc.get('after_cursor'))is not int or doc['after_cursor']!=after
            or type(doc.get('next_cursor'))is not int or not after<=doc['next_cursor']<2**63
            or type(doc.get('ack_cursor'))is not int or not 0<=doc['ack_cursor']<2**63
            or type(doc.get('has_more'))is not bool or doc.get('ack_allowed')is not True
            or doc.get('deletion_enabled')is not False
            or type(doc.get('unacknowledged_retention_days_at_least'))is not int
            or doc['unacknowledged_retention_days_at_least']<7
            or type(doc.get('events'))is not list or len(doc['events'])>limit):
        raise ValueError('feedback_transport_page_schema')
    previous=after
    for entry in doc['events']:
        if (type(entry)is not dict or set(entry)!={'sequence','payload'}
                or type(entry['sequence'])is not int or not previous<entry['sequence']<2**63):
            raise ValueError('feedback_transport_outer_sequence')
        previous=entry['sequence'];payload=entry['payload']
        fields={'owner_producer_id','source','event','source_ref','control_sha256','original_record_sha256'}
        if (type(payload)is not dict or set(payload)not in(fields,fields|{'round_execution'},fields|{'round_execution','execution_details_of'})
                or payload['owner_producer_id']not in TRANSPORT_OWNERS or payload['source']not in NATIVE_ROUND_SOURCES
                or any(type(payload[k])is not str or not re.fullmatch('[0-9a-f]{64}',payload[k])
                       for k in ('control_sha256','original_record_sha256'))):
            raise ValueError('feedback_transport_payload')
        ref=payload['source_ref'];event=payload['event']
        if (type(ref)is not dict or set(ref)!={'kind','sha256','bytes'}
                or ref['kind']!='research_feedback_sources_v1' or type(ref['bytes'])is not int
                or not 0<ref['bytes']<=2**53-1 or type(ref['sha256'])is not str
                or not re.fullmatch('[0-9a-f]{64}',ref['sha256'])
                or type(event)is not dict or set(event)!=TRANSPORT_EVENT_FIELDS or current_result_error(event)):
            raise ValueError('feedback_transport_original_event')
        detail=payload.get('execution_details_of')
        if payload['source']=='native_round_details_v1':
            if (type(detail)is not dict or set(detail)!={'sequence','payload_sha256'}
                    or type(detail['sequence'])is not int or not 0<detail['sequence']<entry['sequence']
                    or type(detail['payload_sha256'])is not str or not re.fullmatch('[0-9a-f]{64}',detail['payload_sha256'])
                    or payload['owner_producer_id']!='research-01' or 'round_execution'not in payload):
                raise ValueError('feedback_execution_details_link')
        elif 'execution_details_of'in payload:raise ValueError('feedback_execution_details_source')
        _round_execution(payload)
    if doc['next_cursor']!=previous or not doc['events']and doc['has_more']:
        raise ValueError('feedback_transport_no_progress')
    return doc


def _same_transport_payload(original, replayed):
    """Only an optional field's presence may vary across a restored projection."""
    if S.canonical(original)==S.canonical(replayed):return True
    if type(original)is not dict or type(replayed)is not dict:return False
    left,right=original.get('round_execution'),replayed.get('round_execution')
    if type(left)is not dict or type(right)is not dict:return False
    left,right=dict(left),dict(right)
    if ('entry_request_evidence'in left)!=('entry_request_evidence'in right):
        left.pop('entry_request_evidence',None);right.pop('entry_request_evidence',None)
    else:
        a,b=left.get('entry_request_evidence'),right.get('entry_request_evidence')
        if type(a)is not dict or type(b)is not dict:return False
        one_sided = REQUEST_EXTENSIONS & (a.keys() ^ b.keys())
        left['entry_request_evidence']={k:v for k,v in a.items() if k not in one_sided}
        right['entry_request_evidence']={k:v for k,v in b.items() if k not in one_sided}
    return S.canonical(dict(original,round_execution=left))==S.canonical(dict(replayed,round_execution=right))


def receive_transport_page(root, raw, after, *, limit=64):
    """Durable original page + one keyed disposition, then prepare a remote ACK.

    A prospective fixed sample may request an untried child or downgrade only
    its candidate. Missing/insufficient evidence stays NO_CHANGE; G2 is separate.
    """
    import json
    from feedback_state import _json
    doc=validate_transport_page(_json(raw),after,limit)
    witnessed_page_fits = len(S.canonical(doc['events'])) <= 40000
    with S.lock(Path(root)/'state/.core-feedback.lock'):
        store,state,meta=_transport_state(root)
        if meta['pending_ack']is not None:raise ValueError('feedback_ack_pending')
        if meta['fetch_cursor']!=after:raise ValueError('feedback_transport_cursor_conflict')
        ref=_transport_file(root,'page',raw)
        identities=[];dispositions=[]
        for entry in doc['events']:
            payload=entry['payload'];row=payload['event']
            if payload['source']=='native_round_details_v1':
                detail=payload['execution_details_of']
                original_scope=[payload['owner_producer_id'],'native_round_v1',row['run_id'],row['event_id']]
                prior=state.get('receptions',{}).get('signed-cursor-'+S.digest(original_scope),{})
                expected={k:v for k,v in payload.items()if k not in('round_execution','execution_details_of')}
                expected['source']='native_round_v1'
                original=prior.get('payload',{})
                base={k:v for k,v in original.items()if k!='round_execution'}
                if (prior.get('transport_sequence')!=detail['sequence']
                        or prior.get('payload_sha256')!=S.digest(original)
                        or S.digest(base)!=detail['payload_sha256'] or base!=expected
                        or 'round_execution'in original and original['round_execution']!=payload['round_execution']):
                    raise ValueError('feedback_execution_details_original_missing_or_changed')
            scope=[payload['owner_producer_id'],payload['source'],row['run_id'],row['event_id']]
            key='signed-cursor-'+S.digest(scope)
            prior=state.setdefault('receptions',{}).get(key)
            if prior is not None:
                if (prior.get('payload_sha256')!=S.digest(prior.get('payload'))
                        or not _same_transport_payload(prior.get('payload'),payload)
                        or prior.get('transport_sequence')!=entry['sequence']):
                    raise ValueError('feedback_transport_identity_conflict')
                decision=state.get('successor_followups',{}).get(key)
                if not _disposition_valid(root,decision,scope):
                    raise ValueError('feedback_transport_disposition_unresolved')
            else:
                diagnostic=_diagnostic_policy(root,row)
                decision={'status':'NO_ACTION_DIAGNOSTIC'if diagnostic else'NO_CHANGE',
                    'reason':diagnostic['reason']if diagnostic else'ROUND_CLOSED_V1_HAS_NO_ECONOMIC_RESEARCH_INSTRUCTION',
                    'application':'NO_RESEARCH_CHANGE','G2_improvement':False,'disposed_at':S.now(),
                    'scope_identity':scope,'event_id':row['event_id'],'run_id':row['run_id']}
                execution=_round_execution(payload)
                if execution is not None:
                    detail=_economic_disposition(root,payload,entry['sequence'],state)
                    if diagnostic:
                        detail={k:v for k,v in detail.items()if k not in('status','application')}
                        detail['reason']=diagnostic['reason']
                    decision.update(detail)
                record={'origin':'SIGNED_CURSOR_TRANSPORT_V1','scope_identity':scope,'event':row,
                    'payload':payload,'payload_sha256':S.digest(payload),'transport_sequence':entry['sequence'],
                    'source_ref':ref,'received_at':S.now(),'status':'DURABLY_DISPOSED','application':decision['application']}
                if execution is not None and 'entry_request_evidence'in execution:
                    inputs=_entry_request_evidence(payload)
                    record['entry_input_observation']={k:inputs[k]for k in('status','reason')}
                    record['entry_input_observation']['request_sha256']=[r['body_sha256']for r in inputs['requests']]
                    if FLAT_WITNESS in inputs and witnessed_page_fits:
                        record['entry_input_observation'][FLAT_WITNESS] = inputs[FLAT_WITNESS]
                store.prepare_ack(key,{'kind':'SIGNED_CURSOR_RECEPTION','record':record,'source':ref})
                state['receptions'][key]=record
                state.setdefault('successor_followups',{})[key]=decision
                state.setdefault('result_events',{})[key]={'result':decision['status'],
                    'scope_identity':scope,'G2_improvement':False,'disposed_at':decision['disposed_at']}
                store.commit_key(state,key)
            identities.append({'sequence':entry['sequence'],'event_id':row['event_id']})
            dispositions.append({'key':key,'scope_identity':scope,'disposition':decision})
        if identities:
            meta.update(handled_cursor=max(meta['handled_cursor'],doc['next_cursor']),fetch_cursor=doc['next_cursor'],
                pending_ack={'before_cursor':after,'through_cursor':doc['next_cursor'],'events':identities,
                    'disposition_sha256':S.digest(dispositions),'page_ref':ref,'raw_ref':None})
        meta.update(last_page_ref=ref,last_page_has_more=doc['has_more'],last_observed_server_ack=doc['ack_cursor'])
        store.commit_metadata(state)
        return {'events':len(identities),'has_more':doc['has_more'],'next_cursor':doc['next_cursor'],
                'durable_disposition':'FROZEN_DECISION_DURABLE_NO_G2_CLAIM','G2':False}


def _pending_ack_durability(root, store, state, pending):
    """Recheck the complete saved disposition before releasing an ACK to HTTP."""
    from feedback_state import _json, _filename
    page_raw=_transport_read(root,pending['page_ref'])
    page=validate_transport_page(_json(page_raw),pending['before_cursor'],128)
    events=[{'sequence':e['sequence'],'event_id':e['payload']['event']['event_id']}for e in page['events']]
    if not events or events!=pending['events']or page['next_cursor']!=pending['through_cursor']:
        raise ValueError('feedback_ack_durable_prefix')
    dispositions=[]
    for entry in page['events']:
        p=entry['payload'];e=p['event'];scope=[p['owner_producer_id'],p['source'],e['run_id'],e['event_id']]
        key='signed-cursor-'+S.digest(scope);saved=store.record(key)
        reception=state.get('receptions',{}).get(key);decision=state.get('successor_followups',{}).get(key)
        result=state.get('result_events',{}).get(key)
        if (type(saved)is not dict or saved.get('ack_plan')is not None
                or type(reception)is not dict or not _same_transport_payload(reception.get('payload'),p)
                or reception.get('payload_sha256')!=S.digest(reception.get('payload'))or reception.get('scope_identity')!=scope
                or reception.get('transport_sequence')!=entry['sequence']
                or not _disposition_valid(root,decision,scope)
                or decision.get('G2_improvement')is not False
                or type(result)is not dict or result.get('result')!=decision['status']or result.get('scope_identity')!=scope
                or any(saved.get(k)!=state.get(k,{}).get(key)for k in('receptions','successor_followups','result_events'))):
            raise ValueError('feedback_ack_disposition_not_durable')
        source=reception['source_ref'];source_raw=_transport_read(root,source);source_doc=_json(source_raw)
        source_doc=validate_transport_page(source_doc,source_doc.get('after_cursor'),128)
        if not any(row['sequence']==entry['sequence']and row['payload']==reception['payload']for row in source_doc['events']):
            raise ValueError('feedback_ack_source_not_original')
        S.sync_file(Path(root)/source['path'],source_raw)
        S.sync_file(store.folder/_filename(key))
        dispositions.append({'key':key,'scope_identity':scope,'disposition':decision})
    if S.digest(dispositions)!=pending['disposition_sha256']:
        raise ValueError('feedback_ack_disposition_changed')
    ref=store.control['legacy_root_ref'];legacy=store.folder/ref['filename'];raw=legacy.read_bytes()
    if len(raw)!=ref['bytes']or S.digest(raw)!=ref['sha256']:raise ValueError('feedback_ack_legacy_changed')
    S.sync_file(legacy,raw);S.sync_file(Path(root)/pending['page_ref']['path'],page_raw)
    raw=store.path.read_bytes()
    if _json(raw)!=store.control:raise ValueError('feedback_ack_control_changed')
    S.sync_file(store.path,raw)


def _saved_ack_for_pending(root, pending, meta):
    """Recover a link-published ACK whose metadata fsync never returned."""
    from feedback_state import _json
    folder=Path(root)/'state/feedback_transport_v1';files=list(folder.iterdir())
    if len(files)>=MAX_SOURCE_DOCUMENTS:raise ValueError('feedback_transport_storage_bound')
    matches=[]
    for path in files:
        if not re.fullmatch('ack-[0-9a-f]{64}\\.json',path.name):continue
        ref={'path':str(path.relative_to(root)),'sha256':path.stem[4:],'bytes':path.stat().st_size,
             'representation':'SIGNED_CURSOR_HTTP_BODY_AS_RECEIVED'}
        raw=_transport_read(root,ref);doc=_json(raw)
        if (doc.get('schema_version')==1 and doc.get('domain')=='qf.research.feedback.ack.v1'
                and doc.get('producer_id')=='research-01'
                and all(doc.get(k)==pending[k]for k in('before_cursor','through_cursor','events','disposition_sha256'))):
            if not re.fullmatch('[0-9a-f]{128}',str(doc.get('signature',''))):
                raise ValueError('feedback_ack_saved_signature')
            matches.append((ref,raw))
    if len(matches)>1:
        # A Hub backup can roll ACK back after a transport was legitimately
        # renewed. Reuse only the request bound to the saved confirmed receipt.
        import contract_v1 as C
        selected=[row for row in matches if row[0]==meta.get('last_ack_request_ref')]
        if len(selected)==1 and meta.get('last_ack_receipt_ref')is not None:
            ref=meta['last_ack_receipt_ref'];reply=_transport_read(root,ref);receipt=_json(reply)
            request=_json(selected[0][1]);unsigned={k:v for k,v in request.items()if k!='signature'}
            if (receipt.get('domain')=='qf.research.feedback.ack.v1'and receipt.get('producer_id')=='research-01'
                    and receipt.get('receipt_id')=='feedback-ack-'+S.digest(C.canonical_bytes(unsigned))
                    and receipt.get('through_cursor')==pending['through_cursor']and receipt.get('live')is False):
                S.sync_file(Path(root)/ref['path'],reply)
                return selected[0]
        raise ValueError('feedback_ack_orphan_ambiguous_inspect')
    return matches[0]if matches else None


def transport_ack_request(root, signer):
    import os
    import contract_v1 as C
    with S.lock(Path(root)/'state/.core-feedback.lock'):
        store,state,meta=_transport_state(root);pending=meta['pending_ack']
        if pending is None:return None
        if pending.get('refresh_intent')is not None:_finish_ack_refresh(root,store,state,meta)
        _pending_ack_durability(root,store,state,pending)
        if pending['raw_ref']is not None:
            raw=_transport_read(root,pending['raw_ref'])
            from feedback_state import _json
            request=_json(raw)
            if any(request.get(k)!=pending[k]for k in('before_cursor','through_cursor','events','disposition_sha256')):
                raise ValueError('feedback_ack_saved_pending_changed')
            S.sync_file(Path(root)/pending['raw_ref']['path'],raw)
            return raw
        recovered=_saved_ack_for_pending(root,pending,meta)
        if recovered is not None:
            pending['raw_ref'],raw=recovered
            S.sync_file(Path(root)/pending['raw_ref']['path'],raw)
            store.commit_metadata(state)
            return raw
        body={'schema_version':1,'domain':'qf.research.feedback.ack.v1','producer_id':'research-01',
            **{k:pending[k]for k in('before_cursor','through_cursor','events','disposition_sha256')},
            'sent_at':datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),'nonce':os.urandom(16).hex()}
        body['signature']=signer.sign(C.canonical_bytes(body)).hex();raw=C.canonical_bytes(body)
        if len(raw)>16000:raise ValueError('feedback_ack_transport_bound')
        pending['raw_ref']=_transport_file(root,'ack',raw)
        store.commit_metadata(state)  # No network until the exact signed request is durable.
        return raw


def confirm_transport_ack(root, reply):
    from feedback_state import _json
    import contract_v1 as C
    doc=_json(reply)
    with S.lock(Path(root)/'state/.core-feedback.lock'):
        store,state,meta=_transport_state(root);pending=meta['pending_ack']
        if pending is None:raise ValueError('feedback_ack_not_pending')
        request=_json(_transport_read(root,pending['raw_ref']));unsigned={k:v for k,v in request.items()if k!='signature'}
        expected='feedback-ack-'+S.digest(C.canonical_bytes(unsigned))
        keys={'schema_version','domain','producer_id','receipt_id','through_cursor','ack_cursor',
              'scope_sha256','received_at','live'}
        if (type(doc)is not dict or set(doc)!=keys or type(doc.get('schema_version'))is not int
                or doc['schema_version']!=1 or doc['domain']!='qf.research.feedback.ack.v1'
                or doc['producer_id']!='research-01'or doc['receipt_id']!=expected
                or type(doc['through_cursor'])is not int or doc['through_cursor']!=pending['through_cursor']
                or type(doc['ack_cursor'])is not int or not pending['through_cursor']<=doc['ack_cursor']<2**63
                or doc['scope_sha256']!=S.digest(C.canonical_bytes(sorted(TRANSPORT_OWNERS)))
                or doc['live']is not False or type(doc['received_at'])is not str
                or not doc['received_at'].endswith('Z')):
            raise ValueError('feedback_ack_receipt_identity')
        datetime.fromisoformat(doc['received_at'].replace('Z','+00:00'))
        ref=_transport_file(root,'receipt',reply)
        meta.update(remote_ack_cursor=doc['ack_cursor'],pending_ack=None,last_ack_receipt_ref=ref,
            last_ack_request_ref=pending['raw_ref'],last_ack_at=S.now())
        store.commit_metadata(state)
        return doc


def _finish_ack_refresh(root,store,state,meta):
    import contract_v1 as C
    from feedback_state import _json
    pending=meta['pending_ack'];intent=pending.get('refresh_intent')
    if intent is None:return
    raw=intent['raw'].encode();body=_json(raw);old=_json(_transport_read(root,pending['raw_ref']))
    if (len(raw)>16000 or C.canonical_bytes(body)!=raw or S.digest(raw)!=intent['link']['new_raw_sha256']
            or {k:v for k,v in body.items()if k not in('nonce','sent_at','signature')}
               !={k:v for k,v in old.items()if k not in('nonce','sent_at','signature')}):
        raise ValueError('feedback_ack_refresh_intent_binding')
    ref=_transport_file(root,'ack',raw);history=meta.setdefault('ack_transport_replacements',[])
    if intent['link']not in history:history.append(intent['link'])
    pending['raw_ref']=ref;del pending['refresh_intent'];store.commit_metadata(state)


def renew_expired_transport_ack(root,page_raw,rejection_raw,signer):
    """Only typed expiry + fresh signed GET can renew an unreceived ACK.

    Dispositions, identity and event prefix are reused; no receive/derive call.
    The original ACK and typed response/fresh page stay in the bounded journal.
    """
    from feedback_state import _json
    import contract_v1 as C
    import os
    if _json(rejection_raw)!={'detail':'feedback_ack_time_window'}:
        raise ValueError('feedback_ack_refresh_requires_exact_typed_expiry')
    with S.lock(Path(root)/'state/.core-feedback.lock'):
        store,state,meta=_transport_state(root);pending=meta['pending_ack']
        if pending is None:raise ValueError('feedback_ack_refresh_not_pending')
        old_raw=_transport_read(root,pending['raw_ref']);old=_json(old_raw);n=len(pending['events'])
        if any(old.get(k)!=pending[k]for k in ('before_cursor','through_cursor','events','disposition_sha256')):raise ValueError('feedback_ack_refresh_pending_binding')
        fresh=validate_transport_page(_json(page_raw),pending['before_cursor'],n)
        original=validate_transport_page(_json(_transport_read(root,pending['page_ref'])),pending['before_cursor'],64)
        if (len(fresh['events'])!=n or len(original['events'])!=n
                or any(a['sequence']!=b['sequence']or not _same_transport_payload(a['payload'],b['payload'])
                    for a,b in zip(fresh['events'],original['events']))
                or [{'sequence':e['sequence'],'event_id':e['payload']['event']['event_id']}for e in fresh['events']]!=pending['events']):
            raise ValueError('feedback_ack_refresh_prefix_or_payload_changed')
        dispositions=[]
        for entry in fresh['events']:
            p=entry['payload'];e=p['event'];scope=[p['owner_producer_id'],p['source'],e['run_id'],e['event_id']]
            key='signed-cursor-'+S.digest(scope);reception=state.get('receptions',{}).get(key);decision=state.get('successor_followups',{}).get(key)
            if (type(reception)is not dict or reception.get('payload_sha256')!=S.digest(reception.get('payload'))
                    or not _same_transport_payload(reception.get('payload'),p)
                    or not _disposition_valid(root,decision,scope)):
                raise ValueError('feedback_ack_refresh_disposition_not_durable')
            dispositions.append({'key':key,'scope_identity':scope,'disposition':decision})
        if S.digest(dispositions)!=pending['disposition_sha256']or old['disposition_sha256']!=pending['disposition_sha256']:
            raise ValueError('feedback_ack_refresh_disposition_changed')
        proof={'typed_rejection':_json(rejection_raw),'typed_rejection_raw_utf8':rejection_raw.decode(),'typed_rejection_raw_sha256':S.digest(rejection_raw),'fresh_page_ref':_transport_file(root,'page',page_raw),
               'old_raw_ref':pending['raw_ref'],'old_raw_sha256':S.digest(old_raw),
               'before_cursor':pending['before_cursor'],'through_cursor':pending['through_cursor'],
               'disposition_sha256':pending['disposition_sha256'],'observed_server_ack':fresh['ack_cursor'],'at':S.now()}
        if fresh['ack_cursor']<pending['before_cursor']:
            # The Hub restored an earlier prefix. Expiry proves this nonce was
            # not committed there; replay local durable keys from that ACK first.
            proof['reason']='TYPED_EXPIRED_ACK_AND_RESTORED_SERVER_PREFIX_REPLAY'
            meta.setdefault('ack_transport_replacements',[]).append(proof)
            meta.update(pending_ack=None,fetch_cursor=fresh['ack_cursor'],remote_ack_cursor=fresh['ack_cursor'],
                        recovery='REPLAY_DURABLE_PREFIX_AFTER_TYPED_EXPIRED_ACK')
            store.commit_metadata(state);return None
        body={k:v for k,v in old.items()if k not in('nonce','sent_at','signature')}
        body.update(sent_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),nonce=os.urandom(16).hex())
        body['signature']=signer.sign(C.canonical_bytes(body)).hex();raw=C.canonical_bytes(body)
        proof.update(reason='TYPED_EXPIRED_ACK_FRESH_PAGE_SAME_DURABLE_DISPOSITION',new_raw_sha256=S.digest(raw))
        pending['refresh_intent']={'raw':raw.decode(),'link':proof};store.commit_metadata(state)
        _finish_ack_refresh(root,store,state,meta);return _transport_read(root,pending['raw_ref'])


# A replay is an execution diagnostic. Its result never rewrites an ACK or
# supplies economic/OOS qualification. Old first-30 declarations remain readable.
def _bar_rule_path(root, package):
    import continuing_plan as C
    if not isinstance(package,str) or re.fullmatch('[0-9a-f]{64}',package) is None:
        raise ValueError('feedback_replay_package')
    return C._safe(root,'freeze/feedback_replay_rules/'+package+'.json')


def _bar_replay_rule(root, package):
    path=_bar_rule_path(root,package)
    if not path.exists():return None
    rule=S.load(path)
    if rule.get('rule')=='FROZEN_GENERATED_RETURN_PAPER_V2':
        if (rule['package_sha256'] != package or rule['registration_sha256']!=S.digest(
                {k:v for k,v in rule.items() if k!='registration_sha256'})
                or type(rule.get('after_cursor')) is not int or rule['after_cursor']<0):
            raise ValueError('return_replay_rule_changed')
        return rule
    if rule.get('rule')=='FROZEN_NR_SIGNAL_REPLAY_V1':
        if rule.get('package_sha256')!=package:raise ValueError('feedback_nr_package_binding')
        _nr_replay_source(root,rule)
        return rule
    if (rule.get('rule')!='FROZEN_BAR_REPLAY_V1' or rule.get('package_sha256')!=package
            or rule.get('schema_version')!=1 or rule.get('qualification')!='NOT_GRANTED'
            or rule.get('family_elimination')is not False or rule.get('Hub_action')is not False
            or rule.get('direction')not in('LONG','SHORT','BOTH')
            or not isinstance(rule.get('timeframe_minutes'),int) or rule['timeframe_minutes']<=0
            or not isinstance(rule.get('after_cursor'),int) or rule['after_cursor']<0
            or rule.get('entry_bar_tolerance')!=1 or rule.get('minimum_replays_before_pause')!=3
            or Decimal(rule.get('profit_stake_tolerance','0'))<=0):
        raise ValueError('feedback_replay_rule')
    if 'execution_pairs' in rule:
        pairs=rule['execution_pairs'];cfg=rule.get('execution_config',{})
        if (type(pairs)is not list or len(pairs)<2 or any(type(p)is not str for p in pairs)
                or len(set(pairs))!=len(pairs)or rule.get('pair')!=pairs[0]or type(cfg)is not dict
                or cfg.get('exchange',{}).get('pair_whitelist')!=pairs
                or any(cfg.get(k)!=v for k,v in
                    {'dry_run_wallet':500,'available_capital':500,'stake_amount':20,'max_open_trades':-1}.items())
                or rule.get('execution_config_sha256')!=S.digest(cfg)):
            raise ValueError('feedback_joint_replay_frozen_config')
    return rule


NR_CONDITIONAL = 'CONDITIONAL_SIGNAL_ONLY_NOT_JOINT_PNL'
NR_TWO_PAIR = 'TWO_PAIR_FLAT_ENTRY_AND_CLOSED_TRADE_V1'
WAIT_NR_JOINT = 'WAIT_NR_JOINT_SOURCE'


def validate_nr_shadow_arm(arm, pairs):
    if (len(pairs) != 2 or type(arm) is not dict or set(arm) - {'research_neighbors'} != {'run_id','public_config_sha256'}
            or type(arm['run_id']) is not str or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,160}', arm['run_id'])
            or type(arm['public_config_sha256']) is not str
            or not re.fullmatch('[a-f0-9]{64}', arm['public_config_sha256'])):
        raise ValueError('feedback_nr_shadow_registration')
    templates = arm.get('research_neighbors', {})
    if type(templates) is not dict or not set(templates) <= set(pairs):
        raise ValueError('feedback_nr_neighbor_registration')
    for pin in templates.values():
        if (type(pin) is not dict or set(pin) != {'path','bytes','sha256'} or type(pin['path']) is not str
                or not pin['path'].startswith('records/') or '..' in Path(pin['path']).parts
                or type(pin['bytes']) is not int or not 0 < pin['bytes'] <= 32000
                or type(pin['sha256']) is not str or not re.fullmatch('[a-f0-9]{64}', pin['sha256'])):
            raise ValueError('feedback_nr_neighbor_registration')


def _nr_replay_source(root, rule):
    """Read the original signed numerical source; never execute strategy text."""
    import ast,json
    import continuing_plan as C
    if (rule.get('schema_version')!=1 or rule.get('qualification')!='NOT_GRANTED'
            or rule.get('Hub_action')is not False or rule.get('family_elimination')is not False
            or rule.get('direction')!='BOTH' or rule.get('timeframe_minutes')!=1
            or type(rule.get('after_cursor'))is not int or rule['after_cursor']<0
            or rule.get('entry_bar_tolerance')!=1 or rule.get('minimum_replays_before_pause')!=3
            or rule.get('prediction_absolute_tolerance')!='0.000000000001'
            or rule.get('profit_stake_tolerance')!='0.005'
            or rule.get('comparison_scope') not in (NR_CONDITIONAL, NR_TWO_PAIR)
            or rule.get('comparison_scope') == NR_TWO_PAIR and len(rule['execution_pairs']) != 2):
        raise ValueError('feedback_nr_replay_rule')
    if rule.get('comparison_scope') == NR_TWO_PAIR:
        validate_nr_shadow_arm(rule.get('shadow_arm'), rule['execution_pairs'])
    if rule.get('diagnostic_followup') not in (None,'NR_ROUND_COST_DIAGNOSTIC_V1'):
        raise ValueError('feedback_nr_diagnostic_protocol')
    directory=C._safe(root,rule['package_directory'])
    manifest=S.load(directory/'manifest.json')
    if (S.file_hash(directory/'manifest.json')!=rule['manifest_file_sha256']
            or S.digest({k:v for k,v in manifest.items()if k!='signature'})!=rule['package_sha256']
            or manifest['producer_id']!=rule['producer_id']
            or manifest['strategy_class']!=rule['strategy_class']):
        raise ValueError('feedback_nr_manifest_changed')
    for name in ('strategy.py','params.json','config_fragment.json','evidence.json'):
        p=directory/name;pin=manifest['files'][name]
        if p.is_symlink()or p.stat().st_size!=pin['bytes']or S.file_hash(p)!=pin['sha256']:
            raise ValueError('feedback_nr_package_changed')
    if S.load(directory/'evidence.json')['freqtrade_version'] != rule['engine']:
        raise ValueError('feedback_nr_engine_evidence_changed')
    source=(directory/'strategy.py').read_text()
    constants={}
    names={'FROZEN_EXPORTS','COMMISSION_OBSERVATIONS','MODEL_VALID_UNTIL',
           'GENERATOR_SOURCE_SHA256','EMBEDDED_FUNCTION_SHA256'}
    for node in ast.parse(source).body:
        if isinstance(node,ast.Assign)and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            name=node.targets[0].id
            if name in names|{'EXECUTION_COMMISSION_READ'}:constants[name]=ast.literal_eval(node.value)
    cfg=S.load(directory/'config_fragment.json')
    if (set(constants)-{'EXECUTION_COMMISSION_READ'}!=names or set(constants['FROZEN_EXPORTS'])!=set(rule['execution_pairs'])
            or cfg['pairs']!=rule['execution_pairs']or cfg['timeframe']!='1m'
            or rule['pair']!=rule['execution_pairs'][0]
            or S.digest(source.encode())!=rule['strategy_sha256']):
        raise ValueError('feedback_nr_frozen_contract')
    ref=rule['prepared_ref'];prepared=C._safe(root,ref['path'])
    if S.file_hash(prepared)!=ref['sha256']:raise ValueError('feedback_nr_prepared_changed')
    return source,constants


def freeze_forward_package_replay(root, prepared, directory, manifest, package, *, shadow_arm=None):
    """Prospective NR registration inside the original pack/outbox transaction.

    Registration freezes the comparison criteria; it grants no qualification.
    An old visible outbox must never acquire a new retrospective declaration.
    """
    from producer import freqai_frozen_strategy as G
    kw=prepared['publish_kwargs'];directory=Path(directory);root=Path(root)
    if (manifest['producer_id']!=kw['producer_id']or manifest['strategy_class']!=kw['strategy_class']
            or any((directory/n).read_bytes()!=b for n,b in kw['files'].items())):
        raise ValueError('feedback_nr_prepared_package_binding')
    ref=kw['outbox_metadata']['deployment_ref']
    import continuing_plan as C
    deployment=C._safe(root,ref['path'])
    if S.file_hash(deployment)!=ref['sha256']:raise ValueError('feedback_nr_deployment_changed')
    marker=deployment.parent/'PREPARED.json';record=S.load(marker)
    if (S.digest({k:v for k,v in record.items()if k!='body_sha256'})!=record['body_sha256']
            or record['publish_kwargs']!={k:v for k,v in kw.items()if k!='files'}):
        raise ValueError('feedback_nr_prepared_binding')
    identity=dict(package_sha256=package,package_directory=str(directory.relative_to(root)),
        manifest_file_sha256=S.file_hash(directory/'manifest.json'),
        producer_id=manifest['producer_id'],strategy_class=manifest['strategy_class'],
        strategy_sha256=manifest['files']['strategy.py']['sha256'],
        prepared_ref=dict(path=str(marker.relative_to(root)),sha256=S.file_hash(marker)))
    path=_bar_rule_path(root,package)
    if path.exists():
        prior=_bar_replay_rule(root,package)
        if any(prior.get(k)!=v for k,v in identity.items()):raise ValueError('feedback_nr_registration_changed')
        if shadow_arm is not None and prior.get('shadow_arm') != shadow_arm:
            raise ValueError('feedback_nr_shadow_registration_changed')
        if prior['rule']=='FROZEN_GENERATED_RETURN_PAPER_V2':
            import generated_return_replay as replay
            replay.verify_rule(root,prior)
        S.sync_file(path)
        return dict(status='REGISTERED',rule_sha256=S.file_hash(path),reused=True)
    if (root/'outbox'/(kw['package_id']+'.queued')).exists():
        return dict(status='NOT_REGISTERED',reason='EXISTING_OUTBOX_NOT_RETROACTIVE',reused=True)
    if manifest['strategy_class']=='QFFrozenReturnCostProbe':
        import generated_return_replay as replay
        declared = S.now()
        ref = S.load(deployment)['generated_return_replay_ref']
        frozen = replay.fields(root,identity,ref,declared)
        replay.check_signing_arm(shadow_arm, package, frozen['engine'])
        if shadow_arm is not None:
            frozen['shadow_arm'] = shadow_arm
        if replay._utc(declared)>=replay._utc(frozen['sampling']['end']):
            raise ValueError('return_replay_sampling_window_expired')
        rule=dict(identity,**{k:v for k,v in frozen.items() if k not in identity},
                  declared_at=declared,after_cursor=transport_cursor(root)['fetch_cursor'])
        rule['registration_sha256']=S.digest(rule)
        S.exclusive(path,S.canonical(rule)+b'\n')
        return dict(status='REGISTERED',rule_sha256=S.file_hash(path),reused=False)
    # Parse only literals, then compare the WHOLE source with the real renderer.
    import ast
    source=(directory/'strategy.py').read_text();values={}
    for n in ast.parse(source).body:
        if isinstance(n,ast.Assign)and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
            if n.targets[0].id in ('FROZEN_EXPORTS','COMMISSION_OBSERVATIONS','MODEL_VALID_UNTIL','EXECUTION_COMMISSION_READ'):
                values[n.targets[0].id]=ast.literal_eval(n.value)
    expected=G.render(values['FROZEN_EXPORTS'],values['COMMISSION_OBSERVATIONS'],
        strategy_class=manifest['strategy_class'],valid_until=values['MODEL_VALID_UNTIL'],
        execution_commission_read=values.get('EXECUTION_COMMISSION_READ'))
    if source!=expected:raise ValueError('feedback_nr_renderer_differs')
    pairs=S.load(directory/'config_fragment.json')['pairs']
    rule=dict(identity,schema_version=1,rule='FROZEN_NR_SIGNAL_REPLAY_V1',
        registration_scope='NEW_PACKAGE_PRIOR_UPLOAD',pair=pairs[0],execution_pairs=pairs,
        direction='BOTH',timeframe='1m',timeframe_minutes=1,
        engine=S.load(directory/'evidence.json')['freqtrade_version'],
        comparison_scope=NR_CONDITIONAL,entry_bar_tolerance=1,
        prediction_absolute_tolerance='0.000000000001',profit_stake_tolerance='0.005',
        minimum_replays_before_pause=3,minimum_match_fraction='2/3',
        qualification='NOT_GRANTED',family_elimination=False,Hub_action=False,
        diagnostic_followup='NR_ROUND_COST_DIAGNOSTIC_V1',
        declared_at=S.now(),after_cursor=transport_cursor(root)['fetch_cursor'])
    if shadow_arm is not None:
        rule.update(comparison_scope=NR_TWO_PAIR,shadow_arm=shadow_arm)
    _nr_replay_source(root,rule)
    S.exclusive(path,S.canonical(rule)+b'\n')
    return dict(status='REGISTERED',rule_sha256=S.file_hash(path),reused=False)


def freeze_package_replay(root, result, package, context):
    """Freeze the existing package's execution/cost window before its upload."""
    import ast,os
    from analysis_gate_v1 import require_pass
    require_pass(root,result)
    path=_bar_rule_path(root,package)
    plan=context.get('native_configured_plan',context.get('native_h9_plan',{}))
    cfg=context.get('config') or S.load(context['config_path'])
    source=plan['strategy_source'];constants={}
    pairs=cfg['exchange']['pair_whitelist']
    joint=result.get('execution_pairs')
    if len(pairs)!=1 and pairs!=joint:raise ValueError('feedback_replay_pair')
    if path.exists():
        prior=_bar_replay_rule(root,package)
        if (prior['strategy_sha256']!=S.digest(source.encode())or prior['pair']!=pairs[0]
                or prior.get('execution_pairs')!=joint
                or prior['reference_result_sha256']!=S.file_hash(Path(root)/'items'/result['item']/'result.json')):
            raise ValueError('feedback_replay_frozen_conflict')
        return prior
    journal=Path(root)/'records/qfthin_research.jsonl'
    if journal.exists():
        for row in S.journal_rows(journal):
            if row.get('classification')=='RESEARCH_PACKAGE'and row.get('manifest_idempotency_hash')==package:
                raise ValueError('feedback_replay_prior_package_requires_original')
    for node in ast.walk(ast.parse(source)):
        if isinstance(node,ast.Assign)and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            try:constants[node.targets[0].id]=ast.literal_eval(node.value)
            except (ValueError,TypeError):pass
    timeframe=cfg['timeframe'];unit={'m':1,'h':60,'d':1440}[timeframe[-1]]
    minutes=int(timeframe[:-1])*unit
    configuration=plan.get('research_configuration',{}).get('value',{})
    preheat_hours=configuration.get('preheat_hours',plan.get('identity',{}).get('preheat_hours',0))
    warmup=max(constants.get('startup_candle_count',0),int((preheat_hours*60+minutes-1)//minutes))
    manifest=S.load(Path(context['package_directory'])/'manifest.json')
    family=context.get('family') or S.family(result['param_id']);base={}
    if plan.get('catalogue_ref'):
        catalogue=S.load(Path(root)/plan['catalogue_ref']['path'])
        base=next(m['row']for m in catalogue['identity']['members']if m['member_id']==plan['member_id'])
    rule={'schema_version':1,'rule':'FROZEN_BAR_REPLAY_V1','registration_scope':'NEW_PACKAGE_PRIOR_UPLOAD',
        'producer_id':manifest['producer_id'],
        'package_sha256':package,'item':result['item'],'family':family,
        'pair':cfg['exchange']['pair_whitelist'][0],'strategy_class':result['strategy_class'],
        'strategy_sha256':S.digest(source.encode()),'params_sha256':S.file_hash(Path(context['package_directory'])/'params.json'),
        'reference_result_sha256':S.file_hash(Path(root)/'items'/result['item']/'result.json'),
        'reference_plan_id':result['local_plan_id'],'engine':result['engine_version'],
        'engine_image':result.get('runtime',{}).get('engine_image',os.environ.get('QF_NATIVE_ENGINE_IMAGE','UNKNOWN')),'timeframe':timeframe,
        'timeframe_minutes':minutes,
        'direction':'BOTH'if constants.get('can_short')is True else'LONG',
        'warmup_candles':warmup,'fee_per_side':str(cfg['fee']),
        'funding_model':'OFFICIAL_BINANCE_FUTURES_MARK_AND_FUNDING_HISTORY_REQUIRED',
        'window_rule':'FLOOR_OPEN_MINUS_ONE_BAR_TO_CEIL_CLOSE_PLUS_ONE_BAR_WITH_ORIGINAL_WARMUP',
        'entry_bar_tolerance':1,'profit_stake_tolerance':'0.005','minimum_replays_before_pause':3,
        'minimum_match_fraction':'2/3','same_candidate_pause_only':True,'family_elimination':False,
        'Hub_action':False,'qualification':'NOT_GRANTED',
        'neighbor_rule':'ONE_NUMERIC_PERIOD_FIELD_SAME_ROI_STOPLOSS_NEAREST_UNTRIED_IN_REGISTERED_CATALOGUE',
        'base_row':base,'declared_at':S.now(),'after_cursor':transport_cursor(root)['fetch_cursor']}
    if joint:
        from producer.runtime_context_v1 import execution_config
        frozen=execution_config(cfg,input_manifest=context.get('manifest'))
        rule.update(execution_pairs=list(pairs),execution_config=frozen,
            execution_config_sha256=S.digest(frozen))
    S.exclusive(path,S.canonical(rule)+b'\n');return _bar_replay_rule(root,package)


def _bar_replay_disposition(root, payload, sequence):
    row=payload['event'];rule=_bar_replay_rule(root,row['package_sha256'])
    if rule is None:return None
    execution=_round_execution(payload)
    if (sequence<=rule['after_cursor'] or datetime.fromisoformat(row['closed_at'].replace('Z','+00:00'))<datetime.fromisoformat(rule['declared_at'].replace('Z','+00:00'))
            or payload['owner_producer_id']!=rule['producer_id']
            or row['pair']not in rule.get('execution_pairs',[rule['pair']])
            or row['strategy_class']!=rule['strategy_class']):
        return {'reason':'BEFORE_PROSPECTIVE_REPLAY_REGISTRATION','G2_improvement':False}
    if execution is None:return {'reason':'REPLAY_EXECUTION_DETAILS_PENDING','G2_improvement':False}
    if execution['engine']!=rule['engine'] or execution['timeframe_minutes']!=rule['timeframe_minutes'] or rule['direction']not in('BOTH',execution['direction']):
        return {'reason':'REPLAY_EXECUTION_CONFIGURATION_DIFFERS','G2_improvement':False}
    if rule['rule'] in ('FROZEN_NR_SIGNAL_REPLAY_V1','FROZEN_GENERATED_RETURN_PAPER_V2'):
        if (execution['opened_at']=='UNKNOWN' or
                datetime.fromisoformat(execution['opened_at'].replace('Z','+00:00'))<
                datetime.fromisoformat(rule['declared_at'].replace('Z','+00:00'))):
            return {'reason':'BEFORE_PROSPECTIVE_REPLAY_REGISTRATION','G2_improvement':False}
        return {'status':'REPLAY_PENDING','application':'REPLAY_BEFORE_FOLLOWUP',
            'reason':('FROZEN_RETURN_PAPER_COMPARISON_QUEUED' if rule['rule']=='FROZEN_GENERATED_RETURN_PAPER_V2'
                      else 'FROZEN_NR_TWO_PAIR_REPLAY_QUEUED' if rule['comparison_scope'] == NR_TWO_PAIR
                      else 'FROZEN_NR_CONDITIONAL_REPLAY_QUEUED'),'G2_improvement':False,
            'replay_rule_ref':{'package_sha256':row['package_sha256'],
                'sha256':S.file_hash(_bar_rule_path(root,row['package_sha256']))}}
    if rule.get('execution_pairs'):
        # ROUND_CLOSED carries one trade, not the portfolio's initial/open state.
        return {'status':'NO_CHANGE','application':'NO_RESEARCH_CHANGE',
            'reason':'JOINT_PORTFOLIO_STATE_UNKNOWN','joint_state':'UNKNOWN','pair':row['pair'],
            'comparable_rounds':0,'G2_improvement':False}
    return {'status':'REPLAY_PENDING','application':'REPLAY_BEFORE_FOLLOWUP',
        'reason':'FROZEN_PER_ROUND_REPLAY_QUEUED','G2_improvement':False,
        'replay_rule_ref':{'package_sha256':row['package_sha256'],
                           'sha256':S.file_hash(_bar_rule_path(root,row['package_sha256']))}}


def _nr_replay_commission(frozen, rule, body, context):
    """Bind a historical runtime quote without granting a current permit.

    Only the explicitly frozen current-fee contract may replace the original
    observation. Funding and all other cost inputs are still compared below.
    """
    import copy
    from producer import freqai_research as F
    pair=context['pair'];base=copy.deepcopy(frozen['COMMISSION_OBSERVATIONS'][pair]['60'])
    if 'EXECUTION_COMMISSION_READ' not in frozen:return base
    policy=frozen['EXECUTION_COMMISSION_READ'];quote=body.get('commission_quote')
    def need(ok):
        if not ok:raise ValueError('NR_RUNTIME_COMMISSION_BINDING_UNKNOWN')
    need(type(policy)is dict and set(policy)=={'schema_version','mode','producer_id',
        'account_scope','reader_source_commit','model_valid_until'})
    scope=policy['account_scope'];limits=policy['model_valid_until']
    need(type(policy['schema_version'])is int and policy['schema_version']==1
        and policy['mode']=='ROOT_CURRENT_V1' and policy['producer_id']==rule['producer_id']
        and type(scope)is list and len(scope)==3 and scope[0]in('LIVE','TEST') and scope[1]=='binance'
        and all(type(v)is str and v for v in scope)
        and type(policy['reader_source_commit'])is str and re.fullmatch('[0-9a-f]{40}',policy['reader_source_commit'])
        and type(limits)is dict and pair in limits and set(limits)<=set(frozen['MODEL_VALID_UNTIL'])
        and all(v==frozen['MODEL_VALID_UNTIL'][p]for p,v in limits.items()))
    need(type(quote)is dict and set(quote)=={'schema_version','policy_sha256','source_sha256',
        'pair','observed_at','valid_until','fee_rate','decided_at'}
        and type(quote['schema_version'])is int and quote['schema_version']==1
        and quote['policy_sha256']==S.digest(policy) and quote['pair']==pair
        and type(quote['source_sha256'])is str and re.fullmatch('[0-9a-f]{64}',quote['source_sha256'])
        and type(quote['fee_rate'])is str)
    try:
        rate=Decimal(quote['fee_rate']);request_rate=Decimal(str(body['fee_rate']))
        need(rate.is_finite() and 0<=rate<=1 and rate==request_rate)
    except InvalidOperation as error:
        raise ValueError('NR_RUNTIME_COMMISSION_BINDING_UNKNOWN') from error
    observed,decided,until=(F._commission_utc(quote[k])for k in('observed_at','decided_at','valid_until'))
    at=lambda value:datetime.fromisoformat(value.replace('Z','+00:00'))
    decision=at(context['decision_observed_at']);slot=at(body['signal_at'])
    need(observed<=decided<=decision and slot<=decided
        and decision<min(until,at(limits[pair])))
    base.update(observed_at=quote['observed_at'],valid_until=quote['valid_until'],
        source_ref='CURRENT_ACCOUNT_COMMISSION#'+quote['source_sha256'])
    for side in ('long','short'):base[side].update(entry_fee_rate=float(rate),exit_fee_rate=float(rate))
    return base


def _nr_request_peer(payload, request, body, frozen, rule):
    """The peer is optional and belongs to the accepted entry request."""
    import math
    execution=payload['round_execution']
    found=execution['entry_request_evidence'].get('nr_peer_inputs', [])
    if not found:
        return None
    if type(found) is not list or len(S.canonical(_without_flat_witness(execution)))>12000:
        raise ValueError('NR_PEER_REQUEST_SOURCE')
    candidates = [item for item in found if type(item) is dict and item.get('body_sha256')==request['body_sha256']]
    if not candidates:
        return None
    from feedback_state import _json
    from producer import freqai_research as F
    if len(candidates)!=1 or set(candidates[0])!={'body_sha256','observation'}:
        raise ValueError('NR_PEER_REQUEST_SOURCE')
    peer = _json(candidates[0]['observation'])
    plan = body['position_plan']
    pairs = rule['execution_pairs']
    fields = {'pair','flags','analysis_json','analysis_sha256','quote_body'}
    if (type(peer) is not dict or set(peer) != fields or len(pairs) != 2
            or peer['pair'] not in pairs or peer['pair'] == body['pair']
            or type(peer['flags']) is not list or peer['flags'] not in ([0, 0], [1, 0], [0, 1])
            or any(type(value) is not int for value in peer['flags'])):
        raise ValueError('NR_PEER_REQUEST_SCOPE')
    raw = peer['analysis_json']
    if type(raw) is not str or not 0 < len(raw.encode()) <= 4096 or S.digest(raw.encode()) != peer['analysis_sha256']:
        raise ValueError('NR_PEER_REQUEST_HASH')
    context = _json(raw)
    quote_body = peer['quote_body']
    pair=peer['pair']
    side = {(0, 0):None, (1, 0):'long', (0, 1):'short'}[tuple(peer['flags'])]
    def instant(value):
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        if parsed.tzinfo is None:raise ValueError('NR_PEER_REQUEST_TIME')
        return parsed
    slot=instant(body['signal_at'])
    model=frozen['FROZEN_EXPORTS'][pair]
    observed=instant(context['decision_observed_at'])
    until=instant(context['model_valid_until'])
    features=context['feature_values']
    finite=lambda x: type(x) in (int,float) and math.isfinite(x)
    if (type(quote_body) is not dict or set(quote_body) != {'commission_quote','fee_rate','signal_at'}
            or instant(quote_body['signal_at']) != slot
            or type(context['schema_version']) is not int or context['schema_version']!=1
            or context['pair'] != pair or context['entry_side'] != side
            or context['model_version']!=model['model_version'] or context['feature_columns']!=model['features']
            or context['model_valid_until']!=frozen['MODEL_VALID_UNTIL'][pair]
            or context['prediction_column']!='&-return_60m' or not finite(context['prediction'])
            or type(features) is not list or len(features)!=len(model['features']) or not all(map(finite,features))
            or type(context['do_predict']) is not int or context['do_predict'] != 1
            or instant(context['candle_closed_at']) != slot
            or (slot-instant(context['candle_open_at'])).total_seconds()!=60
            or slot.timestamp()<model['trained_timestamp'] or not slot<=observed<until
            or observed>instant(execution['opened_at'])
            or 'EXECUTION_COMMISSION_READ' not in frozen):
        raise ValueError('NR_PEER_REQUEST_SLOT')
    costs=context['commission_funding_observation']
    expected=_nr_replay_commission(frozen,rule,quote_body,context)
    for direction in ('long','short'):
        expected[direction]['funding_cost_rate']=0.0
    extras={'funding_observed_at','funding_timestamp','funding_source_ref'}
    if ({k:v for k,v in costs.items() if k not in extras}!=expected or costs['complete'] is not True
            or instant(costs['funding_observed_at'])!=observed
            or costs['funding_source_ref']!='Freqtrade.DataProvider.funding_rate:'+pair+':fundingTimestamp'
            or (instant(costs['funding_timestamp'])-observed).total_seconds()<=3600
            or F.signal_direction(context['prediction'],1,costs,context['decision_observed_at'])!=
               {None:0,'long':1,'short':-1}[side]):
        raise ValueError('NR_PEER_REQUEST_COST')
    inputs = plan['signal_inputs']
    if ((side is None and peer['pair'] in inputs)
            or (side is not None and inputs.get(peer['pair'], {}).get('signal_context_sha256') != peer['analysis_sha256'])):
        raise ValueError('NR_PEER_REQUEST_PLAN')
    return peer


def _nr_paper_reference(outcome, request, body, frozen):
    """Reproduce a TEST decision quote from the retained original without changing its request."""
    from feedback_state import _json
    from producer import freqai_research as F
    from producer.paper_forward_comparison import paper_fee_amount_matches

    originals = outcome['originals']
    raw = originals.get('reference_fees', '').encode()
    def need(ok):
        if not ok:
            raise ValueError('NR_PAPER_REFERENCE_FEE_ORIGINAL')
    need(0 < len(raw) <= 3*MAX_SOURCE + 16000)
    reference = _json(raw)
    need(reference.get('state') == 'COMPLETE' and set(reference) == {'state','planning','fills','sources'})
    plan = _json(originals['plan'])
    position = body['position_plan']
    planning = reference['planning']
    decisions, sources = planning['decisions'], reference['sources']
    policy = frozen['EXECUTION_COMMISSION_READ']
    entry_source = position['paper_fee_source_sha256']
    need(S.digest(originals['plan'].encode()) == outcome['plan_sha256']
         and plan['position_plan'] == position and plan['order_plan'] == body['order_plan']
         and (planning['order_id'],planning['request_sha256']) == (request['order_id'],request['body_sha256'])
         and set(decisions) == set(plan['opportunities']) == set(policy['model_valid_until'])
         and S.digest(decisions) == position['paper_fee_decisions_sha256']
         and 'commission_quote' not in body)
    pins = {entry_source}
    def project(pin, pair, when):
        source = sources[pin].encode()
        need(S.digest(source) == pin)
        return F.execution_commission_projection(source, {pair:frozen['COMMISSION_OBSERVATIONS'][pair]},
            producer=policy['producer_id'],account_scope=policy['account_scope'],
            reader_source_commit=policy['reader_source_commit'],at=when)[pair]['60']

    quotes = {}
    for pair, decision in decisions.items():
        signal = plan['opportunities'][pair]
        context = _json(signal)
        quote = decision['quote']
        observed = project(entry_source,pair,quote['decided_at'])
        need(decision['analysis_sha256'] == S.digest(signal.encode())
             and decision['flags'] == plan['opportunity_flags'][pair]
             and F._commission_utc(decision['signal_at']) == F._commission_time(body['signal_at'])
             and quote['source_sha256'] == entry_source and quote['observed_at'] == observed['observed_at']
             and quote['valid_until'] == observed['valid_until']
             and F._commission_utc(quote['decided_at']) == F._commission_time(context['decision_observed_at'])
             and Decimal(quote['fee_rate']) == Decimal(str(observed['long']['entry_fee_rate'])))
        quotes[pair] = dict(signal_at=body['signal_at'],fee_rate=quote['fee_rate'],commission_quote=quote)
    execution = outcome['round_execution']
    need(set(reference['fills']) == {'ENTRY','EXIT'}
         and [row['leg'] for row in execution['fills']] == ['ENTRY','EXIT'])
    for fill, label in zip(execution['fills'], ('open','close'), strict=True):
        saved = reference['fills'][fill['leg']]
        order = saved['order']
        pin = saved['source_sha256']
        pins.add(pin)
        projected = project(pin,body['pair'],saved['observed_at'])
        role_rates = F._commission_tariff_roles(sources[pin].encode(),body['pair'])
        fee = execution['fees'][label]
        need(saved['schema'] == 'qf.test-simulated-fee/1'
             and (saved['run_id'],saved['package_sha256']) == (outcome['run_id'],outcome['package_sha256'])
             and (order['id'],order['symbol'],order['status']) == (fill['order_id'],body['pair'],'closed')
             and F._commission_utc(saved['observed_at']) <= F._commission_utc(saved['confirmed_at'])
                 < F._commission_utc(projected['valid_until'])
             and Decimal(str(order['filled'])) == Decimal(fill['quantity'])
             and Decimal(str(order['average'])) == Decimal(fill['price'])
             and saved['role'] in role_rates
             and float(role_rates[saved['role']]) == order['fee']['rate']
             and order['fee']['cost'] == order['cost']*order['fee']['rate']
             and order['cost'] == order['average']*order['filled']
             and paper_fee_amount_matches(order, fee['amount'])
             and order['fee']['currency'] == fee['currency'] == 'USDT')
    need(pins == set(sources) and Decimal(quotes[body['pair']]['fee_rate']) == Decimal(str(body['fee_rate'])))
    return plan, quotes, dict(original_sha256=S.digest(raw),request_sha256=request['body_sha256'],
                             quote_body=quotes[body['pair']])


def _nr_read_paper_originals(payload, rule, frozen, witness):
    """Project the two original opportunities from a signed page and a closed TEST archive."""
    import errno
    import json
    import os
    from stat import S_ISDIR
    from producer.paper_forward_comparison import PAPER_EXPERIMENT_STATE, PAPER_SHARED_STATE, read_retained_paper_slot

    event = payload['event']
    if event['mode'] != 'LIVE':
        return None
    request, = _entry_request_evidence(payload)['requests']
    body = json.loads(request['body'])
    live_peer = _nr_request_peer(payload, request, body, frozen, rule)
    if live_peer is None:
        raise ValueError('NR_LIVE_PEER_NO_SIGNAL_ORIGINAL_MISSING')
    if live_peer['flags'] != [0, 0]:
        raise ValueError('NR_LIVE_ACTIVE_PEER_REQUIRES_BOUND_OUTCOME')
    package, pair = event['package_sha256'], event['pair']
    arm = rule['shadow_arm']
    engine = rule['engine']
    roots = {'2026.10': PAPER_SHARED_STATE, '2026.11': PAPER_EXPERIMENT_STATE}
    paper_state = roots.get(engine)
    if paper_state is None:
        raise ValueError('NR_PAPER_EVIDENCE_ENGINE_UNSUPPORTED')
    paper_root = paper_state/package
    gap = 'NR_PAPER_SLOT_CLOSED_ORIGINAL_MISSING'
    try:
        info = paper_state.stat()
        if (paper_state.resolve() != paper_state or info.st_uid != 0
                or not S_ISDIR(info.st_mode) or not os.statvfs(paper_state).f_flag & os.ST_RDONLY):
            raise ValueError('NR_PAPER_EVIDENCE_MOUNT_UNPROTECTED')
        outcome = read_retained_paper_slot(paper_root, run_id=arm['run_id'], public_config_sha256=arm['public_config_sha256'],
            package_sha256=package, pair=pair, signal_at=body['signal_at'], owner=0, engine_version=engine)
    except FileNotFoundError:
        outcome = None
    except PermissionError:
        gap = 'NR_PAPER_SLOT_CLOSED_ORIGINAL_ACCESS_DENIED'
        outcome = None
    except OSError as error:
        if error.errno not in (errno.EAGAIN,errno.EBUSY,errno.EIO,errno.ESTALE):
            raise
        gap = 'NR_PAPER_SLOT_CLOSED_ORIGINAL_TEMPORARY_IO'
        outcome = None
    if outcome is None:
        # The prospectively registered arm can close after its LIVE parent.
        # Keep the wait inside the frozen horizon and existing time tolerance.
        slot = datetime.fromisoformat(body['signal_at'].replace('Z', '+00:00'))
        closed = datetime.fromisoformat(event['closed_at'].replace('Z', '+00:00'))
        expected = slot + timedelta(minutes=body['position_plan']['policy']['horizon_minutes'])
        tolerance = timedelta(minutes=rule['timeframe_minutes'] * rule['entry_bar_tolerance'])
        if datetime.now(timezone.utc) < max(expected, closed) + tolerance:
            return WAIT_NR_JOINT
        raise ValueError(gap)
    raw = outcome['originals']
    wallet = json.loads(raw['wallet'])
    shadow = {k:outcome[k] for k in ('event','source_ref','round_execution',
                                    'original_record_sha256','control_sha256')}
    shadow.update(owner_producer_id=rule['producer_id'], source='mini_paper_closed_round_v1')
    paper_request, = _entry_request_evidence(shadow)['requests']
    paper_body = json.loads(paper_request['body'])
    peer = live_peer['pair']
    reference = None
    if outcome['source']['record'].get('paper_commission') is not None:
        plan, quotes, reference = _nr_paper_reference(outcome,paper_request,paper_body,frozen)
        paper_peer = dict(pair=peer,flags=plan['opportunity_flags'][peer],analysis_json=plan['opportunities'][peer],
                          quote_body=quotes[peer])
    else:
        paper_peer = _nr_request_peer(shadow, paper_request, paper_body, frozen, rule)
    if paper_peer is None or paper_peer['pair'] != peer or paper_peer['flags'] != [0, 0]:
        raise ValueError('NR_PAPER_PEER_NO_SIGNAL_ORIGINAL_MISSING')

    def opportunity(packet, account, original):
        return S.canonical(dict(feedback_sha256=S.digest(packet), account=account, peer_callbacks=[
            dict(pair=original['pair'], account_source_sha256=account['source_sha256'],
                 analysis_json=original['analysis_json'], flags=original['flags'],
                 quote_body=original['quote_body'], refusal=None)],
            round_order_ids=[f['order_id'] for f in packet['round_execution']['fills']],
            round_position_ids=[packet['event']['trade_id']]))

    observed = body['position_plan']
    live_account = dict(source_sha256=witness['source_sha256'], observed_at=witness['observed_at'],
        reconciled=witness['reconciled'], open_positions=[], open_orders=[], equity=observed['equity'],
        available_balance=observed['available_before'], unreflected_reservations=observed['unreflected_reservations'])
    paper_account = {k:wallet[k] for k in ('source_sha256','observed_at','equity','available_balance','unreflected_reservations')}
    paper_account.update(reconciled=outcome['settlement']['reconciled'],
                         open_positions=wallet['open_trade_ids'], open_orders=wallet['open_order_ids'])
    result = dict(observed_opportunity=opportunity(payload, live_account, live_peer),
        shadow_opportunity=opportunity(shadow, paper_account, paper_peer), shadow_account=raw['wallet'].encode(),
        shadow_round=S.canonical(shadow), shadow_config=raw['public_config'].encode())
    if reference is not None:
        result['shadow_tariff'] = S.canonical(reference)
    return result


def _perform_nr_signal_replay(root, payload, rule, *, joint_reader=None, durable_flat=None, paper_tariff=None):
    """Recompute the original selected signal, not a fictitious portfolio PnL.

    Frozen NR callbacks depend on wall time and funding observations and only
    emit the last bar. Ordinary historical backtesting is not an equivalent
    execution. Missing peer/state inputs keep the whole-round result incomplete.
    """
    import inspect,json,math,textwrap
    from producer import freqai_research as F
    result=dict(status='INCOMPLETE',reason='NR_JOINT_EXECUTION_STATE_UNKNOWN',
        comparison_scope='CONDITIONAL_SIGNAL_ONLY_NOT_JOINT_PNL',signal_comparison='UNKNOWN',
        joint_state='UNKNOWN',economic_qualification='NOT_GRANTED',counts_as_OOS=False,
        parent_feedback_id=payload['event']['event_id'])
    try:
        _,frozen=_nr_replay_source(root,rule)
        for name in ('digest','affine_predict','signal_direction'):
            raw=textwrap.dedent(inspect.getsource(getattr(F,name))).encode()
            if frozen['EMBEDDED_FUNCTION_SHA256'].get(name)!=S.digest(raw):
                raise ValueError('NR_REPLAY_FUNCTION_VERSION_UNKNOWN')
        evidence=_entry_request_evidence(payload)
        if evidence['status']!='AVAILABLE':
            raise ValueError('NR_ENTRY_REQUEST_'+evidence['status'])
        if durable_flat is not None and S.canonical(durable_flat) == S.canonical(evidence.get(FLAT_WITNESS)):
            result[FLAT_WITNESS] = evidence[FLAT_WITNESS]
        execution=_round_execution(payload);pair=payload['event']['pair'];checks=[]
        from feedback_state import _json
        model=frozen['FROZEN_EXPORTS'][pair]
        def at(value):
            parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
            if parsed.tzinfo is None:raise ValueError('NR_INPUT_TIME_UNKNOWN')
            return parsed.timestamp()
        def finite(value):
            if type(value)not in(int,float)or not math.isfinite(value):
                raise ValueError('NR_NUMERIC_INPUT_UNKNOWN')
            return value
        for request in evidence['requests']:
            body=json.loads(request['body']);plan=body['position_plan'];item=plan['signal_inputs'][pair]
            raw=item.get('signal_context_json')
            if type(raw)is not str or S.digest(raw.encode())!=item.get('signal_context_sha256'):
                raise ValueError('NR_SIGNAL_CONTEXT_OR_HASH_UNKNOWN')
            context=_json(raw)
            expected_side=execution['direction'].lower()
            if (context.get('schema_version')!=1 or context['pair']!=pair
                    or context['model_version']!=model['model_version']
                    or context['feature_columns']!=model['features']
                    or context['prediction_column']!='&-return_60m'
                    or context['model_valid_until']!=frozen['MODEL_VALID_UNTIL'][pair]
                    or context['entry_side']!=expected_side or plan['side']!=expected_side
                    or type(context['do_predict'])is not int or context['do_predict']not in(0,1)):
                raise ValueError('NR_SIGNAL_INPUT_BINDING_UNKNOWN')
            closed=at(context['candle_closed_at']);observed=at(context['decision_observed_at'])
            if (closed-at(context['candle_open_at'])!=60
                    or not model['trained_timestamp']<=closed<=observed<at(context['model_valid_until'])
                    or closed!=at(body['signal_at'])
                    or not at(rule['declared_at'])<=closed<=observed<=at(execution['opened_at'])):
                raise ValueError('NR_INPUT_AVAILABLE_TIME_UNKNOWN')
            if at(execution['opened_at'])-closed>60*rule['entry_bar_tolerance']:
                raise ValueError('NR_ENTRY_FILL_AFTER_REPLAY_WINDOW')
            quote_body = body
            if paper_tariff is not None:
                if payload['event']['mode'] != 'DRYRUN' or paper_tariff['request_sha256'] != request['body_sha256']:
                    raise ValueError('NR_PAPER_REFERENCE_REQUEST_BINDING')
                quote_body = paper_tariff['quote_body']
            costs=context['commission_funding_observation'];base=_nr_replay_commission(frozen,rule,quote_body,context)
            for side in ('long','short'):base[side]['funding_cost_rate']=0.0
            extras=('funding_observed_at','funding_timestamp','funding_source_ref')
            if ({k:v for k,v in costs.items()if k not in extras}!=base
                    or costs['funding_observed_at']!=context['decision_observed_at']
                    or costs['funding_source_ref']!='Freqtrade.DataProvider.funding_rate:'+pair+':fundingTimestamp'
                    or not at(costs['funding_timestamp'])>max(closed,observed)+3600):
                raise ValueError('NR_ORIGINAL_COST_OR_FUNDING_UNKNOWN')
            values=context['feature_values']
            if type(values)is not list or len(values)!=len(model['features']):
                raise ValueError('NR_FEATURE_INPUT_UNKNOWN')
            import numpy as np
            matrix=np.asarray([[finite(v)for v in values]],dtype='float64')
            prediction=float(F.affine_predict(model,matrix)[0,model['targets'].index('&-return_60m')])
            original=finite(context['prediction'])
            direction=F.signal_direction(prediction,context['do_predict'],costs,context['decision_observed_at'])
            same=abs(prediction-original)<=float(rule['prediction_absolute_tolerance'])
            checks.append(dict(order_id=request['order_id'],request_sha256=request['body_sha256'],
                signal_context_sha256=item['signal_context_sha256'],recomputed_prediction=prediction,
                recorded_prediction=original,prediction_consistent=same,
                side_consistent=direction==(1 if expected_side=='long'else-1)))
            try:
                peer = _nr_request_peer(payload, request, body, frozen, rule)
                if peer is not None:
                    checks[-1]['nr_peer_input'] = {key:peer[key] for key in ('pair','flags','analysis_sha256')}
            except (KeyError, ValueError, TypeError, AttributeError, ArithmeticError, RecursionError):
                checks[-1]['nr_peer_input'] = {'status':'UNKNOWN_ORIGINAL_BINDING'}
        if not checks:raise ValueError('NR_ENTRY_REQUEST_UNKNOWN')
        result.update(signal_comparison='CONSISTENT'if all(c['prediction_consistent']and c['side_consistent']for c in checks)else'INCONSISTENT',
            signal_checks=checks,signal_inputs_scope='ORIGINAL_SELECTED_PAIR_FEATURES_NOT_REDERIVED_OHLCV')
    except (KeyError,ValueError,TypeError,IndexError,AttributeError,OverflowError)as error:
        # Optional inputs never turn an unknown context into a model mismatch.
        result['input_gap']=str(error)if isinstance(error,ValueError)else type(error).__name__
    if rule['comparison_scope'] == NR_TWO_PAIR and result.get('signal_checks'):
        try:
            # The local adapter must authenticate the Hub originals and the independent
            # frozen simulation before supplying these bytes. No transport field enables it.
            originals = None
            if joint_reader is not None:
                originals = joint_reader(root, payload, rule)
            elif FLAT_WITNESS in result:
                originals = _nr_read_paper_originals(payload, rule, frozen, result[FLAT_WITNESS])
            if originals == WAIT_NR_JOINT:
                result['status'] = WAIT_NR_JOINT
            elif originals is not None:
                result.update(_nr_two_pair_comparison(root, payload, rule, frozen, result, originals))
        except S.LockBusy:
            # A busy writer prevented inspection. Retry on a later normal tick
            # before persisting a verdict about the independently captured data.
            result['status'] = WAIT_NR_JOINT
        except (OSError, KeyError, ValueError, TypeError, IndexError, ArithmeticError, AttributeError, RecursionError) as error:
            result['joint_input_gap'] = str(error)[:160]
    return result


def _nr_two_pair_comparison(root, payload, rule, frozen, selected, originals):
    """Compare independently recorded frozen arms at one flat-account opportunity.

    Scope is one accepted entry and its exit, with a second pair inactive or
    refused. Other positions, partial fills and unknown portfolio coverage do
    not identify this comparison. No live cash field is used to value the replay.
    """
    from feedback_state import _json
    from producer.freqai_frozen_strategy import signal_costs_observed

    def need(ok, reason):
        if not ok:
            raise ValueError('NR_JOINT_' + reason)

    def number(value):
        n = Decimal(str(value))
        need(n.is_finite(), 'NONFINITE_VALUE')
        return n

    def time(value):
        need(type(value) is str, 'TIMESTAMP')
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        need(dt.tzinfo is not None, 'TIMESTAMP_ZONE')
        return dt

    def original(key):
        raw = originals[key]
        need(type(raw) is bytes and 0 < len(raw) <= MAX_SOURCE, 'ORIGINAL_BYTES')
        return _json(raw)

    required = {'observed_opportunity','shadow_opportunity','shadow_account','shadow_round','shadow_config'}
    hub_flat = selected.get(FLAT_WITNESS) if 'observed_account' not in originals else None
    need(set(originals) - {'shadow_tariff'} ==
         (required if hub_flat is not None else required | {'observed_account'}), 'SOURCE_SET')
    arm = rule['shadow_arm']
    need(S.digest(originals['shadow_config']) == arm['public_config_sha256'], 'SHADOW_CONFIG_PIN')
    config = original('shadow_config')
    need(config['dry_run'] is True and config['pairs'] == rule['execution_pairs'] and config['engine'] == rule['engine'], 'SHADOW_CONFIG')
    shadow = original('shadow_round')
    event = payload['event']
    other = shadow['event']
    need(other['mode'] == 'DRYRUN' and other['run_id'] == arm['run_id'] and event['run_id'] != other['run_id']
         and event['event_id'] != other['event_id']
         and payload['source_ref']['sha256'] != shadow['source_ref']['sha256'], 'INDEPENDENT_SHADOW')
    need(all(event[k] == other[k] for k in ('pair', 'package_sha256', 'strategy_class'))
         and shadow['owner_producer_id'] == rule['producer_id'], 'SHADOW_PACKAGE')
    shadow_tariff = original('shadow_tariff') if 'shadow_tariff' in originals else None
    shadow_checks = _perform_nr_signal_replay(root, shadow, rule, paper_tariff=shadow_tariff)
    sides = []
    for packet, record, checked in ((payload, original('observed_opportunity'), selected),
                                    (shadow, original('shadow_opportunity'), shadow_checks)):
        e = packet['event']
        pair = e['pair']
        peer, = [p for p in rule['execution_pairs'] if p != pair]
        ex = _round_execution(packet)
        bound = record['feedback_sha256'] == S.digest(packet)
        if not bound and packet is payload:
            base = _without_flat_witness(ex)
            bound = base is not ex and record['feedback_sha256'] == S.digest(dict(packet, round_execution=base))
        need(('signal_checks' in checked and len(checked['signal_checks']) == 1)
             and bound
             and ex['engine'] == rule['engine'] and ex['timeframe_minutes'] == rule['timeframe_minutes'],
             'ROUND_OR_SIGNAL_ORIGINAL')
        request, = _entry_request_evidence(packet)['requests']
        body = _json(request['body'])
        plan = body['position_plan']
        account = record['account']
        # The Hub already checked the exact observed plan against its original. A supplied
        # local original always goes through the original byte/hash and account checks.
        if packet is not payload or hub_flat is None:
            raw = originals['observed_account' if packet is payload else 'shadow_account']
            need(type(raw) is bytes and 0 < len(raw) <= (4_000_000 if e['mode'] == 'LIVE' else MAX_SOURCE),
                 'ACCOUNT_ORIGINAL_BYTES')
            source = _json(raw)
            need(type(source) is dict, 'ACCOUNT_ORIGINAL_SCHEMA')
            if e['mode'] == 'LIVE':
                # live_account_v1.full_scope hashes the entire saved envelope, not a projection.
                need(S.digest(raw) == plan['source_sha256'] and set(source) == {
                    'venue','permissions','permission_sources','reconciliation','no_order_queries','no_order_proofs'},
                    'LIVE_ACCOUNT_PIN')
                venue = source['venue']
                need(source['reconciliation']['reconciled'] is True and venue['positions'] == []
                     and venue['open_orders'] == []
                     and number(venue['equity']) == number(venue['account']['totalMarginBalance'])
                     and number(venue['available_balance']) == number(venue['account']['availableBalance']),
                     'LIVE_ACCOUNT_ORIGINAL')
            else:
                # A frozen paper wallet records the open native SQLite trade and order IDs
                # before this particular plan. Its planner pins the fields prior to adding the pin.
                pin = source.pop('source_sha256')
                need(e['mode'] == 'DRYRUN' and source['source'] == 'NATIVE_DRYRUN_WALLET_AND_CONFIRMED_SQLITE_FILLS'
                     and S.digest(source) == pin == plan['source_sha256'], 'PAPER_ACCOUNT_PIN')
                need(source['open_trade_ids'] == [] and source['open_order_ids'] == []
                     and number(source['raw_paper_wallet_used']) == number(source['filled_entry_fees_not_yet_debited']) == 0
                     and number(source['raw_paper_wallet_free']) == number(source['equity']) == number(source['available_balance'])
                     and number(source['unreflected_reservations']) == 0, 'PAPER_ACCOUNT_ORIGINAL')
                venue = source
            need(venue['observed_at'] == plan['observed_at']
                 and number(venue['equity']) == number(plan['equity'])
                 and number(venue['available_balance']) == number(plan['available_before']), 'ACCOUNT_PLAN_BINDING')
        slot = time(body['signal_at'])
        account_at = time(account['observed_at'])
        need(plan['policy']['algorithm'] == plan['algorithm'] == 'FORECAST_HORIZON_EXPOSURE_V1'
             and number(plan['policy']['horizon_minutes']) == 60
             and S.digest(plan['policy']) == config['position_policy_sha256'], 'UNSUPPORTED_POSITION_POLICY')
        need(account['source_sha256'] == plan['source_sha256'] and account['observed_at'] == plan['observed_at']
             and account['reconciled'] is True
             # The signed plan can acquire its account observation after candle close.
             and account_at <= time(ex['opened_at'])
             # The account gate permits at most 20s of observation age and no future signal.
             and -20 <= (account_at - slot).total_seconds() < plan['policy']['signal_ttl_seconds']
             and account['open_positions'] == [] and account['open_orders'] == []
             and number(account['unreflected_reservations']) == number(plan['unreflected_reservations']) == 0
             and number(account['equity']) == number(plan['equity']) > 0
             and number(account['available_balance']) == number(plan['available_before']) > 0,
             'FLAT_ACCOUNT_ORIGINAL')

        # Every observation for this exact opportunity is supplied by the trusted
        # reader. A second distinct callback cannot be chosen by close time alone.
        callbacks = record['peer_callbacks']
        need(type(callbacks) is list and len(callbacks) == 1, 'PEER_AMBIGUOUS_OR_MISSING')
        cb = callbacks[0]
        need(cb['pair'] == peer and cb['account_source_sha256'] == plan['source_sha256'], 'PEER_CALLBACK_IDENTITY')
        original_peer = _nr_request_peer(packet, request, body, frozen, rule)
        if original_peer is not None:
            need(all(cb.get(key) == original_peer[key] for key in ('pair','flags','analysis_json','quote_body')),
                 'PEER_CALLBACK_CHANGED_FROM_ENTRY_REQUEST')
        raw = cb['analysis_json']
        ctx = _json(raw)
        model = frozen['FROZEN_EXPORTS'][peer]
        need(ctx['pair'] == peer and ctx['model_version'] == model['model_version']
             and ctx['model_valid_until'] == frozen['MODEL_VALID_UNTIL'][peer]
             and ctx['feature_columns'] == model['features'] and ctx['prediction_column'] == '&-return_60m'
             and time(ctx['candle_closed_at']) == slot
             and (slot-time(ctx['candle_open_at'])).total_seconds() == 60
             and model['trained_timestamp'] <= slot.timestamp()
             and slot <= time(ctx['decision_observed_at']) <= time(ex['opened_at'])
             and time(ctx['decision_observed_at']) < time(ctx['model_valid_until'])
             and type(ctx['do_predict']) is int and ctx['do_predict'] == 1
             and not plan['excluded_signals'], 'PEER_INPUT_BINDING')
        from producer import freqai_research as F
        import numpy as np
        features = ctx['feature_values']
        need(type(features) is list and len(features) == len(model['features'])
             and all(type(v) in (int,float) for v in features), 'PEER_FEATURES')
        matrix = np.asarray([[float(number(v)) for v in features]], dtype='float64')
        pred = F.affine_predict(model, matrix)[0, model['targets'].index('&-return_60m')]
        costs = ctx['commission_funding_observation']
        base = _nr_replay_commission(frozen, rule, cb.get('quote_body', {}), ctx)
        for side in ('long', 'short'):
            base[side]['funding_cost_rate'] = 0.0
        extras = ('funding_observed_at','funding_timestamp','funding_source_ref')
        need({k:v for k,v in costs.items() if k not in extras} == base
             and time(costs['funding_observed_at']) == time(ctx['decision_observed_at'])
             and costs['funding_source_ref'] == 'Freqtrade.DataProvider.funding_rate:'+peer+':fundingTimestamp'
             and (time(costs['funding_timestamp'])-time(ctx['decision_observed_at'])).total_seconds() > 3600,
             'PEER_COST_ORIGINAL')
        signals = plan['signal_inputs']
        direction = F.signal_direction(pred, ctx['do_predict'], costs, ctx['decision_observed_at'])
        need(type(cb['flags']) is list and len(cb['flags']) == 2 and all(type(v) is int for v in cb['flags']), 'PEER_FLAGS')
        if cb['refusal'] is None:
            need(signal_costs_observed(costs, ctx['decision_observed_at']), 'PEER_NO_SIGNAL_COSTS_UNKNOWN')
            need(set(signals) == {pair} and ctx['entry_side'] is None and cb['flags'] == [0, 0],
                 'PEER_NO_SIGNAL_ORIGINAL')
            expected = 0
        else:
            reason = cb['refusal']
            need(set(signals) == {pair, peer} and signals[peer]['signal_context_sha256'] == S.digest(raw.encode())
                 and reason['account_source_sha256'] == plan['source_sha256']
                 and reason['account_observed_at'] == plan['observed_at']
                 and number(reason['entry_price']) > 0 and number(reason['amount']) > 0
                 and number(reason['leverage']) == 1 and reason['liquidation_price'] is not None,
                 'PEER_FINAL_REFUSAL_ORIGINAL')
            positive = ctx['entry_side'] == 'long'
            need((positive or ctx['entry_side'] == 'short') and cb['flags'] == ([1,0] if positive else [0,1])
                 and (number(reason['liquidation_price']) >= number(reason['stop_price']) if positive else
                      number(reason['liquidation_price']) <= number(reason['stop_price'])), 'PEER_REFUSAL_REASON')
            expected = 1 if positive else -1
        need(set(plan['weights']) == set(signals), 'PORTFOLIO_WEIGHTS')
        fills = ex['fills']
        expected_event = 'round-' + S.digest(dict(run_id=e['run_id'],event_type='ROUND_CLOSED',sequence=e['trade_id']))
        need(e['event_id'] == expected_event and e['reconcile'] == 'PASS', 'EVENT_IDENTITY')
        need([f['leg'] for f in fills] == ['ENTRY','EXIT']
             and number(fills[0]['quantity']) == number(fills[1]['quantity']) > 0
             and number(ex['stake_amount']) > 0 and number(plan['amount']) == number(fills[0]['quantity'])
             and number(plan['amount']) == number(body['order_plan']['amount']) and number(plan['leverage']) >= 1
             and record['round_order_ids'] == [f['order_id'] for f in fills]
             and record['round_position_ids'] == [e['trade_id']]
             and all(fee['currency'] == 'USDT' for fee in ex['fees'].values()), 'COMPLETE_ROUND_COST_ORIGINAL')
        direction_sign = 1 if ex['direction'] == 'LONG' else -1
        quantity = number(fills[0]['quantity'])
        gross = direction_sign * quantity * (number(fills[1]['price']) - number(fills[0]['price']))
        fees = sum(number(fee['amount']) for fee in ex['fees'].values())
        funding = number(ex['funding_fees'])
        net = gross - fees + funding
        need(abs(net-number(ex['net_profit'])) <= Decimal('0.00000001'), 'NET_RECONCILIATION')
        selected_ctx = _json(signals[pair]['signal_context_json'])
        def input_identity(context):
            costs = context['commission_funding_observation']
            return S.digest([context['feature_columns'],context['feature_values'],context['do_predict'],
                context['model_version'],costs['long'],costs['short'],time(costs['funding_timestamp']).isoformat()])
        sides.append(dict(signal_ok=checked['signal_comparison'] == 'CONSISTENT' and direction == expected and
                          abs(number(pred)-number(ctx['prediction'])) <= Decimal(rule['prediction_absolute_tolerance']),
                          contract=dict(slot=slot, position_policy=S.digest(plan['policy']),
                                        equity=number(plan['equity']), available_balance=number(plan['available_before']),
                                        selected_signal_inputs=input_identity(selected_ctx), peer_signal_inputs=input_identity(ctx)),
                          allocation=(quantity,number(plan['margin']),number(plan['leverage']),
                                      {p:number(w) for p,w in plan['weights'].items()}),
                          peer=expected, direction=ex['direction'], opened=time(ex['opened_at']), closed=time(ex['closed_at']),
                          net_ratio=net/number(ex['stake_amount']), quantity=quantity,
                          cost_usdt=dict(gross_fill_pnl=gross, paid_fees=fees, funding=funding, net_profit=net)))
    a, b = sides
    contract_differences = [field for field, value in a['contract'].items() if value != b['contract'][field]]
    tolerance_seconds = 60 * rule['entry_bar_tolerance']
    entry_time_matched = abs((a['opened']-b['opened']).total_seconds()) <= tolerance_seconds
    exit_time_matched = abs((a['closed']-b['closed']).total_seconds()) <= tolerance_seconds
    pins = {key:S.digest(raw) for key,raw in originals.items()}
    if hub_flat is not None:
        pins['observed_account'] = hub_flat['source_sha256']
    if contract_differences:
        partial = dict(joint_input_gap='NR_JOINT_INCOMPARABLE_STARTING_CONDITIONS',
                       joint_contract_differences=contract_differences)
        # Report realized prices and costs for one matched quantity. Different
        # starting wallets still invalidate the portfolio comparison.
        if (set(contract_differences) <= {'equity', 'available_balance'}
                and event['mode'] == 'LIVE' and a['signal_ok'] and b['signal_ok']
                and a['peer'] == b['peer'] == 0 and a['direction'] == b['direction']
                and a['quantity'] == b['quantity'] and entry_time_matched and exit_time_matched):
            partial['paired_execution_cost'] = dict(
                scope='SAME_SIGNAL_SAME_QUANTITY_EXECUTION_ONLY', quantity=str(a['quantity']),
                live_usdt={key:str(value) for key,value in a['cost_usdt'].items()},
                paper_usdt={key:str(value) for key,value in b['cost_usdt'].items()},
                live_minus_paper_usdt={key:str(value-b['cost_usdt'][key]) for key,value in a['cost_usdt'].items()},
                shadow_run_id=other['run_id'], original_sha256=pins)
        return partial
    difference = abs(a['net_ratio'] - b['net_ratio'])
    checks = {
        'SIGNAL': a['signal_ok'] and b['signal_ok'],
        'PEER': a['peer'] == b['peer'], 'DIRECTION': a['direction'] == b['direction'],
        'ALLOCATION': a['allocation'] == b['allocation'],
        'ENTRY_TIME': entry_time_matched,
        'EXIT_TIME': exit_time_matched,
        'NET_STAKE': difference <= Decimal(rule['profit_stake_tolerance']),
    }
    differences = [name for name, agrees in checks.items() if not agrees]
    return dict(status='MISMATCH' if differences else 'MATCH', reason='NR_FROZEN_TWO_PAIR_ROUND_COMPARED',
                comparison_differences=differences,
                joint_state='COMPARED', comparison_scope=NR_TWO_PAIR, net_stake_difference=str(difference),
                observed_net_stake=str(a['net_ratio']), replay_net_stake=str(b['net_ratio']),
                shadow_run_id=other['run_id'], original_sha256=pins)


def _replay_key(payload):
    e=payload['event']
    return S.digest([payload['owner_producer_id'],e['package_sha256'],e['run_id'],e['trade_id']])


def _replay_directories(root):
    base=Path(root)/'state/feedback_replays'
    return sorted(p for p in base.iterdir()if p.is_dir()and re.fullmatch('[0-9a-f]{64}',p.name))if base.exists()else[]


def _replay_decision(work):
    """One effective outcome per trade; original failed decisions stay intact."""
    intent=S.load(work/'intent.json',{})
    if not isinstance(intent,dict):raise ValueError('replay_intent_object')
    previous={};path=work/'decision.json'
    for number in range(3):  # Initial invocation and at most two recovery attempts.
        current=work if number==0 else work/'retries'/str(number)
        if number:
            retry=S.load(current/'intent.json',{})
            if not isinstance(retry,dict):raise ValueError('replay_recovery_intent_object')
            if not retry:break
            if (not previous or previous.get('status')!='INCOMPLETE'
                    or retry.get('parent_intent_sha256')!=S.file_hash(work/'intent.json')
                    or retry.get('previous_decision_sha256')!=S.file_hash(path)
                    or retry.get('attempt')!=number):
                raise ValueError('replay_recovery_parent_changed')
        candidate=current/'decision.json';decision=S.load(candidate,{})
        if not isinstance(decision,dict):raise ValueError('replay_decision_object')
        if not decision:break
        if not intent or any(decision.get(k)!=v for k,v in intent.items()):
            raise ValueError('replay_decision_parent_changed')
        S.sync_file(candidate,S.canonical(decision)+b'\n')
        path,previous=candidate,decision
    return path,previous


def _replay_transient_failure(work, decision, python=None):
    """A failed, exited Core stage plus specific evidence, never INCOMPLETE alone."""
    tag={'PUBLIC_DOWNLOAD_NOT_COMPLETE':'download',
         'BACKTEST_REPLAY_NOT_COMPLETE':'replay'}.get(decision.get('reason'))
    if decision.get('status')!='INCOMPLETE' or tag is None:return None
    original=decision.get('original',{});receipt=S.load(work/(tag+'.execution.json'),{})
    if receipt.get('status')!='EXITED' or receipt.get('result')!=original:return None
    original_pin=decision.get('original_evidence',{}).get('receipt_sha256')
    if original_pin is not None and original_pin!=S.file_hash(work/(tag+'.execution.json')):return None
    invocation=S.load(work/(tag+'.invocation.json'),{})
    if not invocation:
        # Old Core receipts did not retain argv as an array. Reconstruct only
        # when the exact old binding proves the parsed argv and parent scope.
        import shlex
        if python is None:return None
        binding={'feedback_key':decision['scope_identity'],
            'replay_rule_sha256':decision['replay_rule_sha256']}
        if tag=='replay':binding['data_files']=S.load(work/'downloaded_inputs.json')
        invocation={'argv':shlex.split(original.get('argv','')),'python':python,'input_binding':binding}
    binding=invocation.get('input_binding',{})
    if (receipt.get('binding')!=S.digest(invocation)
            or binding.get('feedback_key')!=decision['scope_identity']
            or binding.get('replay_rule_sha256')!=decision['replay_rule_sha256']):return None
    if binding.get('payload_sha256')is not None and binding['payload_sha256']!=decision.get('payload_sha256'):
        return None
    for name,pin in binding.get('config_files',{}).items():
        if S.file_hash(work/name)!=pin:return None
    for stage in ('download','replay','diagnostic'):
        saved=S.load(work/(stage+'.execution.json'),{})
        if not saved:continue
        if (saved.get('status')!='EXITED' or not saved.get('pid') or not saved.get('born')
                or S.process_alive(saved['pid'],saved['born'])is not False):return None
    if original.get('resource_stop') or not (original.get('exit_code') or original.get('timed_out')
            or decision.get('download_coverage_incomplete')):
        return None
    tails=[];pins={}
    for stream in ('stdout','stderr'):
        log=work/(tag+'.'+stream+'.txt')
        if original.get(stream+'_path')!=str(log) or log.is_symlink() or not log.is_file():return None
        pin={'bytes':log.stat().st_size,'sha256':S.file_hash(log)}
        prior_pin=decision.get('original_evidence',{}).get('logs',{}).get(stream)
        if (work/(tag+'.invocation.json')).exists() and prior_pin!=pin:return None
        if original.get(stream+'_sha256',pin['sha256'])!=pin['sha256']:return None
        with log.open('rb')as f:
            f.seek(max(0,pin['bytes']-65536));tails.append(f.read().decode('utf-8','replace'))
        pins[stream]=pin
    if re.search(r'ConfigurationError|InvalidStrategy|Impossible to load Strategy', '\n'.join(tails)):
        return None
    temporary=(original.get('timed_out') or re.search(
        r'\b(?:RequestTimeout|NetworkError|RateLimitExceeded|ExchangeNotAvailable|DDoSProtection|'
        r'ConnectionResetError|ConnectTimeout|ReadTimeout)\b|(?:HTTP|status(?: code)?)[ :=]*(?:429|50[234])\b',
        '\n'.join(tails)))
    return {'stage':tag,'logs':pins,'receipt_sha256':S.file_hash(work/(tag+'.execution.json'))}if temporary else None


def _replay_input_snapshot(work, data):
    pins=S.load(work/'downloaded_inputs.json',{})
    if not pins or set(pins)!={str(p.relative_to(data))for p in data.rglob('*.json')}:
        raise ValueError('replay_frozen_data_set_changed')
    for name,pin in pins.items():
        p=data/name
        if (p.is_symlink() or not p.is_file() or p.stat().st_size!=pin['bytes']
                or S.file_hash(p)!=pin['sha256']):raise ValueError('replay_frozen_data_changed')
    return pins


def _replay_attempt_plan(work, now, python=None, *, payload_sha256=None):
    """A terminal/backoff/expired replay must not contend for the child slot."""
    prior_path,prior=_replay_decision(work)
    if prior.get('payload_sha256')not in(None,payload_sha256)and payload_sha256 is not None:
        raise ValueError('replay_recovery_payload_changed')
    if not prior:return {'work':work,'recovery_from':None,'intent':None}
    number=0 if prior_path.parent==work else int(prior_path.parent.name)
    if prior.get('status')!='INCOMPLETE' or number>=2:return None
    def epoch(value):return datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()
    first=S.load(work/'decision.json')
    deadline=epoch(first['completed_at'])+6*3600
    retry_after=epoch(prior['completed_at'])+(60,300)[number]
    if now<retry_after or now>=deadline:return None
    evidence=_replay_transient_failure(prior_path.parent,prior,python)
    if evidence is None:return None
    return {'work':work/'retries'/str(number+1),'recovery_from':prior_path.parent,
        'intent':{'attempt':number+1,'parent_intent_sha256':S.file_hash(work/'intent.json'),
            'previous_decision_sha256':S.file_hash(prior_path),'transient_failure':evidence,
            'retry_after':retry_after,'deadline':deadline}}


def replay_sample_counts(root, package):
    state=S.load(Path(root)/'state/feedback_consumed.json',{})
    owners={}
    for key,reception in state.get('receptions',{}).items():
        try:
            payload=reception['payload'];event=payload['event']
            scope=[payload['owner_producer_id'],payload['source'],event['run_id'],event['event_id']]
            if (key=='signed-cursor-'+S.digest(scope)and reception.get('scope_identity')==scope
                    and reception.get('payload_sha256')==S.digest(payload)):
                owners[_replay_key(payload)]=reception
        except (KeyError,TypeError,AttributeError):continue
    results=[]
    for p in _replay_directories(root):
        reception=owners.get(p.name);owner=None
        if reception is not None:
            from feedback_state import _json
            page=_json(_transport_read(root,reception['source_ref']))
            validate_transport_page(page,page.get('after_cursor'),128)
            if not any(e['sequence']==reception['transport_sequence']and e['payload']==reception['payload']for e in page['events']):
                raise ValueError('replay_sample_owner_original_changed')
            owner=reception['payload']['event']['package_sha256']
        # Only the durable received page, bound to this directory's replay key,
        # can exclude a foreign trade. A damaged intent cannot release a pause.
        if owner is not None and owner!=package:continue
        _,d=_replay_decision(p)
        if d.get('status')in('MATCH','MISMATCH'):
            if owner is None or d.get('package_sha256')!=owner:
                raise ValueError('replay_sample_owner_not_bound')
            results.append(d)
    # A late recovery cannot replace a comparison already in the first three
    # completed samples and thereby release an existing pause.
    try:
        first=sorted(results,key=lambda x:(datetime.fromisoformat(x['completed_at'].replace('Z','+00:00')).timestamp(),
            x['transport_sequence'],x['feedback_key']))[:3]
    except (KeyError,TypeError,AttributeError)as exc:
        raise ValueError('replay_sample_metadata_inspect')from exc
    matched=sum(d['status']=='MATCH'for d in first)
    return {'completed':len(first),'matched':matched,'paused':len(first)==3 and matched<2}


def followup_allowed(root, parent):
    return (parent.get('kind')!='BAR_REPLAY_NEIGHBOR'
            or not replay_sample_counts(root,parent['package_sha256'])['paused'])


def feedback_members(parent, members):
    selected=[m for m in members if m['family']==parent['family']and m.get('pair')==parent['pair']
              and not m.get('research_panel')]
    if parent.get('kind')!='BAR_REPLAY_NEIGHBOR':return selected
    base=parent['base_row'];out=[]
    for m in selected:
        row=m['row'];keys=(set(base)|set(row))-{'param_id','minimal_roi','stoploss'}
        try:
            if any(Decimal(str(row[k]))!=Decimal(str(base[k]))for k in('minimal_roi','stoploss')):continue
        except (KeyError,InvalidOperation,ValueError):continue
        different=[k for k in keys if row.get(k)!=base.get(k)]
        if len(different)!=1:continue
        k=different[0];a,b=base.get(k),row.get(k)
        if k in('minimal_roi','stoploss')or type(a)not in(int,float)or type(b)not in(int,float)or min(a,b)<=0:continue
        out.append((abs(Decimal(str(b))/Decimal(str(a))-1),m['member_id'],m))
    return [m for _,_,m in sorted(out)]


NR_JOINT_DIAGNOSTIC = 'NR_JOINT_MISMATCH_DIAGNOSTIC_V1'


def _replay_followup_requests(root, *, errors=None, nr_diagnostic=False, nr_neighbor=False):
    errors=[]if errors is None else errors
    requests=[]
    for p in _replay_directories(root):
        try:
            decision_path,d=_replay_decision(p)
            partial = nr_diagnostic and d.get('status') == 'INCOMPLETE'
            mismatch = nr_diagnostic and d.get('status') == 'MISMATCH'
            diagnostic = partial or mismatch
            neighbor = nr_neighbor and d.get('status') == 'MATCH'
            if nr_neighbor or nr_diagnostic:
                if not diagnostic and not neighbor:continue
                if partial and (d.get('signal_comparison') not in ('CONSISTENT','INCONSISTENT')
                        or d.get('reason')!='NR_JOINT_EXECUTION_STATE_UNKNOWN'):continue
            elif d.get('status') != 'MATCH':continue
            rule=_bar_replay_rule(root,d['package_sha256'])
            if rule is None or S.file_hash(_bar_rule_path(root,d['package_sha256']))!=d['replay_rule_sha256']:
                raise ValueError('replay_original_rule_changed')
            if diagnostic and (rule.get('rule')!='FROZEN_NR_SIGNAL_REPLAY_V1'
                    or rule.get('diagnostic_followup')!='NR_ROUND_COST_DIAGNOSTIC_V1'):continue
            if (neighbor or mismatch) and (rule.get('comparison_scope') != NR_TWO_PAIR
                    or d.get('comparison_scope') != NR_TWO_PAIR or d.get('joint_state') != 'COMPARED'
                    or d.get('reason') != 'NR_FROZEN_TWO_PAIR_ROUND_COMPARED'):continue
            if neighbor and not rule['shadow_arm'].get('research_neighbors'):continue
            if diagnostic or neighbor:
                _nr_diagnostic_ack(root,d['nr_diagnostic_ack'],d['transport_sequence'])
            saved=FeedbackStore(root).record(d['feedback_key'])
            reception=saved.get('receptions')if isinstance(saved,dict)else None
            if (not isinstance(reception,dict)or saved.get('ack_plan')is not None
                    or reception.get('scope_identity')!=d['scope_identity']
                    or reception.get('payload_sha256')!=S.digest(reception.get('payload',{}))
                    or d['feedback_key']!='signed-cursor-'+S.digest(d['scope_identity'])
                    or _replay_key(reception['payload'])!=p.name):
                raise ValueError('replay_parent_original_not_durable')
            from feedback_state import _json
            page=_json(_transport_read(root,reception['source_ref']))
            if not any(e['sequence']==d['transport_sequence']and e['payload']==reception['payload']for e in page['events']):
                raise ValueError('replay_parent_original_page_changed')
            parent={'kind':'BAR_REPLAY_NEIGHBOR','feedback_key':d['feedback_key'],
                'scope_identity':d['scope_identity'],'decision_sha256':S.file_hash(decision_path),
                'pair':reception['payload']['event']['pair'],'event_id':d['event_id'],'run_id':d['run_id'],
                'package_sha256':d['package_sha256'],'replay_decision_ref':str(decision_path.relative_to(root))}
            if diagnostic:
                parent.update(kind=NR_JOINT_DIAGNOSTIC if mismatch else 'NR_CONDITIONAL_DIAGNOSTIC_V1',round_identity=p.name,
                    replay_rule_sha256=d['replay_rule_sha256'],parent_source_ref=reception['source_ref'],
                    payload_sha256=reception['payload_sha256'],signal_comparison=d['signal_comparison'],
                    acknowledgement=d['nr_diagnostic_ack'])
            elif neighbor:
                template=rule['shadow_arm']['research_neighbors'].get(parent['pair'])
                if template is None:continue
                parent.update(kind='NR_MATCH_RESEARCH_NEIGHBOR_V1',round_identity=p.name,
                    replay_rule_sha256=d['replay_rule_sha256'],template=template)
            elif rule['rule'] == 'FROZEN_NR_SIGNAL_REPLAY_V1':
                if rule.get('shadow_arm',{}).get('research_neighbors',{}).get(parent['pair']):continue
                raise ValueError('nr_match_requires_frozen_research_baseline')
            else:parent.update(family=rule['family'],pair=rule['pair'],base_row=rule['base_row'])
            requests.append(parent)
        except (ValueError,OSError,KeyError,TypeError,AttributeError)as exc:
            if isinstance(exc,OSError)and not nr_diagnostic:raise
            errors.append({'path':str(p.relative_to(root)),'reason':str(exc)[:256]})
    return requests


def nr_diagnostic_context(root, parent):
    """Recover the committed NR diagnostic parent from the original ACK and replay."""
    if parent not in _replay_followup_requests(root,nr_diagnostic=True):
        raise ValueError('nr_diagnostic_parent_changed')
    saved=FeedbackStore(root).record(parent['feedback_key'])
    payload=saved['receptions']['payload']
    import continuing_plan as C
    decision=S.load(C._safe(root,parent['replay_decision_ref']))
    return payload,decision


def _nr_diagnostic_ack(root,refs,sequence):
    import contract_v1 as C
    from feedback_state import _json
    request=_json(_transport_read(root,refs['request']))
    receipt=_json(_transport_read(root,refs['receipt']))
    unsigned={k:v for k,v in request.items()if k!='signature'}
    if (receipt.get('domain')!='qf.research.feedback.ack.v1'
            or receipt.get('producer_id')!='research-01' or receipt.get('live')is not False
            or receipt.get('receipt_id')!='feedback-ack-'+S.digest(C.canonical_bytes(unsigned))
            or type(receipt.get('ack_cursor'))is not int
            or receipt['ack_cursor']<sequence or receipt.get('through_cursor')!=request.get('through_cursor')
            or receipt['through_cursor']<sequence
            or receipt.get('scope_sha256')!=S.digest(C.canonical_bytes(sorted(TRANSPORT_OWNERS)))):
        raise ValueError('nr_diagnostic_ack_not_confirmed')


def compare_bar_replay(rule, execution, trades):
    """Compare native paper fills with the frozen replay, never with old profits."""
    if rule.get('execution_pairs'):
        return {'status':'INCOMPLETE','reason':'JOINT_PORTFOLIO_STATE_UNKNOWN'}
    seconds=rule['timeframe_minutes']*60
    def at(value):return datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()
    if any(execution.get(k)=='UNKNOWN'for k in('opened_at','net_profit','stake_amount','funding_fees')):
        return {'status':'INCOMPLETE','reason':'NATIVE_COST_OR_TIME_UNKNOWN'}
    if Decimal(execution['stake_amount'])<=0:return {'status':'INCOMPLETE','reason':'NATIVE_STAKE_UNKNOWN'}
    if any(f.get(k)=='UNKNOWN'for f in execution.get('fills',[])for k in('price','quantity')) or any(f.get('amount')=='UNKNOWN'or f.get('currency')!='USDT'for f in execution.get('fees',{}).values()):
        return {'status':'INCOMPLETE','reason':'NATIVE_FEE_OR_FILL_UNKNOWN'}
    opened=at(execution['opened_at']);candidates=[]
    for t in trades:
        if (t.get('pair')!=rule['pair']or bool(t.get('is_short'))!=(execution['direction']=='SHORT')
                or t.get('exit_reason')=='force_exit'):continue
        delta=abs(at(t['open_date'])-opened)
        if delta<=seconds*rule['entry_bar_tolerance']:candidates.append((delta,t['open_date'],t))
    if not candidates:return {'status':'MISMATCH','reason':'NO_SAME_DIRECTION_ENTRY_WITHIN_ONE_BAR'}
    t=min(candidates,key=lambda x:x[:2])[2]
    if any(type(t.get(k))not in(int,float)for k in('profit_abs','stake_amount','funding_fees'))or t['stake_amount']<=0:
        return {'status':'INCOMPLETE','reason':'REPLAY_COST_EXPORT_INCOMPLETE'}
    delta=abs(Decimal(str(t['profit_abs']))/Decimal(str(t['stake_amount']))-
              Decimal(execution['net_profit'])/Decimal(execution['stake_amount']))
    return {'status':'MATCH'if delta<=Decimal(rule['profit_stake_tolerance'])else'MISMATCH',
        'reason':'FROZEN_ENTRY_AND_NET_STAKE_COMPARISON','net_stake_difference':str(delta),
        'replay_trade':t,'economic_qualification':'NOT_GRANTED','counts_as_OOS':False}



def _replay_runner():
    """Use frozen Core without changing its shared globals or public interface."""
    import importlib.util,research_item
    if not hasattr(_replay_runner,'module'):
        spec=importlib.util.spec_from_file_location('_qf_feedback_replay_core',research_item.__file__)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        _replay_runner.module=module
    return _replay_runner.module


def _replay_run(core, args, tag, work, *, binding, python, payload_sha256):
    inputs=dict(binding)
    old=S.load(work/(tag+'.execution.json'),{})
    legacy=old and not(work/(tag+'.invocation.json')).exists()
    if not legacy:
        inputs.update(payload_sha256=payload_sha256,config_files={n:S.file_hash(work/n)
            for n in ('backtest.config.json','download.config.json')if(work/n).is_file()})
    invocation={'argv':args,'python':python,'input_binding':inputs}
    if old and old.get('binding')!=S.digest(invocation):raise ValueError('replay_stage_binding_changed')
    S.exclusive(work/(tag+'.invocation.json'),S.canonical(invocation)+b'\n')
    core.ROOT=str(work);core.PY=python;core.INPUT_BINDING=inputs;core.HISTORICAL_JOB=None
    return core.run_freqtrade(args,tag,str(work))


def _replay_failure_evidence(work, tag):
    return {'receipt_sha256':S.file_hash(work/(tag+'.execution.json')),
        'logs':{stream:{'bytes':(work/(tag+'.'+stream+'.txt')).stat().st_size,
            'sha256':S.file_hash(work/(tag+'.'+stream+'.txt'))}for stream in ('stdout','stderr')}}


def _replay_data_coverage(data, rule, start, end):
    """Missing download coverage is INCOMPLETE, never a model mismatch."""
    import math,json,input_versions as I
    slug=rule['pair'].replace('/','_').replace(':','_')
    first=(start-rule['warmup_candles']*rule['timeframe_minutes']*60)*1000
    last=end*1000
    for kind in ('futures','mark','funding_rate'):
        files=list((data/'futures').glob(slug+'-*'+'-'+kind+'.json'))
        if kind!='funding_rate':
            files=[p for p in files if p.name==slug+'-'+rule['timeframe']+'-'+kind+'.json']
        if len(files)!=1:return {'kind':kind,'reason':'MISSING_OR_AMBIGUOUS_FILE'}
        if files[0].stat().st_size>I.FILE_LIMIT:return {'kind':kind,'reason':'EXISTING_INPUT_FILE_BOUND'}
        with files[0].open('r')as f:rows=json.load(f)
        step=8*3600000 if kind=='funding_rate'else rule['timeframe_minutes']*60000
        expected=list(range(int(math.ceil(first/step))*step,last,step))
        if (type(rows)is not list or any(type(row)is not list or len(row)not in((2,6)if kind=='funding_rate'else(6,))
                or any(type(v)not in(int,float)or not math.isfinite(v)for v in row)for row in rows)):
            return {'kind':kind,'reason':'INVALID_ROWS'}
        selected=[row[0]for row in rows if first<=row[0]<last]
        if selected!=expected:return {'kind':kind,'reason':'FROZEN_INTERVAL_INCOMPLETE'}
    return None


def _perform_bar_replay(root, reception, rule, work, python, *, recovery_from=None, nr_joint_reader=None):
    """Use the original Core invocation journal and public download command."""
    if rule['rule']=='FROZEN_GENERATED_RETURN_PAPER_V2':
        import generated_return_replay as replay
        payload = reception['payload']
        return replay.observe(root,payload,rule,_round_execution(payload),_entry_request_evidence(payload))
    if rule['rule']=='FROZEN_NR_SIGNAL_REPLAY_V1':
        # advance_bar_replay has read back the original durable page and its exact payload hash.
        proof = (reception.get('entry_input_observation', {}).get(FLAT_WITNESS)
                 if reception.get('origin') == 'SIGNED_CURSOR_TRANSPORT_V1'
                 and reception.get('status') == 'DURABLY_DISPOSED' else None)
        return _perform_nr_signal_replay(root,reception['payload'],rule,joint_reader=nr_joint_reader,durable_flat=proof)
    if rule.get('execution_pairs'):
        return {'status':'INCOMPLETE','reason':'JOINT_PORTFOLIO_STATE_UNKNOWN',
            'execution_pairs':rule['execution_pairs'],'execution_config_sha256':rule['execution_config_sha256']}
    import copy,json,os,math
    core=_replay_runner()
    import input_versions as I
    execution=_round_execution(reception['payload']);row=reception['payload']['event']
    if execution is None or execution.get('opened_at')=='UNKNOWN':
        return {'status':'INCOMPLETE','reason':'NATIVE_OPEN_TIME_UNKNOWN'}
    import freqtrade
    if freqtrade.__version__!=rule['engine']or os.environ.get('QF_NATIVE_ENGINE_IMAGE')!=rule['engine_image']:
        return {'status':'INCOMPLETE','reason':'FROZEN_REPLAY_ENGINE_NOT_LOADED'}
    seconds=rule['timeframe_minutes']*60
    opened=datetime.fromisoformat(execution['opened_at'].replace('Z','+00:00')).timestamp()
    closed=datetime.fromisoformat(execution['closed_at'].replace('Z','+00:00')).timestamp()
    start=int(opened//seconds*seconds-seconds);end=int(math.ceil(closed/seconds)*seconds+seconds)
    if datetime.now(timezone.utc).timestamp()<end:return {'status':'WAIT_CLOSED_CANDLE'}
    package=Path(root)/'packages'
    matches=[p for p in package.iterdir()if p.is_dir()and (p/'manifest.json').is_file()
             and S.load(p/'manifest.json').get('strategy_class')==rule['strategy_class']]
    matches=[p for p in matches if S.file_hash(p/'strategy.py')==rule['strategy_sha256']]
    if len(matches)!=1:raise ValueError('replay_original_strategy_not_unique')
    source=matches[0]/'strategy.py'
    if recovery_from is not None:
        retry_intent=S.load(work/'intent.json',{})
        if retry_intent.get('payload_sha256',S.digest(reception['payload']))!=S.digest(reception['payload']):
            raise ValueError('replay_recovery_payload_changed')
        for name,pin in retry_intent.get('source_configs',{}).items():
            if S.file_hash(recovery_from/name)!=pin:raise ValueError('replay_recovery_config_changed')
    cfg=copy.deepcopy(S.load(recovery_from/'backtest.config.json'if recovery_from is not None
        else Path(root)/'items'/rule['item']/'execution/config.json'))
    cfg.pop('available_capital',None);cfg.pop('futures_funding_rate',None)
    data=work/'data'
    reuse_data=recovery_from is not None and (recovery_from/'downloaded_inputs.json').exists()
    if reuse_data:
        data=Path(S.load(recovery_from/'backtest.config.json')['datadir'])
        replay_root=Path(root)/'state/feedback_replays'/_replay_key(reception['payload'])
        if not data.resolve().is_relative_to(replay_root.resolve()) or data.is_symlink():
            raise ValueError('replay_frozen_data_path')
        _replay_input_snapshot(recovery_from,data)
    user=work/'user_data';results=user/'backtest_results'
    results.mkdir(parents=True,exist_ok=True);data.mkdir(exist_ok=True)
    cfg.update(dry_run=True,dry_run_wallet=500,stake_amount=20,max_open_trades=1,
        fee=float(rule['fee_per_side']),timeframe=rule['timeframe'],datadir=str(data),
        user_data_dir=str(user),db_url='sqlite://',strategy_path=str(matches[0]))
    cfg['exchange']['pair_whitelist']=[rule['pair']]
    for key in('key','secret','password','apiKey'):cfg['exchange'][key]=''
    download=copy.deepcopy(cfg);download['exchange'].get('ccxt_config',{}).pop('urls',None)
    config=work/'backtest.config.json';download_config=work/'download.config.json'
    S.exclusive(config,S.canonical(cfg)+b'\n');S.exclusive(download_config,S.canonical(download)+b'\n')
    invocation=I.public_download_argv(python,download_config,data,user,[rule['pair']],rule['timeframe'],
        str(start-rule['warmup_candles']*seconds)+'-'+str(end))
    binding={'feedback_key':reception['scope_identity'],
        'replay_rule_sha256':S.file_hash(_bar_rule_path(root,row['package_sha256']))}
    def invoke(args, tag):
        return _replay_run(core,args,tag,work,binding=binding,python=python,
            payload_sha256=S.digest(reception['payload']))
    # Recover backtesting on the already-frozen data, without downloading a
    # different snapshot. A failed download instead gets a fresh private dir.
    if reuse_data:
        data_pins=_replay_input_snapshot(recovery_from,data)
    else:
        downloaded=invoke(invocation[1:],'download')
        if downloaded['exit_code']or downloaded['timed_out']or downloaded.get('resource_stop'):
            return {'status':'INCOMPLETE','reason':'PUBLIC_DOWNLOAD_NOT_COMPLETE','original':downloaded,
                'original_evidence':_replay_failure_evidence(work,'download')}
        coverage=_replay_data_coverage(data,rule,start,end)
        if coverage is not None:
            return {'status':'INCOMPLETE','reason':'PUBLIC_DOWNLOAD_NOT_COMPLETE','original':downloaded,
                'download_coverage_incomplete':coverage,'original_evidence':_replay_failure_evidence(work,'download')}
        data_pins={str(p.relative_to(data)):{'bytes':p.stat().st_size,'sha256':S.file_hash(p)}for p in data.rglob('*.json')}
    S.exclusive(work/'downloaded_inputs.json',S.canonical(data_pins)+b'\n')
    binding['data_files']=data_pins
    args=['-m','freqtrade','backtesting','--config',str(config),'--datadir',str(data),
        '--data-format-ohlcv','json','--userdir',str(user),'--strategy-path',str(matches[0]),
        '--strategy',rule['strategy_class'],'--timeframe',rule['timeframe'],
        '--timerange',str(start)+'-'+str(end),'--cache','none','--export','trades',
        '--backtest-directory',str(results)]
    replay=invoke(args,'replay')
    if replay['exit_code']or replay['timed_out']or replay.get('resource_stop'):
        return {'status':'INCOMPLETE','reason':'BACKTEST_REPLAY_NOT_COMPLETE','original':replay,
            'original_evidence':_replay_failure_evidence(work,'replay')}
    archives=[a for a in replay['artifacts']if a['path'].endswith('.zip')]
    if len(archives)!=1:raise ValueError('replay_original_archive')
    with zipfile.ZipFile(archives[0]['path'])as z:
        documents={n:json.loads(z.read(n))for n in z.namelist()if n.endswith('.json')}
        reports=[v for v in documents.values()if isinstance(v,dict)and isinstance(v.get('strategy'),dict)]
        if len(reports)!=1:raise ValueError('replay_original_report')
        report=reports[0];trades=report['strategy'][rule['strategy_class']]['trades']
    _replay_input_snapshot(work,data)
    result=compare_bar_replay(rule,execution,trades)
    result.update(original_replay=replay,parent_feedback_id=row['event_id'])
    try:paused=replay_sample_counts(root,row['package_sha256'])['paused']
    except ValueError:paused=True  # Preserve the real comparison when another directory is corrupt.
    if result['status']=='MISMATCH'and not paused:
        # One real diagnostic successor, retaining its exact Core receipt.
        diagnostic=['-m','freqtrade','recursive-analysis','--config',str(config),
            '--datadir',str(data),'--data-format-ohlcv','json','--userdir',str(user),
            '--strategy-path',str(matches[0]),'--strategy',rule['strategy_class'],
            '--timeframe',rule['timeframe'],'--timerange',str(start)+'-'+str(end)]
        try:result['diagnostic_child']=invoke(diagnostic,'diagnostic')
        except (ValueError,RuntimeError,OSError,BlockingIOError)as exc:
            result['diagnostic_child']={'state':'INCOMPLETE','error_type':type(exc).__name__}
        result['diagnostic_parent_feedback_id']=row['event_id']
    return result



def advance_bar_replay(root, *, python, run=None, clock=None, nr_joint_reader=None):
    """The existing single loop's child slot, after reception/ACK durability."""
    state=S.load(Path(root)/'state/feedback_consumed.json',{})
    for key,reception in state.get('receptions',{}).items():
        decision=state.get('successor_followups',{}).get(key,{})
        if decision.get('status')!='REPLAY_PENDING':continue
        payload=reception['payload'];rule=_bar_replay_rule(root,payload['event']['package_sha256'])
        if rule is None:continue
        work=Path(root)/'state/feedback_replays'/_replay_key(payload)
        intent={'feedback_key':key,'scope_identity':reception['scope_identity'],
            'event_id':payload['event']['event_id'],'run_id':payload['event']['run_id'],
            'package_sha256':payload['event']['package_sha256'],'transport_sequence':reception['transport_sequence'],
            'replay_rule_sha256':S.file_hash(_bar_rule_path(root,payload['event']['package_sha256'])),
            'parent_source_ref':reception['source_ref'],'G2_improvement':False}
        prior_intent=S.load(work/'intent.json',{})
        if rule.get('diagnostic_followup')=='NR_ROUND_COST_DIAGNOSTIC_V1':
            try:
                if 'nr_diagnostic_ack'in prior_intent:ack=prior_intent['nr_diagnostic_ack']
                else:
                    _,_,meta=_transport_state(root)
                    if meta['remote_ack_cursor']<reception['transport_sequence']:continue
                    ack=dict(request=meta['last_ack_request_ref'],receipt=meta['last_ack_receipt_ref'])
                _nr_diagnostic_ack(root,ack,reception['transport_sequence'])
                intent['nr_diagnostic_ack']=ack
            except (ValueError,OSError,KeyError,TypeError):continue
        if prior_intent and prior_intent!=intent:continue  # Same trade's detail event never derives twice.
        work.mkdir(parents=True,exist_ok=True)
        S.exclusive(work/'intent.json',S.canonical(intent)+b'\n')
        try:
            payload_sha256=S.digest(payload)
            if reception.get('payload_sha256')!=payload_sha256:
                raise ValueError('replay_reception_payload_changed')
            from feedback_state import _json
            try:page=_json(_transport_read(root,reception['source_ref']))
            except OSError as exc:
                raise ValueError('replay_original_page_unreadable')from exc
            if not any(e['sequence']==reception['transport_sequence']and S.digest(e['payload'])==payload_sha256 for e in page['events']):
                raise ValueError('replay_original_payload_changed')
            now=datetime.now(timezone.utc).timestamp()if clock is None else clock
            if _replay_attempt_plan(work,now,python,payload_sha256=payload_sha256)is None:continue
            with S.lock(Path(root)/'state/.core-research.lock',wait=False):
                # Recheck under the existing child-slot lock, including a
                # decision whose publication succeeded before a lost ACK.
                now=datetime.now(timezone.utc).timestamp()if clock is None else clock
                plan=_replay_attempt_plan(work,now,python,payload_sha256=payload_sha256)
                if plan is None:continue
                attempt=plan['work'];recovery_from=plan['recovery_from']
                if plan['intent']is not None:
                    plan['intent']['payload_sha256']=S.digest(payload)
                    plan['intent']['source_configs']={n:S.file_hash(recovery_from/n)
                        for n in ('backtest.config.json','download.config.json','downloaded_inputs.json')
                        if(recovery_from/n).is_file()}
                    S.exclusive(attempt/'intent.json',S.canonical(plan['intent'])+b'\n')
                try:
                    result=(run(root,reception,rule,attempt,python)if run is not None else
                        _perform_bar_replay(root,reception,rule,attempt,python,recovery_from=recovery_from,
                            nr_joint_reader=nr_joint_reader))
                except BlockingIOError:raise
                except (ValueError,OSError,KeyError)as exc:
                    result={'status':'INCOMPLETE','reason':'REPLAY_NOT_COMPLETE','error_type':type(exc).__name__}
                if result.get('status') in ('WAIT_CLOSED_CANDLE', WAIT_NR_JOINT, 'WAIT_RETURN_PAPER_CLOSE'):continue
                stamp=S.now()if clock is None else datetime.fromtimestamp(clock,timezone.utc).isoformat()
                S.exclusive(attempt/'decision.json',S.canonical(dict(intent,**result,payload_sha256=S.digest(payload),completed_at=stamp))+b'\n')
        except BlockingIOError:return 'WAIT_FEEDBACK_REPLAY_CHILD'
        except (ValueError,KeyError)as exc:
            S.observe(root,feedback_replay={'event_id':intent['event_id'],'status':'QUARANTINED',
                'error_type':type(exc).__name__,'reason':str(exc),'G2_improvement':False})
            continue
        try:sample=replay_sample_counts(root,intent['package_sha256'])
        except ValueError:sample={'error':'replay_sample_unreadable','paused':True}
        S.observe(root,feedback_replay={'event_id':intent['event_id'],'status':result['status'],
            'diagnostic':'EXECUTED'if result.get('diagnostic_child',{}).get('exit_code')==0 else'NOT_EXECUTED',
            'counts_as_OOS':False,'G2_improvement':False,'sample':sample})
        return 'PROGRESS'
    return None
