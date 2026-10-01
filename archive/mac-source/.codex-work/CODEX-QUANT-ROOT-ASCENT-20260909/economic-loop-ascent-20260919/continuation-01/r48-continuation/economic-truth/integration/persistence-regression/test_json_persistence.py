"""Additive regression proof; old frozen candidate and its tests are preserved."""
import copy
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
import test_integration as old_tests

SOURCE=(BASE/'governance_feedback_v2_candidate.py').read_text()
OLD='result_keys=list(results)'
NEW='result_keys=[list(key) for key in results]'
if SOURCE.count(OLD)!=1:raise ValueError('expected_frozen_candidate_identity')
FIXED=types.ModuleType('json_native_feedback_candidate')
exec(compile(SOURCE.replace(OLD,NEW),'<one-line-json-native-fix>','exec'),FIXED.__dict__)


class PersistenceTests(unittest.TestCase):
    def test_reproduces_old_memory_pass_disk_failure(self):
        old=old_tests.feedback.project_history(old_tests.history())
        self.assertEqual(old,copy.deepcopy(old))
        self.assertNotEqual(old,json.loads(json.dumps(old)))
        self.assertTrue(all(isinstance(key,tuple) for key in old[0]['decision_reference']['result_keys']))

    def test_actual_nine_round_json_roundtrip(self):
        actual=FIXED.project_history(old_tests.history())
        self.assertEqual(actual,json.loads(json.dumps(actual)))
        self.assertTrue(all(isinstance(key,list) for key in actual[0]['decision_reference']['result_keys']))

    def test_all_six_children_roundtrip_and_frozen_bytes(self):
        for child in range(1,7):
            rows=old_tests.future_rows(child*2)
            old=old_tests.feedback.project_history(rows)
            fixed=FIXED.project_history(rows)
            self.assertEqual(old_tests.supply.encoded(old),old_tests.supply.encoded(fixed))
            self.assertEqual(old_tests.supply.digest(old),old_tests.supply.digest(fixed))
            self.assertEqual(fixed,json.loads(json.dumps(fixed)))
            with patch.object(old_tests.feedback,'project_history',FIXED.project_history):
                task,context=old_tests.task_for(rows,child)
                before=copy.deepcopy(context)
                params=old_tests.REQUEST['task']['params']
                observations=[r for r in params['input_artifact']['observations']
                              if r.get('kind')!='frozen_material_projection']
                old_tests.supply.model_request(old_tests.POLICY,1,context,observations)
                self.assertEqual(before,context)
                persisted=json.loads(old_tests.supply.encoded(context))
                self.assertEqual(context,persisted)
                self.assertEqual(persisted['previous_proposals'][:1],fixed)
                self.assertLess(old_tests.material.request_transport_proof(task)['conservative_argv_utf16_units'],30000)

    def test_real_governance_validation_after_disk_roundtrip(self):
        # Pure branch test; native proof separately exercises real authority reads.
        import research_development_governance as governance
        task,context=old_tests.task_for(old_tests.history())
        fixed=FIXED.project_history(old_tests.history())
        context['previous_proposals']=fixed
        request=json.loads(old_tests.supply.encoded({'context':context,'task':task}))
        with patch.object(governance,'material_context',return_value=(context['governed_material'],context['material_projection'])),\
             patch.object(governance,'inherited_feedback',return_value=fixed):
            governance.validate_context(old_tests.ROOT,old_tests.POLICY,request,{},False)
        request['context']['previous_proposals'][0]['decision_reference']['result_keys'][0][0]='0'*64
        with patch.object(governance,'material_context',return_value=(context['governed_material'],context['material_projection'])),\
             patch.object(governance,'inherited_feedback',return_value=fixed):
            with self.assertRaisesRegex(ValueError,'feedback_not_carried'):
                governance.validate_context(old_tests.ROOT,old_tests.POLICY,request,{},False)


if __name__=='__main__':unittest.main()
