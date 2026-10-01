"""Bounded successor of the immutable r1 probe; no Hub call on import/self-test.

Main: python3 -B report/live_smoke_r2.py --execute-after-cas
Mac fixtures: python3 -B report/live_smoke_r2.py --self-test

Only trusted interpreter stdlib CODE read by an import loader is newly allowed.
No site-packages, arbitrary Hub source tree, output, config or outcome exception.
The original failed receipt remains FAIL. Local tests are not live acceptance.
"""
import ast
import hashlib
from pathlib import Path
import runpy
import sys

B = Path(__file__).resolve().parent
R1_SHA256 = 'b84208be5b83d2a0626719efc319e9ea786d9d422bc609116feafb096a4f04d7'

AUDIT_CODE = r'''
import sysconfig
stdlib_roots = tuple(sorted({str(Path(sysconfig.get_path(k)).resolve())
                            for k in ('stdlib', 'platstdlib')}))
result['schema'] = 'report_readonly_post_cas_smoke_v2'
result['stdlib_code_roots'] = list(stdlib_roots)
denied = []
denied_details = []

def make_audit(root, expected, library_roots, events, details):
    root = Path(root).resolve()
    libraries = tuple(Path(p).resolve() for p in library_roots)
    allowed = {root/'00_root_seed/current_root_package.json', root/'14_ledgers/research_program_state.json',
        root/'14_ledgers/latest_node_state.json', root/'14_ledgers/capacity_history_v1.json',
        root/'14_ledgers/canonical_delivery_registry.jsonl', root/'04_reports/model_actual_usage_reconcile_latest.json'}
    allowed.update(Path(p) for p in expected)
    def import_loader_active():
        frame = sys._getframe(1)
        for _ in range(32):
            if frame is None:
                break
            if (frame.f_globals.get('__name__') in
                    {'importlib._bootstrap_external', '_frozen_importlib_external'}
                    and frame.f_code.co_name in {'get_data', 'get_code', 'exec_module', 'create_module'}):
                return True
            frame = frame.f_back
        return False
    def library_code(path):
        for lib in libraries:
            try:
                relative = path.relative_to(lib)
            except ValueError:
                continue
            if ('site-packages' in relative.parts or 'dist-packages' in relative.parts
                    or '..' in relative.parts or path.suffix not in {'.py', '.pyc', '.so'}):
                continue
            resolved = path.resolve()
            if resolved != path or not resolved.is_relative_to(lib):
                continue
            parts = list(relative.parts)
            if not parts:
                continue
            if parts[0] in {'__pycache__', 'lib-dynload'}:
                parts.pop(0)
            top = parts[0].split('.')[0] if parts else ''
            if top in sys.stdlib_module_names:
                return True
        return False
    def safe_path(path):
        if path is None:
            return None, 'NO_PATH'
        if path in allowed:
            return str(path), 'EXACT_REPORT_SOURCE_OR_METADATA'
        if library_code(path):
            return str(path), 'INTERPRETER_STDLIB_CODE'
        if path == root or root in path.parents:
            relative = path.relative_to(root)
            category = relative.parts[0] if relative.parts else ''
            category = category if category in {'00_root_seed','04_reports','06_services','09_configs','10_scripts','11_packages','14_ledgers'} else 'OTHER'
            return str(root/category/'[REDACTED]'), 'NON_ALLOWLISTED_HUB_PATH'
        return '[REDACTED_OUTSIDE_KNOWN_ROOTS]', 'OTHER_PATH'
    def audit(event, args):
        reject, reason, path = False, None, None
        if event == 'open':
            raw_path, mode, flags = args
            reject = bool((flags or 0) & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
            reject = reject or isinstance(mode, str) and any(c in mode for c in 'wax+')
            if reject:
                reason = 'WRITE_DENIED'
            if isinstance(raw_path, (str, bytes)):
                path = Path(os.path.abspath(os.fsdecode(raw_path)))
                if path == root or root in path.parents:
                    exact = path in allowed and path.resolve() == path
                    imported_stdlib = library_code(path) and import_loader_active()
                    if not exact and not imported_stdlib:
                        reject = True
                        reason = reason or 'PATH_NOT_EXACT_METADATA_OR_STDLIB_IMPORT'
        elif event == 'sqlite3.connect':
            reject = str(args[0]) != (root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro'
            reason = 'NON_CANONICAL_OR_WRITABLE_SQLITE'
        elif event in {'subprocess.Popen','os.system','os.exec','os.fork','socket.connect',
                       'socket.bind','os.mkdir','os.remove','os.rename','os.rmdir',
                       'os.link','os.symlink','os.chmod','os.chown','os.truncate'}:
            reject, reason = True, 'SIDE_EFFECT_DENIED'
        if reject:
            events.append(event)
            if len(details) < 32:
                shown, category = safe_path(path)
                details.append({'event': event, 'path': shown, 'path_class': category,
                    'reason': reason, 'error_class': 'PermissionError'})
            raise PermissionError('SMOKE_SCOPE_DENIED')
    return audit

audit = make_audit(R, EXPECTED, stdlib_roots, denied, denied_details)
'''


