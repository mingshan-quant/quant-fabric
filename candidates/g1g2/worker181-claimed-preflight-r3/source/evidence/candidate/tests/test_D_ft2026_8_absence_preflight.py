"""Original native absence body and claimed paged callsite; explicit native doubles."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import ast,hashlib,types,unittest
import qf_d_project_readonly as old
import qf_d_project_readonly_absence as pages
import qf_d_project_native_pages_absence as native
import qf_d_ft2026_8_unadopted_preflight_v2 as pre
from qf_d_storage import consumer as c
from test_D_project_readonly import NativePages,Unadopted

class MissingPages(NativePages):
    def directory(self,path):
        if path==self.scope['persistent_roots'][0]:
            self.calls.append(('directory',path))
            return {'path':path,'allocated_bytes':0,'allocated_upper_bound_bytes':0,'ids':[],'children':[],
                'ancestor_ids':['1'*16+'0'*16],'absent':True,'absence_verified_by_parent_enumeration':True,
                'absence_upper_from_original_parent_enumeration':True,'directory_streams_queried':False}
        return super().directory(path)

class Absence(Unadopted):
    def setUp(self):super().setUp();self.native=MissingPages(self.scope)
    def test_original_observer_counterexample_valid_native_absence_must_complete(self):
        try:
            value=old.advance(None,self.scope,self.native);value=old.advance(value,self.scope,self.native)
        except ValueError as error:self.fail('original valid absence rejected: '+str(error))
        self.assertEqual(value['sample']['status'],'COMPLETE')
    def test_forward_all11_native_absence_retains_root_ancestors_and_not_historical_zero(self):
        value=pages.advance(None,self.scope,self.native);value=pages.advance(value,self.scope,self.native)
        self.assertEqual(value['sample']['status'],'COMPLETE');self.assertEqual(value['sample']['root_count'],11)
        self.assertEqual(value['sample']['native_absent_root_count'],1);self.assertEqual(len(value['nodes']),11)
        self.assertIsNone(value['sample']['measured_day_net_growth_bytes']);self.assertFalse(value['sample']['execution_eligible'])
    def test_nominal_absence_without_native_parent_proof_refuses(self):
        original=self.native.directory
        def unsupported(path):p=original(path);p.pop('absence_verified_by_parent_enumeration',None);return p
        self.native.directory=unsupported
        with self.assertRaisesRegex(ValueError,'paged_missing_is_not_zero'):pages.advance(None,self.scope,self.native)
    def test_ancestor_USN_change_requeues_absent_root_and_present_discovery(self):
        value=pages.advance(None,self.scope,self.native);value=pages.advance(value,self.scope,self.native)
        self.native.events=[{'id':'2'*16+'0'*16,'parent':'1'*16+'0'*16,'reason':0x100}]
        self.native.directory=types.MethodType(NativePages.directory,self.native)
        latest=pages.advance(value,self.scope,self.native)
        self.assertGreater(latest['sample']['scanned_this_call'],0)
        self.assertFalse(latest['nodes'][self.scope['persistent_roots'][0]]['absent'])
    def test_aggregate_page_deadline_does_not_reset_between_rounds(self):
        value=pages.advance(None,self.scope,self.native)
        tick=[100.0]
        def advancing_clock():tick[0]+=0.2;return tick[0]
        with self.assertRaisesRegex(ValueError,'deadline'):
            pages.advance(value,self.scope,self.native,clock=advancing_clock,deadline=100.7)
        self.assertEqual(len(value['nodes']),8)
    def test_existing_root_disappearing_is_not_an_automatic_refund(self):
        present=NativePages(self.scope);value=pages.advance(None,self.scope,present);value=pages.advance(value,self.scope,present)
        self.native.tick=present.tick
        self.native.events=[{'id':value['nodes'][self.scope['persistent_roots'][0]]['directory_id'],'parent':'1'*16+'0'*16,'reason':0x200}]
        with self.assertRaisesRegex(ValueError,'existing_root_disappeared'):pages.advance(value,self.scope,self.native)
    def test_actual_native_forward_missing_branch_uses_original_chain_proof(self):
        original=native.OriginalNative.chain;events=[]
        @contextmanager
        def chain(self,path):
            events.append('real_original_chain_fixture_boundary');yield 4,{},['1'*16+'0'*16],'missing'
            events.append('original_chain_terminal_verified')
        obj=object.__new__(native.Native)
        with patch.object(native.OriginalNative,'chain',chain):value=obj.directory(self.scope['persistent_roots'][0])
        self.assertEqual(events,['real_original_chain_fixture_boundary','original_chain_terminal_verified'])
        self.assertTrue(value['absence_verified_by_parent_enumeration']);self.assertEqual(value['allocated_upper_bound_bytes'],0)
        self.assertFalse(value['directory_streams_queried'])

class PreflightV2(Unadopted):
    def setUp(self):
        super().setUp();self.task['params']['D_source_preflight']=pre.MODE;self.write_active();self.native=MissingPages(self.scope)
        self.extra=[patch.object(pre,'datetime',self.clock),patch.object(pages,'datetime',self.clock),
            patch.object(pages,'package',side_effect=self.synthetic_package),patch.object(pages.actual_pages,'NativePages',return_value=self.native)]
        manifest=pre.boot.strict_json((self.release/'worker_release_manifest.json').read_bytes())
        for module in (pre,pre.compute,pages,native):
            name=Path(module.__file__).name;raw=Path(module.__file__).read_bytes();(self.release/name).write_bytes(raw)
            manifest['files'].append({'path':name,'size_bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
            self.binding['pins'][name]=hashlib.sha256(raw).hexdigest()
            self.extra.append(patch.object(module,'__file__',str(self.release/name)))
        (self.release/'worker_release_manifest.json').write_bytes(c.encoded(manifest));self.binding['package']['manifest_identity_hash']=pre.boot.manifest_identity(manifest)
        for p in self.extra:p.start()
        root=Path(__file__).resolve().parents[1]/'worker';env={};exec(compile((root/'qf_d_ft2026_8_preflight_execute_method_v2.py').read_bytes(),str(root/'qf_d_ft2026_8_preflight_execute_method_v2.py'),'exec'),env)
        self.execute=env['execute_task']
    def tearDown(self):
        for p in reversed(self.extra):p.stop()
        super().tearDown()
    def test_actual_unadopted_v2_method_completes_11_with_native_absence_no_D_write(self):
        before={p.name:p.read_bytes() for p in self.cp.path.iterdir()};first=self.advance();second=first
        self.assertEqual(first['status'],'success');self.assertEqual(second['status'],'success')
        sample=second['details']['all11_page_observation'];self.assertEqual(sample['status'],'COMPLETE');self.assertEqual(sample['native_absent_root_count'],1)
        self.assertEqual(second['details']['page_rounds_this_invocation'],2)
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.cp.path.iterdir()})
        self.assertFalse(second['details']['admission_issued']);self.assertNotIn('research_d_io_required',self.worker.config)
        self.assertIsNone(self.worker._research_d_io);self.assertIsNone(second['details']['original_checkpoint']['checkpoint_growth_reservation_bytes'])
    def test_v2_method_changes_only_versioned_selected_import(self):
        root=Path(__file__).resolve().parents[1]/'worker'
        a=ast.parse((root/'qf_d_ft2026_8_preflight_execute_method.py').read_bytes());b=ast.parse((root/'qf_d_ft2026_8_preflight_execute_method_v2.py').read_bytes())
        found=[]
        for n in ast.walk(b):
            if isinstance(n,ast.ImportFrom) and n.module=='qf_d_ft2026_8_unadopted_preflight_v2':n.module='qf_d_ft2026_8_unadopted_preflight';found.append(True)
        self.assertEqual(found,[True]);self.assertEqual(ast.dump(a),ast.dump(b))
