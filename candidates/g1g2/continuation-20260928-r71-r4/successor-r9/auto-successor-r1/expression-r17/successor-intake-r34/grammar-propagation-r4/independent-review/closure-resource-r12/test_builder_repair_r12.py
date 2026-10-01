"""Isolated Builder tests for R12 custody and pre-intent recovery."""

from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch


GRAMMAR = Path(__file__).resolve().parents[2]
SOURCE = GRAMMAR / 'closure-r12/scoped_review_r12.py'
R7 = GRAMMAR / ('independent-review/r7-postdeploy/snapshot/opt/quant-fabric/'
    '09_configs/research_settlement_receiver_state/resource-revisions/'
    'successor11-terminal-r7-20261001/revision.json')
module = types.ModuleType('builder_repair_r12')
module.__file__ = str(SOURCE)
exec(compile(SOURCE.read_bytes(), str(SOURCE), 'exec'), module.__dict__)


class FakeGuard:
    def __init__(self, refs, old_bytes, purpose_units):
        self.refs = {ref['path']: ref for ref in refs}
        self.old_bytes = old_bytes
        self.purpose_units = purpose_units
        self.payloads = {}

    @staticmethod
    def decode(value):
        return json.loads(value)

    @staticmethod
    def encoded(value):
        return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()

    @staticmethod
    def raw(path):
        return path.read_bytes()

    @staticmethod
    def physical(root, relative):
        return root / relative

    def checked(self, root, ref):
        if ref['sha256'] == module.HISTORY60_SHA:
            return self.old_bytes
        if ref['path'] in self.payloads:
            return self.payloads[ref['path']]
        if ref['path'] in self.purpose_units:
            return self.encoded({'unit': self.purpose_units[ref['path']]})
        if ref['path'] in self.refs:
            return b'{}'
        raise ValueError('unknown_ref')

    def reference(self, root, path):
        if path == module.CUSTODY63:
            return {'path': str(path.relative_to(root)),
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        return self.refs[str(path.relative_to(root))]

    def freeze(self, path, value):
        value = value if isinstance(value, bytes) else self.encoded(value)
        if path.exists():
            if path.read_bytes() != value:
                raise ValueError('byte_conflict')
        else:
            path.write_bytes(value)


class BuilderRepairTests(unittest.TestCase):
    def test_exact_63_and_substitution_rejected(self):
        prior = json.loads(R7.read_text())
        original_here = GRAMMAR / 'closure-r12'
        refs = json.loads((original_here/'original-63-custody.fenced.actual.json').read_text())[
            'original_proof']['retained_native_intents']
        old_bytes = (original_here/'r7-history-60.actual.json').read_bytes()
        units = {}
        for purpose in prior['purposes'].values():
            path = (Path(purpose['control'])/'native-attempts'/purpose['role']/'launch-intent.json')
            units[str(path)] = 'qf-native-'+purpose['run_id']
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            custody = root/'04_reports/original-63-custody.fenced.actual.json'
            custody.parent.mkdir(parents=True)
            custody.write_bytes((original_here/'original-63-custody.fenced.actual.json').read_bytes())
            with ExitStack() as stack:
                stack.enter_context(patch.object(module, 'ROOT', root))
                stack.enter_context(patch.object(module, 'CONTROL',
                    root/'09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12'))
                stack.enter_context(patch.object(module, 'HISTORY60', root/'r7-history-60.actual.json'))
                stack.enter_context(patch.object(module, 'CUSTODY63', custody))
                (root/'r7-history-60.actual.json').write_bytes(old_bytes)
                guard = FakeGuard(refs, old_bytes, units)
                expected = module.original_63(guard, prior, {r['path']: {} for r in refs})
                self.assertEqual(expected, refs)
                changed = {r['path']: {} for r in refs}
                changed.pop(json.loads(old_bytes)[0]['path'])
                changed['09_configs/research_settlement_receiver_state/fake/native-attempts/acceptor/launch-intent.json'] = {}
                guard.refs[next(reversed(changed))] = {'path': next(reversed(changed)), 'sha256': '0'*64}
                with self.assertRaisesRegex(ValueError, 'current_63_exact_original_bytes'):
                    module.original_63(guard, prior, changed)

    def test_preintent_resume_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            here = root/'04_reports/closure-r12'
            control = root/'09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12'
            here.mkdir(parents=True)
            control.mkdir(parents=True)
            folder = here/'native/qualification'
            folder.mkdir(parents=True)
            folder.joinpath('request.txt').write_bytes(b'exact-request')
            guard = FakeGuard([], b'', {})
            invocation = {'args': ['bounded']}
            with ExitStack() as stack:
                stack.enter_context(patch.object(module, 'HERE', here))
                stack.enter_context(patch.object(module, 'CONTROL', control))
                module.resume_preintent(guard, 'qualification', folder, b'exact-request', invocation)
                self.assertEqual((folder/'invocation.json').read_bytes(), guard.encoded(invocation))
                module.resume_preintent(guard, 'qualification', folder, b'exact-request', invocation)
                self.assertFalse(module.intent('qualification').exists())
                with self.assertRaisesRegex(ValueError, 'preintent_existing_bytes'):
                    module.resume_preintent(guard, 'qualification', folder, b'changed-request', invocation)
                (folder/'foreign.txt').write_bytes(b'foreign')
                with self.assertRaisesRegex(ValueError, 'preintent_owned_directory_only'):
                    module.resume_preintent(guard, 'qualification', folder, b'exact-request', invocation)
                (folder/'foreign.txt').unlink()
                module.intent('qualification').write_bytes(b'old-debit')
                with self.assertRaisesRegex(ValueError, 'preintent_no_existing_debit'):
                    module.resume_preintent(guard, 'qualification', folder, b'exact-request', invocation)

    def test_63_to_64_to_65_identity_replay(self):
        """Only intent identity is synthetic; real HMAC/signature is not simulated."""
        prior = json.loads(R7.read_text())
        source = GRAMMAR/'closure-r12'
        refs = json.loads((source/'original-63-custody.fenced.actual.json').read_text())[
            'original_proof']['retained_native_intents']
        old_bytes = (source/'r7-history-60.actual.json').read_bytes()
        units = {}
        for p in prior['purposes'].values():
            path = Path(p['control'])/'native-attempts'/p['role']/'launch-intent.json'
            units[str(path)] = 'qf-native-'+p['run_id']
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            here = root/'04_reports/closure-r12'
            here.mkdir(parents=True)
            (here/'r7-history-60.actual.json').write_bytes(old_bytes)
            (here/'original-63-custody.fenced.actual.json').write_bytes(
                (source/'original-63-custody.fenced.actual.json').read_bytes())
            control = root/'09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12'
            control.mkdir(parents=True)
            guard = FakeGuard(refs, old_bytes, units)
            resource = control/'resource-v1.json'
            resource.write_bytes(b'bounded-resource')
            guard.refs[str(resource.relative_to(root))] = {'path':str(resource.relative_to(root)),
                'sha256':hashlib.sha256(resource.read_bytes()).hexdigest()}
            with ExitStack() as stack:
                for key, path in (('ROOT',root),('HERE',here),('CONTROL',control),
                    ('RESOURCE',resource),('HISTORY60',here/'r7-history-60.actual.json'),
                    ('CUSTODY63',here/'original-63-custody.fenced.actual.json')):
                    stack.enter_context(patch.object(module,key,path))
                value={'historical_intents':refs}
                inventory={ref['path']:{} for ref in refs}
                module.validate_inventory(guard,prior,value,inventory)
                for phase in ('qualification','runtime'):
                    manifest=here/phase/'manifest.json'
                    manifest.parent.mkdir()
                    manifest.write_bytes(phase.encode())
                    guard.refs[str(manifest.relative_to(root))] = {'path':str(manifest.relative_to(root)),
                        'sha256':hashlib.sha256(manifest.read_bytes()).hexdigest()}
                    path=str(module.intent(phase).relative_to(root))
                    debit={'at':'fixture-only','unit':'qf-native-'+module.purpose(phase)['run_id'],
                        'authorization_ref':'manifest-sha256:'+guard.refs[str(manifest.relative_to(root))]['sha256'],
                        'status':'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
                        'resource_revision':guard.refs[str(resource.relative_to(root))]}
                    guard.payloads[path]=guard.encoded(debit)
                    guard.refs[path]={'path':path,'sha256':hashlib.sha256(guard.payloads[path]).hexdigest()}
                    inventory[path]=debit
                    module.validate_inventory(guard,prior,value,inventory)
                self.assertEqual(len(inventory),65)
                extra=str(module.intent('runtime').relative_to(root))
                inventory[extra]=dict(inventory[extra],unit='qf-native-wrong')
                with self.assertRaisesRegex(ValueError,'new_intent_exact_phase_and_resource'):
                    module.validate_inventory(guard,prior,value,inventory)
                inventory.pop(extra)
                inventory.pop(json.loads(old_bytes)[0]['path'])
                with self.assertRaisesRegex(ValueError,'historical_debit_missing'):
                    module.validate_inventory(guard,prior,value,inventory)
        validate_source = SOURCE.read_text()
        self.assertIn("reader._accepted(h,registry,ROOT,HERE/'qualification'/'manifest.json')",validate_source)
        self.assertIn("g.raw(HERE/'native'/'qualification'/'consumption.json')",validate_source)


if __name__ == '__main__':
    unittest.main(verbosity=2)
