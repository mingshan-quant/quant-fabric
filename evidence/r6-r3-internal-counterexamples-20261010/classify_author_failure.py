"""Classify the cold stdlib import assertion, never change the author test."""
import email.message,email.iterators,email._encoded_words
import json,os,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;OUT=HERE/'stdlib-control';OUT.mkdir(mode=0o700)
os.umask(0o077);tempfile.tempdir=str(OUT)
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','sqlite3.connect'):
        raise RuntimeError('no network/process/DB')
    if event=='import' and str(args[0]).split('.')[0] in ('run_agent','openai','httpx','httpcore','dotenv'):
        raise RuntimeError('no real SDK')
    if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
        p=Path(os.fsdecode(args[0])).resolve();mode,flags=args[1:3]
        if p.name=='.env':raise RuntimeError('no credentials')
        writing=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)
        if writing and not p.is_relative_to(OUT):raise RuntimeError('fixture writes only')
sys.addaudithook(audit);sys.path[:0]=[str(HERE/'input/closure/tests'),str(HERE/'input/closure/runtime')]
from test_home_transport_cache_r6_r3 import Cache
r=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([Cache('test_read_only_classifier_does_not_clear_module_cache')]))
(OUT/'RESULTS.json').write_text(json.dumps(dict(tests_run=r.testsRun,failures=len(r.failures),errors=len(r.errors),
    preloaded_stdlib_only=['email.message','email.iterators','email._encoded_words'],original_assertion_unchanged=True),indent=2)+'\n')
raise SystemExit(not r.wasSuccessful())
