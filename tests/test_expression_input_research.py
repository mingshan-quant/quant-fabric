"""Projection equality is exact while permitting harmless JSON formatting."""
import unittest
from producer.expression_input_research_v1 import _same_json

class InputProjectionSemantics(unittest.TestCase):
 def test_numeric_json_reencoding_and_changed_cells(self):
  self.assertTrue(_same_json([[1,1.0,2.5]],[[1.0,1,2.5]]))
  self.assertFalse(_same_json([[1.0]],[[True]]))
  self.assertFalse(_same_json([[2.5]],[[2.500000000000001]]))
  self.assertFalse(_same_json([[float('nan')]],[[float('nan')]]))
  self.assertFalse(_same_json({'a':1},{'b':1}))
