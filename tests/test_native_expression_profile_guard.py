import unittest
from unittest.mock import patch
from producer import runtime_context_v1 as R

class ExpressionRegistrationGuard(unittest.TestCase):
    def test_unsupported_expression_never_reaches_legacy_renderer(self):
        member={'row':{'param_id':'QFExpressionPanel'}}
        with patch.object(R.C,'research_strategy',side_effect=AssertionError('wrong renderer reached')):
            with self.assertRaisesRegex(ValueError,'native_expression_profile_not_declared'):
                R._fresh_candidate(None,{},None,member,{},None)

if __name__=='__main__':unittest.main()
