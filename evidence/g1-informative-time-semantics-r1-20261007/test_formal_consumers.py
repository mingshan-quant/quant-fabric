"""Original normalizer guard checks; no actual proposal or inventory supplied."""
import ast
import copy
import hashlib
import json
import math
import re
import unittest

import pure_merge_probe as p


def original_normalizer():
    raw=p.checked(p.HERE/'reuse/research_development_supply_contract.py',
                  'e5f2131c0579caa3cfd62c67500d225ffe01c44f1c6776154935933580812259')
    ns={'copy':copy,'math':math,'re':re,'json':json,'hashlib':hashlib}
    constants={'SAMPLE','FOLLOWUP_FIELDS','_ANNOTATION_KEY','MAX_TOLERATED_ANNOTATIONS','MAX_ANNOTATION_CHARS'}
    funcs={'sha','digest','semantic_dsl','normalize_proposal'}
    nodes=[n for n in ast.parse(raw).body if
           (isinstance(n,ast.FunctionDef) and n.name in funcs) or
           (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in constants for t in n.targets))]
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<pinned-original-normalizer>','exec'),ns)
    return ns


class FormalConsumers(unittest.TestCase):
    def model(self,parent):
        contract=json.loads((p.HERE/'fixtures/execution-contract.json').read_bytes())
        return {'abstain':False,'mechanism_class':'SYNTHETIC_PARSER_FIXTURE','hypothesis':'SYNTHETIC_NOT_SUBMITTED',
                'uncertainty':'NO_REAL_INVENTORY_OR_PARENT','falsifiers':['SYNTHETIC_ONLY'],
                'freqtrade_followup':{'execution_contract':contract,'experiment_kind':'MECHANISM_IMPROVEMENT',
                  'fresh_reason':'SYNTHETIC_GUARD_TEST_NOT_NEW_RESEARCH','parent_lineage':parent,
                  'information_source':'SYNTHETIC','mechanism_relation':'SYNTHETIC'}}

    def test_missing_improvement_parent_still_rejects(self):
        ns=original_normalizer();model=self.model(None)
        with self.assertRaisesRegex(ValueError,'proposal_parent_lineage'):
            ns['normalize_proposal'](model,prior_keys={'KNOWN_NONEMPTY_TEST_INVENTORY'},
                                     validate_dsl=lambda x:x,entry_feasibility=False)

    def test_same_frozen_semantics_rejects_known_prior_not_empty_inventory(self):
        ns=original_normalizer();model=self.model('SYNTHETIC_STRING_NOT_REAL_PARENT')
        key=ns['digest'](ns['semantic_dsl'](model['freqtrade_followup']['execution_contract']))
        self.assertEqual(key,'47765fe0ac8bd5d83e19145ea0964f4d6444398507016b46133bd6b2f0091c01')
        with self.assertRaisesRegex(ValueError,'duplicate_executable_semantics_requires_separate_governed_replication'):
            ns['normalize_proposal'](model,prior_keys={key},validate_dsl=lambda x:x,entry_feasibility=False)
        # validate_dsl is an explicit double for already frozen/onsite-validated
        # contract; no request, parent claim, empty real inventory or grant made.


if __name__=='__main__':unittest.main(verbosity=2)
