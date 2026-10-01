"""Attack state loss/corruption without production mutation."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone

sys.path.insert(0, '/opt/quant-fabric/10_scripts')
source = Path(os.environ['QF_TEST_SOURCE']) / 'v81_information_gain_controller.py'
spec = importlib.util.spec_from_file_location('state_integrity_target', source)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)

class IntegrityTests(unittest.TestCase):
    def test_unclosed_source_hour_is_excluded_not_global_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.jsonl'
            hour = int(datetime.now(timezone.utc).timestamp() * 1000) // c.HOUR_MS * c.HOUR_MS
            path.write_text(json.dumps({'pair': c.PAIRS[0], 'metric': 'basis',
                            'timestamp_ms': hour, 'values': {'futuresPrice': 100, 'basisRate': .1}}) + '\n')
            with patch.object(c, 'DATASET', path):
                self.assertEqual(c.load_panel(), [])
                self.assertEqual(c.DATASET_READ_DIAGNOSTICS['excluded_hours'],
                                 [{'timestamp_ms': hour, 'reason': 'unclosed_hour_excluded'}])

    def test_invalid_or_lost_state_does_not_reenter_admission(self):
        for raw in ('{', '{}', '[]', 'null', '{"phase":false}', '{"phase":"UNKNOWN_NEW_FAMILY"}', None):
            with self.subTest(raw=raw), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                state, events, report = (root / name for name in ('state.json', 'events.jsonl', 'report.json'))
                events.write_text('{"event":"prior_trial"}\n')
                if raw is not None:
                    state.write_text(raw)
                with patch.object(c, 'STATE', state), patch.object(c, 'EVENTS', events), \
                     patch.object(c, 'LATEST_REPORT', report), \
                     patch.object(c, 'worker_ready', return_value=(True, {})), \
                     patch.object(c, 'build_precommit', side_effect=AssertionError('unexpected new admission')):
                    result = c.refresh()
                self.assertEqual(result['status'], 'ERROR_CONTROLLER_STATE_INTEGRITY')
                self.assertIsNone(result['candidate'])
                self.assertEqual(events.read_text(), '{"event":"prior_trial"}\n')
                self.assertEqual(state.read_text() if state.exists() else None, raw)

if __name__ == '__main__':
    unittest.main(verbosity=2)
