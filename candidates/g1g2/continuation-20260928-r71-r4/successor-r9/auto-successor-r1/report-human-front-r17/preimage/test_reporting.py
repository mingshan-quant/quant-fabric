import copy
import contextlib
import hashlib
import io
import os
import platform
import shlex
import subprocess
import json
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import operating_report as report
import reporting_snapshot as provider

BASE = Path(__file__).resolve().parent
END = provider.stamp('2026-09-09T22:00:00Z')


def event(at, receipt=None, key='run-a', commit=1, kind='research_run'):
    return {'event_id': key, 'identity': {'task_id': 'task-'+key, 'claim_id': 'claim-'+key, 'run_id': key},
            'kind': kind, 'event_time': provider.iso(at), 'received_at': provider.iso(receipt or at),
            'committed_at': provider.iso(receipt or at), 'commit_seq': commit,
            'payload_sha256': str(commit)*64, 'scope': {'research_program': 'plan-v9', 'worker': '109', 'engine': '2026.8'},
            'sample_period': '20260401-20260701', 'economic_level': 'DEVELOPMENT_ONLY',
            'economic': {'trades': 7, 'net_usdt': '14.24182361', 'stress_net_usdt': '13.56993171', 'status': 'VALID'}}


def snapshot(events=None, complete=True, observed=None):
    return {'report_id': provider.report_id(END), 'window': provider.window_for(END),
            'schema_version': provider.SCHEMA, 'source_observed_at': provider.iso(observed or END+timedelta(hours=6)),
            'source_identity': 'a'*64, 'source_watermarks': {}, 'coverage_complete': complete,
            'events': events or [], 'current_state': {'observed_at': provider.iso(END+timedelta(hours=5)),
                'programs': [], 'active_tasks': [], 'programs_source_at': '2026-09-08T00:00:00Z'},
            'identities': {'root': {'version': 'V9'}, 'report_schema': provider.SCHEMA}, 'gaps': []}


