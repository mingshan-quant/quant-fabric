"""NEW combined transaction/lock tests; synthetic data, no old-suite rerun."""
from contextlib import ExitStack
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R2 = Path(os.environ.get('QF_R2_FIXTURES', '/workspace/github-delivery-queue-r2-20261006'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


A = load('_adoption_test_candidate', HERE/'candidate/adopt_r2.py')
U = load('_adoption_existing_fixture_helpers_ONLY', R2/'test_feedback_binding.py')
M = U.M
ORIGINAL_POPEN = subprocess.Popen


class Interrupted(BaseException):
    """Power-loss analogue: bypass Exception rollback, leaving PREPARED."""


class Adoption(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='qf-adoption-r3-offline-', dir='/tmp')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.I = load('_fixture_installer', HERE/'candidate/installer.py')
        self.f = U.Fixture(self.root)
        self.f.state = self.root/A.STATE_REL
        self.f.config['state_dir'] = str(self.f.state)
        self.doc = self.f.packet(1)
        self.f.seed(self.doc)  # Synthetic initial receipt construction ONLY.
        self.identity = M.digest(M.encode(self.doc))
        self.marker = self.f.state/'published'/(self.identity+'.json')
        local = self.f.state/'receipts'/(self.identity+'.json')
        receipt = M.parse(local.read_bytes())
        receipt['received_at_utc'] = A.RECEIVED
        self.receipt_raw = M.encode(receipt)
        M.atomic(local, self.receipt_raw)
        self.name = 'receipts/'+self.identity+'.json'
        files = {self.name: self.receipt_raw}
        self.parent = '567d5a31ca2587d802d28232e60b8959db03900c'
        self.f.commit_files = {self.parent: {}, A.ORIGIN: files, A.OLD_COMMIT: files}
        self.f.parents = {self.parent: None, A.ORIGIN: self.parent, A.OLD_COMMIT: A.ORIGIN}
        self.f.remote_head = A.OLD_COMMIT
        self.f.remote_files = files
        M.atomic(self.marker, self.I.LEGACY_BEFORE)
        self.marker.chmod(0o640)
        os.utime(self.marker, ns=(946684799000000000, 946684800000000000))
        self.marker_stat = self.I.marker_metadata(self.marker)
        self.outer = self.root/'SYNTHETIC-control-cycle.lock'
        self.outer.touch()
        self.inner = self.f.state/'receiver.lock'
        self.observer = self.root/'10_scripts/hub_cognitive_observer.py'
        self.observer.parent.mkdir(parents=True)
        # Contains the EXACT installed hook but is explicitly NOT real Hub source.
        raw = ('from pathlib import Path\nimport os, json, subprocess\n'+self.I.FUNCTION+
               '\ndef main():\n'+self.I.CALL).encode()
        self.observer.write_bytes(raw)
        self.observer.chmod(0o755)
        self.receiver = self.root/'10_scripts/hub_github_delivery.py'
        self.receiver.write_bytes(b'# SYNTHETIC old installed receiver; never execute\n')
        self.receiver.chmod(0o600)
        self.old_source = self.root/'SYNTHETIC-old-source.py'
        self.old_source.write_bytes(self.receiver.read_bytes())
        self.config = self.root/'09_configs/github-delivery/receiver.json'
        self.config.parent.mkdir(parents=True)
        self.config.write_bytes(M.encode(self.f.config))
        self.config.chmod(0o600)
        self.report = self.root/A.REPORT_REL
        self.report.mkdir(parents=True)
        self.binding = self.report/'receipt.json'
        self.binding.write_bytes(M.encode({'transaction': A.PRIOR_TRANSACTION,
            'receiver_sha256': A.sha(self.receiver.read_bytes()),
            'config_sha256': A.sha(self.config.read_bytes()), 'observer_sha256': A.sha(raw)}))
        self.binding.chmod(0o600)
        self.prior = self.report/('transaction-'+A.PRIOR_TRANSACTION+'.json')
        self.prior.write_bytes(M.encode({'schema':'quant-fabric/github-receiver-install-transaction/2',
            'transaction': A.PRIOR_TRANSACTION, 'status':'COMMITTED', 'targets':[
                {'path':str(p),'new_sha256':A.sha(p.read_bytes())} for p in
                (self.receiver,self.config,self.observer,self.binding)]}))
        self.originals = {p:(self.I.LEGACY_BEFORE if p==self.marker else p.read_bytes())
                          for p in (self.receiver,self.config,self.observer,self.binding,self.marker)}
        self.queue_raw = self.f.queue_raw
        self.pushes = self.f.pushes
        self.git = U.FakeGit(self.f, self.f.state/'cache.git', time.monotonic()+45)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        base = {k:(row[0],len((self.root/row[0]).read_bytes()),A.sha((self.root/row[0]).read_bytes()),row[3])
                for k,row in A.BASE.items()}
        # Fixture substitution ONLY; candidate production pins never rewritten.
        for module,key,value in ((A,'BASE',base),(A,'PRIOR_JOURNAL_SHA',A.sha(self.prior.read_bytes())),
                                 (A,'IDENTITY',self.identity),(self.I,'LEGACY_ID',self.identity),
                                 (A,'RECEIPT_SHA',A.sha(self.receipt_raw)),(A,'RECEIPT_SIZE',len(self.receipt_raw))):
            self.stack.enter_context(patch.object(module,key,value))
        real_load = A.load
        def pinned_load(name,path,expected):
            module = real_load(name,path,expected)
            return self.I if path.name == 'installer.py' else module
        self.stack.enter_context(patch.object(A,'load',side_effect=pinned_load))
        self.stack.enter_context(patch.object(socket,'socket',side_effect=AssertionError('NO_NETWORK')))
        self.stack.enter_context(patch.object(subprocess,'Popen',side_effect=AssertionError('NO_SUBPROCESS')))

    def adopt(self):
        return A.adopt(self.root,R2/'candidate/hub_github_delivery.py',self.config,outer=self.outer,git=self.git)

    def journal(self):
        paths = [p for p in self.report.glob('transaction-*.json') if p != self.prior]
        self.assertEqual(len(paths),1)
        return paths[0],json.loads(paths[0].read_bytes())

    def untouched_inputs(self):
        self.assertEqual((self.f.state/'receipts'/(self.identity+'.json')).read_bytes(),self.receipt_raw)
        self.assertEqual(self.f.queue_raw,self.queue_raw)
        self.assertEqual(self.f.pushes,self.pushes)
        self.assertEqual(self.f.source_fetches,[])

    def test_combined_commit_r2_completed_interface_and_metadata(self):
        with patch.object(M,'stage',side_effect=AssertionError('NO_RESTAGE')),patch.object(M,'publish',side_effect=AssertionError('NO_REPUBLISH')):
            result=self.adopt()
        self.assertEqual(result['status'],'COMMITTED')
        self.assertEqual(self.receiver.read_bytes(),(R2/'candidate/hub_github_delivery.py').read_bytes())
        self.assertEqual(self.marker.read_bytes(),self.I.LEGACY_AFTER)
        path,journal=self.journal()
        self.assertEqual(journal['schema'],'quant-fabric/github-receiver-install-transaction/3')
        self.assertEqual(len(journal['targets']),5)
        original=journal['targets'][-1]['preimage_metadata']
        self.assertEqual(original,self.marker_stat)
        current=self.I.marker_metadata(self.marker)
        for key in ('mode','uid','gid','mtime_ns'):
            self.assertEqual(current[key],original[key])
        self.assertEqual((self.report/('preimage-'+A.sha(self.I.LEGACY_BEFORE)+'.bin')).read_bytes(),self.I.LEGACY_BEFORE)
        self.assertEqual(json.loads(self.binding.read_bytes())['transaction'],journal['transaction'])
        self.assertEqual(M.completed_delivery(self.doc,self.f.state,self.git,lambda:self.f.remote_head)['feedback_commit'],A.ORIGIN)
        self.untouched_inputs()

    def test_both_real_flocks_busy_and_release_in_original_order(self):
        for path,reason in ((self.outer,'CONTROL_CYCLE_BUSY'),(self.inner,'RECEIVER_BUSY')):
            with path.open('a+') as owner:
                fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaisesRegex(ValueError,reason):self.adopt()
            self.assertEqual(self.receiver.read_bytes(),self.originals[self.receiver])
        with A.both_locks(self.root,self.outer) as inner:
            self.assertEqual(os.fstat(inner.fileno()).st_ino,self.inner.stat().st_ino)
            for path in (self.outer,self.inner):
                with path.open('a+') as duplicate:
                    with self.assertRaises(BlockingIOError):fcntl.flock(duplicate,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with A.both_locks(self.root,self.outer):pass

    def test_borrowed_wrong_fd_and_same_lock_alias_fail(self):
        with self.outer.open('a+') as wrong:
            with self.assertRaisesRegex(ValueError,'INSTALL_LOCK_FD_MISMATCH'):
                with self.I.install_lock(self.inner,wrong):pass
        with self.assertRaisesRegex(ValueError,'LOCKS_MUST_DIFFER'):
            with A.both_locks(self.root,self.inner):pass

    def test_unknown_history_and_receipt_conflicts_do_not_prepare(self):
        # Distinct failure branches; no installer transaction is created.
        for kind in ('unreachable','missing','timestamp','remote_bytes','history_rewrite'):
            with self.subTest(kind=kind):
                old_lineage=self.f.lineage_valid
                old_files=dict(self.f.remote_files)
                old_local=(self.f.state/'receipts'/(self.identity+'.json')).read_bytes()
                old_parents=dict(self.f.parents)
                old_commit_files=dict(self.f.commit_files)
                try:
                    if kind=='unreachable':self.f.lineage_valid=False
                    elif kind=='missing':self.f.remote_files={}
                    elif kind=='timestamp':M.atomic(self.f.state/'receipts'/(self.identity+'.json'),old_local.replace(A.RECEIVED.encode(),b'2000-01-01T00:00:00.000000+00:00'))
                    elif kind=='remote_bytes':self.f.remote_files={self.name:old_local+b' '}
                    else:
                        self.f.commit_files[self.parent]={self.name:old_local+b' '}
                    with self.assertRaises(ValueError):self.adopt()
                    self.assertEqual(list(self.report.glob('transaction-*.json')),[self.prior])
                    self.assertEqual(self.marker.read_bytes(),self.I.LEGACY_BEFORE)
                finally:
                    self.f.lineage_valid=old_lineage;self.f.remote_files=old_files
                    self.f.parents=old_parents;self.f.commit_files=old_commit_files
                    M.atomic(self.f.state/'receipts'/(self.identity+'.json'),old_local)

    def test_staged_payload_drift_and_source_config_binding_journal_pins(self):
        bad=[self.config,self.binding,self.prior,self.receiver,self.observer,
             self.f.state/'staged'/self.identity/'payload'/'evidence/synthetic-1/inert.txt']
        for target in bad:
            with self.subTest(target=target):
                raw=target.read_bytes();target.write_bytes(raw+b'\n')
                with self.assertRaises(ValueError):self.adopt()
                target.write_bytes(raw)
        self.assertEqual(self.marker.read_bytes(),self.I.LEGACY_BEFORE)
        self.assertEqual(list(self.report.glob('transaction-*.json')),[self.prior])

    def test_marker_bytes_mode_or_replacement_inode_cas_must_match(self):
        for kind in ('bytes','mode','inode'):
            with self.subTest(kind=kind):
                M.atomic(self.marker,self.I.LEGACY_BEFORE);self.marker.chmod(0o640)
                plan=A.prove_legacy(self.root,M,self.I,self.f.config,self.git)
                if kind=='bytes':self.marker.write_bytes(self.I.LEGACY_AFTER)
                elif kind=='mode':self.marker.chmod(0o600)
                else:
                    copy=self.marker.with_suffix('.temp');copy.write_bytes(self.I.LEGACY_BEFORE);os.replace(copy,self.marker)
                with self.assertRaisesRegex(ValueError,'MARKER_CAS_MISMATCH'):
                    self.I.fixed_marker_plan(self.root,plan)

    def test_interrupted_after_receiver_write_recovers_all_five(self):
        original=self.I.atomic
        def stop(path,raw,mode=0o600):
            original(path,raw,mode)
            if path==self.receiver:raise Interrupted()
        with patch.object(self.I,'atomic',side_effect=stop):
            with self.assertRaises(Interrupted):self.adopt()
        path,journal=self.journal();self.assertEqual(journal['status'],'PREPARED')
        result=A.recover(self.root,path,outer=self.outer)
        self.assertEqual(result['status'],'RECOVERED_ROLLBACK')
        for target,raw in self.originals.items():self.assertEqual(target.read_bytes(),raw)
        self.assertEqual(self.marker.stat().st_ino,self.marker_stat['ino'])
        self.untouched_inputs()

    def test_interrupted_after_marker_rename_recovers_metadata_and_original_binding(self):
        original=self.I.atomic_marker
        def stop(path,raw,metadata):
            original(path,raw,metadata);raise Interrupted()
        with patch.object(self.I,'atomic_marker',side_effect=stop):
            with self.assertRaises(Interrupted):self.adopt()
        path,journal=self.journal();self.assertEqual(journal['status'],'PREPARED')
        self.assertEqual(self.marker.read_bytes(),self.I.LEGACY_AFTER)
        A.recover(self.root,path,outer=self.outer)
        for target,raw in self.originals.items():self.assertEqual(target.read_bytes(),raw)
        for key in ('mode','uid','gid','mtime_ns'):
            self.assertEqual(self.I.marker_metadata(self.marker)[key],self.marker_stat[key])
        self.untouched_inputs()

    def test_third_state_is_unknown_not_rolled_back_or_released(self):
        original=self.I.atomic
        def drift(path,raw,mode=0o600):
            original(path,raw,mode)
            if path==self.receiver:
                self.marker.write_bytes(b'UNKNOWN_SYNTHETIC_INTERVENING_WRITE\n')
                raise OSError('EXPLICIT_SYNTHETIC_WRITE_FAILURE')
        with patch.object(self.I,'atomic',side_effect=drift):
            with self.assertRaisesRegex(ValueError,'INSTALL_TARGET_DRIFT_UNKNOWN'):self.adopt()
        path,journal=self.journal();self.assertEqual(journal['status'],'UNKNOWN')
        self.assertEqual(self.marker.read_bytes(),b'UNKNOWN_SYNTHETIC_INTERVENING_WRITE\n')
        with self.assertRaisesRegex(ValueError,'INSTALL_RECOVERY_UNKNOWN'):A.recover(self.root,path,outer=self.outer)
        self.assertEqual(json.loads(path.read_bytes())['status'],'UNKNOWN')

    def test_recovery_rejects_third_target_before_any_restore(self):
        original=self.I.atomic
        def stop(path,raw,mode=0o600):
            original(path,raw,mode)
            if path==self.receiver:raise Interrupted()
        with patch.object(self.I,'atomic',side_effect=stop):
            with self.assertRaises(Interrupted):self.adopt()
        path,_=self.journal();self.binding.write_bytes(b'UNKNOWN_EXTERNAL_BINDING\n')
        before={p:p.read_bytes() for p in self.originals}
        with self.assertRaisesRegex(ValueError,'RECOVERY_CAS_MISMATCH'):A.recover(self.root,path,outer=self.outer)
        self.assertEqual({p:p.read_bytes() for p in self.originals},before)
        self.assertEqual(json.loads(path.read_bytes())['status'],'PREPARED')

    def test_committed_recover_is_noop_inverse_is_new_transaction(self):
        result=self.adopt();path,journal=self.journal();binding=self.binding.read_bytes()
        self.assertEqual(A.recover(self.root,path,outer=self.outer)['status'],'NO_PENDING_INSTALL_RECOVERY')
        self.assertEqual(self.binding.read_bytes(),binding)
        inverse=A.reverse_install(self.root,self.old_source,self.config,result['installation']['transaction'],outer=self.outer)
        self.assertNotEqual(inverse['transaction'],journal['transaction'])
        self.assertEqual(self.receiver.read_bytes(),self.originals[self.receiver])
        self.assertEqual(self.marker.read_bytes(),self.I.LEGACY_AFTER)
        self.assertEqual(json.loads(path.read_bytes())['status'],'COMMITTED')
        self.assertEqual(json.loads(self.binding.read_bytes())['transaction'],inverse['transaction'])
        self.untouched_inputs()

    def test_production_fixed_identity_and_no_arbitrary_marker_plan(self):
        self.assertEqual(A.sha(self.I.LEGACY_BEFORE),'6d8ec4bdb29b3b46eb73e5b7d4df2d17850f244e1a120c1c3b03f5d6a803789d')
        self.assertEqual(A.sha(self.I.LEGACY_AFTER),'2b62af1cc1e68a70535b4a1db5ee582407ae77747bed76955fc9c3377565ba76')
        plan=A.prove_legacy(self.root,M,self.I,self.f.config,self.git)
        plan['path']=self.marker.parent/('0'*64+'.json')
        with self.assertRaisesRegex(ValueError,'FIXED_LEGACY_MARKER_ONLY'):self.I.fixed_marker_plan(self.root,plan)
        for source,expected in ((HERE/'candidate/installer.py',A.INSTALLER_SHA),(R2/'candidate/hub_github_delivery.py',A.R2_SHA)):
            self.assertEqual(A.sha(source.read_bytes()),expected)

    def test_metadata_intervention_before_cas_becomes_unknown(self):
        original=self.I.atomic
        def changed_mode(path,raw,mode=0o600):
            original(path,raw,mode)
            if path==self.receiver:self.marker.chmod(0o600)
        with patch.object(self.I,'atomic',side_effect=changed_mode):
            with self.assertRaisesRegex(ValueError,'INSTALL_TARGET_DRIFT_UNKNOWN'):self.adopt()
        _,journal=self.journal();self.assertEqual(journal['status'],'UNKNOWN')
        self.assertEqual(stat.S_IMODE(self.marker.stat().st_mode),0o600)
        self.assertEqual(self.marker.read_bytes(),self.I.LEGACY_BEFORE)

    def test_actual_local_git_origin_and_installer_transaction_together(self):
        H=load('_adoption_real_git_helpers_ONLY',R2/'test_local_git_history.py')
        history=H.History('test_origin_remains_exact_after_unrelated_real_commit')
        self.addCleanup(history.doCleanups)
        with patch.object(subprocess,'Popen',ORIGINAL_POPEN):
            history.setUp()
            history.identity=self.identity;history.name=self.name;history.raw=self.receipt_raw
            origin=history.commit({self.name:self.receipt_raw})
            old=history.commit({'receipts/'+'2'*64+'.json':b'EXPLICIT_SYNTHETIC_OTHER_RECEIPT\n'},origin)
            local_git=history.git
            class FeedbackLocal:
                def ancestor(self,a,b):return local_git.ancestor(a,b)
                def run(self,*args,**kwargs):
                    if args[0]=='ls-remote':return 0,(old+'\trefs/heads/'+M.FEEDBACK+'\n').encode()
                    if args[0]=='fetch':return 0,b''  # Exact local snapshot; NEVER network.
                    if args==('rev-parse','refs/remotes/feedback'):return 0,(old+'\n').encode()
                    return local_git.run(*args,**kwargs)
            self.git=FeedbackLocal()
            with patch.object(A,'ORIGIN',origin),patch.object(A,'OLD_COMMIT',old),\
                 patch.object(self.I,'LEGACY_BEFORE',M.encode({'feedback_commit':old})),\
                 patch.object(self.I,'LEGACY_AFTER',M.encode({'feedback_commit':origin})):
                M.atomic(self.marker,self.I.LEGACY_BEFORE)
                result=self.adopt()
                self.assertEqual(result['marker_evidence']['canonical_origin'],origin)
                self.assertEqual(M.completed_delivery(self.doc,self.f.state,self.git,lambda:old)['feedback_commit'],origin)
                self.untouched_inputs()

    def test_recovery_interrupted_after_marker_restore_can_resume(self):
        original=self.I.atomic_marker
        def interrupted(path,raw,metadata):
            original(path,raw,metadata);raise Interrupted()
        with patch.object(self.I,'atomic_marker',side_effect=interrupted):
            with self.assertRaises(Interrupted):self.adopt()
        path,journal=self.journal();self.assertEqual(journal['status'],'PREPARED')
        with patch.object(self.I,'atomic_marker',side_effect=interrupted):
            with self.assertRaises(Interrupted):A.recover(self.root,path,outer=self.outer)
        self.assertEqual(self.marker.read_bytes(),self.I.LEGACY_BEFORE)
        self.assertNotEqual(self.marker.stat().st_ino,self.marker_stat['ino'])
        self.assertEqual(json.loads(path.read_bytes())['status'],'PREPARED')
        self.assertEqual(A.recover(self.root,path,outer=self.outer)['status'],'RECOVERED_ROLLBACK')
        for target,raw in self.originals.items():self.assertEqual(target.read_bytes(),raw)
        self.untouched_inputs()

    def test_ordinary_failure_rolls_back_original_binding_and_marker(self):
        original=self.I.atomic_marker
        calls=[]
        def failed_once(path,raw,metadata):
            original(path,raw,metadata);calls.append(raw)
            if len(calls)==1:raise OSError('EXPLICIT_SYNTHETIC_AFTER_MARKER_WRITE')
        with patch.object(self.I,'atomic_marker',side_effect=failed_once):
            with self.assertRaisesRegex(OSError,'EXPLICIT_SYNTHETIC_AFTER_MARKER_WRITE'):self.adopt()
        path,journal=self.journal();self.assertEqual(journal['status'],'ROLLED_BACK')
        for target,raw in self.originals.items():self.assertEqual(target.read_bytes(),raw)
        self.assertEqual(calls,[self.I.LEGACY_AFTER,self.I.LEGACY_BEFORE])
        self.assertEqual(json.loads(self.binding.read_bytes())['transaction'],A.PRIOR_TRANSACTION)
        self.untouched_inputs()

    def test_external_source_or_config_drift_after_proof_is_not_installed(self):
        for kind in ('source','config'):
            with self.subTest(kind=kind):
                source=self.root/'SYNTHETIC-r2-copy.py';source.write_bytes((R2/'candidate/hub_github_delivery.py').read_bytes())
                config=self.root/'SYNTHETIC-config-copy.json';config.write_bytes(self.config.read_bytes())
                original=A.prove_legacy
                def drift(*args,**kwargs):
                    plan=original(*args,**kwargs)
                    target=source if kind=='source' else config
                    target.write_bytes(target.read_bytes()+b'\n')
                    return plan
                with patch.object(A,'prove_legacy',side_effect=drift):
                    with self.assertRaisesRegex(ValueError,'INSTALL_INPUT_PIN_MISMATCH'):
                        A.adopt(self.root,source,config,outer=self.outer,git=self.git)
                self.assertEqual(list(self.report.glob('transaction-*.json')),[self.prior])
                for target,raw in self.originals.items():self.assertEqual(target.read_bytes(),raw)


if __name__=='__main__':unittest.main()
