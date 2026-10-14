"""One base-FTS alignment transaction, no canonical message writes."""
import hashlib
import json
from pathlib import Path
import sqlite3
import time

NAMES = ("messages_fts", "messages_fts_delete", "messages_fts_insert",
         "messages_fts_src", "messages_fts_update")
CURRENT_LAYOUT = "ff315725168690731b202edc3d8159759b2d50de187346d05df3a8e3a2e2fc4b"
KEY = "fts_tool_full_content_high_water"
FORBIDDEN_MARKERS = ("fts_rebuild_high_water", "fts_rebuild_progress", "fts_stale", "fts_rebuild_deferral")

def objects(db):
    marks = ",".join("?" for _ in NAMES)
    return [list(row) for row in db.execute(
        "SELECT type,name,sql FROM sqlite_schema WHERE name IN (" + marks + ") ORDER BY name", NAMES)]

def layout_hash(rows):
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()

def ddl_statements(sql):
    statement = ""
    for line in sql.splitlines():
        statement += line + "\n"
        if sqlite3.complete_statement(statement):
            yield statement
            statement = ""
    if statement.strip():
        raise ValueError("incomplete_official_FTS_DDL")

def canonical_objects(sql):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE messages(id INTEGER PRIMARY KEY,role TEXT,content TEXT,tool_name TEXT,tool_calls TEXT)")
        db.execute("CREATE TABLE state_meta(key TEXT PRIMARY KEY,value TEXT)")
        for statement in ddl_statements(sql):
            db.execute(statement)
        return objects(db)
    finally:
        db.close()

def require_current(db, expected_hash):
    if [r[0] for r in db.execute("SELECT version FROM schema_version LIMIT 2")] != [31]:
        raise ValueError("schema31_exact_required")
    if db.execute("SELECT value FROM state_meta WHERE key='fts_storage_version'").fetchall() != [("3",)]:
        raise ValueError("storage3_exact_required")
    if db.execute("SELECT value FROM state_meta WHERE key=?", (KEY,)).fetchall() != [("102939",)]:
        raise ValueError("retired_key102939_exact_required")
    if db.execute("SELECT key FROM state_meta WHERE key IN (?,?,?,?) LIMIT 1", FORBIDDEN_MARKERS).fetchone():
        raise ValueError("unexpected_rebuild_stale_or_deferral_marker")
    for table in ("session_turn_leases", "compression_locks"):
        if db.execute("SELECT 1 FROM " + table + " LIMIT 1").fetchone():
            raise ValueError("any_DB_lease_refused_no_TTL_reclaim:" + table)
    current = objects(db)
    if len(current) != 5 or layout_hash(current) != expected_hash:
        raise ValueError("exact_five_current_FTS_objects_required")
    return current

def align(db, official_sql, expected_hash=CURRENT_LAYOUT, guard=lambda: None, phase=lambda name: None):
    if db.in_transaction:
        raise ValueError("caller_transaction_refused")
    expected = canonical_objects(official_sql)
    started = time.monotonic()
    committed = False
    try:
        guard()
        db.execute("BEGIN IMMEDIATE")
        guard()
        phase("after_begin")
        require_current(db, expected_hash)
        phase("before_drop")
        for name in NAMES:
            if name.endswith(("_insert", "_delete", "_update")):
                db.execute("DROP TRIGGER " + name)
        db.execute("DROP TABLE messages_fts")
        phase("after_drop")
        for statement in ddl_statements(official_sql):
            guard()
            db.execute(statement)
        phase("after_canonical_DDL")
        db.execute("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")
        phase("after_rebuild")
        if objects(db) != expected:
            raise ValueError("canonical_five_objects_not_exact")
        db.execute("INSERT INTO messages_fts(messages_fts,rank) VALUES('integrity-check',1)")
        db.execute("DELETE FROM state_meta WHERE key=?", (KEY,))
        if db.execute("SELECT 1 FROM state_meta WHERE key=?", (KEY,)).fetchone():
            raise ValueError("retired_key_not_removed")
        if db.execute("SELECT version FROM schema_version LIMIT 2").fetchall() != [(31,)]:
            raise ValueError("schema_changed")
        if db.execute("SELECT value FROM state_meta WHERE key='fts_storage_version'").fetchall() != [("3",)]:
            raise ValueError("storage_marker_changed")
        phase("before_commit")
        guard()
        phase("commit_attempt")
        db.commit()
        committed = True
        phase("commit_returned")
        phase("after_commit")
        return {"state": "BASE_FTS_TRANSACTION_COMMITTED_NOT_ADOPTION",
                "canonical_objects_sha256": layout_hash(expected),
                "schema": 31, "storage": 3, "retired_key_removed": True,
                "canonical_messages_DML": False, "rank1_check_passed": True,
                "elapsed_seconds": time.monotonic() - started}
    except BaseException as exc:
        db.set_progress_handler(None, 0)
        if committed:
            raise RuntimeError("POST_COMMIT_ERROR_ALREADY_COMMITTED_NO_FAKE_ROLLBACK") from exc
        db.rollback()
        if db.in_transaction:
            raise RuntimeError("ROLLBACK_NOT_CONFIRMED_UNKNOWN") from exc
        phase("rollback_confirmed")
        raise
