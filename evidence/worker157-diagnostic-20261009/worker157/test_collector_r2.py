"""Offline differential tests for collector-r2's pre-read budget boundary only."""
import ast
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock
sys.dont_write_bytecode=True
import maintenance004_common as c
import collect_maintenance004 as old
import collect_maintenance004_r2 as new

OUT=Path(__file__).resolve().parent
E=OUT/'collector-r2-tests'
E.mkdir(exist_ok=True)
(E/'scratch').mkdir(exist_ok=True)
tempfile.tempdir=str(E/'scratch')
shutil._use_fd_functions=False
ATTEMPTS=[]
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','ctypes.dlopen'):
        ATTEMPTS.append(event);raise RuntimeError('OFFLINE_ONLY')
    paths=[]
    if event=='open':
        path,mode,flags=args
        if isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND): paths=[path]
    elif event in ('os.mkdir','os.remove','os.rmdir','os.chmod','os.utime','os.truncate'): paths=[args[0]]
    elif event in ('os.rename','os.link'): paths=list(args[:2])
    elif event=='os.symlink': paths=[args[1]]
    for path in paths:
        if isinstance(path,int):continue
        if not Path(os.path.abspath(os.fsdecode(path))).is_relative_to(E):
            ATTEMPTS.append('OUTSIDE_TEST_WRITE');raise RuntimeError('OUTSIDE_TEST_WRITE')
