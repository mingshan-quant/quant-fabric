"""Projection equality is exact while permitting harmless JSON formatting."""
import unittest
from unittest.mock import patch
from producer import expression_input_research_v1 as Expression
from producer import fine_analysis_bridge as Bridge
from producer.expression_input_research_v1 import _same_json
import input_versions as Inputs

class InputProjectionSemantics(unittest.TestCase):
 def test_numeric_json_reencoding_and_changed_cells(self):
  self.assertTrue(_same_json([[1,1.0,2.5]],[[1.0,1,2.5]]))
  self.assertFalse(_same_json([[1.0]],[[True]]))
  self.assertFalse(_same_json([[2.5]],[[2.500000000000001]]))
  self.assertFalse(_same_json([[float('nan')]],[[float('nan')]]))
  self.assertFalse(_same_json({'a':1},{'b':1}))

 def test_other_valid_template_cannot_replace_the_published_strategy(self):
  render = {'identity':{'request_id':'same-terminal'}, 'source_sha256':'new-strategy'}
  context = {'manifest':{'identity':{'expression_analysis_originals':{'strategy_sha256':'old-strategy'}}},
             'config':{}}
  with (patch.object(Expression.Renderer, 'render_from_original', return_value=render),
        patch.object(Bridge, 'request_for_terminal', return_value={'request_id':'same-terminal'}),
        patch.object(Inputs, 'resolve', return_value=context)):
   with self.assertRaisesRegex(ValueError, 'expression_input_published_strategy_changed'):
    Expression.bind_original(root='/unused', coarse_state='/unused', experiment_id='same-terminal',
                             packet_bytes=b'{}', template_bytes=b'new-template',
                             input_version='old-version', funding_index_path='/unused')
