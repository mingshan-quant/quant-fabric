#!/usr/bin/env python3
"""Minimal transactional command and projection kernel for Quant Fabric V8.

SQLite is the acceptance journal for new V8 commands. Existing JSONL ledgers
remain append-only projections so current readers keep working during the
bounded cutover. A projected row is replay-safe through its command identity.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence


DEFAULT_ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
DB_NAME = "v8_canonical_core.sqlite3"
CORE_LEDGER_NAMES = {
    "tasks.jsonl",
    "results.jsonl",
    "evidence_index.jsonl",
    "safe_task_ingestion_manifest.jsonl",
    "root_package_events.jsonl",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _db_path(root: Path) -> Path:
    return root / "14_ledgers" / DB_NAME


def _project_lock_path(root: Path) -> Path:
    return root / "14_ledgers" / "v8_canonical_core.project.lock"


def _connect(root: Path) -> sqlite3.Connection:
    path = _db_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def initialize(root: Path = DEFAULT_ROOT) -> dict:
    root = Path(root).resolve()
    conn = _connect(root)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS kernel_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS commands (
                command_id TEXT PRIMARY KEY,
                command_type TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('accepted', 'projected')),
                created_at TEXT NOT NULL,
                projected_at TEXT
            );
            CREATE TABLE IF NOT EXISTS commits (
                commit_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                command_id TEXT NOT NULL UNIQUE REFERENCES commands(command_id),
                commit_sha256 TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS outbox (
                outbox_id TEXT PRIMARY KEY,
                commit_seq INTEGER NOT NULL REFERENCES commits(commit_seq),
                ordinal INTEGER NOT NULL,
                ledger_path TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                projected_at TEXT,
                projection_error TEXT,
                UNIQUE(commit_seq, ordinal)
            );
            CREATE INDEX IF NOT EXISTS outbox_pending_idx
                ON outbox(projected_at, commit_seq, ordinal);
            """
        )
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT value FROM kernel_meta WHERE key='writer_epoch'"
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO kernel_meta(key, value) VALUES('writer_epoch', ?)",
                (uuid.uuid4().hex,),
            )
        conn.execute(
            "INSERT OR IGNORE INTO kernel_meta(key, value) VALUES('schema_version', 'v8.0.1')"
        )
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    os.chmod(_db_path(root), 0o600)
    return status(root)


def _normalize_projection(root: Path, projection: Sequence[object]) -> tuple[Path, dict]:
    if len(projection) != 2:
        raise ValueError("projection_requires_path_and_record")
    path = Path(projection[0]).resolve()
    record = projection[1]
    ledger_root = (root / "14_ledgers").resolve()
    if path.parent != ledger_root or path.name not in CORE_LEDGER_NAMES:
        raise ValueError(f"projection_path_not_allowed:{path}")
    if not isinstance(record, dict):
        raise ValueError("projection_record_not_object")
    canonical_json(record)
    return path, dict(record)


def _command_document(
    command_type: str,
    projections: Sequence[tuple[Path, dict]],
    metadata: dict | None,
) -> dict:
    return {
        "command_type": str(command_type),
        "metadata": metadata or {},
        "projections": [
            {
                "ledger_path": str(path),
                "payload_sha256": sha256_text(canonical_json(record)),
                "record": record,
            }
            for path, record in projections
        ],
    }


