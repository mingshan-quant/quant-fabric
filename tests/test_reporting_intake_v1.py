"""Synthetic reader/rendering regressions; no sender, keys or production DB."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from executor.reporting_intake_v1 import (RI_PRODUCER, collect_research_operating_v1,
    project_research_operating_v1, render_research_operating_v1)

START = "2026-10-21T22:00:00Z"
END = "2026-10-22T22:00:00Z"
NOW = "2026-10-22T22:05:00Z"


def raw(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


class ReportingIntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.db = self.root / "14_ledgers/research_intake_v1/intake.sqlite3"

    def setup_intake(self):
        self.db.parent.mkdir(parents=True)
        with sqlite3.connect(self.db) as c:
            c.executescript("""
                CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT,evidence TEXT);
                CREATE TABLE packages(digest TEXT PRIMARY KEY,producer TEXT,receipt TEXT,status TEXT,
                    reason TEXT,checks TEXT,manifest BLOB,archive BLOB);
                CREATE TABLE events(id INTEGER PRIMARY KEY,receipt TEXT,status TEXT,at TEXT,evidence TEXT);
                CREATE TABLE summary_v2_documents(producer TEXT,business_date TEXT,revision INTEGER,
                    body_sha256 TEXT,receipt TEXT,report BLOB,first_received_at TEXT);
                CREATE TABLE summary_v2_heads(producer TEXT,business_date TEXT,revision INTEGER,
                    body_sha256 TEXT,receipt TEXT);
            """)
            c.execute("INSERT INTO producers VALUES(?,?,?)", (RI_PRODUCER, "PUBLIC_TEST_ONLY", "test"))

    def add_package(self, *, digest="a" * 64, at="2026-10-22T21:59:00Z", verified_at=None):
        receipt = "package-" + digest
        manifest = {"producer_id": RI_PRODUCER, "strategy_class": "SyntheticTest", "test": True}
        with sqlite3.connect(self.db) as c:
            c.execute("INSERT INTO packages VALUES(?,?,?,?,?,?,?,?)",
                (digest, RI_PRODUCER, receipt, "VERIFIED", "test", "{}", raw(manifest), b"NOT_READ"))
            c.execute("INSERT INTO events VALUES(?,?,?,?,?)", (1, receipt, "RECEIVED", at, ""))
            c.execute("INSERT INTO events VALUES(?,?,?,?,?)", (2, receipt, "VERIFIED", verified_at or at, ""))
        return receipt

    def add_summary(self, *, received="2026-10-22T22:01:00Z", bad_hash=False,
                    revision=1, research_count=3, event_at="2026-10-22T22:00:30Z"):
        previous = ""
        if revision > 1:
            with sqlite3.connect(self.db) as c:
                previous = c.execute("SELECT body_sha256 FROM summary_v2_documents WHERE revision=?",
                                     (revision - 1,)).fetchone()[0]
        body = {"business_date": "2026-10-23", "window_start": START, "window_end": END,
            "event_at": event_at, "revision": revision, "previous_report_sha256": previous,
            "summary": {"research_count": research_count, "keep_count": 1, "reject_count": research_count - 1,
                "effective_bytes": 731, "first_blocker": "SYNTHETIC", "next_step": "SYNTHETIC"}}
        sha = "0" * 64 if bad_hash else hashlib.sha256(raw(body)).hexdigest()
        with sqlite3.connect(self.db) as c:
            c.execute("INSERT INTO summary_v2_documents VALUES(?,?,?,?,?,?,?)",
                (RI_PRODUCER, "2026-10-23", revision, sha, "daily-test-" + str(revision), raw(body), received))
            c.execute("DELETE FROM summary_v2_heads WHERE producer=? AND business_date=?",
                      (RI_PRODUCER, "2026-10-23"))
            c.execute("INSERT INTO summary_v2_heads VALUES(?,?,?,?,?)",
                (RI_PRODUCER, "2026-10-23", revision, sha, "daily-test-" + str(revision)))

    def collect(self, **kw):
        return collect_research_operating_v1(self.root, window_start=START,
            window_end=END, observed_at=NOW, **kw)

    def setup_consumer(self, *, wrong_class=False):
        path = self.root / "14_ledgers/test_consumer/consumer.sqlite3"
        path.parent.mkdir(parents=True)
        record = {"producer_id": RI_PRODUCER, "package_sha256": "a" * 64,
            "strategy_class": "Wrong" if wrong_class else "SyntheticTest", "run_id": "run-test",
            "mode": "DRYRUN"}
        with sqlite3.connect(path) as c:
            c.executescript("CREATE TABLE runs(digest TEXT,run_id TEXT,status TEXT,prepared_at TEXT,record BLOB);"
                "CREATE TABLE order_events(event_id TEXT,run_id TEXT,body BLOB);")
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?)", ("a" * 64, "run-test", "PREPARED",
                "2026-10-22T21:59:00Z", raw(record)))
            for i, status in enumerate(("submitted", "filled")):
                event = {"mode": "DRYRUN", "run_id": "run-test", "package_sha256": "a" * 64,
                    "strategy_class": "SyntheticTest", "order_id": "same-order", "trade_id": "trade1",
                    "status": status, "order_at": "2026-10-22T21:59:30Z"}
                c.execute("INSERT INTO order_events VALUES(?,?,?)", (str(i), "run-test", raw(event)))
        return path

    def test_missing_db_never_created_and_unknown_is_not_zero(self):
        view = self.collect()
        self.assertFalse(self.db.exists())
        self.assertIsNone(view["counts"]["research_count"])
        self.assertIsNone(view["simulation"]["window_order_events"])
        self.assertIsNone(view["live"]["window_order_count"])
        self.assertEqual(view["research_activity"]["state"], "pending")

    def test_registered_empty_ledger_has_real_zero_packages_but_unknown_research(self):
        self.setup_intake()
        view = self.collect()
        self.assertTrue(view["intake"]["producer_registered"])
        self.assertEqual(view["intake"]["package_total"], 0)
        self.assertEqual(view["intake"]["window_received"], 0)
        self.assertIsNone(view["counts"]["effective_bytes"])
        self.assertIsNone(view["last_worker_supply_at"])

    def test_reader_preserves_database_original_bytes(self):
        self.setup_intake()
        self.add_package()
        before = self.db.read_bytes()
        self.collect()
        self.assertEqual(before, self.db.read_bytes())
        self.assertFalse(self.db.with_suffix(".sqlite3-journal").exists())

    def test_package_count_and_source_time_do_not_use_observation(self):
        self.setup_intake()
        receipt = self.add_package()
        view = self.collect()
        self.assertEqual(view["intake"]["window_verified"], 1)
        self.assertEqual(view["intake"]["package_receipts"][0]["receipt_id"], receipt)
        self.assertEqual(view["last_worker_supply_at"], "2026-10-22T21:59:00Z")
        self.assertNotEqual(view["last_worker_supply_at"], NOW)
        self.assertEqual(view["research_activity"]["state"], "pending")

    def test_verified_summary_matches_exact_jst_0700_bjt_0600_window(self):
        self.setup_intake()
        self.add_summary()
        view = self.collect()
        self.assertEqual(view["intake"]["summary"]["business_date"], "2026-10-23")
        self.assertEqual(view["counts"]["research_count"], 3)
        self.assertEqual(view["counts"]["effective_bytes"], 731)
        self.assertIsNone(view["last_worker_supply_at"])

    @unittest.skipUnless(importlib.util.find_spec('cryptography'), 'requires Ed25519')
    def test_legacy_projection_keeps_its_own_signed_revision_with_current_actor_present(self):
        from datetime import datetime, timedelta
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from executor.intake_v1 import Intake
        from producer.contract_v1 import canonical, sign
        from producer.summary_v2 import receive_summary_v2, stamp
        from test_research_summary_v2 import NOW as observed, bind, message

        store = Intake(self.db.parent)
        actors = (RI_PRODUCER, 'research-01')
        keys = {actor: Ed25519PrivateKey.from_private_bytes(bytes([n]) * 32)
                for n, actor in enumerate(actors, 1)}
        with store.connect() as conn:
            for actor, key in keys.items():
                public_key = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
                conn.execute("INSERT INTO producers VALUES(?,?,?)", (actor, public_key, 'synthetic'))

        def receive(actor, count, *, revision=1, previous='', when=observed, ahead=None):
            envelope = message(revision=revision, previous=previous, nonce='n-' + str(revision))
            envelope.update(producer_id=actor, sent_at=stamp(when))
            if ahead:
                envelope["sent_at"] = envelope["report"]["event_at"] = stamp(when + ahead)
            envelope['report']['summary'].update(research_count=count, reject_count=count)
            signed = canonical(sign(bind(envelope), keys[actor]))
            return receive_summary_v2(store.connect, signed, store.key(actor), now=when)

        historical = receive(actors[0], 3)
        near_cutoff = datetime.fromisoformat(END.replace('Z', '+00:00')) - timedelta(milliseconds=500)
        skew = timedelta(seconds=1)
        current = receive(actors[1], 7, when=near_cutoff, ahead=skew)
        duplicate = receive(actors[1], 7, when=near_cutoff, ahead=skew)
        later = observed + timedelta(minutes=1)
        revision = receive(actors[1], 9, revision=2, previous=current['body_sha256'], when=later)
        self.assertTrue(duplicate['duplicate'])
        self.assertEqual(duplicate['receipt_id'], current['receipt_id'])
        self.assertNotEqual(current['receipt_id'], revision['receipt_id'])
        view = self.collect()
        self.assertEqual(view['intake']['summary']['receipt_id'], historical['receipt_id'])
        self.assertEqual(view['counts']['research_count'], 3)
        from tools import r55_current_report_assemble as assembler
        base = (Path(__file__).resolve().parents[1] / 'executor/reporting_intake_v1.py').read_bytes()
        # Use the actual original collector and projector. Only the separate account data is a fixture.
        base += b"""