def successor():
    old = B/'live_smoke.py'
    assert hashlib.sha256(old.read_bytes()).hexdigest() == R1_SHA256, 'R1_IDENTITY_DRIFT'
    module = runpy.run_path(str(old), run_name='immutable_probe_definition_only')
    tree = ast.parse(module['REMOTE_CODE'])
    replacement = ast.parse(AUDIT_CODE).body
    nodes = []
    skipping = False
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'allowed' for t in node.targets):
            nodes.extend(replacement)
            skipping = True
        if skipping:
            if isinstance(node, ast.FunctionDef) and node.name == 'audit':
                skipping = False
            continue
        if isinstance(node, ast.Try):
            node.finalbody.insert(0, ast.parse("result['denied_operations'] = denied_details").body[0])
        nodes.append(node)
    assert not skipping and sum(isinstance(n, ast.FunctionDef) and n.name == 'make_audit' for n in nodes) == 1
    tree.body = nodes
    module['REMOTE_CODE'] = ast.unparse(ast.fix_missing_locations(tree))
    compile(module['REMOTE_CODE'], 'guarded_stdin_smoke_r2', 'exec')
    module['__file__'] = str(Path(__file__).resolve())
    module['main'].__globals__.update(REMOTE_CODE=module['REMOTE_CODE'], __file__=module['__file__'])
    return module