class PureTests(unittest.TestCase):
    def project(self, data, at=END):
        return report.project_report(data, as_of=at, generated_at=END+timedelta(hours=6))

    def test_exact_utc_window(self):
        window = provider.window_for('2026-09-10T06:00:00+08:00')
        self.assertEqual(window['start'], '2026-09-08T22:00:00+00:00')
        self.assertEqual(window['end'], '2026-09-09T22:00:00+00:00')

    def test_half_open_boundaries(self):
        for offset, included in [(-86401, False), (-86400, True), (-1, True), (0, False), (1, False)]:
            with self.subTest(offset=offset):
                result = self.project(snapshot([event(END+timedelta(seconds=offset))]))
                self.assertEqual(bool(result['changes']), included)

    def test_before_six_is_previous_report(self):
        self.assertEqual(provider.report_id(provider.window_for(END-timedelta(seconds=1))['end']), 'qf-daily-20260909-bj0600')

    def test_event_at_six_belongs_to_next_report(self):
        self.assertEqual(report.event_report_id(END), 'qf-daily-20260911-bj0600')

    def test_naive_times_rejected(self):
        with self.assertRaises(ValueError):
            provider.stamp('2026-09-10T06:00:00')

    def test_bad_cutoff_rejected(self):
        with self.assertRaises(ValueError):
            provider.report_id(END+timedelta(minutes=5))

    def test_history_sample_does_not_set_event_time(self):
        result = self.project(snapshot([event(END-timedelta(hours=3))]))
        self.assertEqual(result['metrics']['economic_runs']['value'], 1)
        self.assertEqual(result['changes'][0]['sample_period'], '20260401-20260701')

    def test_late_result_same_report_revision(self):
        data = snapshot([event(END-timedelta(seconds=1), END+timedelta(minutes=3))])
        first = self.project(data)
        second = self.project(data, END+timedelta(minutes=4))
        self.assertEqual(first['changes'], [])
        self.assertEqual(len(second['changes']), 1)
        self.assertTrue(second['changes'][0]['late'])
        self.assertEqual(first['report_id'], second['report_id'])

    def test_commit_after_seal_not_available_at_seal(self):
        value = event(END-timedelta(seconds=2), END-timedelta(seconds=1))
        value['committed_at'] = provider.iso(END+timedelta(seconds=1))
        self.assertEqual(self.project(snapshot([value]))['changes'], [])

    def test_old_window_correction_not_new_execution(self):
        value = event(END-timedelta(days=2), END-timedelta(hours=1))
        result = self.project(snapshot([value]))
        self.assertEqual(result['metrics']['economic_runs']['value'], 0)
        self.assertEqual(len(result['corrections']), 1)
        self.assertNotEqual(result['corrections'][0]['target_report_id'], result['report_id'])

    def test_revision_replaces_same_run_without_double_count(self):
        a = event(END-timedelta(hours=2), commit=1)
        b = event(END-timedelta(hours=2), END-timedelta(hours=1), commit=2)
        b['economic']['net_usdt'] = '-1.00'
        value = self.project(snapshot([a, b]))
        self.assertEqual(value['metrics']['economic_runs']['value'], 1)
        self.assertEqual(value['changes'][0]['economic']['net_usdt'], '-1.00')
        self.assertEqual(value['changes'][0]['correction_of_payload_sha256'], a['payload_sha256'])

    def test_receipt_duplicate_not_double_count(self):
        value = event(END-timedelta(seconds=1))
        self.assertEqual(self.project(snapshot([value, value]))['metrics']['economic_runs']['value'], 1)

    def test_missing_not_zero(self):
        value = self.project(snapshot(complete=False))
        self.assertIsNone(value['metrics']['economic_runs']['value'])
        self.assertIn('UNKNOWN', report.render_markdown(value))

    def test_idle_complete_is_zero_without_fault(self):
        value = self.project(snapshot())
        self.assertEqual(value['metrics']['economic_runs']['value'], 0)
        self.assertIn('不据此推断工蜂故障', report.render_markdown(value))

    def test_acceptance_and_account_scope_remain_unknown(self):
        value = self.project(snapshot([event(END-timedelta(seconds=1))]))
        self.assertIsNone(value['metrics']['independently_accepted']['value'])
        self.assertIsNone(value['metrics']['account_profit_usdt']['value'])

    def test_fresh_generation_does_not_refresh_cached_state(self):
        value = self.project(snapshot())
        self.assertEqual(value['current_state']['programs_source_at'], '2026-09-08T00:00:00Z')

    def test_version_names_are_separate(self):
        value = self.project(snapshot([event(END-timedelta(seconds=1))]))
        self.assertEqual(value['identities']['root']['version'], 'V9')
        self.assertEqual(value['changes'][0]['scope']['engine'], '2026.8')
        self.assertIn('交付 R3', report.render_markdown(value))

    def test_pure_no_input_mutation(self):
        data = snapshot([event(END-timedelta(seconds=1))])
        before = copy.deepcopy(data)
        self.project(data)
        self.assertEqual(data, before)

    def test_pending_not_executing(self):
        data = snapshot()
        data['current_state']['active_tasks'] = [{'task_id': 't', 'status': 'pending', 'status_at': provider.iso(END)}]
        self.assertIn('已登记，待领取', report.render_markdown(self.project(data)))

    def test_claim_without_time_not_claimed(self):
        data = snapshot()
        data['current_state']['active_tasks'] = [{'task_id': 't', 'status': 'claimed', 'status_at': 'UNKNOWN'}]
        self.assertIn('状态回执缺失', report.render_markdown(self.project(data)))

    def test_named_consumer_and_session_upload_not_proof(self):
        data = snapshot()
        data['current_state']['programs'] = [{'status': 'BUDGET_COMPLETE', 'next_consumer': 'Hermes governance'}]
        text = report.render_markdown(self.project(data))
        self.assertIn('消费者名称不证明治理已运行', text)
        self.assertIn('下一计划未见绑定的 Admission/执行回执', text)
        self.assertIn('通知 ACK 不等于 Acceptance', text)
        self.assertIn('当前会话上传不代证 Hub 后台授权', text)

    def test_incomplete_acceptance_trends_prevent_overall_complete(self):
        value = self.project(snapshot(complete=True))
        self.assertEqual(value['status'], 'PARTIAL')
        self.assertIn('FORMAL_ACCEPTED_AT_NOT_INTEGRATED', value['implementation_gaps'])

    def test_persistent_failure_counts_survive_fresh_quiet_report(self):
        data = snapshot()
        data['current_state']['owner_delivery_failures'] = {'status': 'OK', 'counts_complete': True,
            'counts': {'failed': 2, 'unknown': 1, 'unresolved_total': 3}, 'records': []}
        first = report.render_markdown(self.project(data))
        data['current_state']['latest_job_status'] = 'quiet'
        second = report.render_markdown(self.project(data))
        self.assertIn('失败 2、结果未知 1', first)
        self.assertIn('失败 2、结果未知 1', second)

    def test_missing_queue_reader_renders_unknown_not_zero(self):
        self.assertIn('通知失败/未知回执：UNKNOWN', report.render_markdown(self.project(snapshot())))


class StorageFixture:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=BASE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = snapshot([event(END-timedelta(seconds=1))])

    def generate(self, **kw):
        return report.generate(self.root, end=END, now=END+timedelta(minutes=1), collector=lambda *a, **k: self.data, **kw)


