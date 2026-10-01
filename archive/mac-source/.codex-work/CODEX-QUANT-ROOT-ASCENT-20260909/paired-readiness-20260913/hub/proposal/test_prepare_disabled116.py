"""Small local fixtures only; this does not fabricate a final116 release."""
from datetime import datetime, timezone
import importlib.util
import io
import json
from pathlib import Path
import resource
import tempfile
import unittest
import zipfile

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('proposal116',HERE/'prepare_disabled116.py')
g=importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='SYNTHETIC-test-',dir=HERE)
        self.base=Path(self.temp.name)
        self.release=self.base/'SYNTHETIC-release'
        self.release.mkdir()
        self.files={'local_worker_client.py':b'# SYNTHETIC RELEASE FIXTURE, NOT A REAL WORKER\n',
                    'qf_paired_calibration.py':(g.N/'hub/live/10_scripts/qf_paired_calibration.py').read_bytes()}
        self.make_release()

    def tearDown(self):
        self.temp.cleanup()

    def make_release(self,version='V1.1.23.116'):
        for name,data in self.files.items():(self.release/name).write_bytes(data)
        package=self.release/'local-worker-client_windows_v1_v116.zip'
        with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as z:
            for name,data in self.files.items():z.writestr(name,data)
        manifest={'worker_version':version,'capabilities':['research_paired_calibration_v1'],
                  'source_hash':g.sha(self.files['local_worker_client.py']),
                  'package_hash':g.sha(package.read_bytes()),
                  'files':[{'path':n,'sha256':g.sha(b)} for n,b in self.files.items()]}
        data=g.raw(manifest)+b'\n'
        (self.release/'local-worker-client_windows_v1_v116_manifest.json').write_bytes(data)
        cas={'manifest_sha256':g.sha(data),'manifest_identity_sha256':g.sha(g.raw(manifest)),
             'source_sha256':manifest['source_hash'],'package_sha256':manifest['package_hash'],
             'package_members':len(self.files),'independent_acceptance':False}
        (self.release/'CAS_RECEIPT.json').write_bytes(g.raw(cas)+b'\n')

    def test_refresh_only_identity_and_inert_contract(self):
        before={p.name:g.sha(p.read_bytes()) for p in g.PARENT.iterdir() if p.is_file()}
        result=g.generate(self.release,output_dir=self.base/'result')
        out=Path(result['output_dir']);p=g.read(out/'proposal.json');t=g.read(out/'task-template.json')
        program=g.read(out/'program-template.json');old=g.read(g.PARENT/'proposal.json')
        self.assertEqual(t['params']['paired_input'],old['task_template_not_admissible']['params']['paired_input'])
        for key in ('research_identity','research_semantic_sha256','execution_semantics','event_count','parent_lineage'):
            self.assertEqual(p[key],old[key])
        self.assertEqual(p['worker_identity']['version'],'1.1.23.116')
        self.assertIsNone(t['task_id'])
        for key in ('allocation_id','allocation_sha256','reopen_sha256'):
            self.assertIsNone(t['params']['paired_execution_contract'][key])
        for obj in (p,program):
            self.assertFalse(obj['registered']);self.assertFalse(obj['enabled'])
            self.assertIsNone(obj['owner_allocation'])
            self.assertEqual(obj['paired_governance'],{'allocation':None,'reopen':None})
        self.assertTrue(result['refusal']['refused'])
        d=g.read(out/'owner-decision.json')
        self.assertEqual(d['decision_count'],1)
        self.assertEqual(d['limits'],dict(max_executions=1,max_seconds=1800,concurrency=1,
                         model_calls=0,external_paid=0,automatic_retry=False,real_funds=False))
        self.assertEqual(d['registration_precondition']['retire_only_enabled_pointer']['sha256'],g.V10_SHA)
        self.assertEqual(before,{p.name:g.sha(p.read_bytes()) for p in g.PARENT.iterdir() if p.is_file()})

    def test_missing116_fails_without_output(self):
        with self.assertRaises(FileNotFoundError):g.generate(self.base/'missing',output_dir=self.base/'out')
        self.assertFalse((self.base/'out').exists())

    def test_old115_rejected(self):
        self.make_release('V1.1.23.115')
        with self.assertRaisesRegex(ValueError,'final116_version_required'):g.verify_release(self.release)

    def test_changed_core_cannot_self_repin(self):
        self.files['qf_paired_calibration.py']+=b'\n# MUTATED\n'
        self.make_release()
        with self.assertRaisesRegex(ValueError,'frozen_core_changed'):g.verify_release(self.release)

    def test_changed_receipt_rejected(self):
        path=self.release/'CAS_RECEIPT.json';cas=g.read(path);cas['manifest_identity_sha256']='f'*64
        path.write_bytes(g.raw(cas))
        with self.assertRaisesRegex(ValueError,'manifest_identity_hash'):g.verify_release(self.release)

    def test_changed_member_rejected(self):
        (self.release/'local_worker_client.py').write_bytes(b'CHANGED')
        with self.assertRaisesRegex(ValueError,'source_hash'):g.verify_release(self.release)

    def test_other_enabled_registry_never_retired(self):
        registry=g.read(g.N/'hub/live/09_configs/research_programs_v1.json')
        registry['programs'][0]['enabled']=True
        path=self.base/'registry.json';path.write_bytes(g.raw(registry))
        with self.assertRaisesRegex(ValueError,'registry_not_only_expected_v10'):
            g.generate(self.release,output_dir=self.base/'out',registry_snapshot=path)
        self.assertFalse((self.base/'out').exists())

    def test_no_write_outside_proposal_scope(self):
        with self.assertRaisesRegex(ValueError,'output_must_be_new_child'):
            g.generate(self.release,output_dir=g.N/'out-of-scope')


if __name__=='__main__':
    resource.setrlimit(resource.RLIMIT_CPU,(20,20))
    resource.setrlimit(resource.RLIMIT_FSIZE,(32*1024*1024,32*1024*1024))
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RefreshTests))
    output=HERE/'verification'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output.mkdir(parents=True)
    (output/'tests.log').write_text(stream.getvalue())
    (output/'result.json').write_text(json.dumps({'tests':result.testsRun,'failures':len(result.failures),
        'errors':len(result.errors),'synthetic_only':True,'real116_release_used':False,
        'generator_sha256':g.sha((HERE/'prepare_disabled116.py').read_bytes()),
        'peak_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},indent=2))
    print(stream.getvalue());print(output)
    raise SystemExit(not result.wasSuccessful())
