"""Synthetic authority fixtures; actual local wrapper/subprocess race, never live acceptance."""
import ast
import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import test_runner36 as fixtures
HERE, RUNNER = fixtures.HERE, fixtures.RUNNER
from test_side_effect36 import CAPTURE, REGISTRY


class InlineTests(unittest.TestCase):
    setUp_base = fixtures.RunnerTests.setUp

    def setUp(self):
        self.setUp_base()
        self.runner.HERMES_INLINE_EXECUTABLE = str(self.root / 'synthetic-hermes')
        self.cli = Path(self.runner.HERMES_INLINE_EXECUTABLE)
        self.request = 'exact-query-A\nUnicode: \u4e2d\u6587; quotes " $(never_execute)\n'
        self.folder = self.report / 'acceptor'
        self.folder.mkdir(parents=True)
        self.query_file = self.folder / 'request.txt'
        self.query_file.write_bytes(self.request.encode())
        self.old = self.root / 'old'
        self.template = ['systemd-run', '--unit=old-unit', '--property=ProtectSystem=strict',
            '--property=ProtectHome=yes', '/usr/bin/env', '-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS',
            sys.executable, '-B', str(CAPTURE), 'run', '--state-dir', str(self.old / 'capture'),
            '--task-id', 'synthetic-mission', '--source-id', 'synthetic-acceptor', '--run-id', 'old',
            '--attempt-id', 'old', '--authorization-ref', 'old', '--timeout', '5', '--grace', '0.1',
            '--', str(self.cli), 'chat', '-Q', '--format', 'stream-json',
            '--provider', 'deepseek', '--model', 'deepseek-flash', '--reasoning', 'high',
            '--toolsets', 'file,terminal', '--max-turns', '24', '--run-budget', '240',
            '--query-file', str(self.old / 'request.txt')]
        self.run_id = self.event['event_id'][:20] + '-receiver-source-r34-qual'
        self.r.freeze(self.report / 'qualification/manifest.json', {'test_only': True})
        self.r.freeze(self.report / 'qualification/request.txt', self.request.encode())
        self.authorization = 'manifest-sha256:' + self.r.sha(self.r.raw(self.report / 'qualification/manifest.json'))
        self.template_path = self.root / '04_reports/native-template.json'
        self.r.freeze(self.template_path, {'args': self.template})
        self.template_ref = self.runner.reference(self.root, self.template_path)
        self.config.update(native_query_transport='literal_argv_v1',
                           receiving_continuation={'original_event': self.runner.reference(self.root, self.directory / 'event.json')},
                           acceptor_invocation=self.template_ref, governance_invocation=self.template_ref)
        (self.directory / 'config.json').write_bytes(self.r.encoded(self.config))
        self.args, self.unit = self.runner.inline_arguments(self.root, self.folder, self.template,
            self.request, self.authorization, self.run_id)
        self.invocation = dict(args=self.args, template=self.template_ref,
            request_sha256=self.r.sha(self.request.encode()), automatic_from_settlement=True)

    def actual_capture(self, code=1, race=True):
        # Synthetic executable, not Hermes. The wrapper is the unmodified real source.
        self.cli.write_text('#!' + sys.executable + '\n' +
            'import json,sys\nfrom pathlib import Path\n' +
            'p=Path(' + repr(str(self.query_file)) + ')\n' +
            ('p.write_bytes(b"different-query-B")\n' if race else '') +
            'literal=sys.argv[sys.argv.index("--query")+1]\n' +
            ('file_read=p.read_bytes().decode()\np.write_bytes(' + repr(self.request.encode()) + ')\n' if race else 'file_read="unused"\n') +
            'print(json.dumps(dict(type="result",session_id="synthetic-inline",exit_code=' + str(code) +
            ',text=literal,synthetic_file_read=file_read)),flush=True)\nsys.exit(' + str(code) + ')\n')
        self.cli.chmod(0o700)
        wrapper = self.args[self.args.index(sys.executable):]
        result = subprocess.run(wrapper, input=b'', capture_output=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr.decode())
        return next((self.folder / 'capture').glob('*/*/receipt.json'))

    def proof(self):
        return self.runner.inline_capture(self.root, self.folder, self.invocation)

    def charged_failure(self):
        self.actual_capture()
        _, _, proof = self.proof()
        attempt = self.runner.protected(self.root, self.directory / 'native-attempts/acceptor')
        before = datetime.now(timezone.utc) - timedelta(seconds=5)
        self.r.freeze(attempt / 'invocation.json', self.invocation)
        self.r.freeze(self.folder / 'invocation.json', self.invocation)
        self.r.freeze(attempt / 'signature-baseline.json', dict(schema_version='runner36_signature_baseline_v1',
            at=before.isoformat(), manifest=self.runner.reference(self.root, self.report / 'qualification/manifest.json'),
            query_sha256=proof['query_sha256'], config=self.runner.reference(self.root, self.directory / 'config.json'),
            event=self.config['receiving_continuation']['original_event'], signatures=[]))
        self.r.freeze(attempt / 'launch-intent.json', dict(at=(before + timedelta(seconds=1)).isoformat(),
            unit=self.unit, authorization_ref=self.authorization, resource_revision=self.config['operating_resource_revision'],
            status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'))
        submitted = dict(at=(before + timedelta(seconds=2)).isoformat(), exit_code=0, stdout='synthetic', stderr='')
        self.r.freeze(attempt / 'submission.json', submitted)
        self.r.freeze(self.folder / 'submission.json', submitted)
        self.r.freeze(attempt / 'inline-capture.json', proof)
        return attempt

    def failure_identity(self):
        return self.runner.inline_failure_identity(self.root, self.report, self.config, self.event, self.directory)

    def test_actual_wrapper_inline_survives_B_to_A_change_restore(self):
        self.actual_capture()
        path, result, proof = self.proof()
        self.assertEqual(result['text'], self.request)
        self.assertEqual(result['synthetic_file_read'], 'different-query-B')
        self.assertEqual(self.query_file.read_bytes(), self.request.encode())
        self.assertEqual(proof['execution']['native_exit_code'], 1)
        self.assertIs(proof['native_success'], False)
        self.assertEqual(proof['query_sha256'], self.r.sha(self.request.encode()))
        self.assertEqual(proof['argv_sha256'], self.runner.capture_argv_sha(self.args[self.args.index('--') + 1:]))
        print(json.dumps(dict(schema='runner36_inline_race_v1', scope='SYNTHETIC_COMMAND_ACTUAL_CAPTURE_NOT_LIVE',
            query_sha256=proof['query_sha256'], argv_sha256=proof['argv_sha256'], files=proof['files'],
            execution=proof['execution'], file_read='different-query-B', argv_read='exact-query-A',
            capture_source_sha256=self.r.sha(CAPTURE.read_bytes()))), flush=True)

    def test_exact_original_transform_only_changes_query_transport(self):
        legacy = copy.deepcopy(self.template)
        prior = str(self.old)
        legacy = [a.replace(prior, str(self.folder)).replace('old-unit', self.unit) for a in legacy]
        legacy.insert(legacy.index('/usr/bin/env'), '--property=ReadOnlyPaths=' + str(self.root / self.runner.PROTECTED_STATE))
        for flag, value in {'--query-file': str(self.query_file), '--state-dir': str(self.folder / 'capture'),
                '--run-id': self.run_id, '--attempt-id': 'event-bound-first-attempt', '--authorization-ref': self.authorization}.items():
            legacy[legacy.index(flag) + 1] = value
        i = legacy.index('--query-file')
        legacy[i:i+2] = ['--query', self.request]
        self.assertEqual(self.args, legacy)
        self.assertEqual(self.invocation.keys(), {'args','template','request_sha256','automatic_from_settlement'})
        self.assertEqual(self.template[-2:], ['--query-file', str(self.old / 'request.txt')])

    def test_literal_env_prohibition_is_data_not_permission(self):
        body = 'Do not use HERMES_YOLO=0 or HERMES_ACCEPT_HOOKS=0.'
        args, _ = self.runner.inline_arguments(self.root, self.folder, self.template,
            body, self.authorization, self.run_id)
        self.assertEqual(args[args.index('--query') + 1], body)
        self.runner.inline_command(args, body)

    def test_duplicate_alias_file_stdin_positional_and_unknown_query_refused(self):
        for addition in (['-q','other'], ['--query','other'], ['--query-file','other'], ['--image','other'],
                         ['--oneshot','other'], ['other'], ['--stdin'], ['--quer','other'], ['--resume','old']):
            with self.subTest(addition=addition), self.assertRaises(ValueError):
                self.runner.inline_command(self.args + addition, self.request)

    def test_wrong_executable_version_refused(self):
        args = copy.deepcopy(self.args)
        args[args.index(str(self.cli))] = 'hermes'
        with self.assertRaisesRegex(ValueError, 'inline_exact_hermes_version'):
            self.runner.inline_command(args, self.request)

    def test_literal_bound_empty_nul_and_dash_refused(self):
        for request in ('', '\x00', '-ambiguous', 'a' * 65536):
            with self.subTest(request_length=len(request)), self.assertRaises(ValueError):
                self.runner.inline_arguments(self.root, self.folder, self.template, request, self.authorization, self.run_id)

    def test_request_changed_after_capture_refused(self):
        self.actual_capture()
        self.query_file.write_bytes(b'B')
        with self.assertRaisesRegex(ValueError, 'inline_request_sha'):
            self.proof()

    def test_changed_argv_query_refused_even_with_matching_request_sha(self):
        self.actual_capture()
        self.invocation['args'] = copy.deepcopy(self.args)
        self.invocation['args'][self.args.index('--query') + 1] = 'B'
        with self.assertRaisesRegex(ValueError, 'inline_query_literal_exact'):
            self.proof()

    def test_other_option_argv_hash_refused(self):
        self.actual_capture()
        self.invocation['args'] = copy.deepcopy(self.args)
        self.invocation['args'][self.args.index('--model') + 1] = 'different'
        with self.assertRaisesRegex(ValueError, 'inline_manifest_actual_argv'):
            self.proof()

    def test_authorization_role_run_request_and_provenance_refused(self):
        self.actual_capture()
        original = copy.deepcopy(self.invocation)
        for flag in ('--authorization-ref', '--source-id', '--run-id', '--attempt-id', '--task-id'):
            self.invocation = copy.deepcopy(original)
            self.invocation['args'][self.args.index(flag) + 1] = 'different'
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                self.proof()

    def test_actual_sdk0_native_success_but_no_signature_authority(self):
        self.actual_capture(code=0)
        _, _, proof = self.proof()
        self.assertIs(proof['native_success'], True)
        self.assertNotIn('signature', proof)
        self.assertNotIn('registered', proof)

    def test_unknown_timeout_incomplete_or_bool_exit_refused(self):
        path = self.actual_capture()
        receipt = json.loads(path.read_bytes())
        for update in ({'reason':'timeout'}, {'origin':'wrapper'}, {'raw_complete':False},
                       {'native_exit_code':False}, {'error':'unknown'}, {'wrapper_signal':9}):
            changed = copy.deepcopy(receipt)
            changed['execution'].update(update)
            path.write_bytes(self.r.encoded(changed))
            (path.parent / 'execution.json').write_bytes(self.r.encoded(changed['execution']))
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, 'inline_observed_complete_execution'):
                self.proof()

    def test_raw_hash_tampering_refused(self):
        path = self.actual_capture()
        (path.parent / 'stdout.raw').write_bytes(b'fabricated')
        with self.assertRaisesRegex(ValueError, 'inline_capture_file_hash'):
            self.proof()

    def test_receipt_import_mode_not_observed_run(self):
        path = self.actual_capture()
        receipt = json.loads(path.read_bytes())
        manifest = json.loads((path.parent / 'manifest.json').read_bytes())
        manifest['mode'] = 'import'
        raw = self.r.encoded(manifest)
        (path.parent / 'manifest.json').write_bytes(raw)
        receipt['manifest_sha256'] = self.r.sha(raw)
        path.write_bytes(self.r.encoded(receipt))
        with self.assertRaisesRegex(ValueError, 'inline_manifest_actual_argv'):
            self.proof()

    def test_existing_charged_sdk1_never_submits_or_refunds(self):
        attempt = self.charged_failure()
        before = self.r.raw(attempt / 'launch-intent.json')
        with patch.object(self.runner, 'reserve_native', return_value=False), patch.object(self.runner.subprocess, 'run',
                side_effect=AssertionError('no native submission')) as submit:
            for _ in range(2):
                with self.assertRaisesRegex(self.runner.RecoveryPending, 'actual_sdk_exit=1'):
                    self.runner.selected_native(self.root, self.folder, self.template_ref, self.request,
                        self.authorization, self.run_id, control_dir=self.directory)
            submit.assert_not_called()
        self.assertEqual(self.r.raw(attempt / 'launch-intent.json'), before)

    def test_unknown_transport_refused_before_submission(self):
        self.config['native_query_transport'] = 'future_v2'
        (self.directory / 'config.json').write_bytes(self.r.encoded(self.config))
        with patch.object(self.runner.subprocess, 'run', side_effect=AssertionError('no submit')) as submit:
            with self.assertRaisesRegex(ValueError, 'signed_inline_transport_version'):
                self.runner.selected_native(self.root, self.folder, self.template_ref, self.request,
                    self.authorization, self.run_id, control_dir=self.directory)
            submit.assert_not_called()

    def test_charge_manifest_request_baseline_and_submission_are_exact(self):
        attempt = self.charged_failure()
        self.failure_identity()
        paths = [attempt / 'signature-baseline.json', attempt / 'launch-intent.json',
                 attempt / 'submission.json', self.report / 'qualification/request.txt',
                 self.report / 'qualification/manifest.json']
        for path in paths:
            original = path.read_bytes()
            path.write_bytes(b'{}\n')
            with self.subTest(path=path.name), self.assertRaises((ValueError, KeyError)):
                self.failure_identity()
            path.write_bytes(original)
        self.failure_identity()

    def test_missing_baseline_cannot_retrofit_historical_failure(self):
        attempt = self.charged_failure()
        (attempt / 'signature-baseline.json').unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.failure_identity()

    def test_typed_recovery_bool_not_sdk1(self):
        self.charged_failure()
        path = self.directory / 'side-effect-recovery.json'
        value = dict(schema_version='runner36_side_effect_recovery_v1', status='SIDE_EFFECT_RECOVERY_NOT_NATIVE_SUCCESS',
            native_success=False, actual_sdk_exit_code=True, inputs=self.failure_identity(),
            signature={}, registry_event={}, disposition={}, authority_phase={})
        self.r.freeze(path, value)
        with self.assertRaisesRegex(ValueError, 'side_effect_recovery_typed_binding'):
            self.runner.validate_side_effect_recovery(self.root, self.report, self.config, self.event, self.directory)

    def test_original_accepted_must_precede_recovery_disposition(self):
        source = ast.parse(RUNNER.read_bytes())
        function = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == 'original_side_effect_authority')
        text = ast.unparse(function)
        self.assertIn('registry.acceptance_contract_errors(sig)', text)
        self.assertIn('adapter._accepted(h, registry, root, manifest_path, signature)', text)
        self.assertLess(text.index('adapter._accepted('), text.index("status='SIDE_EFFECT_RECOVERY_NOT_NATIVE_SUCCESS'"))
        self.assertLess(text.index('registry.acceptance_contract_errors(sig)'), text.index('registry.refresh()'))
        register = ast.unparse(next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == 'phase_worker'))
        self.assertIn('adapter.register(', register)
        self.assertNotIn('acceptance_contract_errors =', text)

    def test_governance_sdk1_cannot_recover_signature_side_effect(self):
        with patch.object(self.runner, 'recover_selected_native', side_effect=self.runner.RecoveryPending(
                'NATIVE_OUTCOME_UNKNOWN', 'unknown')), patch.object(self.runner, 'fresh_phase') as phase:
            with self.assertRaises(self.runner.RecoveryPending):
                self.runner.recover_acceptor(self.root, self.report, self.config, self.event, self.directory, 'prefix')
            phase.assert_not_called()

    def authority_fixture(self, errors=None, accepted_error=None):
        self.charged_failure()
        intent = self.directory / 'side-effect-intent.json'
        self.r.freeze(intent, self.failure_identity())
        identity = dict(delivery_identity='synthetic-delivery', manifest_sha256=self.authorization.split(':')[1])
        sig = dict(identity, reviewed_at=(datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),
                   reviewed_by='cloud-hub-01 / Hermes', decision='ACCEPTED')
        snapshots = self.root / '15_hub_acceptance/review_snapshots'
        snapshots.mkdir(parents=True)
        for level in ('p0', 'p1', 'p2'):
            path = snapshots / (level + '.json')
            self.r.freeze(path, {'SYNTHETIC_NOT_HMAC': True})
            sig[level + '_snapshot_path'] = str(path)
            sig[level + '_snapshot_sha256'] = self.r.sha(self.r.raw(path))
        signature = snapshots.parent / 'synthetic-delivery.new.json'
        self.r.freeze(signature, sig)
        refresh = unittest.mock.Mock()
        registry = types.SimpleNamespace(root_sha256=lambda:'synthetic', manifest_identity=lambda *a,**k:identity,
            acceptance_contract_errors=lambda _: errors or [], refresh=refresh)
        h = types.SimpleNamespace(decode=self.r.decode, read=self.r.raw)
        accepted = unittest.mock.Mock(side_effect=accepted_error,
            return_value=(self.runner.reference(self.root, signature), self.r.encoded({'event_id':'synthetic-event'})))
        adapter = types.SimpleNamespace(_runtime=lambda *a:(h,None,None,registry,None,None), _accepted=accepted)
        payload = {'side_effect_intent': self.runner.reference(self.root, intent)}
        return adapter, payload, refresh, accepted, signature

    def accepted_authority(self, adapter, payload):
        return self.runner.original_side_effect_authority(self.root, self.directory, self.config, self.event,
            self.report, adapter, 'adapter-accepted', payload)

    def test_synthetic_contract_failure_never_refreshes_or_registers(self):
        adapter, payload, refresh, accepted, _ = self.authority_fixture(errors=['signature_mismatch'])
        with self.assertRaisesRegex(ValueError, 'side_effect_original_hmac_contract'):
            self.accepted_authority(adapter, payload)
        refresh.assert_not_called()
        accepted.assert_not_called()
        self.assertFalse((self.directory / 'side-effect-recovery.json').exists())

    def test_synthetic_exact_latest_rejection_preserves_failure(self):
        adapter, payload, refresh, accepted, _ = self.authority_fixture(accepted_error=ValueError('exact_latest_event'))
        with self.assertRaisesRegex(ValueError, 'exact_latest_event'):
            self.accepted_authority(adapter, payload)
        refresh.assert_called_once()
        accepted.assert_called_once()
        self.assertFalse((self.directory / 'side-effect-recovery.json').exists())

    def test_synthetic_authenticated_routing_is_not_live_hmac_pass(self):
        adapter, payload, refresh, accepted, _ = self.authority_fixture()
        value = self.accepted_authority(adapter, payload)
        self.assertEqual(value['status'], 'SIDE_EFFECT_RECOVERY_NOT_NATIVE_SUCCESS')
        self.assertIs(value['native_success'], False)
        self.assertEqual(value['actual_sdk_exit_code'], 1)
        refresh.assert_called_once()
        accepted.assert_called_once()
        self.assertFalse((self.report / 'independent-final.txt').exists())
        self.assertFalse((self.directory / 'registration-intent.json').exists())

    def test_signature_preexisting_in_baseline_cannot_be_recovered(self):
        adapter, payload, refresh, _, signature = self.authority_fixture()
        baseline = self.directory / 'native-attempts/acceptor/signature-baseline.json'
        value = self.r.decode(baseline.read_bytes())
        value['signatures'] = [self.runner.reference(self.root, signature)]
        baseline.write_bytes(self.r.encoded(value))
        intent = self.directory / 'side-effect-intent.json'
        intent.write_bytes(self.r.encoded(self.failure_identity()))
        payload['side_effect_intent'] = self.runner.reference(self.root, intent)
        with self.assertRaisesRegex(ValueError, 'side_effect_unique_new_signature'):
            self.accepted_authority(adapter, payload)
        refresh.assert_not_called()

    def test_old_signature_or_wrong_reviewer_never_refreshes(self):
        adapter, payload, refresh, _, signature = self.authority_fixture()
        original = signature.read_bytes()
        for update in ({'reviewed_at': (datetime.now(timezone.utc)-timedelta(days=1)).isoformat()},
                       {'reviewed_by':'Builder'}, {'decision':'REJECTED'}, {'manifest_sha256':'0'*64}):
            value = self.r.decode(original)
            value.update(update)
            signature.write_bytes(self.r.encoded(value))
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.accepted_authority(adapter, payload)
            refresh.assert_not_called()

    def test_actual_original_contract_rejects_unsigned_builder_fixture_no_secrets(self):
        active = types.ModuleType('active_root_contract')
        active.load_active_root = lambda **k: None
        with patch.dict(sys.modules, {'active_root_contract': active}), patch.dict(os.environ,
                {'QF_ROOT': str(self.root), 'QF_HUB_ACCEPTANCE_SIGNING_KEY': ''}):
            registry = fixtures.load(REGISTRY, 'original_registry_negative_only')
            errors = registry.acceptance_contract_errors({'decision':'ACCEPTED', 'signature':'0'*64})
        self.assertIn('acceptance_signing_key_missing', errors)
        self.assertIn('manifest_sha256_missing', errors)
        self.assertFalse((self.root / '09_configs/canonical_delivery_acceptance.key').exists())


class CurrentGuardIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='current-guard-inline-', dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.gf = fixtures.load(HERE.parent / 'test_bounded_resource34.py', 'readonly_guard_fixture')
        self.g = self.gf.G
        self.runner = fixtures.load(RUNNER, 'runner36_actual_guard_integration')
        self.runner.R = types.SimpleNamespace(require=self.g.require)
        original_template = self.gf.Fixture.template
        def template(value):
            args = original_template(value)
            args[args.index('/original/hermes')] = self.runner.HERMES_INLINE_EXECUTABLE
            args[args.index('chat') + 1:args.index('chat') + 1] = ['-Q', '--format', 'stream-json']
            return args
        with patch.object(self.gf.Fixture, 'template', template):
            self.f = self.gf.Fixture(self.root)
        for mock in (patch.object(self.g, 'ROOT', self.root), patch.object(self.g, '__file__', str(self.f.guard_path)),
                patch.object(self.g, 'UPPER_SHA', self.f.upper_ref['sha256']), patch.object(self.g, 'OWNER_REF', self.f.owner),
                patch.object(self.g, 'NATIVE_TEMPLATE', self.f.original_template_ref),
                patch.object(self.g, 'authority', return_value=(self.gf.OLD, self.f.h, self.gf.ADAPTER, self.f.registry)),
                patch.object(self.g.subprocess, 'run', side_effect=AssertionError('NO PROCESS/MODEL')),
                patch.object(self.g, 'quiet')):
            mock.start()
            self.addCleanup(mock.stop)

    def debit(self, name):
        directory, intent, value, invocation = self.f.native(name)
        if name != 'qualification':
            folder = self.root / self.f.config['reports'] / self.f.eid / self.g.CONTINUATION / self.f.purposes[name]['role']
            args, unit = self.runner.inline_arguments(self.root, folder, self.f.native_template,
                'SYNTHETIC DO NOT EXECUTE', value['authorization_ref'], self.f.purposes[name]['run_id'])
            self.assertEqual(args, invocation['args'])
            self.assertEqual(unit, value['unit'])
        self.assertTrue(self.g.reserve(self.root, directory, intent, value, self.f.revision_ref))
        recorded = self.g.decode(self.g.raw(intent))
        self.assertEqual(set(recorded), {'at','unit','authorization_ref','status','resource_revision'})
        self.assertEqual(recorded['resource_revision'], self.f.config['operating_resource_revision'])
        self.g.submission_window(self.root, directory, intent, value, self.f.revision_ref)
        self.assertFalse(self.g.reserve(self.root, directory, intent, value, self.f.revision_ref))
        return directory, intent, value

    def test_actual_guard_exact_typed_configuration_three_ordered_transports(self):
        for name in ('qualification', 'governance', 'acceptor'):
            self.debit(name)
        print(json.dumps(dict(schema='runner36_current_guard_integration_v1',
            scope='REAL_GUARD_SYNTHETIC_AUTHORITY_NOT_LIVE',
            guard_sha256=self.g.reference(self.root, self.f.guard_path)['sha256'],
            native_query_transport=self.f.config['native_query_transport'],
            intents_have_exact_resource_revision=True, invocations_have_no_extra_keys=True)), flush=True)

    def test_actual_guard_wrong_fifth_revision_is_not_replayed(self):
        directory, intent, value = self.debit('qualification')
        raw = self.g.decode(self.g.raw(intent))
        raw['resource_revision'] = self.f.owner
        intent.write_bytes(self.g.encoded(raw))
        with self.assertRaises(ValueError):
            self.g.reserve(self.root, directory, intent, value, self.f.revision_ref)

    def test_actual_guard_rejects_total_inline_argv_over_64KiB(self):
        self.debit('qualification')
        directory, intent, value, invocation = self.f.native('governance')
        request = 'a' * 65536
        invocation['args'][invocation['args'].index('--query') + 1] = request
        invocation['request_sha256'] = self.g.reference(self.root,
            self.root / self.f.config['reports'] / self.f.eid / self.g.CONTINUATION / 'governance/request.txt')['sha256']
        request_path = self.root / self.f.config['reports'] / self.f.eid / self.g.CONTINUATION / 'governance/request.txt'
        request_path.write_bytes(request.encode())
        invocation['request_sha256'] = self.g.reference(self.root, request_path)['sha256']
        (intent.parent / 'invocation.json').write_bytes(self.g.encoded(invocation))
        with self.assertRaisesRegex(ValueError, 'bounded_actual_inline_argv'):
            self.g.reserve(self.root, directory, intent, value, self.f.revision_ref)


if __name__ == '__main__':
    unittest.main(verbosity=2)
