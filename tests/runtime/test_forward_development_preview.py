"""Exercise the actual S24, Mini input and Hub content readers without a signer."""
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from executor import intake_v1
from producer.contract_v1 import ContractError, sha256
from tests import test_development_pool_diagnostics as pool
from tools.forward_development_preview import forward_preview

CORE = str(Path(__file__).resolve().parents[2] / 'core/producer')
with patch.object(sys, 'path', [CORE, *sys.path]):
    import pack_new


class ForwardPreview(unittest.TestCase):
    def originals(self, risk='original'):
        # Capture the same bytes used by the existing integration test.
        with patch.object(pool, 'verified_holdout_decision', wraps=pool.verified_holdout_decision) as call:
            pool.DevelopmentPool().decide(params={}, forward=True, realized_drawdown=risk)
        args, kw = call.call_args
        files = dict(args[6])
        del files['evidence.json']
        return args[:6], files, dict(strategy=kw['strategy'], now=args[7],
                                     evaluation_sha256=sha256(args[1]),
                                     registration_sha256=sha256(args[3]),
                                     not_after=args[7] + timedelta(minutes=15))

    def test_roundtrip_original_bytes_through_pack_and_intake(self):
        originals, inputs, kwargs = self.originals()
        raw, files = forward_preview(originals, inputs, **kwargs)
        self.assertEqual((raw, files), forward_preview(originals, inputs, **kwargs))
        self.assertEqual({k: files[k] for k in inputs}, inputs)
        self.assertNotIn('evidence.json', inputs)
        self.assertEqual(json.loads(raw)['registration_sha256'], sha256(originals[3]))
        evidence = json.loads(files['evidence.json'])
        self.assertEqual((evidence['profit'], evidence['trade_count'], evidence['total_exits']),
                         ('0.80', 2, 3))
        self.assertEqual(evidence['formal_qualification'], 'NOT_GRANTED')
        self.assertEqual(evidence['walk_forward'], 'NOT_EVALUATED')
        self.assertEqual(evidence['max_drawdown'], '0')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            store = root / 'freeze/development'
            store.mkdir(parents=True)
            for data in (*originals, raw):
                (store / (sha256(data) + '.json')).write_bytes(data)
            for data in files.values():
                (store / (sha256(data) + '.blob')).write_bytes(data)
            with patch.object(sys, 'path', [CORE, *sys.path]):
                req, loaded, _, end = pack_new._development_inputs(root, sha256(raw))
            self.assertEqual(loaded, files)
            self.assertEqual(end, kwargs['not_after'])
            self.assertEqual(req, json.loads(raw))
            manifest = {'test': True, 'files': {
                k: dict(bytes=len(v), sha256=sha256(v)) for k, v in loaded.items()}}
            self.assertFalse(intake_v1.validate_contents(manifest, loaded)['profitability_accepted'])

    def test_wrong_candidate_missing_or_changed_originals(self):
        originals, inputs, kwargs = self.originals()
        for i in range(len(originals)):
            for invalid in (b'', originals[i] + b' '):
                with self.subTest(i=i, length=len(invalid)), self.assertRaises(ContractError):
                    changed = list(originals)
                    changed[i] = invalid
                    forward_preview(changed, inputs, **kwargs)
        with self.assertRaises(ContractError):
            forward_preview(originals, {**inputs, 'strategy.py': b'# different'}, **kwargs)
        with self.assertRaises(ContractError):
            forward_preview(originals, {**inputs, 'evidence.json': b'{}'}, **kwargs)

    def test_no_drawdown_or_expired(self):
        with self.assertRaisesRegex(ContractError, 'preview_forward_drawdown'):
            originals, inputs, kwargs = self.originals(None)
            forward_preview(originals, inputs, **kwargs)
        originals, inputs, kwargs = self.originals()
        kwargs['not_after'] = kwargs['now']
        with self.assertRaisesRegex(ContractError, 'preview_expired'):
            forward_preview(originals, inputs, **kwargs)
