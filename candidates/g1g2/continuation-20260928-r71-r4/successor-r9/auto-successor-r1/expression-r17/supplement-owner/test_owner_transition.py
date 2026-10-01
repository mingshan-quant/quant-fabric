"""Isolated transition failures; never touch Hub, services, or economic ledgers."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent

def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

D = load('deploy_accepted')
P = load('runtime_probe')

class HoldAndEnvelope(unittest.TestCase):
    def test_hold_is_not_admission(self):
        old = dict(enabled=True, path='policy', sha256='pin', initial_material={'path':'initial'},
                   material_reopen={'path':'old'}, material_reopen_admission_enabled=True)
        before = copy.deepcopy(old)
        held = D.held_pointer(old, {'path':'accepted'})
        self.assertEqual(old, before)
        self.assertFalse(held['material_reopen_admission_enabled'])
        self.assertNotIn('material_reopen', held)
        self.assertEqual(held['initial_material'], old['initial_material'])

    def test_explicit_hold_probe(self):
        self.assertFalse(P.material_pointer({'material_reopen_admission_enabled':False}, {'path':'new'}))

    def test_exact_enabled_revision(self):
        ref = {'path':'new','sha256':'pin'}
        self.assertTrue(P.material_pointer(dict(material_reopen_admission_enabled=True,
                                                material_reopen=ref), ref))

    def test_invalid_pointer_states(self):
        for pointer in ({}, {'material_reopen_admission_enabled':True},
                        {'material_reopen_admission_enabled':False,'material_reopen':{'path':'new'}},
                        {'material_reopen_admission_enabled':True,'material_reopen':{'path':'other'}}):
            with self.subTest(pointer=pointer), self.assertRaises(ValueError):
                P.material_pointer(pointer, {'path':'new'})

    def test_actual_envelope_nonce_no_top_level_context(self):
        class Supply:
            @staticmethod
            def digest(value):
                return D.sha(json.dumps(value,sort_keys=True).encode())
        policy={'policy_id':'p'}; context={'material':{'event_time':123}}
        task={'params':{'challenge_nonce':Supply.digest(
            {'policy':Supply.digest(policy),'sequence':2,'context':context})[:32]}}
        P.task_binding(Supply, policy, context, task)
        changed=copy.deepcopy(context);changed['material']['event_time']=124
        with self.assertRaises(ValueError):P.task_binding(Supply,policy,changed,task)
        changed_task=copy.deepcopy(task);changed_task['params']['challenge_nonce']='0'*32
        with self.assertRaises(ValueError):P.task_binding(Supply,policy,context,changed_task)

class PhysicalManifest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.root_patch=patch.object(D,'ROOT',self.root);self.root_patch.start()
        self.path=self.root/'candidate.py';self.path.write_bytes(b'qualified\n')
        self.row={**D.ref(self.path),'bytes':len(self.path.read_bytes())}

    def tearDown(self):
        self.root_patch.stop();self.tmp.cleanup()

    def test_exact_file(self):D.verify_manifest_files({'files':[self.row]})

    def test_mutation_fails(self):
        self.path.write_bytes(b'mutated\n')
        with self.assertRaises(ValueError):D.verify_manifest_files({'files':[self.row]})

    def test_wrong_bytes(self):
        with self.assertRaises(ValueError):D.verify_manifest_files({'files':[{**self.row,'bytes':999}]})

    def test_duplicate_fails(self):
        with self.assertRaises(ValueError):D.verify_manifest_files({'files':[self.row,self.row]})

    def test_path_escape_fails(self):
        with self.assertRaises(ValueError):D.checked({'path':'../escape','sha256':'x'})

    def test_symlink_fails(self):
        linked=self.root/'link';linked.symlink_to(self.path)
        with self.assertRaises(ValueError):D.raw(linked)

class AffectedCodeRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.retained=D.retained_helpers()
        self.retained.OUT=self.root/'evidence'
        self.entry=self.root/'entry.py';self.entry.write_bytes(b'print("BASELINE_BEHAVIOR_OK")\n')
        self.original=self.entry.read_bytes();self.mode=self.entry.stat().st_mode & 0o777
        self.registry=self.root/'registry.json';self.before=b'{"revision":"before"}\n'
        self.after=b'{"revision":"held","admission":false}\n';self.registry.write_bytes(self.after)
        self.current=b'print("CANDIDATE_BEHAVIOR")\n';self.entry.write_bytes(self.current)
        self.ledger=self.root/'economic-original';self.ledger.write_bytes(b'APPEND_ONLY_SENTINEL\n')
        self.retained.stop_owners=lambda:None
        self.retained.command=lambda *a,**kw:''
        self.retained.owner_readiness_budget=lambda:90
        def healthy(seconds):
            result=subprocess.run([sys.executable,'-B',str(self.entry)],capture_output=True,text=True,check=True)
            if result.stdout!='BASELINE_BEHAVIOR_OK\n':raise ValueError('baseline_behavior_not_restored')
            return {'isolated_baseline_stdout':result.stdout,'real_services_observed':False}
        self.retained.start_owners_serialized=healthy
        self.helpers=patch.object(D,'retained_helpers',lambda:self.retained);self.helpers.start()

    def tearDown(self):self.helpers.stop();self.tmp.cleanup()

    def recover(self,started=True):
        return D.recover({self.entry:(self.original,self.mode)},self.registry,self.before,self.after,
            started,RuntimeError('controlled_failure'),{self.entry:self.current})

    def test_recovery_executes_restored_behavior(self):
        result=self.recover()
        self.assertEqual(result['status'],'AFFECTED_CODE_AND_OWNERS_RESTORED')
        self.assertEqual(self.entry.read_bytes(),self.original)
        self.assertEqual(self.registry.read_bytes(),self.before)
        self.assertEqual(self.ledger.read_bytes(),b'APPEND_ONLY_SENTINEL\n')
        self.assertFalse(result['database_restored'])
        self.assertTrue(Path(result['receipt_path']).is_file())

    def test_registry_concurrent_change_preserved(self):
        concurrent=b'{"revision":"unrelated-new-write"}\n';self.registry.write_bytes(concurrent)
        result=self.recover()
        self.assertEqual(result['status'],'RECOVERY_REQUIRED')
        self.assertIn('restore',result['recovery_errors'])
        self.assertEqual(self.registry.read_bytes(),concurrent)

    def test_source_concurrent_change_preserved(self):
        concurrent=b'print("UNRELATED_NEW_WRITE")\n';self.entry.write_bytes(concurrent)
        result=self.recover()
        self.assertEqual(result['status'],'RECOVERY_REQUIRED')
        self.assertEqual(self.entry.read_bytes(),concurrent)

    def test_before_write_failure_restarts_original_only(self):
        self.entry.write_bytes(self.original);self.registry.write_bytes(self.before)
        result=self.recover(started=False)
        self.assertEqual(result['status'],'AFFECTED_CODE_AND_OWNERS_RESTORED')
        self.assertFalse(result['writes_started'])

    def test_restart_failure_not_reported_as_restored(self):
        def failed(seconds):raise RuntimeError('controlled_restart_failure')
        self.retained.start_owners_serialized=failed
        result=self.recover()
        self.assertEqual(result['status'],'RECOVERY_REQUIRED')
        self.assertIn('restart_or_health',result['recovery_errors'])

    def test_distinct_immutable_runtime_manifest(self):
        with patch.object(D,'ROOT',self.root),patch.object(D,'HERE',self.root),patch.object(D,'OUT',self.root/'review'):
            D.OUT.mkdir();parent=D.OUT/'manifest.json';parent.write_bytes(b'{"scope":"qualified"}\n')
            receipt=self.root/'deployment.json';receipt.write_bytes(b'{"admission":false}\n')
            probe=self.root/'probe.json';probe.write_bytes(b'{"model_called":false}\n')
            manifest={'manifest_id':'same-mission-qualified','files':[]}
            ref=D.runtime_review(manifest,{'path':'real-actor','sha256':'external'},receipt,probe)
            self.assertNotEqual(self.root/ref['path'],parent)
            first=(self.root/ref['path']).read_bytes()
            self.assertFalse(json.loads(first)['material_reopen_admission_enabled'])
            self.assertEqual(parent.read_bytes(),b'{"scope":"qualified"}\n')
            self.assertEqual(D.runtime_review(manifest,{'path':'real-actor','sha256':'external'},receipt,probe),ref)
            receipt.write_bytes(b'{"changed":true}\n')
            with self.assertRaises(ValueError):D.runtime_review(manifest,{'path':'real-actor','sha256':'external'},receipt,probe)

if __name__=='__main__':unittest.main(verbosity=2)
