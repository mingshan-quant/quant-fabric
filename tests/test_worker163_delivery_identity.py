"""Offline163 staged identity checks; no runtime, network or operational calls."""
import ast
import hashlib
import json
from pathlib import Path
import stat
import unittest

ROOT=Path(__file__).resolve().parents[1]
E=ROOT/'evidence/factory-recovery-20261009/worker163'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def j(path):return json.loads(path.read_bytes())

class Worker163DeliveryTests(unittest.TestCase):
    def test_source_mapping(self):
        index=j(E/'SOURCE_INDEX.json')
        self.assertEqual(index['file_count'],len(index['files']))
        for row in index['files']:
            path=ROOT/row['target']
            self.assertTrue(path.resolve().is_relative_to(ROOT))
            raw=path.read_bytes()
            self.assertEqual((len(raw),sha(raw)),(row['bytes'],row['sha256']),row['target'])

    def test_runtime_and_member_delta(self):
        build=j(E/'build.json');delta=j(E/'MEMBER_DELTA.json')
        self.assertEqual(len(delta['unchanged']),69);self.assertEqual(len(delta['changed']),3)
        for name in build['changed']:
            raw=(ROOT/'runtime/worker'/name).read_bytes()
            self.assertEqual(sha(raw),build['source_pins'][name]);ast.parse(raw)
        self.assertEqual(stat.S_IMODE((ROOT/'runtime/worker/local_worker_client.py').stat().st_mode),0o755)
        self.assertEqual(build['actual_private162_sha256'],
                         '93363c3fd4ecc03695938a71a709698d5010640a9bf32efcefe67377a35fe8ca')
        self.assertTrue(build['cloud_private_helper_not_deployed'])
        helper=(ROOT/'runtime/worker/qf_windows_private_maintenance.py').read_bytes()
        prior=helper.replace(b'preflight-20261009-v10',b'preflight-20261009-v9').replace(b'private-preflight-010',b'private-preflight-009')
        self.assertEqual(sha(prior),build['actual_private162_sha256'])

    def test_harness_and_no_large_duplicates(self):
        index=j(E/'SOURCE_INDEX.json');targets={r['target'] for r in index['files']}
        for name,digest in index['harness_preserved'].items():
            self.assertNotIn(name,targets)
            if (ROOT/name).exists():self.assertEqual(sha((ROOT/name).read_bytes()),digest)
        self.assertFalse(list(E.rglob('*.zip')))
        self.assertFalse((E/'runtime').exists())
        self.assertEqual(index['native010'],'NOT_INCLUDED_PENDING_MAIN')

    def test_source_manifest_and_independent_binding(self):
        raw=(E/'metadata/delivery-definition.json').read_bytes()
        self.assertEqual(sha(raw),'210d3d2bfddc06fe1ecefb541cd20dae066edefdbc3bdadd70020d2ad4b5718a')
        d=json.loads(raw)
        self.assertEqual((d['total_files'],d['total_bytes']),(25,213507))
        self.assertEqual(d['commit'],'deddd3ee2ad741523b83f7d01754f191c19ee4a2')
        r=j(E/'independent/source/RESULTS.json')
        self.assertTrue(r['source_scope_qualified']);self.assertEqual(r['blocking_findings'],[])
        self.assertEqual(r['manifest_sha256'],sha(raw))
        self.assertEqual(r['source_sha256'],sha((ROOT/'runtime/worker/qf_system_executable_custody.py').read_bytes()))

    def test_package_and_caller_qualification(self):
        p=E/'independent/package/results.json';q=E/'independent/package/maintenance-ingestion-163.json'
        self.assertEqual(sha(p.read_bytes()),'6cff40253a5bcc545906afdb195c7cfbe2d60266c860301867971132b19d00a5')
        self.assertEqual(sha(q.read_bytes()),'60472cd77a4b4d27c36eb905ba4a7aee19782e6d5f048dad3d091a3c361eb7d4')
        pr=j(p);review=j(q);build=j(E/'build.json')
        self.assertEqual(pr['package_sha256'],build['package_sha256'])
        self.assertEqual(review['package_review_sha256'],sha(p.read_bytes()))
        for name,digest in review['caller_sha256'].items():
            path=E/'caller-r2'/name if name=='run_maintenance010.py' else E/name
            self.assertEqual(sha(path.read_bytes()),digest)
        self.assertFalse(review['Hermes_signature']);self.assertFalse(review['Registry_signature'])
        self.assertFalse(review['resource_grant']);self.assertFalse(review['research_or_trading_authorized'])
        self.assertEqual(review['sole_issuer_thread_id'],'019e40ff-ce83-7791-9a83-5768cfa08586')

    def test_actual_publication_not_native(self):
        build=j(E/'build.json');p=j(E/'publication.json')
        self.assertEqual(p['phase'],'PUBLISHED_PENDING_NATIVE_ACTIVATION')
        self.assertEqual(p['package_sha256'],build['package_sha256'])
        self.assertEqual(p['manifest_sha256'],build['manifest_sha256'])
        self.assertEqual(p['review_sha256'],sha((E/'independent/package/results.json').read_bytes()))
        self.assertFalse(p['formal_hermes_acceptance']);self.assertEqual(p['new_economic_results'],0)
        self.assertEqual(j(E/'SOURCE_INDEX.json')['native010'],'NOT_INCLUDED_PENDING_MAIN')

    def test_unique010_and_raw_budget(self):
        b=j(E/'build.json');p=E/b['payload']['filename'];self.assertEqual(sha(p.read_bytes()),b['payload']['sha256'])
        self.assertEqual(j(p)['require_worker_version'],'1.1.23.163')
        self.assertEqual(j(p)['params']['maintenance_contract'],'qf-windows-private-preflight-20261009-v10')
        self.assertFalse(list(E.glob('*preflight-009.json')));self.assertFalse(list(E.glob('*preflight-008.json')))
        case=j(E/'collector-r2-tests/summary.json')['cases']['17_unique_256KiB_reports']
        self.assertEqual((case['reads'],case['bytes']),(16,4194304))
        self.assertEqual(case['last_error'],'small_report_budget_exceeded')

    def test_native010_append_identity_and_wires(self):
        index=j(E/'SOURCE_INDEX_NATIVE010.json')
        self.assertEqual(index['file_count'],10)
        for row in index['files']:
            raw=(ROOT/row['target']).read_bytes()
            self.assertEqual((len(raw),sha(raw)),(row['bytes'],row['sha256']))
        self.assertEqual(index['capture_sha256'],'82fc512a2ad6291bea4c9a3c3278a16cc594213519252969641eeefab12d88c3')
        for mode in ('dryrun','ingest'):
            r=j(E/(mode+'-010.result.json'))
            self.assertEqual(r['state'],'RETURNED_CONFIRMED')
            for key,suffix in [('intent_sha256','.intent.json'),('stdout_sha256','.stdout'),('stderr_sha256','.stderr')]:
                self.assertEqual(r[key],sha((E/(mode+'-010'+suffix)).read_bytes()))
        d=j(E/'dryrun-010.stdout')['manifest']
        self.assertIsNone(d['canonical_transaction']);self.assertEqual(d['post_write_confirmations'],[])
        self.assertEqual(j(E/'ingest-010.result.json')['canonical_commit'],6724)

    def test_native_success_is_not_private_channel_qualification(self):
        cap=j(E/'NATIVE010-6724-6736.json');self.assertEqual(len(cap['rows']),9)
        self.assertEqual([r['commit_seq'] for r in cap['rows'] if r['payload'].get('status')=='claimed'],[6729])
        self.assertEqual([(r['commit_seq'],r['payload']['status']) for r in cap['rows'] if r['ledger_path'].endswith('/results.jsonl')],[(6734,'success')])
        self.assertEqual(len(cap['small_evidence_reports']),2)
        for report in cap['small_evidence_reports']:
            raw=report['raw_utf8'].encode('utf-8')
            self.assertEqual((len(raw),sha(raw)),(report['bytes'],report['declared_sha256']))
        p=cap['small_evidence_reports'][0]['payload'];self.assertTrue(p['status_ok'])
        self.assertEqual(p['query_run']['pid'],13244)
        self.assertEqual(p['query_run']['whole_job']['active_processes'],0)
        self.assertEqual(p['query_run']['whole_job']['root_returncode'],0)
        self.assertTrue(p['interactive_sessions']['local_login_verified'])
        self.assertFalse(p['private_channel_qualified']);self.assertFalse(p['windows_tailscale_login_qualified'])
        self.assertFalse(p['install_invoked']);self.assertFalse(p['scope_complete'])
        self.assertEqual(p['snapshot']['capability']['installation_state'],'NotPresent')
        self.assertTrue(all(r['state']=='MISSING' for r in p['snapshot']['services']))
        self.assertTrue(all(r['state']=='MISSING' and r['content_read'] is False for r in p['ssh_key_metadata']))
        self.assertTrue(cap['small_evidence_reports'][1]['payload']['current_task_terminal_released'])

    def test_actual163_activation_binding(self):
        a=j(E/'ACTIVATION_READBACK.json')['worker'];b=j(E/'build.json')
        self.assertEqual(a['worker_version'],'1.1.23.163');self.assertEqual(a['runtime_pid'],9972)
        self.assertEqual(a['runtime_instance_id'],'bea6c70bf0624d63baadb3d0e799a812')
        self.assertEqual(a['package_hash'],b['package_sha256']);self.assertEqual(a['runtime_source_hash'],b['source_hash'])

if __name__=='__main__':unittest.main()
