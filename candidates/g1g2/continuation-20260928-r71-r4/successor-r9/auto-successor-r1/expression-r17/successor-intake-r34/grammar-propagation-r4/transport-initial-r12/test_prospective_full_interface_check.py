"""Local fail-closed/static checks only; no accepted Hub replay claimed."""
import copy
import json
import unittest
from unittest.mock import patch

import assemble_transport_candidate as assembly
import prospective_full_interface_check as check


class ProspectiveCheck(unittest.TestCase):
    def test_local_execution_refuses_hub_identity(self):
        with self.assertRaisesRegex(ValueError, 'actual_Hub_only'):
            check.main()

    def test_shadow_only_hashes_without_importing_candidates(self):
        scope = json.loads((assembly.HERE / 'review-v2/consumer_migration_scope.json').read_bytes())
        old = assembly.checked_snapshot()[0]['consumer_migration_scope']['replacement_source_pins']
        with patch.object(check, 'HERE', assembly.HERE):
            self.assertEqual(check.shadow_bytes(scope, old), check.EXPECTED_CANDIDATE)
            forged = copy.deepcopy(scope)
            forged['replacement_source_pins']['research_material_projection.py'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'shadow_scope_pin'):
                check.shadow_bytes(forged, old)

    def test_capture_is_historical_source56_not_source60(self):
        captured = json.loads((assembly.CAPTURE / 'blocked-request-inputs.actual.json').read_bytes())
        current = json.loads((assembly.CAPTURE / 'preconditions.actual.json').read_bytes())['source_proof']
        proof = captured['source_proof']
        self.assertEqual(proof['source_manifest'], check.CAPTURE_SOURCE56)
        self.assertEqual(proof['signature'], check.CAPTURE_SOURCE56_SIGNATURE)
        self.assertEqual(proof['registry_event_id'], check.CAPTURE_SOURCE56_EVENT)
        self.assertNotEqual(proof['source_manifest'], current['source_manifest'])
        self.assertNotEqual(proof['signature'], current['signature'])
        self.assertNotEqual(proof['registry_event_id'], current['registry_event_id'])
        self.assertEqual(proof['active_root_sha256'], current['active_root_sha256'])
        self.assertEqual(proof['source_pins'], current['source_pins'])
        self.assertEqual(len(proof['source_pins']), 24)


if __name__ == '__main__':
    unittest.main()
