import json
import copy
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runtime.hub import evolution_sentinel as sentinel
from runtime.hub import owner_attention_gate as gate
from runtime.hub import reporting_snapshot as snapshot


FIRST = '2026-11-27T13:00:00+00:00'
LATER = '2026-11-29T13:00:00+00:00'
COVERAGE = {'subject': 'canonical_report', 'code': 'REPORT_SOURCE_COVERAGE_INCOMPLETE',
            'severity': 'ATTENTION'}
ECONOMIC = {**COVERAGE, 'code': 'REPORT_ECONOMIC_SOURCE_COVERAGE_INCOMPLETE'}
GAP_A = {'source': 'programs', 'reason': 'KNOWN_SOURCE_A_MISSING'}
GAP_B = {'source': 'workers', 'reason': 'NEW_SOURCE_B_MISSING'}


def report(gaps=None):
    gaps = [GAP_A] if gaps is None else gaps
    return {'source_watermarks': {'canonical': {'status': 'READ', 'scope_complete': True,
                                               'first_commit_at': '2026-11-28T12:00:00+00:00'}},
            'window': {'start': '2026-11-28T00:00:00+00:00'}, 'gaps': copy.deepcopy(gaps),
            'seven_dimensions': {'retrospective': {'1d': {'coverage_complete': False,
                'economic_coverage_complete': False,
                'event_gap_count': sum('task_id' in g for g in gaps if isinstance(g, dict))}}}}


def observation(issues, gaps=None):
    return {'issues': issues, 'coverage_identity': sentinel.coverage_identity(report(gaps)),
            'knowledge_gaps': copy.deepcopy([GAP_A] if gaps is None else gaps)}


def previous(issues):
    return {'issues': issues, 'fingerprint': sentinel.digest(issues),
            'last_emitted_at': FIRST, 'episode': 1, 'notification_sequence': 1,
            'notification_id': 'first-notification',
            'last_emitted_coverage_identity': sentinel.coverage_identity(report())}


