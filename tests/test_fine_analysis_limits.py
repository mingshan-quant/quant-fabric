"""Run original Core with a harmless child; this is not a diagnostic report."""
import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import research_item as Core

class FineLimits(unittest.TestCase):
 def test_unlimited_only_for_bound_analysis_not_other_jobs(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();(root/'user_data/backtest_results').mkdir(parents=True);item=root/'item';item.mkdir()
   binding={'configured_test_profile':'R55_CONFIGURED_STUDY_TEST_V1','attempt_id':'a'*64,'candidate_hash':'b'*64,'configured_plan_id':'c'*64,'stage_tag':'recursive','fine_analysis_execution':True}
   args=['-m','freqtrade','recursive-analysis'];limits={'wall_seconds':None,'cpu_seconds':None}
   with patch.object(Core,'ROOT',root),patch.object(Core,'PY',sys.executable),patch.object(Core,'INPUT_BINDING',binding,create=True),patch.object(Core,'HISTORICAL_JOB',None),patch.object(Core,'observation_command',return_value=['-c','print("INERT_CHILD")']):
    result=Core.run_freqtrade(args,'recursive',str(item),auxiliary_limits=limits)
    self.assertEqual(result['exit_code'],0);self.assertFalse(result['timed_out']);self.assertIsNone(result['resource_stop']);self.assertGreaterEqual(result['cpu_seconds'],0)
   item2=root/'other';item2.mkdir();binding.pop('fine_analysis_execution')
   with patch.object(Core,'ROOT',root),patch.object(Core,'PY',sys.executable),patch.object(Core,'INPUT_BINDING',binding,create=True),patch.object(Core,'HISTORICAL_JOB',None),patch.object(Core,'observation_command',return_value=['-c','print(1)']):
    with self.assertRaisesRegex(ValueError,'auxiliary_calibration_limits'):Core.run_freqtrade(args,'recursive',str(item2),auxiliary_limits=limits)
