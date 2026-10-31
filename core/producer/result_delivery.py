"""Bounded candidate receipts; original results stay on D, no strategy execution."""
from datetime import datetime, timezone, timedelta
from contextlib import ExitStack
import json
import os
import re
from pathlib import Path
import time
import urllib.request
import contract_v1 as C
import supply_core as S

MAX_QUEUED = 4096
MAX_BYTES = 12000
RECEIPT_KEYS = {"schema_version", "receipt_id", "status", "purpose", "result_sha256",
                "candidate_sha256", "original_decision", "first_received_at", "duplicate",
                "execution_qualification", "live"}


def _capacity(root):
    """Same explicit document as Hub/reporting; no Hub module on Mini."""
    policy = S.load(Path(root)/"freeze/result_delivery.json", {})
    if 'capacity' not in policy:
        return False  # Existing, unexpanded profile keeps its original bounds.
    value = policy['capacity']
    if value is None:
        return None
    fields = {'results', 'transports', 'logical_bytes', 'full_retained_bytes',
              'physical_bytes', 'write_reserve_bytes'}
    if (type(value) is not dict or set(value) != fields | {'schema_version', 'backup_paths'}
            or type(value['schema_version']) is not int or value['schema_version'] != 1
            or any(type(value[k]) is not int or not 0 < value[k] <= 2**53-1 for k in fields)
            or value['full_retained_bytes'] < value['logical_bytes']
            or value['write_reserve_bytes'] < MAX_BYTES
            or type(value['backup_paths']) is not list
            or any(type(p) is not str or '\0' in p or not Path(p).is_absolute() or '..' in Path(p).parts
                   for p in value['backup_paths'])
            or len(set(value['backup_paths'])) != len(value['backup_paths'])):
        raise ValueError('result_capacity_policy')
    return value