def self_test():
    import contextlib
    import importlib.util
    import io
    import json
    import os
    import resource
    import signal
    import tempfile
    import types
    import unittest
    resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16*1024*1024, 16*1024*1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    signal.signal(signal.SIGALRM, lambda *args: (_ for _ in ()).throw(TimeoutError('FIXTURE_WALL_LIMIT')))
    signal.alarm(30)
    original = hashlib.sha256((B/'live_smoke.py').read_bytes()).hexdigest()
    successor()
    env = {'Path': Path, 'sys': sys, 'os': os}
    tree = ast.parse(AUDIT_CODE)
    definition = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'make_audit')
    exec(compile(ast.Module(body=[definition], type_ignores=[]), 'actual_r2_audit', 'exec'), env)
    state = {'active': False, 'hook': None}
    sys.addaudithook(lambda event, args: state['hook'](event, args) if state['active'] else None)
    @contextlib.contextmanager
    def active():
        state['active'] = True
        try:
            yield
        finally:
            state['active'] = False
    class BoundaryTests(unittest.TestCase):
        def setUp(self):
            self.tmp = tempfile.TemporaryDirectory(dir=B)
            self.root = Path(self.tmp.name).resolve()
            self.lib = self.root/'06_services/runtime/lib/python-fixture'
            self.lib.mkdir(parents=True)
            self.code = self.lib/'decimal.py'
            self.code.write_text('VALUE = 7\n')
            self.protected = self.root/'11_packages/private/result.json'
            self.protected.parent.mkdir(parents=True)
            self.protected.write_text('{"DO_NOT_READ":"SYNTHETIC_SENTINEL"}')
            self.events, self.details = [], []
            self.hook = env['make_audit'](self.root, [], [self.lib], self.events, self.details)
            state['hook'] = self.hook
        def tearDown(self):
            state['active'] = False
            self.tmp.cleanup()
        def test_actual_import_loader_can_read_code_below_hub_runtime(self):
            spec = importlib.util.spec_from_file_location('r2_fixture_decimal', self.code)
            m = importlib.util.module_from_spec(spec)
            with active():
                spec.loader.exec_module(m)
            self.assertEqual(m.VALUE, 7)
            self.assertEqual(self.events, [])
        def test_stdlib_code_is_not_general_file_read_permission(self):
            with active(), self.assertRaises(PermissionError):
                self.code.read_bytes()
            self.assertEqual(self.details[0]['path_class'], 'INTERPRETER_STDLIB_CODE')
        def test_protected_body_and_qq_config_denied_with_redacted_path(self):
            for p in (self.protected, self.root/'09_configs/qq-secret.json'):
                with self.assertRaises(PermissionError):
                    self.hook('open', (str(p), 'r', os.O_RDONLY))
            raw = json.dumps(self.details)
            self.assertNotIn('result.json', raw)
            self.assertNotIn('qq-secret', raw)
            self.assertNotIn('SYNTHETIC_SENTINEL', raw)
            self.assertIn('[REDACTED]', raw)
        def test_no_write_network_process_or_noncanonical_db_exception(self):
            for event, args in [('open',(str(self.code),'w',os.O_WRONLY)),
                    ('socket.connect',()),('subprocess.Popen',()),
                    ('sqlite3.connect',(str(self.root/'14_ledgers/protected.sqlite3'),))]:
                with self.assertRaises(PermissionError):
                    self.hook(event,args)
        def test_site_packages_unknown_modules_and_symlinks_not_allowed(self):
            for p in (self.lib/'site-packages/decimal.py', self.lib/'private_result.py'):
                p.parent.mkdir(parents=True,exist_ok=True); p.write_text('VALUE=1\n')
                spec = importlib.util.spec_from_file_location('r2_forbidden_fixture',p)
                with active(), self.assertRaises(PermissionError):
                    spec.loader.exec_module(importlib.util.module_from_spec(spec))
            self.code.unlink(); self.code.symlink_to(self.protected)
            with self.assertRaises(PermissionError):
                self.hook('open',(str(self.code),'r',os.O_RDONLY))
        def test_actual_three_source_imports_and_snapshot_seven_dim_build(self):
            names = ('reporting_snapshot','reporting_dimensions','operating_report')
            previous = {name:sys.modules.get(name) for name in names}
            paths = {name: self.root/'10_scripts'/(name+'.py') for name in names}
            raw = {}
            for name, path in paths.items():
                path.parent.mkdir(exist_ok=True)
                raw[name] = (B/'candidate/10_scripts'/(name+'.py')).read_bytes()
                path.write_bytes(raw[name])
            state['hook'] = env['make_audit'](self.root, paths.values(), [self.lib], self.events, self.details)
            try:
                with active():
                    modules = {}
                    for name, path in paths.items():
                        m=types.ModuleType(name);m.__file__=str(path);sys.modules[name]=m
                        exec(compile(raw[name],str(path),'exec'),m.__dict__);modules[name]=m
                    s,d,r=(modules[name] for name in names)
                fixture = runpy.run_path(str(B/'tests/test_report_closure.py'),run_name='fixture_definitions')
                # The fixture writes synthetic canonical data only while the audit is inactive.
                fixture['fixture'](self.root,s)
                fixture['insert'](self.root,'tasks.jsonl',fixture['task'](s),fixture['START'])
                s.read_paired_receipts=lambda root, observed: ([],{'status':'UNKNOWN','reason':'SMOKE_EXCLUDED'})
                s.read_delivery_health=lambda root, observed: ({},{'status':'UNKNOWN','reason':'SMOKE_EXCLUDED'})
                with active():
                    snap=s.collect_snapshot(self.root,window_end=fixture['END'],observed_at=fixture['END'])
                    report=r.project_report(snap,as_of=fixture['END'],generated_at=fixture['END'])
                self.assertEqual(snap['source_watermarks']['canonical']['status'],'READ')
                dims=report['seven_dimensions']['dimensions']
                self.assertEqual(len(dims),7)
                self.assertTrue(all(x['source_identity']==snap['source_identity'] for x in dims))
                self.assertEqual(self.events,[])
            finally:
                for name, old in previous.items():
                    if old is None: sys.modules.pop(name,None)
                    else: sys.modules[name]=old
    output=io.StringIO()
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BoundaryTests))
    signal.alarm(0)
    assert hashlib.sha256((B/'live_smoke.py').read_bytes()).hexdigest()==original==R1_SHA256
    print(output.getvalue(),end='')
    print(json.dumps({'tests':result.testsRun,'pass':result.wasSuccessful(),'remote_execution':False,
        'r1_unchanged':True,'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'cpu_limit_seconds':20,'wall_limit_seconds':30,'single_process':True}))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        raise SystemExit(self_test())
    raise SystemExit(successor()['main']())
