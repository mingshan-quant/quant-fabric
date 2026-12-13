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
        with patch.object(self.m, "observe", return_value=point(t, state, **changes)), \
                patch.object(self.m, "receipt", return_value=outcome):
            return self.m.step(self.db, "job", str(t))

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
                patch.object(self.m, "receipt", side_effect=sqlite3.OperationalError):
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
        self.enterContext(patch.object(self.m, "reader", side_effect=lambda k: sqlite3.connect(self.files[k])))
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
            self.assertEqual(self.m.receipt("job", self.eid), expected)
            self.assertEqual(self.m.receipt("other", self.eid), "UNRESOLVED")
        with self.send:
            self.send.execute("INSERT INTO deliveries SELECT * FROM deliveries")
        self.assertEqual(self.m.receipt("job", self.eid), "UNRESOLVED")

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
