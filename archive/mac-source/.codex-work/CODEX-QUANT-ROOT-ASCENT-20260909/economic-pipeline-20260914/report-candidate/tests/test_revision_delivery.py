"""Isolated delivery tests. No native network, production writes or model calls."""
import ast
import asyncio
import contextlib
import copy
from datetime import timedelta
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

OWN = Path(__file__).resolve().parents[1]
BASE = OWN.parent
PRIOR = BASE.parent/'live-preflight-20260913/report/tests/test_report_closure.py'
spec = importlib.util.spec_from_file_location('prior_report_fixtures', PRIOR)
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)


@contextlib.contextmanager
def bundle():
    paths = {'reporting_snapshot': OWN/'dependencies/10_scripts/reporting_snapshot.py',
             'reporting_dimensions': BASE/'formatter-candidate/reporting_dimensions.py',
             'operating_report': OWN/'candidate/10_scripts/operating_report.py'}
    old = {name: sys.modules.get(name) for name in paths}
    modules = {}
    try:
        for name, path in paths.items():
            mod = types.ModuleType(name); mod.__file__ = str(path)
            sys.modules[name] = mod
            exec(compile(path.read_bytes(), str(path), 'exec'), mod.__dict__)
            modules[name] = mod
        yield types.SimpleNamespace(s=modules['reporting_snapshot'], d=modules['reporting_dimensions'],
                                    r=modules['operating_report'])
    finally:
        for name, value in old.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value


