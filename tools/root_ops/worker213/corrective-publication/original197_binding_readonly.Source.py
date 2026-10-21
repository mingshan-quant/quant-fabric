"""Exact original pure197 receipt binding and SQLite read-only snapshot only."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib,json,re,sqlite3,stat
ROOT=Path('/opt/quant-fabric')
DATABASE=ROOT/'14_ledgers/v8_canonical_core.sqlite3'
TASK197='worker-self-update-local-01-001-197'
TASK198='worker-self-update-local-01-001-198'
RESULT197='result:84be60c8202fd6514b85647d3bc3e41009e6b0ff73fcd705103dc5acb03e14b2'
def need(ok,reason):
    if not ok:raise ValueError('corrective213_original197:'+reason)
def encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def normalize_worker_version(value: str) -> str:
    text = str(value or "").strip()
    return text[1:] if text[:1].lower() == "v" else text


def result_details_hash(details: dict) -> str:
    try:
        raw = json.dumps(details or {}, ensure_ascii=False, sort_keys=True).encode("utf-8")
    except TypeError:
        raw = json.dumps(str(details), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def self_update_task_target(task: dict) -> tuple[str, str]:
    params = task.get("params", {}) or {}
    version = normalize_worker_version(
        params.get("target_worker_version")
        or params.get("target_version")
        or task.get("target_worker_version")
        or task.get("activation_target_version")
        or ""
    )
    package_hash = str(
        params.get("package_hash")
        or params.get("package_sha256")
        or task.get("package_hash")
        or task.get("activation_target_package_hash")
        or ""
    ).strip()
    return version, package_hash


def self_update_activation_binding(task: dict, *, require_result: bool = True) -> dict:
    """Join the original accepted staging receipt, claim and exact target tuple."""
    result = task_latest_result(str(task.get("task_id") or ""), task) if require_result else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    attestation = result.get("producer_attestation")
    lineage = attestation.get("lineage", {}) if isinstance(attestation, dict) else {}
    attested_identity = attestation.get("runtime_identity", {}) if isinstance(attestation, dict) else {}
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    version, package_hash = self_update_task_target(task)
    source_hash = task.get("activation_target_source_hash")
    manifest_hash = task.get("activation_target_manifest_identity_hash") or params.get("manifest_identity_hash")
    nonce = task.get("activation_nonce")
    hashes = (package_hash, source_hash, manifest_hash, task.get("result_details_hash"))
    if not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in hashes):
        return {}
    if not (isinstance(nonce, str) and len(nonce) >= 16
            and isinstance(task.get("claim_id"), str) and task["claim_id"]
            and isinstance(task.get("worker_generation"), str) and task["worker_generation"]
            and re.fullmatch(r"[0-9a-f]{32}", task["worker_generation"])
            and task.get("lease_fencing_required") is True
            and task.get("result_fence_status") == "lease_fence_match"
            and task.get("producer_attestation_status") == "VERIFIED"
            and isinstance(task.get("result_id"), str) and task["result_id"]
            and version == normalize_worker_version(task.get("activation_target_version"))
            and package_hash == task.get("activation_target_package_hash") == params.get("package_hash")
            and ("activation_target_manifest_identity_hash" not in task
                 or task["activation_target_manifest_identity_hash"] == params.get("manifest_identity_hash"))
            and source_hash == params.get("source_hash")):
        return {}
    if require_result and not (
            result.get("node_id") == task.get("target_node")
            and result.get("task_id") == task.get("task_id")
            and result.get("status") == "success"
            and result.get("result_id") == task.get("result_id")
            and result.get("details_hash") == task.get("result_details_hash")
            and result.get("producer_attestation_status") == "VERIFIED"
            and isinstance(lineage, dict)
            and lineage.get("task_id") == task.get("task_id")
            and lineage.get("claim_id") == task.get("claim_id")
            and lineage.get("result_id") == result.get("result_id")
            and isinstance(attested_identity, dict)
            and attested_identity.get("runtime_instance_id") == task["worker_generation"]
            and attested_identity.get("worker_generation") == task["worker_generation"]
            and result_details_hash(details) == task["result_details_hash"]
            and details.get("activation_pending") is True
            and details.get("activation_nonce") == nonce
            and normalize_worker_version(details.get("target_version")) == version
            and normalize_worker_version(task.get("activation_target_version")) == version
            and details.get("actual_package_hash") == package_hash == params.get("package_hash")
            and details.get("actual_source_hash") == source_hash == params.get("source_hash")):
        return {}
    return {"task_id": task["task_id"], "node_id": task["target_node"],
            "claim_id": task["claim_id"], "previous_worker_generation": task["worker_generation"],
            "source_result_id": task["result_id"], "source_result_details_hash": task["result_details_hash"],
            "target_worker_version": version, "target_package_hash": package_hash,
            "target_source_hash": source_hash, "target_manifest_identity_hash": manifest_hash,
            "activation_nonce_sha256": hashlib.sha256(nonce.encode("utf-8")).hexdigest()}


def snapshot(connection):
    """Read the fixed original objects from one canonical acceptance snapshot."""
    def one(ledger, key, value):
        need((ledger,key,value) in {
            ('tasks.jsonl','task_id',TASK197),('tasks.jsonl','task_id',TASK198),
            ('results.jsonl','result_id',RESULT197)},'FIXED_CANONICAL_OBJECT')
        row=connection.execute('SELECT o.payload_json,o.payload_sha256,o.ordinal,c.status,c.command_id,'
            'c.payload_json AS command_json,c.payload_sha256 AS command_hash,k.commit_seq,k.commit_sha256 FROM outbox o '
            'JOIN commits k USING(commit_seq) JOIN commands c USING(command_id) '
            'WHERE o.ledger_path=? AND json_extract(o.payload_json,?)=? '
            'ORDER BY o.commit_seq DESC,o.ordinal DESC LIMIT 1',
            (str(ROOT/'14_ledgers'/ledger),'$.'+key,value)).fetchone()
        if row is None:
            return {}
        need(row['status'] in {'accepted','projected'},'OBJECT_NOT_ACCEPTED')
        result=json.loads(row['payload_json'])
        document=json.loads(row['command_json'])
        need(row['command_json']==encoded(document)
             and hashlib.sha256(row['command_json'].encode()).hexdigest()==row['command_hash'],'OBJECT_COMMAND_HASH')
        projection=document['projections'][row['ordinal']]
        original=projection['record']
        need(projection['ledger_path']==str(ROOT/'14_ledgers'/ledger)
             and hashlib.sha256(encoded(original).encode()).hexdigest()==row['payload_sha256']==projection['payload_sha256'],
             'OBJECT_HASH')
        expected=dict(original,_v8_command_id=row['command_id'],_v8_commit_seq=row['commit_seq'],
            _v8_commit_sha256=row['commit_sha256'],_v8_projection_ordinal=row['ordinal'],
            _v8_payload_sha256=row['payload_sha256'],_v8_writer_epoch=result.get('_v8_writer_epoch'))
        need(encoded(expected)==row['payload_json'],'OBJECT_PROJECTED_BINDING')
        need(type(result.get('_v8_writer_epoch'))is str and re.fullmatch(r'[0-9a-f]{32}',result['_v8_writer_epoch'])
             and hashlib.sha256(encoded({'command_id':row['command_id'],'payload_sha256':row['command_hash'],
                                        'writer_epoch':result['_v8_writer_epoch']}).encode()).hexdigest()==row['commit_sha256'],
             'OBJECT_COMMIT_HASH')
        return result
    result={name:one(*spec)for name,spec in {
        'task':('tasks.jsonl','task_id',TASK197),'duplicate':('tasks.jsonl','task_id',TASK198),
        'result':('results.jsonl','result_id',RESULT197)}.items()}
    has_result=connection.execute('SELECT 1 FROM outbox o JOIN commits k USING(commit_seq) '
        'JOIN commands c USING(command_id) WHERE o.ledger_path=? AND '
        "json_extract(o.payload_json,'$.task_id')=? AND c.status IN ('accepted','projected') LIMIT 1",
        (str(ROOT/'14_ledgers/results.jsonl'),TASK198)).fetchone()
    result['duplicate_has_result']=has_result is not None
    return result


def connect_readonly():
    need(DATABASE.resolve(strict=True) == DATABASE and stat.S_ISREG(DATABASE.lstat().st_mode),'CANONICAL_DB_ALIAS')
    connection=sqlite3.connect(DATABASE.as_uri()+'?mode=ro',uri=True,timeout=3)
    connection.row_factory=sqlite3.Row
    connection.execute('PRAGMA query_only=ON')
    connection.execute('BEGIN')
    return connection