CURRENT_ACTOR = "research-01"
def _current_capacity(root): return False, None
def _owner_scale_markdown(report, current, view, test_draft): return "original account report\\n"
_account_previous_render = _owner_scale_markdown
_original_fixture_collect = collect_research_operating_v1
def collect_research_operating_v1(root, **kwargs):
    view = _original_fixture_collect(root, **kwargs)
    view["current_mini_hub_v1"] = {}
    view.pop("projection_sha256")
    view["projection_sha256"] = hashlib.sha256(_ri_dump(view)).hexdigest()
    return view
"""
        built = assembler.compose_current_daily_summary(base, assembler.CURRENT_SUMMARY.read_bytes())
        captured = {name: (base if name == "reporting_snapshot.py" else b"# retained fixture\n")
                    for name in ("operating_report.py", "reporting_snapshot.py", "reporting_dimensions.py",
                                 "reporting_evidence.py", "reporting_front.py")}
        def members(files):
            return {n: {"size_bytes": len(v), "sha256": assembler.pin(v)["sha256"]} for n,v in files.items()}
        def entry(spec):
            return ("_SPEC_ID = " + repr(assembler.pin(assembler.encoded(spec))["sha256"]) +
                    "\n_SPEC = " + repr(spec) + "\n").encode()
        old = {"old": members(captured), "new": members(captured)}
        new = {"old": old["new"], "new": members(dict(captured, **{"reporting_snapshot.py": built}))}
        sid = assembler.pin(assembler.encoded(new))["sha256"]
        addon = assembler.ADDON.read_bytes()
        src = assembler.CURRENT_SUMMARY.read_bytes()
        manifest = {"source_update": "current_daily_summary_v1", "external_entry_shim": assembler.pin(entry(old)),
            "external_five": {n: assembler.pin(v) for n,v in captured.items()},
            "external_spec_id": assembler.pin(assembler.encoded(old))["sha256"],
            "git_inputs": {"addon": {"pin": assembler.pin(addon)}, "current_summary": {
                "path": assembler.CURRENT_SUMMARY.relative_to(assembler.ROOT).as_posix(), "pin": assembler.pin(src)}},
            "outputs": {"snapshot": assembler.pin(built), "spec": assembler.pin(assembler.encoded(new)),
                "entry": assembler.pin(entry(new)), "active": assembler.pin(assembler.encoded({
                    "generation":"new", "schema":"quant-fabric/report-closure-pointer/1", "spec_id":sid}))}}
        with self.assertRaisesRegex(ValueError, "CURRENT_SUMMARY_SOURCE_PIN"):
            assembler.build(captured, addon, entry(old), manifest, current_summary=src + b' ')
        files = assembler.build(captured, addon, entry(old), manifest, current_summary=src)
        for name, original in captured.items():
            self.assertEqual(files["generations/old/" + name], original)
            if name != "reporting_snapshot.py":
                self.assertEqual(files["generations/new/" + name], original)
        built = files["generations/new/reporting_snapshot.py"]
        namespace = {}
        exec(compile(built, '<assembled-test-report>', 'exec'), namespace)
        self.assertEqual(namespace['_owner_scale_markdown']({}, {}, {}, False), "original account report\n")
        def collect_at(cutoff, start=START, end=END):
            return namespace['collect_research_operating_v1'](self.root,
                window_start=start, window_end=end, observed_at=cutoff)
        def current_part(view):
            return view['current_mini_hub_v1']['signed_daily_summary']
        updated = collect_at(stamp(later))
        self.assertEqual(updated['counts']['research_count'], 3)
        latest = current_part(updated)
        self.assertEqual(latest['producer_id'], actors[1])
        self.assertEqual([row['counts']['research_count'] for row in latest['summary_history']], [7, 9])
        self.assertEqual(latest['summary']['receipt_id'], revision['receipt_id'])
        self.assertIn('9 项', namespace['_owner_scale_markdown']({}, updated['current_mini_hub_v1'], updated, False))
        initial = namespace['project_research_operating_v1'](updated, as_of=NOW)
        self.assertEqual(current_part(initial)['summary']['receipt_id'], current['receipt_id'])
        self.assertEqual(len(current_part(initial)['summary_history']), 1)
        self.assertIsNone(current_part(collect_at(END))['summary'])
        next_end = '2026-10-23T22:00:00Z'
        next_day = collect_at('2026-10-23T22:05:00Z', END, next_end)
        self.assertIsNone(current_part(next_day)['summary'])
        projected = namespace['project_research_operating_v1'](next_day, as_of=next_end)
        late = projected['current_mini_hub_v1']['late_previous_signed_daily_summary']
        self.assertEqual(late['summary']['receipt_id'], revision['receipt_id'])
        self.assertEqual(late['business_date'], '2026-10-23')
        first_known = namespace['project_research_operating_v1'](next_day, as_of=NOW)
        first_late = first_known['current_mini_hub_v1']['late_previous_signed_daily_summary']['summary']
        self.assertIsNotNone(first_late, 'verified receipt must not disappear between the two seals')
        self.assertEqual(first_late['receipt_id'], current['receipt_id'])
        self.assertEqual([row['receipt_id'] for row in late['summary_history']],
                         [current['receipt_id'], revision['receipt_id']])
        self.assertIsNone(current_part(projected)['summary'])
        self.assertIsNone(projected['counts']['research_count'])
        printed = namespace['_owner_scale_markdown']({}, projected['current_mini_hub_v1'], projected, False)
        self.assertIn('前一账日 2026-10-23 封口后可验，不计入本期', printed)
        self.assertEqual(printed.count('9 项'), 1)
        clock = later + timedelta(minutes=1)
        skewed = receive(actors[1], 10, revision=3, previous=revision["body_sha256"], when=clock,
                         ahead=timedelta(seconds=1))
        self.assertEqual(current_part(collect_at(stamp(clock)))["summary"]["receipt_id"], revision["receipt_id"])
        eventual = collect_at(stamp(clock + timedelta(seconds=2)))
        self.assertEqual(current_part(eventual)["summary"]["receipt_id"], skewed["receipt_id"])
        self.assertEqual(current_part(namespace["project_research_operating_v1"](
            eventual, as_of=stamp(clock)))["summary"]["receipt_id"], revision["receipt_id"])
        with store.connect() as conn:
            conn.execute("UPDATE summary_v2_documents SET receipt='forged' WHERE producer=? AND revision=2", (actors[1],))
            conn.execute("UPDATE summary_v2_heads SET receipt='forged' WHERE producer=?", (actors[1],))
        self.assertEqual(current_part(collect_at(NOW))['summary']['receipt_id'], current['receipt_id'])
        damaged = collect_at(stamp(later))
        self.assertEqual(current_part(damaged)['status'], 'UNKNOWN')
        self.assertEqual(damaged['counts']['research_count'], 3)
        recovered = namespace['project_research_operating_v1'](damaged, as_of=NOW)
        self.assertEqual(current_part(recovered)['summary']['receipt_id'], current['receipt_id'])
        self.assertIsNone(current_part(namespace['project_research_operating_v1'](damaged, as_of=stamp(later)))['summary'])

    def test_summary_after_seal_unknown_in_initial_seal_but_known_in_revision(self):
        self.setup_intake()
        self.add_summary()
        view = self.collect()
        initial = project_research_operating_v1(view, as_of=END)
        revised = project_research_operating_v1(view, as_of=NOW)
        self.assertIsNone(initial["counts"]["research_count"])
        self.assertEqual(revised["counts"]["research_count"], 3)
        self.assertEqual(view["counts"]["research_count"], 3)

    def test_old_verified_receipt_is_historical_pass_not_current_green(self):
        self.setup_intake()
        self.add_package(at="2026-10-20T21:59:00Z")
        view = self.collect()
        self.assertEqual(view["intake"]["historical_verified_total"], 1)
        self.assertEqual(view["intake"]["window_received"], 0)
        self.assertEqual(view["intake"]["current_health"]["state"], "STALE")
        self.assertEqual(view["intake"]["current_health"]["source_at"], "2026-10-20T21:59:00Z")
        rendered = render_research_operating_v1({"report_id": "test", "research_operating_v1": view})
        self.assertIn("历史验签通过=1；当前=STALE@2026-10-20T21:59:00Z", rendered)
        self.assertIn("供给/收包/模拟/真钱/风控=黄/黄/待核/待核/待核", rendered)

    def test_fresh_verified_then_stale_uses_unchanged_business_time(self):
        self.setup_intake()
        self.add_package()
        fresh = self.collect()
        stale = collect_research_operating_v1(self.root, window_start=START,
            window_end=END, observed_at="2026-10-22T22:16:00Z")
        self.assertEqual(fresh["intake"]["current_health"]["state"], "FRESH")
        self.assertEqual(stale["intake"]["current_health"]["state"], "STALE")
        self.assertEqual(fresh["intake"]["current_health"]["source_at"],
                         stale["intake"]["current_health"]["source_at"])

    def test_future_2206_receipt_not_known_at_2205_is_not_counted_or_green(self):
        self.setup_intake()
        self.add_package(at="2026-10-22T22:06:00Z")
        view = self.collect()
        self.assertEqual(view["intake"]["status"], "READ")
        self.assertEqual(view["intake"]["package_total"], 0)
        self.assertEqual(view["intake"]["historical_verified_total"], 0)
        self.assertEqual(view["intake"]["package_receipts"], [])
        self.assertIsNone(view["last_worker_supply_at"])
        self.assertEqual(view["intake"]["current_health"]["state"], "UNKNOWN")
        rendered = render_research_operating_v1({"report_id": "test", "research_operating_v1": view})
        self.assertIn("供给/收包/模拟/真钱/风控=黄/待核/待核/待核/待核", rendered)

    def test_future_verified_mutable_head_does_not_promote_known_received(self):
        self.setup_intake()
        self.add_package(verified_at="2026-10-22T22:06:00Z")
        view = self.collect()
        self.assertEqual(view["intake"]["package_total"], 1)
        self.assertEqual(view["intake"]["historical_verified_total"], 0)
        self.assertEqual(view["intake"]["package_receipts"][0]["status"], "RECEIVED")
        self.assertEqual(view["intake"]["current_health"]["last_event_status"], "RECEIVED")
        rendered = render_research_operating_v1({"report_id": "test", "research_operating_v1": view})
        self.assertIn("供给/收包/模拟/真钱/风控=黄/黄/待核/待核/待核", rendered)

    def test_cutoff_preserves_known_revision_one_instead_of_future_head(self):
        self.setup_intake()
        self.add_summary(received=END, event_at=END, revision=1, research_count=3)
        self.add_summary(received="2026-10-22T22:02:00Z", event_at="2026-10-22T22:01:00Z",
                         revision=2, research_count=4)
        view = self.collect()
        self.assertEqual(view["counts"]["research_count"], 4)
        self.assertEqual(len(view["intake"]["summary_history"]), 2)
        at_seal = project_research_operating_v1(view, as_of=END)
        self.assertEqual(at_seal["counts"]["research_count"], 3)
        self.assertEqual(at_seal["intake"]["summary"]["revision"], 1)
        self.assertEqual(at_seal["intake"]["summary"]["receipt_id"], "daily-test-1")
        after_revision = project_research_operating_v1(view, as_of=NOW)
        self.assertEqual(after_revision["counts"]["research_count"], 4)
        self.assertEqual(after_revision["intake"]["summary"]["revision"], 2)

    def test_summary_revision_chain_conflict_is_not_adopted(self):
        self.setup_intake()
        self.add_summary(received=END, event_at=END)
        self.add_summary(revision=2)
        with sqlite3.connect(self.db) as c:
            body = json.loads(c.execute("SELECT report FROM summary_v2_documents WHERE revision=2").fetchone()[0])
            body["previous_report_sha256"] = "f" * 64
            sha = hashlib.sha256(raw(body)).hexdigest()
            c.execute("UPDATE summary_v2_documents SET report=?,body_sha256=? WHERE revision=2", (raw(body), sha))
            c.execute("UPDATE summary_v2_heads SET body_sha256=? WHERE revision=2", (sha,))
        self.assertIsNone(self.collect()["counts"]["research_count"])

    def test_integrity_failure_does_not_become_zero_research(self):
        self.setup_intake()
        self.add_summary(bad_hash=True)
        view = self.collect()
        self.assertEqual(view["intake"]["status"], "UNKNOWN")
        self.assertIsNone(view["counts"]["effective_bytes"])
        self.assertIsNone(view["intake"]["window_verified"])

    def test_40001_byte_deep_summary_returns_source_unknown_without_recursion(self):
        self.setup_intake()
        self.add_summary()
        malicious = b"[" * 20_000 + b"0" + b"]" * 20_000
        self.assertEqual(len(malicious), 40_001)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE summary_v2_documents SET report=?", (malicious,))
        view = self.collect()
        self.assertEqual(view["intake"]["status"], "UNKNOWN")
        self.assertEqual(view["intake"]["error_class"], "ValueError")
        self.assertIsNone(view["counts"]["effective_bytes"])

    def test_broad_json_structure_is_bounded_and_unknown_not_whole_report_crash(self):
        self.setup_intake()
        self.add_summary()
        many_nodes = b"[" + b",".join([b"0"] * 13_000) + b"]"
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE summary_v2_documents SET report=?", (many_nodes,))
        self.assertEqual(self.collect()["intake"]["status"], "UNKNOWN")

    def test_brackets_and_escaped_quotes_inside_valid_string_do_not_raise_depth(self):
        self.setup_intake()
        self.add_summary()
        with sqlite3.connect(self.db) as c:
            body = json.loads(c.execute("SELECT report FROM summary_v2_documents").fetchone()[0])
            body["summary"]["first_blocker"] = ('["\\' * 1000) + "]"
            sha = hashlib.sha256(raw(body)).hexdigest()
            c.execute("UPDATE summary_v2_documents SET report=?,body_sha256=?", (raw(body), sha))
            c.execute("UPDATE summary_v2_heads SET body_sha256=?", (sha,))
        self.assertEqual(self.collect()["counts"]["research_count"], 3)

    def test_missing_summary_tables_is_unknown_not_database_repair(self):
        self.setup_intake()
        with sqlite3.connect(self.db) as c:
            c.execute("DROP TABLE summary_v2_heads")
        before = self.db.read_bytes()
        self.assertEqual(self.collect()["intake"]["status"], "UNKNOWN")
        self.assertEqual(before, self.db.read_bytes())

    def test_symlink_database_rejected(self):
        self.setup_intake()
        actual = self.db.with_suffix(".actual")
        self.db.rename(actual)
        self.db.symlink_to(actual)
        self.assertEqual(self.collect()["intake"]["status"], "UNKNOWN")

    def test_malformed_archive_is_never_read_or_loaded(self):
        self.setup_intake()
        self.add_package()
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE packages SET archive=?", (b"NOT_A_ZIP_WITHOUT_EXECUTION",))
        self.assertEqual(self.collect()["intake"]["window_verified"], 1)

    def test_fault_remains_red_after_source_goes_stale(self):
        self.setup_intake()
        observed = {"owner": "工蜂驻场工程师", "station_id": "candidate_generation",
            "source_id": "B_LEDGER", "source_at": "2026-10-22T19:00:00Z", "ref": "B:event-1",
            "faults": [{"event_id": "fault-1", "source_at": "2026-10-22T19:00:00Z",
                "ref": "B:event-1", "reason": "SYNTHETIC_CONFIRMED_FAULT"}]}
        view = self.collect(activity_snapshot=observed)
        self.assertEqual(view["research_activity"]["color"], "red")
        self.assertEqual(view["first_blocker"], view["research_activity"]["first_blocker"])
        self.assertIn("研究故障", view["first_blocker"])

    def test_actual_progress_avoids_idle_alarm_heartbeat_does_not(self):
        self.setup_intake()
        snapshot = {"owner": "工蜂驻场工程师", "station_id": "candidate_generation",
            "source_id": "B_LEDGER", "source_at": NOW, "ref": "B:current",
            "last_research_finished_at": "2026-10-22T18:00:00Z",
            "active_research": {"task_id": "T1", "started_at": "2026-10-22T18:01:00Z",
                "ref": "B:T1", "progress_at": "2026-10-22T22:04:00Z", "progress_ref": "B:step4",
                "progress_kind": "research_step", "heartbeat_at": NOW}}
        self.assertEqual(self.collect(activity_snapshot=snapshot)["research_activity"]["state"], "running")
        for key in ("progress_at", "progress_ref", "progress_kind"):
            snapshot["active_research"].pop(key)
        self.assertEqual(self.collect(activity_snapshot=snapshot)["research_activity"]["state"], "stopped")

    def test_consumer_path_must_be_inside_existing_ledgers(self):
        self.setup_intake()
        view = self.collect(consumer_db=self.root / "invented.sqlite3")
        self.assertEqual(view["simulation"]["status"], "UNKNOWN")
        self.assertFalse((self.root / "invented.sqlite3").exists())

    def test_simulated_order_status_events_do_not_double_count_orders_or_pass_roundtrip(self):
        self.setup_intake()
        self.add_package()
        path = self.setup_consumer()
        sim = self.collect(consumer_db=path)["simulation"]
        self.assertEqual(sim["window_order_events"], 2)
        self.assertEqual(sim["window_order_count"], 1)
        self.assertIsNone(sim["round_trips"])
        self.assertEqual(sim["qualification"], "UNKNOWN")

    def test_wrong_strategy_class_is_not_accepted_simulation(self):
        self.setup_intake()
        self.add_package()
        path = self.setup_consumer(wrong_class=True)
        sim = self.collect(consumer_db=path)["simulation"]
        self.assertEqual(sim["status"], "UNKNOWN")
        self.assertIsNone(sim["window_order_events"])

    def test_live_event_cannot_be_counted_as_dryrun_order(self):
        self.setup_intake()
        self.add_package()
        path = self.setup_consumer()
        with sqlite3.connect(path) as c:
            body = json.loads(c.execute("SELECT body FROM order_events LIMIT 1").fetchone()[0])
            body["mode"] = "LIVE"
            c.execute("UPDATE order_events SET body=? WHERE event_id='0'", (raw(body),))
        view = self.collect(consumer_db=path)
        self.assertEqual(view["simulation"]["status"], "UNKNOWN")
        self.assertIsNone(view["live"]["window_order_count"])

    def test_wrong_summary_window_preserves_unknown(self):
        self.setup_intake()
        self.add_summary()
        with sqlite3.connect(self.db) as c:
            body = json.loads(c.execute("SELECT report FROM summary_v2_documents").fetchone()[0])
            body["window_start"] = "2026-10-21T21:00:00Z"
            sha = hashlib.sha256(raw(body)).hexdigest()
            c.execute("UPDATE summary_v2_documents SET report=?,body_sha256=?", (raw(body), sha))
            c.execute("UPDATE summary_v2_heads SET body_sha256=?", (sha,))
        self.assertIsNone(self.collect()["counts"]["research_count"])

    def test_render_six_blocks_separate_unknown_counts_and_test_label(self):
        self.setup_intake()
        view = self.collect()
        rendered = render_research_operating_v1({"report_id": "qf-test", "research_operating_v1": view},
                                                test_draft=True)
        self.assertTrue(rendered.startswith("尚无已验策略包闭环"))
        self.assertIn("供给/收包/模拟/真钱/风控=", rendered)
        self.assertIn("测试样稿／非正式封口日报", rendered)
        self.assertIn("本窗模拟下单=UNKNOWN", rendered)
        self.assertIn("本窗真实下单=UNKNOWN", rendered)
        self.assertIn("有效研究=UNKNOWN", rendered)
        self.assertEqual(sum(f"{n}．" in rendered for n in range(1, 7)), 6)
        self.assertLess(len(rendered), 3900)


if __name__ == "__main__":
    unittest.main()
