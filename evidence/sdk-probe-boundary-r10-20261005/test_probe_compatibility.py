"""R9's precise boundary counterexamples; local isolated children, no full SDK."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SETUP = r'''
import json,logging,os,posix,sys,threading
from pathlib import Path
from types import SimpleNamespace,ModuleType
from isolation_boundary import Boundary,BoundaryViolation
from qualify_isolated_import import WarningEvidence,software_passed
from isolation_boundary import BoundedOutput
from editable_observation import PLACEHOLDER
root=Path(sys.argv[1]);home=root/'home';outside=root/'outside'
home.mkdir();outside.mkdir();candidate=Path(sys.argv[2])
os.chdir(home)
'''

class ProbeCompatibility(unittest.TestCase):
    def execute(self, body):
        with tempfile.TemporaryDirectory() as directory:
            r = subprocess.run([sys.executable,'-B','-c',SETUP+body,directory,str(Path(__file__).parent.resolve())],
                cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
            self.assertEqual(r.returncode,0,r.stderr)
            return json.loads(r.stdout)

    def test_exact_proc_reads_and_fd_positive_unknown_alias_and_writes_refused(self):
        out=self.execute(r'''
(home/'alias').symlink_to('/proc/stat')
b=Boundary(home,(candidate,));b.install()
for path in ('/proc/1/cgroup','/proc/stat','/proc/self/mountinfo'):
 with open(path,'rb') as stream:assert len(stream.read(64))>0
fd=os.open('/proc/stat',os.O_RDONLY)
with os.fdopen(fd,'rb') as stream:assert len(stream.read(32))>0
for path,mode in (('/proc/1/status','rb'),('/proc/stat','wb'),(home/'alias','rb')):
 try:open(path,mode);raise AssertionError('scope widened')
 except BoundaryViolation:pass
print(json.dumps({'denied':b.denied,'observed':b.non_denied_observations}))
''')
        self.assertEqual(out['denied'],['file_read_outside_bound_roots','file_write_outside_isolation',
                                         'file_read_outside_bound_roots'])
        self.assertEqual(len(out['observed']),5)
        self.assertTrue(all(x['kind']=='EXACT_SYSTEM_PROBE_READ' for x in out['observed']))

    def test_absent_dotenv_lookup_is_not_a_secret_read_or_write_permission(self):
        out=self.execute(r'''
(outside/'.env').write_text('SYNTHETIC_SECRET_NEVER_READ')
b=Boundary(home,(candidate,outside));b.install()
for opener in (open,posix.open):
 try:
  opener(home/'.env','rb' if opener is open else os.O_RDONLY)
  raise AssertionError('absent open resumed')
 except FileNotFoundError:pass
for path,mode in ((home/'.env','wb'),(home/'.op.env','rb'),(outside/'.env','rb')):
 try:open(path,mode);raise AssertionError('credential permission widened')
 except BoundaryViolation:pass
print(json.dumps({'denied':b.denied,'observed':b.non_denied_observations,'created':(home/'.env').exists()}))
''')
        self.assertFalse(out['created'])
        self.assertEqual(out['denied'],['credential_file_access']*3)
        self.assertEqual([x['kind'] for x in out['observed']],['NEW_HOME_DOTENV_LOOKUP_ABSENT']*2)

    def test_present_secret_dangling_symlink_and_descriptor_are_refused(self):
        out=self.execute(r'''
(home/'.env').write_text('SYNTHETIC_SECRET_NEVER_READ')
fd=os.open(home/'.env',os.O_RDONLY)
(home/'.op.env').symlink_to(outside/'missing')
b=Boundary(home,(candidate,));b.install()
for operation in (lambda:open(home/'.env','rb'),lambda:open(home/'.op.env','rb'),lambda:os.fdopen(fd,'rb')):
 try:operation();raise AssertionError('credential read happened')
 except BoundaryViolation:pass
os.close(fd)
print(json.dumps({'denied':b.denied}))
''')
        self.assertEqual(out['denied'],['lookup_materialized_file_not_permitted','credential_file_access',
                                         'credential_file_access'])

    def test_absence_race_does_not_resume_native_open(self):
        # Exercise the actual audit method. The synthetic lstat racer materializes
        # a file before raising ENOENT; native open is never reached after audit.
        out=self.execute(r'''
from unittest.mock import patch
b=Boundary(home,(candidate,))
def raced_lstat(path):
 path.write_bytes(b'SYNTHETIC_RACE_BODY_NEVER_READ')
 raise FileNotFoundError
with patch.object(Path,'lstat',raced_lstat):
 try:b.audit('open',(str(home/'.env'),'r',os.O_RDONLY));raise AssertionError('native open could resume')
 except FileNotFoundError:pass
print(json.dumps({'denied':b.denied,'observed':b.non_denied_observations,'materialized':(home/'.env').exists()}))
''')
        self.assertTrue(out['materialized']);self.assertEqual(out['denied'],[])
        self.assertEqual(out['observed'][0]['kind'],'NEW_HOME_DOTENV_LOOKUP_ABSENT')

    def test_registered_virtual_absent_is_enoent_even_with_outside_dirfd(self):
        out=self.execute(r'''
(outside/PLACEHOLDER).write_text('SYNTHETIC_OUTSIDE_BODY_NEVER_READ')
fd=os.open(outside,os.O_RDONLY|os.O_DIRECTORY)
b=Boundary(home,(candidate,),virtual_missing_paths=(PLACEHOLDER,));b.install()
for operation in (lambda:open(PLACEHOLDER,'rb'),lambda:posix.open(PLACEHOLDER,os.O_RDONLY,dir_fd=fd)):
 try:operation();raise AssertionError('virtual string became a filesystem read')
 except FileNotFoundError:pass
for name,mode in ((PLACEHOLDER,'wb'),(PLACEHOLDER+'.fake','rb'),('arbitrary.txt','rb')):
 try:open(name,mode);raise AssertionError('arbitrary relative operation allowed')
 except BoundaryViolation:pass
os.close(fd)
print(json.dumps({'denied':b.denied,'observed':b.non_denied_observations}))
''')
        self.assertEqual(out['denied'],['relative_open_base_unobservable']*3)
        self.assertEqual([x['kind'] for x in out['observed']],['REGISTERED_VIRTUAL_FILE_LOOKUP_ABSENT']*2)

    def test_virtual_materialized_and_unregistered_placeholder_remain_refused(self):
        out=self.execute(r'''
(home/PLACEHOLDER).write_bytes(b'SYNTHETIC_PLACEHOLDER_BODY_NEVER_READ')
b=Boundary(home,(candidate,),virtual_missing_paths=(PLACEHOLDER,))
try:b.audit('open',(PLACEHOLDER,'r',os.O_RDONLY));raise AssertionError('real file accepted')
except BoundaryViolation:pass
unregistered=Boundary(home,(candidate,))
try:unregistered.audit('open',(PLACEHOLDER,'r',os.O_RDONLY));raise AssertionError('registration unnecessary')
except BoundaryViolation:pass
print(json.dumps({'denied':b.denied+unregistered.denied}))
''')
        self.assertEqual(out['denied'],['lookup_materialized_file_not_permitted','relative_open_base_unobservable'])

    def test_real_proc_helper_and_allowlist_parser_do_not_add_approval(self):
        out=self.execute(r'''
host={};exec(compile((candidate/'fixture-host-runtime.py').read_bytes(),'f97608f:hermes_platform/host/runtime.py','exec'),host)
config=ModuleType('hermes_cli.config')
def synthetic_getter():
 host['_read_proc']('/proc/1/cgroup')
 host['_root_mount_has_marker']('/proc/self/mountinfo',('synthetic-impossible-marker',))
 return {} # Source contract: missing command_allowlist yields the empty set.
config.load_config_readonly=synthetic_getter
sys.modules['hermes_cli.config']=config
warning=WarningEvidence();logging.getLogger().addHandler(warning)
loaded=[]
approval={'logger':logging.getLogger('tools.approval'),'load_permanent':lambda patterns:loaded.append(list(patterns)),
          '_lock':threading.Lock(),'_permanent_baseline_by_home':{},'_baseline_key':lambda:'SYNTHETIC_HOME'}
exec(compile((candidate/'fixture-approval-read.py').read_bytes(),'f97608f:tools/approval.py-excerpt','exec'),approval)
b=Boundary(home,(candidate,));b.install()
assert approval['load_permanent_allowlist']()==set()
assert loaded==[[]]
logging.getLogger().removeHandler(warning)
print(json.dumps({'denied':b.denied,'warnings':warning.rows,'loaded_patterns':loaded,'observed':b.non_denied_observations}))
''')
        self.assertEqual(out['denied'],[]);self.assertEqual(out['warnings'],[])
        self.assertEqual(out['loaded_patterns'],[[]])
        functions=[f['function'] for event in out['observed'] for f in event['callers']]
        self.assertIn('_read_proc',functions);self.assertIn('_read_permanent_allowlist',functions)

    def test_warning_denial_stderr_overflow_and_incomplete_diagnostics_still_held(self):
        # Evaluate the real final predicate; no warning exemption or deny clearing.
        for case in ('warning','denial','stderr','overflow','truncated'):
            from isolation_boundary import Boundary,BoundedOutput
            from qualify_isolated_import import WarningEvidence,software_passed
            import logging
            b=Boundary('/tmp',());warning=WarningEvidence();stdout=BoundedOutput();stderr=BoundedOutput()
            if case=='warning':warning.emit(logging.LogRecord('synthetic',logging.WARNING,'',1,'retained warning',(),None))
            elif case=='denial':b.record_denial('retained refusal')
            elif case=='stderr':stderr.write('retained stderr')
            elif case=='overflow':stdout.exceeded=True
            else:b.observation_details_truncated=True
            self.assertFalse(software_passed(None,b,warning,[],stdout,stderr),case)

if __name__=='__main__':unittest.main()
