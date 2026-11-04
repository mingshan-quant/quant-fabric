"""Test the existing generator's fixed consumer export, without running cron."""
from pathlib import Path
import ast
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

# Main installs this candidate as tests/test_daily_consumer_binding.py.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from executor.reporting_intake_v1 import collect_research_operating_v1

spec = importlib.util.spec_from_file_location('daily_test_fixtures',
    ROOT / 'tests/test_reporting_intake_v1.py')
fixtures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixtures)

class DailyConsumerBindingTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.ReportingIntakeTests()
        self.f.setUp(); self.addCleanup(self.f.doCleanups)
        self.f.setup_intake(); self.f.add_package()
        old = self.f.setup_consumer()
        self.consumer = self.f.root / '14_ledgers/research_consumer_v1/consumer.sqlite3'
        self.consumer.parent.mkdir(); old.rename(self.consumer)

    def exported(self, root):
        source = (ROOT / 'runtime/hub/daily_report.sh').read_text()
        line = next(x for x in source.splitlines() if x.startswith('export QF_RESEARCH_CONSUMER_DB='))
        self.assertEqual(line,
            'export QF_RESEARCH_CONSUMER_DB="$ROOT/14_ledgers/research_consumer_v1/consumer.sqlite3"')
        # Run just the public export with a synthetic ROOT. No script body,
        # database construction, seal, maintenance, sender, or network call.
        code = line + '\nexec "$1" -I -B -c \'import os; print(os.environ["QF_RESEARCH_CONSUMER_DB"])\''
        p = subprocess.run(['/bin/bash', '--noprofile', '--norc', '-c', code,
                            'export-only', sys.executable], env={'ROOT': str(root)},
                           capture_output=True, timeout=5)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.decode().strip()

    def collect(self, consumer):
        return collect_research_operating_v1(self.f.root, window_start=fixtures.START,
            window_end=fixtures.END, observed_at=fixtures.NOW, consumer_db=consumer)

    def test_export_resolves_only_known_consumer_under_fixed_root(self):
        self.assertEqual(self.exported('/opt/quant-fabric'),
            '/opt/quant-fabric/14_ledgers/research_consumer_v1/consumer.sqlite3')

    def test_bound_reader_counts_order_identity_without_writes(self):
        before = self.consumer.read_bytes()
        view = self.collect(self.exported(self.f.root))
        self.assertEqual(view['simulation']['status'], 'READ')
        self.assertEqual(view['simulation']['window_order_events'], 2)
        self.assertEqual(view['simulation']['window_order_count'], 1)
        self.assertEqual(before, self.consumer.read_bytes())
        self.assertEqual(view['research_activity']['state'], 'pending')
        self.assertIsNone(view['counts']['effective_bytes'])

    def test_missing_source_remains_unknown_not_zero(self):
        self.consumer.unlink()
        view = self.collect(self.exported(self.f.root))
        self.assertEqual(view['simulation']['status'], 'UNKNOWN')
        self.assertIsNone(view['simulation']['window_order_events'])
        self.assertFalse(self.consumer.exists())

    def test_unbound_does_not_infer_heartbeats_research_or_money(self):
        view = self.collect(None)
        self.assertEqual(view['simulation']['reason'], 'SIMULATION_CONSUMER_SOURCE_NOT_BOUND')
        self.assertIsNone(view['counts']['research_count'])
        self.assertEqual(view['live']['status'], 'UNKNOWN')
        self.assertEqual(view['risk_reconcile']['status'], 'UNKNOWN')
        self.assertTrue(all(x['passed'] is None for x in view['floor']['items']))

class DailyHermesRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pid, self.started = 1234, 56789
        self.state = self.root / '09_configs/hermes/gateway_state.json'
        self.state.parent.mkdir(parents=True)
        self.record = {'pid': self.pid, 'start_time': self.started,
                       'code_version': '0.22.7', 'gateway_state': 'running'}
        self.state.write_text(json.dumps(self.record))
        self.stat = self.root / 'proc' / str(self.pid) / 'stat'
        self.stat.parent.mkdir(parents=True)
        self.write_stat(self.started)
        tree = ast.parse((ROOT / 'runtime/hub/daily_report_v6.py').read_text())
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name in {'read_json', 'hermes_runtime_version'}]
        self.ns = {'ROOT': self.root, 'json': json, 're': re,
                   'subprocess': subprocess, 'Any': object,
                   'Path': lambda value: self.root / 'proc' if value == '/proc' else Path(value)}
        exec(compile(ast.Module(body=functions, type_ignores=[]), 'daily-version-reader', 'exec'), self.ns)

    def write_stat(self, started):
        fields = ['S'] + ['0'] * 18 + [str(started)]
        self.stat.write_text(f'{self.pid} (hermes gateway) ' + ' '.join(fields))

    def version(self, pid=None, returncode=0):
        output = subprocess.CompletedProcess([], returncode,
                                             f'{self.pid if pid is None else pid}\n', '')
        with patch.object(subprocess, 'run', return_value=output) as command:
            result = self.ns['hermes_runtime_version']()
        if command.called:
            self.assertEqual(command.call_args.args[0],
                ['systemctl', 'show', 'hermes-gateway-cloud-hub.service', '--property=MainPID', '--value'])
        return result

    def test_reads_native_version_without_invoking_cli_or_sdk(self):
        self.assertEqual(self.version(), '0.22.7')
        self.record['code_version'] = '0.23.1'
        self.state.write_text(json.dumps(self.record))
        self.assertEqual(self.version(), '0.23.1')

    def test_stale_pid_cannot_supply_current_version(self):
        self.assertEqual(self.version(pid=9999), 'UNKNOWN')

    def test_reused_pid_with_different_birth_is_unknown(self):
        self.write_stat(self.started + 1)
        self.assertEqual(self.version(), 'UNKNOWN')

    def test_stopped_unit_or_failed_unit_read_is_unknown(self):
        self.assertEqual(self.version(pid=0), 'UNKNOWN')
        self.assertEqual(self.version(returncode=1), 'UNKNOWN')

    def test_missing_process_is_unknown(self):
        self.stat.unlink()
        self.assertEqual(self.version(), 'UNKNOWN')

    def test_missing_native_version_has_no_static_fallback(self):
        self.record.pop('code_version')
        self.state.write_text(json.dumps(self.record))
        self.assertEqual(self.version(), 'UNKNOWN')

    def test_bad_state_encoding_does_not_abort_report(self):
        self.state.write_bytes(b'\xff')
        self.assertEqual(self.version(), 'UNKNOWN')

    def test_process_query_timeout_is_unknown(self):
        with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('systemctl', 5)):
            self.assertEqual(self.ns['hermes_runtime_version'](), 'UNKNOWN')


if __name__ == '__main__':
    unittest.main()
