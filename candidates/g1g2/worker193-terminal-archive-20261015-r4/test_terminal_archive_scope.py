from contextlib import contextmanager
import unittest
from unittest.mock import patch

import test_recovery_executor as original

E=original.E
PROOF=original.PROOF
RELEASE=original.RELEASE


class TerminalArchiveScopeTests(unittest.TestCase):
    def run_fixture(self, *, apply=False, terminal=True, fail=None, config=None):
        events=[]
        raw=E.encode(original.RecoveryTests().state())
        facts=dict(volume=1,file_id='fixture',size=len(raw),created=1,written=1,changed=1)
        config={'node_id':'local-01','work_dir':E.WORK} if config is None else config

        class FakeNative:
            renamed=False

            @contextmanager
            def handle(self,path,**kw):
                events.append(('open',path))
                yield path

            def facts(self,h,directory=False):
                return dict(facts)

            def final_path(self,h):
                return E.ARCHIVE if h==E.STATE and self.renamed else h

            def bytes(self,h,size):
                return raw

            def flush(self,h):
                return fail!='flush'

            def rename_no_replace(self,h):
                events.append(('rename',h))
                self.renamed=True

        @contextmanager
        def lock():
            events.append(('locked',None))
            if fail=='lock':
                raise E.Hold('ORIGINAL_WORKER_INSTANCE_LOCK_BUSY')
            yield
            events.append(('unlocked',None))

        def read(path,*args):
            if str(path)==E.CONFIG:
                if len(args)>1 and fail=='config_drift':
                    raise E.Hold('FIXED_SOURCE_HASH')
                return E.encode(config)
            if str(path).endswith('active_worker_release.json'):
                if len(args)>1 and fail=='pointer_drift':
                    raise E.Hold('FIXED_SOURCE_HASH')
                return E.encode({'release_dir':r'C:\quant-fabric\releases\V1.1.23.193','source_hash':E.WORKER_SHA})
            if str(path)==E.PRESERVED and fail=='preserved':
                raise E.Hold('FIXED_SOURCE_HASH')
            return b'pinned-source-fixture'

        def outboxes(paths):
            events.append(('candidate_check',paths))
            if fail=='known_conflict':
                raise E.Hold('SAME_TASK_PARTIAL_OR_CONFLICT_ORIGINAL_RETAINED')

        def lstat(path):
            if fail=='candidate_denied':
                raise PermissionError('fixture')
            if fail=='candidate_absent':
                raise FileNotFoundError('fixture')
            return object()

        self.events=events
        with patch.object(E,'SIZE',len(raw)),patch.object(E,'SHA',E.sha(raw)),\
             patch.object(E,'instance_lock',lock),patch.object(E,'pinned_read',read),\
             patch.object(E,'details_match',lambda *a:None),\
             patch.object(E,'outboxes_empty_for_original',outboxes),\
             patch.object(E,'immutable_receipt',lambda p,v:events.append(('receipt',p))),\
             patch.object(E.Path,'lstat',lstat),patch.object(E.Path,'exists',lambda p:False):
            return E.execute(FakeNative(),PROOF,RELEASE,apply,terminal)

    def test_qualify_is_distinct_unknown_outbox_and_no_mutation(self):
        result=self.run_fixture()
        self.assertEqual(result['status'],'QUALIFIED_EXACT_TERMINAL_ARCHIVE_ONLY_NO_MUTATION')
        self.assertEqual(result['outbox_status'],'UNLOCATED_UNSETTLED_PRESERVED')
        self.assertEqual(result['original_outbox_roots'],[])
        self.assertEqual(len(result['observed_candidate_roots_checked']),4)
        for key in ('ordinary_release_completed','outbox_settlement_authorized',
                    'runtime_admission_authorized','restart_authorized','claim_authorized','send_authorized'):
            self.assertIs(result[key],False)
        self.assertFalse(any(kind in ('rename','receipt') for kind,_ in self.events))

    def test_archive_preserves_unknown_and_never_claims_release(self):
        result=self.run_fixture(apply=True)
        self.assertEqual(result['status'],'EXACT_TERMINAL_ORIGINAL_ARCHIVE_ONLY_OUTBOX_UNRESOLVED')
        kinds=[k for k,_ in self.events]
        self.assertEqual(kinds.count('rename'),1)
        self.assertLess(kinds.index('candidate_check'),kinds.index('rename'))
        self.assertEqual(kinds.count('receipt'),2)
        self.assertIs(result['ordinary_release_completed'],False)

    def test_original_default_branch_still_holds_missing_config(self):
        with self.assertRaisesRegex(E.Hold,'ORIGINAL_CONFIG_OUTBOX_DIR_REQUIRED'):
            self.run_fixture(terminal=False)
        self.assertNotIn('rename',[k for k,_ in self.events])

    def test_narrow_branch_cannot_override_explicit_outbox(self):
        with self.assertRaisesRegex(E.Hold,'TERMINAL_ARCHIVE_SCOPE_REQUIRES_MISSING'):
            self.run_fixture(config={'node_id':'local-01','work_dir':E.WORK,'outbox_dir':None})

    def test_absent_candidates_never_become_measured_original_roots(self):
        result=self.run_fixture(fail='candidate_absent')
        self.assertEqual(result['original_outbox_roots'],[])
        self.assertEqual(result['observed_candidate_roots_checked'],[])
        self.assertEqual(result['outbox_status'],'UNLOCATED_UNSETTLED_PRESERVED')

    def test_denied_candidate_is_not_silently_absent(self):
        with self.assertRaises(PermissionError):
            self.run_fixture(fail='candidate_denied')

    def test_known_same_task_conflict_still_holds(self):
        with self.assertRaisesRegex(E.Hold,'SAME_TASK_PARTIAL_OR_CONFLICT'):
            self.run_fixture(apply=True,fail='known_conflict')
        self.assertNotIn('rename',[k for k,_ in self.events])

    def test_config_pointer_preserved_copy_and_lock_still_fence(self):
        for failure in ('config_drift','pointer_drift','preserved','lock'):
            with self.subTest(failure=failure),self.assertRaises(E.Hold):
                self.run_fixture(apply=True,fail=failure)
            self.assertNotIn('rename',[k for k,_ in self.events])

    def test_unproven_flush_does_not_rename_or_commit(self):
        with self.assertRaisesRegex(E.Hold,'SOURCE_FLUSH_UNPROVEN'):
            self.run_fixture(apply=True,fail='flush')
        self.assertEqual([k for k,_ in self.events].count('receipt'),1)
        self.assertNotIn('rename',[k for k,_ in self.events])


if __name__=='__main__':
    unittest.main(verbosity=2)
