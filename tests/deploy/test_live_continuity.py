"""Isolated regression replay for #1167. No Hub, network or scheduler needed."""
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy/hub/bin/qf-live-continuity.py"


def load():
    spec = importlib.util.spec_from_file_location("continuity", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def point(t, state="DOWN", **changes):
    data = dict(at=t, mono=t, boot="a", scope="run", identity="generation", state=state,
                missing=1 if state == "DOWN" else 0,
                version=[t - 5, t - 3] if state == "UP" else [0])
    return dict(data, **changes)


class Gap(unittest.TestCase):
    def test_uncovered_service_interval(self):
        # Seconds since 12:00 JST on Dec 13. The live evidence bounds the
        # interval; hypothetical samples below do not replace missing history.
        start, stop = 306.427066, 833.339158
        self.assertFalse(any(start <= t <= stop for t in [193.705, 1091.577]))
        self.assertTrue(SCRIPT.is_file(), "no independent service interruption detector")
        m = load()
        for phase in range(180):
            a = start + phase
            b = a + 180 + 17.843
            self.assertLess(b, stop)
            self.assertEqual(m.transition(point(a), point(b), []), "OPEN")


class Probe(unittest.TestCase):
    def setUp(self):
        self.m = m = load()
        self.sw = dict(schema_version=1, phase="ON", enabled=True, manage_existing=True,
                       run_id="live-" + "a" * 32, package_sha256="b" * 64)
        keys = {k: self.sw[k] for k in ("run_id", "package_sha256")}
        self.gate = dict(keys, schema_version=1, observed_at=iso(991), valid_until=iso(1006),
                         new_entries_allowed=False)
        self.loaded = dict(keys, pid=2, process_start_ticks=82, dry_run=False)
        self.beat = dict(run_id=keys["run_id"], pid=2, process_start_ticks=82, at=iso(999))
        self.docs = {"live_switch.json": self.sw, "entry_gate.json": self.gate,
                     "loaded_runtime.json": self.loaded, "guardian_heartbeat.json": self.beat}
        self.unit = self.enterContext(patch.object(m, "unit", return_value=[True, "same"]))
        self.enterContext(patch.object(m, "read", side_effect=lambda p, *a, **k: self.docs[p.name]))
        self.enterContext(patch.object(m.time, "time", return_value=1000))
        self.enterContext(patch.object(m, "worker", return_value=7))
        temp = Path(self.enterContext(TemporaryDirectory())).resolve()
        m.PROC = temp
        boot = temp / "sys/kernel/random/boot_id"
        boot.parent.mkdir(parents=True)
        boot.write_text("test")

    def test_idle_and_closed_entry_gate(self):
        self.assertEqual(self.m.observe()["state"], "UP")
        self.sw.update(phase="OFF_MANAGING", enabled=False)
        self.assertEqual(self.m.observe()["state"], "UP")
        self.unit.return_value = [False, "dead"]
        self.assertEqual(self.m.observe()["state"], "UNKNOWN")
        self.gate.update(observed_at=iso(966), valid_until=iso(981))
        self.assertEqual(self.m.observe()["state"], "DOWN")
        self.sw.update(phase="OFF", manage_existing=False)
        self.assertEqual(self.m.observe()["state"], "PAUSED")

    def test_missing_parent_does_not_imply_child_exit(self):
        self.gate.update(observed_at=iso(966), valid_until=iso(981))
        self.unit.side_effect = lambda name: [name != self.m.SUPERVISOR, "same"]
        self.assertEqual(self.m.observe()["state"], "DOWN")

    def test_stale_inputs_are_distinct_from_delivery_failures(self):
        # Both services remain running. A stale gate or heartbeat cannot prove DOWN.
        m = self.m
        with sqlite3.connect(":memory:") as db:
            db.executescript(m.SCHEMA)
            self.addCleanup(db.close)
            for eid, gate, beat, reason in [
                ("a", 1000, 970, "gate expired"),
                ("b", 1006, 969, "heartbeat stale"),
                ("c", 1000, 969, "gate expired, heartbeat stale"),
                ("d", 1000, 970, "gate expired"),
                ("e", 1006, 1001, "observation unverified"),
            ]:
                self.gate["valid_until"] = iso(gate)
                self.beat["at"] = iso(beat)
                with self.assertRaisesRegex(RuntimeError, "^QF #1167 " + reason + "$"):
                    m.step(db, "job", eid)
                self.assertFalse(db.in_transaction)
            states = [json.loads(row[0])["state"] for row in db.execute("SELECT point FROM observations")]
            self.assertEqual(states, ["UNKNOWN"] * 5)
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone(), (0,))

    def test_unreliable_sources(self):
        for doc, key, value in [
                (self.sw, "run_id", "../x"), (self.sw, "phase", "OFF"),
                (self.loaded, "dry_run", True), (self.loaded, "pid", 3),
                (self.beat, "process_start_ticks", 81), (self.beat, "at", iso(960)),
                (self.beat, "at", iso(1001)), (self.gate, "package_sha256", "foreign"),
                (self.gate, "valid_until", iso(1100))]:
            old = doc[key]
            doc[key] = value
            self.assertEqual(self.m.observe()["state"], "UNKNOWN", key)
            doc[key] = old
        self.unit.side_effect = [[True, "same"]] * 3 + [[True, "new"]]
        self.assertEqual(self.m.observe()["state"], "UNKNOWN")
        self.unit.side_effect = PermissionError("private data")
        self.assertEqual(self.m.observe()["state"], "UNKNOWN")

    def test_systemd_and_kernel_generation(self):
        m = load()
        m.PROC = self.m.PROC
        m.CPU = self.m.PROC / "cpu"
        group = m.CPU / m.SUPERVISOR
        group.mkdir(parents=True)
        (group / "cgroup.procs").write_text("77\n")
        p = m.PROC / "77"
        p.mkdir()
        (p / "stat").write_text("77 (name ) with blanks) S " + "0 " * 18 + "82")
        (p / "status").write_text("Uid:\t65532 65532 65532 65532\nNSpid:\t77 2\n")
        self.assertEqual(m.worker(m.SUPERVISOR, 2, 82), "77")
        with self.assertRaises(ValueError):
            m.worker(m.SUPERVISOR, 2, 81)
        (p / "status").write_text("Uid:\t0 0 0 0\nNSpid:\t77 2\n")
        with self.assertRaises(ValueError):
            m.worker(m.SUPERVISOR, 2, 82)
        raw = ("MainPID=77\nActiveState=active\nSubState=running\nLoadState=loaded\n"
               f"ControlGroup=/system.slice/{m.SUPERVISOR}\nInvocationID={'a' * 32}\nJob=\n")
        with patch.object(m.subprocess, "check_output", return_value=raw) as ctl:
            self.assertEqual(m.unit(m.SUPERVISOR), [True, "a" * 32, 77, 82])
            ctl.return_value = raw.replace("Job=", "Job=123")
            with self.assertRaises(ValueError):
                m.unit(m.SUPERVISOR)
            ctl.return_value = ("MainPID=0\nActiveState=inactive\nSubState=dead\nLoadState=not-found\n"
                                "ControlGroup=\nInvocationID=\nJob=\n")
            self.assertFalse(m.unit(m.SUPERVISOR)[0])

    def test_private_reader(self):
        m = load()
        path = self.m.PROC / "switch"
        path.write_text('{"enabled":true}')
        path.chmod(0o600)
        uid = os.getuid()
        self.assertTrue(m.read(path, uid)["enabled"])
        link = path.with_suffix(".link")
        link.symlink_to(path)
        for p, owner in [(link, uid), (path, uid + 1)]:
            with self.assertRaises((OSError, ValueError)):
                m.read(p, owner)
        path.write_text('{"enabled":true,"enabled":false}')
        with self.assertRaises(ValueError):
            m.read(path, uid)
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            m.read(path, uid)


