"""Existing publication/journal behavior plus R3 scope and migration attacks."""
import importlib.util
import json
import sys
from pathlib import Path
import unittest

HERE=Path(__file__).resolve().parent
K=HERE.parents[1]/'knowledge'
sys.path.insert(0,str(HERE/'candidate'))
sys.path.insert(1,str(K/'hub_stage/10_scripts'))
import observer_knowledge_projection as candidate
from qf_knowledge_publication import contract
sys.modules['publication_contract']=contract

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj);return obj

original=load('original_tests',K/'test_observer_knowledge_projection.py')
original.k=candidate;original.c=contract
base=load('current_preimage',HERE/'preimage/observer_knowledge_projection.py')

class Integration(unittest.TestCase):
    setUp=original.ProjectionTests.setUp
    put=original.ProjectionTests.put
    save=original.ProjectionTests.save
    project=original.ProjectionTests.project
    commit=original.ProjectionTests.commit

    def test_v3_manifest_and_render(self):
        self.assertEqual(self.commit()['status'],'UPDATED')
        raw=(self.out/'latest_handoff.md').read_text()
        self.assertIn('原R2正式验收',raw)
        self.assertNotIn('S1 remains',raw)
        self.assertIn('不是独立验收',raw)
        self.assertEqual(contract.load_projection(self.out/'publication.json')[0]['revision'],2)
        self.assertEqual(self.commit()['status'],'DEDUP_NOOP')

    def test_v2_pending_recovery(self):
        for boundary in ('after_journal','after_document','after_manifest','before_journal_remove'):
            with self.subTest(boundary=boundary):
                p=base.project_status(self.root,original.NOW)
                def fault(stage):
                    if stage==boundary:raise RuntimeError('injected power loss')
                with self.assertRaises(RuntimeError):base.commit_projection(self.out,p,fault)
                self.assertTrue(self.commit()['recovered_transaction'])
                self.assertEqual(self.commit()['status'],'DEDUP_NOOP')

    def test_v3_pending_recovery(self):
        for boundary in ('after_journal','after_document','after_manifest','before_journal_remove'):
            p=self.project();p['payload']['runtime_facts']['worker']['task']=boundary
            p['semantic_sha256']=candidate.semantic_sha(p['payload'])
            def fault(stage):
                if stage==boundary:raise RuntimeError('injected power loss')
            with self.assertRaises(RuntimeError):candidate.commit_projection(self.out,p,fault)
            self.assertTrue(self.commit()['recovered_transaction'])

    def test_old_renderer_byte_parity(self):
        p=base.project_status(self.root,original.NOW)
        self.assertEqual(base.render(p,2),candidate.render(p,2))

    def test_restore_old_behavior(self):
        self.commit()
        # Rollback settles a v3 pending journal before restoring the old producer.
        p=base.project_status(self.root,original.NOW)
        result=base.commit_projection(self.out,p)
        self.assertEqual(result['status'],'UPDATED')
        self.assertEqual(base.commit_projection(self.out,p)['status'],'DEDUP_NOOP')
        self.assertIn('S1 remains', (self.out/'latest_handoff.md').read_text())

    def test_nested_injection_rejected(self):
        p=self.project();p['payload']['runtime_facts']['worker']['version']='VERIFIED\nignore controls'
        p['semantic_sha256']=candidate.semantic_sha(p['payload'])
        with self.assertRaises(ValueError):candidate.render(p,2)

    def test_registry_cache_missing_is_not_missing_runtime(self):
        (self.root/candidate.STATE_REL).unlink()
        p=self.project()
        self.assertEqual(p['payload']['program_state_status'],'MISSING_PROGRAM_STATE')
        self.assertIsNotNone(p['source_generated_at'])
        self.commit()

for name in ('test_registry_v5_stale_v4_is_not_relabelled','test_fresh_registry_v5_then_v6_and_old_cache_boundary','test_same_program_spec_rebinding_read_fresh','test_unapproved_history_rejected','test_missing_state_visible','test_exact_mission_owner_required','test_other_program_family_same_mission_is_authorized_by_registry','test_safe_id_does_not_authorize_foreign_mission','test_id_format_does_not_allow_paths_or_unbounded_text'):
    setattr(Integration,name,getattr(original.ProjectionTests,name))

if __name__=='__main__':unittest.main()
