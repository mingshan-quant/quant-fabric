"""Isolated launcher contract. No live profile, key, system service or network."""
from contextlib import closing, contextmanager, redirect_stdout
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (ROOT / 'runtime/hub', ROOT / 'deploy/hub/bin')
ENTRY, = [p for p in (d / 'qf_development_dispatch.py' for d in SOURCES) if p.is_file()]
LAUNCHER, = [p for p in (d / 'qf_live_development.py' for d in SOURCES) if p.is_file()]
NOW = 1_800_000_000
PACKAGE = 'a' * 64
APPROVED = 'b' * 64
SOURCE = 'c' * 40


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def pin(raw):
    return sha256(raw).hexdigest()


def put(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    path.chmod(0o600)
    return pin(raw)


class Dispatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.home().resolve())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = self.root / 'state'
        self.state.mkdir(mode=0o700)
        self.directory = self.root / '14_ledgers/research_live_consumer_v1'
        self.target = self.live_entry_receipt_path(PACKAGE)
        self.originals = self.target.parent / 'originals'
        self.intake = self
        self.database = self.root / '14_ledgers/research_intake_v1/intake.sqlite3'
        self.database.parent.mkdir(parents=True)
        self.addCleanup(self.close_db)
        self.db = sqlite3.connect(self.database)
        self.db.executescript('CREATE TABLE packages(digest TEXT PRIMARY KEY,status TEXT,manifest BLOB);'
                              'CREATE TABLE runs(digest TEXT);')
        self.events = io.StringIO()
        self.calls = []
        self.qualification = 'NOT_GRANTED'
        self.eligible = {PACKAGE}
        self.before_lock = lambda: None
        self.after_write = lambda: None
        self.in_lock = False
        self.isolated = False
        self.gate = runpy.run_path(str(LAUNCHER))
        self.gate.update(checked_release=lambda root: (root, APPROVED, 'f' * 40, SOURCE),
                         _controller=self.controller)
        self.policy = self.root / '09_configs/research_executor_v1/live_development_dispatch.json'
        self.authorize()
        self.freeze = dict(schema='qf.live.development-freeze.v1', engine='2026.11',
                           pool_realized_drawdown=dict(basis='SIMULTANEOUS_CLOSE_MS_V1'),
                           pool_forward_plan_sha256='1'*64, pool_forward_terminal_sha256='2'*64,
                           pool_packet_sha256='3'*64, pool_result_sha256='4'*64)
        self.manifest = dict(strategy_class='QFForwardabcdef0112345678', test=True,
                             expires_at='2027-12-20T00:00:00Z',
                             files={'evidence.json': {'sha256': 'd'*64}})
        self.prepare()

    def close_db(self):
        self.db.close()

    def original(self, value):
        raw = encode(value)
        return put(self.originals / (pin(raw) + '.json'), raw)

    def prepare(self, not_after=None):
        freeze = self.original(self.freeze)
        self.registration = self.originals / (freeze + '.registered.json')
        registration = put(self.registration, encode(dict(freeze=freeze)))
        self.evaluation = self.original(dict(schema='qf.live.development-evaluation.v1', freeze_sha256=freeze))
        self.request = dict(schema='qf.native.development-package.v1',
                            strategy_class=self.manifest['strategy_class'],
                            not_after=not_after or self.manifest['expires_at'],
                            files={'evidence.json': 'd'*64}, freeze_sha256=freeze,
                            registration_sha256=registration, evaluation_sha256=self.evaluation)
        self.manifest['package_version'] = 'development-' + pin(encode(self.request))
        self.insert()

    def insert(self, status='VERIFIED', key=PACKAGE):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO packages VALUES(?,?,?)', (key, status, encode(self.manifest)))

    def authorize(self, *denied, release=APPROVED):
        put(self.policy, encode(dict(schema='qf.forward-development-dispatch.v1',
                                    publisher_manifest_sha256=release, denied=denied)))

    def live_entry_receipt_path(self, package):
        return self.directory / 'live_entry_receipts' / (package + '.json')

    @contextmanager
    def controller(self, root, selected):
        self.assertEqual((root, selected[3]), (self.root, SOURCE))
        yield self, 'FROZEN_DEVELOPMENT_MINIMUM_V1'

    @contextmanager
    def _admission_publisher(self, source, action, required):
        self.assertEqual((source, action, required), (SOURCE, 'holdout', set()))
        self.before_lock()
        self.in_lock = True
        try:
            yield self, self.root / 'profile'
        finally:
            self.in_lock = False

    def _bind_development_request(self):
        raise AssertionError('binding belongs to the real publisher')

    def holdout_custody_ready(self, path):
        self.assertTrue(self.in_lock)
        self.assertEqual(path, self.target.parent)
        self.isolated = True

    def clock(self):
        return datetime.fromtimestamp(NOW, timezone.utc)

    def connect(self):
        return self.db

    def publish_live_holdout(self, package, profile, *, now, evaluation_sha256, kind):
        self.assertTrue(self.isolated and self.in_lock)
        self.assertEqual((profile, now, evaluation_sha256, kind),
                         (self.root / 'profile', self.clock(), self.evaluation,
                          'FROZEN_DEVELOPMENT_MINIMUM_V1'))
        self.assertIn(package, self.eligible)
        self.calls.append(package)
        target = self.live_entry_receipt_path(package)
        self.assertFalse(os.path.lexists(target))
        output = put(target, self.receipt_bytes(package))
        self.after_write()
        return output

    def tick(self, offset=0):
        with redirect_stdout(self.events):
            if ENTRY.exists():
                runpy.run_path(str(ENTRY))['tick'](self.gate, self.root, self.state, NOW + offset)
            else:
                # Baseline has manual commands only. No test should issue one for it.
                self.assertNotIn('dispatch', self.gate)

    def test_single_receipt_and_restart(self):
        self.tick()
        self.assertTrue(self.target.exists(), self.events.getvalue())
        item = self.target.stat()
        self.tick(120)
        self.assertEqual((item.st_ino, item.st_mtime_ns),
                         (self.target.stat().st_ino, self.target.stat().st_mtime_ns))
        self.assertEqual(self.calls, [PACKAGE])
        self.assertEqual(self.events.getvalue().count('PUBLISHED'), 1)

    def receipt_bytes(self, package):
        return encode(dict(schema_version=1, kind='FROZEN_DEVELOPMENT_MINIMUM_V1',
                           package_sha256=package, original_sha256=self.evaluation,
                           decision=dict(economic_qualification=self.qualification),
                           evidence_sha256='d'*64, valid_until=self.manifest['expires_at']))

    def history(self):
        with closing(sqlite3.connect((self.state / 'dispatch.sqlite3').as_uri() + '?mode=ro',
                                     uri=True)) as db:
            return db.execute('SELECT package, result, receipt FROM events ORDER BY rowid').fetchall()

    def test_one_publication_per_tick_with_two_eligible_rows(self):
        second = 'f'*64
        self.eligible.add(second)
        self.insert(key=second)
        self.tick()
        self.assertEqual(self.calls, [PACKAGE])
        self.assertFalse(self.live_entry_receipt_path(second).exists())
        self.assertEqual(self.history(), [(PACKAGE, 'PUBLISHED', pin(self.receipt_bytes(PACKAGE)))])
        self.tick(120)
        self.assertEqual(self.calls, [PACKAGE, second])
        self.assertEqual(self.history()[-1], (second, 'PUBLISHED', pin(self.receipt_bytes(second))))

    def test_backoff_saturation_does_not_starve_later_nomination(self):
        bad = [PACKAGE] + [f'{n:064x}' for n in range(29)]
        healthy = 'f' * 64
        for key in bad[1:] + [healthy]:
            self.insert(key=key)
        self.eligible.add(healthy)
        attempts = []
        publish = self.publish_live_holdout

        def reject(package, *args, **kwargs):
            attempts.append(package)
            if package != healthy:
                raise ValueError('fixture_rejected')
            return publish(package, *args, **kwargs)

        with patch.object(self, 'publish_live_holdout', reject):
            for i in range(31):
                self.tick(121 * i)
                self.assertEqual(len(attempts), i + 1)
        self.assertEqual(attempts, bad + [healthy])
        self.assertEqual(self.calls, [healthy])
        self.assertEqual(self.history()[-1], (healthy, 'PUBLISHED', pin(self.receipt_bytes(healthy))))

    def test_restart_after_interruption_before_receipt_rotates_then_retries(self):
        second = 'e' * 64
        self.insert(key=second)
        self.eligible.add(second)
        # BaseException exits the tick without recording a failure or a receipt.
        with patch.object(self, 'publish_live_holdout', side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.tick()
        self.assertEqual(self.history(), [])
        self.assertFalse(self.target.exists())
        self.tick(121)
        self.assertEqual(self.calls, [second])
        self.tick(242)
        self.assertEqual(self.calls, [second, PACKAGE])

    def test_nomination_interruption_and_continuous_arrivals(self):
        second = 'e' * 64
        self.insert(key=second)
        self.eligible.add(second)
        tick = runpy.run_path(str(ENTRY))['tick']
        with patch.dict(tick.__globals__, nomination=lambda *a, **kw: sys.exit()):
            with self.assertRaises(SystemExit):
                tick(self.gate, self.root, self.state, NOW)
        self.assertFalse(self.calls)
        for i in range(1, 4):
            late = f'{i:064x}'
            self.insert(key=late)
            self.eligible.add(late)
            self.tick(i * 121)
        self.assertEqual(self.calls, [second, PACKAGE, f'{1:064x}'])

    def test_interrupted_write_recovers_receipt_before_next_nomination(self):
        second = 'f' * 64
        self.eligible.add(second)
        self.insert(key=second)
        self.after_write = lambda: sys.exit()
        with self.assertRaises(SystemExit):
            self.tick()
        self.assertEqual(self.history(), [])
        stat = self.target.stat()
        self.after_write = lambda: None
        self.tick(121)
        self.assertEqual(self.calls, [PACKAGE, second])
        self.assertEqual(self.history(), [
            (PACKAGE, 'EXISTING', pin(self.receipt_bytes(PACKAGE))),
            (second, 'PUBLISHED', pin(self.receipt_bytes(second)))])
        self.assertEqual(stat.st_ino, self.target.stat().st_ino)

    def test_failed_attempt_ends_tick_and_next_tick_recovers_original(self):
        second = 'f'*64
        self.eligible.add(second)
        self.insert(key=second)

        def interrupt():
            raise InterruptedError()

        self.after_write = interrupt
        self.tick()
        item = self.target.stat()
        self.assertEqual(self.calls, [PACKAGE])
        self.assertFalse(self.live_entry_receipt_path(second).exists())
        self.assertEqual(self.history(), [(PACKAGE, 'BLOCKED/InterruptedError', None)])
        self.after_write = lambda: None
        self.tick(120)
        self.assertEqual(self.calls, [PACKAGE, second])
        self.assertEqual(self.history()[1:], [
            (PACKAGE, 'EXISTING', pin(self.receipt_bytes(PACKAGE))),
            (second, 'PUBLISHED', pin(self.receipt_bytes(second)))])
        self.assertEqual((item.st_ino, item.st_mtime_ns),
                         (self.target.stat().st_ino, self.target.stat().st_mtime_ns))

    def test_matching_hash_cannot_grant_economic_qualification(self):
        self.qualification = 'GRANTED'
        self.tick()
        self.assertEqual(self.calls, [PACKAGE])
        self.assertEqual(self.target.read_bytes(), self.receipt_bytes(PACKAGE))
        self.assertEqual(self.history(), [(PACKAGE, 'BLOCKED/dispatch_conflict', None)])

    def test_other_frozen_engine_is_out_of_scope(self):
        self.freeze['engine'] = '2026.10'
        self.prepare()
        self.tick()
        self.assertFalse(self.calls)
        self.assertEqual(self.history(), [(PACKAGE, 'BLOCKED/dispatch_forward_scope', None)])

    def test_request_must_match_its_name_before_canonical_reconstruction(self):
        raw = encode(self.request)
        # Same JSON value, different original bytes under the approved name.
        put(self.originals / (pin(raw) + '.json'), raw + b'\n')
        self.tick()
        self.assertFalse(self.calls)
        self.assertEqual(self.history(), [(PACKAGE, 'BLOCKED/dispatch_request_changed', None)])

    def test_receipt_created_between_scan_and_lock(self):
        raw = self.receipt_bytes(PACKAGE)
        self.before_lock = lambda: put(self.target, raw)
        self.tick()
        self.assertTrue(self.isolated)
        self.assertFalse(self.calls)
        self.assertEqual(self.history(), [(PACKAGE, 'EXISTING', pin(raw))])
        self.assertEqual(self.target.read_bytes(), raw)

    def test_interrupted_nonce_cleanup_cannot_be_counted_or_overwritten(self):
        # publish_nonce links a complete file before removing its staging name.
        stage = self.target.parent / '.nonce-stage-test'
        raw = self.receipt_bytes(PACKAGE)
        put(stage, raw)
        os.link(stage, self.target)
        item = self.target.stat()
        self.tick()
        self.assertFalse(self.calls)
        self.assertEqual(self.history(), [(PACKAGE, 'BLOCKED/publisher_file', None)])
        self.assertEqual(self.target.stat().st_nlink, 2)
        self.assertEqual(self.target.read_bytes(), raw)
        # Simulate the publisher completing its own cleanup outside the scanner.
        stage.unlink()
        self.tick(120)
        self.assertFalse(self.calls)
        self.assertEqual(self.history()[-1], (PACKAGE, 'EXISTING', pin(raw)))
        self.assertEqual((item.st_ino, item.st_mtime_ns),
                         (self.target.stat().st_ino, self.target.stat().st_mtime_ns))

    def test_registration_retry_and_transition_deduplication(self):
        raw = self.registration.read_bytes()
        self.registration.unlink()
        self.tick()
        self.tick(120)
        put(self.registration, raw)
        self.tick(359)
        self.assertFalse(self.calls)
        self.assertEqual(self.events.getvalue().count('<3>'), 1)
        self.tick(360)
        self.assertEqual(self.calls, [PACKAGE])
        self.assertIn('PUBLISHED', self.events.getvalue())

    def test_interrupted_after_write(self):
        def interrupt():
            raise InterruptedError()
        self.after_write = interrupt
        self.tick()
        self.tick(120)
        self.assertEqual(self.calls, [PACKAGE])
        self.assertIn('EXISTING', self.events.getvalue())

    def test_missing_or_changed_receipt_is_not_reissued(self):
        self.tick()
        put(self.target, b'{}')
        self.tick(120)
        self.assertEqual(self.target.read_bytes(), b'{}')
        self.target.unlink()
        self.tick(240)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.calls, [PACKAGE])
        self.assertIn('dispatch_receipt_changed', self.events.getvalue())
        self.assertIn('dispatch_receipt_lost', self.events.getvalue())

    def test_existing_conflict(self):
        put(self.target, encode(dict(original_sha256=self.evaluation, kind='different')))
        self.tick()
        self.assertIn('dispatch_conflict', self.events.getvalue())
        self.assertFalse(self.calls)

    def test_bad_unrelated_evaluation_cannot_block_discovery(self):
        good = self.originals / (self.evaluation + '.json')
        bad = self.originals / ('b'*64 + '.json')
        raw = good.read_bytes()
        put(bad, raw)
        original_issue = 'original:' + bad.stem
        second = 'f'*64
        self.eligible.add(second)
        self.insert(key=second)
        with patch.object(Path, 'glob', autospec=True, side_effect=lambda *_: iter([bad, good])):
            self.tick()
            self.assertEqual(self.calls, [PACKAGE])
            self.tick(120)
        self.assertEqual(self.calls, [PACKAGE, second])
        self.assertEqual(self.history(), [
            (original_issue, 'BLOCKED/dispatch_evaluation', None),
            (PACKAGE, 'PUBLISHED', pin(self.receipt_bytes(PACKAGE))),
            (second, 'PUBLISHED', pin(self.receipt_bytes(second)))])
        self.assertEqual(bad.read_bytes(), raw)

    def test_exact_match_stops_before_unrelated_broken_original(self):
        good = self.originals / (self.evaluation + '.json')
        bad = self.originals / ('b'*64 + '.json')
        put(bad, good.read_bytes())
        with patch.object(Path, 'glob', autospec=True, return_value=iter([good, bad])):
            self.tick()
        self.assertEqual(self.history(), [(PACKAGE, 'PUBLISHED', pin(self.receipt_bytes(PACKAGE)))])

    def test_unreadable_and_malformed_candidates_are_isolated(self):
        good = self.originals / (self.evaluation + '.json')
        invalid = self.originals / ('b'*64 + '.json')
        linked = self.originals / ('c'*64 + '.json')
        missing_field = self.originals / ('d'*64 + '.json')
        put(invalid, b'{"schema":"qf.live.development-evaluation.v1",')
        linked.symlink_to(good)
        put(missing_field, encode(dict(schema='qf.live.development-evaluation.v1')))
        with patch.object(Path, 'glob', autospec=True,
                          return_value=iter([invalid, linked, missing_field, good])):
            self.tick()
        self.assertEqual(self.calls, [PACKAGE])
        self.assertEqual([v[:2] for v in self.history()[:-1]], [
            ('original:' + invalid.stem, 'BLOCKED/JSONDecodeError'),
            ('original:' + linked.stem, 'BLOCKED/OSError'),
            ('original:' + missing_field.stem, 'BLOCKED/KeyError')])
        self.assertTrue(linked.is_symlink())

    def test_unreadable_registration_only_blocks_its_candidate(self):
        freeze = '7'*64
        ev = self.original(dict(schema='qf.live.development-evaluation.v1', freeze_sha256=freeze))
        registration = self.originals / (freeze + '.registered.json')
        registration.symlink_to(self.registration)
        bad = self.originals / (ev + '.json')
        good = self.originals / (self.evaluation + '.json')
        with patch.object(Path, 'glob', autospec=True, return_value=iter([bad, good])):
            self.tick()
        self.assertEqual(self.calls, [PACKAGE])
        self.assertEqual(self.history()[0], ('original:' + ev, 'BLOCKED/OSError', None))

    def test_repaired_original_resolves_once_without_changing_request(self):
        good = self.originals / (self.evaluation + '.json')
        original = good.read_bytes()
        put(good, original + b'\n')
        self.tick()
        self.assertFalse(self.calls)
        self.assertEqual(self.history(), [
            ('original:' + self.evaluation, 'BLOCKED/dispatch_evaluation', None),
            (PACKAGE, 'BLOCKED/dispatch_nomination_unresolved', None)])
        put(good, original)
        self.tick(120)
        self.tick(240)
        self.assertEqual(self.calls, [PACKAGE])
        self.assertEqual(self.history()[2:], [
            ('original:' + self.evaluation, 'RECOVERED', None),
            (PACKAGE, 'PUBLISHED', pin(self.receipt_bytes(PACKAGE)))])

    def test_explicit_evaluation_failure_never_uses_discovery(self):
        self.original(self.request)
        path = self.originals / (self.evaluation + '.json')
        put(path, path.read_bytes() + b'\n')
        with patch.object(Path, 'glob', autospec=True) as discovery:
            self.tick()
        discovery.assert_not_called()
        self.assertFalse(self.calls)
        self.assertEqual(self.history(), [(PACKAGE, 'BLOCKED/dispatch_evaluation', None)])

    def test_existing_receipt_cannot_fall_back_to_a_different_original(self):
        saved = dict(json.loads(self.receipt_bytes(PACKAGE)), original_sha256='b'*64)
        raw = encode(saved)
        put(self.target, raw)
        put(self.originals / ('b'*64 + '.json'), (self.originals / (self.evaluation + '.json')).read_bytes())
        with patch.object(Path, 'glob', autospec=True) as discovery:
            self.tick()
        discovery.assert_not_called()
        self.assertFalse(self.calls)
        self.assertEqual(self.history(), [(PACKAGE, 'BLOCKED/dispatch_evaluation', None)])
        self.assertEqual(self.target.read_bytes(), raw)

    def test_matched_request_with_wrong_freeze_still_fails_closed(self):
        freeze = self.originals / (self.request['freeze_sha256'] + '.json')
        put(freeze, freeze.read_bytes() + b'\n')
        self.tick()
        self.assertFalse(self.calls)
        self.assertEqual(self.history(), [(PACKAGE, 'BLOCKED/dispatch_forward_scope', None)])

    def test_capped_expiry_requires_protected_request(self):
        self.prepare('2028-01-05T00:00:00Z')
        self.tick()
        self.assertFalse(self.calls)
        self.original(self.request)
        self.tick(120)
        self.assertEqual(self.calls, [PACKAGE])

    def test_changed_evaluation_under_original_name(self):
        put(self.originals / (self.evaluation + '.json'), b'{}')
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('BLOCKED', self.events.getvalue())

    def test_reject_non_forward_drawdown_contract(self):
        self.freeze['pool_realized_drawdown']['basis'] = 'FILE_ORDER'
        self.prepare()
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_forward_scope', self.events.getvalue())

    def test_no_synthetic_qualification(self):
        for key, value in [('test', False), ('strategy_class', 'QFExpressionPanel'),
                           ('package_version', 'renewal-'+'d'*64), ('package_version', 'probe'),
                           ('expires_at', '2020-01-01T00:00:00Z')]:
            old = self.manifest[key]
            self.manifest[key] = value
            self.insert()
            self.tick()
            self.manifest[key] = old
        self.insert('DRYRUN')
        self.tick()
        self.assertFalse(self.calls)
        self.assertFalse(self.events.getvalue())

    def test_veto_before_discovery(self):
        self.authorize(PACKAGE)
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_veto', self.events.getvalue())

    def test_changed_veto_under_lock(self):
        self.before_lock = lambda: self.authorize(self.evaluation)
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_veto', self.events.getvalue())

    def test_changed_manifest_under_lock(self):
        self.before_lock = lambda: self.insert('DRYRUN')
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_changed', self.events.getvalue())

    def test_existing_run(self):
        self.db.execute('INSERT INTO runs VALUES(?)', (PACKAGE,))
        self.db.commit()
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_existing_run', self.events.getvalue())

    def test_requires_pinned_publisher(self):
        self.authorize(release='d'*64)
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_policy', self.events.getvalue())

    def test_refuse_old_controller(self):
        self._bind_development_request = None
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_old_publisher', self.events.getvalue())

    def test_no_second_scanner(self):
        with runpy.run_path(str(ENTRY))['exclusive'](self.state):
            with self.assertRaises(BlockingIOError):
                self.tick()
        self.assertFalse(self.calls)
        self.tick()
        self.assertEqual(self.calls, [PACKAGE])

    def test_prior_veto_even_if_relabelled(self):
        self.db.execute('DELETE FROM packages')
        self.insert(key='c0bdc7d4fbdbaf7b437cd42ace577abc260a82eeb042a248d9e8c8dc0605bbe8')
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_veto', self.events.getvalue())

    def test_earlier_not_after_cannot_extend_authority(self):
        self.prepare('2027-12-19T00:00:00Z')
        self.original(self.request)
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('dispatch_expiry', self.events.getvalue())

    def test_original_request_cannot_be_a_link(self):
        actual = self.originals / (pin(encode(self.request)) + '.json')
        source = self.root / 'source'
        put(source, encode(self.request))
        actual.symlink_to(source)
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('BLOCKED/', self.events.getvalue())

    def test_no_follow_writable_policy(self):
        self.policy.chmod(0o666)
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('publisher_file', self.events.getvalue())

    def test_duplicate_policy_fields(self):
        raw = self.policy.read_bytes()
        put(self.policy, b'{"denied":[],' + raw[1:])
        self.tick()
        self.assertFalse(self.calls)
        self.assertIn('publisher_json_duplicate', self.events.getvalue())

    def test_bad_receipt_readback_blocks_success(self):
        self.after_write = lambda: put(self.target, b'{}')
        self.tick()
        self.tick(120)
        self.assertEqual(self.calls, [PACKAGE])
        self.assertIn('BLOCKED/', self.events.getvalue())
        self.assertNotIn('PUBLISHED', self.events.getvalue())

    def test_malformed_row_does_not_back_off_the_scan(self):
        self.db.execute("DELETE FROM packages")
        bad = encode(dict(self.manifest, expires_at="not-a-time"))
        with self.db:
            self.db.executemany("INSERT INTO packages VALUES(?, 'VERIFIED', ?)", [
                ("scan", bad), ("7"*64, bad), ("8"*64, b'{"package_version":"development-'),
            ])
            self.db.execute("INSERT INTO packages VALUES(?, 'VERIFIED', CAST(? AS TEXT))",
                            ("9"*64, b'{"package_version":"development-\xff"}'))
        self.insert()
        self.tick()
        self.tick(1)
        self.assertEqual(self.calls, [PACKAGE])
        with closing(sqlite3.connect(self.state / "dispatch.sqlite3")) as db:
            rows = db.execute("SELECT package, result FROM events ORDER BY rowid").fetchall()
        self.assertEqual([key for key, _ in rows], ["invalid-row-1", "7"*64, "8"*64, "9"*64, PACKAGE])
        self.assertTrue(all(result.startswith("BLOCKED/") for _, result in rows[:-1]))
        self.assertEqual(rows[-1][1], "PUBLISHED")

    def test_denied_nomination_does_not_starve_next_package(self):
        self.db.execute('DELETE FROM packages')
        blocked = 'f'*64
        self.insert(key=blocked)
        self.insert()
        self.authorize(blocked)
        self.tick()
        self.assertEqual(self.calls, [PACKAGE])
        self.assertIn('dispatch_veto', self.events.getvalue())


if __name__ == '__main__':
    unittest.main()
