"""Boundary tests only; no installed SDK, AIAgent, Provider or production path."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

class IsolationBoundary(unittest.TestCase):
    def test_parent_outside_fixed_roots_cannot_create_state(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable,'-B','qualify_isolated_import.py',
                '--installation',directory,'--sandbox-parent',str(Path(__file__).parent)],
                cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
            self.assertEqual(result.returncode,2,result.stderr)
            self.assertIn('sandbox_parent_outside_fixed_qualification_roots',json.loads(result.stdout)['error'])

    def test_preflight_rejection_reports_held_without_sdk(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            installation = root / 'synthetic_installation'
            sandbox = root / 'sandbox'
            installation.mkdir();sandbox.mkdir()
            result = subprocess.run([sys.executable,'-B','qualify_isolated_import.py',
                '--installation',str(installation),'--sandbox-parent',str(sandbox)],
                cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
            self.assertEqual(result.returncode,2,result.stderr)
            self.assertEqual(json.loads(result.stdout)['status'],'HELD_PREFLIGHT_FAILED')
            self.assertEqual(list(sandbox.iterdir()),[])

    def test_exact_native_home_functions_route_state_to_fresh_home(self):
        # Original official function bodies; no SDK import/recovery or fallback call.
        code = '''
import os,tempfile,json,sqlite3
from pathlib import Path
from native_home_excerpt import get_hermes_home,get_process_hermes_home,_db_path
root=Path(tempfile.mkdtemp());isolated=root/'isolated';isolated.mkdir()
live=root/'live';live.mkdir();(live/'state.db').write_bytes(b'SYNTHETIC_UNTOUCHED')
os.environ['HERMES_HOME']=str(isolated)
assert get_hermes_home()==isolated and get_process_hermes_home()==isolated
with sqlite3.connect(_db_path()) as conn:conn.execute('CREATE TABLE synthetic_check(id INTEGER)')
assert (live/'state.db').read_bytes()==b'SYNTHETIC_UNTOUCHED'
print(json.dumps({'isolated':_db_path()==isolated/'state.db','live_untouched':True}))
'''
        result = subprocess.run([sys.executable,'-B','-c',code],cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),{'isolated':True,'live_untouched':True})

    def child(self, body):
        prefix = '''
import os, json, sqlite3, tempfile
from pathlib import Path
from isolation_boundary import Boundary
root=Path(tempfile.mkdtemp())
home=root/'isolated';home.mkdir()
outside=root/'live';outside.mkdir();(outside/'state.db').write_bytes(b'UNTOUCHED_SYNTHETIC_LIVE_SENTINEL')
boundary=Boundary(home,(Path(__file__).parent if '__file__' in globals() else Path.cwd(),))
boundary.install()
'''
        result = subprocess.run([sys.executable, '-B', '-c', prefix + body],
            cwd=Path(__file__).parent, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)
    def test_isolated_sqlite_and_cache_write_allowed(self):
        r = self.child('''
with sqlite3.connect(home/'state.db') as conn:conn.execute('CREATE TABLE synthetic_check (id INTEGER)')
(home/'cache').mkdir();(home/'cache'/'check.json').write_text('{}')
print(json.dumps({'denied':boundary.denied,'sqlite':boundary.sqlite_paths}))
''')
        self.assertEqual(r['denied'], [])
        self.assertEqual(len(r['sqlite']), 1)
    def test_live_db_write_read_and_sqlite_connect_rejected(self):
        r = self.child('''
for operation in (lambda:(outside/'state.db').write_bytes(b'OVERWRITE'),
                  lambda:(outside/'state.db').read_bytes(),
                  lambda:sqlite3.connect(outside/'state.db')):
 try:operation();raise AssertionError('unexpected access')
 except RuntimeError:pass
print(json.dumps(boundary.denied))
''')
        self.assertEqual(r, ['file_write_outside_isolation', 'file_read_outside_bound_roots', 'sqlite_outside_isolation'])
    def test_symlink_escape_and_credential_access_rejected(self):
        r = self.child('''
try:os.symlink(outside/'state.db',home/'alias.db');raise AssertionError('symlink allowed')
except RuntimeError:pass
try:(home/'.env').read_text();raise AssertionError('credential read allowed')
except RuntimeError:pass
print(json.dumps(boundary.denied))
''')
        self.assertEqual(r, ['os.symlink', 'credential_file_access'])
    def test_attempt_is_latched_even_when_caller_swallows_exception(self):
        r = self.child('''
try:boundary.audit('socket.connect', (None, ('SYNTHETIC',0)))
except RuntimeError:pass
try:boundary.audit('subprocess.Popen', ('SYNTHETIC',[],None,None))
except RuntimeError:pass
print(json.dumps(boundary.denied))
''')
        self.assertEqual(r, ['socket.connect', 'subprocess.Popen'])
    def test_bound_descriptor_and_synthetic_environment(self):
        # No actual SDK; fd publication and original environment filtering only.
        r = self.child('''
fd=os.open(home/'new.json',os.O_WRONLY|os.O_CREAT,0o600)
with os.fdopen(fd,'w') as handle:handle.write('{}')
print(json.dumps(boundary.denied))
''')
        self.assertEqual(r, [])

    def test_fresh_environment_and_bound_pin_file(self):
        code = '''
import json,os,hashlib
from pathlib import Path
from qualify_isolated_import import fresh_environment,PIN_FILE_SHA
os.environ['DEEPSEEK_API_KEY']='SYNTHETIC_NOT_A_CREDENTIAL'
os.environ['OP_SERVICE_ACCOUNT_TOKEN']='SYNTHETIC'
old_home=os.environ.get('HOME')
fresh_environment(Path('/tmp/SYNTHETIC_HOME_NOT_CREATED'))
print(json.dumps({'key_removed':'DEEPSEEK_API_KEY' not in os.environ and 'OP_SERVICE_ACCOUNT_TOKEN' not in os.environ,
                 'home_preserved':os.environ.get('HOME')==old_home,
                 'pin':hashlib.sha256(Path('official-source-pins.json').read_bytes()).hexdigest()==PIN_FILE_SHA}))
'''
        r=subprocess.run([sys.executable,'-B','-c',code],cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout),{'key_removed':True,'home_preserved':True,'pin':True})

if __name__ == '__main__':
    unittest.main()
