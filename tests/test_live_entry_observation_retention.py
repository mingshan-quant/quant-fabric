from contextlib import closing, nullcontext
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_bootstrap as bootstrap, live_account_v1 as live
from executor.position_policy import dynamic_policy


class EntryBookObservation(unittest.TestCase):
    pair = "ETH/USDT:USDT"
    now = "2026-11-27T03:08:00Z"

    def setUp(self):
        self.scope = ContextVar("entry_rate_book_test", default=None)
        self.calls = []
        self.book = dict(symbol=self.pair, bids=[[1715.06, 5]], asks=[[1715.08, 6]], timestamp=1795748880000)
        self.exchange = SimpleNamespace(get_rate=self.get_rate, _get_rate_from_ob=self.price)
        bootstrap.install_entry_book_observer(self.exchange, self.scope, clock=lambda: self.now)

    def get_rate(self, pair, *, side, is_short, refresh):
        self.calls.append((pair, side, is_short, refresh))
        return self.exchange._get_rate_from_ob(pair, side, self.book, "Entry", "ask" if is_short else "bid", 1)

    def price(self, pair, side, book, name, pricing_side, level):
        return book["asks" if pricing_side == "ask" else "bids"][level - 1][0]

    def test_capture_both_sides_from_the_original_native_call(self):
        observed = {}
        rate = bootstrap.observed_entry_rate(self.exchange, self.pair, True, None, observed, self.scope)
        self.assertEqual(rate, 1715.08)
        self.assertEqual(self.calls, [(self.pair, "entry", True, True)])
        self.assertEqual(observed["entry_rate_book"], dict(status="OBSERVED", source="SDK_ENTRY_RATE_ORDER_BOOK",
            observed_at=self.now, best_bid="1715.06", best_ask="1715.08", pricing_side="ask", level=1,
            quoted_rate="1715.08", book_timestamp_ms=self.book["timestamp"]))
        self.assertIsNone(self.scope.get())

    def test_explicit_and_scalar_prices_do_not_reuse_any_quote(self):
        observed = {}
        self.assertEqual(bootstrap.observed_entry_rate(self.exchange, self.pair, False, 200, observed, self.scope), 200)
        self.assertEqual(self.calls, [])
        self.assertEqual(observed["entry_rate_book"], {"status": "EVIDENCE_GAP"})
        self.exchange.get_rate = lambda *args, **kwargs: 300
        self.assertEqual(bootstrap.observed_entry_rate(self.exchange, self.pair, True, None, observed, self.scope), 300)
        self.assertEqual(observed["entry_rate_book"], {"status": "EVIDENCE_GAP"})

    def test_wrong_pair_or_crossed_book_is_not_evidence_and_does_not_change_rate(self):
        for change in ({"symbol": "SOL/USDT:USDT"}, {"bids": [[1715.09, 5]]}, {"bids": [[True, 5]]}):
            with patch.dict(self.book, change):
                observed = {}
                rate = bootstrap.observed_entry_rate(self.exchange, self.pair, True, None, observed, self.scope)
                self.assertEqual(rate, 1715.08)
                self.assertEqual(observed["entry_rate_book"], {"status": "EVIDENCE_GAP"})

    def test_sdk_pricing_error_propagates_with_scope_reset(self):
        self.book["asks"] = []
        observed = {}
        with self.assertRaises(IndexError):
            bootstrap.observed_entry_rate(self.exchange, self.pair, True, None, observed, self.scope)
        self.assertEqual(observed["entry_rate_book"], {"status": "EVIDENCE_GAP"})
        self.assertIsNone(self.scope.get())


