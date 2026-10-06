"""Only new commit-ACK/rollback-order cases; frozen r3 remains unchanged."""
from contextlib import ExitStack
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R3 = Path(os.environ.get('QF_ADOPTION_R3', '/workspace/github-delivery-adoption-r3-20261006'))


def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    exec(compile(path.read_bytes(),str(path),'exec'),module.__dict__)
    return module


T=load('_frozen_r3_fixture_helpers_ONLY',R3/'test_adoption.py')
A=load('_r4_entry',HERE/'candidate/adopt_r2.py')


class CommitAck(unittest.TestCase):
    def setUp(self):
        # Fixture setup ONLY; none of the old17/r2/r1 test methods is invoked.
        self.f=T.Adoption('test_combined_commit_r2_completed_interface_and_metadata')
        self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.I=load('_r4_installer',HERE/'candidate/installer.py')
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        for module,key,value in ((A,'BASE',T.A.BASE),(A,'PRIOR_JOURNAL_SHA',T.A.PRIOR_JOURNAL_SHA),
                                 (A,'IDENTITY',self.f.identity),(self.I,'LEGACY_ID',self.f.identity),
                                 (A,'RECEIPT_SHA',T.A.RECEIPT_SHA),(A,'RECEIPT_SIZE',T.A.RECEIPT_SIZE)):
            self.stack.enter_context(patch.object(module,key,value))
        actual_load=A.load
        def loaded(name,path,expected):
            module=actual_load(name,path,expected)
            return self.I if path.name=='installer.py' else module
        self.stack.enter_context(patch.object(A,'load',side_effect=loaded))

    def adopt(self):
        return A.adopt(self.f.root,T.R2/'candidate/hub_github_delivery.py',self.f.config,
                       outer=self.f.outer,git=self.f.git)

    def fault(self, installer, *, intent_error=None):
        original_atomic=installer.atomic;original_marker=installer.atomic_marker
        def atomic(path,raw,mode=0o600):
            is_journal=path.name.startswith('transaction-')
            status=json.loads(raw).get('status') if is_journal else None
            if status=='ROLLBACK_PREPARED' and intent_error=='before':
                raise OSError('SYNTHETIC_ROLLBACK_INTENT_PRE_RENAME_FAILURE')
            original_atomic(path,raw,mode)
            if status=='COMMITTED':
                raise OSError('SYNTHETIC_COMMITTED_RENAME_DONE_DURABILITY_ACK_FAILED')
            if status=='ROLLBACK_PREPARED' and intent_error=='after':
                raise OSError('SYNTHETIC_ROLLBACK_INTENT_RENAME_DONE_ACK_FAILED')
        def marker(path,raw,metadata):
            original_marker(path,raw,metadata)
            if raw==installer.LEGACY_BEFORE:
                raise T.Interrupted('SYNTHETIC_INTERRUPT_AFTER_FIRST_ROLLBACK_TARGET')
        return patch.object(installer,'atomic',side_effect=atomic),patch.object(installer,'atomic_marker',side_effect=marker)

    def test_exact_frozen_r3_false_committed_counterexample_preserved(self):
        one,two=self.fault(self.f.I)
        with one,two:
            with self.assertRaises(T.Interrupted):self.f.adopt()
        path,journal=self.f.journal()
        self.assertEqual(journal['status'],'COMMITTED')
        self.assertEqual(self.f.marker.read_bytes(),self.f.I.LEGACY_BEFORE)
        self.assertEqual(self.f.receiver.read_bytes(),(T.R2/'candidate/hub_github_delivery.py').read_bytes())
        self.assertNotEqual(self.f.binding.read_bytes(),self.f.originals[self.f.binding])
        self.assertEqual(T.A.recover(self.f.root,path,outer=self.f.outer)['status'],'NO_PENDING_INSTALL_RECOVERY')
        evidence={'synthetic_only':True,'frozen_r3_installer_sha256':hashlib.sha256((R3/'candidate/installer.py').read_bytes()).hexdigest(),
            'actual_disk_journal_status':journal['status'],'marker_sha256':hashlib.sha256(self.f.marker.read_bytes()).hexdigest(),
            'receiver_sha256':hashlib.sha256(self.f.receiver.read_bytes()).hexdigest(),
            'new_binding_with_old_marker':True,'frozen_r3_recover':'NO_PENDING_INSTALL_RECOVERY',
            'production_execution':False,'provider_calls':0}
        (HERE/'negative-reproduction.json').write_text(json.dumps(evidence,indent=2)+'\n')
        self.f.untouched_inputs()

    def test_commit_ack_failure_then_rollback_interrupt_recovers_real_five(self):
        one,two=self.fault(self.I)
        with one,two:
            with self.assertRaises(T.Interrupted):self.adopt()
        path,journal=self.f.journal()
        self.assertEqual(journal['status'],'ROLLBACK_PREPARED')
        self.assertEqual(journal['rollback_from'],'COMMITTED')
        self.assertEqual(self.f.marker.read_bytes(),self.I.LEGACY_BEFORE)
        self.assertEqual(A.recover(self.f.root,path,outer=self.f.outer)['status'],'RECOVERED_ROLLBACK')
        for target,raw in self.f.originals.items():self.assertEqual(target.read_bytes(),raw)
        self.assertEqual(json.loads(self.f.binding.read_bytes())['transaction'],A.PRIOR_TRANSACTION)
        self.f.untouched_inputs()

    def test_commit_ack_and_intent_pre_rename_failure_do_not_rollback(self):
        one,two=self.fault(self.I,intent_error='before')
        with one,two:
            with self.assertRaisesRegex(OSError,'ROLLBACK_INTENT_PRE_RENAME_FAILURE'):self.adopt()
        path,journal=self.f.journal();self.assertEqual(journal['status'],'COMMITTED')
        self.assertEqual(self.f.marker.read_bytes(),self.I.LEGACY_AFTER)
        self.assertEqual(A.recover(self.f.root,path,outer=self.f.outer),
                         {'status':'NO_PENDING_INSTALL_RECOVERY','verified_state':'COMMITTED'})
        self.f.untouched_inputs()

    def test_intent_post_rename_ack_failure_stops_targets_and_can_recover(self):
        one,two=self.fault(self.I,intent_error='after')
        with one,two:
            with self.assertRaisesRegex(OSError,'ROLLBACK_INTENT_RENAME_DONE_ACK_FAILED'):self.adopt()
        path,journal=self.f.journal();self.assertEqual(journal['status'],'ROLLBACK_PREPARED')
        self.assertEqual(self.f.marker.read_bytes(),self.I.LEGACY_AFTER)
        self.assertEqual(self.f.receiver.read_bytes(),(T.R2/'candidate/hub_github_delivery.py').read_bytes())
        self.assertEqual(A.recover(self.f.root,path,outer=self.f.outer)['status'],'RECOVERED_ROLLBACK')
        for target,raw in self.f.originals.items():self.assertEqual(target.read_bytes(),raw)
        self.f.untouched_inputs()

    def test_unexplained_false_committed_old_state_is_held_without_new_transition(self):
        one,two=self.fault(self.f.I)
        with one,two:
            with self.assertRaises(T.Interrupted):self.f.adopt()
        path,_=self.f.journal()
        before={p:p.read_bytes() for p in (*self.f.originals,path)}
        with self.assertRaisesRegex(ValueError,'COMMITTED_TARGET_MISMATCH_HELD'):
            A.recover(self.f.root,path,outer=self.f.outer)
        self.assertEqual({p:p.read_bytes() for p in before},before)

    def test_rollback_prepared_blocks_install_and_invalid_transition(self):
        one,two=self.fault(self.I,intent_error='after')
        with one,two:
            with self.assertRaises(OSError):self.adopt()
        path,journal=self.f.journal()
        with A.both_locks(self.f.root,self.f.outer) as fd:
            with self.assertRaisesRegex(ValueError,'PENDING_INSTALL_RECOVERY_REQUIRED'):
                self.I.install(self.f.root,T.R2/'candidate/hub_github_delivery.py',self.f.config,
                               A.BASE['observer'][2],self.f.inner,T.M.digest(self.f.receiver.read_bytes()),lock_file=fd)
        journal['rollback_from']='INVENTED_COMMIT'
        path.write_text(json.dumps(journal)+'\n')
        before={p:p.read_bytes() for p in self.f.originals}
        with self.assertRaisesRegex(ValueError,'ROLLBACK_TRANSITION_INVALID'):
            A.recover(self.f.root,path,outer=self.f.outer)
        self.assertEqual({p:p.read_bytes() for p in before},before)

    def test_terminal_rollback_status_cannot_hide_new_or_drifted_targets(self):
        result=self.adopt();path,journal=self.f.journal()
        journal['status']='ROLLED_BACK'
        path.write_text(json.dumps(journal)+'\n')
        before={p:p.read_bytes() for p in self.f.originals}
        with self.assertRaisesRegex(ValueError,'ROLLED_BACK_TARGET_MISMATCH_HELD'):
            A.recover(self.f.root,path,outer=self.f.outer)
        self.assertEqual({p:p.read_bytes() for p in before},before)


if __name__=='__main__':unittest.main()