def submit_command(
    command_id: str,
    command_type: str,
    projections: Iterable[Sequence[object]],
    *,
    root: Path = DEFAULT_ROOT,
    metadata: dict | None = None,
    precommit_check=None,
) -> dict:
    root = Path(root).resolve()
    initialize(root)
    normalized = [_normalize_projection(root, item) for item in projections]
    if not normalized:
        raise ValueError("command_requires_projection")
    command_id = str(command_id or "").strip()
    command_type = str(command_type or "").strip()
    if not command_id or not command_type:
        raise ValueError("command_identity_missing")
    document = _command_document(command_type, normalized, metadata)
    payload_json = canonical_json(document)
    payload_sha256 = sha256_text(payload_json)
    created_at = now_iso()

    conn = _connect(root)
    idempotent = False
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT payload_sha256 FROM commands WHERE command_id=?", (command_id,)
        ).fetchone()
        if existing is not None:
            if existing["payload_sha256"] != payload_sha256:
                raise ValueError(f"command_identity_conflict:{command_id}")
            idempotent = True
            commit = conn.execute(
                "SELECT commit_seq, commit_sha256 FROM commits WHERE command_id=?",
                (command_id,),
            ).fetchone()
            conn.execute("COMMIT")
        else:
            # A trusted caller may bind its decision to this write transaction.
            if precommit_check is not None:
                precommit_check(conn)
            writer_epoch = conn.execute(
                "SELECT value FROM kernel_meta WHERE key='writer_epoch'"
            ).fetchone()["value"]
            commit_sha256 = sha256_text(
                canonical_json(
                    {
                        "command_id": command_id,
                        "payload_sha256": payload_sha256,
                        "writer_epoch": writer_epoch,
                    }
                )
            )
            conn.execute(
                """INSERT INTO commands(
                       command_id, command_type, payload_sha256, payload_json,
                       status, created_at
                   ) VALUES(?, ?, ?, ?, 'accepted', ?)""",
                (command_id, command_type, payload_sha256, payload_json, created_at),
            )
            cursor = conn.execute(
                "INSERT INTO commits(command_id, commit_sha256, created_at) VALUES(?, ?, ?)",
                (command_id, commit_sha256, created_at),
            )
            commit_seq = int(cursor.lastrowid)
            for ordinal, (path, record) in enumerate(normalized):
                record_sha256 = sha256_text(canonical_json(record))
                projected = dict(record)
                projected.update(
                    {
                        "_v8_command_id": command_id,
                        "_v8_commit_seq": commit_seq,
                        "_v8_commit_sha256": commit_sha256,
                        "_v8_projection_ordinal": ordinal,
                        "_v8_payload_sha256": record_sha256,
                        "_v8_writer_epoch": writer_epoch,
                    }
                )
                conn.execute(
                    """INSERT INTO outbox(
                           outbox_id, commit_seq, ordinal, ledger_path,
                           payload_sha256, payload_json
                       ) VALUES(?, ?, ?, ?, ?, ?)""",
                    (
                        f"{commit_seq}:{ordinal}",
                        commit_seq,
                        ordinal,
                        str(path),
                        record_sha256,
                        canonical_json(projected),
                    ),
                )
            conn.execute("COMMIT")
            commit = {"commit_seq": commit_seq, "commit_sha256": commit_sha256}
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    projection = project_pending(root=root, command_id=command_id)
    return {
        "command_id": command_id,
        "command_type": command_type,
        "commit_seq": int(commit["commit_seq"]),
        "commit_sha256": str(commit["commit_sha256"]),
        "idempotent": idempotent,
        "projection": projection,
    }


def submit_single_projection(
    path: Path,
    record: dict,
    *,
    root: Path = DEFAULT_ROOT,
    command_type: str = "ledger_append",
    command_id: str | None = None,
) -> dict:
    root = Path(root).resolve()
    base_sha = sha256_text(canonical_json(record))
    identity = command_id or f"implicit:{Path(path).name}:{base_sha}"
    return submit_command(
        identity,
        command_type,
        [(Path(path), record)],
        root=root,
    )


def _tail_contains_projection(
    path: Path,
    command_id: str,
    ordinal: int,
    payload_sha256: str,
    max_bytes: int = 8 * 1024 * 1024,
) -> bool:
    if not path.exists():
        return False
    with path.open("rb") as handle:
        size = handle.seek(0, os.SEEK_END)
        handle.seek(max(0, size - max_bytes))
        data = handle.read().decode("utf-8", errors="replace")
    for line in reversed(data.splitlines()):
        if command_id not in line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (
            row.get("_v8_command_id") == command_id
            and row.get("_v8_projection_ordinal") == ordinal
            and row.get("_v8_payload_sha256") == payload_sha256
        ):
            return True
    return False


