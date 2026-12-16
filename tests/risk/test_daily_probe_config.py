"""Configuration, ledger and enable refusals of the daily probe controller.

validate_config freezes the probe's fields, identity, limits and dated window;
Controller refuses a ledger that is missing, misnamed, linked, shared, of the
wrong schema, of another account or mode, or frozen under another config;
enable needs the owner's confirmation, a current matching readiness record and
a window that has not run out; protected_json reads only a private owner file.
Apart from slot_jst and the execution path, none of these refusals had a test.
Synthetic config and a throwaway sqlite ledger; no engine, account or order.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from executor import daily_probe_ctl as D

NAME = 'entry_attempts.sqlite3'


def config(**top):
    c = dict(schema_version=1, pair='ETH/USDT:USDT', direction='long', slot_jst='09:00',
             entry_window_s=120, max_hold_s=120, capital_usdt='500', leverage=1,
             account_id='TEST_DAILY', writer_id='native-worker', native_run_id='RUN_1',
             mode='TEST', default_enabled=False,
             window=dict(first_date_jst='2026-11-10', last_date_jst='2026-11-16', slot_jst='09:00',
                         slot_utc='00:00', timezone='Asia/Tokyo', entry_window_s=120, max_hold_s=120,
                         valid_from='2026-11-10T00:00:00Z', valid_until='2026-11-17T00:00:00Z'))
    c.update(top)
    return c


def dynamic(**top):
    return config(**{'account_policy': {'schema_version': 2}, 'capital_usdt': 'ACCOUNT', 'leverage': 'DYNAMIC', **top})


def at(text):
    return D.utc(text)


class Helpers(unittest.TestCase):
    def test_numbers_and_times(self):
        for v in ('NaN', 'Infinity', '-Infinity', 'sNaN'):
            with self.subTest(v=v), self.assertRaisesRegex(D.Blocked, 'nonfinite_number'):
                D.dec(v)
        self.assertEqual(D.dec(1.5), Decimal('1.5'))
        for v in ('2026-11-10T00:00:00', datetime(2026, 11, 10)):
            with self.subTest(v=str(v)), self.assertRaisesRegex(D.Blocked, 'timezone_required'):
                D.utc(v)
        self.assertEqual(D.stamp('2026-11-10T09:00:00+09:00'), '2026-11-10T00:00:00Z')
        # The business day turns at 07:00 JST.
        self.assertEqual(D.business_day('2026-11-09T21:59:59Z'), '2026-11-09')
        self.assertEqual(D.business_day('2026-11-09T22:00:00Z'), '2026-11-10')
        # The next slot is strictly in the future.
        self.assertEqual(D.next_slot(at('2026-11-09T23:59:59Z')), at('2026-11-10T00:00:00Z'))
        self.assertEqual(D.next_slot(at('2026-11-10T00:00:00Z')), at('2026-11-11T00:00:00Z'))
        self.assertEqual(D.next_slot(at('2026-11-10T00:00:00Z'), '13:15'), at('2026-11-10T04:15:00Z'))


class ValidateConfig(unittest.TestCase):
    def refused(self, reason, c):
        with self.assertRaisesRegex(D.Blocked, reason):
            D.validate_config(c)

    def test_accepted_shapes(self):
        for c in (config(), config(mode='LIVE'), dynamic(), dynamic(pair='BNB/USDT:USDT'),
                  config(capital_usdt='0.01'), config(entry_window_s=1, window={**config()['window'], 'entry_window_s': 1}),
                  config(entry_window_s=300, window={**config()['window'], 'entry_window_s': 300}),
                  config(max_hold_s=1), config(max_hold_s=1, window={**config()['window'], 'max_hold_s': 1}),
                  config(account_id='a' * 80, writer_id='-_', native_run_id='Z9')):
            with self.subTest(c={k: c[k] for k in ('mode', 'pair', 'capital_usdt', 'entry_window_s', 'max_hold_s')}):
                self.assertIsNone(D.validate_config(c))

    def test_fixed_fields_pair_and_window_echo(self):
        w = config()['window']
        extra = config(); extra['note'] = 'x'
        missing = config(); del missing['direction']
        cases = dict(extra=extra, missing=missing, version_text=config(schema_version='1'),
                     version_bool=config(schema_version=True), version_2=config(schema_version=2),
                     pair=config(pair='BNB/USDT:USDT'), direction=config(direction='short'),
                     mode=config(mode='DRYRUN'), enabled_true=config(default_enabled=True),
                     enabled_zero=config(default_enabled=0), enabled_none=config(default_enabled=None),
                     window_list=config(window=list(w)), window_missing=config(window={k: v for k, v in w.items() if k != 'timezone'}),
                     window_extra=config(window={**w, 'note': 1}), slot_echo=config(slot_jst='09:01'),
                     entry_echo=config(entry_window_s=119),
                     policy_v1=config(account_policy={'schema_version': 1}))
        for name, c in cases.items():
            with self.subTest(name):
                self.refused('fixed_config_fields_or_pair', c)

    def test_slot_and_identity(self):
        for slot in ('24:00', '9:00', '09:60', '0900'):
            with self.subTest(slot=slot):
                self.refused('slot_jst', config(slot_jst=slot, window={**config()['window'], 'slot_jst': slot}))
        for key in ('account_id', 'writer_id', 'native_run_id'):
            for bad in ('', 'a' * 81, 'a b', 'a/b', 'a.b', 'é'):
                with self.subTest(key=key, bad=bad[:5]):
                    self.refused('protected_native_identity_required', config(**{key: bad}))

    def test_fixed_limits(self):
        w = config()['window']
        cases = [config(entry_window_s=v, window={**w, 'entry_window_s': v}) for v in (0, 301, True)]
        cases += [config(window={**w, 'max_hold_s': v}) for v in (0, 121, '120')]
        cases += [config(max_hold_s=v) for v in (0, '120', 121)]
        cases += [config(max_hold_s=61, window={**w, 'max_hold_s': 60})]
        cases += [config(capital_usdt=v) for v in ('0', '-1', '500.01')]
        cases += [config(leverage=v) for v in (2, 0, '1', True, 1.0)]
        cases += [dynamic(capital_usdt='500'), dynamic(leverage=1)]
        for i, c in enumerate(cases):
            with self.subTest(i=i, cap=c['capital_usdt'], lev=repr(c['leverage']),
                              hold=repr(c['max_hold_s']), window=repr(c['window']['max_hold_s'])):
                self.refused('fixed_limits', c)
        self.assertIsNone(D.validate_config(config(max_hold_s=60, window={**w, 'max_hold_s': 60})))
        self.refused('nonfinite_number', config(capital_usdt='NaN'))

    def test_frozen_window(self):
        w = config()['window']
        one_day = {**w, 'last_date_jst': '2026-11-10', 'valid_until': '2026-11-11T00:00:00Z'}
        self.assertIsNone(D.validate_config(config(window=one_day)))
        same_instant = {**w, 'valid_from': '2026-11-10T09:00:00+09:00', 'valid_until': '2026-11-17T09:00:00+09:00'}
        self.assertIsNone(D.validate_config(config(window=same_instant)))
        for k, v in (('first_date_jst', '20261110'), ('first_date_jst', None), ('first_date_jst', '2026-11-17'),
                     ('last_date_jst', '2026-11-09'), ('timezone', 'UTC'), ('slot_utc', '00:01'),
                     ('valid_from', '2026-11-10T00:00:01Z'), ('valid_from', '2026-11-10T00:00:00'),
                     ('valid_until', '2026-11-16T23:59:59Z'), ('valid_until', '2026-11-17T00:00:01Z')):
            with self.subTest(k=k, v=v):
                self.refused('frozen_window_fields', config(window={**w, k: v}))
        # Last day before the first, with an end that matches the last day.
        self.refused('frozen_window_fields', config(window={**w, 'last_date_jst': '2026-11-09',
                                                              'valid_until': '2026-11-10T00:00:00Z'}))


class Ledger(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        os.chmod(self.dir, 0o700)

    def ledger(self, name=NAME, tables=('signals', 'order_bindings')):
        p = self.dir / name
        c = sqlite3.connect(p)
        for t in tables:
            c.execute(f'CREATE TABLE {t}(x)')
        c.commit()
        c.close()
        return p

    def open(self, db, c=None, path='FREQTRADE_NATIVE'):
        return D.Controller(db, c or config(), execution_path=path)

    def refused(self, reason, db, c=None):
        with self.assertRaisesRegex(D.Blocked, reason):
            self.open(db, c)

    def test_ledger_file_name_link_and_directory(self):
        self.refused('existing_native_control_ledger_required', self.dir / NAME)
        self.refused('mode_specific_ledger_name_required', self.ledger('entry_attempts.db'))
        db = self.ledger()
        link = self.dir / 'other' / NAME
        link.parent.mkdir(mode=0o700)
        link.symlink_to(db)
        self.refused('physical_existing_live_ledger_required', link)
        alias = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, alias, True)
        (alias / 'dir').symlink_to(self.dir)
        self.refused('physical_existing_live_ledger_required', alias / 'dir' / NAME)
        os.chmod(self.dir, 0o701)
        self.refused('owner_only_ledger_directory_required', db)
        os.chmod(self.dir, 0o700)
        ctl = self.open(db)
        self.assertEqual(oct(db.stat().st_mode & 0o777), '0o600')
        self.assertEqual(ctl.status()['state']['enabled'], False)

    def test_schema_identity_and_foreign_mode(self):
        self.refused('existing_native_guard_schema_required', self.ledger(tables=('signals',)))
        os.remove(self.dir / NAME)
        db = self.ledger()
        self.open(db)
        for k, v in (('writer_id', 'other'), ('account_id', 'OTHER'), ('mode', 'LIVE')):
            with self.subTest(k=k):
                self.refused('TEST_LIVE_or_account_ledger_identity_mismatch', db, config(**{k: v}))
        self.refused('frozen_configuration_changed', db, config(capital_usdt='400'))
        self.assertEqual(self.open(db).status()['state']['config_sha256'], self.open(db).fingerprint)
        for mode, table in (('TEST', 'intents'), ('LIVE', 'paper_state')):
            os.remove(db)
            db = self.ledger(tables=('signals', 'order_bindings', table))
            with self.subTest(mode=mode):
                self.refused('foreign_execution_ledger', db, config(mode=mode))
        os.remove(db)
        db = self.ledger(tables=('signals', 'order_bindings', 'intents'))
        self.assertEqual(self.open(db, config(mode='LIVE')).cfg['mode'], 'LIVE')

    def test_lock_file_must_be_private_and_single(self):
        db = self.ledger()
        ctl = self.open(db)
        lock = db.with_suffix(db.suffix + '.account-writer.lock')
        os.chmod(lock, 0o640)
        with self.assertRaisesRegex(D.Blocked, 'protected_account_lock_required'):
            ctl.status()
        os.chmod(lock, 0o600)
        os.link(lock, self.dir / 'second')
        with self.assertRaisesRegex(D.Blocked, 'protected_account_lock_required'):
            ctl.status()
        os.remove(self.dir / 'second')
        with ctl.locked():
            with self.assertRaises(BlockingIOError):
                ctl.status()
        self.assertFalse(ctl.status()['state']['enabled'])


class Enable(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, d, True)
        os.chmod(d, 0o700)
        c = sqlite3.connect(d / NAME)
        c.execute('CREATE TABLE signals(x)')
        c.execute('CREATE TABLE order_bindings(x)')
        c.commit()
        c.close()
        self.ctl = D.Controller(d / NAME, config(), execution_path='FREQTRADE_NATIVE')

    def ready(self, **kw):
        r = dict(mode='TEST', execution_path='freqtrade_native', config_sha256=self.ctl.fingerprint,
                 native_run_id='RUN_1', receipt_id='receipt-1', valid_until='2026-11-12T00:00:00Z')
        r.update(kw)
        return {k: v for k, v in r.items() if v is not None}

    def enable(self, now='2026-11-10T00:00:00Z', confirm=True, **kw):
        return self.ctl.enable(owner_confirm=confirm, readiness=self.ready(**kw), now=at(now))

    def test_owner_confirmation_is_the_literal_true(self):
        for confirm in (False, 1, 'yes', None):
            with self.subTest(confirm=confirm), self.assertRaisesRegex(D.Blocked, 'owner_confirmation_required'):
                self.enable(confirm=confirm)
        self.assertFalse(self.ctl.status()['state']['enabled'])

    def test_window_must_leave_a_slot(self):
        for now in ('2026-11-16T00:00:00Z', '2026-11-17T00:00:00Z'):
            with self.subTest(now=now), self.assertRaisesRegex(D.Blocked, 'frozen_daily_window_expired'):
                self.enable(now, valid_until='2026-11-18T00:00:00Z')
        self.assertEqual(self.enable('2026-11-15T23:59:59Z', valid_until='2026-11-18T00:00:00Z')['next_slot'],
                         '2026-11-16T00:00:00Z')

    def test_slot_before_the_window_starts_at_its_first_day(self):
        state = self.enable('2026-11-01T03:00:00Z')
        self.assertEqual((state['next_slot'], state['owner_receipt'], state['order_sent']),
                         ('2026-11-10T00:00:00Z', 'receipt-1', False))
        self.assertEqual(state['enabled_at'], '2026-11-01T03:00:00Z')

    def test_readiness_must_match_now(self):
        for kw in (dict(mode='LIVE'), dict(execution_path='FREQTRADE_NATIVE'), dict(config_sha256='0' * 64),
                   dict(native_run_id='RUN_2'), dict(receipt_id=''), dict(receipt_id=None),
                   dict(valid_until='2026-11-10T00:00:00Z'), dict(valid_until=None)):
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                with self.assertRaisesRegex(D.Blocked, 'owner_local_TEST_identity_required'):
                    self.enable(**kw)
        with self.assertRaisesRegex(D.Blocked, 'owner_local_TEST_identity_required'):
            self.ctl.enable(owner_confirm=True, now=at('2026-11-10T00:00:00Z'))
        self.assertEqual(self.enable(valid_until='2026-11-10T00:00:01Z')['enabled'], True)

    def test_enabled_state_is_kept_and_drawdown_halt_blocks(self):
        first = self.enable('2026-11-10T00:00:00Z')
        again = self.enable('2026-11-12T00:00:00Z', receipt_id='receipt-2', valid_until='2026-11-13T00:00:00Z')
        self.assertEqual((again['next_slot'], again['owner_receipt']), (first['next_slot'], 'receipt-1'))
        self.ctl.disable(now=at('2026-11-12T01:00:00Z'))
        with self.ctl.locked() as c:
            state = self.ctl.state(c)
            state['drawdown_halt'] = True
            self.ctl.save(c, state)
        with self.assertRaisesRegex(D.Blocked, 'drawdown_owner_review_required'):
            self.enable('2026-11-12T02:00:00Z', valid_until='2026-11-13T00:00:00Z')
        self.assertFalse(self.ctl.status()['state']['enabled'])


class ProtectedJson(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, name, body, mode=0o600):
        p = self.dir / name
        p.write_text(body)
        os.chmod(p, mode)
        return p

    def test_private_small_regular_owner_file(self):
        self.assertEqual(D.protected_json(self.write('a.json', '{"a": 1}')), {'a': 1})
        edge = self.write('edge.json', '"' + 'a' * 16382 + '"')
        self.assertEqual(len(D.protected_json(edge)), 16382)
        bad = [self.write('open.json', '{}', 0o640), self.write('big.json', '"' + 'a' * 16383 + '"')]
        link = self.dir / 'link.json'
        link.symlink_to(self.dir / 'a.json')
        through = self.dir / 'through'
        through.symlink_to(self.dir, target_is_directory=True)
        bad += [link, self.dir, through / 'a.json']
        if os.getuid() == 0:
            other = self.write('other.json', '{}')
            os.chown(other, 1, -1)
            bad.append(other)
        for p in bad:
            with self.subTest(p=p.name), self.assertRaisesRegex(D.Blocked, 'protected_owner_file_required'):
                D.protected_json(p)


if __name__ == '__main__':
    unittest.main()
