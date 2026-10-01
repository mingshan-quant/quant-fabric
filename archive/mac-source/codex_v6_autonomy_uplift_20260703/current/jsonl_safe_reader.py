#!/usr/bin/env python3
"""Bounded JSONL reads with sidecar quarantine awareness.

Active ledgers stay append-only. Historical malformed rows are identified by
their stripped-line SHA256 in a co-located ``*_quarantine_index.json`` file.
Known rows are skipped (or explicitly recovered); unknown corruption remains
visible to the caller.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def quarantine_index_path(path: str | Path) -> Path:
    ledger = Path(path)
    stem = ledger.name[:-6] if ledger.name.endswith(".jsonl") else ledger.stem
    return ledger.with_name(f"{stem}_quarantine_index.json")


def load_quarantine_index(path: str | Path) -> dict[str, dict[str, Any]]:
    index_path = quarantine_index_path(path)
    try:
        document = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}

    quarantined: dict[str, dict[str, Any]] = {}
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


def read_jsonl_tail(
    path: str | Path,
    *,
    limit: int | None = 5000,
    max_bytes: int = 16 * 1024 * 1024,
    include_recovered: bool = False,
) -> dict[str, list[Any]]:
    """Return records, unknown parse errors, and known quarantined rows."""
    ledger = Path(path)
    result: dict[str, list[Any]] = {
        "records": [],
        "errors": [],
        "quarantined": [],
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
            record = json.loads(stripped)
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
        if isinstance(record, dict):
            result["records"].append(record)
    return result


def iter_jsonl_tail(
    path: str | Path,
    *,
    limit: int | None = None,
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
