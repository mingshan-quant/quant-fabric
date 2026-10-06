"""Synthetic Git/state only; exercise the real run/stage/publish functions."""
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PARENT = Path(os.environ.get('QF_QUEUE_PARENT',
    '/workspace/engineering-review-receiver-r1/inspection/hub_github_delivery.py'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M = load('_queue_candidate', HERE/'candidate/hub_github_delivery.py')
OLD = load('_queue_parent', PARENT)


class FakeGit:
    """No commands execute. Immutable remote blobs and atomic push effects."""
    def __init__(self, fixture, cache, deadline):
        self.f, self.cache, self.deadline = fixture, Path(cache), deadline
        self.index = {}

    def ancestor(self, older, newer):
        return self.f.lineage_valid

    def blob(self, commit, name):
        self.f.operations.append(('blob', commit, name))
        if commit == self.f.control:
            assert name == self.f.config['request_path']
            return self.f.queue_raw
        return self.f.blobs[(commit, name)]

    def run(self, *args, data=None, check=True, extra_env=None, **kwargs):
        self.f.operations.append(args)
        op = args[0]
        if op == 'init':
            self.cache.mkdir(parents=True, exist_ok=True)
            return 0, b''
        if op == 'fetch':
            if args[-1].endswith(':refs/remotes/delivery'):
                self.f.source_fetches.append(args[-1])
            return 0, b''
        if op == 'rev-parse':
            if args[1] == 'refs/remotes/control': return 0, (self.f.control+'\n').encode()
            if args[1] == 'refs/remotes/delivery': return 0, (self.f.head+'\n').encode()
            return 0, (self.f.tree+'\n').encode()
        if op == 'ls-remote':
            if self.f.remote_unavailable: raise ValueError('CYCLE_TIMEOUT')
            return 0, ((self.f.remote_head+'\trefs/heads/'+M.FEEDBACK+'\n').encode()
                       if self.f.remote_head else b'')
        if op == 'show':
            name = args[1].split(':', 1)[1]
            return ((0, self.f.remote_files[name]) if name in self.f.remote_files else (1, b''))
        if op == 'read-tree':
            self.index = dict(self.f.remote_files)
            return 0, b''
        if op == 'hash-object':
            oid = hashlib.sha1(data).hexdigest()
            self.f.objects[oid] = data
            return 0, (oid+'\n').encode()
        if op == 'update-index':
            _, oid, name = args[-1].split(',', 2)
            self.index[name] = self.f.objects[oid]
            return 0, b''
        if op == 'write-tree':
            return 0, (self.f.tree+'\n').encode()
        if op == 'commit-tree':
            oid = hashlib.sha1(M.encode(sorted(self.index))+data).hexdigest()
            self.f.commit_files[oid] = dict(self.index)
            return 0, (oid+'\n').encode()
        if op == 'push':
            oid = args[-1].split(':', 1)[0]
            self.f.remote_head = oid
            self.f.remote_files = dict(self.f.commit_files[oid])
            self.f.pushes += 1
            if self.f.unknown_after_push:
                self.f.unknown_after_push = False
                raise ValueError('CYCLE_TIMEOUT')
            return 0, b''
        raise AssertionError('Unexpected synthetic Git operation: '+repr(args))


class Fixture:
    def __init__(self, root):
        self.root = root
        self.control, self.head, self.tree = 'a'*40, 'b'*40, 'c'*40
        self.remote_head, self.remote_files = None, {}
        self.objects, self.commit_files, self.blobs = {}, {}, {}
        self.operations, self.source_fetches = [], []
        self.pushes, self.unknown_after_push, self.remote_unavailable = 0, False, False
        self.lineage_valid = True
        key, hosts = root/'SYNTHETIC_KEY', root/'SYNTHETIC_HOSTS'
        key.write_text('SYNTHETIC_NOT_A_CREDENTIAL');key.chmod(0o600)
        hosts.write_text('SYNTHETIC_NOT_A_TRUST_ENTRY')
        self.config = {'schema':'quant-fabric/hub-github-receiver-config/1',
            'enabled':True, 'production_execution':False, 'state_dir':str(root/'state'),
            'reports_dir':str(root/'reports'), 'minimum_poll_seconds':300,
            'identity_file':str(key), 'known_hosts_file':str(hosts),
            'request_branch':'codex/hub-deliveries','request_path':'docs/hub-delivery-requests.json',
            'allowed_source_branches':['codex/source24-loader-offline-20261003']}
        self.state = root/'state'
        self.set_queue([])

    def packet(self, number):
        packet, commit = format(number, '040x'), format(number+100, '040x')
        name = 'evidence/synthetic-'+str(number)+'/inert.txt'
        # This is data even if the content resembles a command.
        body = b'SYNTHETIC_ONLY; never execute; raise RuntimeError("NOT_CODE")\n'
        manifest_path = 'evidence/synthetic-'+str(number)+'/delivery-manifest.json'
        manifest = {'schema':'quant-fabric/hub-engineering-manifest/1','repository':M.REPO,
            'repository_id':M.REPO_ID,'task_id':'SYNTHETIC-'+str(number),'scope':'engineering_custody_only',
            'production_execution':False,'commit':packet,'tree':self.tree,
            'files':[{'path':name,'size_bytes':len(body),'sha256':M.digest(body)}]}
        raw = M.encode(manifest)
        self.blobs[(commit,manifest_path)] = raw
        self.blobs[(commit,name)] = self.blobs[(packet,name)] = body
        return {'schema':'quant-fabric/github-delivery-request/1','repository':M.REPO,
            'repository_id':M.REPO_ID,'task_id':manifest['task_id'],
            'branch':'codex/source24-loader-offline-20261003','commit':commit,
            'manifest_path':manifest_path,'manifest_sha256':M.digest(raw),
            'scope':'engineering_custody_only','production_execution':False}

    def set_queue(self, entries):
        self.queue_raw = M.encode({'schema':'quant-fabric/github-delivery-queue/1','requests':entries})

    def run(self, module=M):
        factory = lambda cache, **kw: FakeGit(self, cache, kw['deadline'])
        with patch.object(module,'Git',side_effect=factory), \
             patch.object(subprocess,'Popen',side_effect=AssertionError('NO_SUBPROCESS')), \
             patch.object(socket,'socket',side_effect=AssertionError('NO_NETWORK')):
            return module.run(copy.deepcopy(self.config))

    def next_poll(self):
        p = self.state/'latest.json'
        if p.exists():
            value = M.parse(p.read_bytes());value['attempt_epoch'] = 0
            M.atomic(p,M.encode(value))
        self.operations.clear();self.source_fetches.clear()

    def seed(self, doc):
        git = FakeGit(self,self.state/'cache.git',time.monotonic()+45)
        with M.locked(self.state):
            receipt = M.stage(git,doc,self.state,self.root/'reports')
            M.publish(git,receipt,self.state)
        self.operations.clear();self.source_fetches.clear()
        return receipt


class Queue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='qf-queue-offline-',dir='/tmp')
        self.addCleanup(self.tmp.cleanup)
        self.f = Fixture(Path(self.tmp.name))

    def test_parent_counterexample_then_retained_old_and_one_new(self):
        old,new = self.f.packet(1),self.f.packet(2)
        self.f.seed(old);self.f.set_queue([old,new]);queue_before=self.f.queue_raw
        before_receipt=(self.f.state/'receipts'/(M.digest(M.encode(old))+'.json')).read_bytes()
        result=self.f.run(OLD)
        self.assertEqual(result['reason'],'ONE_DELIVERY_PER_BOUNDED_CYCLE')
        self.f.next_poll()
        with patch.object(M,'stage',wraps=M.stage) as staged:
            result=self.f.run()
        self.assertEqual(result['status'],'COMPLETED')
        self.assertEqual(len(result['deliveries']),1);self.assertEqual(len(result['already_completed']),1)
        self.assertEqual([x.args[1]['task_id'] for x in staged.call_args_list],[new['task_id']]*2)
        self.assertEqual(len(self.f.source_fetches),1)
        self.assertEqual(self.f.queue_raw,queue_before)
        self.assertEqual((self.f.state/'receipts'/(M.digest(M.encode(old))+'.json')).read_bytes(),before_receipt)

    def test_multiple_pending_one_per_cycle_then_all_done_noop(self):
        docs=[self.f.packet(i) for i in range(1,4)]
        self.f.set_queue(docs);unchanged=self.f.queue_raw
        for doc in docs:
            self.f.next_poll();result=self.f.run()
            self.assertEqual([x['delivery_identity'] for x in result['deliveries']],[M.digest(M.encode(doc))])
            self.assertEqual(len(self.f.source_fetches),1)
        self.f.next_poll();head=self.f.remote_head;pushes=self.f.pushes
        with patch.object(M,'stage',wraps=M.stage) as stage,patch.object(M,'publish',wraps=M.publish) as publish:
            result=self.f.run()
        self.assertEqual(result['deliveries'],[]);self.assertEqual(len(result['already_completed']),3)
        stage.assert_not_called();publish.assert_not_called()
        self.assertEqual(self.f.source_fetches,[]);self.assertEqual(self.f.remote_head,head)
        self.assertEqual(self.f.pushes,pushes);self.assertEqual(self.f.queue_raw,unchanged)

    def test_same_task_different_identity_rejected_before_any_dispatch(self):
        a,b=self.f.packet(1),self.f.packet(2);b['task_id']=a['task_id']
        self.f.set_queue([a,b])
        with patch.object(M,'stage') as stage:
            result=self.f.run()
        self.assertEqual(result['reason'],'TASK_IDENTITY_CONFLICT');stage.assert_not_called()
        self.assertEqual(self.f.source_fetches,[])

    def test_persisted_binding_conflict_rejected_before_fresh_dispatch(self):
        a,b=self.f.packet(1),self.f.packet(2);self.f.seed(a)
        changed=dict(a,commit='d'*40);self.f.set_queue([b,changed])
        with patch.object(M,'stage') as stage: result=self.f.run()
        self.assertEqual(result['reason'],'TASK_IDENTITY_CONFLICT');stage.assert_not_called()

    def test_duplicate_identical_request_is_one_identity(self):
        a=self.f.packet(1);self.f.set_queue([a,a]);result=self.f.run()
        self.assertEqual(len(result['deliveries']),1)
        self.f.next_poll();result=self.f.run()
        self.assertEqual(len(result['already_completed']),1);self.assertEqual(result['deliveries'],[])

    def test_unknown_push_success_recovers_without_second_push(self):
        a=self.f.packet(1);self.f.set_queue([a]);self.f.unknown_after_push=True
        result=self.f.run();identity=M.digest(M.encode(a))
        self.assertEqual(result['status'],'FAILED_CLOSED');self.assertEqual(result['reason'],'CYCLE_TIMEOUT')
        self.assertFalse((self.f.state/'published'/(identity+'.json')).exists())
        original=(self.f.state/'receipts'/(identity+'.json')).read_bytes()
        self.f.next_poll();result=self.f.run()
        self.assertEqual(result['status'],'COMPLETED');self.assertEqual(self.f.pushes,1)
        self.assertEqual((self.f.state/'receipts'/(identity+'.json')).read_bytes(),original)

    def test_unknown_stays_pending_while_feedback_unavailable(self):
        a=self.f.packet(1);self.f.set_queue([a]);self.f.remote_unavailable=True
        result=self.f.run();identity=M.digest(M.encode(a))
        self.assertEqual(result['status'],'FAILED_CLOSED')
        self.assertFalse((self.f.state/'published'/(identity+'.json')).exists())
        self.assertEqual(self.f.pushes,0)
        self.f.next_poll();result=self.f.run();self.assertEqual(result['status'],'FAILED_CLOSED')
        self.assertFalse((self.f.state/'published'/(identity+'.json')).exists())

    def test_lost_local_receipt_recovers_remote_original_time(self):
        a=self.f.packet(1);self.f.seed(a);self.f.set_queue([a]);identity=M.digest(M.encode(a))
        original=self.f.remote_files['receipts/'+identity+'.json'];pushes=self.f.pushes
        (self.f.state/'receipts'/(identity+'.json')).unlink()
        result=self.f.run()
        self.assertEqual(result['status'],'COMPLETED');self.assertEqual(self.f.pushes,pushes)
        self.assertEqual((self.f.state/'receipts'/(identity+'.json')).read_bytes(),original)

    def test_conflicting_remote_receipt_does_not_overwrite(self):
        a=self.f.packet(1);self.f.seed(a);self.f.set_queue([a]);identity=M.digest(M.encode(a))
        name='receipts/'+identity+'.json';remote=M.parse(self.f.remote_files[name])
        remote['commit']='e'*40;self.f.remote_files[name]=M.encode(remote)
        (self.f.state/'published'/(identity+'.json')).unlink()
        preserved=self.f.remote_files[name];result=self.f.run()
        self.assertEqual(result['reason'],'FEEDBACK_IDENTITY_CONFLICT')
        self.assertEqual(self.f.remote_files[name],preserved)
        self.assertFalse((self.f.state/'published'/(identity+'.json')).exists())

    def test_completed_payload_drift_blocks_skip_and_fresh_dispatch(self):
        a,b=self.f.packet(1),self.f.packet(2);self.f.seed(a);self.f.set_queue([a,b])
        identity=M.digest(M.encode(a));path=self.f.state/'staged'/identity/'payload/evidence/synthetic-1/inert.txt'
        path.write_bytes(b'DRIFT')
        with patch.object(M,'stage') as stage: result=self.f.run()
        self.assertEqual(result['reason'],'FILE_HASH_MISMATCH');stage.assert_not_called()

    def test_completed_receipt_drift_blocks_skip(self):
        a=self.f.packet(1);self.f.seed(a);self.f.set_queue([a]);identity=M.digest(M.encode(a))
        path=self.f.state/'receipts'/(identity+'.json');value=M.parse(path.read_bytes())
        value['verified_files']=True;M.atomic(path,M.encode(value))
        result=self.f.run();self.assertEqual(result['reason'],'RECEIPT_CONFLICT')

    def test_completed_marker_shape_and_symlink_fail_closed(self):
        a=self.f.packet(1);self.f.seed(a);self.f.set_queue([a]);identity=M.digest(M.encode(a))
        path=self.f.state/'published'/(identity+'.json');original=path.read_bytes()
        M.atomic(path,M.encode({'feedback_commit':'f'*40,'extra':True}))
        result=self.f.run();self.assertEqual(result['reason'],'PUBLISHED_MARKER_CONFLICT')
        self.f.next_poll();path.unlink();target=self.f.root/'marker';target.write_bytes(original);path.symlink_to(target)
        result=self.f.run();self.assertEqual(result['reason'],'SYMLINK_PATH')

    def test_queue_limit_invalid_later_entry_and_lineage_fail_closed(self):
        self.f.set_queue([self.f.packet(i) for i in range(1,10)])
        result=self.f.run();self.assertEqual(result['reason'],'INVALID_QUEUE')
        self.f.next_poll();self.f.set_queue([self.f.packet(10),{'schema':'WRONG'}])
        result=self.f.run();self.assertEqual(result['reason'],'REQUEST_SCHEMA');self.assertEqual(self.f.source_fetches,[])
        self.f.next_poll();self.f.set_queue([self.f.packet(10)]);self.f.lineage_valid=False
        result=self.f.run();self.assertEqual(result['reason'],'COMMIT_OUTSIDE_VERIFIED_LINEAGE')

    def test_existing_exclusive_lock_interval_and_deadline(self):
        with M.locked(self.f.state):
            with self.assertRaisesRegex(ValueError,'RECEIVER_BUSY'): self.f.run()
        self.f.config['minimum_poll_seconds']=299
        with self.assertRaisesRegex(ValueError,'INVALID_INTERVAL'): self.f.run()
        self.f.config['minimum_poll_seconds']=300;self.f.set_queue([])
        result=self.f.run();self.assertEqual(result['status'],'COMPLETED')
        result=self.f.run();self.assertEqual(result['status'],'POLL_INTERVAL_NOT_DUE')
        with self.assertRaisesRegex(ValueError,'CYCLE_TIMEOUT'):
            M.select_pending([self.f.packet(1)],[],[],self.f.state,time.monotonic()-1)

    def test_all_other_functions_unchanged_including_publish_and_bounded_process(self):
        functions=lambda p:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_bytes()).body
                            if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
        old,new=functions(PARENT),functions(HERE/'candidate/hub_github_delivery.py')
        self.assertEqual(set(new)-set(old),{'verify_receipt','completed_delivery','select_pending'})
        self.assertEqual([n for n in old if old[n]!=new[n]],['stage','run'])
        self.assertEqual(M.MAX_FILES,32);self.assertEqual(M.MAX_PATH,250)


if __name__ == '__main__': unittest.main()