class Journal(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.file = Path(self.enterContext(TemporaryDirectory())).resolve() / "events.db"
        self.db = sqlite3.connect(self.file)
        self.db.executescript(self.m.SCHEMA)
        self.addCleanup(lambda: self.db.close())

    def fire(self, t, state="DOWN", outcome="UNRESOLVED", **changes):
        def receipts(job, eids):
            return outcome if isinstance(outcome, dict) else dict.fromkeys(eids, outcome)

        with patch.object(self.m, "observe", return_value=point(t, state, **changes)), \
                patch.object(self.m, "receipts", side_effect=receipts):
            return self.m.step(self.db, "job", str(t))

    def test_f14_independent_open_reaches_receiver_before_first_ack(self):
        # One scope, two distinct incidents. The in-memory sink records only
        # committed stdout candidates. A return from step is not a receipt.
        inbox, failures = [], []
        for t, state in enumerate(("DOWN", "DOWN", "UP", "UP", "DOWN", "DOWN")):
            try:
                message = self.fire(t * 180, state)
            except self.m.ProbeFailure as exc:
                failures.append((t * 180, str(exc)))
                continue
            if message:
                self.assertFalse(self.db.in_transaction)
                inbox.append((t * 180, message.split()[2], message.split()[-1]))
        a, b = (self.m.digest(["run", eid]) for eid in ("180", "900"))
        self.assertEqual(self.db.execute(
            "SELECT incident,kind,delivered FROM events ORDER BY rowid").fetchall(),
            [(a, "OPEN", 0), (a, "RECOVERY", 0), (b, "OPEN", 0)])
        self.assertEqual(inbox, [(180, "OPEN", a), (900, "OPEN", b)])
        self.assertEqual(failures, [(t, "QF #1167 delivery unverified") for t in (360, 540, 720)])
        self.assertEqual(self.db.execute(
            "SELECT eid,incident,kind,outcome FROM attempts ORDER BY rowid").fetchall(),
            [("180", a, "OPEN", None), ("900", b, "OPEN", None)])

        self.db.close()
        self.db = sqlite3.connect(self.file)
        self.assertEqual(self.fire(900), "")
        with self.assertRaisesRegex(self.m.ProbeFailure, "delivery unverified"):
            self.fire(1080, outcome={"900": "ACK"})
        self.assertEqual(self.db.execute("SELECT delivered FROM events ORDER BY rowid").fetchall(),
                         [(0,), (0,), (1,)])
        recovery = self.fire(1260, outcome={"180": "ACK"})
        self.assertIn("RECOVERY", recovery)
        self.assertTrue(recovery.endswith(a))
        self.assertEqual(self.fire(1440, outcome={"1260": "ACK"}), "")
        self.assertEqual(self.db.execute("SELECT eid,outcome FROM attempts ORDER BY rowid").fetchall(),
                         [("180", "ACK"), ("900", "ACK"), ("1260", "ACK")])

    def test_confirmed_retries_do_not_starve_a_new_incident_or_overtake_open(self):
        self.fire(0)
        first = self.fire(180)
        for t, state in [(360, "UP"), (540, "UP"), (720, "DOWN")]:
            self.assertEqual(self.fire(t, state, "RETRY"), first)
        second = self.fire(900, outcome="RETRY")
        self.assertIn("OPEN", second)
        self.assertNotEqual(second, first)
        self.assertEqual(self.fire(1080, outcome={"900": "RETRY"}), first)
        self.assertEqual(self.fire(1260), second)
        with self.assertRaisesRegex(self.m.ProbeFailure, "delivery unverified"):
            self.fire(1440)

    def test_one_missing_receipt_does_not_hide_another_scope(self):
        self.fire(0)
        first = self.fire(180)
        with self.assertRaises(self.m.ProbeFailure):
            self.fire(360, scope="other")
        second = self.fire(540, scope="other")
        self.assertNotEqual(first, second)
        with patch.object(self.m, "observe", return_value=point(720, scope="other")), \
                patch.object(self.m, "receipts", return_value={"540": "ACK"}):
            with self.assertRaisesRegex(self.m.ProbeFailure, "delivery unverified"):
                self.m.step(self.db, "job", "720")
        self.assertEqual(self.db.execute("SELECT eid,outcome FROM attempts ORDER BY rowid").fetchall(),
                         [("180", None), ("540", "ACK")])
        self.assertEqual(self.db.execute("SELECT scope,delivered FROM events ORDER BY rowid").fetchall(),
                         [("run", 0), ("other", 1)])

    def test_offline_index_roundtrip_keeps_the_journal_and_refuses_lossy_downgrade(self):
        def snapshot():
            return [self.db.execute(f"SELECT rowid,* FROM {table} ORDER BY rowid").fetchall()
                    for table in ("observations", "events", "attempts")]

        self.m.set_pending_index(self.db, legacy=True)
        self.fire(0)
        first = self.fire(180)
        with self.assertRaises(self.m.ProbeFailure):
            self.fire(360, "UP")
        with self.assertRaises(self.m.ProbeFailure):
            self.fire(540, "UP")
        old = snapshot()
        self.m.set_pending_index(self.db, legacy=False)
        self.m.set_pending_index(self.db, legacy=False)
        self.assertEqual(snapshot(), old)
        with self.assertRaises(self.m.ProbeFailure):
            self.fire(720)
        self.assertIn("OPEN", self.fire(900))
        both = snapshot()
        with self.assertRaises(sqlite3.IntegrityError):
            self.m.set_pending_index(self.db, legacy=True)
        self.assertEqual(snapshot(), both)
        with self.assertRaises(self.m.ProbeFailure):
            self.fire(1080, outcome={"900": "ACK"})
        one = snapshot()
        self.m.set_pending_index(self.db, legacy=True)
        self.assertEqual(snapshot(), one)
        self.assertEqual(self.fire(1260, outcome={"180": "RETRY"}), first)
        self.assertIn("RECOVERY", self.fire(1440, outcome={"1260": "ACK"}))

    def test_offline_swap_rejects_unrecognized_index(self):
        self.db.execute("DROP INDEX pending")
        self.db.execute("CREATE INDEX pending ON attempts(eid)")
        with self.assertRaises(ValueError):
            self.m.set_pending_index(self.db, legacy=False)
        self.assertEqual(self.db.execute("SELECT sql FROM sqlite_master WHERE name='pending'").fetchone(),
                         ("CREATE INDEX pending ON attempts(eid)",))

    def test_durable_fifo_and_recurrence(self):
        self.assertEqual(self.fire(0), "")
        first = self.fire(180)
        self.assertIn("OPEN", first)
        self.db.close()
        self.db = sqlite3.connect(self.file)
        self.assertEqual(self.fire(180), "")
        with self.assertRaisesRegex(RuntimeError, "^QF #1167 delivery unverified$"):
            self.fire(360, "UP")
        self.assertEqual(self.fire(540, "UP", "RETRY"), first)
        recovery = self.fire(720, "UP", "ACK")
        self.assertIn("RECOVERY", recovery)
        self.assertEqual(recovery.split()[-1], first.split()[-1])
        self.assertEqual(self.fire(900, "DOWN", "ACK"), "")
        second = self.fire(1080)
        self.assertIn("OPEN", second)
        self.assertNotEqual(second.split()[-1], first.split()[-1])
        self.assertEqual(self.fire(1260, outcome="ACK"), "")
        self.assertEqual(self.db.execute("SELECT sum(delivered) FROM events").fetchone(), (3,))

    def test_simultaneous_failure_preserves_pending_attempt(self):
        self.fire(0)
        opening = self.fire(180)
        for t in (360, 540):
            with self.assertRaisesRegex(RuntimeError, "^QF #1167 gate expired, delivery unverified$"):
                self.fire(t, "UNKNOWN", problem="gate expired")
        self.assertEqual(self.db.execute("SELECT eid,outcome FROM attempts").fetchall(), [("180", None)])
        self.assertEqual(self.db.execute("SELECT delivered FROM events").fetchall(), [(0,)])
        self.assertEqual(self.fire(720, "UP", "RETRY"), opening)
        self.assertIn("RECOVERY", self.fire(900, "UP", "ACK"))

    def test_worsening_and_receipt_store_outage(self):
        self.fire(0)
        first = self.fire(180)
        self.assertEqual(self.fire(360, outcome="ACK", identity="both", missing=3), "")
        worse = self.fire(540, identity="both", missing=3)
        self.assertIn("WORSENED", worse)
        self.assertEqual(worse.split()[-1], first.split()[-1])
        with self.assertRaisesRegex(RuntimeError, "^QF #1167 delivery unverified$"):
            self.fire(720, identity="both", missing=3)
        with self.assertRaisesRegex(RuntimeError, "^QF #1167 delivery unverified$"):
            self.fire(900, "UP")
        with patch.object(self.m, "observe", return_value=point(1080, "UP")), \
                patch.object(self.m, "receipts", side_effect=sqlite3.OperationalError):
            with self.assertRaisesRegex(RuntimeError, "^QF #1167 delivery unverified$"):
                self.m.step(self.db, "job", "1080")
        self.assertIn("RECOVERY", self.fire(1260, "PAUSED", "ACK"))

    def test_discontinuities_and_pauses(self):
        m = self.m
        for p in [point(361), point(119), point(180, identity="changed"), point(180, boot="new"),
                  point(180, mono=150), point(180, scope="foreign"), point(180, "UNKNOWN"),
                  point(180, "PAUSED"), point(180, "UP")]:
            self.assertIsNone(m.transition(point(0), p, []))
        self.fire(0)
        with self.assertRaisesRegex(RuntimeError, "^QF #1167 observation unverified$"):
            self.fire(180, "UNKNOWN")
        self.assertEqual(self.fire(360), "")
        self.assertIn("OPEN", self.fire(540))
        for t, state in [(720, "PAUSED"), (900, "PAUSED"), (1080, "UP"), (1260, "UP")]:
            self.assertEqual(self.fire(t, state, "ACK", scope="foreign"), "")
        self.assertEqual(self.fire(1440, "UP"), "")
        self.assertEqual(self.fire(1620, "UP", version=[1618, 1437]), "")
        self.assertIn("RECOVERY", self.fire(1800, "UP"))


class Hermes(unittest.TestCase):
    def setUp(self):
        self.m = load()
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.files = {k: root / k for k in ("executions.db", "deliveries.db")}
        self.enterContext(patch.object(self.m, "reader", side_effect=lambda k, **kw: sqlite3.connect(self.files[k], **kw)))
        self.eid = "e" * 32
        self.ex = sqlite3.connect(self.files["executions.db"])
        self.send = sqlite3.connect(self.files["deliveries.db"])
        self.addCleanup(self.ex.close)
        self.addCleanup(self.send.close)
        self.ex.execute("""CREATE TABLE executions(id,job_id,source,status,finished_at,delivery_outcome,
                        pid,process_started_at,started_at,scheduled_instant,handoff_pending)""")
        self.send.execute("CREATE TABLE deliveries(execution_id,status,for_failure,finished_at)")
        with self.ex:
            self.ex.execute("INSERT INTO executions VALUES(?,'job','builtin','running',NULL,NULL,?,?,?,?,0)",
                            (self.eid, os.getppid(), 73, iso(1005), iso(1000)))

    def test_native_execution_owner(self):
        with patch.object(self.m.time, "time", return_value=1010), patch.object(
                self.m, "ticks", return_value=73) as ticks:
            self.assertEqual(self.m.execution("job"), self.eid)
            with self.assertRaises(ValueError):
                self.m.execution("different")
            ticks.return_value = 74
            with self.assertRaises(ValueError):
                self.m.execution("job")
            ticks.return_value = 73
            with self.ex:
                self.ex.execute("UPDATE executions SET pid=0")
            with self.assertRaises(ValueError):
                self.m.execution("job")

    def journal(self, count):
        path = self.files["executions.db"].parent / f"events-{count}.db"
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        db.executescript(self.m.SCHEMA)
        with db:
            db.execute("INSERT INTO observations VALUES(?,?)", ("seed", json.dumps(point(0))))
            for i in range(count):
                key = f"past-{i:04d}"
                db.execute("INSERT INTO events VALUES(?,'OPEN',?,0,1,0)", (key, key))
                db.execute("INSERT INTO attempts VALUES(?,?,'OPEN',NULL)", (key, key))
        return path, db

    def test_fresh_open_does_not_reopen_either_receipt_database_per_incident(self):
        for count in (0, 1, 10, 30, 90):
            with self.subTest(count=count):
                _, db = self.journal(count)
                self.m.reader.reset_mock()
                with patch.object(self.m, "observe", return_value=point(180)):
                    message = self.m.step(db, "job", "fresh")
                self.assertTrue(message.endswith(self.m.digest(["run", "fresh"])))
                self.assertEqual(self.m.reader.call_count, 2 if count else 0)
                self.assertEqual(db.execute("SELECT count(*) FROM attempts WHERE outcome IS NULL").fetchone(),
                                 (count + 1,))

    def test_locked_receipt_store_leaves_batch_unknown_and_new_open_visible(self):
        _, db = self.journal(30)
        calls = []

        def locked_reader(name, *, timeout=0.005):
            calls.append((name, timeout))
            return sqlite3.connect(self.files[name], timeout=timeout)

        self.send.execute("BEGIN EXCLUSIVE")
        try:
            with patch.object(self.m, "reader", side_effect=locked_reader), \
                    patch.object(self.m, "observe", return_value=point(180)):
                self.assertIn("OPEN", self.m.step(db, "job", "fresh"))
        finally:
            self.send.rollback()
        self.assertEqual(calls, [("executions.db", 0), ("deliveries.db", 0)])
        self.assertEqual(db.execute("SELECT count(*) FROM attempts WHERE outcome IS NULL").fetchone(), (31,))

    def test_shared_read_budget_expiration_does_not_issue_an_ack(self):
        _, db = self.journal(2)
        ticks = iter([0, 0])
        with patch.object(self.m.time, "monotonic", side_effect=lambda: next(ticks, 1)), \
                patch.object(self.m, "observe", return_value=point(180)):
            self.assertIn("OPEN", self.m.step(db, "job", "fresh"))
        self.assertEqual(self.m.reader.call_count, 1)
        self.assertEqual(db.execute("SELECT count(outcome) FROM attempts").fetchone(), (0,))

    def test_late_second_query_keeps_an_otherwise_confirmed_receipt_pending(self):
        _, db = self.journal(1)
        with self.ex, self.send:
            self.ex.execute("""INSERT INTO executions(id,job_id,source,status,finished_at,delivery_outcome)
                               VALUES('past-0000','job','builtin','completed',1,'delivered')""")
            self.send.execute("INSERT INTO deliveries VALUES('past-0000','delivered',0,1)")
        clock = 0

        def slow_reader(name, **kw):
            nonlocal clock
            if name == "deliveries.db":
                clock = 1
            return sqlite3.connect(self.files[name], **kw)

        with patch.object(self.m.time, "monotonic", side_effect=lambda: clock), \
                patch.object(self.m, "reader", side_effect=slow_reader), \
                patch.object(self.m, "observe", return_value=point(180)):
            self.assertIn("OPEN", self.m.step(db, "job", "fresh"))
        self.assertEqual(db.execute("SELECT count(*),count(outcome) FROM attempts").fetchone(), (2, 0))
        with db:
            db.execute("BEGIN IMMEDIATE")
            self.m.recheck_pending(db, "job")
        self.assertEqual(db.execute("SELECT eid,outcome FROM attempts ORDER BY rowid").fetchall(),
                         [("past-0000", "ACK"), ("fresh", None)])

    def test_rotating_scan_survives_store_outage_and_one_new_open_per_tick(self):
        _, db = self.journal(90)
        batches = []

        def lookup(job, eids):
            batches.append(eids)
            if len(batches) <= 2:
                raise sqlite3.OperationalError
            return {}  # No conclusive evidence even after the store recovers.

        with patch.object(self.m, "receipts", side_effect=lookup):
            for i in range(14):
                # Insert just ahead of the current cursor when possible.
                key = f"past-{(i+1)*15:04d}-new"
                with db:
                    db.execute("INSERT INTO events VALUES(?,'OPEN',?,1,1,0)", (key, key))
                    message = self.m.dispatch(db, "job", f"new-{i}")
                self.assertTrue(message.endswith(key))
        self.assertEqual(len(batches), 14)
        self.assertTrue(all(len(set(batch)) == len(batch) == 16 for batch in batches))
        self.assertTrue({f"past-{i:04d}" for i in range(90)} <= set().union(*batches[2:]))
        self.assertEqual(db.execute("SELECT count(*),count(outcome) FROM attempts").fetchone(), (104, 0))

    def test_partial_ack_does_not_starve_after_restart_or_create_extra_attempts(self):
        path, db = self.journal(90)
        with self.ex, self.send:
            for i in range(1, 90, 2):
                key = f"past-{i:04d}"
                self.ex.execute("""INSERT INTO executions(id,job_id,source,status,finished_at,delivery_outcome)
                                   VALUES(?,'job','builtin','completed',1,'delivered')""", (key,))
                self.send.execute("INSERT INTO deliveries VALUES(?,'delivered',0,1)", (key,))
        for step in range(6):
            db.close()
            db = sqlite3.connect(path)
            self.addCleanup(db.close)
            with patch.object(self.m, "observe", return_value=point(360, "PAUSED")):
                with self.assertRaisesRegex(self.m.ProbeFailure, "delivery unverified"):
                    self.m.step(db, "job", str(step))
            if step == 0:
                self.assertEqual(db.execute("SELECT sum(delivered) FROM events").fetchone(), (8,))
        self.assertEqual(db.execute("SELECT count(*),sum(delivered) FROM events").fetchone(), (90, 45))
        self.assertEqual(db.execute("SELECT count(*),count(outcome) FROM attempts").fetchone(), (90, 45))
        self.assertEqual(db.execute("SELECT outcome FROM attempts ORDER BY rowid").fetchall(),
                         [(None,), ("ACK",)] * 45)

    def test_receipt_join(self):
        for result, status, failure, expected in [
                ("not_configured", None, 0, "RETRY"), ("failed", "failed", 0, "RETRY"),
                ("delivered", None, 0, "UNRESOLVED"), ("failed", "unknown", 0, "UNRESOLVED"),
                ("delivered", "delivered", 1, "UNRESOLVED"), ("queued", "delivered", 0, "UNRESOLVED"),
                ("not_configured", "delivered", 0, "UNRESOLVED"), ("delivered", "delivered", 0, "ACK")]:
            with self.ex:
                self.ex.execute("UPDATE executions SET status='completed',finished_at=1,delivery_outcome=?",
                                (result,))
            with self.send:
                self.send.execute("DELETE FROM deliveries")
                if status:
                    self.send.execute("INSERT INTO deliveries VALUES(?,?,?,1)", (self.eid, status, failure))
            self.assertEqual(self.m.receipts("job", [self.eid]), {self.eid: expected})
            self.assertEqual(self.m.receipts("other", [self.eid]), {self.eid: "UNRESOLVED"})
        with self.send:
            self.send.execute("INSERT INTO deliveries SELECT * FROM deliveries")
        self.assertEqual(self.m.receipts("job", [self.eid]), {self.eid: "UNRESOLVED"})

    def test_cli_preserves_incident_reason_and_hides_unexpected_errors(self):
        m = self.m
        for failure, expected in [
            (m.ProbeFailure("QF #1167 gate expired"), "QF #1167 gate expired"),
            (m.ProbeFailure("QF #1167 delivery unverified"), "QF #1167 delivery unverified"),
            (PermissionError("private data"), "QF #1167 continuity observation or delivery unverified"),
        ]:
            with patch.object(m, "main", side_effect=failure), self.assertRaises(SystemExit) as result:
                m.cli()
            self.assertEqual(result.exception.code, expected)

    def route_fixture(self):
        m = self.m
        m.HERMES = self.files["executions.db"].parent
        script = m.HERMES / "scripts/continuity.py"
        script.parent.mkdir()
        script.write_bytes(SCRIPT.read_bytes())
        m.__file__ = str(script)
        job = dict(id="a" * 12, script=script.name, enabled=True, no_agent=True, deliver="origin",
                   origin={"platform": "fixture", "chat_id": "fixture-only"},
                   schedule={"kind": "cron", "expr": "*/3 * * * *"})
        config = dict(job_id=job["id"], script_sha256=sha256(script.read_bytes()).hexdigest(),
                      route_sha256=m.digest([script.name, "origin", job["origin"]]))
        jobs = [job]
        self.enterContext(patch.object(m, "read", side_effect=lambda p: config if p.name == "binding.json"
                                       else {"jobs": jobs}))
        return script, config, jobs

    def test_pin_script_and_route(self):
        script, config, jobs = self.route_fixture()
        job = jobs[0]
        self.assertEqual(self.m.binding(), job["id"])
        jobs.append(dict(job, id="b" * 12))
        with self.assertRaises(ValueError):
            self.m.binding()
        jobs.pop()
        with patch.dict(job, origin=dict(job["origin"], chat_id="changed")):
            with self.assertRaises(ValueError):
                self.m.binding()
        script.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.m.binding()

    def test_failure_route_must_inherit_pinned_origin(self):
        _, _, jobs = self.route_fixture()
        job = jobs[0]
        job["failure_deliver"] = None
        self.assertEqual(self.m.binding(), job["id"])
        for override in ("local", "other", ["origin", "other"], "origin", False):
            with self.subTest(override=override), self.assertRaises(ValueError):
                job["failure_deliver"] = override
                self.m.binding()

    def test_deliver_cannot_redirect_with_unchanged_route_digest(self):
        script, config, jobs = self.route_fixture()
        self.assertEqual(self.m.check_binding(config, jobs, script), config["job_id"])
        for target in ("local", "other", None):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.m.check_binding(config, [dict(jobs[0], deliver=target)], script)

    def test_enabled_home_alias_is_a_second_writer(self):
        script, config, jobs = self.route_fixture()
        alias = dict(jobs[0], id="b" * 12, script="~/scripts/" + script.name, enabled=False)
        with patch.dict(os.environ, HOME=str(self.m.HERMES)):
            self.assertEqual(self.m.check_binding(config, [*jobs, alias], script), config["job_id"])
            with self.assertRaises(ValueError):
                self.m.check_binding(config, [*jobs, dict(alias, enabled=True)], script)

    def test_preflight_without_scheduler_or_ledger(self):
        script, config, jobs = self.route_fixture()
        self.assertTrue(callable(getattr(self.m, "check_binding", None)))
        with patch.object(self.m, "read", side_effect=AssertionError), patch.object(
                self.m.sqlite3, "connect", side_effect=AssertionError):
            self.assertEqual(self.m.check_binding(config, jobs, script), config["job_id"])
            for change in ({"enabled": False}, {"failure_deliver": "local"}, {"no_agent": False}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.m.check_binding(config, [dict(jobs[0], **change)], script)

    def test_reject_fallback_or_redirect_even_if_pinned(self):
        script, config, jobs = self.route_fixture()
        job = jobs[0]
        valid = job["origin"]
        for deliver, origin in [
            ("origin", "fixture"), ("origin", {"platform": "fixture"}),
            ("origin", dict(valid, chat_id=" ")), ("origin", dict(valid, chat_id=True)),
            ("origin", dict(valid, platform="API_SERVER")), ("origin", dict(valid, platform=" ")),
            ("all", valid), ("other:destination", valid),
        ]:
            with self.subTest(deliver=deliver, origin=origin), self.assertRaises(ValueError):
                job.update(deliver=deliver, origin=origin)
                config["route_sha256"] = self.m.digest([script.name, deliver, origin])
                self.m.binding()

    def test_duplicate_script_aliases(self):
        script, _, jobs = self.route_fixture()
        alias = script.with_name("alias.py")
        alias.symlink_to(script)
        other = dict(jobs[0], id="b" * 12, enabled=False)
        jobs.append(other)
        self.assertEqual(self.m.binding(), jobs[0]["id"])
        for path in ("./" + script.name, str(script), alias.name):
            with self.subTest(path=path), self.assertRaises(ValueError):
                other.update(script=path, enabled=True)
                self.m.binding()


if __name__ == "__main__":
    unittest.main()
