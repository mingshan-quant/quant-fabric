import copy
import sys
import unittest
from unittest.mock import patch
from qf.research import runtime_context_v1 as R

class ExpressionRegistrationGuard(unittest.TestCase):
    def test_unsupported_expression_never_reaches_legacy_renderer(self):
        for member in ({'row':{'param_id':'QFExpressionPanel'}},
                       {'row':{'param_id':'QFExpressionPanel_alias'}},
                       {'row':{'param_id':'qfexpressionpanel'}},
                       {'row':{'param_id':'P1'},'mechanism_profile':'EXPRESSION_PANEL'},
                       {'row':{'param_id':'P1','expression':'neg(rvol_24h)'}}):
            with self.subTest(member=member), patch.object(R.C,'research_strategy',side_effect=AssertionError('wrong renderer reached')):
                with self.assertRaisesRegex(ValueError,'native_expression_profile_not_declared'):
                    R._fresh_candidate(None,{},None,member,{},None)
    def test_catalogue_source_mismatch_rejects(self):
        member={'row':{'param_id':'P2'},'legacy_param_id':'P1'}
        with self.assertRaisesRegex(ValueError,'native_catalogue_source_identity_mismatch'):
            R._fresh_candidate(None,{},None,member,{},None)
    def test_old_trend_labels_not_blanket_blocked(self):
        for name in ('P1','P2','TrendCustom'):
            self.assertFalse(R._unsupported_expression_member({'row':{'param_id':name}}))

class RealWriterQueue(unittest.TestCase):
    def test_unsupported_first_candidate_waits_and_next_is_declared(self):
        import test_native_development_continuation as T
        fixture=T.CurrentDevelopment('test_preregistration_crash_reuses_same_immutable_plan')
        fixture.setUp();self.addCleanup(fixture.doCleanups)
        original=R._fresh_catalogue
        def with_blocked(root,context):
            catalogue=copy.deepcopy(original(root,context));member=copy.deepcopy(catalogue['identity']['members'][0])
            member['row']['param_id']='qfexpressionpanel';member['legacy_param_id']='qfexpressionpanel';member['eligible']=True;member.pop('feedback_only',None)
            catalogue['identity']['members'].insert(0,member)
            return catalogue
        with patch.object(R,'_fresh_catalogue',side_effect=with_blocked), patch.object(R.C,'research_followup',return_value=None):
            result=R.preregister_fresh(fixture.root,fixture.version)
            self.assertEqual(result['state'],'FRESH_NATIVE_PLAN_PREDECLARED')
            self.assertNotEqual(result['legacy_param_id'],'qfexpressionpanel')
            self.assertTrue(any(w['reason']=='WAIT_NATIVE_EXPRESSION_PROFILE_UNSUPPORTED' for w in result['waiting']),result)
            self.assertFalse(result['reserved'])

if __name__=='__main__':unittest.main()
