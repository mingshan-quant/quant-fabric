"""Public CI uses synthetic ledger contract fixtures, never sealed originals.

The separate private 25-case original231 execution and receipts remain outside
Git. These tests exercise the same contract with test-only hash substitutions;
they do not certify original bytes or actual Hub/PRECLAIM facts.
"""
import copy
import fcntl
import hashlib
import importlib.util
import io
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import stat
import tempfile
import time
import types
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('r51_main_cas', str(BASE / 'tools/r51_main_cas.py'))
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
TASK = 'r51-main-claim-one'
NOW = 1800000000
NONCE = 'a' * 64


def compete(state, custody, request, start, queue, uid):
    start.wait(3)
    try:
        output, event = C.respond('engineering ledger-claim ' + TASK, request,
            state=state, custody=custody, owner_uid=uid, now=NOW)
        result = json.loads(output.decode())
        queue.put(('ok', result['idempotent']))
    except C.Denied as error:
        queue.put(('denied', str(error)))


class CAS(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=str(Path.home()))
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / 'state'
        self.state.mkdir(mode=0o700)
        self.custody = self.root / 'custody'
        self.uid = os.getuid()
        index = C.canonical({'fixture': 'public-synthetic-contract-only'})
        checkpoint = C.canonical({'fixture': 'public-synthetic-contract-only',
                                 'Main_engineering': 'QUIESCENT_RE_FROZEN_AFTER_A0'})
        self.original = C.canonical({'schema': 'original_Mission_operating_ledger_v1',
            'revision': 231, 'updated_utc': C.stamp(NOW - 1),
            'last_delta': {'sha256': C.sha(checkpoint)},
            'R46': {'closeout': {'machine_CAS_lease': 'NOT_IMPLEMENTED_NOT_CLAIMED'}},
            'fixture_marker': 'PUBLIC_SYNTHETIC_NOT_AN_ORIGINAL_OR_RUNTIME_LEDGER',
            'opaque_preserved_fields': {'nested': [1, {'sentinel': True}], 'unicode': '合同夹具'}})
        self.pins = patch.multiple(C, INDEX_SHA=C.sha(index), ORIGINAL_SHA=C.sha(self.original),
                                  CHECKPOINT_SHA=C.sha(checkpoint))
        self.pins.start()
        self.addCleanup(self.pins.stop)
        for relative, raw in ((C.INDEX, index), (C.ORIGINAL, self.original),
                              (C.CHECKPOINT, checkpoint)):
            self.put(self.custody / relative, raw)
        self.restore()

    def put(self, path, raw, mode=0o600):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        path.chmod(mode)

    def restore(self, **changes):
        return C.restore_original(state=self.state, custody=self.custody, owner_uid=self.uid, **changes)

    def call(self, verb, task=TASK, raw=b'', **changes):
        command = 'engineering ledger-' + verb + ('' if verb == 'read' else ' ' + task)
        return C.respond(command, raw, state=self.state, custody=self.custody,
                         owner_uid=self.uid, now=NOW, **changes)

    def ledger(self):
        return (self.state / C.LEDGER).read_bytes()

    def review(self, task=TASK, nonce=NONCE, **changes):
        request = {'schema': C.REQUEST_SCHEMA, 'expected_revision': 231,
                   'expected_sha256': C.ORIGINAL_SHA, 'preflight_sha256': '0' * 64, 'nonce': nonce}
        sources = {}
        for key, (name, schema, checks) in C.OBSERVATIONS.items():
            proof = {'schema': schema, 'task_id': task, 'nonce': nonce,
                     'expected_revision': 231, 'expected_sha256': C.ORIGINAL_SHA,
                     'observed_at': C.stamp(NOW), 'checks': dict(checks),
                     'source_refs': [{'source_id': 'synthetic-fixture-never-production',
                         'sha256': 'b' * 64, 'json_pointer': '/synthetic_source'}]}
            self.put(self.state / name, C.canonical(proof))
            sources[key] = {'file': name, 'sha256': C.sha(C.canonical(proof)), 'json_pointer': '/checks'}
        review = {'schema': C.REVIEW_SCHEMA, 'task_id': task, 'nonce': nonce,
                  'expected_revision': 231, 'expected_sha256': C.ORIGINAL_SHA,
                  'issued_at': C.stamp(NOW), 'expires_at': C.stamp(NOW + 300),
                  'writer': dict(C.WRITER), 'decision': 'ALLOW_CLAIM',
                  'historical_freeze': {'object_id': 'checkpoint231', 'sha256': C.CHECKPOINT_SHA,
                                        'json_pointer': '/Main_engineering'}, 'sources': sources}
        review.update(changes)
        self.put(self.state / C.PREFLIGHT, C.canonical(review))
        request['preflight_sha256'] = C.sha(C.canonical(review))
        return request

    def update_review_hash(self, req):
        req['preflight_sha256'] = C.sha((self.state / C.PREFLIGHT).read_bytes())

    def rewrite_proof(self, req, key, mutate):
        name = C.OBSERVATIONS[key][0]
        proof = C.decode((self.state / name).read_bytes())
        mutate(proof)
        self.put(self.state / name, C.canonical(proof))
        review = C.decode((self.state / C.PREFLIGHT).read_bytes())
        review['sources'][key]['sha256'] = C.sha(C.canonical(proof))
        self.put(self.state / C.PREFLIGHT, C.canonical(review))
        self.update_review_hash(req)

    def denied_unchanged(self, request, reason):
        before = self.ledger()
        with self.assertRaisesRegex(C.Denied, reason):
            self.call('claim', raw=C.canonical(request))
        self.assertEqual(self.ledger(), before)

    def test_create_only_restore_exact_original_and_never_overwrites_claim(self):
        self.assertEqual(self.ledger(), self.original)
        self.assertEqual(self.restore()['state'], 'ALREADY_RESTORED_EXACT_231')
        req = self.review()
        self.call('claim', raw=C.canonical(req))
        changed = self.ledger()
        with self.assertRaisesRegex(C.Denied, 'restore_destination_differs'):
            self.restore()
        self.assertEqual(self.ledger(), changed)

    def test_source_corruption_cannot_seed_or_replace_anything(self):
        (self.state / C.LEDGER).unlink()
        source = self.custody / C.ORIGINAL
        source.write_bytes(source.read_bytes() + b' ')
        with self.assertRaisesRegex(C.Denied, 'custody_hash'):
            self.restore()
        self.assertFalse((self.state / C.LEDGER).exists())

    def test_read_and_unknown_status_do_not_claim(self):
        self.assertEqual(self.call('read')[0], self.original)
        status = json.loads(self.call('status')[0].decode())
        self.assertEqual(status['state'], 'NOT_COMMITTED')
        self.assertIsNone(status['receipt'])
        self.assertEqual(self.ledger(), self.original)

    def test_success_preserves_every_other_original_field_and_historical_not_implemented(self):
        req = self.review()
        result = json.loads(self.call('claim', raw=C.canonical(req))[0].decode())
        before, after = C.decode(self.original), C.decode(self.ledger())
        self.assertEqual(after['revision'], 232)
        self.assertEqual(after['R46']['closeout']['machine_CAS_lease'], 'NOT_IMPLEMENTED_NOT_CLAIMED')
        allowed = {'revision', 'updated_utc', 'engineering_handoff', 'current_engineering_writer'}
        self.assertEqual({k:v for k,v in before.items() if k not in allowed},
                         {k:v for k,v in after.items() if k not in allowed})
        self.assertFalse(result['idempotent'])
        self.assertEqual(after['current_engineering_writer']['claim_receipt_id'], result['receipt']['receipt_id'])
        self.assertNotIn('expires_at', after['current_engineering_writer'])

    def test_same_task_is_idempotent_even_after_preclaim_expiry_status_first(self):
        req = self.review()
        first = json.loads(self.call('claim', raw=C.canonical(req))[0].decode())
        after = self.ledger()
        second = json.loads(C.respond('engineering ledger-claim ' + TASK, C.canonical(req),
            state=self.state, custody=self.custody, owner_uid=self.uid, now=NOW + 99999)[0].decode())
        self.assertTrue(second['idempotent'])
        self.assertEqual(first['receipt'], second['receipt'])
        self.assertEqual(self.ledger(), after)
        self.assertEqual(json.loads(self.call('status')[0].decode())['receipt'], first['receipt'])

    def test_unknown_reconciliation_missing_review_never_trusts_claimant_zero(self):
        req = {'schema': C.REQUEST_SCHEMA, 'expected_revision': 231, 'expected_sha256': C.ORIGINAL_SHA,
               'preflight_sha256': '0' * 64, 'nonce': NONCE}
        self.denied_unchanged(req, 'required_file_missing')
        req['inflight'] = 0
        self.denied_unchanged(req, 'request_schema')

    def test_UNKNOWN_in_every_actual_observation_refuses(self):
        for key in C.OBSERVATIONS:
            req = self.review()
            self.rewrite_proof(req, key, lambda v: v['checks'].update({next(iter(v['checks'])):'UNKNOWN'}))
            self.denied_unchanged(req, 'current_observation_unknown')

    def test_root_review_schema_nonce_identity_and_time_are_bound(self):
        for changes, reason in (({'nonce':'c'*64}, 'preflight_identity'),
            ({'task_id':'other-task-123'}, 'preflight_identity'),
            ({'decision':'UNKNOWN'}, 'preflight_unknown'),
            ({'writer':{'principal':'other','node':'mac-mini'}}, 'preflight_identity'),
            ({'issued_at':C.stamp(NOW+1)}, 'preflight_expired'),
            ({'expires_at':C.stamp(NOW-1)}, 'preflight_expired'),
            ({'expires_at':C.stamp(NOW+601)}, 'preflight_expired')):
            req = self.review()
            value = C.decode((self.state / C.PREFLIGHT).read_bytes());value.update(changes)
            self.put(self.state / C.PREFLIGHT, C.canonical(value));self.update_review_hash(req)
            self.denied_unchanged(req, reason)

    def test_hash_nonce_schema_and_source_pointer_tamper_refuse(self):
        req = self.review();req['preflight_sha256'] = 'f'*64
        self.denied_unchanged(req, 'preflight_hash')
        req = self.review();name = C.OBSERVATIONS['last_call'][0]
        self.put(self.state / name, (self.state / name).read_bytes()+b' ')
        self.denied_unchanged(req, 'preflight_source_hash')
        for field, value, reason in (('nonce','f'*64,'observation_identity'),
                                    ('schema','wrong','observation_schema'),
                                    ('source_refs',[],'observation_refs')):
            req = self.review();self.rewrite_proof(req,'last_call',lambda v:v.update({field:value}))
            self.denied_unchanged(req, reason)
        req = self.review();v = C.decode((self.state / C.PREFLIGHT).read_bytes())
        v['sources']['inflight']['file'] = '../elsewhere';self.put(self.state / C.PREFLIGHT,C.canonical(v));self.update_review_hash(req)
        self.denied_unchanged(req, 'preflight_source_pointer')

    def test_expected_full_hash_and_integer_revision_fail_closed(self):
        req = self.review();req['expected_sha256'] = 'd'*64
        self.denied_unchanged(req, 'ledger_preimage')
        req = self.review();req['expected_revision'] = 230
        self.denied_unchanged(req, 'ledger_preimage')
        req = self.review();req['expected_revision'] = True
        self.denied_unchanged(req, 'revision_shape')

    def test_different_request_same_task_and_other_task_do_not_steal(self):
        req = self.review();self.call('claim',raw=C.canonical(req));after = self.ledger()
        req['nonce'] = 'f'*64
        self.denied_unchanged(req,'task_reused')
        with self.assertRaisesRegex(C.Denied,'engineering_already_claimed'):
            self.call('claim',task='different-task-123',raw=C.canonical(req))
        self.assertEqual(after,self.ledger())

    def test_corrupt_writer_or_receipt_cannot_be_reported_as_a_valid_claim(self):
        req=self.review();self.call('claim',raw=C.canonical(req));committed=self.ledger()
        value=C.decode(committed);value['current_engineering_writer']['principal']='other'
        self.put(self.state/C.LEDGER,C.canonical(value))
        with self.assertRaisesRegex(C.Denied,'writer_receipt_mismatch'):self.call('status')
        value=C.decode(committed);value['engineering_handoff']['claims'][TASK]['nonce']='b'*64
        self.put(self.state/C.LEDGER,C.canonical(value))
        with self.assertRaisesRegex(C.Denied,'receipt_identity_mismatch'):self.call('status')
        value=C.decode(committed);value.pop('engineering_handoff')
        self.put(self.state/C.LEDGER,C.canonical(value))
        with self.assertRaisesRegex(C.Denied,'writer_without_receipt'):self.call('status')

    def test_nonblocking_lock_refuses_read_status_and_claim_without_mutation(self):
        req = self.review();fd = os.open(str(self.state/C.LOCK),os.O_RDWR)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);start=time.monotonic()
            for verb in ('read','status','claim'):
                with self.assertRaisesRegex(C.Denied,'transaction_busy'):
                    self.call(verb,raw=C.canonical(req)if verb=='claim'else b'')
            self.assertLess(time.monotonic()-start,0.3)
            self.assertEqual(self.ledger(),self.original)
        finally:os.close(fd)

    def test_real_competition_has_one_revision_and_at_most_one_new_commit(self):
        req = C.canonical(self.review());context=multiprocessing.get_context('fork')
        start=context.Barrier(3);queue=context.Queue();workers=[context.Process(target=compete,args=(str(self.state),str(self.custody),req,start,queue,self.uid))for _ in range(2)]
        for worker in workers:worker.start()
        start.wait(3)
        for worker in workers:
            worker.join(3)
            if worker.is_alive():worker.terminate();self.fail('unbounded CAS contender')
        results=[queue.get(timeout=1)for _ in workers]
        self.assertEqual(sum(row==('ok',False)for row in results),1)
        self.assertTrue(all(row[0]=='ok'or row==('denied','transaction_busy')for row in results),results)
        self.assertEqual(C.decode(self.ledger())['revision'],232)

    def test_precommit_failure_keeps_original_and_postcommit_failure_requires_status(self):
        req=C.canonical(self.review())
        def before(point):
            if point=='after_file_fsync':raise OSError('SYNTHETIC before commit')
        with self.assertRaises(OSError):self.call('claim',raw=req,fault=before)
        self.assertEqual(self.ledger(),self.original)
        self.assertFalse((self.state/C.PENDING).exists())
        def after(point):
            if point=='after_replace':raise OSError('SYNTHETIC unknown acknowledgement')
        with self.assertRaisesRegex(C.Denied,'write_result_unknown_check_status'):
            self.call('claim',raw=req,fault=after)
        self.assertEqual(json.loads(self.call('status')[0].decode())['state'],'COMMITTED')
        self.assertTrue(json.loads(self.call('claim',raw=req)[0].decode())['idempotent'])

    def test_actual_file_fsync_replace_directory_fsync_order_and_directory_failure(self):
        req=C.canonical(self.review());events=[];sync=os.fsync;replace=os.replace
        def record_sync(fd):
            events.append('directory_sync'if stat.S_ISDIR(os.fstat(fd).st_mode)else'file_sync')
            return sync(fd)
        def record_replace(*args,**kwargs):
            events.append('replace');return replace(*args,**kwargs)
        with patch.object(C.os,'fsync',side_effect=record_sync),patch.object(C.os,'replace',side_effect=record_replace):
            self.call('claim',raw=req)
        self.assertEqual(events,['file_sync','replace','directory_sync'])
        self.put(self.state/C.LEDGER,self.original)
        def fail_directory(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):raise OSError('SYNTHETIC directory fsync failure')
            return sync(fd)
        with patch.object(C.os,'fsync',side_effect=fail_directory),self.assertRaisesRegex(C.Denied,'write_result_unknown'):
            self.call('claim',raw=req)
        self.assertEqual(json.loads(self.call('status')[0].decode())['state'],'COMMITTED')

    def test_existing_pending_is_not_deleted_or_silently_replayed(self):
        req=self.review();self.put(self.state/C.PENDING,b'SYNTHETIC unknown crash residue')
        self.denied_unchanged(req,'pending_write_requires_status')
        self.assertEqual((self.state/C.PENDING).read_bytes(),b'SYNTHETIC unknown crash residue')
        self.assertTrue(json.loads(self.call('status')[0].decode())['pending_write_present'])
        self.put(self.state/C.PENDING,b'')
        self.assertTrue(json.loads(self.call('status')[0].decode())['pending_write_present'])
        self.denied_unchanged(req,'pending_write_requires_status')

    def test_root_controlled_modes_symlinks_hardlinks_and_fifo_refuse(self):
        req=self.review();proof=self.state/C.PREFLIGHT;raw=proof.read_bytes()
        proof.chmod(0o620);self.denied_unchanged(req,'writable_by_others');proof.chmod(0o600)
        proof.unlink();proof.symlink_to(self.custody/C.ORIGINAL)
        with self.assertRaises(OSError):self.call('claim',raw=C.canonical(req))
        proof.unlink();self.put(proof,raw);other=self.state/'alias';os.link(str(proof),str(other))
        self.denied_unchanged(req,'hardlink');other.unlink();proof.unlink();os.mkfifo(str(proof),0o600)
        start=time.monotonic();self.denied_unchanged(req,'unexpected_file_type');self.assertLess(time.monotonic()-start,0.3)
        proof.unlink();self.put(proof,raw);self.state.chmod(0o750)
        self.denied_unchanged(req,'private_mode');self.state.chmod(0o700)
        with self.assertRaisesRegex(C.Denied,'unsafe_parent|unexpected_owner'):
            C.respond('engineering ledger-read',state=self.state,custody=self.custody,owner_uid=self.uid+1)

    def test_state_and_parent_symlink_and_group_write_refuse(self):
        alias=self.root/'alias';alias.symlink_to(self.state,target_is_directory=True)
        with self.assertRaises(OSError):C.respond('engineering ledger-read',state=alias,owner_uid=self.uid)
        self.root.chmod(0o770)
        with self.assertRaisesRegex(C.Denied,'unsafe_parent'):self.call('read')
        self.root.chmod(0o700)

    def test_exact_command_schema_bounds_and_duplicate_fields(self):
        for command in ('engineering ledger-read extra','engineering  ledger-read','engineering ledger-read\n',
            'engineering ledger-status ../bad','engineering ledger-status x','engineering ledger-claim '+ 'a'*65,
            'read ledger231;id','engineering ledger-claim TASKNAME'):
            with self.assertRaises(C.Denied):C.parse_command(command)
        for raw in (b'{}',b'{' + b' '*2048+b'}',b'{"schema":1,"schema":2}',b'{"schema":NaN}'):
            with self.assertRaises(C.Denied):self.call('claim',raw=raw)
        for verb in ('read','status'):
            with self.assertRaisesRegex(C.Denied,'stdin_must_be_empty'):self.call(verb,raw=b' ')

    def test_ledger_size_and_hardlink_refuse_before_output(self):
        ledger=self.state/C.LEDGER;alias=self.state/'ledger-alias';os.link(str(ledger),str(alias))
        with self.assertRaisesRegex(C.Denied,'hardlink'):self.call('read')
        alias.unlink();self.put(ledger,b' '* (C.MAX_LEDGER+1))
        with self.assertRaisesRegex(C.Denied,'file_size_bound'):self.call('read')

    def test_input_total_deadline_and_cap_and_empty_eof(self):
        reader,writer=os.pipe()
        try:
            start=time.monotonic()
            with self.assertRaisesRegex(C.Denied,'stdin_deadline'):C.read_input(reader,seconds=0.03)
            self.assertLess(time.monotonic()-start,0.3)
            os.write(writer,b'x'*(C.MAX_STDIN+1))
            with self.assertRaisesRegex(C.Denied,'stdin_bound'):C.read_input(reader,seconds=0.3)
        finally:os.close(reader);os.close(writer)
        reader,writer=os.pipe();os.close(writer)
        try:self.assertEqual(C.read_input(reader,seconds=0.3),b'')
        finally:os.close(reader)

    def test_audit_is_private_bounded_nofollow_and_nonblocking(self):
        directory=self.root/'audit';directory.mkdir(mode=0o700);path=directory/'main-cas.jsonl'
        C.audit({'synthetic':'only'},path=path,owner_uid=self.uid)
        fd=os.open(str(path),os.O_WRONLY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);start=time.monotonic()
            with self.assertRaisesRegex(C.Denied,'audit_busy'):C.audit({},path=path,owner_uid=self.uid)
            self.assertLess(time.monotonic()-start,0.3)
        finally:os.close(fd)
        self.put(path,b'x'*C.MAX_AUDIT)
        with self.assertRaisesRegex(C.Denied,'audit_capacity'):C.audit({},path=path,owner_uid=self.uid)
        path.unlink();path.symlink_to(self.state/C.LEDGER)
        with self.assertRaises(OSError):C.audit({},path=path,owner_uid=self.uid)

    def test_output_stalled_client_has_total_deadline(self):
        reader,writer=os.pipe()
        try:
            start=time.monotonic()
            with self.assertRaisesRegex(C.Denied,'output_deadline'):
                C.write_output(b'x'*C.MAX_LEDGER,fd=writer,seconds=0.03)
            self.assertLess(time.monotonic()-start,0.3)
        finally:os.close(reader);os.close(writer)

    def test_CLI_caller_guard_and_audit_failure_never_output_a_success(self):
        output=io.BytesIO();error=io.StringIO();req=C.canonical(self.review());actual=C.respond
        def fixture_respond(command,raw):return actual(command,raw,state=self.state,custody=self.custody,owner_uid=self.uid,now=NOW)
        def emit(raw,fd=1):
            if fd==1:output.write(raw)
            else:error.write(raw.decode())
        with patch.object(C.os,'geteuid',return_value=0),patch.object(C,'validate_installed_source'),\
             patch.dict(os.environ,{'SUDO_USER':'qfmain','SSH_ORIGINAL_COMMAND':'engineering ledger-claim '+TASK}),\
             patch.object(C,'read_input',return_value=req),patch.object(C,'respond',side_effect=fixture_respond),\
             patch.object(C,'audit',side_effect=C.Denied('audit_busy')),\
             patch.object(C,'write_output',side_effect=emit),\
             patch.object(C.sys,'stdout',types.SimpleNamespace(buffer=output)),patch.object(C.sys,'stderr',error):
            self.assertEqual(C.main(['--serve']),2)
            self.assertEqual(output.getvalue(),b'')
        self.assertEqual(json.loads(self.call('status')[0].decode())['state'],'COMMITTED')
        with patch.object(C.os,'geteuid',return_value=0),patch.object(C,'validate_installed_source'),\
             patch.dict(os.environ,{'SUDO_USER':'qfmain'}),patch.object(C,'write_output',side_effect=emit):
            self.assertEqual(C.main(['--restore-original-231']),2)


class ProductionPins(unittest.TestCase):
    def test_published_cas_and_original_pins_are_unchanged_by_synthetic_fixtures(self):
        self.assertEqual(C.sha((BASE / 'tools/r51_main_cas.py').read_bytes()),
                         '18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38')
        self.assertEqual(C.ORIGINAL_SHA, '870304f3fe8858971ba9c5abfb2bb346ee148031542e4f8de1eb5d5a91b6b15b')
        self.assertEqual(C.INDEX_SHA, '89cf26412cfdf51c70a612d1acc8964846a962856afce54ee6e54985b2811534')
        self.assertEqual(C.CHECKPOINT_SHA, '21ea460cdc30d3cd473b481c5cc3774f7b413c9d888c60f488036cebb055510e')


if __name__=='__main__':unittest.main(verbosity=2)
