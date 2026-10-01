"""Ordinary Builder integration challenge; all writes confined to temp fixtures."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
C=HERE.parent
CANDIDATE=Path(os.environ.get('QF_R8_CANDIDATE', C/'proposal-feasibility-r8/candidate')).resolve()
sys.path[:0]=[str(C/'material-reopen-r7'),str(C/'material-projection-r7/revision-01/candidate')]
os.environ['QF_R7_MATERIAL_CANDIDATE']=str(C/'material-projection-r7/revision-01/candidate')
import test_reopen as fixture
sys.path.insert(0,str(CANDIDATE))


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod
    exec(compile(path.read_bytes(),str(path),'exec'),mod.__dict__)
    return mod


guard=load('research_proposal_feasibility',CANDIDATE/'research_proposal_feasibility.py')
contract=load('research_development_supply_contract',CANDIDATE/'research_development_supply_contract.py')
supply=load('research_development_supply',CANDIDATE/'research_development_supply.py')
load('deterministic_hypothesis_dsl',C/'grammar-r6/preimage/deterministic_hypothesis_dsl.py')
fixture.supply=supply
EVENT=json.loads((C/'material-chain/20260920T024732535273Z.json').read_bytes())
MODEL=EVENT['raw'][0]['value']['model_response']


class ReceiverTests(fixture.Fixture):
    def test_exact_error_type_persists_complete_proof(self):
        proof=guard.analyze_validated_contract(MODEL['freqtrade_followup']['execution_contract'])
        self.assertTrue(proof['reject'])
        result=guard.normalization_failure_record(guard.ImpossibleEntries(proof))
        self.assertLessEqual(len(result['reason']),500)
        self.assertEqual(result['proposal_feasibility'],proof)
        self.assertGreater(len(json.dumps(proof)),500)

    def test_ordinary_errors_cannot_masquerade_as_static_proof(self):
        for cls in (ValueError,KeyError,TypeError):
            exc=cls('unrelated_bad_input');exc.proof={'reject':True,'invented':True}
            result=guard.normalization_failure_record(exc)
            self.assertEqual(result['status'],'PROPOSAL_REJECTED')
            self.assertNotIn('proposal_feasibility',result)

    def test_pending_result_settles_no_publication_no_task_no_refund(self):
        request=EVENT['request']['value']; task=request['task']['task_id']
        directory=self.prior_dir.parent/'002'
        self.write(str((directory/'request.json').relative_to(self.root)),contract.encoded(request))
        prior_bytes=(self.prior_dir/'decision.json').read_bytes()
        request_bytes=(directory/'request.json').read_bytes()
        policy_bytes=(self.root/self.policy_ref['path']).read_bytes()
        ref={'path':EVENT['raw'][0]['path'],'sha256':EVENT['raw'][0]['sha256'],
             'task_id':task,'economic_evidence':False,'usage':copy.deepcopy(EVENT['raw'][0]['value']['usage'])}
        received={'status':'RECEIVED','model':copy.deepcopy(MODEL),'reference':ref}
        publication=types.ModuleType('research_development_publication')
        def forbidden(*args,**kwargs):raise AssertionError('No task/publication is authorized by this negative test')
        publication.publish_program=forbidden
        with patch.dict(sys.modules,{'research_development_publication':publication}), \
             patch.object(supply,'received_proposal',return_value=received), \
             patch.object(supply,'model_request',side_effect=forbidden), \
             patch.object(supply,'observed_execution_keys',return_value=set()):
            self.assertIsNone(supply.observer_candidate(self.root))
        decision=json.loads((directory/'decision.json').read_bytes())
        self.assertEqual(decision['status'],'PROPOSAL_REJECTED')
        self.assertEqual(decision['source_reference'],ref)
        self.assertEqual(decision['proposal_feasibility'],guard.analyze_validated_contract(MODEL['freqtrade_followup']['execution_contract']))
        self.assertFalse((directory/'publication.json').exists())
        self.assertFalse((directory/'publication-intent.json').exists())
        self.assertFalse((self.prior_dir.parent/'003').exists())
        self.assertEqual((directory/'request.json').read_bytes(),request_bytes)
        self.assertEqual((self.prior_dir/'decision.json').read_bytes(),prior_bytes)
        self.assertEqual((self.root/self.policy_ref['path']).read_bytes(),policy_bytes)
        settled=(directory/'decision.json').read_bytes()
        with patch.object(supply,'received_proposal',side_effect=forbidden):
            self.assertIsNone(supply.observer_candidate(self.root))
        self.assertEqual((directory/'decision.json').read_bytes(),settled)
        self.assertEqual(supply.load(self.root/supply.STATE)['status'],'WAIT_BOUNDED_ALLOCATION_REVIEW')


if __name__=='__main__':unittest.main()