class EvolutionNotifications(unittest.TestCase):
    def test_only_confirmed_unchanged_coverage_stops_repeating(self):
        for issues in ([COVERAGE], [ECONOMIC], sorted([COVERAGE, ECONOMIC],
                                                     key=lambda i: (i['subject'], i['code'], i['severity']))):
            with self.subTest(issues=issues):
                step = sentinel.transition(previous(issues), observation(issues), LATER, 'DELIVERED')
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
                step = sentinel.transition(previous([COVERAGE]), observation([COVERAGE]), LATER, status)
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
                step = sentinel.transition(previous(issues), observation(issues), LATER, 'DELIVERED')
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
                step = sentinel.transition(old, observation(issues), LATER, 'DELIVERED')
                self.assertTrue(step['emit'])
                self.assertEqual(step['reason'], reason)

    def test_pending_migration_does_not_claim_recovery(self):
        step = sentinel.transition(previous([COVERAGE]), {'issues': [], 'migration_pending': True},
                                   LATER, 'DELIVERED')
        self.assertFalse(step['emit'])
        self.assertEqual(step['reason'], 'migration_pending_no_recovery_claim')
        self.assertEqual(step['issues'], [COVERAGE])

    def test_real_gap_projection_keeps_identity_not_times_or_sequence(self):
        gap = {'task_id': 'task-a', 'reason': 'UNKNOWN_CLAIM_IDENTITY',
               'received_at': FIRST, 'committed_at': FIRST, 'commit_seq': 1}
        source = report([GAP_A, gap])
        identity = sentinel.coverage_identity(source)
        self.assertIsNotNone(identity)
        shifted = copy.deepcopy(source)
        shifted['gaps'].reverse()
        shifted['gaps'][0].update(received_at=LATER, committed_at=LATER, commit_seq=99)
        self.assertEqual(sentinel.coverage_identity(shifted), identity)
        shifted['gaps'][0]['task_id'] = 'task-b'
        self.assertNotEqual(sentinel.coverage_identity(shifted), identity)
        source['source_watermarks']['canonical']['first_commit_at'] = '2026-11-01T00:00:00+00:00'
        source['seven_dimensions']['retrospective']['1d']['coverage_complete'] = True
        self.assertIsNotNone(sentinel.coverage_identity(source))

    def test_new_gap_under_same_issue_code_keeps_old_reminder(self):
        old = previous([COVERAGE])
        step = sentinel.transition(old, observation([COVERAGE], [GAP_A, GAP_B]), LATER, 'DELIVERED')
        self.assertTrue(step['emit'])
        self.assertEqual(step['reason'], 'persistent_issue_reminder')
        self.assertEqual(step['fingerprint'], old['fingerprint'])

    def test_original_project_events_new_task_gap_is_not_silenced(self):
        def rows(task, at, seq):
            return [{'ledger': 'tasks.jsonl', 'task_id': task, 'task_type': 'freqtrade_min_backtest',
                     'status': 'completed'},
                    {'ledger': 'results.jsonl', 'task_id': task, 'development_binding': True,
                     'run_end': at, 'timestamp': at, 'committed_at': at, 'commit_seq': seq,
                     'run_id': 'run-' + task, 'attested': 0, 'canonical_claim_id': 'claim-' + task}]
        old_rows = rows('task-A', '2026-11-26T12:00:00+00:00', 1)
        old_gaps = snapshot.project_events(old_rows)[2]
        all_gaps = snapshot.project_events(old_rows + rows('task-B', '2026-11-28T12:00:00+00:00', 2))[2]
        new_start = snapshot.stamp('2026-11-27T22:00:00+00:00')
        new_gaps = [g for g in all_gaps if not g.get('received_at') or snapshot.stamp(g['received_at']) >= new_start]
        self.assertEqual([g['task_id'] for g in old_gaps], ['task-A'])
        self.assertEqual([g['task_id'] for g in new_gaps], ['task-B'])
        identities = []
        for gaps in (old_gaps, new_gaps):
            value = report(gaps)
            value['source_watermarks']['canonical']['first_commit_at'] = '2026-11-01T00:00:00+00:00'
            value['seven_dimensions']['retrospective']['1d']['coverage_complete'] = True
            identities.append(sentinel.coverage_identity(value))
        self.assertIsNotNone(identities[0])
        self.assertIsNotNone(identities[1])
        self.assertNotEqual(*identities)
        old = {**previous([ECONOMIC]), 'last_emitted_coverage_identity': identities[0]}
        payload = {'issues': [ECONOMIC], 'knowledge_gaps': new_gaps, 'coverage_identity': identities[1]}
        step = sentinel.transition(old, payload, LATER, 'DELIVERED')
        self.assertTrue(step['emit'])
        self.assertEqual(step['reason'], 'persistent_issue_reminder')

    def test_unknown_gap_enumeration_cannot_suppress(self):
        invalid = []
        for gaps in (None, ['KNOWN_SOURCE_A_MISSING'], [{'source': 'programs', 'reason': 'UNKNOWN'}],
                     [{'task_id': None, 'reason': 'UNKNOWN_RUN_END_OR_IDENTITY',
                       'received_at': FIRST, 'committed_at': FIRST}],
                     [{**GAP_A, 'extra_unknown_identity': 'new-source'}]):
            value = report()
            value['gaps'] = gaps
            invalid.append(value)
        missing = report()
        del missing['source_watermarks']['canonical']['first_commit_at']
        invalid.append(missing)
        unlinked = report()
        unlinked['source_watermarks']['canonical'].update(scope_complete=False, unlinked_result_commit_count=2)
        invalid.append(unlinked)
        hidden = report([])
        hidden['source_watermarks']['canonical']['first_commit_at'] = '2026-11-01T00:00:00+00:00'
        invalid.append(hidden)  # Declared coverage failure has no known cause.
        incomplete = report()
        incomplete['seven_dimensions']['retrospective']['1d']['event_gap_count'] = 1
        invalid.append(incomplete)
        for value in invalid:
            with self.subTest(report=value):
                self.assertIsNone(sentinel.coverage_identity(value))
                step = sentinel.transition(previous([COVERAGE]),
                    {'issues': [COVERAGE], 'coverage_identity': sentinel.coverage_identity(value)}, LATER, 'DELIVERED')
                self.assertTrue(step['emit'])
                self.assertEqual(step['reason'], 'persistent_issue_reminder')

    def test_old_state_without_notified_binding_keeps_old_reminder(self):
        old = previous([COVERAGE])
        del old['last_emitted_coverage_identity']
        step = sentinel.transition(old, observation([COVERAGE]), LATER, 'DELIVERED')
        self.assertTrue(step['emit'])
        self.assertEqual(step['reason'], 'persistent_issue_reminder')

    def test_empty_gap_list_needs_an_explicit_coverage_cause(self):
        explained = report([])
        self.assertIsNotNone(sentinel.coverage_identity(explained))
        explained['source_watermarks']['canonical']['first_commit_at'] = '2026-11-01T00:00:00+00:00'
        self.assertIsNone(sentinel.coverage_identity(explained))

    def test_actual_canonical_origin_change_is_a_different_gap(self):
        initial = report([])
        changed = copy.deepcopy(initial)
        changed['source_watermarks']['canonical']['first_commit_at'] = '2026-11-28T13:00:00+00:00'
        old = {**previous([COVERAGE]), 'last_emitted_coverage_identity': sentinel.coverage_identity(initial)}
        payload = {'issues': [COVERAGE], 'coverage_identity': sentinel.coverage_identity(changed)}
        self.assertNotEqual(old['last_emitted_coverage_identity'], payload['coverage_identity'])
        step = sentinel.transition(old, payload, LATER, 'DELIVERED')
        self.assertTrue(step['emit'])
        self.assertEqual(step['reason'], 'persistent_issue_reminder')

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
                    patch.object(sentinel, 'current_execution', side_effect=['native-first', 'native-second']):
                payload = {'schema_version': sentinel.SCHEMA, 'observed_at': FIRST,
                           'report_id': 'qf-daily-20261127-bj0600', **observation([COVERAGE])}
                first = {}
                self.assertTrue(sentinel.should_deliver(payload, gate, first))
                # A pre-reminder observation must not rewrite what was notified.
                early = {**payload, **observation([COVERAGE], [GAP_A, GAP_B])}
                clock.return_value = (datetime.fromisoformat(FIRST) + timedelta(hours=12)).isoformat()
                early['observed_at'] = clock.return_value
                self.assertFalse(sentinel.should_deliver(early, gate, {}))
                state = json.loads(gate.STATE.read_text())['observations'][sentinel.KEY]
                self.assertNotEqual(state['last_emitted_coverage_identity'], early['coverage_identity'])
                clock.return_value = LATER
                payload.update(observed_at=LATER, report_id='qf-daily-20261129-bj0600')
                repeat = {}
                self.assertFalse(sentinel.should_deliver(payload, gate, repeat))
                state = json.loads(gate.STATE.read_text())['observations'][sentinel.KEY]
                rows = [json.loads(line) for line in gate.LEDGER.read_text().splitlines()]
                self.assertEqual(len(rows), 3)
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
                self.assertEqual(state['last_emitted_coverage_identity'], payload['coverage_identity'])
                self.assertEqual((state['observation_count'], state['suppressed_count']), (3, 2))
                self.assertEqual(db.read_bytes(), native_before)
                # The extra gap is present again after the original 48h limit.
                payload.update(observation([COVERAGE], [GAP_A, GAP_B]))
                changed_at = datetime.fromisoformat(LATER) + timedelta(hours=12)
                clock.return_value = changed_at.isoformat()
                payload['observed_at'] = clock.return_value
                changed = {}
                self.assertTrue(sentinel.should_deliver(payload, gate, changed))
                state = json.loads(gate.STATE.read_text())['observations'][sentinel.KEY]
                self.assertEqual(state['last_emitted_coverage_identity'], payload['coverage_identity'])
                self.assertEqual(state['native_execution_id'], 'native-second')
                clock.return_value = (changed_at + timedelta(hours=48)).isoformat()
                payload['observed_at'] = clock.return_value
                unconfirmed = {}
                self.assertFalse(sentinel.should_deliver(payload, gate, unconfirmed))
                self.assertEqual(unconfirmed['reason'], 'unconfirmed_delivery_no_blind_repeat')
                with sqlite3.connect(db) as conn:
                    conn.execute("INSERT INTO deliveries VALUES ('native-second', 'delivered')")
                confirmed = {}
                self.assertFalse(sentinel.should_deliver(payload, gate, confirmed))
                self.assertEqual(confirmed['reason'], 'unchanged_coverage_internal')


if __name__ == '__main__':
    unittest.main()
