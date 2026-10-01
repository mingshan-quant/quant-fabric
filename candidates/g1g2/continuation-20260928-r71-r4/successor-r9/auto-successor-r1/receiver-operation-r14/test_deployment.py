import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import bind_and_deploy as D


class DeploymentBindingTests(unittest.TestCase):
    def candidate(self, revision=None, changed=False):
        expected = {'path':'revision.json','sha256':'a'*64}
        payload = {'enabled':True}
        raw = json.dumps(dict(payload, operating_resource_revision=revision or expected)).encode()
        guard = SimpleNamespace(validate=lambda *a:dict(revision={'manifest':expected}, trust=()),
            checked=lambda *a:json.dumps({'receiver_operating_config':dict(payload,enabled=False) if changed else payload}).encode(),
            decode=json.loads, actor=lambda *a:None)
        with patch.object(D.P,'raw',return_value=raw):
            return D.candidate_bound(guard,expected)

    def test_complete_candidate_matches(self):
        self.assertTrue(json.loads(self.candidate()[1])['enabled'])

    def test_revision_cannot_be_stripped(self):
        with self.assertRaisesRegex(ValueError,'candidate_not_signed'):
            self.candidate({'path':'other.json','sha256':'b'*64})

    def test_manifest_payload_drift(self):
        with self.assertRaisesRegex(ValueError,'candidate_not_signed'):
            self.candidate(changed=True)

    def test_preimage_is_the_same_fixed_buffer(self):
        raw=b'accepted baseline'
        with patch.object(D.P,'CONFIG_PIN',hashlib.sha256(raw).hexdigest()), patch.object(D.P,'raw',return_value=raw):
            self.assertEqual(D.preimage(Path('/unused')),raw)
        with patch.object(D.P,'raw',return_value=b'changed'):
            with self.assertRaisesRegex(ValueError,'preimage_identity'):
                D.preimage(Path('/unused'))

    def test_queued_native_fails_even_without_active_units(self):
        with patch.object(D.subprocess,'run',side_effect=[SimpleNamespace(stdout=''),
                SimpleNamespace(stdout='42 qf-native-review.service start waiting\n')]):
            with self.assertRaisesRegex(ValueError,'active_or_queued'):
                D.quiet()

    def test_unrelated_jobs_do_not_block(self):
        with patch.object(D.subprocess,'run',side_effect=[SimpleNamespace(stdout=''),
                SimpleNamespace(stdout='42 other.service start waiting\n')]):
            D.quiet()


if __name__=='__main__':unittest.main()
