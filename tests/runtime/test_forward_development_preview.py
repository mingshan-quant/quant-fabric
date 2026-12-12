"""Exercise the actual S24, Mini input and Hub content readers without a signer."""
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from executor import intake_v1
from producer.contract_v1 import ContractError, canonical, sha256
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

    def stage(self, root):
        originals, inputs, options = self.originals()
        diagnostic = json.loads(originals[5])
        result = json.loads(diagnostic['result_original'])
        execution = root / 'execution'
        (execution / 'strategies').mkdir(parents=True)
        (execution / 'strategies' / (options['strategy'].lower() + '.py')).write_bytes(inputs['strategy.py'])
        for target, key in (('forward-plan', 'plan_original'), ('forward-terminal', 'terminal_original')):
            (execution / (target + '.json')).write_bytes(diagnostic[key].encode())
        (root / 'result.json').write_bytes(diagnostic['result_original'].encode())
        (root / 'lookahead.csv').write_bytes(diagnostic['lookahead']['csv'].encode())
        for tag, files in diagnostic['recursive'].items():
            for key, raw in files.items():
                suffix = 'execution.json' if key == 'receipt' else key + '.txt'
                (root / (tag + '.' + suffix)).write_bytes(raw.encode())
        args = dict(freeze_raw=originals[0], packet_raw=diagnostic['packet_original'].encode(),
                    request_id=result['analysis_request_id'], attempt_id=result['attempt_id'],
                    strategy_sha256=sha256(inputs['strategy.py']),
                    reports={k: v.encode() for k, v in diagnostic['realized_drawdown_originals'].items()})
        return originals, inputs, options, args

    def test_sdk_files_roundtrip_to_unchanged_development_preview(self):
        from tools.forward_development_preview import forward_diagnostics
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            originals, inputs, options, args = self.stage(root)

            def snapshot():
                return {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}

            before = snapshot()
            for _ in range(2):
                assembled = forward_diagnostics(root, **args)
                self.assertEqual(assembled, originals[5])
            self.assertEqual(snapshot(), before)
            self.assertEqual(forward_preview((*originals[:5], assembled), inputs, **options),
                             forward_preview(originals, inputs, **options))

    def test_sdk_directory_rejects_cross_attempt_and_missing_or_changed_artifacts(self):
        from tools.forward_development_preview import forward_diagnostics
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            _, _, _, args = self.stage(root)
            for name, value in [('attempt_id', '0'*64), ('request_id', '0'*64),
                                ('strategy_sha256', '0'*64), ('reports', None),
                                ('reports', dict(args['reports'], candidate_report=b'{}')),
                                ('packet_raw', args['packet_raw'] + b' ')]:
                with self.subTest(name=name), self.assertRaises(ContractError):
                    forward_diagnostics(root, **{**args, name: value})
            for name in ['result.json', 'lookahead.csv', 'execution/forward-terminal.json',
                         'execution/forward-plan.json', 'recursive.stdout.txt', 'lookahead.execution.json',
                         'recursive.stderr.txt', 'generic_recursive_1768435200000.execution.json',
                         'execution/strategies/qfforward1234567890123456.py']:
                path = root / name
                original = path.read_bytes()
                with self.subTest(name=name):
                    path.unlink()
                    with self.assertRaises(ContractError):
                        forward_diagnostics(root, **args)
                    path.write_bytes(original + b' ')
                    with self.assertRaises(ContractError):
                        forward_diagnostics(root, **args)
                path.write_bytes(original)
            with self.assertRaises(ContractError):
                alias = root / 'alias'
                alias.symlink_to(root)
                forward_diagnostics(alias, **args)

    def test_diagnostic_pins_only_keep_unknown_and_cannot_substitute_for_freeze(self):
        from tools.forward_development_preview import forward_diagnostics
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            originals, inputs, options, args = self.stage(root)
            freeze = json.loads(originals[0])
            keys = ('engine', 'start', 'end', 'pool_packet_sha256', 'pool_result_sha256',
                    'pool_forward_plan_sha256', 'pool_forward_terminal_sha256', 'pool_input_version')
            args.update(freeze_raw=canonical({key: freeze[key] for key in keys}), reports=None)
            data = forward_diagnostics(root, **args)
            result = json.loads(json.loads(data)['result_original'])
            self.assertEqual(result['qualification'], 'NOT_GRANTED')
            self.assertEqual(result['reports']['recursive']['analysis_status'], 'UNKNOWN')
            with self.assertRaises(ContractError):
                forward_preview((args['freeze_raw'], *originals[1:5], data), inputs, **options)
            for key in keys:
                changed = json.loads(args['freeze_raw'])
                del changed[key]
                with self.subTest(missing=key), self.assertRaises(ContractError):
                    forward_diagnostics(root, **dict(args, freeze_raw=canonical(changed)))

    def test_rehashed_failed_result_and_non_file_rejected(self):
        from tools.forward_development_preview import forward_diagnostics
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            _, _, _, args = self.stage(root)
            path = root / 'result.json'
            original = path.read_bytes()
            for key, value in [('execution_status', 'FAILED'), ('qualification', 'GRANTED'),
                               ('analysis_request_id', '1'*64), ('attempt_id', '2'*64)]:
                raw = json.dumps(dict(json.loads(original), **{key: value})).encode()
                path.write_bytes(raw)
                freeze = dict(json.loads(args['freeze_raw']), pool_result_sha256=sha256(raw))
                with self.subTest(changed=key), self.assertRaisesRegex(ContractError, 'preview_terminal_identity'):
                    forward_diagnostics(root, **dict(args, freeze_raw=canonical(freeze)))
            path.write_bytes(original)
            copy = root / 'other_result'
            path.rename(copy)
            path.symlink_to(copy)
            with self.assertRaisesRegex(ContractError, 'preview_artifact_path'):
                forward_diagnostics(root, **args)
            path.unlink()
            path.hardlink_to(copy)
            with self.assertRaises(ContractError):
                forward_diagnostics(root, **args)

    def test_frozen_and_sdk_terminal_encodings_are_independently_bound(self):
        from tools.forward_development_preview import forward_diagnostics
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            originals, _, _, args = self.stage(root)
            path = root / 'execution/forward-terminal.json'
            sdk = path.read_bytes()
            frozen = json.dumps(json.loads(sdk), sort_keys=True).encode()
            self.assertNotEqual(sdk, frozen)
            pins = dict(json.loads(args['freeze_raw']), pool_forward_terminal_sha256=sha256(frozen))
            args['freeze_raw'] = canonical(pins)
            with self.assertRaises(ContractError):
                forward_diagnostics(root, **args)
            out = forward_diagnostics(root, **args, frozen_terminal_raw=frozen)
            expected = dict(json.loads(originals[5]), freeze_sha256=sha256(args['freeze_raw']),
                            terminal_original=frozen.decode())
            self.assertEqual(out, canonical(expected))
            with self.assertRaises(ContractError):
                forward_diagnostics(root, **args, frozen_terminal_raw=frozen + b' ')
            for bad in [sdk + b' ', frozen, canonical(dict(json.loads(sdk), long=[]))]:
                path.write_bytes(bad)
                with self.assertRaises(ContractError):
                    forward_diagnostics(root, **args, frozen_terminal_raw=frozen)