class LiveEntryObservationRetention(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name).resolve()
        self.window = self.directory / '.entry-source-window'
        self.now = datetime.now(timezone.utc).timestamp()

    def publish(self, tick, *, age=0, eligible=True, plan=None, padding=0, cutoff=None):
        source = {'venue': {'observed_at': '2026-11-22T00:00:%02dZ' % tick},
                  'other_original_fields': 'v' * padding}
        digest = live.digest(source)
        latest = self.directory / 'LATEST.json'
        live.save_source(latest, source)
        os.utime(latest, (self.now - age, self.now - age))
        live.retain_entry_observation(self.directory, digest, plan, eligible=eligible,
            cutoff=self.now - 80 if cutoff is None else cutoff)
        return digest, source

    def plan(self, digest, source):
        return {'source_sha256': digest, 'observed_at': source['venue']['observed_at']}

    def test_original_survives_later_publications_and_new_adapter_calls(self):
        digest, first = self.publish(0, age=19)
        alias = self.window / (digest + '.json')
        self.assertEqual(alias.stat().st_ino, (self.directory / 'LATEST.json').stat().st_ino)
        self.publish(1, age=12)
        self.publish(2, age=6)
        latest_digest, latest = self.publish(3, plan=self.plan(digest, first))
        kept = self.directory / (digest + '.json')
        self.assertEqual(kept.read_bytes(), live.encoded(first).encode())
        self.assertEqual((self.directory / 'LATEST.json').read_bytes(), live.encoded(latest).encode())
        self.assertFalse((self.directory / (latest_digest + '.json')).exists())
        # Repeating the same still-visible request preserves the original.
        before = kept.stat()
        self.publish(4, plan=self.plan(digest, first))
        self.assertEqual(kept.stat(), before)

    def test_wrong_clock_or_bytes_does_not_promote_any_other_observation(self):
        digest, first = self.publish(0, age=16)
        self.publish(1, plan={'source_sha256': digest, 'observed_at': '2026-11-22T00:00:01Z'})
        originally_linked = self.window / (digest + '.json')
        originally_linked.write_bytes(live.encoded({'venue': first['venue'], 'wrong': True}).encode())
        self.publish(2, plan=self.plan(digest, first))
        self.assertFalse((self.directory / (digest + '.json')).exists())

    def test_budget_and_expiry_affect_only_own_window(self):
        with patch.object(live, 'LIVE_SOURCE_BYTES', 750):
            digest, first = self.publish(0, age=19, padding=350)
            self.publish(1, age=10, padding=350, plan=self.plan(digest, first))
            keep = self.directory / (digest + '.json')
            backup = keep.read_bytes()
            self.assertEqual(len(list(self.window.iterdir())), 1)
            self.publish(2, eligible=False, cutoff=self.now + 1)
        self.assertEqual(list(self.window.iterdir()), [])
        self.assertEqual(keep.read_bytes(), backup)

    def test_failed_original_write_leaves_capture_window_bounded(self):
        with patch.object(live, 'LIVE_SOURCE_BYTES', 750):
            digest, first = self.publish(0, age=19, padding=350)
            with patch.object(live, 'atomic_bytes', side_effect=OSError):
                for tick in (1, 2):
                    with self.assertRaises(OSError):
                        self.publish(tick, padding=350, plan=self.plan(digest, first))
                    self.assertEqual({p.stem for p in self.window.iterdir()}, {digest})

    def test_live_publisher_uses_committed_request_and_keeps_control_on_io_failure(self):
        db = self.directory / 'consumer.sqlite3'
        with closing(sqlite3.connect(db)) as c:
            c.executescript('CREATE TABLE runs(unused TEXT);CREATE TABLE order_events(unused TEXT);')
        consumer = SimpleNamespace(db=db, directory=self.directory,
            connect=lambda: closing(sqlite3.connect(db)))
        switch = self.directory / 'switch.json'
        (self.directory / 'case' / 'control').mkdir(parents=True)
        state = self.directory / 'case/state'
        state.mkdir()
        worker = state / 'entry_attempts.sqlite3'
        with closing(sqlite3.connect(worker)) as c:
            c.executescript('CREATE TABLE account_native_requests(client_id TEXT,body TEXT,phase TEXT,order_id TEXT);'
                'CREATE TABLE order_bindings(order_id TEXT,pair TEXT,signal_at TEXT,kind TEXT);')
            c.commit()
        scope = dict(environment='LIVE', exchange='binance', account_id='FIXTURE',
            live_enabled=True, source_commit='fixture', signal_ttl_seconds=60,
            account_policy=dynamic_policy(), live_switch_file=str(switch),
            credentials_file='not-loaded', credentials_identity='not-loaded', entry_mode='STRATEGY')
        live.save_source(switch, dict(schema_version=1, enabled=True, source_commit='fixture'))
        record = dict(mode='LIVE', run_id='current', package_sha256='case', account_gate_scope=scope)
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

        def poll(seconds, commit_during_reconciliation=None):
            tick = now + timedelta(seconds=seconds)
            venue = dict(observed_at=live.stamp(tick), positions=[], open_orders=[],
                quantities={}, modes_ok=True, equity='100', position_margin='0',
                pair_notionals={}, available_balance='100', sources=[])
            def snapshot(*, combined_account_modes):
                self.assertIs(combined_account_modes, True)
                return venue

            observer = SimpleNamespace(snapshot=snapshot, permissions=lambda: {'allowed': True}, sources=[],
                                       read=lambda endpoint, params: [])  # no transfers
            root = live.LiveAccountRoot(consumer, record, worker_uid=os.geteuid(),
                clock=lambda: tick, reader_factory=lambda *args, **kwargs: observer)
            eligible = commit_during_reconciliation is None
            control = {'live_candidate_entry_eligible': eligible}
            reconcile = root.reconcile

            def reconcile_after_commit(bundle):
                commit_during_reconciliation()
                reconcile(bundle)

            with (nullcontext() if eligible else patch.object(root, 'reconcile', side_effect=reconcile_after_commit)):
                account = root.update({'trades': [], 'orders': []}, control, None, collector=None)
            self.assertEqual(control['new_entries_allowed'], eligible)
            # The baseline uses the same account update and has no post-gate hook.
            retain = getattr(root, 'retain_entry_evidence', None)
            if retain is not None:
                retain(account, eligible=control['new_entries_allowed'])
            return account

        poll(0)  # The first risk observation is already retained.
        original = poll(4)
        plan = {k: original[k] for k in ('source_sha256', 'observed_at')}
        bound = self.directory / 'live_sources' / (plan['source_sha256'] + '.json')
        intent = dict(client_order_id='qf-1', intent_id='fixture-1', run_id='current',
            package_sha256='case', position_plan=plan, execution_version='fixture',
            signal_at=live.stamp(now), pair='ETH/USDT:USDT')
        request = state / 'account_request.json'
        live.save_source(request, {'schema_version': 1, 'intent': intent})
        poll(8)  # The request file is visible, with no matching durable Worker row.
        self.assertFalse(bound.exists())
        def commit():
            with closing(sqlite3.connect(worker)) as c:
                c.execute("INSERT INTO account_native_requests VALUES(?,?,'REQUESTED',NULL)",
                    ('qf-1', live.encoded(intent)))
                c.commit()

        # The request commits after the first scan in full_scope. The later
        # decisive Worker row read in update() must bind the original.
        self.assertEqual(poll(12, commit)['permit_state'], 'WAIT')
        self.assertEqual(hashlib.sha256(bound.read_bytes()).hexdigest(), plan['source_sha256'])
        request.unlink()
        with self.assertLogs(live.LOG, level='WARNING'), patch.object(live, 'retain_entry_observation', side_effect=OSError):
            poll(16)


if __name__ == '__main__':
    unittest.main()
