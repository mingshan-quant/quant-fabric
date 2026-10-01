"""Four bounded interface checks; synthetic files only, no transport calls."""
import copy
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import publish_knowledge as p
import finish_publication as finish

HERE = p.HERE
NATIVE = p.k.parse(p.k.read(HERE / 'preflight-9e17599d935904c5e114adbdb8fb306fb40da39668c66fbd4e325502189d4352.json'))


class Interfaces(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='synthetic-', dir=HERE)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / p.M.name
        self.base = self.root / p.B.name
        self.here = self.base / 'knowledge-adapter'
        self.here.mkdir(parents=True)
        self.original_parent = p.PARENT
        for name, value in {'M': self.root, 'B': self.base, 'HERE': self.here,
                            'PARENT': str(self.root), 'REMOTE': str(self.base)}.items():
            x = patch.object(p, name, value); x.start(); self.addCleanup(x.stop)
        x = patch.object(p, 'transport', side_effect=AssertionError('NO_TRANSPORT'))
        x.start(); self.addCleanup(x.stop)
        source = self.put('OWNER_CONTINUATION.txt', b'SYNTHETIC SOP-2.13 scope')
        self.put('intake-receipt.json', {'mission': self.root.name, 'operating_spec': 'SOP-2.13',
                                      'source_sha256': source['sha256']})
        facts = {'task_id': self.root.name, 'whole_mission_complete': False, 'result': 'SYNTHETIC_ONLY'}
        self.put('delivery-facts.json', facts)
        self.frozen = {'manifest': self.put('frozen/manifest.json', {'synthetic': True}),
                       'delivery': self.put('frozen/delivery.json', facts),
                       'acceptance_consumed': False, 'qualified_review_claimed': False,
                       'registry_discovery': {'canonical_accepted': False}}
        self.put('frozen-receipt.json', self.frozen)
        for name in ('BUILDER_EVIDENCE.txt', 'builder-readback.txt'):
            self.put('cloud-delivery/' + name, b'SYNTHETIC complete byte readback')
        self.put('cloud-delivery/builder-connector-receipt.json', {
            'success': True, 'id': 'synthetic', 'url': 'https://drive.google.com/file/d/synthetic/view'})
        self.native = copy.deepcopy(NATIVE)
        self.native['at'] = datetime.now(timezone.utc).isoformat()
        self.native['files'] = {name.replace(self.original_parent, str(self.root)): value
                                for name, value in self.native['files'].items()}
        self.put('knowledge-adapter/preflight.json', self.native)

    def put(self, name, value):
        raw = value if isinstance(value, bytes) else p.k.encode(value)
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return {'path': str(path), 'sha256': p.k.sha(raw), 'bytes': len(raw)}

    def prepare(self):
        return p.prepare(self.here / 'preflight.json')

    def test_finalizer_roles_prior_acceptance_and_successor_scope(self):
        request = self.prepare()
        outputs = p.k.build_records(self.root, request)
        c = p.k.parse(outputs['coordination.json'])
        self.assertEqual(c['prior_accepted_scopes'], self.native['prior_acceptance'])
        self.assertFalse(c['canonical_acceptance'])
        self.assertIn('ONLY', c['acceptance_scope'])
        self.assertEqual(c['authority_semantics']['old_117_allocation'], 'SPENT_PRESERVE_FAILURE_NO_REUSE')
        self.assertFalse(c['authority_semantics']['new_owner_budget_required_for_exact_successor'])
        self.assertEqual(c['authority_semantics']['successor_limits']['frozen_events'], 73)
        source = p.k.parse(outputs['source-reference.json'])
        self.assertTrue(source['source_path'].endswith('/OWNER_CONTINUATION.txt'))
        before = {'schema': 'mission-knowledge-index/v1', 'mission': self.root.name,
                  'entries': [{'role': role, 'path': p.PRIOR + '/' + name, 'sha256': 'a' * 64}
                              for role, name in p.k.ROLES.items()] +
                             [{'role': 'mac_mirror', 'path': 'old/mac.json', 'sha256': 'b' * 64}]}
        target = p.k.index_target(p.k.encode(before), outputs, request['recorded_at'])
        self.assertEqual(target['entries'][-1], before['entries'][-1])
        self.assertTrue(all(e['path'].startswith(p.TARGET + '/') for e in target['entries'][:3]))
        self.assertEqual(finish.TARGET, p.TARGET)

    def test_prepare_replay_does_not_recreate_intent(self):
        self.assertEqual(self.prepare(), self.prepare())

    def test_bad_source_binding_and_unfrozen_facts_fail(self):
        self.put('OWNER_CONTINUATION.txt', b'MUTATED')
        with self.assertRaisesRegex(p.k.Error, 'INTAKE_SOURCE_BINDING'):
            self.prepare()
        self.put('delivery-facts.json', {'mutated': True})
        with self.assertRaisesRegex(p.k.Error, 'FINAL_FACTS_NOT_FROZEN_BYTES'):
            self.prepare()

    def test_old_projection_or_demoted_prior_acceptance_rejected(self):
        self.native['files'][p.OBSERVER]['sha256'] = '7517449a9d7ff94fc2888600bb69cc519fe38a796a168953fda1797861aa2825'
        self.put('knowledge-adapter/preflight.json', self.native)
        with self.assertRaisesRegex(p.k.Error, 'EXISTING_HELPER_CHANGED'):
            self.prepare()
        self.native['files'][p.OBSERVER]['sha256'] = p.OBSERVER_SHA
        self.native['prior_acceptance']['receipts'][0]['canonical_accepted'] = False
        self.put('knowledge-adapter/preflight.json', self.native)
        with self.assertRaisesRegex(p.k.Error, 'PRIOR_ACCEPTANCE_CHANGED'):
            self.prepare()


if __name__ == '__main__':
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Interfaces))
    receipt = {'at': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
               'pass': result.wasSuccessful(), 'raw_output': stream.getvalue(),
               'synthetic_only': True, 'Hub_writes': 0, 'Google_calls': 0,
               'transport_calls': 0, 'economic_calls': 0, 'independent_acceptance': False,
               'sources': {name: p.k.sha(p.k.read(HERE / name))
                           for name in ('publish_knowledge.py', 'finish_publication.py', 'test_interfaces.py')}}
    path = p.save('test-result-' + p.k.sha(p.k.encode(receipt)) + '.json', receipt)
    print(stream.getvalue())
    print(json.dumps({'receipt': str(path), 'pass': result.wasSuccessful()}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
