"""Synthetic source-bound config modules and dependencies, no SDK/Provider."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import environment_binding as E
import sdk_executor as S

NAME='_SYNTHETIC_HERMES_CONFIG'
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.config=self.root/'home/config.yaml';self.config.parent.mkdir();self.config.write_text('{"model":"SYNTHETIC"}')
        self.config_sha=hashlib.sha256(self.config.read_bytes()).hexdigest();self.source=self.root/'config.py';self.module=None
        self.scope=patch.dict(sys.modules,{NAME:None});self.scope.start();self.addCleanup(self.scope.stop)
    def prepare(self,body=None):
        self.source.write_text(body or ('from pathlib import Path\nimport json\n_CACHE=json.loads(Path('+repr(str(self.config))+').read_text())\ndef load_config_readonly():\n    return dict(_CACHE)\n'))
        self.source_sha=hashlib.sha256(self.source.read_bytes()).hexdigest()
    def initialize(self):
        if self.module is None:
            spec=importlib.util.spec_from_file_location(NAME,self.source);self.module=importlib.util.module_from_spec(spec);sys.modules[NAME]=self.module;spec.loader.exec_module(self.module)
        return self.module,self.module.load_config_readonly,'SYNTHETIC_AGENT_NOT_INITIALIZED'
    def evaluate(self):
        return E.import_and_read_config(self.initialize,self.config,self.config_sha,self.source,self.source_sha,NAME)
    def test_cold_import_read_then_hot_getter_and_repeat_valid(self):
        self.prepare();value,payload=self.evaluate();self.assertEqual(value,{'model':'SYNTHETIC'});self.assertEqual(payload,'SYNTHETIC_AGENT_NOT_INITIALIZED')
        self.assertEqual(self.evaluate()[0],value)
    def test_unknown_prior_cache_and_changed_witnessed_cache_refused(self):
        self.prepare();self.initialize()
        with self.assertRaisesRegex(ValueError,'unwitnessed_hot_config'):self.evaluate()
        self.module=None;sys.modules[NAME]=None;self.evaluate();self.module._CACHE['model']='FORGED'
        with self.assertRaisesRegex(ValueError,'cache_result_changed'):self.evaluate()
    def test_other_config_or_no_read_cannot_seed_witness(self):
        other=self.root/'other.yaml';other.write_text(self.config.read_text())
        self.prepare('from pathlib import Path\n_CACHE=Path('+repr(str(other))+').read_text()\ndef load_config_readonly():\n    return {"model":"SYNTHETIC"}\n')
        with self.assertRaisesRegex(ValueError,'config_not_observed'):self.evaluate()
        self.module=None;sys.modules[NAME]=None
        self.prepare('from pathlib import Path\n_CACHE=Path('+repr(str(self.config))+').read_text()\ndef load_config_readonly():\n    return {"model":Path('+repr(str(other))+').read_text()}\n')
        with self.assertRaisesRegex(ValueError,'actual_config_path'):self.evaluate()
        self.module=None;sys.modules[NAME]=None;self.prepare('_CACHE={"model":"SYNTHETIC"}\ndef load_config_readonly():\n    return dict(_CACHE)\n')
        with self.assertRaisesRegex(ValueError,'config_not_observed'):self.evaluate()
    def test_plugin_reads_do_not_seed_or_confuse_actual_config(self):
        self.prepare('_CACHE={"model":"SYNTHETIC"}\ndef load_config_readonly():\n    return dict(_CACHE)\n')
        initialize=self.initialize
        def plugin_only():self.config.read_text();return initialize()
        with self.assertRaisesRegex(ValueError,'config_not_observed'):E.import_and_read_config(plugin_only,self.config,self.config_sha,self.source,self.source_sha,NAME)
        self.module=None;sys.modules[NAME]=None;self.prepare();plugin=self.root/'plugin.yaml';plugin.write_text('SYNTHETIC unrelated')
        self.prepare('from pathlib import Path\nimport json\nPath('+repr(str(plugin))+').read_text()\n_CACHE=json.loads(Path('+repr(str(self.config))+').read_text())\ndef load_config_readonly():\n    return dict(_CACHE)\n')
        def actual_and_plugin():plugin.read_text();return initialize()
        self.assertEqual(E.import_and_read_config(actual_and_plugin,self.config,self.config_sha,self.source,self.source_sha,NAME)[0],{'model':'SYNTHETIC'})
    def test_source_and_file_drift_rejected(self):
        self.prepare();self.evaluate();self.source.write_text('# changed')
        with self.assertRaisesRegex(ValueError,'getter_source_pin'):self.evaluate()
    def test_loaded_dependency_shadow_after_path_change_rejected(self):
        deps={n:self.root/(n+'.py') for n in E.DEPENDENCIES}
        for p in deps.values():p.write_text('# SYNTHETIC dependency identity')
        cfg={'python_environment':{'dependencies':{n:{'path':str(p)} for n,p in deps.items()},'versions':{n:'SYNTHETIC' for n in deps}}}
        modules={n:types.ModuleType(n) for n in deps}
        for n,m in modules.items():m.__file__=str(deps[n])
        with patch.dict(sys.modules,modules),patch.object(E.importlib.metadata,'version',return_value='SYNTHETIC'):
            E.loaded_dependencies(self.root,cfg,lambda r:Path(r['path']))
            modules['openai'].__file__=str(self.root/'installation/openai.py')
            with self.assertRaisesRegex(ValueError,'loaded_dependency_origin'):E.loaded_dependencies(self.root,cfg,lambda r:Path(r['path']))
    def test_stop_and_length_predicates_and_environment_pin(self):
        self.assertEqual(S.ENVIRONMENT_SHA,hashlib.sha256(Path(E.__file__).read_bytes()).hexdigest())
        for provider,completed,turn,expected in [('stop',True,'text_response(finish_reason=stop)',0),('length',False,'max_iterations_reached(1/1)',2),('length',True,'text_response(finish_reason=stop)',2)]:
            event,code=S.result_event({'completed':completed,'failed':False,'turn_exit_reason':turn},[provider],'SYNTHETIC');self.assertEqual(code,expected);self.assertEqual(event['turn_exit_reason'],turn)
if __name__=='__main__':unittest.main()