class PreviousWindowTests(StorageFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.data['source_watermarks'] = {'canonical': {'status': 'READ', 'authorized_task_ids': ['fixture-development']}}
        self.next_end = END+timedelta(days=1)
        self.calls = []

    def collect(self, root, *, window_end, observed_at):
        self.calls.append(provider.iso(window_end))
        data = copy.deepcopy(self.data)
        data.update(report_id=provider.report_id(window_end), window=provider.window_for(window_end),
                    source_observed_at=provider.iso(observed_at), source_identity='b'*64)
        data['current_state']['observed_at'] = provider.iso(observed_at)
        return data

    def check_previous(self, collector=None):
        return report.revise_previous_window(self.root, current_end=self.next_end,
                                             now=self.next_end+timedelta(seconds=10), collector=collector or self.collect)

    def test_late_fact_same_id_revision_no_send_or_compat_overwrite(self):
        with patch.object(report, 'FIRST_ACTIVE_END', provider.iso(END)):
            before = self.generate()
            folder = report.directory(self.root, END)
            original = {name: (folder/name).read_bytes() for name in ['seal.json', 'revisions/0001.json', 'revisions/0001.md']}
            legacy = self.root/'04_reports/daily_report_20260910.md'
            legacy_bytes = legacy.read_bytes()
            delivery_bytes = provider.json_bytes({'report_id': before['report_id'], 'status': 'SENT', 'synthetic_fixture': True})
            (folder/'delivery.json').write_bytes(delivery_bytes)
            self.data['events'].append(event(END-timedelta(seconds=2), END+timedelta(minutes=2), key='late-run', commit=2))
            with patch.object(report, 'run_delivery', side_effect=AssertionError('no delivery allowed')):
                receipt = self.check_previous()
            after = report.read_ready(folder, END)[0]
            self.assertEqual(receipt['status'], 'CHECKED')
            self.assertEqual(receipt['revision'], 2)
            self.assertEqual(after['report_id'], before['report_id'])
            self.assertEqual(after['revision_trigger'], 'EXISTING_NEXT_0600_GENERATOR')
            self.assertEqual(after['metrics']['economic_runs']['value'], 2)
            self.assertFalse(after['notification_required'])
            self.assertEqual((folder/'delivery.json').read_bytes(), delivery_bytes)
            self.assertEqual(legacy.read_bytes(), legacy_bytes)
            for name, raw in original.items():
                self.assertEqual((folder/name).read_bytes(), raw)
            self.assertEqual(self.calls, [provider.iso(END)])

    def test_repeated_hook_and_current_state_churn_are_noop(self):
        self.generate()
        folder = report.directory(self.root, END)
        before = (folder/'current.json').read_bytes()
        self.data['current_state']['programs_source_at'] = provider.iso(self.next_end)
        self.data['source_identity'] = 'c'*64
        for _ in range(2):
            self.assertEqual(self.check_previous()['revision'], 1)
        self.assertEqual((folder/'current.json').read_bytes(), before)
        self.assertFalse((folder/'revisions/0002.json').exists())

    def test_current_window_event_does_not_revise_previous(self):
        self.generate()
        self.data['events'].append(event(END+timedelta(hours=2), key='current-run', commit=2))
        self.assertEqual(self.check_previous()['revision'], 1)

    def test_old_late_fact_not_counted_as_current_economic_execution(self):
        self.generate()
        self.data['events'].append(event(END-timedelta(seconds=2), END+timedelta(minutes=2), key='late-run', commit=2))
        current = report.generate(self.root, end=self.next_end, now=self.next_end, collector=self.collect)
        self.assertEqual(current['metrics']['economic_runs']['value'], 0)
        self.assertEqual(len(current['corrections']), 1)
        self.assertEqual(self.check_previous()['revision'], 2)
        self.assertEqual(report.read_ready(report.directory(self.root, self.next_end), self.next_end)[0]['revision'], 1)

    def test_changed_cost_revises_same_execution_not_an_extra_run(self):
        self.generate()
        changed = copy.deepcopy(self.data['events'][0])
        changed.update(received_at=provider.iso(END+timedelta(hours=1)), committed_at=provider.iso(END+timedelta(hours=1)),
                       commit_seq=2, payload_sha256='2'*64)
        changed['economic']['net_usdt'] = '-1.25'
        self.data['events'].append(changed)
        self.assertEqual(self.check_previous()['revision'], 2)
        updated = report.read_ready(report.directory(self.root, END), END)[0]
        self.assertEqual(updated['metrics']['economic_runs']['value'], 1)
        self.assertEqual(updated['changes'][0]['economic']['net_usdt'], '-1.25')

    def test_missing_previous_pair_never_creates_report_or_collects(self):
        result = self.check_previous(lambda *a, **kw: self.fail('unexpected collection'))
        self.assertEqual(result['status'], 'NOT_READY')
        self.assertFalse(report.directory(self.root, END).exists())

    def test_source_unknown_or_scope_drift_preserves_previous(self):
        self.generate()
        folder = report.directory(self.root, END)
        before = (folder/'current.json').read_bytes()
        self.data['source_watermarks']['canonical']['status'] = 'UNKNOWN'
        self.assertEqual(self.check_previous()['status'], 'UNKNOWN')
        self.data['source_watermarks']['canonical'].update(status='READ', authorized_task_ids=[])
        self.assertEqual(self.check_previous()['status'], 'UNKNOWN')
        self.assertEqual((folder/'current.json').read_bytes(), before)

    def test_previous_source_exception_does_not_fail_current_report(self):
        self.generate()
        def fail(*a, **kw):
            raise RuntimeError('synthetic optional read failure')
        self.assertEqual(self.check_previous(fail)['status'], 'UNKNOWN')
        self.assertIsNotNone(report.read_ready(report.directory(self.root, END), END))

    def test_existing_main_runs_hook_after_current_publish(self):
        order = []
        def publish(*args, **kwargs):
            order.append('publish')
            return {'window': provider.window_for(self.next_end)}
        def hook(*args, **kwargs):
            order.append('previous-window')
            self.assertEqual(kwargs['current_end'], provider.iso(self.next_end))
        with patch.object(report, 'generate', side_effect=publish), patch.object(report, 'revise_previous_window', side_effect=hook):
            self.assertEqual(report.main(['generate', '--root', str(self.root)]), 0)
        self.assertEqual(order, ['publish', 'previous-window'])

    def test_main_entrypoint_local_end_to_end_preserves_current_and_revises_previous(self):
        self.generate()
        self.data['events'].append(event(END-timedelta(seconds=2), END+timedelta(minutes=2), key='late-run', commit=2))
        real_generate = report.generate
        def generate_with_fixture(root, **kwargs):
            kwargs.update(now=self.next_end+timedelta(seconds=10), collector=self.collect)
            return real_generate(root, **kwargs)
        with patch.object(report, 'generate', side_effect=generate_with_fixture), patch.object(
                report, 'run_delivery', side_effect=AssertionError('producer cannot send')):
            self.assertEqual(report.main(['generate', '--root', str(self.root)]), 0)
        previous = report.read_ready(report.directory(self.root, END), END)[0]
        current_folder = report.directory(self.root, self.next_end)
        current = report.read_ready(current_folder, self.next_end)[0]
        receipt = json.loads((current_folder/'previous_window_revision.json').read_bytes())
        self.assertEqual(previous['revision'], 2)
        self.assertEqual(current['revision'], 1)
        self.assertEqual(current['metrics']['economic_runs']['value'], 0)
        self.assertEqual(receipt['target_report_id'], previous['report_id'])
        self.assertEqual(self.calls, [provider.iso(self.next_end), provider.iso(END)])
        self.assertFalse(receipt['natural_schedule_proven'])

    def test_explicit_history_or_revise_does_not_chain_other_windows(self):
        with patch.object(report, 'generate', return_value={'window': provider.window_for(END)}), patch.object(
                report, 'revise_previous_window', side_effect=AssertionError('no recursive hook')):
            report.main(['generate', '--root', str(self.root), '--window-end', provider.iso(END)])
            report.main(['generate', '--root', str(self.root), '--revise'])


class StorageTests(StorageFixture, unittest.TestCase):
    def test_json_markdown_same_identity(self):
        value = self.generate()
        ready = report.read_ready(report.directory(self.root, END), END)
        self.assertEqual(ready[0], value)
        self.assertIn(value['report_id'], ready[1].decode())

    def test_restart_does_not_recount_or_regenerate(self):
        self.generate()
        value = report.generate(self.root, end=END, now=END+timedelta(minutes=7),
                                collector=lambda *a, **kw: self.fail('recount'))
        self.assertEqual(value['revision'], 1)

    def test_seal_immutable_across_revision(self):
        self.generate()
        folder = report.directory(self.root, END)
        seal = (folder/'seal.json').read_bytes()
        value = self.generate(revise=True)
        self.assertEqual(value['revision'], 2)
        self.assertEqual((folder/'seal.json').read_bytes(), seal)
        self.assertTrue((folder/'revisions/0001.json').exists())

    def test_future_seal_rejected(self):
        with self.assertRaises(ValueError):
            report.generate(self.root, end=END, now=END-timedelta(seconds=1))

    def test_late_recovery_is_honest(self):
        value = self.generate()
        self.assertEqual(value['seal']['schedule_lag_seconds'], 60)
        self.assertEqual(value['as_of'], provider.iso(END))

    def test_partial_publication_is_not_ready(self):
        self.generate()
        folder = report.directory(self.root, END)
        (folder/'revisions/0001.md').unlink()
        self.assertIsNone(report.read_ready(folder, END))

    def test_touched_old_cache_rejected(self):
        self.generate()
        folder = report.directory(self.root, END)
        (folder/'revisions/0001.md').write_text('old report touched today')
        self.assertIsNone(report.read_ready(folder, END))

    def test_wrong_day_rejected_even_if_hashes_valid(self):
        self.generate()
        self.assertIsNone(report.read_ready(report.directory(self.root, END), END+timedelta(days=1)))

    def test_pointer_path_escape_rejected(self):
        self.generate()
        folder = report.directory(self.root, END)
        value = json.loads((folder/'current.json').read_bytes())
        value['json']['path'] = '../escape.json'
        (folder/'current.json').write_bytes(provider.json_bytes(value))
        self.assertIsNone(report.read_ready(folder, END))

    def test_generator_failure_preserves_seal_for_recovery(self):
        with self.assertRaises(RuntimeError):
            report.generate(self.root, end=END, now=END, collector=lambda *a, **kw: (_ for _ in ()).throw(RuntimeError()))
        folder = report.directory(self.root, END)
        before = (folder/'seal.json').read_bytes()
        self.generate()
        self.assertEqual((folder/'seal.json').read_bytes(), before)

    def test_seal_precedes_source_collection(self):
        def collector(*args, **kwargs):
            sealed = json.loads((report.directory(self.root, END)/'seal.json').read_bytes())
            self.assertEqual(sealed['scheduled_at'], provider.iso(END))
            return self.data
        report.generate(self.root, end=END, now=END, collector=collector)

    def test_changed_seal_rejected(self):
        self.generate()
        folder = report.directory(self.root, END)
        value = json.loads((folder/'seal.json').read_bytes())
        value['report_id'] = 'wrong-report'
        (folder/'seal.json').write_bytes(provider.json_bytes(value))
        self.assertIsNone(report.read_ready(folder, END))

    def test_single_generator_lock(self):
        with report.locked(report.directory(self.root, END)/'generation.lock'):
            with self.assertRaises(BlockingIOError):
                self.generate()

    def test_migration_shadow_does_not_overwrite_legacy_report(self):
        legacy = self.root/'04_reports/daily_report_20260910.md'
        legacy.parent.mkdir(parents=True)
        legacy.write_text('legacy already delivered')
        value = self.generate()
        self.assertEqual(value['delivery_migration']['mode'], 'SHADOW_LEGACY_WINDOW')
        self.assertEqual(legacy.read_text(), 'legacy already delivered')


class Clock:
    def __init__(self, offset=300):
        self.seconds = offset
        self.hook = None
    def now(self):
        return END+timedelta(seconds=self.seconds)
    def monotonic(self):
        return self.seconds
    def sleep(self, seconds):
        self.seconds += seconds
        if self.hook:
            self.hook()


class DeliveryTests(StorageFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.calls = []
    def send(self, path, timeout):
        self.calls.append((path.read_text(), timeout))
        return {'success': True, 'message_id': 'synthetic-only'}
    def deliver(self, sender=None):
        return report.deliver(self.root, sender=sender or self.send, now=self.clock.now,
                              sleep=self.clock.sleep, monotonic=self.clock.monotonic, first_active_end=END)
    def test_ready_delivery_has_actual_sent_at(self):
        self.generate()
        receipt = self.deliver()
        self.assertEqual(receipt['status'], 'SENT')
        self.assertEqual(receipt['sent_at'], provider.iso(END+timedelta(minutes=5)))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(receipt['artifact']['md_sha256'], receipt['message_sha256'])
        self.assertEqual(receipt['transport_receipt']['message_id'], 'synthetic-only')
        self.assertEqual(provider.digest(receipt['transport_receipt']), receipt['transport_receipt_sha256'])
    def test_deliver_restart_deduplicates(self):
        self.generate()
        self.deliver()
        self.deliver()
        self.assertEqual(len(self.calls), 1)
    def test_slow_generator_only_waits_and_reads(self):
        self.clock.hook = lambda: self.generate() if self.clock.seconds >= 420 else None
        receipt = self.deliver()
        self.assertEqual(receipt['kind'], 'MAIN')
        self.assertLess(self.clock.seconds, 560)
    def test_missing_generator_once_degraded_before_0610(self):
        receipt = self.deliver()
        self.assertEqual(receipt['kind'], 'DEGRADED')
        self.assertEqual(self.clock.seconds, 560)
        self.assertIn('UNKNOWN', self.calls[0][0])
        self.assertFalse((report.directory(self.root, END)/'current.json').exists())
        self.deliver()
        self.assertEqual(len(self.calls), 1)
    def test_timeout_is_unknown_not_retried(self):
        self.generate()
        def timeout(*args):
            self.calls.append('attempt')
            raise TimeoutError()
        receipt = self.deliver(timeout)
        self.assertEqual(receipt['status'], 'UNKNOWN')
        self.assertIsNone(receipt['sent_at'])
        self.deliver()
        self.assertEqual(self.calls, ['attempt'])
    def test_crash_between_send_and_receipt_never_replays(self):
        self.generate()
        def crash(*args):
            self.calls.append('remote-side-effect')
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.deliver(crash)
        result = self.deliver()
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertEqual(self.calls, ['remote-side-effect'])
    def test_bare_success_not_transport_receipt(self):
        self.generate()
        self.assertEqual(self.deliver(lambda *a: {'success': True})['status'], 'UNKNOWN')
    def test_skipped_success_not_sent(self):
        self.generate()
        self.assertEqual(self.deliver(lambda *a: {'success': True, 'skipped': True, 'message_id': 'x'})['status'], 'UNKNOWN')
    def test_degraded_then_completed_does_not_auto_send_again(self):
        self.deliver()
        self.generate(revise=True)
        self.deliver()
        self.assertEqual(len(self.calls), 1)
    def test_early_delivery_is_silent(self):
        self.clock.seconds = 299
        self.assertEqual(self.deliver()['status'], 'NOT_DUE')
        self.assertEqual(self.calls, [])
    def test_restart_after_deadline_is_honest_and_no_wait(self):
        self.clock.seconds = 900
        receipt = self.deliver()
        self.assertTrue(receipt['late_start'])
        self.assertEqual(self.clock.seconds, 900)

    def test_delivery_lock_prevents_concurrent_send(self):
        with report.locked(report.directory(self.root, END)/'delivery.lock'):
            self.assertEqual(self.deliver()['status'], 'ALREADY_OWNED')
        self.assertEqual(self.calls, [])

    def test_main_receipt_artifact_unchanged_by_later_revision(self):
        self.generate()
        first = self.deliver()
        self.generate(revise=True)
        second = self.deliver()
        self.assertEqual(first, second)
        self.assertEqual(first['revision'], 1)
        self.assertEqual(report.read_ready(report.directory(self.root, END), END)[0]['revision'], 2)

    def test_september10_never_sends_under_production_migration_default(self):
        self.generate()
        receipt = report.deliver(self.root, sender=self.send, now=self.clock.now,
                                 sleep=self.clock.sleep, monotonic=self.clock.monotonic)
        self.assertEqual(receipt['status'], 'SHADOW_LEGACY_WINDOW')
        self.assertEqual(self.calls, [])

    def test_negative_delivery_flags_cannot_be_success(self):
        cases = [{'delivered': False}, {'verified': False}, {'verified': 'UNVERIFIED'},
                 {'status': 'UNVERIFIED'}, {'verification_status': 'UNVERIFIED'}, {'unverified': True}]
        for index, fields in enumerate(cases):
            with self.subTest(fields=fields):
                root = self.root/str(index)
                outcome = {'success': True, 'message_id': 'synthetic-provider-id', **fields}
                receipt = report.deliver(root, sender=lambda *a: outcome, now=self.clock.now,
                                        sleep=self.clock.sleep, monotonic=self.clock.monotonic, first_active_end=END)
                self.assertEqual(receipt['status'], 'UNKNOWN')
                self.assertIsNone(receipt['sent_at'])

    def test_arbitrary_receipt_hash_is_not_provider_message_id(self):
        self.generate()
        self.assertEqual(self.deliver(lambda *a: {'success': True, 'receipt_sha256': 'fixture-hash'})['status'], 'UNKNOWN')

    def run_lane(self, factory):
        with contextlib.redirect_stdout(io.StringIO()):
            return report.run_delivery(self.root, sender_factory=factory, now=self.clock.now,
                                       sleep=self.clock.sleep, monotonic=self.clock.monotonic, first_active_end=END)

    def test_presend_retry_is_bounded_then_nonzero_incident(self):
        tries = []
        def fail(root):
            tries.append(root)
            raise ValueError('synthetic preflight')
        self.assertEqual(self.run_lane(fail), 3)
        self.assertEqual(len(tries), 3)
        self.assertEqual(self.clock.seconds, 304)
        self.assertEqual(self.calls, [])
        state = json.loads((report.directory(self.root, END)/'delivery_preflight.json').read_bytes())
        self.assertEqual(state['status'], 'BLOCKED_PRE_SEND')

    def test_presend_retry_recovers_without_duplicate_send(self):
        self.generate()
        tries = []
        def prepare(root):
            tries.append(root)
            if len(tries) < 3:
                raise ValueError('synthetic preflight')
            return self.send
        self.assertEqual(self.run_lane(prepare), 0)
        self.assertEqual(len(tries), 3)
        self.assertEqual(len(self.calls), 1)

    def test_unknown_send_nonzero_and_no_retry_in_incident_lane(self):
        self.generate()
        def timeout(*args):
            self.calls.append('attempt')
            raise TimeoutError()
        self.assertEqual(self.run_lane(lambda root: timeout), 2)
        self.assertEqual(self.run_lane(lambda root: self.send), 2)
        self.assertEqual(self.calls, ['attempt'])


class ProviderTests(unittest.TestCase):
    def test_optional_delivery_reader_exception_is_unknown_no_write(self):
        with tempfile.TemporaryDirectory(dir=BASE) as name:
            root = Path(name)
            code = root/'10_scripts/owner_attention_gate.py'
            code.parent.mkdir()
            code.write_text('def read_owner_delivery_failures(*args, **kwargs):\n    raise RuntimeError("synthetic")\n')
            before = sorted(str(p) for p in root.rglob('*'))
            value, source = provider.read_delivery_health(root, END)
            self.assertEqual(value['status'], 'UNKNOWN')
            self.assertEqual(source['status'], 'UNKNOWN')
            self.assertEqual(before, sorted(str(p) for p in root.rglob('*')))

    def test_optional_delivery_reader_only_allowlisted_metadata(self):
        with tempfile.TemporaryDirectory(dir=BASE) as name:
            root = Path(name)
            code = root/'10_scripts/owner_attention_gate.py'
            code.parent.mkdir()
            payload = {'status': 'OK', 'counts_complete': True, 'counts': {'failed': 1, 'unknown': 2, 'unresolved_total': 3},
                       'counts_lower_bound': {'failed': 1, 'unknown': 2, 'unresolved_total': 3},
                       'content': 'SYNTHETIC_UNAPPROVED_PAYLOAD', 'records': [{'execution_id': 'x', 'native_status': 'unknown',
                       'content': 'SYNTHETIC_UNAPPROVED_PAYLOAD', 'cron_output_refs': [{'path': '/fixture.md', 'sha256': 'a'*64,
                       'binding': 'CANDIDATE_BY_JOB_AND_EXECUTION_TIME_NOT_EXPLICIT_ID', 'content': 'SYNTHETIC_UNAPPROVED_PAYLOAD'}]}]}
            code.write_text('def read_owner_delivery_failures(root, *, row_limit, timeout_seconds):\n'
                            '    assert row_limit == 20 and timeout_seconds == 1.0\n    return '+repr(payload)+'\n')
            value, source = provider.read_delivery_health(root, END)
            self.assertEqual(value['counts']['unknown'], 2)
            self.assertNotIn('SYNTHETIC_UNAPPROVED_PAYLOAD', json.dumps(value))
            self.assertEqual(source['status'], 'OK')
            self.assertFalse((code.parent/'__pycache__').exists())

    def test_missing_sqlite_does_not_create_database(self):
        with tempfile.TemporaryDirectory(dir=BASE) as name:
            root = Path(name)
            data = provider.collect_snapshot(root, window_end=END, observed_at=END)
            self.assertEqual(list(root.iterdir()), [])
            self.assertFalse(data['coverage_complete'])
            self.assertIsNone(data['current_state']['active_tasks'])

    def test_live_fixture_raw_native_results(self):
        data = json.loads((BASE/'fresh_snapshot.json').read_bytes())
        value = report.project_report(data, as_of=END, generated_at=data['source_observed_at'])
        runs = [e for e in value['changes'] if e['kind'] == 'research_run']
        self.assertEqual(len(runs), 2)
        self.assertEqual([e['economic']['net_usdt'] for e in runs], ['14.24182361', '-10.21871491'])
        self.assertEqual([e['economic']['trades'] for e in runs], [7, 7])
        self.assertEqual(runs[-1]['event_time'], '2026-09-09T18:55:48+00:00')
        self.assertEqual(runs[-1]['scope']['worker'], '1.1.23.109')
        self.assertEqual(value['metrics']['economic_runs']['observed_count'], 2)
        self.assertIsNone(value['metrics']['account_profit_usdt']['value'])

    def test_fixture_no_secret_or_full_environment(self):
        data = json.loads((BASE/'fresh_snapshot.json').read_bytes())
        def walk(value):
            if isinstance(value, dict):
                for k, v in value.items():
                    self.assertNotIn(k.lower(), ['api_key', 'access_token', 'lease_token', 'env', 'stdout_tail', 'config_effective_summary'])
                    walk(v)
            elif isinstance(value, list):
                for v in value:
                    walk(v)
        walk(data)

    def test_readonly_transaction_and_bounded_selection(self):
        with tempfile.TemporaryDirectory(dir=BASE) as name:
            root = Path(name)
            path = root/'14_ledgers/v8_canonical_core.sqlite3'
            path.parent.mkdir()
            c = sqlite3.connect(path)
            c.executescript('CREATE TABLE commits(commit_seq INTEGER,commit_sha256 TEXT,created_at TEXT);'
                            'CREATE TABLE kernel_meta(key TEXT,value TEXT);'
                            'CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT);')
            c.execute('INSERT INTO commits VALUES(1,?,?)', ('a'*64, provider.iso(END-timedelta(days=2))))
            c.execute('INSERT INTO kernel_meta VALUES(?,?)', ('writer_epoch', 'fixture'))
            c.execute('INSERT INTO outbox VALUES(1,0,?,?,?)', (str(root/'14_ledgers/tasks.jsonl'), 'b'*64,
                      json.dumps({'task_id': provider.DEVELOPMENT_TASKS[0], 'task_type': 'freqtrade_min_backtest',
                                  'params': {'candidate_stage': 'discovery', 'evidence_authority_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'},
                                  'api_key': 'SYNTHETIC_NOT_A_SECRET', 'status': 'pending'})))
            c.execute('INSERT INTO outbox VALUES(1,1,?,?,?)', (str(root/'14_ledgers/results.jsonl'), 'c'*64,
                      json.dumps({'task_id': 'protected-forward-do-not-read',
                                  'details': {'structured_backtest_result': {'trade_cashflow_evidence': {'totals': {'net_after_slippage': 'PROTECTED_SENTINEL'}}}},
                                  'producer_attestation': {'runtime_identity': 'INVALID_JSON_IF_SELECTED'}})))
            c.commit()
            c.close()
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            rows, source = provider.read_canonical(root, END)
            self.assertEqual(source['status'], 'READ')
            self.assertNotIn('api_key', rows[0])
            self.assertEqual(len(rows), 1)
            self.assertNotIn('PROTECTED_SENTINEL', json.dumps(rows))
            self.assertEqual(before, hashlib.sha256(path.read_bytes()).hexdigest())
            rows, source = provider.read_canonical(root, END, row_limit=0)
            self.assertEqual(rows, [])
            self.assertEqual(source['status'], 'UNKNOWN')


class LegacyRecoveryTests(unittest.TestCase):
    def test_restore_old_delivery_behavior_at_same_isolated_path(self):
        original = (BASE/'preimages/09_configs/hermes/scripts/daily_report_deliver_existing.sh').read_bytes()
        candidate = (BASE/'daily_report_deliver_existing.sh').read_bytes()
        fixture = b'# Fixed legacy delivery fixture\nNo provider, no live generation, no QQ send.\n'
        with tempfile.TemporaryDirectory(dir=BASE) as name:
            root = Path(name)
            active = root/'active_daily_delivery.sh'
            reports = root/'04_reports'
            reports.mkdir()
            date = provider.datetime.now(provider.BJT).strftime('%Y%m%d')
            (reports/f'daily_report_{date}.md').write_bytes(fixture)
            relocated = original.decode().replace('ROOT=/opt/quant-fabric\n', 'ROOT='+shlex.quote(str(root))+'\n', 1).encode()
            self.assertNotEqual(relocated, original)
            env = dict(os.environ)
            if platform.system() == 'Darwin':
                bindir = root/'bin'
                bindir.mkdir()
                stat = bindir/'stat'
                stat.write_text('#!/bin/sh\n[ "$1" = "-c" ] && [ "$2" = "%Y" ] || exit 64\nexec /usr/bin/stat -f%m "$3"\n')
                stat.chmod(0o755)
                env['PATH'] = str(bindir)+os.pathsep+env['PATH']
            active.write_bytes(relocated)
            baseline = subprocess.run(['bash', str(active)], capture_output=True, env=env, check=True, timeout=10).stdout
            active.write_bytes(candidate)
            self.assertEqual(active.read_bytes(), candidate)
            # Do not run the new production sender here. Restore the preimage into the SAME path.
            active.write_bytes(relocated)
            restored = subprocess.run(['bash', str(active)], capture_output=True, env=env, check=True, timeout=10).stdout
            self.assertEqual(baseline, fixture)
            self.assertEqual(restored, fixture)
            self.assertEqual(hashlib.sha256(baseline).hexdigest(), hashlib.sha256(restored).hexdigest())
            receipt = {'registry_role': 'HISTORICAL_ATTACHMENT', 'scope': 'ISOLATED_LOCAL_WRAPPER_RECOVERY_ONLY',
                       'original_preimage_sha256': hashlib.sha256(original).hexdigest(),
                       'relocated_preimage_sha256': hashlib.sha256(relocated).hexdigest(),
                       'candidate_sha256': hashlib.sha256(candidate).hexdigest(),
                       'fixture_sha256': hashlib.sha256(fixture).hexdigest(),
                       'baseline_stdout_sha256': hashlib.sha256(baseline).hexdigest(),
                       'restored_stdout_sha256': hashlib.sha256(restored).hexdigest(),
                       'same_execution_path': True, 'old_wrapper_runs': 2,
                       'new_source_executed': False, 'old_generator_executed': False,
                       'production_restore': False, 'qq_sent': False,
                       'test_copy_modification': 'ROOT relocation only; Darwin PATH stat shim translates -c %Y to -f%m'}
            (BASE/'legacy_recovery_fixture_receipt.json').write_bytes(provider.json_bytes(receipt))


if __name__ == '__main__':
    unittest.main(verbosity=2)
