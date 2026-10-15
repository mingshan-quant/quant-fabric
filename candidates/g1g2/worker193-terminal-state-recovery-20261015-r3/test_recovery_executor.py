import importlib.util
import json
from pathlib import Path
from contextlib import contextmanager
from unittest.mock import patch
import unittest
import tempfile

HERE=Path(__file__).absolute().parent
spec=importlib.util.spec_from_file_location('executor',HERE/'recover_original_terminal_state.py')
E=importlib.util.module_from_spec(spec);spec.loader.exec_module(E)
PROOF=(HERE/E.CANONICAL_NAME).read_bytes()
RELEASE=(HERE/E.RELEASE_NAME).read_bytes()


class RecoveryTests(unittest.TestCase):
    def test_partial_conflict_original_without_hold_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root=Path(tmp);slot=root/'result_conflicts/partial-slot';slot.mkdir(parents=True)
            original=slot/'original.json';original.write_text(json.dumps({'kind':'result','payload':{'task_id':E.TASK}}))
            before=original.read_bytes()
            with self.assertRaisesRegex(E.Hold,'SAME_TASK_PARTIAL_OR_CONFLICT'):
                E.outboxes_empty_for_original([str(root)])
            self.assertEqual(original.read_bytes(),before);self.assertFalse((slot/'hold.json').exists())

    def test_top_level_task_cannot_be_hidden_by_empty_payload(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root=Path(tmp);path=root/'metadata.json'
            for payload in ({},{'task_id':'unrelated'}):
                path.write_text(json.dumps({'task_id':E.TASK,'payload':payload}))
                with self.assertRaisesRegex(E.Hold,'ORIGINAL_TASK_OUTBOX_STILL_PENDING'):
                    E.outboxes_empty_for_original([str(root)])

    def test_unrelated_partial_original_is_preserved_without_global_gate(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root=Path(tmp);slot=root/'result_conflicts/old-7953';slot.mkdir(parents=True)
            original=slot/'original.json';original.write_text(json.dumps({'payload':{'task_id':'old7953','status':'UNKNOWN'}}))
            before=original.read_bytes()
            E.outboxes_empty_for_original([str(root)])
            self.assertEqual(original.read_bytes(),before)

    def test_partial_scan_has_byte_entry_and_time_bounds(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root=Path(tmp);slot=root/'result_conflicts/slot';slot.mkdir(parents=True)
            (slot/'original.json').write_text(json.dumps({'payload':{'task_id':'unrelated'}}))
            for name,value in (('OUTBOX_MAX_ENTRIES',1),('OUTBOX_MAX_BYTES',1),('OUTBOX_MAX_SECONDS',-1)):
                with patch.object(E,name,value):
                    with self.assertRaises(E.Hold):E.outboxes_empty_for_original([str(root)])

    def state(self):
        return dict(schema_version='worker_active_task_state_v1',node_id='local-01',runtime_instance_id=E.GEN,
                    task={'task_id':E.TASK,'claim_id':E.CLAIM,'worker_generation':E.GEN},task_id=E.TASK,
                    task_type='asset',phase='COMMITTING',updated_at='fixture',result_status='success',
                    result_record={'status':'success','summary':'fixture','details':{}})

    def qualify(self,state):
        raw=E.encode(state)
        with patch.object(E,'SIZE',len(raw)),patch.object(E,'SHA',E.sha(raw)):
            return E.qualify_state(raw)

    def test_actual_canonical_and_release_proofs(self):
        E.qualify_canonical(PROOF);E.qualify_release(RELEASE)

    def test_wrong_proof_bytes_refused(self):
        for fn,raw in ((E.qualify_canonical,PROOF),(E.qualify_release,RELEASE)):
            with self.assertRaises(E.Hold):fn(raw+b' ')

    def test_exact_state_binding_and_retained_unknown_refused(self):
        self.qualify(self.state())
        for extra in ({E.RETAINED:None},{'unknown_resource':{}},{'phase':'RUNNING'},{'task_id':'readonly7953'}):
            state=self.state();state.update(extra)
            with self.assertRaises(E.Hold):self.qualify(state)

    def test_wrong_claim_and_generation_refused(self):
        for key in ('claim_id','worker_generation'):
            state=self.state();state['task'][key]='wrong'
            with self.assertRaises(E.Hold):self.qualify(state)

    def test_nonreplace_fixed_destination_native_encoding(self):
        # The native call is mocked; no Windows qualification is claimed.
        calls=[]
        obj=object.__new__(E.Native)
        def capture(h,kind,raw,size):
            calls.append((h,kind,bytes(raw)))
            return 1
        obj.setinfo=capture
        with patch.object(E.ctypes,'get_last_error',lambda:0,create=True):
            obj.rename_no_replace(123)
        self.assertEqual(calls[0][1],3)
        self.assertEqual(calls[0][2][:4],b'\0'*4)
        self.assertIn(E.ARCHIVE.encode('utf-16-le'),calls[0][2])

    def test_executor_orders_lock_qualification_then_rename_readback(self):
        events=[];state=self.state();raw=E.encode(state);facts=dict(volume=1,file_id='fixture',size=len(raw),created=1,written=1,changed=1)
        class Fake:
            renamed=False
            @contextmanager
            def handle(self,path,**kw):
                events.append(('open',path));yield path
            def facts(self,h,directory=False):return dict(facts)
            def bytes(self,h,size):events.append(('read',h));return raw
            def final_path(self,h):return E.ARCHIVE if h==E.STATE and self.renamed else h
            def rename_no_replace(self,h):events.append(('rename',h));self.renamed=True
            def flush(self,h):return True
        native=Fake()
        @contextmanager
        def lock():
            events.append(('locked',None));yield;events.append(('unlocked',None))
        def read(path,*a):
            if str(path)==E.CONFIG:return E.encode({'node_id':'local-01','work_dir':E.WORK,'outbox_dir':r'C:\quant-fabric\workers\local-01\outbox'})
            if str(path).endswith('active_worker_release.json'):
                return E.encode({'release_dir':r'C:\quant-fabric\releases\V1.1.23.193','source_hash':E.WORKER_SHA})
            return b'pinned-source-fixture'
        def exists(path):return False
        with patch.object(E,'SIZE',len(raw)),patch.object(E,'SHA',E.sha(raw)),patch.object(E,'instance_lock',lock),\
             patch.object(E,'pinned_read',read),patch.object(E,'details_match',lambda *a:events.append(('details',None))),\
             patch.object(E,'outboxes_empty_for_original',lambda *a:events.append(('outboxes',None))),\
             patch.object(E,'immutable_receipt',lambda path,value:events.append(('receipt',path))),patch.object(E.Path,'exists',exists):
            result=E.execute(native,PROOF,RELEASE,True)
        self.assertEqual(result['status'],'ARCHIVED_ORIGINAL_MAIN_ONLY_NO_RESTART')
        kinds=[x[0] for x in events]
        self.assertEqual(kinds[0],'locked')
        self.assertLess(kinds.index('outboxes'),kinds.index('rename'))
        self.assertLess(kinds.index('details'),kinds.index('rename'))
        self.assertEqual(kinds.count('rename'),1)
        self.assertEqual(kinds[-1],'unlocked')

    def test_archive_existing_blocks_before_mutation(self):
        @contextmanager
        def lock():yield
        class Fake:
            @contextmanager
            def handle(self,path,**kw):yield path
            def facts(self,h,directory=False):return {}
            def final_path(self,h):return h
            def rename_no_replace(self,h):raise AssertionError('must not mutate')
        with patch.object(E,'instance_lock',lock),patch.object(E.Path,'exists',lambda p:str(p)==E.ARCHIVE):
            with self.assertRaisesRegex(E.Hold,'ARCHIVE_ALREADY_EXISTS'):
                E.execute(Fake(),PROOF,RELEASE,True)


if __name__=='__main__':unittest.main(verbosity=2)
