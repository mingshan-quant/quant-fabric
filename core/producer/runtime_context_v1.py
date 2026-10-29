"""Explicit local research mode and bounded, unsigned result references.

This is part of the existing factory, not another dispatcher or signer.
"""
import os
import re
from pathlib import Path
import supply_core as S

MAX_LOCAL_RESULTS=4096
MAX_LOCAL_BYTES=128*1024**2


def local_outbox_usage(root):
    paths=list((Path(root)/'local_outbox').glob('*.json'))
    if any(p.is_symlink() or not p.is_file() for p in paths):
        raise ValueError('local_outbox_file_boundary')
    count,size=len(paths),sum(p.stat().st_size for p in paths)
    return {'results':count,'bytes':size,'max_results':MAX_LOCAL_RESULTS,'max_bytes':MAX_LOCAL_BYTES,
            'at_capacity':count>=MAX_LOCAL_RESULTS or size>=MAX_LOCAL_BYTES}


def local_only():
    value = os.environ.get("QF_LOCAL_RESEARCH_ONLY", "0")
    if value not in ("0", "1"):
        raise ValueError("local_research_mode_invalid")
    return value == "1"


def public_input_pin(root):
    """A public input/source binding; this hash is never a host identity."""
    expected = os.environ.get("QF_PUBLIC_METADATA_SHA256")
    if expected is None:
        return None
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("public_metadata_pin_shape")
    frozen = S.load(Path(root)/"freeze/public_egress.json", {})
    data = os.environ.get("QF_THIN_DATA_DIR")
    if not data or not Path(data).is_absolute() or frozen.get("metadata_sha256") != expected:
        raise ValueError("public_metadata_frozen_binding")
    path = Path(data)/"public_metadata/exchangeInfo.json"
    if (path.is_symlink() or not path.is_file() or path.stat().st_size > 8_000_000
            or S.file_hash(path) != expected):
        raise ValueError("public_metadata_original_changed")
    return expected


def local_result(root, job):
    """Retain the original result and a byte-identical, unsigned outbox reference."""
    root = Path(root)
    path = root / "items" / job["item"] / "result.json"
    result = S.load(path)
    if (result.get("research_status") != "COMPLETE"
            or result.get("candidate_hash") != job["candidate_hash"]
            or result.get("attempt_id") != job.get("attempt_id")):
        raise ValueError("local_result_identity")
    directory = root / "local_outbox"
    target = directory / (job["candidate_hash"] + ".json")
    value = {"schema_version": 1, "kind": "LOCAL_UNSIGNED_RESEARCH_RESULT",
             "producer_id": "research-01", "display_name": "研究工蜂一号",
             "candidate_hash": job["candidate_hash"], "item": job["item"],
             "attempt_id": job.get("attempt_id"), "result_path": "items/" + job["item"] + "/result.json",
             "result_sha256": S.file_hash(path), "input_binding": result["input_binding"],
             "historical_dedup": job.get("historical_dedup", os.environ.get("QF_HISTORY_DEDUP", "UNKNOWN")),
             "first_discovery_countable": False, "signed": False, "uploaded": False}
    raw=S.canonical(value)+b'\n';usage=local_outbox_usage(root)
    if not target.exists() and (usage['results']+1>MAX_LOCAL_RESULTS or usage['bytes']+len(raw)>MAX_LOCAL_BYTES):
        raise BlockingIOError('local_outbox_capacity')
    S.exclusive(target,raw)
    return S.update_job(root, job["candidate_hash"], status="LOCAL_RESULT_READY",
                        local_result_ref="local_outbox/" + target.name,
                        result_sha256=value["result_sha256"], delivery_kind="LOCAL_UNSIGNED_RESEARCH_RESULT")
