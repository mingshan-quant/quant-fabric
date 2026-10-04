"""Only narrow financial hold and physical import-identity checks; no SDK."""
import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from pathlib import Path
import tempfile
import types
import sys
import engineering_adapter as A
import funding_contract as F
import sdk_executor as S

class Tests(unittest.TestCase):
    def test_fresh_resource_rejects_before_any_reads(self):
        with patch.object(A,'read',side_effect=AssertionError('NO_READ')),patch('subprocess.Popen',side_effect=AssertionError('NO_PROCESS')):
            for schema in ('quant-fabric/engineering-native-resource/1','quant-fabric/engineering-native-resource/2'):
                with self.assertRaisesRegex(ValueError,'FINANCIAL_ADMISSION_HELD'):
                    A.Adapter.resource(None,{'schema':schema},{},{},datetime.now(timezone.utc),True)
            with self.assertRaisesRegex(ValueError,'FINANCIAL_AUTHORITY_HELD'):F.validate(None,{}, {},None,False)
    def fixture(self,root):
        S.ROOT=root
        names=['run_agent.py','agent/__init__.py','agent/process_bootstrap.py','hermes_cli/__init__.py','hermes_cli/config.py']
        for parent in ['A','B']:
            for n in names:
                p=root/parent/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('# explicitly synthetic import fixture\n')
        return {'installation':'B','installation_sources':[{'path':'B/'+n,'sha256':'SYNTHETIC_NOT_RUNTIME_PIN'} for n in names]}
    def test_pinned_A_imported_B_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=self.fixture(Path(tmp));cfg['installation_sources'][0]['path']='A/run_agent.py'
            with self.assertRaisesRegex(ValueError,'installation_import_pin_missing'):S.bind_installation_sources(cfg)
    def test_resolved_B_with_stale_loaded_A_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=self.fixture(Path(tmp))
            with patch.dict(sys.modules,{'run_agent':types.SimpleNamespace(__file__=str(Path(tmp)/'A/run_agent.py'))}):
                with self.assertRaisesRegex(ValueError,'loaded_import_mismatch'):S.bind_installation_sources(cfg)
    def test_loaded_package_search_path_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=self.fixture(Path(tmp))
            package=types.SimpleNamespace(__file__=str(Path(tmp)/'B/agent/__init__.py'),__path__=[str(Path(tmp)/'A/agent')])
            with patch.dict(sys.modules,{'agent':package}):
                with self.assertRaisesRegex(ValueError,'loaded_package_path_mismatch'):S.bind_installation_sources(cfg)

    def test_exact_physical_bindings_without_importing_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=self.fixture(Path(tmp))
            with patch.dict(sys.modules,{'run_agent':None,'agent':None,'hermes_cli':None,'agent.process_bootstrap':None,'hermes_cli.config':None}):
                self.assertEqual(S.bind_installation_sources(cfg),Path(tmp)/'B')
if __name__=='__main__':unittest.main()