def _budget(root, capacity, *, add_results=0, add_transports=0, add_bytes=0):
    if capacity is None:
        raise ValueError('result_capacity_policy_required')
    if capacity is False:
        return
    root = Path(root)
    block = os.statvfs(root).f_frsize
    # One serialized upload round may publish request, response and atomic row.
    # This is a reserve derived from existing byte bounds, not a throughput guess.
    if block <= 0 or capacity['write_reserve_bytes'] < (2*((MAX_BYTES+block-1)//block)+((S.MAX_STATE+block-1)//block))*block:
        raise ValueError('result_capacity_write_reserve')
    if add_bytes > capacity['write_reserve_bytes']:
        raise ValueError('result_capacity_write_reserve')
    rows = list((root/'outbox').glob('*.result-queued'))
    transports = list((root/'outbox/result_transports').glob('*.json'))
    receipts = list((root/'outbox/result_receipts').glob('*.json'))
    logical = sum(path.lstat().st_size for path in rows + transports + receipts)
    physical = retained = 0
    # Include full package files and crash-left temporary files in the same
    # retained/physical budget; research input/raw-result custody is separate.
    for folder in (root/'outbox', root/'packages'):
        if folder.is_symlink():
            raise ValueError('result_outbox_storage_inspect_required')
        for path in folder.rglob('*'):
            if path.is_symlink():
                raise ValueError('result_outbox_storage_inspect_required')
            if path.is_dir():
                continue
            info = path.lstat()
            if not path.is_file() or info.st_nlink != 1 or path.resolve() != path:
                raise ValueError('result_outbox_storage_inspect_required')
            retained += info.st_size
            physical += max(info.st_size, info.st_blocks*512)
    if (len(rows)+add_results)*100 >= capacity['results']*80 or (
            len(transports)+add_transports)*100 >= capacity['transports']*80 or (
            logical+add_bytes)*100 >= capacity['logical_bytes']*80 or (
            retained+add_bytes)*100 >= capacity['full_retained_bytes']*80 or (
            physical+capacity['write_reserve_bytes'])*100 >= capacity['physical_bytes']*80:
        raise ValueError('result_outbox_budget')


def _original_trial(root, item, result, result_file_hash):
    """A delivery cannot create a second trial or replace a trial's full hash."""
    attempt = result.get('attempt_id')
    if attempt is None:
        return False
    if type(attempt) is not str or not re.fullmatch('[0-9a-f]{64}', attempt):
        raise ValueError('result_original_trial_inspect_required')
    with S.lock(Path(root)/"state/.core-write.lock"):
        jobs = [j for j in S.state_locked(root)['supply']['jobs'] if j.get('attempt_id') == attempt]
        path = Path(root)/'records/qfthin_research.jsonl'
        if path.is_symlink() or not path.is_file():
            raise ValueError('result_original_trial_inspect_required')
        matches = []
        with path.open(encoding='utf-8') as stream:
            for line in stream:
                if len(line.encode()) > MAX_BYTES:
                    raise ValueError('result_original_trial_inspect_required')
                try:
                    value = json.loads(line)
                except ValueError as error:
                    raise ValueError('result_original_trial_inspect_required') from error
                if type(value) is not dict:
                    raise ValueError('result_original_trial_inspect_required')
                if value.get('attempt_id') == attempt:
                    matches.append(value)
        if len(jobs) != 1 or len(matches) != 1:
            raise ValueError('result_original_trial_inspect_required')
        job, trial = jobs[0], matches[0]
        if (trial.get('classification') != 'RESEARCH_ITEM'
                or trial.get('research_status') != result.get('research_status')
                or trial.get('result_sha256') != result_file_hash
                or trial.get('delivery_kind') == 'RESEARCH_RESULT'
                or job.get('result_sha256') != result_file_hash
                or job.get('status') not in ('LOCAL_RESULT_READY', 'FAILED', 'PACKAGED')
                or any(job.get(k) != result.get(k) for k in
                       ('attempt_id', 'candidate_hash', 'param_id', 'stage', 'timerange'))
                or any(trial.get(k) != result.get(k) for k in ('attempt_id', 'candidate_hash'))
                or any(job.get(k) != result.get('input_binding',{}).get(k) for k in
                       ('input_version', 'config_sha256', 'evaluation_sha256', 'strategy_sha256', 'data_sha256'))
                or job.get('item') != item or trial.get('item') != item or result.get('item') != item):
            raise ValueError('result_original_trial_inspect_required')
        return True


def _allowed_receipt_producers(value):
    if (type(value) not in (list, tuple) or len(value) > 8
            or any(type(p) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", p) for p in value)
            or len(set(value)) != len(value)):
        raise ValueError("receipt_producer_scope")
    return tuple(value)


def validate_receipt(doc, row, *, allowed_receipt_producers=()):
    allowed = _allowed_receipt_producers(allowed_receipt_producers)
    if (type(doc) is not dict or set(doc) not in (RECEIPT_KEYS, RECEIPT_KEYS | {"origin_producer_id"})
            or type(doc.get("schema_version")) is not int or doc["schema_version"] != 1
            or doc.get("purpose") != "RESEARCH_RESULT_ONLY" or type(doc.get("duplicate")) is not bool
            or type(doc.get("first_received_at")) is not str):
        raise ValueError("receipt_schema")
    try:
        first = datetime.fromisoformat(doc["first_received_at"].replace("Z", "+00:00"))
        if first.tzinfo is None or first.utcoffset() != timedelta(0):
            raise ValueError("utc_required")
    except ValueError:
        raise ValueError("receipt_schema") from None
    origin = row["producer_id"]
    if "origin_producer_id" in doc:
        origin = doc["origin_producer_id"]
        if (type(origin) is not str or origin == row["producer_id"]
                or origin not in allowed or doc["duplicate"] is not True):
            raise ValueError("receipt_identity")
    expected = "research-result-"+S.digest(C.canonical_bytes([origin,row["result_sha256"]]))
    if (doc.get("receipt_id") != expected or doc.get("result_sha256") != row["result_sha256"]
            or S.digest(C.canonical_bytes(row["result"])) != row["result_sha256"]
            or doc.get("candidate_sha256") != row["result"]["candidate_sha256"]
            or doc.get("original_decision") != row["result"]["original_decision"]
            or doc.get("status") != "VERIFIED" or doc.get("live") is not False
            or doc.get("execution_qualification") != "NOT_GRANTED"):
        raise ValueError("receipt_identity")


def enabled(root):
    policy = S.load(Path(root)/"freeze/result_delivery.json", {})
    return (type(policy.get("schema_version")) is int and policy["schema_version"] == 1 and policy.get("enabled") is True
            and policy.get("path") == "/api/research/result"
            and type(policy.get("compatible_reader_commit")) is str
            and re.fullmatch(r"[0-9a-f]{40}", policy["compatible_reader_commit"]) is not None
            and type(policy.get("authority_ref")) is str
            and 1 <= len(policy["authority_ref"]) <= 512)


def use_light(root, candidate):
    if not enabled(root):
        return False
    policy = S.load(Path(root)/"freeze/result_delivery.json")
    full = policy.get("full_package_candidates", {})
    if (type(full) is not dict or len(full) > 32 or any(
            type(k) is not str or not re.fullmatch(r"[0-9a-f]{64}", k)
            or type(v) is not str or not 1 <= len(v) <= 512 for k, v in full.items())):
        raise ValueError("full_package_policy_invalid")
    # Research KEEP is an original screen verdict, not economic qualification.
    # Explicit diagnostics/promotions retain the existing whole-package route.
    return candidate not in full


def queue(root, item, param, result, original_decision):
    """No signature or transport until the fixed compatible policy is adopted."""
    root = Path(root)
    if not item.isdigit() or original_decision not in ("KEEP", "TEST", "REJECT"):
        raise ValueError("result_delivery_identity")
    binding = result.get("input_binding", {})
    candidate = result.get("candidate_hash")
    if (type(candidate) is not str or len(candidate) != 64
            or any(c not in "0123456789abcdef" for c in candidate)):
        raise ValueError("result_candidate_identity")
    source = root/"items"/item/"result.json"
    if source.is_symlink() or not source.is_file() or S.load(source) != result:
        raise ValueError("result_original_changed")
    evaluation = binding.get("evaluation_sha256")
    if (type(evaluation) is not str or len(evaluation) != 64
            or any(c not in "0123456789abcdef" for c in evaluation)
            or not binding.get("data_sha256") or not result.get("completed_at", result.get("ended_at"))):
        raise ValueError("result_input_evaluation_or_time")
    # The runner writes ISO UTC +00:00; the signed transport contract uses Z.
    # Preserve the original result bytes/hash and normalize only this transport
    # timestamp, rejecting naive or non-UTC originals rather than guessing.
    completed = result.get("completed_at", result.get("ended_at"))
    try:
        stamp = datetime.fromisoformat(completed.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() != timedelta(0):
            raise ValueError("utc_required")
        completed_z = stamp.isoformat().replace("+00:00", "Z")
    except (TypeError, AttributeError, ValueError):
        raise ValueError("result_completed_time_utc") from None
    doc = {"candidate_sha256": candidate, "input_sha256": S.digest(binding["data_sha256"]),
           "evaluation_sha256": evaluation, "original_decision": original_decision,
           "result_file_sha256": S.file_hash(source),
           "completed_at": completed_z,
           "original_ref": "items/"+item+"/result.json"}
    identity = S.digest(C.canonical_bytes(doc))
    path = root/"outbox"/("result-"+identity+".result-queued")
    with S.lock(root/"state/.core-result-queue.lock"):
        capacity = _capacity(root)
        original_trial = (capacity is not False and _original_trial(root,item,result,S.file_hash(source)))
        queued = list((root/"outbox").glob("*.result-queued"))
        for prior in queued:
            value = S.load(prior)
            if value.get("item") == item and value.get("result_sha256") != identity:
                raise ValueError("result_original_changed_after_queue")
        old = S.load(path)
        if old:
            if old.get("result") != doc or old.get("result_sha256") != identity:
                raise ValueError("result_outbox_conflict")
            row = old
        else:
            if not enabled(root):
                return None
            if capacity is False and len(queued) >= MAX_QUEUED:
                raise ValueError("result_outbox_budget")
            producer = S.load(root/"handoff/HANDOFF.json")["producer_id"]
            row = {"schema_version": 1, "delivery_kind": "RESEARCH_RESULT", "producer_id": producer,
                   "result_sha256": identity, "result": doc, "item": item, "param_id": param,
                   "status": "QUEUED", "attempts": 0, "created_at": S.now(), "next_attempt_epoch": 0}
            if capacity is not False and len(S.canonical(row))+1 > S.MAX_STATE:
                raise ValueError('result_outbox_row_bound')
            _budget(root,capacity,add_results=1,add_bytes=len(S.canonical(row))+1)
            S.atomic(path, row)
        if original_trial:
            # The original attempt already records the full result file hash.
            # Outbox/transport/receipt files retain delivery state separately.
            return row
        # Repeat after an outbox/record crash; append_once preserves one result.
        S.append_once(root/"records/qfthin_research.jsonl", {
            "classification": "RESEARCH_ITEM", "delivery_kind": "RESEARCH_RESULT",
            "package_id": "result-"+identity, "item": item, "param_id": param,
            "candidate_hash": candidate, "stage": result["stage"], "timerange": result["timerange"],
            "verdict": original_decision, "result_sha256": identity,
            "result_file_sha256": doc["result_file_sha256"], "recorded_at_utc": S.now(),
            "economic_qualification": "UNKNOWN", "upload_status": "QUEUED",
            **({"research_purpose":"COST_ONLY_REEVALUATION",
                "original_candidate_hash":result["original_candidate_hash"],
                "reevaluation_id":result["cost_context"]["reevaluation_id"],"applied":0,"G2":"UNPROVEN"}
               if result.get("cost_context") else {})}, "package_id", "result-"+identity)
        return row


def upload_once(root, *, opener=None, signer=None):
    """One original receipt, bounded retry; no ordinary old ZIP migration."""
    from refresh_hub_status import HUB, opener as default_opener
    import pack_new as P
    root = Path(root)
    if S.control(root)["pause_upload"]:
        return {"state": "UPLOAD_PAUSED"}
    if not enabled(root):
        return {"state": "RESULT_DELIVERY_NOT_ENABLED"}
    # Only the locally adopted policy can grant finite old-receipt scope.
    # A Hub response can never extend this list.
    allowed = _allowed_receipt_producers(
        S.load(root/"freeze/result_delivery.json").get("allowed_receipt_producers", []))
    with S.lock(root/"state/.core-result-upload.lock", wait=False):
        due = None
        for path in (root/"outbox").glob("*.result-queued"):
            row = S.load(path)
            if row.get("status") in ("VERIFIED", "NEEDS_REPAIR") or row.get("next_attempt_epoch", 0)>time.time():
                continue
            try:
                created = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
                if created.tzinfo is None or created.utcoffset() != timedelta(0):
                    raise ValueError("utc_required")
            except (KeyError, TypeError, AttributeError, ValueError):
                raise ValueError("result_outbox_created_time_utc") from None
            # Retries preserve created_at. New small hashes cannot overtake an
            # older due result; filenames give equal timestamps a stable tie.
            key = (created, path.name)
            if due is None or key < due[0]:
                due = (key, path, row)
        if due is not None:
            _, path, row = due
            from pack_new import ERROR_HISTORY_LIMIT
            if len(row.get("error_history", [])) >= ERROR_HISTORY_LIMIT:
                row.update(status="NEEDS_REPAIR", hold_reason="result_error_history_bound")
                S.atomic(path, row)
                return {"state":row["status"],"result_sha256":row.get("result_sha256")}
            if (row.get("delivery_kind") != "RESEARCH_RESULT" or
                    S.digest(C.canonical_bytes(row["result"])) != row["result_sha256"]):
                raise ValueError("result_outbox_identity")
            capacity = _capacity(root)
            if capacity is None:
                return {"state":"RESULT_CAPACITY_NOT_CONFIGURED"}
            with ExitStack() as budget_lock:
                if capacity is not False:
                    budget_lock.enter_context(S.lock(root/"state/.core-result-queue.lock"))
                    if len(S.canonical(row))+1 > S.MAX_STATE:
                        raise ValueError("result_outbox_row_bound")
                if signer is None:
                    from cryptography.hazmat.primitives import serialization
                    signer = serialization.load_pem_private_key((root/"handoff/keys/producer_ed25519.pem").read_bytes(), password=None)
                env = {"schema_version": 1, "kind": "RESEARCH_RESULT", "producer_id": row["producer_id"],
                       "result": row["result"], "result_sha256": row["result_sha256"],
                       "sent_at": C.rfc3339_z(datetime.now(timezone.utc)), "nonce": os.urandom(16).hex()}
                env["signature"] = signer.sign(C.canonical_bytes(env)).hex()
                raw = C.canonical_bytes(env)
                if len(raw)>MAX_BYTES:
                    raise ValueError("result_transport_bound")
                # Save the exact authenticated request before network. Refreshing
                # transport freshness never changes candidate/result identity.
                ref = root/"outbox/result_transports"/(S.digest(raw)+".json")
                directory = ref.parent
                if capacity is False and directory.exists() and sum(1 for _ in directory.glob("*.json"))>=8192 and not ref.exists():
                    raise ValueError("result_transport_budget")
                _budget(root,capacity,add_transports=0 if ref.exists() else 1,
                        add_bytes=(0 if ref.exists() else len(raw))+MAX_BYTES+S.MAX_STATE)
                S.exclusive(ref, raw)
                attempt = row.get("attempts",0)+1
                try:
                    req=urllib.request.Request(HUB+"/api/research/result",data=raw,method="POST",headers={"Content-Type":"application/json"})
                    with (opener or default_opener)().open(req,timeout=20) as response:
                        reply=response.read(MAX_BYTES+1)
                        if response.status!=200 or len(reply)>MAX_BYTES:
                            raise ValueError("receipt_size")
                    try:
                        doc=json.loads(reply, object_pairs_hook=P._unique_pairs)
                    except (ValueError, UnicodeError):
                        raise ValueError("receipt_schema") from None
                    validate_receipt(doc,row,allowed_receipt_producers=allowed)
                    receipt_ref=root/"outbox/result_receipts"/(S.digest(reply)+".json")
                    S.exclusive(receipt_ref,reply)
                    row.update(status="VERIFIED",receipt=doc,received_at=S.now(),attempts=attempt,
                               receipt_ref=str(receipt_ref.relative_to(root)),receipt_sha256=S.digest(reply))
                except Exception as exc:
                    from pack_new import _record_upload_error
                    _record_upload_error(row, exc, attempt, False)
                if capacity is not False and len(S.canonical(row))+1 > S.MAX_STATE:
                    raise ValueError("result_outbox_row_bound")
                S.atomic(path,row)
                return {"state":row["status"],"delivery_kind":"RESEARCH_RESULT","result_sha256":row["result_sha256"]}
    return {"state":"NO_DUE_RESULT_OUTBOX"}
