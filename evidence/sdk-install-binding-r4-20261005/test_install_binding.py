"""Narrow identity/calling-semantics tests; no interpreter, SDK or Provider run."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import environment_binding as E
import sdk_executor as S

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);S.ROOT=self.root
    def write(self,path,data=b'SYNTHETIC NOT AN INSTALLED SOURCE'):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        return {'path':path,'sha256':hashlib.sha256(data).hexdigest()}
    def pinned(self,ref):
        p=(self.root/ref['path']).resolve()
        if hashlib.sha256(p.read_bytes()).hexdigest()!=ref['sha256']:raise ValueError('SYNTHETIC pin drift')
        return p
    def cfg(self):
        binary=self.write('base/python');venv=self.root/'venv';(venv/'bin').mkdir(parents=True)
        (venv/'bin/python').symlink_to(self.root/'base/python')
        deps={n:self.write('venv/lib/'+n+'.py') for n in E.DEPENDENCIES};versions={n:'SYNTHETIC' for n in deps};versions['httpx']='0.28.1'
        pyvenv=self.write('venv/pyvenv.cfg',b'home = SYNTHETIC_BASE\n')
        report={'schema':'quant-fabric/python-environment-observation/1','probe_source_sha256':E.PROBE_SHA,'invocation':str(venv/'bin/python'),'resolved_binary':str(self.root/'base/python'),'binary_sha256':binary['sha256'],'prefix':str(venv),'base_prefix':str(self.root/'base'),'dependencies':{n:{'found':True,'origin':str(self.root/r['path']),'sha256':r['sha256'],'version':versions[n]} for n,r in deps.items()}}
        ref=self.write('reports/environment.json',json.dumps(report).encode())
        return {'python':'venv/bin/python','python_source':{'path':'venv/bin/python','sha256':binary['sha256']},'python_environment':{'venv_root':'venv','pyvenv_config':pyvenv,'qualification':ref,'dependencies':deps,'versions':versions}}
    def test_fixed_hash_must_belong_to_actual_B_not_any_A_copy(self):
        cfg={'installation':'B','home':'home','config':self.write('home/config.yaml'),'installation_sources':[]}
        for name,sha in [('run_agent.py',S.SDK_SHA),('agent/process_bootstrap.py',S.BOOTSTRAP_SHA)]:
            cfg['installation_sources'] += [{'path':'A/'+name,'sha256':sha},{'path':'B/'+name,'sha256':'0'*64}]
        cfg['installation_sources'].append(cfg['config'])
        with patch.object(S,'pinned',side_effect=AssertionError('NO_BAD_IMPORT')):
            with self.assertRaisesRegex(ValueError,'fixed_actual_installation_pin'):S.fixed_installation_pins(cfg)
    def test_home_config_exact_path_and_actual_getter_read(self):
        good=self.write('home/config.yaml',b'SYNTHETIC config');bad=self.write('other/config.yaml',b'SYNTHETIC config')
        cfg={'installation':'B','home':'home','config':bad,'installation_sources':[{'path':'B/run_agent.py','sha256':S.SDK_SHA},{'path':'B/agent/process_bootstrap.py','sha256':S.BOOTSTRAP_SHA},bad]}
        with patch.object(S,'pinned',return_value=self.root):
            with self.assertRaisesRegex(ValueError,'home_config_binding'):S.fixed_installation_pins(cfg)
        p=self.root/good['path'];other=self.root/bad['path']
        self.assertEqual(E.read_config_bound(lambda:p.read_text(),p,good['sha256']),'SYNTHETIC config')
        with self.assertRaisesRegex(ValueError,'actual_config_path'):E.read_config_bound(lambda:other.read_text(),p,good['sha256'])
        with self.assertRaisesRegex(ValueError,'config_not_observed'):E.read_config_bound(lambda:'CACHED_NOT_OBSERVED',p,good['sha256'])
    def test_venv_invocation_preserved_while_binary_resolve_is_pinned(self):
        cfg=self.cfg();entry=E.validate(self.root,cfg,self.pinned)
        self.assertEqual(entry,str(self.root/'venv/bin/python'));self.assertNotEqual(entry,str((self.root/'venv/bin/python').resolve()))
        cfg['python']='base/python'
        with self.assertRaisesRegex(ValueError,'venv_entry_location'):E.validate(self.root,cfg,self.pinned)
    def test_actual_base_prefix_or_missing_dependencies_rejected(self):
        cfg=self.cfg()
        with patch.object(E.sys,'executable',str(self.root/'venv/bin/python')),patch.object(E.sys,'prefix',str(self.root/'base')),patch.object(E.sys,'base_prefix',str(self.root/'base')):
            with self.assertRaisesRegex(ValueError,'actual_venv_prefix'):E.actual_child(self.root,cfg,self.pinned)
        with patch.object(E.sys,'executable',str(self.root/'venv/bin/python')),patch.object(E.sys,'prefix',str(self.root/'venv')),patch.object(E.sys,'base_prefix',str(self.root/'base')),patch.object(E.importlib.util,'find_spec',return_value=None):
            with self.assertRaisesRegex(ValueError,'actual_dependency_origin'):E.actual_child(self.root,cfg,self.pinned)
    def test_environment_source_pin_and_r3_terminal_remain_exact(self):
        self.assertEqual(S.ENVIRONMENT_SHA,hashlib.sha256(Path(E.__file__).read_bytes()).hexdigest());self.assertEqual(E.PROBE_SHA,hashlib.sha256(Path(__file__).with_name('environment_probe.py').read_bytes()).hexdigest())
        value,code=S.result_event({'completed':True,'failed':False,'turn_exit_reason':'text_response(finish_reason=stop)'},['stop'],'SYNTHETIC');self.assertEqual(code,0)
        self.assertEqual(value['turn_exit_reason'],'text_response(finish_reason=stop)')
if __name__=='__main__':unittest.main()
