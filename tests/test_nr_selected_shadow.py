"""Exercise the configured signer through the existing feedback and package cycle."""
from datetime import datetime, timezone, timedelta
import io
import json
import zipfile
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tests import test_nr_feedback_replay as nr
from producer import paper_forward_comparison as paper
from producer.node_runtime_v1 import LOCAL_IMAGE

IO, P, S = nr.IO, nr.P, nr.S


class SelectedPaper(unittest.TestCase):
    def setUp(self):
        scenario = nr.NRReplay()
        scenario.setUp()
        self.addCleanup(scenario.doCleanups)
        self.root, self.key = scenario.root, scenario.key
        self.config = self.root/'config/forward_prepare.json'
        self.inputs = S.load(self.config)
        prepared = P.prepare(self.root, **self.inputs)['publish_kwargs']
        self.name = prepared['package_id']
        marker = (self.root/prepared['outbox_metadata']['deployment_ref']['path']).with_name('PREPARED.json')
        self.selector = dict(package_id=self.name, prepared_sha256=S.file_hash(marker))
        self.signing = self.root/'freeze/forward_signing'/(self.name+'.json')
        self.manifest = self.root/'packages'/self.name/'manifest.json'
        self.outbox = self.root/'outbox'/(self.name+'.queued')
        from tests.test_r55_feedback_native_mini import Response
        class LocalHub(nr.Hub):
            def open(hub,request,timeout=20):
                if request.get_method() != 'POST' or not request.full_url.endswith('/api/research/package'):
                    return super().open(request,timeout=timeout)
                with zipfile.ZipFile(io.BytesIO(request.data)) as archive:
                    manifest=json.loads(archive.read('manifest.json'))
                signature=bytes.fromhex(manifest.pop('signature'))
                raw=IO.C.canonical_bytes(manifest)
                hub.public.verify(signature,raw)
                digest=S.digest(raw)
                hub.calls.append(('POST','/api/research/package'))
                return Response(S.canonical(dict(receipt_id='package-'+digest,manifest_sha256=digest,
                    status='VERIFIED',reason='SYNTHETIC_TEST',checks={},duplicate=False)))
        self.hub = LocalHub(self.key)
        self.enterContext(patch.object(IO,'datetime',nr.pack_new.datetime))

    def tick(self):
        report = nr.cycle(self.root, self.key, self.hub)
        self.assertEqual(report['state'], 'SIGNED_CURSOR_SYNCHRONIZED', report)
        return report['forward_prepare']['state']

    def test_wait_ready_and_reopen_use_same_unsigned_bytes(self):
        arm = None
        calls = []
        def provider(raw, digest, prepared):
            self.assertEqual(S.digest(raw), digest)
            self.assertEqual(prepared, self.selector['prepared_sha256'])
            calls.append(raw)
            return arm
        self.enterContext(patch.object(IO,'_native_shadow_ready',side_effect=provider))
        S.atomic(self.config,dict(self.inputs,paper_shadow=self.selector))
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
        first = self.signing.read_bytes()
        self.assertFalse(self.outbox.exists() or self.manifest.exists())
        for selection in (None,dict(self.selector, package_id='other'),dict(self.selector,prepared_sha256='1'*64)):
            S.atomic(self.config, dict(self.inputs,**({'paper_shadow':selection} if selection else {})))
            self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
            self.assertEqual(self.signing.read_bytes(),first)
            self.assertFalse(self.outbox.exists() or self.manifest.exists())
        S.atomic(self.config,dict(self.inputs,paper_shadow=self.selector))
        arm = dict(run_id='paper-'+S.digest(calls[0])[:32], public_config_sha256='a'*64)
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        self.assertEqual(calls,[calls[0],calls[0]])
        manifest = S.load(self.manifest)
        sig = manifest.pop('signature')
        self.assertEqual(IO.C.canonical_bytes(manifest),calls[0])
        self.assertTrue(IO.C.verify_hex(self.key.public_key(),sig,calls[0]))
        self.assertEqual(S.load(self.outbox)['manifest_sha256'],S.digest(calls[0]))
        frozen = S.load(self.signing)
        self.assertEqual(frozen,dict(unsigned_manifest=manifest,shadow_arm=arm))
        arm = None
        receipt = S.load(self.outbox)
        receipt_path = self.root/receipt['receipt_ref']
        self.assertEqual(S.file_hash(receipt_path),receipt['receipt_sha256'])
        saved_paths = (self.manifest,self.signing,self.outbox,receipt_path)
        original = [path.read_bytes() for path in saved_paths]
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_VERIFIED')
        self.assertEqual(len(calls),2)
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),1)
        out=S.load(self.outbox)
        self.assertEqual(out['receipt']['receipt_id'],'package-'+S.digest(calls[0]))
        self.assertEqual(out['native_package_state'],'CONFIRMED')
        self.assertEqual(original,[path.read_bytes() for path in saved_paths])

    def test_other_selected_package_leaves_ordinary_publication_available(self):
        S.atomic(self.config,dict(self.inputs,paper_shadow=dict(self.selector,package_id='other')))
        with patch.object(IO,'_native_shadow_ready',side_effect=AssertionError('unexpected reader')):
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        self.assertTrue(self.manifest.exists() and self.outbox.exists())
        self.assertFalse(self.signing.exists())


