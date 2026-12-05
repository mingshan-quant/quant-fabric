"""Installation closure for optional archived funding parents."""
import json,unittest
from pathlib import Path
from producer import node_runtime_v1 as N, runtime_context_v1 as R

class FundingLineageInstallation(unittest.TestCase):
 def test_new_release_includes_and_attests_helper(self):
  name='producer/funding_source_lineage_v1.py'
  policy=json.loads((Path(__file__).resolve().parents[1]/'producer/node_installation_v1.json').read_bytes())
  self.assertIn(name,N.SOURCE_FILES)
  self.assertEqual(policy['source_files'],list(N.SOURCE_FILES))
  self.assertEqual(R.EXECUTION_MODULES[name],'producer.funding_source_lineage_v1')
  for name in ('producer/expression_inputs_v1.py','producer/expression_snapshot_v1.py','producer/expression_reference_runner_v1.py','producer/expression_b_structural_v1.py'):
   self.assertIn(name,N.SOURCE_FILES);self.assertIn(name,R.EXECUTION_MODULES)

class FundingLineageRunner(unittest.TestCase):
 def test_parent_binding_requires_exact_helper_source(self):
  import hashlib,subprocess,sys,tempfile
  from pathlib import Path
  import research_item as Runner
  def pin(path):
   b=path.read_bytes();return {'path':str(path),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();clock=root/'research_funding_clock.py';clock.write_text('def run(contract):\n print("CLOCK_OK")\n')
   helper=root/'funding_source_lineage_v1.py';helper.write_text('pass\n')
   funding=dict(pin(clock),contract={'method':'RAW_MS_FUNDING_EXIT_ENTRY_V1','pairs':{'BTC/USDT:USDT':{'archive_parent':{'index':{}}}}})
   args=['-m','freqtrade','backtesting','--cache','none']
   with self.assertRaises(ValueError):Runner.observation_command(args,root,{'research_funding_clock':funding})
   funding['lineage']=pin(helper)
   command=Runner.observation_command(args,root,{'research_funding_clock':funding});self.assertIn('funding_source_lineage_v1',command[1]);compile(command[1],'<child>','exec')
   good=subprocess.run([sys.executable,*command],capture_output=True,text=True)
   self.assertEqual(good.returncode,0,good.stderr);self.assertIn('CLOCK_OK',good.stdout)
   helper.write_text('changed\n')
   with self.assertRaises(ValueError):Runner.observation_command(args,root,{'research_funding_clock':funding})
   child=subprocess.run([sys.executable,*command],capture_output=True,text=True)
   self.assertNotEqual(child.returncode,0);self.assertIn('research_funding_runner_lineage_changed',child.stderr)
   helper.write_text('pass\n');funding['contract']['pairs']['BTC/USDT:USDT'].pop('archive_parent')
   with self.assertRaises(ValueError):Runner.observation_command(args,root,{'research_funding_clock':funding})
   funding.pop('lineage');old=Runner.observation_command(args,root,{'research_funding_clock':funding})
   self.assertNotIn('funding_source_lineage_v1',old[1])
