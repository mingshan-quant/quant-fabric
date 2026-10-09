"""Offline exact import identity tests; no business/runtime imports or dispatch."""
import hashlib
import json
from pathlib import Path
import stat
import unittest

ROOT=Path(__file__).resolve().parents[1]
E=ROOT/'evidence/factory-recovery-20261009/worker162'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def j(path):return json.loads(path.read_bytes())

class Worker162DeliveryTests(unittest.TestCase):
    def assert_historical_runtime(self,row):
        name=Path(row['target']).name
        old_manifest=E/'local-worker-client_windows_v1.1.23.162_manifest.json'
        prior={r['path']:r for r in j(old_manifest)['files']}[name]
        self.assertEqual((row['bytes'],row['sha256']),(prior['size_bytes'],prior['sha256']))
        successor=E.parent/'worker163'
        build=j(successor/'build.json')
        self.assertEqual(build['baseline_manifest_sha256'],sha(old_manifest.read_bytes()))
        change={r['path']:r for r in j(successor/'MEMBER_DELTA.json')['changed']}[name]
        self.assertEqual(change['before_sha256'],row['sha256'])
        self.assertEqual(sha((ROOT/row['target']).read_bytes()),change['after_sha256'])

    def test_source_mapping_and_bytes(self):
        for name in ('SOURCE_INDEX.json','SOURCE_INDEX_NATIVE_REVIEW.json'):
            index=j(E/name)
            self.assertEqual(index['file_count'],len(index['files']))
            for row in index['files']:
                if row['target'].startswith('runtime/worker/'):
                    self.assert_historical_runtime(row)
                    continue
                path=ROOT/row['target']
                self.assertTrue(path.resolve().is_relative_to(ROOT))
                data=path.read_bytes()
                self.assertEqual((len(data),sha(data)),(row['bytes'],row['sha256']),row['target'])

    def test_runtime_and_untracked_harness(self):
        build=j(E/'build.json');index=j(E/'SOURCE_INDEX.json')
        self.assertEqual(len(build['changed']),3)
        self.assertEqual(build['preserved_files'],69)
        for name in build['changed']:
            row=next(r for r in index['files'] if r['target']=='runtime/worker/'+name)
            self.assertEqual(row['sha256'],build['source_pins'][name])
            self.assert_historical_runtime(row)
        self.assertEqual(stat.S_IMODE((ROOT/'runtime/worker/local_worker_client.py').stat().st_mode),0o755)
        targets={r['target'] for r in index['files']}
        for name,digest in index['harness_preserved'].items():
            self.assertNotIn(name,targets)
            if (ROOT/name).exists():self.assertEqual(sha((ROOT/name).read_bytes()),digest)
        self.assertFalse(list(E.rglob('*.zip')))

    def test_published_and_activated_identity(self):
        b=j(E/'build.json');p=j(E/'publication.json');a=j(E/'ACTIVATION_READBACK.json')['worker']
        self.assertEqual(p['package_sha256'],b['package_sha256'])
        self.assertEqual(a['package_hash'],b['package_sha256'])
        self.assertEqual(a['runtime_source_hash'],b['source_hash'])
        self.assertEqual(a['worker_version'],'1.1.23.162')
        self.assertEqual(a['runtime_instance_id'],a['worker_generation'])
        self.assertEqual(p['review_sha256'],sha((E/'independent/package/results.json').read_bytes()))

    def test_actual_caller_review_and_wires(self):
        q=j(E/'independent/caller-r2/maintenance-ingestion-162.json')
        self.assertEqual(sha((E/'independent/caller-r2/maintenance-ingestion-162.json').read_bytes()),
                         '08508283ac2e3185293d845a1c6c654bd30ac701012fb9b0a131324b8631c3fd')
        for name,digest in q['caller_sha256'].items():
            path=E/'caller-r2'/name if name=='run_maintenance009.py' else E/name
            self.assertEqual(sha(path.read_bytes()),digest)
        self.assertEqual(q['package_review_sha256'],sha((E/'independent/package/results.json').read_bytes()))
        for mode in ('dryrun','ingest'):
            r=j(E/(mode+'-009.result.json'))
            for key,suffix in [('intent_sha256','.intent.json'),('stdout_sha256','.stdout'),('stderr_sha256','.stderr')]:
                self.assertEqual(r[key],sha((E/(mode+'-009'+suffix)).read_bytes()))
            self.assertEqual(r['state'],'RETURNED_CONFIRMED')
        d=j(E/'dryrun-009.stdout')['manifest']
        self.assertIsNone(d['canonical_transaction']);self.assertEqual(d['post_write_confirmations'],[])

    def test_r1_held_and_r2_not_native_approval(self):
        old=j(E/'independent/package/CALLER009_R1_HELD.json')
        self.assertEqual(old['verdict'],'HELD_CALLER_R2_REQUIRED')
        self.assertEqual(old['runner_sha256'],sha((E/'run_maintenance009.py').read_bytes()))
        q=j(E/'independent/caller-r2/maintenance-ingestion-162.json')
        self.assertFalse(q['resource_grant']);self.assertFalse(q['Hermes_signature'])
        self.assertFalse(q['research_or_trading_authorized'])

    def test_native_failed_subsystem_not_root(self):
        raw=(E/'NATIVE009-6696-6703.json').read_bytes()
        self.assertEqual(sha(raw),'79b9a0a7051912f2a0d1f35654022c66cbc8aaacb7afa7658c4624561d85e370')
        cap=json.loads(raw)
        claims=[r for r in cap['rows'] if r['payload'].get('status')=='claimed']
        results=[r for r in cap['rows'] if r['ledger_path'].endswith('/results.jsonl')]
        self.assertEqual([r['commit_seq'] for r in claims],[6699])
        self.assertEqual([(r['commit_seq'],r['payload']['status']) for r in results],[(6701,'failed')])
        report=cap['small_evidence_reports'][0]
        self.assertEqual(sha(report['raw_utf8'].encode()),report['declared_sha256'])
        p=report['payload'];self.assertFalse(p['status_ok']);self.assertFalse(p['private_channel_qualified'])
        failure=p['system_executable_custody']['acl_failure']
        self.assertEqual(failure['object_path'].casefold(),r'c:\windows\system32\catroot\{f750e6c3-38ee-11d1-85e5-00c04fc295ee}')
        self.assertEqual(failure['first_rejected_ace']['sid'],'S-1-5-80-242729624-280608522-2219052887-3187409060-2225943459')
        q=j(E/'independent/native009/RESULTS.json')
        self.assertEqual(q['verdict'],'ACTUAL009_FAILED_ACL_SUBSYSTEM_DIRECTORY_NOT_NATIVE_QUALIFIED')
        self.assertEqual(q['cost']['economic_results'],0)

if __name__=='__main__':unittest.main()
