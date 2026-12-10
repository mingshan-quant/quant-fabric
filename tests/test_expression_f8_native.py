"""The experimental F8 variant has a distinct, closed research identity."""
import unittest
from unittest.mock import patch
import continuing_plan as C
from producer import runtime_context_v1 as R, expression_b_structural_v1 as Structural
from tests.test_expression_b_input_version import bconfig

class FixedF8(unittest.TestCase):
 def test_explicit_variant_only_and_existing_b_unchanged(self):
  base=bconfig();self.assertEqual(C.research_configuration(base),base)
  f8=dict(base,research_expression_variant='F8_DECISION_ONLY_V1');self.assertEqual(C.research_configuration(f8),f8)
  orphan=dict(f8);del orphan['research_expression_b']
  with self.assertRaises(ValueError):C.research_configuration(orphan)
  for bad in ('OTHER',None,True):
   with self.subTest(bad=bad),self.assertRaises(ValueError):C.research_configuration(dict(base,research_expression_variant=bad))
 def test_catalogue_distinguishes_source_and_keeps_guard(self):
  base=bconfig();f8=dict(base,research_expression_variant='F8_DECISION_ONLY_V1');struct={'sha256':'c'*64,'scheme':'STRUCTURAL_AST_WITH_EXACT_EMBEDDED_TEXT_V1','python_ast_version':'3.14'}
  ctx={'research_configuration':f8,'manifest':{'identity':{'research_configuration':{'value':f8,'sha256':'a'*64}}},'input_version':'b'*64,'expression_originals':{'source':b'synthetic'}}
  with patch.object(Structural,'fixed_f8',return_value=b'variant'),patch.object(Structural,'structure',return_value=struct):catalogue=C.research_catalogue(None,ctx)
  member=catalogue['identity']['members'][0];self.assertEqual(member['legacy_param_id'],'QFExpressionPanelF8');self.assertEqual(member['mechanism_source_sha256'],Structural.F8_SOURCE_SHA256);self.assertTrue(R._unsupported_expression_member(member))
