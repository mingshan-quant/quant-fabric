"""Local-only exact stager delta fixtures; never execute its SSH entrypoint."""
import ast
import base64
import contextlib
from copy import deepcopy
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

OUT = Path(__file__).resolve().parent
B = OUT.parent
OLD = B / 'worker168-readonly-diagnostic/caller-bound'
C = B / 'worker168-caller-query-r1'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
AUDIT = []
EVIDENCE = {}


def guard(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen','os.system','os.posix_spawn','os.fork','os.exec'}:
        AUDIT.append(event)
        raise AssertionError('external operation forbidden')
    paths = []
    if event == 'open' and not isinstance(args[0], int):
        mode, flags = args[1:]
        if (mode and any(x in mode for x in 'wax+')) or flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
            paths.append(args[0])
    elif event in {'os.mkdir','os.remove','os.rmdir','os.chmod','os.utime','os.truncate'} and not isinstance(args[0],int):
        paths.append(args[0])
    elif event in {'os.rename','os.link','os.symlink'}:
        paths.extend(args[:2])
    for value in paths:
        p = Path(os.fsdecode(value)).resolve()
        if p != OUT and OUT not in p.parents:
            AUDIT.append(event)
            raise AssertionError('write outside independent output')


sys.addaudithook(guard)


def save(name, value):
    with (OUT/name).open('xb') as f:
        f.write(value if isinstance(value,bytes) else (json.dumps(value,indent=2)+'\n').encode())


def fixture(label):
    root = OUT / label
    root.mkdir(mode=0o700)
    for name, raw in old_bytes.items():
        (root/name).write_bytes(raw)
    (root/'invocation.lock').touch(mode=0o600)
    return root


def execute(root, rows=None, before_replace=None):
    tree = ast.parse(remote)
    assign = next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='b' for t in n.targets))
    assign.value = ast.Call(func=ast.Attribute(value=ast.Name(id='pathlib',ctx=ast.Load()),attr='Path',ctx=ast.Load()),
                           args=[ast.Constant(str(root))],keywords=[])
    ast.fix_missing_locations(tree)
    events = []
    fd_paths = {}
    original_open, original_fsync, original_replace = os.open, os.fsync, os.replace
    def opened(path,*args,**kwargs):
        fd=original_open(path,*args,**kwargs)
        fd_paths[fd]=str(Path(path).relative_to(root))
        return fd
    def synced(fd):
        events.append({'operation':'fsync','path':fd_paths.get(fd,'unknown')})
        return original_fsync(fd)
    def replaced(src,dst,*args,**kwargs):
        events.append({'operation':'replace','source':str(Path(src).relative_to(root)),'target':str(Path(dst).relative_to(root))})
        if before_replace:
            before_replace(src,dst,events)
        return original_replace(src,dst,*args,**kwargs)
    output=io.StringIO()
    mask=os.umask(0o077)
    try:
        with patch.object(sys,'stdin',io.StringIO(json.dumps(rows or new_rows))), contextlib.redirect_stdout(output), \
             patch.object(os,'open',opened), patch.object(os,'fsync',synced), patch.object(os,'replace',replaced):
            exec(compile(tree,'exact_stage_D168_query_remote_local_target','exec'),{})
    finally:
        os.umask(mask)
        EVIDENCE[root.name]={'events':events}
    return json.loads(output.getvalue())