sys.addaudithook(audit)
COUNTERS={}

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.inbox=self.root/'03_evidence/inbox';self.inbox.mkdir(parents=True)
        p=mock.patch.object(c,'ROOT',self.root);p.start();self.addCleanup(p.stop)
    def row(self,name,raw,declared=None,digest=None):
        (self.inbox/name).write_bytes(raw)
        return {'commit_seq':100,'ledger_path':str(self.root/'14_ledgers/evidence_index.jsonl'),
                'payload':{'stored_as':name,'content_sha256':digest or c.sha(raw),'size_bytes':len(raw) if declared is None else declared}}
    def raw(self,size):
        base=json.dumps({'task_id':c.TASK,'status_ok':False,'system_executable_custody':
            {'verify':{'long':-2146762496,'hex':'0x800B0100'},'close':{'long':0}}}).encode()
        self.assertGreaterEqual(size,len(base))
        return base+b' '*(size-len(base))
    @contextlib.contextmanager
    def meter(self, after_read=None):
        native=os.fdopen; reads=[]
        class Stream:
            def __init__(self,stream):self.stream=stream
            def fileno(self):return self.stream.fileno()
            def read(self,n):
                data=self.stream.read(n);reads.append({'requested':n,'returned':len(data)})
                if after_read:after_read()
                return data
            def __enter__(self):return self
            def __exit__(self,*args):self.stream.close()
        def opening(*args,**kwargs):
            self.assertEqual(kwargs.get('buffering'),0)
            return Stream(native(*args,**kwargs))
        with mock.patch.object(new.os,'fdopen',side_effect=opening):yield reads
    def test_original_counterexample_preserved_and_r2_rejects_before_read(self):
        raw=self.raw(256*1024)
        rows=[self.row(str(i)+'.json',raw) for i in range(17)]
        calls=[]
        def old_reader(path,digest):
            calls.append(len(raw));return raw
        with mock.patch.object(c,'pinned',side_effect=old_reader):before=old.evidence(rows)
        self.assertEqual(len(calls),17);self.assertEqual(sum(calls),4456448)
        self.assertEqual(before[-1]['error'],'small_report_budget_exceeded')
        with self.meter() as reads:after=new.evidence(rows)
        self.assertEqual(len(reads),16);self.assertEqual(sum(x['returned'] for x in reads),4194304)
        self.assertEqual(after[-1]['error'],'small_report_budget_exceeded')
        self.assertEqual(after[-1]['readback'],'UNAVAILABLE_OR_MISMATCH')
        COUNTERS['17_unique_256KiB_reports']={'r1_reads':len(calls),'r1_bytes':sum(calls),
           'r2_reads':len(reads),'r2_bytes':sum(x['returned'] for x in reads),'last_error':after[-1]['error']}
    def test_count_cap_without_byte_exhaustion(self):
        rows=[self.row(str(i)+'.json',self.raw(1024)) for i in range(17)]
        with self.meter() as reads:out=new.evidence(rows)
        self.assertEqual(len(reads),16);self.assertEqual(out[-1]['error'],'small_report_budget_exceeded')
    def test_remaining_bytes_less_than_next_report(self):
        sizes=[2*1024*1024,2*1024*1024-100,300]
        rows=[self.row(str(i)+'.json',self.raw(s)) for i,s in enumerate(sizes)]
        with self.meter() as reads:out=new.evidence(rows)
        self.assertEqual(len(reads),2);self.assertEqual(sum(x['returned'] for x in reads),4194204)
        self.assertEqual(out[-1]['error'],'small_report_budget_exceeded')
    def test_zero_remaining_does_not_probe_next_byte(self):
        rows=[self.row(str(i)+'.json',self.raw(2*1024*1024)) for i in range(3)]
        with self.meter() as reads:out=new.evidence(rows)
        self.assertEqual(len(reads),2);self.assertEqual(sum(x['returned'] for x in reads),4194304)
        self.assertEqual(out[-1]['error'],'small_report_budget_exceeded')
    def test_declared_size_lie_rejected_without_read(self):
        row=self.row('lie.json',self.raw(1024),declared=200)
        with self.meter() as reads:out=new.evidence([row])
        self.assertEqual(reads,[]);self.assertEqual(out[0]['error'],'evidence_size_mismatch')
    def test_declared_invalid_and_over_per_file_cap(self):
        row=self.row('size.json',self.raw(1024))
        for value in (-1,True,'1024',2*1024*1024+1,None):
            row['payload']['size_bytes']=value
            with self.subTest(value=value),self.meter() as reads:
                out=new.evidence([row])
                self.assertEqual(reads,[]);self.assertEqual(out[0]['error'],'evidence_size_invalid')
    def test_hash_failures_still_charge_budget(self):
        rows=[self.row(str(i)+'.json',self.raw(2*1024*1024),digest='0'*64) for i in range(3)]
        with self.meter() as reads:out=new.evidence(rows)
        self.assertEqual(len(reads),2);self.assertEqual(sum(x['returned'] for x in reads),4194304)
        self.assertIn('identity_mismatch',out[0]['error']);self.assertEqual(out[-1]['error'],'small_report_budget_exceeded')
    def test_parse_failures_still_charge_budget(self):
        rows=[self.row(str(i)+'.json',b'X'*(2*1024*1024)) for i in range(3)]
        with self.meter() as reads:out=new.evidence(rows)
        self.assertEqual(len(reads),2);self.assertEqual(out[0]['error_type'],'JSONDecodeError')
        self.assertEqual(out[-1]['error'],'small_report_budget_exceeded')
    def test_growth_between_lstat_and_open_does_not_read(self):
        row=self.row('grow.json',self.raw(1024));native=os.open
        def opening(path,*args,**kwargs):
            if str(path).endswith('grow.json'):
                with open(path,'ab') as f:f.write(b'X')
            return native(path,*args,**kwargs)
        with mock.patch.object(new.os,'open',side_effect=opening),self.meter() as reads:out=new.evidence([row])
        self.assertEqual(reads,[]);self.assertEqual(out[0]['error'],'evidence_changed_before_read')
    def test_growth_during_read_stays_bounded_and_rejected(self):
        row=self.row('grow.json',self.raw(1024))
        def grow():
            with (self.inbox/'grow.json').open('ab') as f:f.write(b'X')
        with self.meter(after_read=grow) as reads:out=new.evidence([row])
        self.assertEqual(reads,[{'requested':1024,'returned':1024}])
        self.assertEqual(out[0]['error'],'evidence_changed_during_read')
    def test_duplicate_and_long_preserved(self):
        raw=self.raw(1024);row=self.row('004.json',raw)
        with self.meter() as reads:out=new.evidence([row,row])
        self.assertEqual(len(reads),1);self.assertEqual(len(out),1);self.assertEqual(out[0]['readback'],'MATCHED')
        self.assertEqual(out[0]['raw_utf8'].encode(),raw)
        self.assertEqual(out[0]['payload']['system_executable_custody']['verify']['long'],-2146762496)
    def test_path_guards_still_reject(self):
        row=self.row('original.json',self.raw(1024))
        os.link(self.inbox/'original.json',self.inbox/'hard.json')
        row['payload']['stored_as']='hard.json'
        with self.meter() as reads:out=new.evidence([row])
        self.assertEqual(reads,[]);self.assertEqual(out[0]['error'],'plain_single_link_required')
        (self.inbox/'sym.json').symlink_to(self.inbox/'original.json');row['payload']['stored_as']='sym.json'
        with self.meter() as reads:out=new.evidence([row])
        self.assertEqual(reads,[]);self.assertEqual(out[0]['error'],'plain_single_link_required')
        row['payload']['stored_as']='../other.json'
        with self.assertRaisesRegex(ValueError,'unsafe_evidence'):new.evidence([row])
    def test_unchanged_functions_ast(self):
        def functions(path):
            return {n.name:ast.dump(n) for n in ast.parse(path.read_bytes()).body if isinstance(n,ast.FunctionDef)}
        a,b=functions(OUT/'collect_maintenance004.py'),functions(OUT/'collect_maintenance004_r2.py')
        self.assertEqual(set(b)-set(a),{'read_small_report'})
        for name in set(a)-{'evidence'}:self.assertEqual(a[name],b[name],name)

if __name__=='__main__':
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    (E/'output.txt').write_text(stream.getvalue().replace(str(OUT),'$WORKER157'))
    summary={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
        'passed':result.wasSuccessful(),'cases':COUNTERS,'forbidden_attempts':ATTEMPTS,
        'ssh_calls':0,'production_reads':0,'production_writes':0,'new_tasks':0,'model_calls':0,
        'qualification':'BUILDER_TEST_ONLY_PENDING_BOOLE_REVIEW','tested_at_utc':c.utc()}
    (E/'summary.json').write_bytes(c.encode(summary));print(json.dumps(summary))
    raise SystemExit(0 if result.wasSuccessful() and not ATTEMPTS else 1)
