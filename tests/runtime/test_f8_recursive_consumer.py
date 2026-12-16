"""An official log line cannot prove nonempty F8 recursive coverage."""
import tempfile,unittest
from pathlib import Path
import hashlib
from qf.runtime.mini import node_runtime_v1 as N
from analysis_gate_v1 import native_h9_analysis_conclusion, CONFIGURED_ANALYSIS_POLICY

class F8RecursiveConsumer(unittest.TestCase):
 def test_vacuous_recursive_log_must_not_authorize_f8(self):
  with tempfile.TemporaryDirectory() as d:
   item=Path(d)/'items'/'1';item.mkdir(parents=True);stdout=item/'recursive.stdout.txt';stderr=item/'recursive.stderr.txt'
   stdout.write_text('');stderr.write_text('No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.\n')
   digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
   row={'core_result':{'exit_code':0,'timed_out':False,'resource_stop':None,'stdout_path':str(stdout),'stderr_path':str(stderr)},'stdout_sha256':digest(stdout),'stderr_sha256':digest(stderr),'analysis_artifacts':[]}
   strategy='QFThinNR0123456789abcdef';self.assertEqual(native_h9_analysis_conclusion(d,'1','recursive',row,analysis_config_policy=CONFIGURED_ANALYSIS_POLICY,strategy=strategy),'PASS')
   self.assertEqual(N._expression_stage_conclusion(d,{'item':'1','param_id':'NR0123456789abcdef'}, {'plan':{'identity':{'profile':'FIXED_EXPRESSION_F8'}}},'recursive',row),'UNKNOWN')
   self.assertEqual(N._expression_stage_conclusion(d,{'item':'1','param_id':'NR0123456789abcdef'}, {'plan':{'identity':{'profile':'FIXED_EXPRESSION_B'}}},'recursive',row),'PASS')
