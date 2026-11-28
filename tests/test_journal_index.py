"""Incremental journal cache answers exactly like today's full scan."""

import json
import os
import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core" / "producer"))
import journal_index as J  # noqa: E402


def _append(path, row):
    with open(path, "ab") as f:
        f.write(json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n")


def _row(rng, n, eids):
    eid = rng.choice(eids)
    return {"classification": "FREQAI_EXPERIMENT", "experiment_id": eid, "record_id": f"r{n}",
            "result": {"state": rng.choice(["READY", "RUNNING", "RESULT", "DECIDED"]), "pad": "x" * rng.randint(10, 400)}}


def test_matches_full_scan_under_random_appends(tmp_path):
    rng = random.Random(7)
    journal, cache = tmp_path / "j.jsonl", tmp_path / "j.idx.sqlite3"
    eids = [f"e{i}" for i in range(60)]
    idx = J.JournalIndex(journal, cache)
    for n in range(1500):
        _append(journal, _row(rng, n, eids))
        if n % 7 == 0:
            for eid in (rng.choice(eids), "missing"):
                rid = rng.choice([f"r{rng.randint(0, n)}", "r-missing"])
                f0, l0, p0 = J.full_scan(journal, eid, rid)
                f1, l1 = idx.experiment(eid)
                assert (f1, l1, idx.has_record(rid)) == (f0, l0, p0)
    assert idx.rebuilds == 1                       # only the initial empty-state build


def test_reopen_reuses_cache_and_reads_only_the_tail(tmp_path):
    journal, cache = tmp_path / "j.jsonl", tmp_path / "c.sqlite3"
    for n in range(2000):
        _append(journal, {"experiment_id": f"e{n % 50}", "record_id": f"r{n}", "pad": "y" * 200})
    a = J.JournalIndex(journal, cache)
    a.sync()
    _append(journal, {"experiment_id": "e1", "record_id": "new", "pad": "z"})
    b = J.JournalIndex(journal, cache)
    assert b.has_record("new") and b.rebuilds == 0 and b.tail_bytes < 200


@pytest.mark.parametrize("damage", ["truncate", "replace_inode", "rewrite_anchor"])
def test_damage_falls_back_to_full_rebuild(tmp_path, damage):
    journal, cache = tmp_path / "j.jsonl", tmp_path / "c.sqlite3"
    for n in range(300):
        _append(journal, {"experiment_id": f"e{n % 9}", "record_id": f"r{n}"})
    idx = J.JournalIndex(journal, cache)
    idx.sync()
    lines = journal.read_bytes().splitlines(keepends=True)
    if damage == "truncate":
        journal.write_bytes(b"".join(lines[:100]))
    elif damage == "replace_inode":
        tmp = tmp_path / "new.jsonl"
        tmp.write_bytes(b"".join(lines[:200]))
        os.replace(tmp, journal)
    else:                                           # same size, last line altered in place
        last = json.loads(lines[-1]); last["record_id"] = "rX"
        new = json.dumps(last, separators=(",", ":")).encode()
        lines[-1] = new.ljust(len(lines[-1]) - 1) + b"\n"
        journal.write_bytes(b"".join(lines))
    before = idx.rebuilds
    for eid in ("e0", "e5"):
        for rid in ("r299", "r50", "rX"):
            f0, l0, p0 = J.full_scan(journal, eid, rid)
            assert idx.experiment(eid) == (f0, l0) and idx.has_record(rid) == p0
    assert idx.rebuilds == before + 1


def test_incomplete_tail_is_refused_like_a_scan(tmp_path):
    journal, cache = tmp_path / "j.jsonl", tmp_path / "c.sqlite3"
    _append(journal, {"experiment_id": "e", "record_id": "r"})
    with open(journal, "ab") as f:
        f.write(b'{"experiment_id":"e","rec')
    with pytest.raises(ValueError, match="journal_tail_incomplete"):
        J.JournalIndex(journal, cache).sync()


def test_lookup_cost_does_not_grow_with_journal(tmp_path):
    journal, cache = tmp_path / "j.jsonl", tmp_path / "c.sqlite3"
    idx = J.JournalIndex(journal, cache)
    times = {}
    n = 0
    for target in (5_000, 40_000):
        while n < target:
            _append(journal, {"experiment_id": f"e{n % 997}", "record_id": f"r{n}", "pad": "p" * 2400})
            n += 1
        idx.sync()
        t0 = time.perf_counter()
        for k in range(200):
            _append(journal, {"experiment_id": f"e{k}", "record_id": f"t{target}-{k}", "pad": "q" * 2400})
            idx.has_record(f"t{target}-{k}")
            idx.experiment(f"e{k}")
        times[target] = time.perf_counter() - t0
    assert times[40_000] < 3 * times[5_000], times    # ~8x larger journal, roughly flat cost
