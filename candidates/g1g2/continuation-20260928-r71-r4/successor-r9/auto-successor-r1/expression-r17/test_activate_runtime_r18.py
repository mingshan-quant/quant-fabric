import copy
import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).with_name('activate_runtime_r18.py')
spec=importlib.util.spec_from_file_location('activation',path)
A=importlib.util.module_from_spec(spec);spec.loader.exec_module(A)
class ActivationTest(unittest.TestCase):
    def setUp(self):
        self.policy=dict(path='policy.json',sha256='a'*64)
        self.migration=dict(path='migration.json',sha256='b'*64)
        self.descriptor=dict(path='material.json',sha256='c'*64)
        self.registry=dict(programs=[{'unchanged':True}],development_supply=dict(
            enabled=True,**self.policy,consumer_migration=self.migration,
            material_reopen_admission_enabled=False,initial_material={'retained':'original'}))
    def run_transform(self):
        return A.transform(self.registry,self.policy,self.migration,self.descriptor)
    def test_only_pointer_transition(self):
        original=copy.deepcopy(self.registry);value,changed=self.run_transform()
        self.assertTrue(changed);self.assertEqual(self.registry,original)
        self.assertEqual(value['programs'],original['programs'])
        self.assertEqual(value['development_supply']['initial_material'],{'retained':'original'})
        self.assertEqual(value['development_supply']['material_reopen'],self.descriptor)
    def test_identical_replay_no_change(self):
        self.registry,_=self.run_transform();_,changed=self.run_transform();self.assertFalse(changed)
    def test_other_revision_not_latest_wins(self):
        self.registry,_=self.run_transform()
        self.registry['development_supply']['material_reopen']['sha256']='d'*64
        with self.assertRaisesRegex(ValueError,'not_latest_file'):self.run_transform()
    def test_no_implicit_hold(self):
        del self.registry['development_supply']['material_reopen_admission_enabled']
        with self.assertRaisesRegex(ValueError,'explicit_hold'):self.run_transform()
    def test_historical_pointer_conflict(self):
        self.registry['development_supply']['material_reopen']=self.descriptor
        with self.assertRaisesRegex(ValueError,'explicit_hold'):self.run_transform()
    def test_other_grant_rejected(self):
        self.registry['development_supply']['sha256']='e'*64
        with self.assertRaisesRegex(ValueError,'same_policy'):self.run_transform()
    def test_wrong_migration_rejected(self):
        self.registry['development_supply']['consumer_migration']={}
        with self.assertRaisesRegex(ValueError,'exact_accepted'):self.run_transform()
    def test_disabled_rejected(self):
        self.registry['development_supply']['enabled']=False
        with self.assertRaisesRegex(ValueError,'same_policy'):self.run_transform()
if __name__=='__main__':unittest.main()
