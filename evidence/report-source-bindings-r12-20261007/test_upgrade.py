"""Installed R9 bridge -> complete successor closure; synthetic tempfile only."""
import copy
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'upgrade'))
import closure_publish as original
import closure_upgrade as upgrade

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec)
    sys.modules[name]=m;spec.loader.exec_module(m);return m
fixture=load('_closure_r8_fixture_helpers_only',HERE.parent/'report-closure-publish-r8/test_publish_load.py')


def setup(root):
    live,prior,old_spec=fixture.synthetic(root)
    original.publish(live,prior,old_spec)
    context=upgrade.capture_current(live)
    new=root/'successor';new.mkdir()
    for n in original.NAMES:
        raw=(prior/n).read_bytes().replace(b"'new'",b"'successor'")
        (new/n).write_bytes(raw)
    spec={'schema':'quant-fabric/report-closure-upgrade/1','task_id':'SYNTHETIC_SUCCESSOR_UPGRADE',
        'scope':'SYNTHETIC_OFFLINE_NO_ACCEPTANCE','current':context,
        'new':{n:upgrade.pin((new/n).read_bytes()) for n in original.NAMES}}
    return live,new,spec,old_spec


class Upgrade(unittest.TestCase):
    def input_setup(self,root):
        live,new,spec,old=setup(root)
        live.rename(root/'10_scripts');live=root/'10_scripts'
        # Descriptor persists actual directory/lock device+inode, unchanged by
        # this synthetic rename; entry source paths remain relative to live.
        spec['current']=upgrade.capture_current(live)
        (root/'14_ledgers').mkdir()
        index=b'{"schema":"quant-fabric/report-source-bindings/1","records":[]}\n'
        (root/'14_ledgers/index.json').write_bytes(index)
        body={'schema':'quant-fabric/report-input-refs/1','evidence_index':None,
              'source_bindings':{'path':'14_ledgers/index.json','sha256':original.sha(index)}}
        (new/'operating_report_inputs.json').write_bytes(original.raw_json(body))
        spec['inputs']={'target':'14_ledgers/operating_report_inputs.json','old':None,
                        'new':upgrade.pin((new/'operating_report_inputs.json').read_bytes())}
        return live,new,spec

    def test_pointer_cas_before_new_active_and_recovery_preserves_prior_absence(self):
        for point in ('after_input_replace','after_pointer_replace'):
            with self.subTest(point=point),tempfile.TemporaryDirectory() as directory:
                root=Path(directory);live,new,spec=self.input_setup(root)
                target=root/'14_ledgers/operating_report_inputs.json'
                def checkpoint(p):
                    if p==point:
                        self.assertEqual(target.read_bytes(),(new/'operating_report_inputs.json').read_bytes())
                        raise RuntimeError('SYNTHETIC INTERRUPT')
                with self.assertRaises(RuntimeError):upgrade.publish(live,new,spec,checkpoint=checkpoint)
                upgrade.recover(live,spec);self.assertFalse(target.exists())
                self.assertEqual(set(fixture.run(live/'operating_report.py','deliver')['tags']),{'new'})

    def test_pointer_index_or_preimage_drift_never_overwrites_unknown_bytes(self):
        for kind in ('index','before','after'):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as directory:
                root=Path(directory);live,new,spec=self.input_setup(root);target=upgrade.input_target(live)
                if kind=='index':(root/'14_ledgers/index.json').write_bytes(b'SYNTHETIC DRIFT')
                elif kind=='before':target.write_bytes(b'SYNTHETIC UNKNOWN POINTER')
                else:
                    upgrade.publish(live,new,spec);target.write_bytes(b'SYNTHETIC UNKNOWN POINTER')
                    active=(original.control_path(live,upgrade.validate(spec)[0])/'active.json').read_bytes()
                    with self.assertRaisesRegex(ValueError,'UNKNOWN_INPUT'):upgrade.recover(live,spec)
                    self.assertEqual((original.control_path(live,upgrade.validate(spec)[0])/'active.json').read_bytes(),active)
                    self.assertEqual(target.read_bytes(),b'SYNTHETIC UNKNOWN POINTER');continue
                entry=(live/original.ENTRY).read_bytes()
                with self.assertRaises(ValueError):upgrade.publish(live,new,spec)
                self.assertEqual((live/original.ENTRY).read_bytes(),entry)
                if kind=='before':self.assertEqual(target.read_bytes(),b'SYNTHETIC UNKNOWN POINTER')

    def test_new_pointer_enabled_on_complete_successor_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);live,new,spec=self.input_setup(root)
            result=upgrade.publish(live,new,spec);self.assertEqual(result['status'],'ACTIVE_NEW')
            self.assertEqual(upgrade.input_target(live).read_bytes(),(new/'operating_report_inputs.json').read_bytes())
            self.assertEqual(set(fixture.run(live/'producer_fragment_fixture.py')['tags']),{'successor'})

    def test_construct_cli_reads_current_without_managed_writes_or_future_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);live,new,expected=self.input_setup(root)
            before={str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()}
            result=fixture.subprocess.run([sys.executable,str(HERE/'upgrade/closure_upgrade.py'),
                'construct-spec','--live',str(live),'--candidate',str(new),
                '--task-id','SYNTHETIC_CLI_UPGRADE','--with-inputs'],env=fixture.ENV,
                capture_output=True,text=True,timeout=5)
            self.assertEqual(result.returncode,0,result.stderr)
            doc=fixture.json.loads(result.stdout)
            self.assertEqual(doc['current'],expected['current']);self.assertEqual(doc['new'],expected['new'])
            self.assertEqual(doc['inputs'],expected['inputs']);upgrade.validate(doc)
            after={str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()}
            self.assertEqual(before,after)

    def test_real_bridge_api_complete_successor_and_untouched_missing_top_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,spec,old=setup(Path(directory));before=fixture.originals(live)
            self.assertIsNone(spec['current']['top_level_dependencies']['reporting_front.py'])
            self.assertEqual(set(fixture.run(live/'operating_report.py','deliver')['tags']),{'new'})
            result=upgrade.publish(live,new,spec);self.assertEqual(result['status'],'ACTIVE_NEW')
            for entry in ('operating_report.py','producer_fragment_fixture.py'):
                self.assertEqual(set(fixture.run(live/entry,'deliver')['tags']),{'successor'})
            for n in original.NAMES:
                if n!=original.ENTRY:self.assertEqual(original.existing_bytes(live/n),before.get(n))
            self.assertEqual(upgrade.capture_current(live)['closure'],spec['new'])

    def test_stale_first_migration_does_not_become_current_preimage(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,spec,old=setup(Path(directory));entry=(live/original.ENTRY).read_bytes()
            with self.assertRaisesRegex(ValueError,'EXPECTED_HASH_CONFLICT'):original.publish(live,new,old)
            self.assertEqual((live/original.ENTRY).read_bytes(),entry)
            bad=copy.deepcopy(spec);bad['current']['closure']=old['old']
            with self.assertRaises(ValueError):upgrade.publish(live,new,bad)
            self.assertEqual((live/original.ENTRY).read_bytes(),entry)

    def test_descriptor_pointer_top_dependency_or_candidate_drift_rejected(self):
        for target in ('descriptor','pointer','top','candidate'):
            with self.subTest(target=target),tempfile.TemporaryDirectory() as directory:
                live,new,spec,_=setup(Path(directory));entry=(live/original.ENTRY).read_bytes()
                control=original.control_path(live,spec['current']['spec_id'])
                p={'descriptor':control/'descriptor.json','pointer':control/'active.json',
                    'top':live/'reporting_snapshot.py','candidate':new/'reporting_front.py'}[target]
                p.write_bytes(p.read_bytes()+b'\n')
                with self.assertRaises(ValueError):upgrade.publish(live,new,spec)
                self.assertEqual((live/original.ENTRY).read_bytes(),entry)

    def test_uncooperative_change_after_admission_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,spec,_=setup(Path(directory));newer=b'# SYNTHETIC UNKNOWN NEW BRIDGE\n'
            def checkpoint(point):
                if point=='after_prepared':(live/original.ENTRY).write_bytes(newer)
            with self.assertRaises(ValueError):upgrade.publish(live,new,spec,checkpoint=checkpoint)
            self.assertEqual((live/original.ENTRY).read_bytes(),newer)
            with self.assertRaises(ValueError):upgrade.recover(live,spec)
            self.assertEqual((live/original.ENTRY).read_bytes(),newer)

    def test_each_commit_boundary_recovers_prior_full_active_closure(self):
        for point in ('after_prepared','after_entry_replace','after_pointer_replace'):
            with self.subTest(point=point),tempfile.TemporaryDirectory() as directory:
                live,new,spec,_=setup(Path(directory));before=fixture.originals(live)
                def checkpoint(p):
                    if p==point:raise RuntimeError('SYNTHETIC INTERRUPT')
                with self.assertRaises(RuntimeError):upgrade.publish(live,new,spec,checkpoint=checkpoint)
                result=upgrade.recover(live,spec)
                self.assertIn(result['status'],('RECOVERED_PRIOR_ACTIVE','RECOVERED_PRIOR_FULL_CLOSURE'))
                self.assertEqual(set(fixture.run(live/'operating_report.py','deliver')['tags']),{'new'})
                for n in original.NAMES:
                    if n!=original.ENTRY:self.assertEqual(original.existing_bytes(live/n),before.get(n))

    def test_replaced_common_lock_or_unknown_pointer_not_repaired(self):
        with tempfile.TemporaryDirectory() as directory:
            live,new,spec,_=setup(Path(directory));upgrade.publish(live,new,spec)
            context=upgrade.capture_current(live);control=original.control_path(live,context['spec_id'])
            (control/'active.json').write_bytes(b'{}\n');entry=(live/original.ENTRY).read_bytes()
            with self.assertRaisesRegex(ValueError,'UNKNOWN_POINTER'):upgrade.recover(live,spec)
            self.assertEqual((live/original.ENTRY).read_bytes(),entry)
        with tempfile.TemporaryDirectory() as directory:
            live,new,spec,_=setup(Path(directory));lock=live/'.qf-report-closure/entry.lock'
            lock.rename(lock.with_name('SYNTHETIC_PRIOR_LOCK'));lock.write_bytes(b'')
            with self.assertRaisesRegex(ValueError,'LOCK_BINDING'):upgrade.capture_current(live)


if __name__=='__main__':unittest.main(verbosity=2)
