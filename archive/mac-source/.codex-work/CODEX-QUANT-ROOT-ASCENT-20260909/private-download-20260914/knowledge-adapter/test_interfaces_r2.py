"""Retain four local interface checks, add real-size frozen reference consumers."""
import io
import json
import types
import unittest
from datetime import datetime, timezone
import publish_knowledge_r2 as p
import finish_publication_r2 as finish
import test_interfaces as prior

prior.p = p
prior.finish = finish
HERE = p.HERE
FACTS = p.k.read(p.B / 'frozen/delivery-facts.json', '0ffba2e695c3759b69f6802d398366dc6e189f6a8c3a27bb63e893874a0c7950')
MANIFEST = p.k.read(p.B / 'frozen/delivery-manifest.json', '93a05bae29cea0acd6bf696e9dc9a899542941f21c8744317f641023cca44715')
SNAPSHOT = HERE / 'consumer-source-r2-7e814b6bc2d7f9790c0186d643535af1de31d6ffaa4d95475bcb6f6bd378b37e.json'
CONSUMERS = p.k.parse(p.k.read(SNAPSHOT))
PROOF = {}


class LargeFacts(prior.Interfaces):
    def bind_actual_facts(self):
        self.assertEqual(len(FACTS), 64268)
        self.assertGreater(len(p.k.encode(p.k.parse(FACTS))), 60000)
        self.put('delivery-facts.json', FACTS)
        self.frozen['delivery'] = self.put('frozen/delivery.json', FACTS)
        self.put('frozen-receipt.json', self.frozen)

    def test_actual_size_reference_finalizer_index_and_observer(self):
        self.bind_actual_facts()
        request = self.prepare()
        outputs = p.k.build_records(self.root, request)
        c = p.k.parse(outputs['coordination.json'])
        self.assertNotIn('delivery_facts', c)
        self.assertEqual(c['schema'], 'qf_knowledge_coordination_references_v2')
        self.assertEqual(c['role'], 'coordination')
        self.assertEqual(c['delivery_facts_reference'], self.frozen['delivery'])
        self.assertEqual(p.local_reference(c['delivery_facts_reference']), FACTS)
        self.assertEqual(c['frozen_manifest'], self.frozen['manifest'])
        self.assertEqual(c['prior_accepted_scopes'], self.native['prior_acceptance'])
        for name in ('canonical_acceptance', 'whole_mission_complete', 'qualified_review_claimed'):
            self.assertIs(c[name], False)
        self.assertTrue(c['next_receiver'])
        self.assertLess(len(outputs['coordination.json']), 12000)
        entries = []
        for role, name in p.k.ROLES.items():
            raw = outputs[name]
            self.assertLessEqual(len(raw), 65536)
            dest = self.root / p.TARGET / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
            entries.append({'role': role, 'path': p.TARGET + '/' + name,
                            'sha256': p.k.sha(raw), 'recorded_at': request['recorded_at']})
        modules = {}
        for row in CONSUMERS['files']:
            self.assertEqual(p.k.sha(row['text'].encode()), row['sha256'])
            mod = types.ModuleType(row['path'])
            mod.__file__ = row['path']
            exec(compile(row['text'], row['path'], 'exec'), mod.__dict__)
            modules[row['path'].rsplit('/', 1)[-1]] = mod
        writer = modules['existing_index_writer.py']; writer.BASE = self.root
        self.assertEqual(next(r['sha256'] for r in CONSUMERS['files'] if r['path'].endswith(p.WRITER)), p.WRITER_SHA)
        for entry in entries:
            writer.validate_entry(entry)
        index = self.root / 'knowledge/delivery-checkpoint.json'
        index.parent.mkdir(exist_ok=True)
        index.write_bytes(p.k.encode({'schema': 'mission-knowledge-index/v1', 'mission': self.root.name, 'entries': entries}))
        # The actual observer dependency hashes role bodies; it never embeds facts.
        mod = modules['mission_live_facts.py']
        virtual_root = self.root.parent / 'hub'
        original_base = virtual_root / '04_reports' / p.M.name
        def reader(path, limit):
            return p.k.read(self.root / path.relative_to(original_base), limit=limit)
        observed = {}
        view = mod.knowledge_records(virtual_root, reader, observed)
        self.assertEqual(view['status'], 'EXPLICIT_REFERENCES')
        self.assertEqual(len(view['records']), 3)
        self.assertTrue(all(r['status'] == 'HASH_BOUND_RECORD_NOT_LIVE_PROBE' for r in view['records']))
        PROOF.update(facts_bytes=len(FACTS), facts_sha256=p.k.sha(FACTS),
                     manifest_sha256=p.k.sha(MANIFEST),
                     role_bytes={name:len(raw) for name,raw in outputs.items()},
                     consumer_status=view['status'], references=view['records'])

    def test_actual_facts_hash_size_fail_closed(self):
        self.bind_actual_facts()
        self.frozen['delivery']['bytes'] -= 1
        self.put('frozen-receipt.json', self.frozen)
        with self.assertRaisesRegex(p.k.Error, 'FROZEN_REFERENCE_SIZE'):
            self.prepare()


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(prior.Interfaces),
        LargeFacts('test_actual_size_reference_finalizer_index_and_observer'),
        LargeFacts('test_actual_facts_hash_size_fail_closed')])
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    receipt = {'at':datetime.now(timezone.utc).isoformat(),'tests':result.testsRun,'pass':result.wasSuccessful(),
        'raw_output':stream.getvalue(),'proof':PROOF,'isolated_only':True,'Hub_writes':0,
        'Google_calls':0,'model_calls':0,'publication_performed':False,
        'consumer_snapshot_sha256':p.k.sha(p.k.read(SNAPSHOT)),
        'sources':{name:p.k.sha(p.k.read(HERE/name)) for name in
                   ('publish_knowledge_r2.py','finish_publication_r2.py','test_interfaces_r2.py')}}
    path=p.save('test-result-r2-'+p.k.sha(p.k.encode(receipt))+'.json',receipt)
    print(stream.getvalue());print(json.dumps({'receipt':str(path),'proof':PROOF}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
