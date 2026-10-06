"""New r2 feedback counterexamples; no original15-suite rediscovery/run."""
import ast
import hashlib
import importlib.util
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R1 = Path(os.environ.get('QF_QUEUE_R1', '/workspace/github-delivery-queue-r1-20261006'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BASE = load('_feedback_r1_fixture', R1/'test_queue.py')
OLD = BASE.M
M = load('_feedback_r2_candidate', HERE/'candidate/hub_github_delivery.py')
BASE.M = M  # Fixture methods only; no r1 test methods are invoked.


class FakeGit(BASE.FakeGit):
    def contents(self, commit):
        return self.f.remote_files if commit == self.f.remote_head else self.f.commit_files.get(commit, {})

    def run(self, *args, data=None, check=True, **kwargs):
        op = args[0]
        if op in {'ls-tree','log','rev-list','show','commit-tree'} or args == ('rev-parse','refs/remotes/feedback'):
            self.f.operations.append(args)
        if args == ('rev-parse','refs/remotes/feedback'):
            return 0, ((self.f.remote_head if not self.f.snapshot_changed else 'a'*40)+'\n').encode()
        if op == 'ls-tree':
            name = args[-1];body = self.contents(args[2]).get(name)
            return 0, ((b'100644 blob '+hashlib.sha1(body).hexdigest().encode()+b'\t'+name.encode()+b'\x00')
                       if body is not None else b'')
        if op == 'show':
            commit,name = args[1].split(':',1);body = self.contents(commit).get(name)
            if body is None:
                if check: raise ValueError('GIT_OPERATION_FAILED')
                return 1,b''
            return 0,body
        if op == 'log':
            tip,name = args[-3],args[-1];found=[]
            for _ in range(100):
                if tip is None or len(found)==2: break
                parent = self.f.parents.get(tip)
                if self.contents(tip).get(name) != self.contents(parent).get(name): found.append(tip)
                tip=parent
            return 0, ('\n'.join(found)+'\n').encode()
        if op == 'rev-list':
            origin=args[-1];parent=self.f.parents.get(origin)
            return 0, (origin+(' '+parent if parent else '')+'\n').encode()
        if op == 'commit-tree':
            parent=args[args.index('-p')+1] if '-p' in args else None
            oid=hashlib.sha1(M.encode({'parent':parent,'files':{n:M.digest(v) for n,v in self.index.items()}})+data).hexdigest()
            self.f.commit_files[oid]=dict(self.index);self.f.parents[oid]=parent
            return 0,(oid+'\n').encode()
        if op == 'push' and self.f.fail_push_before_commit:
            self.f.operations.append(args);raise ValueError('CYCLE_TIMEOUT')
        return super().run(*args,data=data,check=check,**kwargs)


class Fixture(BASE.Fixture):
    def __init__(self, root):
        super().__init__(root)
        self.parents={};self.fail_push_before_commit=False;self.snapshot_changed=False

    def run(self, module=M):
        factory=lambda cache,**kw:FakeGit(self,cache,kw['deadline'])
        with patch.object(module,'Git',side_effect=factory), \
             patch.object(subprocess,'Popen',side_effect=AssertionError('NO_SUBPROCESS')), \
             patch.object(socket,'socket',side_effect=AssertionError('NO_NETWORK')):
            return module.run(dict(self.config))

    def seed(self, doc):
        git=FakeGit(self,self.state/'cache.git',time.monotonic()+45)
        with M.locked(self.state):
            receipt=M.stage(git,doc,self.state,self.root/'reports')
            M.publish(git,receipt,self.state)
        self.operations.clear();self.source_fetches.clear()
        return receipt

    def change_remote_receipt(self, identity, value):
        parent=self.remote_head;files=dict(self.remote_files)
        files['receipts/'+identity+'.json']=M.encode(value)
        tip=hashlib.sha1(M.encode({n:M.digest(v) for n,v in files.items()})+parent.encode()).hexdigest()
        self.commit_files[tip]=files;self.parents[tip]=parent
        self.remote_head=tip;self.remote_files=files


class Feedback(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-feedback-binding-offline-',dir='/tmp')
        self.addCleanup(self.tmp.cleanup);self.f=Fixture(Path(self.tmp.name))

    def marker(self, doc):
        return self.f.state/'published'/(M.digest(M.encode(doc))+'.json')

    def receipt_path(self, doc):
        return self.f.state/'receipts'/(M.digest(M.encode(doc))+'.json')

    def run_without_dispatch(self):
        with patch.object(M,'stage',wraps=M.stage) as staged,patch.object(M,'publish',wraps=M.publish) as published:
            result=self.f.run()
        staged.assert_not_called();published.assert_not_called()
        self.assertEqual(self.f.source_fetches,[])
        return result

    def test_r1_unpublished_valid_marker_counterexample_preserved(self):
        # A failed push plus invented syntactically valid marker was accepted.
        a=self.f.packet(1);self.f.set_queue([a]);self.f.fail_push_before_commit=True
        self.assertEqual(self.f.run(OLD)['status'],'FAILED_CLOSED')
        self.assertIsNone(self.f.remote_head)
        M.atomic(self.marker(a),M.encode({'feedback_commit':'a'*40}));self.f.next_poll()
        self.assertEqual(self.f.run(OLD)['status'],'COMPLETED')

    def test_r1_real_commit_and_past_timestamp_drift_preserved(self):
        a,b=self.f.packet(1),self.f.packet(2);self.f.seed(a);self.f.seed(b)
        M.atomic(self.marker(a),M.encode({'feedback_commit':self.f.remote_head}))
        self.f.set_queue([a]);self.assertEqual(self.f.run(OLD)['status'],'COMPLETED')
        receipt=M.parse(self.receipt_path(a).read_bytes());receipt['received_at_utc']='2000-01-01T00:00:00+00:00'
        M.atomic(self.receipt_path(a),M.encode(receipt));self.f.next_poll()
        self.assertEqual(self.f.run(OLD)['status'],'COMPLETED')

    def test_no_remote_receipt_valid_marker_cannot_complete(self):
        a=self.f.packet(1);self.f.set_queue([a]);self.f.fail_push_before_commit=True
        self.assertEqual(self.f.run()['status'],'FAILED_CLOSED')
        M.atomic(self.marker(a),M.encode({'feedback_commit':'a'*40}));before=self.marker(a).read_bytes()
        self.f.next_poll();result=self.run_without_dispatch()
        self.assertEqual(result['reason'],'FEEDBACK_RECEIPT_UNCONFIRMED')
        self.assertIsNone(self.f.remote_head);self.assertEqual(self.f.remote_files,{})
        self.assertEqual(self.marker(a).read_bytes(),before)

    def test_existing_real_descendant_marker_drift_is_detected(self):
        a,b=self.f.packet(1),self.f.packet(2);self.f.seed(a);original=M.parse(self.marker(a).read_bytes())['feedback_commit']
        self.f.seed(b);self.assertNotEqual(original,self.f.remote_head)
        M.atomic(self.marker(a),M.encode({'feedback_commit':self.f.remote_head}));self.f.set_queue([a])
        result=self.run_without_dispatch();self.assertEqual(result['reason'],'FEEDBACK_COMMIT_BINDING_CONFLICT')

    def test_legal_past_timestamp_drift_is_detected_and_preserved(self):
        a=self.f.packet(1);self.f.seed(a);self.f.set_queue([a])
        remote=self.f.remote_files['receipts/'+M.digest(M.encode(a))+'.json']
        receipt=M.parse(self.receipt_path(a).read_bytes());receipt['received_at_utc']='2000-01-01T00:00:00+00:00'
        M.atomic(self.receipt_path(a),M.encode(receipt));changed=self.receipt_path(a).read_bytes()
        result=self.run_without_dispatch();self.assertEqual(result['reason'],'FEEDBACK_RECEIPT_BYTES_CONFLICT')
        self.assertEqual(self.receipt_path(a).read_bytes(),changed)
        self.assertEqual(self.f.remote_files['receipts/'+M.digest(M.encode(a))+'.json'],remote)

    def test_legitimate_completed_queue_feedback_read_once_no_payload_redispatch(self):
        docs=[self.f.packet(i) for i in range(1,4)]
        for doc in docs:self.f.seed(doc)
        self.f.set_queue(docs);queue=self.f.queue_raw;pushes=self.f.pushes
        originals={str(p):p.read_bytes() for p in (self.f.state/'receipts').glob('*.json')}
        result=self.run_without_dispatch()
        self.assertEqual(result['status'],'COMPLETED');self.assertEqual(result['deliveries'],[])
        self.assertEqual(len(result['already_completed']),3);self.assertEqual(self.f.pushes,pushes)
        self.assertEqual(len([op for op in self.f.operations if op[0]=='ls-remote']),1)
        self.assertEqual({str(p):p.read_bytes() for p in (self.f.state/'receipts').glob('*.json')},originals)
        self.assertEqual(self.f.queue_raw,queue)

    def test_retained_completed_and_one_pending_identity_conflict(self):
        a,b,c=self.f.packet(1),self.f.packet(2),self.f.packet(3);self.f.seed(a)
        self.f.set_queue([a,b,c]);queue=self.f.queue_raw;result=self.f.run()
        self.assertEqual(result['status'],'COMPLETED');self.assertEqual(len(result['deliveries']),1)
        self.assertEqual(result['deliveries'][0]['delivery_identity'],M.digest(M.encode(b)))
        self.assertEqual(len(self.f.source_fetches),1);self.assertEqual(self.f.queue_raw,queue)
        self.f.next_poll();self.f.set_queue([c,dict(a,commit='d'*40)])
        result=self.run_without_dispatch();self.assertEqual(result['reason'],'TASK_IDENTITY_CONFLICT')

    def test_unknown_success_recovers_canonical_origin_after_later_delivery(self):
        a,b=self.f.packet(1),self.f.packet(2);self.f.set_queue([a]);self.f.unknown_after_push=True
        first=self.f.run();self.assertEqual(first['reason'],'CYCLE_TIMEOUT')
        original=self.receipt_path(a).read_bytes();origin=self.f.remote_head
        self.f.seed(b);self.assertNotEqual(origin,self.f.remote_head);pushes=self.f.pushes
        self.f.next_poll();second=self.f.run()
        self.assertEqual(second['status'],'COMPLETED');self.assertEqual(self.f.pushes,pushes)
        self.assertEqual(M.parse(self.marker(a).read_bytes())['feedback_commit'],origin)
        self.assertEqual(self.receipt_path(a).read_bytes(),original)
        self.f.next_poll();self.assertEqual(self.run_without_dispatch()['status'],'COMPLETED')

    def test_feedback_unavailable_or_snapshot_changed_never_completes(self):
        a=self.f.packet(1);self.f.seed(a);self.f.set_queue([a]);self.f.remote_unavailable=True
        self.assertEqual(self.run_without_dispatch()['reason'],'CYCLE_TIMEOUT')
        self.f.remote_unavailable=False;self.f.snapshot_changed=True;self.f.next_poll()
        self.assertEqual(self.run_without_dispatch()['reason'],'FEEDBACK_HEAD_CHANGED')

    def test_remote_legal_timestamp_rewrite_is_not_immutable(self):
        a=self.f.packet(1);receipt=self.f.seed(a);self.f.set_queue([a]);identity=M.digest(M.encode(a))
        changed=dict(receipt,received_at_utc='2000-01-01T00:00:00+00:00')
        self.f.change_remote_receipt(identity,changed)
        result=self.run_without_dispatch();self.assertEqual(result['reason'],'FEEDBACK_RECEIPT_NOT_IMMUTABLE')

    def test_lock_interval_deadline_and_other_functions_retained(self):
        with M.locked(self.f.state):
            with self.assertRaisesRegex(ValueError,'RECEIVER_BUSY'):self.f.run()
        self.f.config['minimum_poll_seconds']=299
        with self.assertRaisesRegex(ValueError,'INVALID_INTERVAL'):self.f.run()
        git=FakeGit(self.f,self.f.state/'cache.git',time.monotonic()-1)
        with self.assertRaisesRegex(ValueError,'CYCLE_TIMEOUT'):
            M.select_pending([self.f.packet(1)],[],[],self.f.state,git.deadline,git)
        funcs=lambda p:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_bytes()).body
                        if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
        old,new=funcs(R1/'candidate/hub_github_delivery.py'),funcs(HERE/'candidate/hub_github_delivery.py')
        self.assertEqual(set(new)-set(old),{'feedback_tip','feedback_blob','immutable_feedback_receipt'})
        self.assertEqual([n for n in old if old[n]!=new[n]],['completed_delivery','select_pending','publish','run'])


if __name__=='__main__':unittest.main()
