"""Root releases a cancelled entry only on a receipt that is exactly in bounds.

NativeAccountRoot.terminal_cancel reads the worker's cancel receipt only for a
request that returned an order (ORDER_RETURNED or UNKNOWN), only up to 14000
bytes, only with schema 1 and the pre-fetch source, both raw orders matching
their hashes, and an observation time from the signal up to now.
cancelled_empty_history accepts between 1 and 4096 order events.  Each case
starts from a real cancel receipt written by the original hook in the shared
synthetic bridge fixture and changes one thing.  Synthetic SQLite only; no
key, network or order.
"""
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import sys

# The shared fixtures sit in the view's top tests folder; put it and the view
# root on the path so this file also collects when it runs alone.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
for path in (ROOT, ROOT / 'tests'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_r40_cancel_terminal as base  # noqa: E402
import test_r40_model_delete_terminal as model_base  # noqa: E402
from executor.account_gate_v1 import utc  # noqa: E402
from executor.account_native_client import OFFICIAL_FT10_ENGINE, h  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402


def at(value):
    return value.isoformat().replace('+00:00', 'Z')


class RootCancelReceipt(base.Cancel):
    locals().update({n: None for n in dir(base.Cancel) if n.startswith('test')})

    def receipt(self):
        oid = self.pending_entry()
        self.exchange.cancel_order(oid, base.PAIR)
        with sqlite3.connect(self.guard.db) as c:
            client = c.execute('SELECT client_id FROM account_native_requests').fetchone()[0]
        self.item = {'state_path': self.state, 'record': self.record}
        self.local_row, self.native = self.peer.worker_row(self.item, client)
        self.raw = json.loads(self.proof()[0][0])
        return oid

    def store(self, text):
        with sqlite3.connect(self.guard.db) as c:
            c.execute('UPDATE account_native_cancel_terminal SET body=?', (text,))

    def change(self, **fields):
        self.store(json.dumps(dict(self.raw, **fields)))

    def read(self, local=None):
        return self.peer.terminal_cancel(self.item, local or self.local_row, self.native)

    def refused(self, why, local=None):
        with self.assertRaisesRegex(ContractError, why):
            self.read(local)

    def test_receipt_is_read_for_a_returned_or_unknown_request_only(self):
        self.receipt()
        self.assertEqual(self.read(), self.raw)
        self.assertEqual(self.read(dict(self.local_row, phase='UNKNOWN')), self.raw)
        for phase in ('CREATE_ATTEMPTED', 'ARMED', 'ABORTED_BEFORE_CREATE', 'REJECTED_NO_ORDER'):
            with self.subTest(phase=phase):
                self.assertIsNone(self.read(dict(self.local_row, phase=phase)))
        self.assertIsNone(self.read(dict(self.local_row, order_id=None)))
        self.assertIsNone(self.read(dict(self.local_row, order_id='')))
        self.assertIsNone(self.peer.terminal_cancel(self.item, None, self.native))

    def padded(self, size):
        text = json.dumps(self.raw)
        self.assertLessEqual(len(text.encode()), size)
        return text + ' ' * (size - len(text.encode()))

    def test_receipt_may_be_14000_bytes_and_not_one_more(self):
        self.receipt()
        self.store(self.padded(14000))
        self.assertEqual(self.read(), self.raw)
        self.store(self.padded(14001))
        self.refused('account_cancel_proof_bound')

    def test_receipt_bound_counts_utf8_bytes_not_characters(self):
        # The hook writes an accented letter in the cached order as an ASCII
        # escape, once in before and once in after.  Writing the first of the
        # two as the raw letter is the same JSON but one byte longer than it is
        # characters long: a 14001-byte receipt of 14000 characters is refused.
        oid = self.pending_entry()
        self.exchange.cache[oid]['info'] = {'note': '\u00e9'}
        self.exchange.cancel_order(oid, base.PAIR)
        with sqlite3.connect(self.guard.db) as c:
            client = c.execute('SELECT client_id FROM account_native_requests').fetchone()[0]
        self.item = {'state_path': self.state, 'record': self.record}
        self.local_row, self.native = self.peer.worker_row(self.item, client)
        stored = self.proof()[0][0]
        self.raw = json.loads(stored)
        self.assertEqual(self.raw['before']['info'], {'note': '\u00e9'})
        self.assertEqual(self.raw['after']['info'], {'note': '\u00e9'})
        self.assertEqual(stored.count('\\u00e9'), 2)
        text = stored.replace('\\u00e9', '\u00e9', 1)
        self.assertEqual(text.count('\u00e9'), 1)
        self.assertEqual(len(text.encode()), len(text) + 1)
        self.assertEqual(json.loads(text), self.raw)

        def pad(size):
            return text + ' ' * (size - len(text.encode()))

        self.store(pad(14000))
        self.assertEqual(self.read(), self.raw)
        self.assertEqual(len(pad(14001)), 14000)
        self.store(pad(14001))
        self.refused('account_cancel_proof_bound')

    def test_receipt_needs_schema_one_from_the_pre_fetch_hook(self):
        self.receipt()
        cases = {
            'schema two': dict(schema_version=2),
            'schema as text': dict(schema_version='1'),
            'schema as true': dict(schema_version=True),
            'schema zero': dict(schema_version=0),
            'other source': dict(source='ORIGINAL_TEST_CANCEL'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.change(**change)
                self.refused('account_cancel_original_binding')

    def test_each_raw_order_must_match_its_hash(self):
        self.receipt()
        for key in ('before_sha256', 'after_sha256'):
            with self.subTest(key):
                self.change(**{key: 'f' * 64})
                self.refused('account_cancel_zero_fill_original_required')

    def test_observation_may_be_at_the_signal_or_now_and_not_outside(self):
        self.receipt()
        signal = self.local_row['body']['signal_at']
        self.change(observed_at=signal)
        self.assertEqual(self.read()['observed_at'], signal)
        self.change(observed_at=at(self.now))
        self.assertEqual(self.read()['observed_at'], at(self.now))
        self.change(observed_at=at(utc(signal) - timedelta(seconds=1)))
        self.refused('account_cancel_fact_time')
        self.change(observed_at=at(self.now + timedelta(seconds=1)))
        self.refused('account_cancel_fact_time')


class RootCancelHistory(base.Cancel):
    """A deleted cancelled entry is released only against 1 to 4096 order events."""
    locals().update({n: None for n in dir(base.Cancel) if n.startswith('test')})

    def events(self, total):
        with sqlite3.connect(self.consumer.db) as c:
            row = c.execute('SELECT event_id,run_id,body FROM order_events').fetchall()
            self.assertEqual(len(row), 1)
            c.executemany('INSERT INTO order_events VALUES(?,?,?)',
                          [('%064x' % n, row[0][1], row[0][2]) for n in range(1, total)])

    def test_up_to_4096_covered_events_release_the_entry(self):
        oid, _ = self.cancel_delete()
        self.events(4096)
        self.now += timedelta(seconds=1)
        self.poll()
        self.assertEqual(self.roots()[0], ('SETTLED', oid))

    def test_no_event_holds_the_entry(self):
        self.cancel_delete()
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('DELETE FROM order_events')
        with self.assertRaisesRegex(ContractError, 'account_native_history_missing'):
            self.peer.cancelled_empty_history(self.record, self.state)

    def test_more_than_4096_events_hold_the_entry(self):
        self.cancel_delete()
        self.events(4097)
        self.now += timedelta(seconds=1)
        with self.assertRaisesRegex(ContractError, 'account_native_history_missing'):
            self.poll()
        self.assertEqual(self.roots()[0][0], 'ORDER_KNOWN')



class RootModelDeleteReceipt(model_base.ModelDelete):
    """A model-delete receipt binds to the loaded runtime of this run.

    For an engine other than 2026.9 the loaded runtime must name that engine
    and the run's execution profile.  Every other model field must match too.
    """
    locals().update({n: None for n in dir(model_base.ModelDelete) if n.startswith('test')})

    def receipt(self):
        oid, trade, order = self.pending()
        self.assertTrue(self.cancel(trade, order))
        with sqlite3.connect(self.guard.db) as c:
            client = c.execute('SELECT client_id FROM account_native_requests').fetchone()[0]
        self.item = {'state_path': self.state, 'record': self.record}
        self.local_row, self.native = self.peer.worker_row(self.item, client)
        self.raw = json.loads(self.proofs()[0])
        self.assertEqual(self.raw['schema_version'], 2)

    def loaded_runtime(self, **change):
        path = self.state / 'loaded_runtime.json'
        path.write_text(json.dumps(dict(self.loaded, **change)))
        path.chmod(0o600)

    def read(self, record=None):
        item = dict(self.item, record=record or self.record)
        return self.peer.terminal_cancel(item, self.local_row, self.native)

    def refused(self, record=None):
        with self.assertRaisesRegex(ContractError, 'account_original_model_delete_required'):
            self.read(record)

    def test_engine_2026_9_needs_no_engine_pin(self):
        self.receipt()
        self.assertEqual(self.read(), self.raw)
        self.assertEqual(self.read(dict(self.record, freqtrade_version_required='2026.9')), self.raw)

    def test_other_engine_needs_its_version_and_profile_in_the_loaded_runtime(self):
        self.receipt()
        profile = {'engine': OFFICIAL_FT10_ENGINE}
        record = dict(self.record, freqtrade_version_required='2026.10', execution_profile=profile,
                      execution_profile_sha256=h(profile))
        sdk = dict(OFFICIAL_FT10_ENGINE['sdk_sha256'])
        self.raw['sdk_sha256'] = sdk
        with sqlite3.connect(self.guard.db) as c:
            c.execute('UPDATE account_native_cancel_terminal SET body=?', (json.dumps(self.raw),))
        good = dict(freqtrade_version='2026.10', execution_profile_sha256=h(profile),
                    model_delete_terminal_v2={'sdk_sha256': sdk})
        self.loaded_runtime(**good)
        self.assertEqual(self.read(record), self.raw)
        for name, change in {'no engine': dict(freqtrade_version=None),
                             'other engine': dict(freqtrade_version='2026.9'),
                             'other profile': dict(execution_profile_sha256='e' * 64)}.items():
            with self.subTest(name):
                self.loaded_runtime(**dict(good, **change))
                self.refused(record)

    def test_loaded_runtime_must_name_this_run_and_sdk(self):
        self.receipt()
        cases = {'other run': dict(run_id='dry-' + 'f' * 32),
                 'other package': dict(package_sha256='f' * 64),
                 'other source commit': dict(account_gate_source_commit='f' * 40),
                 'other sdk': dict(model_delete_terminal_v2={'sdk_sha256': {}})}
        for name, change in cases.items():
            with self.subTest(name):
                self.loaded_runtime(**change)
                self.refused()

    def test_receipt_must_keep_its_route_phase_and_model(self):
        self.receipt()
        other_model = dict(self.raw['model_delete'], amount='.001')
        cases = {'other route': dict(delete_route='FreqtradeBot.handle_cancel_enter'),
                 'other phase': dict(phase='AFTER_ORIGINAL_DELETE'),
                 'other sdk': dict(sdk_sha256={}),
                 'model changed after read': dict(model_before=other_model),
                 'model hash': dict(model_sha256='f' * 64)}
        for name, change in cases.items():
            with self.subTest(name):
                with sqlite3.connect(self.guard.db) as c:
                    c.execute('UPDATE account_native_cancel_terminal SET body=?', (json.dumps(dict(self.raw, **change)),))
                self.refused()

    def test_model_delete_needs_the_protected_profile_on_a_test_dry_run(self):
        self.receipt()
        scope = self.record['account_gate_scope']
        for name, record in {'profile off': dict(self.record, account_gate_scope=dict(scope, terminal_model_delete_v2=False)),
                             'live scope': dict(self.record, account_gate_scope=dict(scope, environment='LIVE')),
                             'live mode': dict(self.record, mode='LIVE')}.items():
            with self.subTest(name):
                self.refused(record)


if __name__ == '__main__':
    import unittest
    unittest.main()
