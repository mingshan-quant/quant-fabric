"""Test the existing generator's fixed consumer export, without running cron."""
from pathlib import Path
import importlib.util
import os
import subprocess
import sys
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

if __name__ == '__main__':
    unittest.main()
