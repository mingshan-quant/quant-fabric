"""Two classifier-only counterexamples; original R6-R3 runtime stays read-only.

Run in a network-denied OS sandbox:
python3 -I -S -B CLOUD_COUNTEREXAMPLES_R6_R3.py --closure CLOSURE --out FRESH_OUT
Requires the delivered author Cache fixture only. No real SDK or package import.
Exact R6-R3 manifest cc2909f2aa473df0803be2c2f01e9b38501dbb58f84ce1e0f456a3a8ea8202f8.
Fixture source/interpreter/HOME/RECORD and observed HTTPX pin are synthetic.
Assertions are acceptance expectations: unchanged control passes; both defects
fail on R6-R3. Keep original outputs and do not edit or auto-retry source.
"""
import argparse,base64,csv,hashlib,io,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
parser=argparse.ArgumentParser();parser.add_argument('--closure',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
args=parser.parse_args();C=args.closure.resolve();OUT=args.out.resolve()
if OUT.exists():parser.error('fresh output required')
os.umask(0o077);OUT.mkdir(parents=True,mode=0o700);tempfile.tempdir=str(OUT)
def audit(event,values):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','os.exec','os.fork','sqlite3.connect'):
        raise RuntimeError('network/process/DB forbidden')
    if event=='import' and str(values[0]).split('.')[0] in ('httpx','httpcore','dotenv','openai','run_agent','agent','hermes_cli'):
        raise RuntimeError('real SDK/dependency import forbidden')
    if event=='open' and isinstance(values[0],(str,bytes,os.PathLike)):
        path=Path(os.fsdecode(values[0])).resolve();mode,flags=values[1:3]
        if path.name=='.env':raise RuntimeError('credential read forbidden')
        writing=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)
        if writing and not path.is_relative_to(OUT):raise RuntimeError('write outside test output')
sys.addaudithook(audit);sys.path[:0]=[str(C/'tests'),str(C/'runtime')]
from test_home_transport_cache_r6_r3 import Cache
import sdk_dependency_cache as cache
rows=[];sha=lambda b:hashlib.sha256(b).hexdigest()
class Counterexamples(Cache):
    def test_positive_unchanged_owned_HTTPX(self):
        path=self.paths['httpx/__init__.py'];module=self.module('httpx',path)
        with patch.dict(sys.modules,{'httpx':module}),patch.dict(os.environ,{'HERMES_HOME':'fixture-before'}):
            result=self.bound.activate_process()
            rows.append(dict(case='positive_unchanged_owned_HTTPX',allowed=result,HOME_activated=os.environ['HERMES_HOME']==str(self.n.home)))
            self.assertTrue(result)
    def test_CE_R6_R3_01_observed_root_changes_before_RECORD_capture(self):
        path=self.paths['httpx/__init__.py'];module=self.module('httpx',path)
        old=sha(path.read_bytes());original=cache._read;changed=[];trace=[]
        def read(file,maximum):
            raw=original(file,maximum)
            if Path(file)==path:trace.append('root_file_read')
            if Path(file).name=='METADATA' and not changed:
                # The observed-root hash comparison has already completed.
                # Model an installation replacement without forging module fields.
                changed.append(True);trace.append('replace_source_and_RECORD_after_root_pin')
                replacement=b'changed installation file after observed root pin\n'
                path.write_bytes(replacement)
                digest=base64.urlsafe_b64encode(hashlib.sha256(replacement).digest()).decode().rstrip('=')
                out=io.StringIO();csv.writer(out,lineterminator='\n').writerow(('httpx/__init__.py','sha256='+digest,str(len(replacement))))
                (self.site/'httpx-0.28.1.dist-info/RECORD').write_text(out.getvalue())
            if Path(file).name=='RECORD':trace.append('RECORD_read')
            return raw
        result=None;error=None
        with patch.dict(sys.modules,{'httpx':module}),patch.dict(os.environ,{'HERMES_HOME':'fixture-before'}),patch.object(cache,'_read',side_effect=read):
            try:result=self.bound.activate_process()
            except ValueError as exc:error=str(exc)
            activated=os.environ['HERMES_HOME']==str(self.n.home)
            unchanged=sys.modules['httpx'] is module
        rows.append(dict(case='CE_R6_R3_01',allowed=result,error=error,HOME_activated=activated,
            observed_pin_sha256=old,current_file_sha256=sha(path.read_bytes()),module_object_and_origin_unchanged=unchanged,
            trace=trace,SDK_calls=0,Provider_calls=0,journal_unchanged=self.f.l.path.read_bytes()==self.before))
        self.assertTrue(changed);self.assertNotEqual(old,sha(path.read_bytes()))
        self.assertIsNotNone(error,'changed pinned root accepted via later consistent RECORD')
        self.assertFalse(activated)
    def test_CE_R6_R3_02_valid_empty_owned_dependency_module(self):
        self.dist('httpcore','1.0.9',{'httpcore/__init__.py':b'# synthetic dependency root\n',
            'httpcore/_backends/__init__.py':b''})
        path=self.paths['httpcore/_backends/__init__.py'];module=self.module('httpcore._backends',path)
        compile(path.read_bytes(),str(path),'exec') # Empty Python package is valid.
        result=None;error=None
        with patch.dict(sys.modules,{'httpcore._backends':module}),patch.dict(os.environ,{'HERMES_HOME':'fixture-before'}):
            try:result=self.bound.activate_process()
            except ValueError as exc:error=str(exc)
            activated=os.environ['HERMES_HOME']==str(self.n.home)
        rows.append(dict(case='CE_R6_R3_02',allowed=result,error=error,HOME_activated=activated,
            module_bytes=0,RECORD_size=0,RECORD_sha256=sha(b''),valid_python_source=True,
            distribution='httpcore',declared_dependency=True,SDK_calls=0,Provider_calls=0,
            journal_unchanged=self.f.l.path.read_bytes()==self.before))
        self.assertIsNone(error,'valid empty RECORD-owned transport package falsely refused')
        self.assertTrue(result)
suite=unittest.TestSuite(Counterexamples(n) for n in Counterexamples.__dict__ if n.startswith('test_'))
r=unittest.TextTestRunner(verbosity=2).run(suite)
(OUT/'RAW.json').write_text(json.dumps(rows,indent=2)+'\n')
(OUT/'RESULTS.json').write_text(json.dumps(dict(tests_run=r.testsRun,failures=len(r.failures),errors=len(r.errors),
    real_SDK_calls=0,Provider_calls=0,production_writes=0),indent=2)+'\n')
raise SystemExit(not r.wasSuccessful())
