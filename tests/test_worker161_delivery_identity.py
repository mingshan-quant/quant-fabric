"""Offline import identity checks; never import or execute worker/business code."""
import hashlib
import json
from pathlib import Path
import stat
import unittest

ROOT=Path(__file__).resolve().parents[1]
E=ROOT/'evidence/factory-recovery-20261009/worker161'
sha=lambda b:hashlib.sha256(b).hexdigest()

class Worker161DeliveryTests(unittest.TestCase):
    def test_imported_originals(self):
        for name in ('SOURCE_INDEX.json','SOURCE_INDEX_NATIVE008.json','SOURCE_INDEX_NATIVE_REVIEW.json'):
            index=json.loads((E/name).read_text())
            self.assertEqual(index['file_count'],len(index['files']))
            for row in index['files']:
                path=ROOT/row['target']
                self.assertTrue(path.resolve().is_relative_to(ROOT))
                raw=path.read_bytes()
                self.assertEqual(len(raw),row['bytes'],row['target'])
                self.assertEqual(sha(raw),row['sha256'],row['target'])

    def test_three_runtime_identities_and_mode(self):
        index=json.loads((E/'SOURCE_INDEX.json').read_text())
        self.assertEqual(len(index['source_pins']),3)
        for name,digest in index['source_pins'].items():
            self.assertEqual(sha((ROOT/'runtime/worker'/name).read_bytes()),digest)
        self.assertEqual(stat.S_IMODE((ROOT/'runtime/worker/local_worker_client.py').stat().st_mode),0o755)

    def test_harness_not_adopted_by_import(self):
        index=json.loads((E/'SOURCE_INDEX.json').read_text())
        targets={r['target'] for r in index['files']}
        for name,digest in index['harness_preserved'].items():
            self.assertNotIn(name,targets)
            # Untracked local assets are deliberately absent in a fresh clone.
            if (ROOT/name).exists():
                self.assertEqual(sha((ROOT/name).read_bytes()),digest)

    def test_independent_r2_review_exact_code(self):
        review=json.loads((E/'independent-review/recovery-r2/recovery-review.json').read_text())
        for key,name in (('runner_sha256','recovery008_r2.py'),('collector_sha256','collect008_recovery_r2.py'),
                         ('fixed_inputs_sha256','FIXED_INPUTS.json')):
            self.assertEqual(sha((E/'recovery-r2'/name).read_bytes()),review[key])
        self.assertFalse(review['paid_authorized'])
        self.assertFalse(review['research_authorized'])
        self.assertIn('Main exclusive',review['concurrency_scope'])

    def test_native_failure_not_promoted(self):
        raw=(E/'recovery-r2/NATIVE008-R2-6681-6685.json').read_bytes()
        self.assertEqual(sha(raw),'a8662da9f563ad08092a78da7f6d6e263c6d619cf942599e5b1f587fd9670ce2')
        capture=json.loads(raw)
        results=[r for r in capture['rows'] if r['ledger_path'].endswith('/results.jsonl')]
        claims=[r for r in capture['rows'] if r['payload'].get('status')=='claimed']
        self.assertEqual(len(results),1);self.assertEqual(len(claims),1)
        self.assertEqual(results[0]['payload']['status'],'failed')
        self.assertEqual(results[0]['commit_seq'],6685);self.assertEqual(claims[0]['commit_seq'],6683)
        report=capture['small_evidence_reports'][0]
        self.assertEqual(sha(report['raw_utf8'].encode()),report['declared_sha256'])
        self.assertEqual(len(report['raw_utf8'].encode()),11947)
        self.assertFalse(report['payload']['status_ok'])
        receipt=json.loads((E/'NATIVE008_RECEIPT.json').read_text())
        self.assertFalse(receipt['native_private_qualification_passed'])
        self.assertEqual(receipt['new_economic_results'],0)

    def test_invocation_wire_hashes(self):
        for mode in ('dryrun','ingest'):
            prefix=E/'recovery-r2'/f'{mode}-008-r2'
            result=json.loads(Path(str(prefix)+'.result.json').read_text())
            for key,suffix in (('intent_sha256','.intent.json'),('stdout_sha256','.stdout'),('stderr_sha256','.stderr')):
                self.assertEqual(result[key],sha(Path(str(prefix)+suffix).read_bytes()))
            self.assertEqual(result['state'],'RETURNED_CONFIRMED')

if __name__=='__main__':unittest.main()
