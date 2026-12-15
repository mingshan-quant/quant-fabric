"""The LIVE switch follows the run that the rotation selected.

After a rotation selects the next package, sync_live_selection rewrites the
live switch to name that package and run, under the controller's lock, and
hands the same switch to the worker. Every rotation test patches this function
out, so its own checks never ran: nothing happens outside LIVE, the selected
run must be in the ledger, and the switch must already be managing the source
commit that the selected run was built from. A fake controller and a temporary
SQLite ledger stand in for the live host. No key, network or order.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import executor.native_test_rotation as T
import executor.freqtrade_native_supervisor as N
import executor.live_ctl as C
import executor.account_native_client as A
from producer.contract_v1 import ContractError


DIGEST = 'b' * 64
COMMIT = 'c' * 40


class FakeController:
    def __init__(self, log, switch):
        self.log, self.value, self.switch = log, switch, Path('/fake/live_switch.json')
        self.locked = False
        log.append('construct')

    @contextmanager
    def lock(self):
        self.locked = True
        self.log.append('lock')
        try:
            yield
        finally:
            self.locked = False
            self.log.append('unlock')

    def state(self):
        self.log.append(('state', self.locked))
        return dict(self.value)

    def worker_switch(self, value):
        self.log.append(('worker', self.locked, value))


class LiveSelectionSync(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.ledger = Path(directory.name) / 'consumer.sqlite3'
        with sqlite3.connect(self.ledger) as c:
            c.execute('CREATE TABLE runs(digest,run_id,status,record)')
            c.execute('INSERT INTO runs VALUES (?,?,?,?)', (DIGEST, 'run-b', 'SELECTED', json.dumps(
                {'run_id': 'run-b', 'account_gate_scope': {'source_commit': COMMIT}})))
        self.consumer = SimpleNamespace(connect=self.connect)
        self.log = []
        self.switch = {'schema_version': 1, 'enabled': True, 'manage_existing': True, 'source_commit': COMMIT,
                       'package_sha256': 'a' * 64, 'run_id': 'run-a'}
        for target, name, value in ((C, 'Controller', lambda: FakeController(self.log, self.switch)),
                                    (A, 'atomic', self.write),
                                    (N, 'EXECUTION_ENVIRONMENT', 'LIVE')):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.ledger)
        try:
            self.log.append('read')
            yield c
        finally:
            c.close()

    def write(self, path, value):
        self.log.append(('write', str(path), dict(value)))

    def refused(self, why):
        with self.assertRaises(ContractError) as caught:
            T.sync_live_selection(self.consumer, DIGEST)
        self.assertEqual(str(caught.exception), 'native_rotation_' + why)
        self.assertFalse([e for e in self.log if e[0] in ('write', 'worker')])

    def test_switch_names_the_selected_run_and_reaches_the_worker_under_the_lock(self):
        T.sync_live_selection(self.consumer, DIGEST)
        expected = dict(self.switch, package_sha256=DIGEST, run_id='run-b')
        self.assertEqual(self.log, ['construct', 'lock', 'read', ('state', True),
                                    ('write', '/fake/live_switch.json', expected), ('worker', True, expected),
                                    'unlock'])

    def test_nothing_happens_outside_live(self):
        for environment in ('TEST', 'DRYRUN', None):
            with self.subTest(environment=environment), patch.object(N, 'EXECUTION_ENVIRONMENT', environment):
                self.assertIsNone(T.sync_live_selection(self.consumer, DIGEST))
                self.assertEqual(self.log, [])

    def test_selected_run_must_be_in_the_ledger(self):
        with self.assertRaises(ContractError) as caught:
            T.sync_live_selection(self.consumer, 'd' * 64)
        self.assertEqual(str(caught.exception), 'native_rotation_live_selected_record_missing')
        self.assertEqual(self.log, ['construct', 'lock', 'read', 'unlock'])

    def test_switch_must_already_manage_the_selected_source_commit(self):
        cases = {
            'not managing': dict(manage_existing=False),
            'other commit': dict(source_commit='e' * 40),
            'no commit': dict(source_commit=None),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.log.clear()
                self.switch.update(change)
                try:
                    self.refused('live_rotation_source')
                finally:
                    self.switch.update(manage_existing=True, source_commit=COMMIT)

    def test_switch_without_a_commit_key_is_refused(self):
        del self.switch['source_commit']
        self.refused('live_rotation_source')


if __name__ == '__main__':
    unittest.main()
