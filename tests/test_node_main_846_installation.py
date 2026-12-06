"""Regression for the exact pre-integration main installation policy."""
import json
import subprocess
import unittest
from pathlib import Path
from producer import node_runtime_v1 as N

BASE = '8466983dc3631c4fbeff9b08da6742b34f53e3dc'

class Main846Installation(unittest.TestCase):
 def test_legacy_allowlist_is_exact_and_ordered(self):
  root=Path(__file__).resolve().parents[1]
  try: raw=subprocess.check_output(['git','-C',str(root),'show',BASE+':producer/node_installation_v1.json'],stderr=subprocess.DEVNULL)
  except (OSError,subprocess.CalledProcessError): self.skipTest('original commit not in this checkout')
  expected=json.loads(raw)['source_files']
  self.assertEqual(len(expected),62)
  self.assertEqual(list(N.MAIN_846_SOURCE_FILES),expected)
  plan=N.installation_plan(root,BASE)
  self.assertEqual(len(plan['files']),62)
  self.assertEqual({v['git_path'] for v in plan['files'].values()},set(expected))
 def test_omitted_dependency_is_rejected(self):
  N._validate_main_846_source(b'from producer import freqai_research\n')
  for src in (b'import producer.expression_inputs_v1\n',b"module='fine_analysis_bridge'\n",b'import research_batch\n'):
   with self.subTest(src=src),self.assertRaisesRegex(ValueError,'node_legacy_source_requires_expression_module'):
    N._validate_main_846_source(src)
