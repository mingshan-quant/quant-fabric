"""Only new observation/state gates. No native Linux claims or service execution."""
import ast,io,json,os,sys,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from types import SimpleNamespace
from unittest.mock import patch
from test_control_delta import c,HERE

class Tests(unittest.TestCase):
    def test_failed_state_is_explicit_and_narrow(self):
        tree=ast.parse((HERE/'control_support.py').read_bytes())
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='stopped')
        gate=ast.FunctionDef(name='gate',args=fn.args,body=fn.body[:3],decorator_list=[])
        code=ast.fix_missing_locations(ast.Module(body=[gate],type_ignores=[]));ns=dict(need=c.need,SERVICE=c.SERVICE)
        exec(compile(code,'exact_stopped_prefix','exec'),ns)
        row=dict(Id=c.SERVICE,MainPID='0',ActiveState='failed',SubState='failed',Result='exit-code')
        with self.assertRaises(ValueError):ns['gate'](row)
        ns['gate'](row,allow_failed=True)
        with self.assertRaises(ValueError):ns['gate'](dict(row,MainPID='123'),allow_failed=True)
        with self.assertRaises(ValueError):ns['gate'](dict(row,Result='unknown'),allow_failed=True)
    def test_managed_work_is_reported_not_dropped(self):
        with tempfile.TemporaryDirectory(dir=HERE) as d:
            root=Path(d);home=root/'home';home.mkdir();source=root/'new';source.mkdir()
            pointer=root/'current';pointer.symlink_to(source)
            layout=c.Layout(home=home,pointer=pointer,old=root/'old',new=source,uid=os.getuid())
            body=dict(kind='hermes-gateway',pid=123,start_time=456,code_sha='297552a9d646119871391d202509822cd86330df',
                active_agents=1,gateway_state='draining',updated_at=datetime.now(timezone.utc).isoformat(),active_work=[dict(kind='managed',pid=123)])
            (home/'gateway_state.json').write_text(json.dumps(body));(home/'gateway_state.json').chmod(0o600)
            unit=dict(ActiveState='active',SubState='running',MainPID='123')
            process=dict(pid=123,start_time=456,exe='fixture',cwd=str(source))
            with patch.object(c,'system_show',return_value=unit),patch.object(c,'process_binding',return_value=process),patch.object(c,'home_binding',return_value={'fixture':True}):
                result=c.status_projection(layout,unit)
            self.assertEqual(result['active_work_kind_counts']['managed'],1)
            self.assertFalse(result['zero_counter'])
            self.assertIn('NOT_ALL_INFLIGHT',result['qualification'])
    def test_existing_singleton_holder_refuses(self):
        with tempfile.TemporaryDirectory(dir=HERE) as d:
            root=Path(d);home=root/'home';host=root/'host';home.mkdir();host.mkdir()
            for p in [home/'gateway.lock',host/'host-gateway.lock']:p.touch(mode=0o600)
            layout=SimpleNamespace(home=home,host_root=host,uid=os.getuid())
            p=home/'gateway.lock';s=p.stat()
            line=f'1: FLOCK ADVISORY WRITE 123 {os.major(s.st_dev):x}:{os.minor(s.st_dev):x}:{s.st_ino} 0 EOF\n'
            with patch.object(c,'read_kernel_locks',return_value=line):
                with self.assertRaisesRegex(ValueError,'remaining_gateway'):c.singleton_free(layout)
            with patch.object(c,'read_kernel_locks',return_value=''):c.singleton_free(layout)

stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
data=dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),transcript=stream.getvalue(),
native_kernel_and_status_producers='STUBBED_NOT_QUALIFIED',production_commands=0,DB_opens=0)
with (HERE/'AUTHOR_OBSERVATION_DELTA.json').open('x') as f:json.dump(data,f,indent=2)
print(json.dumps(data));raise SystemExit(0 if result.wasSuccessful() else 1)
