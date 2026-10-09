"""Recheck Main's directory-durability repair, preserving the earlier failure."""
import ast
import base64
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import unittest
from unittest.mock import patch

OUT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('original_stage_review',OUT/'review_stage.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
initial=json.loads((OUT/'PRE_FREEZE_SOURCEHASH.json').read_bytes())
repair=OUT/'stager-recheck-r1'
repair.mkdir(mode=0o700)
r.OUT=repair
source=(r.B/'stage_D168_query.py').read_bytes()
assert r.sha(source)=='b146cdce2e25945e98779c1094808b766ea86871c5f3b1a14b8767868b82f320'
r.save('STAGER_EXAMINED.py',source)
r.remote=next(n.value.value for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='remote' for t in n.targets))
r.old_bytes={name:(r.OLD/name).read_bytes() for name in initial['old_files']}
assert {k:r.sha(v) for k,v in r.old_bytes.items()}==initial['old_files']
new=dict(r.old_bytes)
new['d_once.py']=(r.C/'candidate/d_once.py').read_bytes()
assert r.sha(new['d_once.py'])==initial['candidate_sha256']
new['REVIEW.json']=b'{"verdict":"SYNTHETIC_NOT_A_QUALIFICATION_LOCAL_FIXTURE"}\n'
r.new_rows=[{'name':name,'old_sha256':r.sha(raw),'new_sha256':r.sha(new[name]),'data':base64.b64encode(new[name]).decode()} for name,raw in r.old_bytes.items()]


class AddedDurabilityChecks(unittest.TestCase):
    def test_directory_fsync_failure_stops_before_any_replace(self):
        root=r.fixture('directory-sync-error')
        original=os.fsync
        def fail_directory(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):raise OSError('synthetic_directory_fsync_error')
            return original(fd)
        with patch.object(os,'fsync',fail_directory):
            with self.assertRaisesRegex(OSError,'synthetic_directory_fsync_error'):r.execute(root)
        self.assertFalse(any(e['operation']=='replace' for e in r.EVIDENCE[root.name]['events']))
        self.assertTrue(all((root/name).read_bytes()==raw for name,raw in r.old_bytes.items()))
        self.assertFalse((root/'query-r1-preimage/result.json').exists())
        with self.assertRaises(FileExistsError):r.execute(root)

    def test_completion_result_directory_synced_before_return(self):
        root=r.fixture('completion-directory-barrier')
        result=r.execute(root)
        self.assertEqual(result['state'],'CAS_APPLIED_NOT_DISPATCHED')
        events=r.EVIDENCE[root.name]['events']
        self.assertEqual(events[-1],{'operation':'fsync','path':'query-r1-preimage'})
        self.assertEqual(events[-2],{'operation':'fsync','path':'query-r1-preimage/result.json'})
        replacements=[i for i,e in enumerate(events) if e['operation']=='replace']
        self.assertEqual([events[i]['target'] for i in replacements],['d_once.py','REVIEW.json'])
        self.assertTrue(any(e=={'operation':'fsync','path':'.'} for e in events[replacements[-1]+1:]))


suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(r.StageChecks),unittest.defaultTestLoader.loadTestsFromTestCase(AddedDurabilityChecks)])
with (repair/'STAGER_RECHECK_OUTPUT.txt').open('x') as stream:
    with contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
        result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
assert not r.AUDIT
r.save('STAGER_RECHECK_EVENTS.json',r.EVIDENCE)
summary=dict(tests_run=result.testsRun,failures=len(result.failures),errors=len(result.errors),passed=result.wasSuccessful(),
    stager_sha256=r.sha(source),prior_stager_sha256=initial['stager_sha256'],candidate_sha256=initial['candidate_sha256'],
    old_source_unchanged=all((r.OLD/name).read_bytes()==raw for name,raw in r.old_bytes.items()),
    stager_unchanged=(r.B/'stage_D168_query.py').read_bytes()==source,network_calls=0,dispatch_calls=0,audit=r.AUDIT,
    previous_failure_preserved=True)
r.save('STAGER_RECHECK_RESULT.json',summary)
print(json.dumps(summary))