class Sender:
    destination_identity = 'a'*64
    def __init__(self, r):
        self.r = r; self.calls = []; self.mode = 'success'; self.hook = None
    def preflight(self, raw):
        return self.r._single_body_guard(raw, raw.decode(), None)
    def __call__(self, path, timeout):
        raw = path.read_bytes(); self.calls.append(raw)
        if path.name == 'message.md':
            assert (path.parent/'intent.json').is_file()
        if self.hook:
            self.hook(path)
        if self.mode == 'crash':
            raise SystemExit('synthetic crash after intent')
        if self.mode == 'timeout':
            raise TimeoutError('synthetic transport uncertainty')
        proof = dict(self.preflight(raw), native_payload_calls=1, provider_message_id='synthetic-id',
                     destination_identity=self.destination_identity)
        result = {'success': True, 'message_id': 'synthetic-id', 'job_id': self.r.JOB_ID,
                  'message_sha256': self.r._sha(raw), 'destination_identity': self.destination_identity,
                  'full_content_proof': proof}
        if self.mode == 'partial':
            result['status'] = 'PARTIAL'
        if self.mode == 'last_id_only':
            result.pop('full_content_proof')
        return result


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        (OWN/'tests/work').mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=OWN/'tests/work')
        self.root = Path(self.tmp.name).resolve()
        self.ctx = bundle(); self.b = self.ctx.__enter__(); self.r = self.b.r
        T.fixture(self.root, self.b.s)
        T.insert(self.root, 'tasks.jsonl', T.task(self.b.s), T.START+timedelta(minutes=1))
        self.snap = T.snapshot(self.b, self.root)
        self.clock = lambda: T.END+timedelta(minutes=6)
        self.collector = lambda root, **kw: T.snapshot(self.b, root, now=kw['observed_at'])
        self.r.generate(self.root, end=T.END, now=T.END+timedelta(seconds=20), collector=self.collector)
        self.folder = self.r.directory(self.root, T.END)
        self.sender = Sender(self.r)
        first = self.r.deliver(self.root, sender=self.sender, now=self.clock)
        self.assertEqual(first['status'], 'SENT')
        self.sender.calls.clear()
        self.frozen = {str(p.relative_to(self.folder)): p.read_bytes() for p in
                       [self.folder/'seal.json', self.folder/'delivery.json', self.folder/'delivery_message.md',
                        self.folder/'revisions/0001.json', self.folder/'revisions/0001.md']}

    def tearDown(self):
        self.ctx.__exit__(None, None, None); self.tmp.cleanup()

    def request(self):
        self.r.generate(self.root, end=T.END, now=T.END+timedelta(minutes=7),
                        revise=True, collector=self.collector)
        raw = (self.folder/'revisions/0002.md').read_bytes()
        req = self.r.request_correction(self.root, end=T.END, revision=2,
                                        expected_md_sha256=self.r._sha(raw), now=self.clock())
        self.target = self.folder/'revision_delivery/0002'
        return req

    def drain(self, req=None):
        return self.r.deliver_corrections(self.root, sender=self.sender, now=self.clock,
                                          requested=req['request_id'] if req else None)

    def assert_frozen(self):
        for name, raw in self.frozen.items():
            self.assertEqual((self.folder/name).read_bytes(), raw, name)

    def test_exact_request_sent_dedup_restart_and_original_immutability(self):
        req = self.request()
        repeated = self.r.request_correction(self.root, end=T.END, revision=2,
            expected_md_sha256=req['message_sha256'], now=self.clock()+timedelta(hours=1))
        self.assertEqual(req, repeated)
        self.assertEqual(self.drain(req)[0]['status'], 'SENT')
        self.assertEqual(len(self.sender.calls), 1)
        self.assertEqual(self.sender.calls[0], (self.folder/'revisions/0002.md').read_bytes())
        with bundle() as restarted:
            rows = restarted.r.deliver_corrections(self.root, sender=self.sender,
                now=self.clock, requested=req['request_id'])
        self.assertEqual(rows[0]['status'], 'SENT'); self.assertEqual(len(self.sender.calls), 1)
        self.assertEqual(rows[0]['recipient_read'], 'UNKNOWN'); self.assert_frozen()

    def test_timestamp_chaff_no_material_queue(self):
        original = json.loads((self.folder/'revisions/0001.json').read_bytes())
        revised = self.r.generate(self.root, end=T.END, now=T.END+timedelta(hours=2),
            revise=True, collector=self.collector, if_changed=True)
        self.assertEqual(revised['revision'], 1)
        self.assertEqual(self.r.closed_fact_identity(original), self.r.closed_fact_identity(revised))
        self.assertFalse((self.folder/'revision_delivery').exists())

    def test_material_generation_queues_using_existing_owner(self):
        T.insert(self.root, 'results.jsonl', T.result(self.b.s), T.START+timedelta(hours=1))
        self.snap = T.snapshot(self.b, self.root)
        revised = self.r.generate(self.root, end=T.END, now=T.END+timedelta(minutes=7),
            revise=True, collector=self.collector, if_changed=True)
        self.assertEqual(revised['revision'], 2)
        req = json.loads((self.folder/'revision_delivery/0002/request.json').read_bytes())
        self.assertEqual(req['trigger'], 'MATERIAL_FACT_CORRECTION')
        self.assertNotEqual(req['closed_fact_sha256'], req['baseline_closed_fact_sha256'])
        self.assertEqual(self.drain(req)[0]['status'], 'SENT'); self.assert_frozen()

    def test_unknown_timeout_never_retries_or_reconciles_local_file(self):
        req = self.request(); self.sender.mode = 'timeout'
        self.assertEqual(self.drain(req)[0]['status'], 'UNKNOWN')
        self.sender.mode = 'success'
        self.assertEqual(self.drain(req)[0]['status'], 'UNKNOWN')
        terminal = (self.target/'terminal.json').read_bytes()
        out = self.r.reconcile_correction(self.root, end=T.END, revision=2, sender=self.sender)
        self.assertEqual(out['status'], 'BLOCKED_RECONCILIATION')
        self.assertFalse(out['local_file_is_channel_receipt'])
        self.assertEqual((self.target/'terminal.json').read_bytes(), terminal)
        self.assertEqual(len(self.sender.calls), 1); self.assert_frozen()

    def test_crash_after_durable_intent_restart_unknown(self):
        req = self.request(); self.sender.mode = 'crash'
        with self.assertRaises(SystemExit): self.drain(req)
        self.assertTrue((self.target/'intent.json').exists())
        self.assertFalse((self.target/'terminal.json').exists())
        with bundle() as restarted:
            rows = restarted.r.deliver_corrections(self.root, sender=self.sender, now=self.clock,
                                                  requested=req['request_id'])
        self.assertEqual(rows[0]['status'], 'UNKNOWN'); self.assertEqual(len(self.sender.calls), 1)

    def test_crash_after_provider_receipt_before_terminal_no_replay(self):
        req = self.request(); original = self.r._terminal
        with mock.patch.object(self.r, '_terminal', side_effect=SystemExit('synthetic publish crash')):
            with self.assertRaises(SystemExit): self.drain(req)
        self.assertTrue((self.target/'provider-response.json').exists())
        self.assertEqual(self.drain(req)[0]['status'], 'UNKNOWN')
        self.assertEqual(len(self.sender.calls), 1)

    def test_intent_fsync_failure_prevents_send(self):
        req = self.request()
        with mock.patch.object(self.r.os, 'fsync', side_effect=OSError('synthetic fsync')):
            with self.assertRaises(OSError): self.drain(req)
        self.assertFalse((self.target/'intent.json').exists()); self.assertEqual(self.sender.calls, [])

    def test_partial_receipt_not_sent(self):
        req = self.request(); self.sender.mode = 'partial'
        self.assertEqual(self.drain(req)[0]['status'], 'UNKNOWN'); self.assertEqual(len(self.sender.calls), 1)

    def test_last_message_id_without_single_body_proof_not_sent(self):
        req = self.request(); self.sender.mode = 'last_id_only'
        self.assertEqual(self.drain(req)[0]['status'], 'UNKNOWN')

    def test_destination_drift_refuses_before_intent(self):
        req = self.request(); self.sender.destination_identity = 'b'*64
        with self.assertRaisesRegex(ValueError, 'DESTINATION_BINDING'): self.drain(req)
        self.assertEqual(self.sender.calls, []); self.assertFalse((self.target/'intent.json').exists())

    def test_trigger_mutation_breaks_deterministic_request_binding(self):
        req = self.request(); req['trigger'] = 'MATERIAL_FACT_CORRECTION'
        (self.target/'request.json').write_bytes(self.r.json_bytes(req))
        with self.assertRaisesRegex(ValueError, 'REQUEST_TAMPER'): self.drain()
        self.assertEqual(self.sender.calls, [])

    def test_baseline_json_mutation_refused(self):
        self.request(); p = self.folder/'revisions/0001.json'
        p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError, 'BASELINE_BINDING'): self.drain()
        self.assertEqual(self.sender.calls, [])

    def test_retained_body_and_revision_json_tamper_refused(self):
        self.request(); p = self.target/'message.md'; raw = p.read_bytes(); p.write_bytes(raw+b'x')
        with self.assertRaisesRegex(ValueError, 'BODY_TAMPER'): self.drain()
        p.write_bytes(raw); p = self.folder/'revisions/0002.json'; p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError, 'REQUEST_TAMPER'): self.drain()
        self.assertEqual(self.sender.calls, [])

    def test_provider_receipt_tamper_refused_after_sent(self):
        req = self.request(); self.drain(req)
        p = self.target/'provider-response.json'; value = json.loads(p.read_bytes())
        value['message_id'] = 'different'; p.write_bytes(self.r.json_bytes(value))
        with self.assertRaisesRegex(ValueError, 'PROVIDER_RECEIPT_BINDING'): self.drain(req)
        self.assertEqual(len(self.sender.calls), 1)

    def test_same_delivery_lock_prevents_concurrent_send(self):
        req = self.request()
        with self.r.locked(self.folder/'delivery.lock'):
            self.assertEqual(self.drain(req)[0]['status'], 'ALREADY_OWNED')
        self.assertEqual(self.sender.calls, [])
        def nested(path):
            self.assertEqual(self.drain(req)[0]['status'], 'ALREADY_OWNED')
        self.sender.hook = nested
        self.assertEqual(self.drain(req)[0]['status'], 'SENT'); self.assertEqual(len(self.sender.calls), 1)

    def test_only_current_and_immediately_previous_not_archive(self):
        req = self.request()
        self.clock = lambda: T.END+timedelta(days=2, minutes=6)
        self.assertEqual(self.drain(req), []); self.assertEqual(self.sender.calls, [])
        self.clock = lambda: T.END+timedelta(days=1, minutes=6)
        self.assertEqual(self.drain(req)[0]['status'], 'SENT')

    def test_queue_entry_bound_prevents_any_send(self):
        self.request()
        for revision in range(3, 68):
            (self.folder/'revision_delivery'/f'{revision:04d}').mkdir()
        with self.assertRaisesRegex(ValueError, 'QUEUE_BOUND'): self.drain()
        self.assertEqual(self.sender.calls, [])

    def test_single_body_guard_exact_cap_registry_and_normalization(self):
        for count in (3483, 4000):
            proof = self.r._single_body_guard(('x'*count).encode(), 'x'*count, None)
            self.assertEqual(proof['native_chunks'], 1)
        with self.assertRaisesRegex(ValueError, 'NOT_TRUNCATED'):
            self.r._single_body_guard(b'x'*4001, 'x'*4001, None)
        with self.assertRaisesRegex(ValueError, 'NOT_TRUNCATED'):
            self.r._single_body_guard(b'x'*1001, 'x'*1001, 1000)
        with self.assertRaisesRegex(ValueError, 'TRANSFORMATION'):
            self.r._single_body_guard(b'original', 'changed', None)
        proof = self.r._single_body_guard(b' original\n', 'original', None)
        self.assertNotEqual(proof['source_sha256'], proof['payload_sha256'])

    def test_preflight_refusal_creates_no_intent_or_send(self):
        req = self.request()
        with mock.patch.object(self.sender, 'preflight', side_effect=ValueError('FULL_BODY_EXCEEDS_NATIVE_CAP_NOT_TRUNCATED')):
            rows = self.drain(req)
        self.assertEqual(rows[0]['status'], 'BLOCKED_PRE_SEND')
        self.assertFalse((self.target/'intent.json').exists()); self.assertEqual(self.sender.calls, [])

    def test_pinned_correction_independent_of_current_renderer(self):
        req = self.request()
        with mock.patch.object(self.r, 'render_markdown', return_value='new unrelated renderer'):
            self.assertEqual(self.drain(req)[0]['status'], 'SENT')

    def test_historical_readiness_requires_bound_bytes_not_arbitrary_pointer(self):
        with mock.patch.object(self.r, 'render_markdown', return_value='new unrelated renderer'):
            self.assertIsNotNone(self.r.read_ready(self.folder, T.END))
            p = self.folder/'revisions/0001.md'; p.write_bytes(b'arbitrary payload')
            pointer = json.loads((self.folder/'current.json').read_bytes())
            pointer['md']['sha256'] = self.r._sha(p.read_bytes())
            (self.folder/'current.json').write_bytes(self.r.json_bytes(pointer))
            self.assertIsNone(self.r.read_ready(self.folder, T.END))

    def test_actual_fetched_rev2_bytes_guard_and_initial_protocol_digest(self):
        source = BASE/'audit-report/remote/04_reports/operating_daily/qf-daily-20260914-bj0600'
        receipt = json.loads((source/'delivery.json').read_bytes())
        self.assertEqual((receipt['status'], receipt['revision']), ('SENT', 1))
        self.assertEqual(receipt['transport_receipt_sha256'], self.r.digest(receipt['transport_receipt']))
        raw = (source/'revisions/0002.md').read_bytes()
        self.assertEqual((len(raw), len(raw.decode())), (6133, 3483))
        self.assertEqual(self.r._sha(raw), '2013aaa62b1cdbc9f22debcddea60e8df1d12d03f702cc49d7bc8be0f7be356b')
        self.r._single_body_guard(raw, raw.decode().strip(), None)
        first = (source/'revisions/0001.md').read_bytes()
        self.assertEqual((len(first), len(first.decode())), (11960, 9452))
        with self.assertRaisesRegex(ValueError, 'NOT_TRUNCATED'):
            self.r._single_body_guard(first, first.decode().strip(), None)

    def test_native_observer_uses_original_chunk_loop_and_rejects_multiple(self):
        req = self.request(); raw = (self.target/'message.md').read_bytes()
        destination = self.r.digest({'platform':'qqbot', 'target':'qqbot:synthetic'})
        (self.target/'intent.json').write_bytes(self.r.json_bytes({'job_id': self.r.JOB_ID,
            'message_sha256': self.r._sha(raw), 'destination_identity': destination}))
        fetched = json.loads((BASE/'send-tool-code.json').read_bytes())
        tree = ast.parse(fetched['text'])
        node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == '_send_chunks')
        tool = types.ModuleType('tools.send_message_tool')
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<fetched native chunks>', 'exec'), tool.__dict__)
        calls = []; split = [False]; drift = [False]
        async def provider(chunk, last):
            calls.append(chunk)
            return {'success': True, 'message_id':'synthetic-native-id', 'recipient':'DO_NOT_RETAIN'}
        async def route(platform, config, chat_id, message, **kw):
            return await tool._send_chunks([message[:1], message[1:]] if split[0] else [message], provider)
        tool._send_to_platform = route; tool._platform_max_length = lambda platform: None
        def cmd_send(args):
            result = asyncio.run(tool._send_to_platform(types.SimpleNamespace(value='qqbot'), None,
                'wrong' if drift[0] else 'synthetic', Path(args.file).read_text().strip()))
            print(json.dumps(result)); raise SystemExit(0)
        command = types.ModuleType('hermes_cli.send_cmd'); command.cmd_send = cmd_send
        pkg = types.ModuleType('tools'); pkg.send_message_tool = tool
        cli = types.ModuleType('hermes_cli'); cli.send_cmd = command
        with mock.patch.dict(sys.modules, {'tools':pkg, 'tools.send_message_tool':tool,
                                          'hermes_cli':cli, 'hermes_cli.send_cmd':command}):
            for multiple, wrong, success in ((False, False, True), (True, False, False), (False, True, False)):
                split[0] = multiple; drift[0] = wrong; calls.clear()
                tool._send_to_platform = route
                exec(compile(ast.Module(body=[node], type_ignores=[]), '<fetched native chunks>', 'exec'), tool.__dict__)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.r._native_report_child(self.root, self.target/'message.md', 'qqbot:synthetic')
                result = json.loads(output.getvalue())
                self.assertEqual(result['success'], success)
                self.assertEqual(len(calls), int(success))
                self.assertNotIn('DO_NOT_RETAIN', output.getvalue())
                if success:
                    self.assertEqual(result['full_content_proof']['native_payload_calls'], 1)
                    self.assertEqual(result['full_content_proof']['recipient_read'], 'UNKNOWN')

    def test_isolated_inverse_restore_preserves_all_receipts_and_never_replays(self):
        req = self.request(); self.sender.mode = 'timeout'; self.drain(req)
        before = {str(p.relative_to(self.folder)): p.read_bytes() for p in self.folder.rglob('*') if p.is_file()}
        path = OWN/'preimage/10_scripts/operating_report.py'
        restored = types.ModuleType('restored_operating_report'); restored.__file__ = str(path)
        exec(compile(path.read_bytes(), str(path), 'exec'), restored.__dict__)
        with mock.patch.object(self.sender, '__call__', side_effect=AssertionError('no send')):
            self.assertEqual(restored.deliver(self.root, sender=self.sender, now=self.clock)['status'], 'SENT')
        self.assertEqual(len(self.sender.calls), 1)
        for name, raw in before.items(): self.assertEqual((self.folder/name).read_bytes(), raw)
        self.assertEqual(self.drain(req)[0]['status'], 'UNKNOWN')
        self.assertEqual(len(self.sender.calls), 1); self.assert_frozen()


if __name__ == '__main__':
    unittest.main(verbosity=2)
