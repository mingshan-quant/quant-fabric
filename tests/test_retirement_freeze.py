import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import freeze_retirement_decision as F
import prepare_retirement_review as P


class RetirementFreezeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.base = Path('reports/original')
        self.q = self.root / self.base / 'loader-retirement-r1/qualification/current-20261003-r1'
        self.q.mkdir(parents=True)
        self.evidence = self.root / 'review.json'
        self.decision = dict(reviewer='cloud-hub-01 / Hermes', decision='APPROVE_EXACT_ZERO_ECONOMIC_RETIREMENT', scope='SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1')
        self.evidence.write_text(json.dumps(self.decision))
        refs = {}
        for name in ('candidate', 'engine', 'loader_binding'):
            p = self.root / (name + '.txt')
            p.write_text(name)
            import hashlib
            refs[name] = dict(path=p.name, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        proposal = dict(status='PROPOSED_NOT_AUTHORIZED', candidate=refs['candidate'], original_qualification={},
            event_id='fixed-event', targets={}, actions=['RETIRE_EXHAUSTED_EXACT_EPOCH', 'ROLLBACK_OWNED_CONFIG_ONLY'],
            config_before_sha256='before', config_after_sha256='after', rollback_intent=None)
        (self.q / 'resource-proposal.json').write_text(json.dumps(proposal))
        (self.q / 'binding-inputs.json').write_text(json.dumps(dict(refs, root={'sha256': 'fixed-root'})))

    def invoke(self):
        with patch.object(F, 'ROOT', self.root), patch.object(P, 'ROOT', self.root), patch.object(F, 'BASE', self.base), patch.object(sys, 'argv', ['freeze', '--qualification', str(self.q), '--hermes-decision-evidence', str(self.evidence)]), contextlib.redirect_stdout(io.StringIO()):
            F.main()

    def test_nonapplicable_decision_does_not_freeze(self):
        self.evidence.write_text(json.dumps(dict(self.decision, reviewer='Builder')))
        with self.assertRaisesRegex(ValueError, 'hermes_applicable_decision'):
            self.invoke()
        self.assertFalse((self.q / 'resource-decision.json').exists())
        self.assertFalse((self.q / 'manifest.json').exists())

    def test_frozen_manifest_binds_resource_and_evidence_not_signature(self):
        self.invoke()
        resource = json.loads((self.q / 'resource-decision.json').read_bytes())
        manifest = json.loads((self.q / 'manifest.json').read_bytes())
        self.assertEqual(resource['status'], 'AUTHORIZED')
        self.assertEqual(manifest['loader_retirement_r1']['resource_snapshot'], resource)
        self.assertEqual(len(manifest['files']), 5)
        self.assertNotIn('signature', manifest)
        self.assertFalse(manifest['transport_release'])
        self.assertFalse(manifest['economic_allocation'])

    def test_repeat_freeze_preserves_existing_resource(self):
        self.invoke()
        original = (self.q / 'resource-decision.json').read_bytes()
        with self.assertRaisesRegex(ValueError, 'candidate_conflict'):
            self.invoke()
        self.assertEqual((self.q / 'resource-decision.json').read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
