"""Only the new dir_fd counterexample and necessary absolute-home positive.
No actual SDK, Provider, production path or old suite is executed.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

class DirfdOpen(unittest.TestCase):
    def execute(self, body):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / 'home';outside = root / 'outside'
            home.mkdir();outside.mkdir()
            script = '''
import json,os,posix,sys
from pathlib import Path
from isolation_boundary import Boundary,BoundaryViolation
home=Path(sys.argv[1]);outside=Path(sys.argv[2])
# Native alias predates installation, but readonly directory fd is acquired after it.
native_open=posix.open
os.chdir(home)
boundary=Boundary(home,(Path(sys.argv[3]),outside))
boundary.install()
fd=os.open(outside,os.O_RDONLY|os.O_DIRECTORY)
''' + body
            r = subprocess.run([sys.executable,'-B','-c',script,str(home),str(outside),str(Path(__file__).parent)],
                cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
            self.assertEqual(r.returncode,0,r.stderr)
            return json.loads(r.stdout), list(outside.iterdir()), list(home.iterdir())

    def test_readonly_outside_dirfd_refused_including_native_alias(self):
        result, outside, _ = self.execute('''
for opener in (os.open,native_open):
 try:
  x=opener('outside-write.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL,dir_fd=fd)
  os.close(x);raise AssertionError('dir_fd escape allowed')
 except BoundaryViolation:pass
os.close(fd)
print(json.dumps(boundary.denied))
''')
        self.assertEqual(result,['relative_open_base_unobservable']*2)
        self.assertEqual(outside,[])

    def test_absolute_home_positive_and_ambiguous_home_dirfd_refused(self):
        result, outside, home = self.execute('''
x=os.open(home/'legal.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(x,'w') as stream:stream.write('{}')
homefd=os.open(home,os.O_RDONLY|os.O_DIRECTORY)
try:
 x=os.open('ambiguous.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL,dir_fd=homefd)
 os.close(x);raise AssertionError('unobservable base allowed')
except BoundaryViolation:pass
os.close(homefd);os.close(fd)
print(json.dumps(boundary.denied))
''')
        self.assertEqual(result,['relative_open_base_unobservable'])
        self.assertEqual(outside,[])
        self.assertEqual([p.name for p in home],['legal.json'])

if __name__ == '__main__':
    unittest.main()
