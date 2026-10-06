"""Only new R6-IR-01/02 boundaries; synthetic roots/config, no runtime dispatch."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
R6=Path(os.environ.get('QF_R6_FIXED_PACKAGE', '/workspace/runtime-state-adoption-r6-20261006'))
EXTERNAL=os.environ.get('QF_FIXED_EXTERNAL')
HELPERS=Path(os.environ.get('QF_ADOPTION_HELPERS','/workspace/github-delivery-adoption-r4-20261006/candidate'))
sha=lambda b:hashlib.sha256(b).hexdigest()

def load(name,path):
    m=types.ModuleType(name);m.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__);return m

I=load('r7_images',HERE/'candidate/prepare_images.py')
O=load('r7_fixed_observer_patch',HERE/'candidate/observer_patch.py')
T=load('r7_transaction',HERE/'candidate/state_transaction.py')

class FixedPrewriteTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.io,self.locks=T.modules(HELPERS/'installer.py',HELPERS/'adopt_r2.py')
        text=(R6/'candidate/hub_cognitive_observer.py').read_text()
        release=(R6/'candidate/release.json').read_bytes()
        parent=(R6/'candidate/parent_launch.py').read_bytes()
        hook=O.TEMPLATE.replace('__LOADER_SHA__',O.LOADER_SHA).replace('__RELEASE_SHA__',sha(release)).replace('__PARENT_LAUNCH_SHA__',sha(parent))
        self.assertEqual(text.count(hook),1)
        self.old_observer=text.replace(hook,self.io.FUNCTION,1).encode()
        self.assertEqual(sha(self.old_observer),O.BASE_SHA)
        self.old_cfg=I.encoded({'schema':'quant-fabric/hub-github-receiver-config/1','enabled':True,
                               'production_execution':False,'synthetic':'NOT_A_CREDENTIAL'})
        src={}
        paths={
            'runtime_visibility.py':'/workspace/runtime-visibility-r2-20261006/candidate/runtime_visibility.py',
            'canonical_headers.py':'/workspace/runtime-state-consumer-r3-20261006/candidate/canonical_headers.py',
            'state_consumer.py':'/workspace/runtime-state-consumer-r3-20261006/candidate/state_consumer.py',
            'readonly_sources.py':'/workspace/runtime-state-feedback-r4-20261006/candidate/readonly_sources.py',
            'state_feedback.py':'/workspace/runtime-state-feedback-r4-20261006/candidate/state_feedback.py'}
        for n in I.ORDER:
            p=Path(EXTERNAL)/n if EXTERNAL and n in paths else Path(paths.get(n,str(R6/'candidate'/n)))
            src[I.PATHS[n]]=p.read_bytes()
        for n in I.HELPERS:
            p=Path(EXTERNAL)/n if EXTERNAL and n=='trusted_parent.py' else R6/'candidate'/n
            src[I.PREFIX+'/'+n]=p.read_bytes()
        self.images,self.pins=I.build(self.root,self.old_cfg,self.old_observer,src,{n:sha(b) for n,b in src.items()},
            observer_patcher=O,old_function=self.io.FUNCTION,reader_entry=sys.executable,
            reader_sha=sha(Path(sys.executable).resolve().read_bytes()))
        self.before={'10_scripts/hub_github_delivery.py':b'# synthetic fixed receiver\n',
                     '09_configs/github-delivery/receiver.json':self.old_cfg,
                     '10_scripts/hub_cognitive_observer.py':self.old_observer}
        self.before[T.REPORT+'/receipt.json']=T.encoded({'transaction':T.PRIOR,
            'receiver_sha256':sha(self.before['10_scripts/hub_github_delivery.py']),
            'config_sha256':sha(self.old_cfg),'observer_sha256':sha(self.old_observer)})
        self.base={n:(len(b),sha(b),0o755 if n.endswith('observer.py') else 0o600) for n,b in self.before.items()}
        for n,b in self.before.items():self.io.atomic(self.root/n,b,self.base[n][2])
        journal=T.encoded({'schema':'quant-fabric/github-receiver-install-transaction/3','transaction':T.PRIOR,'status':'COMMITTED'})
        self.io.atomic(self.root/T.REPORT/('transaction-'+T.PRIOR+'.json'),journal)
        self.io.atomic(self.root/T.MARKER,T.MARKER_BYTES)
        self.outer=self.root/'existing-outer.lock';self.io.atomic(self.outer,b'')
        self.io.atomic(self.root/'11_packages/github-delivery/receiver.lock',b'')
        patched=patch.multiple(T,BASE=self.base,PRIOR_JOURNAL_SHA=sha(journal));patched.start();self.addCleanup(patched.stop)
        self.shield=T.history_shield(self.root)

    def install(self,images=None,pins=None,io=None):
        return T.install(self.root,self.images if images is None else images,self.pins if pins is None else pins,
                         self.io if io is None else io,self.locks,outer=self.outer)

    def snapshot(self):return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def assert_no_transaction_or_namespace(self):
        self.assertFalse((self.root/I.PREFIX).exists())
        self.assertEqual(len(list((self.root/T.REPORT).glob('transaction-*.json'))),1)
        self.assertEqual(T.history_shield(self.root),self.shield)

    def test_all_four_late_core_changes_are_held_and_unknown_bytes_preserved(self):
        original=T.current_base
        for name in self.before:
            with self.subTest(target=name):
                newer=b'# newer bytes after fixed baseline check\n'
                def checked_then_changed(root):
                    verified=original(root);self.io.atomic(root/name,newer,self.base[name][2]);return verified
                with patch.object(T,'current_base',checked_then_changed):
                    with self.assertRaisesRegex(ValueError,'VERIFIED_BASE_CHANGED'):
                        self.install()
                self.assertEqual((self.root/name).read_bytes(),newer)
                self.assertFalse((self.root/T.REPORT/('preimage-'+sha(newer)+'.bin')).exists())
                self.assert_no_transaction_or_namespace()
                self.io.atomic(self.root/name,self.before[name],self.base[name][2])

    def test_snapshot_mutation_during_read_rejected(self):
        target=self.root/'10_scripts/hub_github_delivery.py';read=Path.read_bytes;changed=False
        def read_then_changed(p):
            nonlocal changed
            body=read(p)
            if p==target and not changed:
                changed=True;self.io.atomic(target,b'# changed during read\n')
            return body
        with patch.object(Path,'read_bytes',read_then_changed):
            with self.assertRaisesRegex(ValueError,'SNAPSHOT_CHANGED'):T.current_base(self.root)
        self.assert_no_transaction_or_namespace()

    def test_backup_uses_verified_bytes_and_final_sweep_detects_later_drift(self):
        name='10_scripts/hub_github_delivery.py';body=self.before[name]
        backup=self.root/T.REPORT/('preimage-'+sha(body)+'.bin');changed=False
        def atomic(p,raw,mode=0o600):
            nonlocal changed
            result=self.io.atomic(p,raw,mode)
            if p==backup and not changed:
                changed=True;self.io.atomic(self.root/name,b'# newer after backup\n')
            return result
        with self.assertRaisesRegex(ValueError,'VERIFIED_BASE_CHANGED'):
            self.install(io=types.SimpleNamespace(atomic=atomic))
        self.assertEqual(backup.read_bytes(),body)
        self.assertEqual((self.root/name).read_bytes(),b'# newer after backup\n')
        self.assert_no_transaction_or_namespace()

    def test_unknown_after_prepared_is_not_overwritten_or_compensated(self):
        name='10_scripts/hub_github_delivery.py';newer=b'# unknown after PREPARED\n';changed=False
        def atomic(p,raw,mode=0o600):
            nonlocal changed
            result=self.io.atomic(p,raw,mode)
            if p.name=='child_entry.py' and not changed:
                changed=True;self.io.atomic(self.root/name,newer)
            return result
        with self.assertRaisesRegex(ValueError,'UNKNOWN_FILE_OR_MODE'):
            self.install(io=types.SimpleNamespace(atomic=atomic))
        self.assertEqual((self.root/name).read_bytes(),newer)
        journal=next(p for p in (self.root/T.REPORT).glob('transaction-*.json') if p.name!='transaction-'+T.PRIOR+'.json')
        doc=json.loads(journal.read_bytes());self.assertEqual(doc['status'],'PREPARED')
        row=next(r for r in doc['targets'] if r['path']==name)
        self.assertEqual(row['before']['sha256'],sha(self.before[name]))
        snapshot=self.snapshot()
        with self.assertRaisesRegex(ValueError,'UNKNOWN_FILE_OR_MODE'):
            T.recover(self.root,journal,self.io,self.locks,outer=self.outer)
        self.assertEqual(self.snapshot(),snapshot);self.assertEqual(T.history_shield(self.root),self.shield)

    def rejected_graph(self,images,reason):
        pins={n:sha(b) for n,b in images.items() if n!=T.REPORT+'/receipt.json'}
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,reason):I.validate(self.root,images)
        with self.assertRaisesRegex(ValueError,reason):self.install(images,pins)
        self.assertEqual(self.snapshot(),before);self.assert_no_transaction_or_namespace()

    def test_repin_release_newline_without_observer_rebuild_rejected(self):
        images=dict(self.images);images[I.PREFIX+'/release.json']+=b'\n'
        self.rejected_graph(images,'EXACT_OBSERVER_LAUNCH_GRAPH')

    def test_repin_parent_launcher_without_observer_rebuild_rejected(self):
        images=dict(self.images);images[I.PREFIX+'/parent_launch.py']+=b'\n'
        self.rejected_graph(images,'EXACT_OBSERVER_LAUNCH_GRAPH')

    def test_observer_embedded_launch_pin_drift_rejected(self):
        images=dict(self.images);key='10_scripts/hub_cognitive_observer.py'
        pin=sha(images[I.PREFIX+'/release.json']);images[key]=images[key].replace(pin.encode(),b'0'*64)
        self.rejected_graph(images,'EXACT_OBSERVER_LAUNCH_GRAPH')

    def test_observer_nonhook_body_drift_rejected(self):
        images=dict(self.images);images['10_scripts/hub_cognitive_observer.py']+=b'\n# unrelated observer change\n'
        self.rejected_graph(images,'EXACT_ORIGINAL_OBSERVER_BODY')

    def test_coherent_rebuilt_noncanonical_release_is_valid(self):
        images=dict(self.images);images[I.PREFIX+'/release.json']+=b'\n'
        images['10_scripts/hub_cognitive_observer.py']=O.patch(self.old_observer,self.io.FUNCTION,
            sha(images[I.PREFIX+'/release.json']),sha(images[I.PREFIX+'/parent_launch.py']))
        I.validate(self.root,images)

    def test_production_public_graph_remains_frozen_r6_bytes(self):
        # Pure construction with synthetic config; no /opt file access or writes.
        sources={n:self.images[n] for n in I.SOURCE_PATHS}
        images,pins=I.build(Path('/opt/quant-fabric'),self.old_cfg,self.old_observer,sources,
            {n:sha(b) for n,b in sources.items()},observer_patcher=O,old_function=self.io.FUNCTION)
        for name,local in ((I.PREFIX+'/release.json','release.json'),
                           ('10_scripts/hub_cognitive_observer.py','hub_cognitive_observer.py')):
            self.assertEqual(images[name],(R6/'candidate'/local).read_bytes())
        for name in sources:self.assertEqual(images[name],sources[name])

    def test_normal_fixed_graph_commits_with_exact_verified_backups(self):
        result=self.install();self.assertEqual(result['status'],'COMMITTED')
        journal=Path(result['transaction_path']);doc=json.loads(journal.read_bytes())
        for row in doc['targets']:
            if row['path'] in self.base:
                size,pin,mode=self.base[row['path']]
                self.assertEqual(row['before'],{'sha256':pin,'size_bytes':size,'mode':mode})
                self.assertEqual((self.root/T.REPORT/('preimage-'+pin+'.bin')).read_bytes(),self.before[row['path']])
        before=self.snapshot()
        self.assertEqual(T.recover(self.root,journal,self.io,self.locks,outer=self.outer)['verified_state'],'COMMITTED')
        self.assertEqual(self.snapshot(),before);self.assertEqual(T.history_shield(self.root),self.shield)

if __name__=='__main__':unittest.main()
