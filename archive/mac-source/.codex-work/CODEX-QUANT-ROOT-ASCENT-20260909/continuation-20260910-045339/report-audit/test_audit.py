"""New bounded audit challenges; no Builder test import, network or real sender."""
import ast
import base64
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import logging
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE/'sources/10_scripts'))
import operating_report as report
import reporting_snapshot as provider

READBACK = json.loads((BASE/'readback.json').read_bytes())
RUNTIME = max((json.loads(p.read_bytes()) for p in BASE.glob('runtime_readback*.json')
               if not p.stem.endswith('_receipt') and p.stat().st_size), key=lambda d: d['observed_at'])
END = datetime(2026, 9, 10, 22, tzinfo=timezone.utc)
PREFIX = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'


def raw(runtime_path):
    return base64.b64decode(RUNTIME['files'][runtime_path]['base64'])


def snapshot(end, observed, events=()):
    return {'report_id': provider.report_id(end), 'window': provider.window_for(end),
            'source_observed_at': provider.iso(observed), 'source_identity': 'audit-source',
            'source_watermarks': {'canonical': {'status': 'READ', 'authorized_task_ids': ['audit-fixture']}},
            'coverage_complete': True, 'events': list(events), 'gaps': [],
            'identities': {'root': {'version': 'AUDIT_FIXTURE'}, 'delivery': {'acceptance': 'UNKNOWN'}},
            'current_state': {'observed_at': provider.iso(observed), 'programs': [], 'active_tasks': []}}


def event(key, occurred, received=None, net=1):
    received = received or occurred
    return {'event_id': key, 'event_time': provider.iso(occurred), 'received_at': provider.iso(received),
            'committed_at': provider.iso(received), 'commit_seq': 1, 'payload_sha256': str(net),
            'kind': 'research_run', 'scope': {'research_program': 'AUDIT_ONLY'},
            'sample_period': '19990101-19990201',
            'economic': {'trades': 1, 'net_usdt': net, 'stress_net_usdt': net-1}}


class EvidenceTests(unittest.TestCase):
    def test_cron_claim_not_in_named_original(self):
        original = base64.b64decode(READBACK['files']['04_reports/r2r3_accept_health_20260910.json']['base64'])
        self.assertNotIn(b'4-59/10', original)
        self.assertEqual(hashlib.sha256(original).hexdigest(), 'e8be90a71ac26c8cd6afec05c62b046d697076b45469eefa4f3a9dfdbfda704e')

    def test_cron_lattices_are_not_interchangeable(self):
        values = RUNTIME['schedule_arithmetic']
        self.assertEqual([datetime.fromisoformat(x).minute for x in values['4-59/10 * * * *']['next_six']],
                         list(range(4, 60, 10)))
        self.assertEqual(values['0 6 * * *']['next_six'][0], '2026-09-11T06:00:00+08:00')
        self.assertEqual(values['5 6 * * *']['next_six'][0], '2026-09-10T06:05:00+08:00')

    def test_live_three_control_points(self):
        producer = [s for s in READBACK['commands'][0]['selected_lines'] if '/daily_report.sh' in s]
        self.assertEqual(len(producer), 1)
        self.assertTrue(producer[0].startswith('0 6 * * * '))
        jobs = {j['id']: j for j in READBACK['jobs']}
        daily = jobs['fa3182fe5911']
        self.assertEqual((daily['enabled'], daily['no_agent'], daily['schedule']['expr'], daily['script']),
                         (True, True, '5 6 * * *', 'daily_report_deliver_existing.sh'))
        self.assertEqual(daily['next_run_at'], '2026-09-11T06:05:00+08:00')
        self.assertEqual(jobs['d786d873fc34']['schedule']['kind'], 'interval')
        self.assertEqual(jobs['d786d873fc34']['schedule']['minutes'], 10)
        self.assertEqual(READBACK['localtime_target'], '/usr/share/zoneinfo/Asia/Shanghai')

    def test_five_live_sources_match_r3_scope(self):
        scope = json.loads(raw(PREFIX+'r3/FROZEN/scope.json'))
        for rel in ('10_scripts/daily_report.sh', '10_scripts/daily_report_v6.py',
                    '10_scripts/operating_report.py', '10_scripts/reporting_snapshot.py',
                    '09_configs/hermes/scripts/daily_report_deliver_existing.sh'):
            data = (BASE/'sources'/rel).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), scope['live_sources'][rel])
        self.assertEqual(scope['component'], 'R3_OPERATIONS')
        self.assertEqual(set(scope['builder_tests']), {'attention', 'knowledge', 'reporting'})
        self.assertFalse(scope['r2_superseded'])

    def test_existing_shadow_bytes_not_natural_or_sent(self):
        root = '/opt/quant-fabric/04_reports/operating_daily/qf-daily-20260910-bj0600/'
        with tempfile.TemporaryDirectory(dir=BASE) as name:
            folder = Path(name)
            for rel in ('seal.json', 'current.json', 'revisions/0001.json', 'revisions/0001.md'):
                target = folder/rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw(root+rel))
            ready = report.read_ready(folder, END-timedelta(days=1))
            self.assertIsNotNone(ready)
            self.assertEqual(ready[0]['delivery_migration']['mode'], 'SHADOW_LEGACY_WINDOW')
            self.assertGreater(ready[0]['seal']['schedule_lag_seconds'], 20000)
            self.assertEqual(RUNTIME['files'][root+'delivery.json']['status'], 'ABSENT')


class IsolatedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=BASE)
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def generate(self, events=(), *, end=END, now=None, revise=False):
        return report.generate(self.root, end=end, now=now or end, revise=revise,
                               collector=lambda _root, window_end, observed_at: snapshot(window_end, observed_at, events))

    def test_half_open_window_ignores_historical_sample_dates(self):
        events = [event('before', END-timedelta(days=1, seconds=1)),
                  event('start', END-timedelta(days=1)), event('last', END-timedelta(microseconds=1)),
                  event('next', END)]
        result = self.generate(events)
        self.assertEqual([e['event_id'] for e in result['changes']], ['start', 'last'])
        self.assertEqual(result['metrics']['economic_runs']['value'], 2)

    def test_late_at_receipt_not_retroactively_known_at_seal(self):
        late = event('late', END-timedelta(seconds=1), END+timedelta(seconds=1))
        initial = self.generate([late], now=END+timedelta(seconds=5))
        corrected = self.generate([late], now=END+timedelta(seconds=6), revise=True)
        self.assertEqual(initial['changes'], [])
        self.assertEqual(len(corrected['changes']), 1)
        self.assertEqual(corrected['report_id'], initial['report_id'])
        self.assertEqual(corrected['seal'], initial['seal'])

    def test_missing_generator_degrades_before_0610_and_never_sends_twice(self):
        clock = [END+timedelta(minutes=5), 0]
        sent = []
        def sleep(seconds):
            clock[0] += timedelta(seconds=seconds)
            clock[1] += seconds
        def sender(path, timeout):
            sent.append(path.read_bytes())
            return {'success': True, 'message_id': 'synthetic-provider-id'}
        kwargs = dict(sender=sender, now=lambda: clock[0], sleep=sleep, monotonic=lambda: clock[1])
        first = report.deliver(self.root, **kwargs)
        second = report.deliver(self.root, **kwargs)
        self.assertEqual(first['kind'], 'DEGRADED')
        self.assertEqual(second, first)
        self.assertLess(clock[0], END+timedelta(minutes=10))
        self.assertEqual(len(sent), 1)
        self.assertIsNone(first['artifact'])

    def test_unknown_receipt_stays_nonzero_without_replay(self):
        self.generate()
        calls = []
        def sender(path, timeout):
            calls.append(path.read_bytes())
            return {'success': True, 'message_id': 'synthetic-unverified', 'verified': False}
        args = dict(sender_factory=lambda root: sender, now=lambda: END+timedelta(minutes=5))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(report.run_delivery(self.root, **args), 2)
            self.assertEqual(report.run_delivery(self.root, **args), 2)
        self.assertEqual(len(calls), 1)

    def test_presend_retry_is_bounded_and_observable(self):
        calls, pauses = [], []
        def factory(root):
            calls.append(1)
            raise ValueError('synthetic preflight')
        with contextlib.redirect_stdout(io.StringIO()) as output:
            rc = report.run_delivery(self.root, sender_factory=factory,
                                     now=lambda: END+timedelta(minutes=5), sleep=pauses.append)
        self.assertEqual((rc, len(calls), pauses), (3, 3, [2, 2]))
        self.assertTrue(output.getvalue().strip())

    def test_previous_hook_appends_same_id_without_touching_sent_artifact(self):
        previous = END-timedelta(days=1)
        self.generate(end=previous)
        folder = report.directory(self.root, previous)
        stored_receipt = b'{"audit":"existing delivery receipt must stay byte-identical"}\n'
        (folder/'delivery.json').write_bytes(stored_receipt)
        old_json = (folder/'revisions/0001.json').read_bytes()
        late = event('previous-late', previous-timedelta(seconds=1), previous+timedelta(hours=1))
        collector = lambda _root, window_end, observed_at: snapshot(window_end, observed_at, [late])
        first = report.revise_previous_window(self.root, current_end=END, now=END, collector=collector)
        second = report.revise_previous_window(self.root, current_end=END, now=END, collector=collector)
        self.assertEqual((first['status'], first['revision'], second['revision']), ('CHECKED', 2, 2))
        self.assertEqual((folder/'revisions/0001.json').read_bytes(), old_json)
        self.assertEqual((folder/'delivery.json').read_bytes(), stored_receipt)
        self.assertFalse((folder/'delivery_message.md').exists())

    def test_development_sql_excludes_protected_task_even_in_id_allowlist(self):
        ledgers = self.root/'14_ledgers'
        ledgers.mkdir()
        conn = sqlite3.connect(ledgers/'v8_canonical_core.sqlite3')
        conn.executescript('CREATE TABLE commits(commit_seq INTEGER,commit_sha256 TEXT,created_at TEXT);'
                           'CREATE TABLE kernel_meta(key TEXT,value TEXT);'
                           'CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT);')
        tasks = provider.DEVELOPMENT_TASKS[:2]
        for index, task in enumerate(tasks, 1):
            conn.execute('INSERT INTO commits VALUES(?,?,?)', (index, 'fixture', provider.iso(END-timedelta(days=3))))
            declared = {'task_id': task, 'task_type': 'freqtrade_min_backtest', 'params': {
                'candidate_stage': 'discovery' if index == 1 else 'protected_oos',
                'evidence_authority_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'}}
            for ordinal, (ledger, payload) in enumerate((('tasks', declared), ('results', {'task_id': task, 'details': {
                    'structured_backtest_result': {'trade_cashflow_evidence': {'totals': {'net_after_slippage': index*987654}}}}}))):
                conn.execute('INSERT INTO outbox VALUES(?,?,?,?,?)',
                             (index, ordinal, str(ledgers/(ledger+'.jsonl')), 'synthetic', json.dumps(payload)))
        conn.commit()
        conn.close()
        before = (ledgers/'v8_canonical_core.sqlite3').read_bytes()
        rows, source = provider.read_canonical(self.root, END)
        self.assertEqual(source['status'], 'READ')
        self.assertEqual(source['authorized_task_ids'], [tasks[0]])
        self.assertEqual({row['task_id'] for row in rows}, {tasks[0]})
        self.assertNotIn(str(2*987654), json.dumps(rows))
        self.assertEqual((ledgers/'v8_canonical_core.sqlite3').read_bytes(), before)

    def test_actual_no_agent_source_preserves_quiet_success_and_failure_alert(self):
        path = BASE/'sources/06_services/hermes/hermes-agent/cron/scheduler.py'
        node = next(n for n in ast.parse(path.read_bytes()).body
                    if isinstance(n, ast.FunctionDef) and n.name == '_run_no_agent_job')
        isolated = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), node], type_ignores=[])
        module = types.ModuleType('hermes_cli.env_loader')
        module.load_hermes_dotenv = lambda **kwargs: None
        namespace = {'logger': logging.getLogger('audit'), '_get_hermes_home': lambda: self.root,
                     '_resolve_job_workdir': lambda *a: self.root, '_hermes_now': lambda: END,
                     '_job_doc_header': lambda *a: 'AUDIT\n', '_parse_wake_gate': lambda output: True,
                     'SILENT_MARKER': 'AUDIT_SILENT'}
        exec(compile(ast.fix_missing_locations(isolated), str(path), 'exec'), namespace)
        with patch.dict(sys.modules, {'hermes_cli.env_loader': module}):
            for ok, text in ((True, ''), (False, 'synthetic failure')):
                namespace['_run_job_script_with_claim_heartbeat'] = lambda *a, **kw: (ok, text)
                outcome = namespace['_run_no_agent_job']({'script': 'fixture'}, 'id', 'audit', None)
                self.assertEqual(outcome[0], ok)
                if ok:
                    self.assertEqual(outcome[2], 'AUDIT_SILENT')
                else:
                    self.assertIn('synthetic failure', outcome[2])
                    self.assertNotEqual(outcome[2], 'AUDIT_SILENT')


if __name__ == '__main__':
    unittest.main(verbosity=2)
