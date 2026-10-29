"""Bounded candidate receipts; original results stay on D, no strategy execution."""
from datetime import datetime, timezone, timedelta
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
            if len(queued) >= MAX_QUEUED:
                raise ValueError("result_outbox_budget")
            producer = S.load(root/"handoff/HANDOFF.json")["producer_id"]
            row = {"schema_version": 1, "delivery_kind": "RESEARCH_RESULT", "producer_id": producer,
                   "result_sha256": identity, "result": doc, "item": item, "param_id": param,
                   "status": "QUEUED", "attempts": 0, "created_at": S.now(), "next_attempt_epoch": 0}
            S.atomic(path, row)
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
            if directory.exists() and sum(1 for _ in directory.glob("*.json"))>=8192 and not ref.exists():
                raise ValueError("result_transport_budget")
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
            S.atomic(path,row)
            return {"state":row["status"],"delivery_kind":"RESEARCH_RESULT","result_sha256":row["result_sha256"]}
    return {"state":"NO_DUE_RESULT_OUTBOX"}