@unittest.skipUnless(os.geteuid()==0,'root-authored isolated fixture required')
class RootReadiness(unittest.TestCase):
    def test_control_and_time_are_pinned_before_selection(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        with TemporaryDirectory() as temporary:
            share = Path(temporary).resolve()/'shared'
            self.enterContext(patch.object(paper,'PAPER_SHARED_STATE',share))
            now = datetime.now(timezone.utc).replace(microsecond=0)
            stamp = lambda t:t.isoformat().replace('+00:00','Z')
            unsigned = S.canonical(dict(generated_at=stamp(now-timedelta(seconds=5)),
                                        expires_at=stamp(now+timedelta(minutes=1))))
            package, prepared = S.digest(unsigned), 'b'*64
            control = share/package/package/'control'
            control.mkdir(mode=0o750,parents=True)
            gate = dict(run_id='paper-'+package[:32],package_sha256=package,observed_at=stamp(now),
                        valid_until=stamp(now+timedelta(seconds=15)),reconciliation='PASS')
            gate_path, ready_path = control/'entry_gate.json',control/'shadow_ready.json'
            gate_path.write_bytes(S.canonical(gate))
            ready = dict(gate, schema_version=1,state='RUNNING_KEYLESS_TEST',prepared_sha256=prepared,
                public_config_sha256='a'*64,control_sha256=S.file_hash(gate_path),engine='2026.10',
                engine_image=LOCAL_IMAGE,dry_run=True,exchange_credentials_present=False)
            del ready['reconciliation']
            ready_path.write_bytes(S.canonical(ready))
            def read():
                return IO._native_shadow_ready(unsigned,package,prepared)
            self.assertIsNone(read())  # Synthetic staging is on a writable filesystem.
            self.enterContext(patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY)))
            self.assertEqual(read(),dict(run_id=gate['run_id'],public_config_sha256='a'*64))
            for changed in (dict(prepared_sha256='c'*64),dict(package_sha256='e'*64),
                            dict(run_id='other'),dict(exchange_credentials_present=True),dict(schema_version=True)):
                ready_path.write_bytes(S.canonical(dict(ready,**changed)))
                self.assertIsNone(read())
            for observed,valid in ((-20,-5),(2,12),(0,20),(-10,1)):
                voter=dict(gate,observed_at=stamp(now+timedelta(seconds=observed)),valid_until=stamp(now+timedelta(seconds=valid)))
                gate_path.write_bytes(S.canonical(voter))
                ready_path.write_bytes(S.canonical(dict(ready,observed_at=voter['observed_at'],valid_until=voter['valid_until'],
                                                        control_sha256=S.file_hash(gate_path))))
                self.assertIsNone(read())
            ready_path.write_bytes(S.canonical(ready))
            self.assertIsNone(read())  # Current control bytes differ from the READY digest.
            gate_path.write_bytes(S.canonical(gate))
            control.chmod(0o770)
            self.assertIsNone(read())
            control.chmod(0o750)
            ready_path.rename(control/'original.json')
            ready_path.symlink_to(control/'original.json')
            self.assertIsNone(read())
