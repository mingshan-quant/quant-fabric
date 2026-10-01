"""Actual CAS/rollback helper on isolated files; no real authority or network."""
from contextlib import ExitStack
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import bind_and_deploy as D
import operating_resource as G


class DeploymentTests(unittest.TestCase):
    def scenario(self,name):
        with tempfile.TemporaryDirectory() as tmp,ExitStack() as stack:
            root=Path(tmp).resolve();here=root/'delivery';here.mkdir()
            state=root/'state';state.mkdir()
            active=root/'09_configs/research_settlement_receiver.json';active.parent.mkdir()
            before=b'{"baseline":true}\n';active.write_bytes(before)
            (here/'config-before.json').write_bytes(before)
            revision=state/'revision.json';revision.write_text('{}\n')
            def ref(path):return dict(path=str(path.relative_to(root)),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            revision_ref=ref(revision)
            payload=dict(baseline=False,runner={'path':'fixture'})
            candidate=G.encoded(dict(payload,operating_resource_revision=revision_ref))
            (here/'candidate-config.json').write_bytes(candidate)
            manifest=here/'manifest.json';manifest.write_text(json.dumps(dict(receiver_operating_config=payload)))
            witness=here/'witness.json';witness.write_text('{}\n')
            (here/'pre-native-recovery.json').write_text(json.dumps(dict(bindings=dict(completion=ref(witness)))))
            adapter=SimpleNamespace(_accepted=lambda *a:(ref(witness),b'{"event_id":"fixture_accepted"}'))
            context=dict(revision=dict(manifest=ref(manifest)),trust=(None,adapter,None,None),event=dict(policy={}))
            attempt=state/D.B.EVENT/'repairs/choices-r16'
            calls=0;revoked=False
            def verify(*a,**k):
                nonlocal calls,revoked
                calls+=1
                if calls==2:
                    if name=='revoked':revoked=True
                    if name=='race':active.write_bytes(b'{"other_writer":true}\n')
                if attempt.exists():raise ValueError('fixture_attempt_started')
            def actor(*a):
                if revoked:raise ValueError('fixture_revoked')
            def checked(root,reference):
                value=(root/reference['path']).read_bytes()
                if hashlib.sha256(value).hexdigest()!=reference['sha256']:raise ValueError('fixture_pin')
                return value
            def validate_config(*a):
                if name=='post_switch_failure':raise ValueError('fixture_failure')
                if name=='attempt_started':
                    attempt.mkdir(parents=True);raise ValueError('fixture_consumer_started')
            guard=SimpleNamespace(validate=lambda *a:context,actor=actor,checked=checked,
                STATE=Path('state'),REVISION=Path('state/revision.json'),locked=G.locked)
            runner={'R':SimpleNamespace(validate_config=validate_config)}
            original_raw=D.P.raw
            def sampled_raw(path):
                if name=='baseline_aba' and path==active:
                    return b'{"untrusted_sample":true}\n'
                return original_raw(path)
            for obj,key,value in ((D.E,'ROOT',root),(D.E,'HERE',here),(D.P,'ROOT',root),
                (D.P,'CONFIG_PIN',hashlib.sha256(before).hexdigest()),(D.E,'module',lambda *a:guard),
                (D.E,'retained',lambda:(runner,None)),(D.B,'verify',verify),(sys,'argv',['test','--deploy'])):
                stack.enter_context(patch.object(obj,key,value))
            stack.enter_context(patch('sys.stdout',io.StringIO()))
            if name=='baseline_aba':stack.enter_context(patch.object(D.P,'raw',sampled_raw))
            error=None
            try:D.main()
            except ValueError as exc:error=str(exc)
            actual=active.read_bytes();marker=here/'review-r16/deployment.json'
            failures=[json.loads(p.read_text()) for p in (here/'review-r16').glob('rollback-*.json')]
            if name=='success':self.assertIsNone(error);self.assertEqual(actual,candidate);self.assertTrue(marker.exists())
            elif name=='post_switch_failure':self.assertEqual(actual,before);self.assertTrue(failures[-1]['rollback_restored'])
            elif name=='revoked':self.assertEqual(error,'fixture_revoked');self.assertEqual(actual,before)
            elif name=='race':self.assertEqual(error,'immediate_config_cas');self.assertEqual(actual,b'{"other_writer":true}\n')
            elif name=='attempt_started':self.assertEqual(actual,candidate);self.assertFalse(failures[-1]['rollback_restored'])
            elif name=='baseline_aba':
                self.assertEqual(error,'preimage_identity');self.assertEqual(actual,before)
                self.assertFalse((here/'review-r16/deployment-intent.json').exists())

    def test_success(self):self.scenario('success')
    def test_behavior_failure_restores_and_reads_back(self):self.scenario('post_switch_failure')
    def test_revocation_before_switch_blocks(self):self.scenario('revoked')
    def test_concurrent_config_not_overwritten(self):self.scenario('race')
    def test_started_consumer_prevents_stale_rollback(self):self.scenario('attempt_started')
    def test_captured_preimage_not_second_read_is_the_identity(self):self.scenario('baseline_aba')


if __name__=='__main__':unittest.main()

