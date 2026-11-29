import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runtime.hub import evolution_sentinel as sentinel
from runtime.hub import owner_attention_gate as gate


FIRST = '2026-11-27T13:00:00+00:00'
LATER = '2026-11-29T13:00:00+00:00'
COVERAGE = {'subject': 'canonical_report', 'code': 'REPORT_SOURCE_COVERAGE_INCOMPLETE',
            'severity': 'ATTENTION'}
ECONOMIC = {**COVERAGE, 'code': 'REPORT_ECONOMIC_SOURCE_COVERAGE_INCOMPLETE'}


def previous(issues):
    return {'issues': issues, 'fingerprint': sentinel.digest(issues),
            'last_emitted_at': FIRST, 'episode': 1, 'notification_sequence': 1,
            'notification_id': 'first-notification'}


class EvolutionNotifications(unittest.TestCase):
    def test_only_confirmed_unchanged_coverage_stops_repeating(self):
        for issues in ([COVERAGE], [ECONOMIC], sorted([COVERAGE, ECONOMIC],
                                                     key=lambda i: (i['subject'], i['code'], i['severity']))):
            with self.subTest(issues=issues):
                step = sentinel.transition(previous(issues), {'issues': issues}, LATER, 'DELIVERED')
                self.assertFalse(step['emit'])
                self.assertEqual(step['reason'], 'unchanged_coverage_internal')
                self.assertEqual(step['issues'], issues)
                self.assertEqual(step['notification_id'], 'first-notification')
                self.assertEqual(step['notification_sequence'], 1)

    def test_failed_or_unconfirmed_delivery_is_not_treated_as_delivered(self):
        for status in ('FAILED', 'UNKNOWN', 'PENDING', 'SENDING', 'DELIVERY_ERROR',
                       'UNKNOWN_NO_NATIVE_EXECUTION_BINDING', 'UNKNOWN_NO_DELIVERY_RECORD',
                       'UNKNOWN_NATIVE_STORE'):
            with self.subTest(status=status):
                step = sentinel.transition(previous([COVERAGE]), {'issues': [COVERAGE]}, LATER, status)
                self.assertFalse(step['emit'])
                self.assertEqual(step['reason'], 'unconfirmed_delivery_no_blind_repeat')
                self.assertEqual(step['notification_id'], 'first-notification')

    def test_errors_and_other_attention_keep_the_existing_reminder(self):
        for issue in ({**COVERAGE, 'severity': 'ERROR'},
                      {**COVERAGE, 'code': 'REPORT_CANONICAL_SOURCE_UNAVAILABLE', 'severity': 'ERROR'},
                      {**COVERAGE, 'code': 'DELIVERY_ERROR', 'severity': 'ERROR'},
                      {**COVERAGE, 'subject': 'other_consumer'},
                      {**COVERAGE, 'code': 'UNCLASSIFIED_ATTENTION'}):
            issues = sorted([COVERAGE, issue], key=lambda i: (i['subject'], i['code'], i['severity']))
            with self.subTest(issue=issue):
                step = sentinel.transition(previous(issues), {'issues': issues}, LATER, 'DELIVERED')
                self.assertTrue(step['emit'])
                self.assertEqual(step['reason'], 'persistent_issue_reminder')

    def test_first_changed_recovered_and_recurrent_events_still_notify(self):
        for old, issues, reason in (
            ({}, [COVERAGE], 'first_attention'),
            (previous([COVERAGE]), [ECONOMIC], 'material_issue_changed'),
            (previous([COVERAGE]), [{**COVERAGE, 'severity': 'ERROR'}], 'material_issue_changed'),
            (previous([COVERAGE]), [], 'recovery_to_normal'),
            (previous([]), [COVERAGE], 'recurrence'),
        ):
            with self.subTest(reason=reason):
                step = sentinel.transition(old, {'issues': issues}, LATER, 'DELIVERED')
                self.assertTrue(step['emit'])
                self.assertEqual(step['reason'], reason)

    def test_pending_migration_does_not_claim_recovery(self):
        step = sentinel.transition(previous([COVERAGE]), {'issues': [], 'migration_pending': True},
                                   LATER, 'DELIVERED')
        self.assertFalse(step['emit'])
        self.assertEqual(step['reason'], 'migration_pending_no_recovery_claim')
        self.assertEqual(step['issues'], [COVERAGE])

    def test_quiet_repeat_persists_fault_and_keeps_native_receipt(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            cron = root / '09_configs/hermes/cron'
            cron.mkdir(parents=True)
            db = cron / 'deliveries.db'
            with sqlite3.connect(db) as conn:
                conn.execute('CREATE TABLE deliveries (execution_id TEXT, status TEXT)')
                conn.execute('CREATE TABLE delivery_tombstones (execution_id TEXT, terminal_status TEXT)')
                conn.execute("INSERT INTO delivery_tombstones VALUES ('native-first', 'delivered')")
            native_before = db.read_bytes()
            with patch.multiple(gate, ROOT=root, LOCK=root / 'lock',
                                STATE=root / 'state.json', LEDGER=root / 'delivery.jsonl'), \
                    patch.object(gate, 'now_iso', return_value=FIRST) as clock, \
                    patch.object(sentinel, 'current_execution', return_value='native-first'):
                payload = {'schema_version': sentinel.SCHEMA, 'observed_at': FIRST,
                           'report_id': 'qf-daily-20261127-bj0600', 'issues': [COVERAGE]}
                first = {}
                self.assertTrue(sentinel.should_deliver(payload, gate, first))
                clock.return_value = LATER
                payload.update(observed_at=LATER, report_id='qf-daily-20261129-bj0600')
                repeat = {}
                self.assertFalse(sentinel.should_deliver(payload, gate, repeat))
                state = json.loads(gate.STATE.read_text())['observations'][sentinel.KEY]
                rows = [json.loads(line) for line in gate.LEDGER.read_text().splitlines()]
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[-1]['action'], 'SUPPRESS')
                self.assertEqual(rows[-1]['handling'], 'unchanged_coverage_internal')
                self.assertEqual(rows[-1]['monitor'], payload)
                self.assertEqual(rows[-1]['prior_native_delivery_status'], 'DELIVERED')
                self.assertFalse(rows[-1]['owner_action_required'])
                self.assertTrue(rows[-1]['monitoring_preserved'])
                self.assertEqual(state['issues'], [COVERAGE])
                self.assertEqual(state['severity'], 'ATTENTION')
                self.assertEqual(state['last_emitted_at'], FIRST)
                self.assertEqual(state['native_execution_id'], 'native-first')
                self.assertEqual(state['notification_id'], first['notification_id'])
                self.assertEqual((state['observation_count'], state['suppressed_count']), (2, 1))
                self.assertEqual(db.read_bytes(), native_before)


if __name__ == '__main__':
    unittest.main()
