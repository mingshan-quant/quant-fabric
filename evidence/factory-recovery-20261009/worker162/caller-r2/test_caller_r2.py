"""Offline affected caller tests, using the frozen162 fixture and original gate."""
import hashlib
import io
import json
import sys
import types
from pathlib import Path
import unittest

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
import maintenance009_common as c
new=types.ModuleType('fixed009_caller_r2')
new.__file__=str(HERE/'run_maintenance009.py')
exec(compile(Path(new.__file__).read_bytes(),new.__file__,'exec'),new.__dict__)
source=(BASE/'test_maintenance009.py').read_text()
old='EVIDENCE=OUT/\'invocation-tests\''
assert source.count(old)==1
source=source.replace(old,'EVIDENCE=OUT/\'caller-r2/test-results\'')
source=source.replace('import run_maintenance009 as runner','runner=FIXED_R2_RUNNER')
old="""        for m,name in ((runner,'run_maintenance009.py'),(collector,'collect_maintenance009_r2.py')):
            (self.base/name).write_bytes((OUT/name).read_bytes());self.patch(m,'__file__',str(self.base/name))"""
newblock="""        (self.base/'caller-r2').mkdir()
        for m,name in ((runner,'run_maintenance009.py'),(collector,'collect_maintenance009_r2.py')):
            target=self.base/'caller-r2'/name if m is runner else self.base/name
            original=OUT/'caller-r2'/name if m is runner else OUT/name
            target.write_bytes(original.read_bytes());self.patch(m,'__file__',str(target))"""
assert source.count(old)==1
source=source.replace(old,newblock)
old="c.sha((OUT/name).read_bytes()) for name in"
assert source.count(old)==1
source=source.replace(old,"c.sha(((OUT/'caller-r2'/name) if name=='run_maintenance009.py' else (OUT/name)).read_bytes()) for name in")
t=types.ModuleType('frozen162_fixture_with_r2_overlay')
t.__file__=str(BASE/'test_maintenance009.py');t.FIXED_R2_RUNNER=new
exec(compile(source,t.__file__,'exec'),t.__dict__)

class Repair(t.Tests):
    def response(self,mode):
        value=super().response(mode)
        if mode=='dryrun':
            value['manifest']['canonical_transaction']=None
            value['manifest']['post_write_confirmations']=[]
        return value

    def test_dryrun_transaction_and_confirmation_refused(self):
        for mutation in ('transaction','confirmation','missing_transaction','missing_confirmation'):
            value=self.response('dryrun');m=value['manifest']
            if mutation=='transaction':m['canonical_transaction']=super().response('ingest')['manifest']['canonical_transaction']
            if mutation=='confirmation':m['post_write_confirmations']=super().response('ingest')['manifest']['post_write_confirmations']
            if mutation=='missing_transaction':del m['canonical_transaction']
            if mutation=='missing_confirmation':del m['post_write_confirmations']
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):new.accepted(c.encode(value),'dryrun')

    def test_bad_dryrun_cannot_authorize_ingest(self):
        def bad(args,**kw):
            value=super(Repair,self).response('dryrun')
            kw['stdout'].write(c.encode(value));return t.subprocess.CompletedProcess(args,0)
        with t.mock.patch.object(new.subprocess,'run',side_effect=bad) as call:
            self.assertEqual(self.invoke('dryrun'),2)
            with self.assertRaisesRegex(ValueError,'successful_dryrun'):self.invoke('ingest')
        self.assertEqual(call.call_count,1)
        self.assertFalse((self.base/'ingest-009.intent.json').exists())
        result=json.loads((self.base/'dryrun-009.result.json').read_bytes())
        self.assertFalse(result['qualified'])

    def good_dryrun(self):
        with t.mock.patch.object(new.subprocess,'run',side_effect=self.fake):
            self.assertEqual(self.invoke('dryrun'),0)

    def assert_no_ingest(self):
        with t.mock.patch.object(new.subprocess,'run') as call,self.assertRaises(ValueError):self.invoke('ingest')
        call.assert_not_called();self.assertFalse((self.base/'ingest-009.intent.json').exists())

    def test_stdout_tamper_rejected_before_ingest_intent(self):
        self.good_dryrun()
        (self.base/'dryrun-009.stdout').write_bytes(b'{"tampered":true}')
        self.assert_no_ingest()

    def test_stderr_tamper_rejected_before_ingest_intent(self):
        self.good_dryrun()
        (self.base/'dryrun-009.stderr').write_bytes(b'SYNTHETIC_TAMPER')
        self.assert_no_ingest()

    def test_manifest_result_drift_rejected(self):
        self.good_dryrun()
        path=self.base/'dryrun-009.result.json';value=json.loads(path.read_bytes())
        value['manifest']['extra']='SYNTHETIC_DRIFT';path.write_bytes(c.encode(value))
        self.assert_no_ingest()

    def test_matching_rewritten_hash_does_not_hide_transaction(self):
        self.good_dryrun()
        wire=c.encode(super().response('dryrun'));(self.base/'dryrun-009.stdout').write_bytes(wire)
        path=self.base/'dryrun-009.result.json';value=json.loads(path.read_bytes())
        value['stdout_sha256']=c.sha(wire);value['manifest']=json.loads(wire)['manifest']
        path.write_bytes(c.encode(value));self.assert_no_ingest()

    def test_missing_wire_digest_rejected(self):
        self.good_dryrun()
        path=self.base/'dryrun-009.result.json';value=json.loads(path.read_bytes())
        del value['stderr_sha256'];path.write_bytes(c.encode(value));self.assert_no_ingest()

    def test_terminal_drift_rejected(self):
        self.good_dryrun()
        path=self.base/'dryrun-009.result.json';value=json.loads(path.read_bytes())
        value['canonical_commit']=101;path.write_bytes(c.encode(value));self.assert_no_ingest()

stream=io.StringIO()
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Repair))
log=stream.getvalue().replace(str(BASE),'$WORKER162')
(t.EVIDENCE/'output.txt').write_text(log)
summary={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
         'passed':result.wasSuccessful(),'audit_denials':t.AUDIT,'actual_dispatches':0,
         'paid_calls':0,'network_calls':0,'production_writes':0,'independent_review':False,
         'runner_sha256':c.sha((HERE/'run_maintenance009.py').read_bytes()),
         'frozen_fixture_sha256':c.sha((BASE/'test_maintenance009.py').read_bytes()),
         'fixture_delta':'Overlay runner path and real dryrun null/no-confirmation response; same original gate and negative tests',
         'finished_utc':c.utc()}
(t.EVIDENCE/'results.json').write_bytes(c.encode(summary));print(json.dumps(summary))
raise SystemExit(not result.wasSuccessful() or bool(t.AUDIT))
