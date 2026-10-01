"""Offline synthetic custody; original _accepted/register, doubled crypto/F.

All fixture writes are inside this candidate directory. No production authority.
"""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(BASE))
import qualification_adapter as A
import signed_recovery as K
import integration as I
import os
import trusted_capture as W


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R = load('recovery_original_relay', BASE / 'NEW/repair-r1/settlement_relay.py')
C = load('recovery_original_choices', BASE / 'NEW/repair-r1/settlement_choices_contract.py')
B = load('recovery_adapter_fixtures', BASE / 'test_qualification_adapter.py')


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        factory = tempfile.TemporaryDirectory
        self.f = B.AdapterTests(methodName='runTest')
        with patch.object(tempfile, 'TemporaryDirectory', side_effect=lambda: factory(dir=HERE)):
            self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.root
        self.report = self.f.event
        self.out = self.report / 'acceptor'
        self.manifest = self.f.out / 'manifest.json'
        self.signature, self.event_id = self.f.ready()
        self.control = self.root / R.STATE / 'TEST-event'
        self.attempt = self.control / 'native-attempts/acceptor'
        (self.root / R.STATE).mkdir(mode=0o700, parents=True)
        self.session = 'TEST-session-not-Hermes'
        self.run = 'TEST-event-qual'
        self.put = self.f.put
        self.request = self.put(self.out / 'request.txt', b'Existing independent criteria; TEST ONLY.')
        self.args = ['systemd-run', '--unit=qf-native-' + self.run,
                     '--property=ReadOnlyPaths=' + str(self.root / R.STATE),
                     '--task-id', 'TEST-mission', '--source-id', 'existing-hermes-governance-acceptor',
                     '--run-id', self.run, '--attempt-id', 'event-bound-first-attempt',
                     '--authorization-ref', 'manifest-sha256:' + R.sha(self.manifest.read_bytes()),
                     '--state-dir', str(self.out / 'capture'), '--', 'TEST-NOT-EXECUTED',
                     '--query-file', str(self.out / 'request.txt')]
        invocation = dict(args=self.args, request_sha256=self.request['sha256'])
        self.put(self.out / 'invocation.json', invocation)
        self.put(self.attempt / 'invocation.json', invocation)
        self.put(self.attempt / 'launch-intent.json', dict(at='2026-09-29T00:59:00+00:00',
                 unit='qf-native-' + self.run, authorization_ref=K.flag(self.args, '--authorization-ref'),
                 status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'))
        self.sig = R.decode(self.signature.read_bytes())
        self.sources = {}
        for layer in ('p0', 'p1', 'p2'):
            source = self.out / ('independent-' + layer.upper() + '.json')
            snap = self.root / '15_hub_acceptance/review_snapshots' / (self.sig['delivery_identity'] + '.' + layer + '.json')
            ref = self.put(source, {'TEST_ONLY': True, 'layer': layer, 'session': self.session})
            self.put(snap, source.read_bytes())
            self.sig[layer + '_snapshot_path'] = str(snap)
            self.sig[layer + '_snapshot_sha256'] = ref['sha256']
            self.sources[layer] = source
        self.sync_signature()
        self.capture = self.out / 'capture/TEST-run-key/TEST-attempt-key'
        self.binding = {key: K.flag(self.args, '--' + key.replace('_', '-')) for key in K.BINDING}
        command = ['PYTHONPATH=' + str(self.root / '10_scripts'),
                   str(self.root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
                   str(self.root / '10_scripts/hub_canonical_accept.py'), '--manifest', str(self.manifest)]
        for key, value in self.sources.items():
            command.extend(['--' + key, str(value)])
        command.extend(['--decision', self.sig['decision'], '--notes', 'TEST_ONLY'])
        self.tool_use = dict(type='tool_use', name='terminal', input=dict(command=__import__('shlex').join(command)),
                            timestamp=1790643599000)
        self.recorded = dict(status='HUB_ACCEPTANCE_RECORDED', acceptance_path=str(self.signature),
                             acceptance_sha256=R.sha(self.signature.read_bytes()), delivery_identity=self.sig['delivery_identity'])
        self.tool_result = dict(type='tool_result', name='terminal', is_error=False, timestamp=1790643601000,
                               output=json.dumps(dict(output=json.dumps(self.recorded), exit_code=0, error=None)))
        self.result = dict(type='result', exit_code=1, session_id=self.session,
                           text='Refresh failed; this is NOT a successful independent final.')
        self.rows = [dict(type='system', subtype='init', session_id=self.session, timestamp=1790643550000),
                     self.tool_use, self.tool_result, self.result]
        self.execution = dict(native_exit_code=1, raw_complete=True, origin='observed_process',
                              reason='exited', error=None, wrapper_signal=None)
        self.write_capture()
        self.S = types.ModuleType('in_memory_candidate_runner')
        self.S.__file__ = str(HERE / 'not-installed-candidate.py')
        with patch.dict(sys.modules, research_settlement_relay=R, research_settlement_choices_contract=C):
            exec(compile(I.candidate_source()[1], self.S.__file__, 'exec'), self.S.__dict__)
        self.adapter_ref = self.put(self.root / 'inputs/qualification_adapter.py', (BASE / 'qualification_adapter.py').read_bytes())
        self.helper_ref = self.put(self.root / 'inputs/signed_recovery.py', (HERE / 'signed_recovery.py').read_bytes())
        self.witness_ref = self.put(self.root / 'inputs/trusted_capture.py', (HERE / 'trusted_capture.py').read_bytes())
        self.verifier = types.SimpleNamespace(verify=lambda *a: W.verify(*a, owner=os.geteuid()))
        self.config = dict(qualification_adapter=self.adapter_ref, signed_recovery=self.helper_ref,
                           trusted_capture=self.witness_ref,
                           pinned_inputs=[self.adapter_ref, self.helper_ref, self.witness_ref], reports='04_reports')
        self.event = dict(event_id=self.report.name)
        original_module = self.S.module
        self.enterContext(patch.object(self.S, 'module', side_effect=lambda root, ref, name:
                          A if ref == self.adapter_ref else self.verifier if ref == self.witness_ref
                          else original_module(root, ref, name)))
        self.enterContext(patch.object(socket, 'create_connection', side_effect=AssertionError('NO_NETWORK')))

    def sync_signature(self):
        self.put(self.signature, self.sig)
        rows = R.decode(self.f.state.read_bytes())['deliveries']
        row = next(row for row in rows if row['event_id'] == self.event_id)
        row.update(acceptance_evidence_sha256=R.sha(self.signature.read_bytes()))
        for key in ('reviewed_at', 'p0_snapshot_sha256', 'p1_snapshot_sha256', 'p2_snapshot_sha256'):
            row[key] = self.sig[key]
        self.put(self.f.state, dict(deliveries=rows))
        ledger = [R.decode(line) for line in self.f.ledger.read_bytes().splitlines()]
        self.put(self.f.ledger, b''.join(B.line(row if item['event_id'] == self.event_id else item) for item in ledger))

    def write_capture(self):
        def part(name, raw):
            ref = self.put(self.capture / name, raw)
            return dict(file=name, sha256=ref['sha256'], bytes=len(raw))
        argv_raw = (json.dumps(self.args[self.args.index('--') + 1:], sort_keys=True, ensure_ascii=True,
                              separators=(',', ':'), allow_nan=False) + '\n').encode('ascii')
        capture_manifest = dict(schema='native-run/v1', mode='run', binding=self.binding, expected_session_id=None,
                                wrapper_pid=os.getpid(),
                                limits=dict(max_bytes=8388608,max_line=1048576,max_events=10000),
                                input=dict(argv_sha256=R.sha(argv_raw)))
        manifest = part('manifest.json', W.encoded(capture_manifest))
        stdout = b''.join(B.line(row) for row in self.rows)
        result_raw = B.line(self.result)
        result_entry = part('result.jsonl', result_raw)
        self.receipt = dict(schema='native-run/v1', authority='capture_only_not_acceptance',
                            binding=self.binding, session_id=self.session, result_available=True,
                            execution=self.execution, manifest_sha256=manifest['sha256'],
                            raw=dict(stdout={**part('stdout.raw', stdout), 'issues': []},
                                     stderr={**part('stderr.raw', b'failed refresh\n'), 'issues': []}),
                            result_slice={**result_entry, 'stdout_byte_range': [len(stdout) - len(result_raw), len(stdout)]})
        part('execution.json', R.encoded(self.execution))
        self.save_receipt()

    def save_receipt(self):
        self.put(self.capture / 'receipt.json', self.receipt)

    def discover(self):
        return K.discover(R, A, self.root, self.manifest, self.out, self.attempt, witness_verifier=self.verifier)

    def finish(self, recovery=True):
        return self.S.finish_registration(self.root, self.report, self.config, self.event, self.control,
                                           signed_recovery=recovery)

    def rejected(self, reason=None):
        with self.assertRaises((ValueError, KeyError, OSError, TypeError)) as raised:
            self.discover()
        if reason:
            self.assertIn(reason, str(raised.exception))
        self.f.F.register.assert_not_called()

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