def _append_projection(path: Path, payload_json: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(payload_json + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


def project_pending(
    *, root: Path = DEFAULT_ROOT, command_id: str | None = None
) -> dict:
    root = Path(root).resolve()
    initialize(root) if not _db_path(root).exists() else None
    project_lock = _project_lock_path(root)
    project_lock.parent.mkdir(parents=True, exist_ok=True)
    projected = 0
    recovered = 0
    errors: list[dict] = []
    with project_lock.open("a+", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        conn = _connect(root)
        try:
            query = (
                """SELECT o.*, c.command_id
                   FROM outbox o
                   JOIN commits c ON c.commit_seq=o.commit_seq
                   WHERE o.projected_at IS NULL"""
            )
            params: tuple[object, ...] = ()
            if command_id:
                query += " AND c.command_id=?"
                params = (command_id,)
            query += " ORDER BY o.commit_seq, o.ordinal"
            rows = conn.execute(query, params).fetchall()
            for row in rows:
                path = Path(row["ledger_path"])
                try:
                    already_present = _tail_contains_projection(
                        path,
                        row["command_id"],
                        int(row["ordinal"]),
                        row["payload_sha256"],
                    )
                    if not already_present:
                        _append_projection(path, row["payload_json"])
                        projected += 1
                    else:
                        recovered += 1
                    projected_at = now_iso()
                    conn.execute("BEGIN IMMEDIATE")
                    conn.execute(
                        """UPDATE outbox
                           SET projected_at=?, projection_error=NULL
                           WHERE outbox_id=?""",
                        (projected_at, row["outbox_id"]),
                    )
                    remaining = conn.execute(
                        "SELECT COUNT(*) AS count FROM outbox WHERE commit_seq=? AND projected_at IS NULL",
                        (row["commit_seq"],),
                    ).fetchone()["count"]
                    if remaining == 0:
                        conn.execute(
                            """UPDATE commands
                               SET status='projected', projected_at=?
                               WHERE command_id=?""",
                            (projected_at, row["command_id"]),
                        )
                    conn.execute("COMMIT")
                except Exception as exc:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    message = f"{type(exc).__name__}:{str(exc)[:240]}"
                    conn.execute("BEGIN IMMEDIATE")
                    conn.execute(
                        "UPDATE outbox SET projection_error=? WHERE outbox_id=?",
                        (message, row["outbox_id"]),
                    )
                    conn.execute("COMMIT")
                    errors.append({"outbox_id": row["outbox_id"], "error": message})
        finally:
            conn.close()
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
    if errors:
        raise RuntimeError("v8_projection_failed:" + canonical_json(errors))
    return {"projected": projected, "recovered": recovered, "errors": errors}


def status(root: Path = DEFAULT_ROOT) -> dict:
    root = Path(root).resolve()
    path = _db_path(root)
    if not path.exists():
        return {"initialized": False, "db_path": str(path)}
    conn = _connect(root)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        meta = {
            row["key"]: row["value"]
            for row in conn.execute("SELECT key, value FROM kernel_meta")
        }
        counts = {
            "commands": conn.execute("SELECT COUNT(*) FROM commands").fetchone()[0],
            "commits": conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0],
            "outbox": conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0],
            "pending_outbox": conn.execute(
                "SELECT COUNT(*) FROM outbox WHERE projected_at IS NULL"
            ).fetchone()[0],
        }
    finally:
        conn.close()
    return {
        "initialized": True,
        "db_path": str(path),
        "db_size_bytes": path.stat().st_size,
        "integrity": integrity,
        "meta": meta,
        "counts": counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("init", "recover", "status"))
    parser.add_argument("--root", default=str(DEFAULT_ROOT))
    args = parser.parse_args()
    root = Path(args.root)
    if args.action == "init":
        result = initialize(root)
    elif args.action == "recover":
        initialize(root)
        result = {"projection": project_pending(root=root), "status": status(root)}
    else:
        result = status(root)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
