"""Three R12 independent findings only; synthetic tempfile roots, no sends."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'upgrade'));sys.path.insert(0,str(HERE/'candidate'))
import closure_upgrade as fixed
import operating_report as report
import reporting_snapshot as snapshot
R12=HERE.parent/'report-source-bindings-r12-20261007'

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec)
    sys.modules[name]=m;spec.loader.exec_module(m);return m
old=load('_original_r12_upgrade',R12/'upgrade/closure_upgrade.py')
old_report=load('_original_r12_report',R12/'candidate/operating_report.py')
fixture=load('_r12_synthetic_helpers_only',R12/'test_upgrade.py')
compat=load('_r12_report_helpers_only',R12/'test_compatibility.py')


def descriptor_drift(protocol):
    root=tempfile.TemporaryDirectory();live,new,spec,_=fixture.setup(Path(root.name))
    result=protocol.publish(live,new,spec);control=protocol.p.control_path(live,result['spec_id'])
    doc=json.loads((control/'descriptor.json').read_bytes());doc['spec_id']='0'*64
    (control/'descriptor.json').write_bytes(protocol.p.raw_json(doc))
    return root,live,spec,control


def source_drift(protocol,root):
    live,new,spec=fixture.Upgrade().input_setup(root)
    capture=protocol.capture_current
    def cooperating(live):
        current=capture(live)
        with protocol.p.writer(protocol.p.control_path(live,current['spec_id'])):
            (root/'14_ledgers/index.json').write_bytes(b'SYNTHETIC NEWER INDEX\n')
        return current
    return live,new,spec,cooperating


def bind_body(folder,body,delivery):
    raw=snapshot.json_bytes(body);(folder/'revisions/0001.json').write_bytes(raw)
    pointer=json.loads((folder/'current.json').read_bytes())
    pointer['json']['sha256']=report._sha(raw);delivery['artifact']['json_sha256']=report._sha(raw)
    (folder/'current.json').write_bytes(snapshot.json_bytes(pointer))
    (folder/'delivery.json').write_bytes(snapshot.json_bytes(delivery))


def legacy(root):
    folder,body,_,_,delivery=compat.historical(root)
    for key in ('report_source_context','report_source_input','source_bindings'):body.pop(key,None)
    sources={name:{'path':'/SYNTHETIC_FIXED_LEGACY/'+name+'.py','sha256':sha,'size_bytes':size}
             for name,(sha,size) in report._LEGACY_SOURCE_PINS.items()}
    body['generation_provenance']={'schema':'quant-fabric/report-generation-provenance/1',
        'source_identity':body['source_identity'],'code_sources':sources,
        'collection_returned_at':compat.NOW,'source_reads':{},'clock':'SYNTHETIC_OFFLINE_CLOCK',
        'runtime_qualification':'NOT_ESTABLISHED_BY_SOURCE_FILE_HASHES',
        'semantics':'COLLECTOR_RETURN_IS_UPPER_BOUND_NOT_EACH_SOURCE_READ_OR_EVENT_CLOCK'}
    namespace={'__name__':'_synthetic_known_legacy_front'}
    exec(compile(report._KNOWN_LEGACY_FRONT_SOURCE,'<fixed-original-legacy-front>','exec'),namespace)
    body['owner_first_screen']=namespace['first_screen'](body,report.owner_operating_summary(body))
    bind_body(folder,body,delivery)
    return folder,body,delivery


class Affected(unittest.TestCase):
    def test_r12_descriptor_counterexample_reproduced_then_fixed_no_mutation(self):
        root,live,spec,control=descriptor_drift(old)
        try:
            result=old.recover(live,spec);self.assertEqual(result['status'],'RECOVERED_PRIOR_FULL_CLOSURE')
            native=fixture.fixture.subprocess.run([sys.executable,str(live/'operating_report.py'),'--closure-identity'],
                env=fixture.fixture.ENV,capture_output=True,text=True,timeout=5)
            self.assertNotEqual(native.returncode,0);self.assertIn('REPORT_CLOSURE_TARGET_LOCK_BINDING',native.stderr)
            print('PRESERVED_R12_U1: recovery claimed success, actual synthetic bridge rejected descriptor')
        finally:root.cleanup()
        for field,value in [('spec_id','0'*64),('schema','UNKNOWN'),('bridge_sha256','0'*64),('original_entry_mode',0)]:
            with self.subTest(field=field):
                root,live,spec,control=descriptor_drift(fixed)
                try:
                    doc=json.loads((control/'descriptor.json').read_bytes())
                    doc['spec_id']=fixed.validate(spec)[0];doc[field]=value
                    (control/'descriptor.json').write_bytes(fixed.p.raw_json(doc))
                    before={n:(control/n).read_bytes() for n in ('descriptor.json','active.json','events.jsonl')}
                    with self.assertRaisesRegex(ValueError,'UPGRADE_RECOVERY_DESCRIPTOR'):fixed.recover(live,spec)
                    self.assertEqual({n:(control/n).read_bytes() for n in before},before)
                finally:root.cleanup()

    def test_r12_same_lock_source_writer_reproduced_then_fixed_before_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);live,new,spec,writer=source_drift(old,root)
            with patch.object(old,'capture_current',side_effect=writer):result=old.publish(live,new,spec)
            self.assertEqual(result['status'],'ACTIVE_NEW')
            pointer=json.loads(old.input_target(live).read_bytes())
            self.assertNotEqual(pointer['source_bindings']['sha256'],old.p.sha((root/'14_ledgers/index.json').read_bytes()))
            print('PRESERVED_R12_U2: legal common-lock source writer invalidated pre-read index, activation still returned success')
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);live,new,spec,writer=source_drift(fixed,root);entry=(live/'operating_report.py').read_bytes()
            with patch.object(fixed,'capture_current',side_effect=writer),self.assertRaisesRegex(ValueError,'INPUT_INDEX_PIN_OR_BOUND'):
                fixed.publish(live,new,spec)
            self.assertEqual((live/'operating_report.py').read_bytes(),entry)
            self.assertFalse(fixed.input_target(live).exists())

    def test_related_original_source_pin_rechecked_under_same_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);live,new,spec=fixture.Upgrade().input_setup(root)
            original={'status':'blocked','event_at':'2026-10-06T21:00:00Z','task_id':'SYNTHETIC'}
            original_raw=fixed.p.raw_json(original);(root/'14_ledgers/original.json').write_bytes(original_raw)
            wrapper={'schema':'quant-fabric/report-source-event/1','original_source':
                {'path':'14_ledgers/original.json','sha256':fixed.p.sha(original_raw)}}
            wrapper_raw=fixed.p.raw_json(wrapper);(root/'14_ledgers/wrapper.json').write_bytes(wrapper_raw)
            index={'schema':'quant-fabric/report-source-bindings/1','records':[
                {'id':'synthetic','kind':'producer_event','source':{'path':'14_ledgers/wrapper.json','sha256':fixed.p.sha(wrapper_raw)}}]}
            index_raw=fixed.p.raw_json(index);(root/'14_ledgers/index.json').write_bytes(index_raw)
            pointer={'schema':'quant-fabric/report-input-refs/1','evidence_index':None,
                'source_bindings':{'path':'14_ledgers/index.json','sha256':fixed.p.sha(index_raw)}}
            (new/'operating_report_inputs.json').write_bytes(fixed.p.raw_json(pointer))
            spec['inputs']['new']=fixed.pin((new/'operating_report_inputs.json').read_bytes())
            capture=fixed.capture_current
            def writer(live):
                context=capture(live)
                with fixed.p.writer(fixed.p.control_path(live,context['spec_id'])):
                    (root/'14_ledgers/original.json').write_bytes(b'SYNTHETIC ORIGINAL DRIFT\n')
                return context
            with patch.object(fixed,'capture_current',side_effect=writer),self.assertRaisesRegex(ValueError,'INPUT_INDEX_PIN_OR_BOUND'):
                fixed.publish(live,new,spec)
            self.assertFalse(fixed.input_target(live).exists())

    def test_complete_descriptor_recovery_has_real_bridge_load_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,spec,_=fixture.setup(Path(directory));fixed.publish(live,new,spec)
            result=fixed.recover(live,spec);self.assertEqual(result['status'],'RECOVERED_PRIOR_FULL_CLOSURE')
            loaded=fixture.fixture.run(live/'operating_report.py','--closure-identity')
            self.assertEqual(loaded['generation'],'old');self.assertEqual(loaded['files'],spec['current']['closure'])

    def test_duplicate_or_noncanonical_descriptor_never_mutates_pointer(self):
        for kind in ('duplicate','whitespace'):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as directory:
                live,new,spec,_=fixture.setup(Path(directory));result=fixed.publish(live,new,spec)
                control=fixed.p.control_path(live,result['spec_id']);path=control/'descriptor.json'
                raw=path.read_bytes()
                if kind=='duplicate':raw=raw.replace(b'{',b'{"spec_id":"'+result['spec_id'].encode()+b'",',1)
                else:raw+=b'\n'
                path.write_bytes(raw);before=(control/'active.json').read_bytes()
                with self.assertRaisesRegex(ValueError,'UPGRADE_RECOVERY_DESCRIPTOR'):fixed.recover(live,spec)
                self.assertEqual((control/'active.json').read_bytes(),before);self.assertEqual(path.read_bytes(),raw)

    def test_known_complete_legacy_uses_exact_old_algorithm_and_custody(self):
        with tempfile.TemporaryDirectory() as root:
            folder,body,_=legacy(root)
            self.assertTrue(report._known_legacy_front(body))
            with self.assertRaisesRegex(ValueError,'OWNER_FIRST_SCREEN_JSON_DRIFT'):report.render_markdown(body)
            self.assertIsNotNone(report.read_ready(folder,snapshot.stamp(compat.END)))
            (folder/'delivery.json').unlink();self.assertIsNone(report.read_ready(folder,snapshot.stamp(compat.END)))

    def test_missing_old_items_collection_new_context_and_semantic_drift_refused(self):
        for change in ('items','collection','current-context','display','generator-pin','front-pin'):
            with self.subTest(change=change),tempfile.TemporaryDirectory() as root:
                folder,body,delivery=legacy(root)
                if change in ('items','collection'):del body['owner_first_screen'][change]
                elif change=='current-context':
                    body['report_source_context']={'schema':'quant-fabric/report-source-context/1'}
                    body['owner_first_screen']['collection']['successful_source_reads']={}
                elif change=='display':body['owner_first_screen']['items'][0]['display']='SYNTHETIC FALSE LEGACY DISPLAY'
                else:body['generation_provenance']['code_sources'][change[:-4]]['sha256']='0'*64
                bind_body(folder,body,delivery)
                self.assertFalse(report._known_legacy_front(body))
                self.assertIsNone(report.read_ready(folder,snapshot.stamp(compat.END)))

    def test_r12_false_legacy_cases_reproduced_then_fixed(self):
        for case in ('header-only','new-context-display-drift'):
            with self.subTest(case=case),tempfile.TemporaryDirectory() as root:
                folder,body,_,_,delivery=compat.historical(root)
                if case=='header-only':
                    del body['owner_first_screen']['items'];del body['owner_first_screen']['collection']
                else:
                    self.assertIn('report_source_context',body)
                    self.assertIn('successful_source_reads',body['owner_first_screen']['collection'])
                bind_body(folder,body,delivery)
                with self.assertRaisesRegex(ValueError,'OWNER_FIRST_SCREEN_JSON_DRIFT'):old_report.render_markdown(body)
                self.assertIsNotNone(old_report.read_ready(folder,snapshot.stamp(compat.END)))
                self.assertIsNone(report.read_ready(folder,snapshot.stamp(compat.END)))
                print('PRESERVED_R12_C3: '+case+' was accepted as historical solely through custody')


if __name__=='__main__':unittest.main(verbosity=2)
