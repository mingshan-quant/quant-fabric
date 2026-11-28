"""Incremental, rebuildable lookup cache for an append-only JSONL journal.

Research only, not wired. The journal stays the only truth: every positive
answer re-reads the row at its byte offset from the journal itself, and a
negative answer is trusted only while the cache provably covers the whole
journal (same file identity, cached size <= current size, and the last
ANCHOR bytes of the cached prefix unchanged). New bytes are parsed from the
cached size onward only; anything else (shrink, new inode, anchor mismatch,
undecodable tail) rebuilds from byte 0, which is exactly today's full scan.

Cost per lookup after the first build: O(new tail bytes) + O(log n) sqlite
lookups, instead of O(journal) per append.
"""

import hashlib
import json
import os
import sqlite3
from pathlib import Path

ANCHOR = 4096
MAX_LINE = 524288                      # same per-record bound as supply_core.MAX_STATE


def _anchor(path, size):
    if size == 0:
        return ""
    with open(path, "rb") as f:
        f.seek(max(0, size - ANCHOR))
        return hashlib.sha256(f.read(min(ANCHOR, size))).hexdigest()


class JournalIndex:
    def __init__(self, journal, cache):
        self.journal, self.cache = Path(journal), Path(cache)
        self.db = sqlite3.connect(self.cache)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);"
            "CREATE TABLE IF NOT EXISTS exp(eid TEXT PRIMARY KEY, first INTEGER, latest INTEGER);"
            "CREATE TABLE IF NOT EXISTS rec(rid TEXT PRIMARY KEY, off INTEGER);")
        self.rebuilds = 0
        self.tail_bytes = 0

    def _meta(self):
        return dict(self.db.execute("SELECT k, v FROM meta"))

    def _reset(self):
        self.db.executescript("DELETE FROM meta; DELETE FROM exp; DELETE FROM rec;")
        self.rebuilds += 1

    def sync(self):
        """Bring the cache to cover the whole journal; returns covered size."""
        if not self.journal.exists():
            self._reset()
            return 0
        st = self.journal.stat()
        meta = self._meta()
        start = 0
        if (meta.get("ino") == str(st.st_ino) and meta.get("dev") == str(st.st_dev)
                and int(meta.get("size", -1)) <= st.st_size
                and _anchor(self.journal, int(meta["size"])) == meta.get("anchor")):
            start = int(meta["size"])
        else:
            self._reset()
        if start == st.st_size:
            return start
        with self.db, open(self.journal, "rb") as f:
            f.seek(start)
            off = start
            while True:
                raw = f.readline(MAX_LINE + 1)
                if not raw:
                    break
                if len(raw) > MAX_LINE or not raw.endswith(b"\n"):
                    raise ValueError("journal_tail_incomplete")   # same refusal as a full scan
                row = json.loads(raw)
                if type(row) is not dict:
                    raise ValueError("journal_record_object")
                eid, rid = row.get("experiment_id"), row.get("record_id")
                if eid is not None:
                    self.db.execute("INSERT INTO exp VALUES(?, ?, ?) ON CONFLICT(eid) DO UPDATE SET latest=excluded.latest",
                                    (eid, off, off))
                if rid is not None:
                    self.db.execute("INSERT OR IGNORE INTO rec VALUES(?, ?)", (rid, off))
                off += len(raw)
            self.tail_bytes += off - start
            self.db.executemany("INSERT OR REPLACE INTO meta VALUES(?, ?)", [
                ("ino", str(st.st_ino)), ("dev", str(st.st_dev)), ("size", str(off)),
                ("anchor", _anchor(self.journal, off))])
        return off

    def _row_at(self, off):
        with open(self.journal, "rb") as f:
            f.seek(off)
            return json.loads(f.readline(MAX_LINE + 1))

    def experiment(self, eid):
        """(first_row, latest_row) for an experiment id, read back from the journal."""
        self.sync()
        hit = self.db.execute("SELECT first, latest FROM exp WHERE eid=?", (eid,)).fetchone()
        if hit is None:
            return None, None
        first, latest = self._row_at(hit[0]), self._row_at(hit[1])
        if first.get("experiment_id") != eid or latest.get("experiment_id") != eid:
            raise ValueError("journal_index_mismatch")
        return first, latest

    def has_record(self, rid):
        self.sync()
        hit = self.db.execute("SELECT off FROM rec WHERE rid=?", (rid,)).fetchone()
        if hit is None:
            return False
        if self._row_at(hit[0]).get("record_id") != rid:
            raise ValueError("journal_index_mismatch")
        return True


def full_scan(journal, eid, rid):
    """Reference: today's semantics (first/latest by experiment, record presence)."""
    first = latest = None
    present = False
    if Path(journal).exists():
        with open(journal, "rb") as f:
            for raw in f:
                row = json.loads(raw)
                if row.get("record_id") == rid:
                    present = True
                if row.get("experiment_id") == eid:
                    first = row if first is None else first
                    latest = row
    return first, latest, present
