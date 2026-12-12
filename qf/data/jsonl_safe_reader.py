#!/usr/bin/env python3
"""Bounded JSONL reads with sidecar quarantine awareness.

Active ledgers stay append-only. Historical malformed rows are identified by
their stripped-line SHA256 in a co-located ``*_quarantine_index.json`` file.
Known rows are skipped (or explicitly recovered); unknown corruption remains
visible to the caller.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


def quarantine_index_path(path: Union[str, Path]) -> Path:
    ledger = Path(path)
    stem = ledger.name[:-6] if ledger.name.endswith(".jsonl") else ledger.stem
    return ledger.with_name(f"{stem}_quarantine_index.json")


def load_quarantine_index(path: Union[str, Path]) -> Dict[str, Dict[str, Any]]:
    index_path = quarantine_index_path(path)
    try:
        document = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}

    quarantined = {}  # type: Dict[str, Dict[str, Any]]
    for item in document.get("quarantined_lines", []):
        if not isinstance(item, dict):
            continue
        digest = str(
            item.get("line_sha256")
            or item.get("line_sha256_from_self_audit")
            or ""
        ).strip()
        if digest:
            quarantined[digest] = item
    return quarantined


def _decode_json_objects(raw: bytes) -> Any:
    """Decode one or more adjacent JSON values from one physical line.

    A historical append race produced a line containing two complete JSON
    objects without the separator newline. Recovering each complete object
    keeps the append-only bytes intact; callers still receive a structural
    warning so the physical corruption remains observable.
    """
    text = raw.decode("utf-8", "replace")
    decoder = json.JSONDecoder()
    offset = 0
    values = []
    while offset < len(text):
        while offset < len(text) and text[offset].isspace():
            offset += 1
        # A historical writer emitted a literal ``\\n`` between complete
        # objects. Treat it only as a separator after a decoded value; do not
        # normalize or rewrite the append-only source ledger.
        if text.startswith("\\n", offset):
            offset += 2
            continue
        if offset >= len(text):
            break
        value, end = decoder.raw_decode(text, offset)
        values.append(value)
        offset = end
    return values


def read_jsonl_tail(
    path: Union[str, Path],
    *,
    limit: Optional[int] = 5000,
    max_bytes: int = 16 * 1024 * 1024,
    include_recovered: bool = False,
) -> Dict[str, List[Any]]:
    """Return records, unknown parse errors, and known quarantined rows."""
    ledger = Path(path)
    result = {  # type: Dict[str, List[Any]]

        "records": [],
        "errors": [],
        "quarantined": [],
        "structural_warnings": [],
    }
    try:
        size = ledger.stat().st_size
        start = max(0, size - max(1, int(max_bytes)))
        with ledger.open("rb") as handle:
            handle.seek(start)
            if start:
                handle.readline()
            payload = handle.read()
    except OSError as exc:
        result["errors"].append(
            {"path": str(ledger), "file_error": str(exc)[:500]}
        )
        return result

    lines = payload.splitlines()
    if limit:
        lines = lines[-max(0, int(limit)) :]
    quarantine = load_quarantine_index(ledger)

    for tail_line, raw in enumerate(lines, 1):
        stripped = raw.strip()
        if not stripped:
            continue
        digest = hashlib.sha256(stripped).hexdigest()
        item = quarantine.get(digest)
        if item:
            result["quarantined"].append(
                {
                    "path": str(ledger),
                    "tail_line": tail_line,
                    "line_number": item.get("line_number"),
                    "line_sha256": digest,
                    "classification": item.get(
                        "recovered_object_classification"
                    ),
                }
            )
            recovered = item.get("recovered_valid_object")
            if include_recovered and isinstance(recovered, dict):
                result["records"].append(recovered)
            continue
        try:
            records = _decode_json_objects(stripped)
        except Exception as exc:
            result["errors"].append(
                {
                    "path": str(ledger),
                    "tail_line": tail_line,
                    "error": str(exc)[:300],
                    "line_sha256": digest,
                }
            )
            continue
        if len(records) > 1:
            result["structural_warnings"].append(
                {
                    "path": str(ledger),
                    "tail_line": tail_line,
                    "line_sha256": digest,
                    "warning": "adjacent_json_objects_without_newline",
                    "object_count": len(records),
                }
            )
        for record in records:
            if isinstance(record, dict):
                result["records"].append(record)
    return result


def iter_jsonl_tail(
    path: Union[str, Path],
    *,
    limit: Optional[int] = None,
    max_bytes: int = 32 * 1024 * 1024,
    include_recovered: bool = False,
):
    result = read_jsonl_tail(
        path,
        limit=limit,
        max_bytes=max_bytes,
        include_recovered=include_recovered,
    )
    yield from result["records"]


def iter_jsonl_stream(
    path: Union[str, Path],
    *,
    include_recovered: bool = False,
    errors: Optional[List[Dict[str, Any]]] = None,
    quarantined: Optional[List[Dict[str, Any]]] = None,
    structural_warnings: Optional[List[Dict[str, Any]]] = None,
):
    """Stream a whole ledger without loading it into memory.

    This is reserved for low-frequency historical consumers such as the daily
    report. Hot-path readers should continue to use ``read_jsonl_tail``.
    """
    ledger = Path(path)
    error_sink = errors if errors is not None else []
    quarantine_sink = quarantined if quarantined is not None else []
    warning_sink = structural_warnings if structural_warnings is not None else []
    quarantine = load_quarantine_index(ledger)
    try:
        handle = ledger.open("rb")
    except OSError as exc:
        error_sink.append({"path": str(ledger), "file_error": str(exc)[:500]})
        return
    with handle:
        for line_number, raw in enumerate(handle, 1):
            stripped = raw.strip()
            if not stripped:
                continue
            digest = hashlib.sha256(stripped).hexdigest()
            item = quarantine.get(digest)
            if item:
                quarantine_sink.append({
                    "path": str(ledger),
                    "line_number": line_number,
                    "line_sha256": digest,
                    "classification": item.get(
                        "recovered_object_classification"
                    ),
                })
                recovered = item.get("recovered_valid_object")
                if include_recovered and isinstance(recovered, dict):
                    yield recovered
                continue
            try:
                records = _decode_json_objects(stripped)
            except Exception as exc:
                error_sink.append({
                    "path": str(ledger),
                    "line_number": line_number,
                    "error": str(exc)[:300],
                    "line_sha256": digest,
                })
                continue
            if len(records) > 1:
                warning_sink.append({
                    "path": str(ledger),
                    "line_number": line_number,
                    "line_sha256": digest,
                    "warning": "adjacent_json_objects_without_newline",
                    "object_count": len(records),
                })
            for record in records:
                if isinstance(record, dict):
                    yield record


def upsert_quarantine_entries(
    path: Union[str, Path],
    errors: List[Dict[str, Any]],
    *,
    source: str,
    classification: str = "malformed_jsonl",
) -> Dict[str, Any]:
    """Merge newly discovered malformed JSONL rows into sidecar quarantine.

    The active ledger remains append-only. The sidecar lets readers skip known
    historical bad lines without deleting or rewriting ledger evidence.
    """
    ledger = Path(path)
    index_path = quarantine_index_path(ledger)
    try:
        document = json.loads(index_path.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            document = {}
    except Exception:
        document = {}
    existing = document.get("quarantined_lines") or []
    if not isinstance(existing, list):
        existing = []
    by_digest = {}  # type: Dict[str, Dict[str, Any]]
    for item in existing:
        if not isinstance(item, dict):
            continue
        digest = str(item.get("line_sha256") or "").strip()
        if digest:
            by_digest[digest] = item
    added = []
    updated_at = datetime.now(timezone.utc).isoformat()
    for err in errors:
        if not isinstance(err, dict):
            continue
        digest = str(err.get("line_sha256") or "").strip()
        if not digest or digest in by_digest:
            continue
        item = {
            "line_sha256": digest,
            "line_number": err.get("line_number"),
            "tail_line": err.get("tail_line"),
            "error": str(err.get("error") or err.get("file_error") or "")[:500],
            "recovered_object_classification": classification,
            "quarantined_by": source,
            "quarantined_at": updated_at,
            "ledger_path": str(ledger),
        }
        by_digest[digest] = item
        added.append(item)
    document.update({
        "event": "jsonl_quarantine_index",
        "ledger_path": str(ledger),
        "updated_at": updated_at,
        "updated_by": source,
        "quarantined_lines": list(by_digest.values()),
    })
    index_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = index_path.with_name(index_path.name + ".tmp")
    tmp.write_text(json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(index_path)
    return {
        "index_path": str(index_path),
        "added_count": len(added),
        "total_count": len(document.get("quarantined_lines") or []),
        "added": added,
    }