class StageChecks(unittest.TestCase):
    def test_01_exact_seven_file_CAS_and_preserved_preimages(self):
        root=fixture('cas-success')
        result=execute(root)
        self.assertEqual(result['state'],'CAS_APPLIED_NOT_DISPATCHED')
        for row in new_rows:
            self.assertEqual(sha((root/row['name']).read_bytes()),row['new_sha256'])
        for name in ('d_once.py','REVIEW.json'):
            self.assertEqual((root/'query-r1-preimage'/name).read_bytes(),old_bytes[name])
        with self.assertRaises(AssertionError):
            execute(root)

    def test_02_all_eight_prior_attempt_artifacts_refuse_before_backup(self):
        for mode in ('dryrun','ingest'):
            for suffix in ('intent.json','result.json','stdout','stderr'):
                root=fixture('prior-'+mode+'-'+suffix)
                (root/(mode+'.'+suffix)).write_bytes(b'preserve')
                with self.assertRaisesRegex(AssertionError,'prior_attempt_reconcile_only'):
                    execute(root)
                self.assertFalse((root/'query-r1-preimage').exists())
                self.assertEqual((root/'d_once.py').read_bytes(),old_bytes['d_once.py'])

    def test_03_wrong_preimage_and_busy_original_lock_refuse(self):
        root=fixture('wrong-preimage')
        (root/'d_once.py').write_bytes(b'synthetic-drift')
        with self.assertRaisesRegex(AssertionError,'preimage_drift_reconcile_only'):
            execute(root)
        self.assertFalse((root/'query-r1-preimage').exists())
        root=fixture('busy-original-lock')
        with (root/'invocation.lock').open('r+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                execute(root)
        self.assertFalse((root/'query-r1-preimage').exists())

    def test_04_partial_switch_refuses_original_receipt_hash_and_retry(self):
        root=fixture('partial-switch')
        def crash(src,dst,events):
            if Path(dst).name=='REVIEW.json':
                raise RuntimeError('synthetic-interruption-before-receipt-replace')
        with self.assertRaisesRegex(RuntimeError,'synthetic-interruption'):
            execute(root,before_replace=crash)
        original=json.loads((root/'REVIEW.json').read_bytes())
        self.assertNotEqual(original['files']['d_once.py'],sha((root/'d_once.py').read_bytes()))
        self.assertTrue((root/'query-r1-preimage/intent.json').is_file())
        self.assertFalse((root/'query-r1-preimage/result.json').exists())
        with self.assertRaisesRegex(AssertionError,'preimage_drift_reconcile_only'):
            execute(root)

    def test_05_preimage_and_intent_directory_durable_before_first_replace(self):
        root=fixture('durable-before-replace')
        execute(root)
        events=EVIDENCE[root.name]['events']
        first=next(i for i,e in enumerate(events) if e['operation']=='replace')
        synced=[e['path'] for e in events[:first] if e['operation']=='fsync']
        self.assertIn('query-r1-preimage',synced,'backup directory entries and intent are not fsynced before destructive replacement')
        self.assertIn('.',synced,'new backup directory entry is not fsynced before destructive replacement')


if __name__=='__main__':
    source=(B/'stage_D168_query.py').read_bytes()
    save('STAGER_EXAMINED.py',source)
    tree=ast.parse(source)
    remote=next(n.value.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='remote' for t in n.targets))
    names=('d_once.py','collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py','REVIEW.json')
    old_bytes={name:(OLD/name).read_bytes() for name in names}
    assert sha(old_bytes['REVIEW.json'])=='9a2092d92253f5f842d4481865383cb48b5e1cc8019006d8e3162a4daba6a21e'
    new_bytes=dict(old_bytes)
    new_bytes['d_once.py']=(C/'candidate/d_once.py').read_bytes()
    new_bytes['REVIEW.json']=b'{"verdict":"SYNTHETIC_NOT_A_QUALIFICATION_LOCAL_FIXTURE"}\n'
    new_rows=[{'name':name,'old_sha256':sha(old_bytes[name]),'new_sha256':sha(new_bytes[name]),'data':base64.b64encode(new_bytes[name]).decode()} for name in names]
    hashes={'stager_sha256':sha(source),'candidate_sha256':sha(new_bytes['d_once.py']),
            'old_files':{k:sha(v) for k,v in old_bytes.items()},'candidate_freeze_required_before_final_review':True}
    save('PRE_FREEZE_SOURCEHASH.json',hashes)
    with (OUT/'PRE_FREEZE_STAGE_OUTPUT.txt').open('x') as stream:
        with contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
            result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(StageChecks))
    save('PRE_FREEZE_STAGE_EVENTS.json',EVIDENCE)
    assert not AUDIT
    save('PRE_FREEZE_STAGE_RESULT.json',dict(tests_run=result.testsRun,failures=len(result.failures),errors=len(result.errors),
        passed=result.wasSuccessful(),audit=AUDIT,network_calls=0,dispatch_calls=0,candidate_files_changed=False,
        current_stager_unchanged=(B/'stage_D168_query.py').read_bytes()==source,**hashes))
    print(json.dumps({'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'passed':result.wasSuccessful(),'stager_sha256':sha(source)}))
