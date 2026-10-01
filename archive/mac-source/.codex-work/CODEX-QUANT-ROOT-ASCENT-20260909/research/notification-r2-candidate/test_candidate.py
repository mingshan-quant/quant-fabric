#!/usr/bin/env python3
"""Offline source-executing adversarial tests, not independent acceptance."""
import ast
import contextlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import difflib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import ModuleType, SimpleNamespace
from typing import Any
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
DISPATCH = 'canonical_delivery_notification_dispatch.py'
REGISTRY = 'canonical_delivery_registry.py'
PINS = {
    DISPATCH: '78c3a5b796e7f9aa68dd5f727a759528e50340cfc589c9cf822d43675ad8f4b2',
    REGISTRY: '60bb74b00cbb574ef588708782092525a13961ce138512bb25cb2352d35ed0d8',
    'scheduler.py': '58f3ee95e068214fbc5f6f37c01eb10717009a7c00f552a75475ff42d5031692',
    'send_cmd.py': '67c53fa1e319a549cf1039a001ec644d2cfc40629dc81cf3c1b88c4211850c66',
    'send_message_tool.py': '06d32c055a2d83b0c30723be7bd0423a2717dddadfcfa1f1c0f27c5e1fa970a2',
}
REMOTE_DISPATCH_SHA = '5d066bbd75de158151e2a95f1edbb05306991f901dc0a7c39aa17812122a924f'
IDENTITY = '1' * 64
SUCCESSOR = '2' * 64
ROOT_SHA = 'a' * 64
SYNTHETIC_RECEIPT_SHA = 'b' * 64


def inside(path):
    if isinstance(path, int):
        return
    path = Path(os.fsdecode(path)).resolve()
    if not path.is_relative_to(HERE):
        raise RuntimeError('TEST_WRITE_OUTSIDE_EXCLUSIVE_SCOPE')


def audit(event, args):
    if event in {'subprocess.Popen', 'os.system', 'os.fork', 'os.posix_spawn',
                 'socket.__new__', 'socket.connect', 'socket.bind'}:
        raise RuntimeError('REAL_PROCESS_OR_NETWORK_FORBIDDEN')
    if event == 'open':
        path, mode, flags = args
        if (mode and any(char in mode for char in 'wax+')) or flags & (
            os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        ):
            inside(path)
        if not isinstance(path, int) and str(path).endswith(('.env', '.key')):
            raise RuntimeError('SECRET_FILE_READ_FORBIDDEN')
    if event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod'}:
        inside(args[0])
    if event == 'os.rename':
        inside(args[0]); inside(args[1])


def remove_fixture(path):
    inside(path)
    if path.is_dir() and not path.is_symlink():
        for child in path.iterdir():
            remove_fixture(child)
        path.rmdir()
    else:
        path.unlink()


def source(path):
    data = path.read_bytes()
    if path.parent == HERE / 'source' and hashlib.sha256(data).hexdigest() != PINS[path.name]:
        raise RuntimeError('SOURCE_REBASE_REQUIRED')
    return data.decode()


def functions(path, names, namespace):
    tree = ast.parse(source(path))
    nodes = [node for node in tree.body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in nodes} != set(names):
        raise RuntimeError('SOURCE_FUNCTION_CONTRACT_CHANGED')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), namespace)
    return namespace


class Crash(BaseException):
    pass


class Rig:
    def __init__(self, root, *, original=False):
        self.root = root
        root.mkdir(exist_ok=True)
        self.r = dict(json=json, hashlib=hashlib, fcntl=fcntl, os=os,
                      datetime=datetime, timezone=timezone, Path=Path, Any=Any,
                      ROOT=root, REPORTS=root / '04_reports',
                      LEDGER=root / '14_ledgers/registry.jsonl',
                      LOCK=root / '14_ledgers/registry.lock',
                      root_sha256=lambda: ROOT_SHA)
        reg_path = HERE / 'source' / REGISTRY
        tree = ast.parse(source(reg_path))
        constants = {'SCHEMA_VERSION', 'ACCEPTANCE_PROJECTION_FIELDS',
                     'CURRENT_DELIVERY_TASK_ID', 'PACKAGE_MANIFEST_SCHEMA',
                     'HISTORICAL_ATTACHMENT_MARKERS', 'MUTABLE_SNAPSHOT_VOLATILE_FIELDS'}
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name in constants:
                    value = node.value
                    self.r[name] = (frozenset(ast.literal_eval(value.args[0]))
                                    if isinstance(value, ast.Call) else ast.literal_eval(value))
        names = {'now_iso', 'stable_hash', 'sha256_file', 'read_json', 'read_jsonl',
                 'delivery_key', 'project', 'append_event', 'acknowledge_notification',
                 'valid_sha256', 'manifest_id', 'declared_root_sha256',
                 'prior_root_binding', 'manifest_identity', 'manifest_role', 'role_policy',
                 'mutable_snapshot_manifest', 'mutable_snapshot_semantic_hash',
                 'semantic_snapshot_value', 'discover_new', 'acceptance_projection_fields',
                 'stale_acceptance_rejection', 'acceptance_already_consumed'}
        functions(reg_path, names, self.r)
        self.r['manifest_paths'] = lambda: sorted(self.r['REPORTS'].glob('*manifest*.json'))
        self.sent = []
        self.outcome = SimpleNamespace(returncode=0, stdout='{"success":true}', stderr='')
        self.before_send = None
        self.d = dict(json=json, fcntl=fcntl, Path=Path, datetime=datetime, timezone=timezone,
                      os=SimpleNamespace(environ={}, getpid=os.getpid, replace=os.replace,
                                         open=os.open, close=os.close, fsync=os.fsync,
                                         O_RDONLY=os.O_RDONLY, SEEK_END=os.SEEK_END),
                      tempfile=SimpleNamespace(NamedTemporaryFile=lambda **kw:
                          tempfile.NamedTemporaryFile(dir=root, **kw)),
                      subprocess=SimpleNamespace(run=self.send, TimeoutExpired=subprocess.TimeoutExpired),
                      LOCK=root / 'dispatch.lock', RECEIPTS=root / 'receipts.jsonl',
                      RECEIPT_READ_BYTES=4 * 1024 * 1024, RECEIPT_READ_ROWS=10000,
                      REPORT=root / 'report.json', HERMES=root / 'INERT_HERMES',
                      HERMES_HOME=root / 'INERT_PROFILE', DEFAULT_TARGET='qqbot:synthetic',
                      refresh=self.refresh, acknowledge_notification=self.r['acknowledge_notification'])
        dispatch_path = HERE / ('source' if original else '') / DISPATCH
        names = {'now_iso', 'atomic_json', 'append_receipt', 'message_for', 'main'}
        if not original:
            names.update({'confirmed_identities', 'send_confirmed'})
        functions(dispatch_path, names, self.d)
        self.d['print'] = lambda *args, **kwargs: None

    def event(self, identity=IDENTITY, *, event_type='DISCOVERED_NEW_DELIVERY',
              status='NEW_UNREVIEWED', accepted=False, path='s1_manifest.json', **extra):
        row = dict(delivery_id='OFFLINE_SYNTHETIC_MISSION', delivery_identity=identity,
                   manifest_path=str(self.r['REPORTS'] / path), manifest_sha256='c' * 64,
                   active_root_sha256=ROOT_SHA, registry_role='CURRENT_FROZEN_DELIVERY',
                   event_type=event_type, status=status, canonical_accepted=accepted,
                   source='OFFLINE_SYNTHETIC_FIXTURE', **extra)
        self.append(row)
        return row

    def append(self, row):
        known = {r['event_id'] for r in self.rows()}
        self.r['append_event'](row, known_ids=known)

    def rows(self):
        return self.r['read_jsonl'](self.r['LEDGER'])

    def refresh(self):
        return self.r['project'](self.rows(), changed=0)

    def send(self, command, **kwargs):
        assert command[0] == str(self.root / 'INERT_HERMES')
        message = Path(command[command.index('--file') + 1]).read_text()
        self.sent.append(message)
        if self.before_send:
            self.before_send()
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome

    def run(self):
        return self.d['main']()

    def report(self):
        return json.loads(self.d['REPORT'].read_text())

    def receipts(self):
        return self.r['read_jsonl'](self.d['RECEIPTS'])

    def archive(self, identity=IDENTITY, **extra):
        row = dict(schema_version='canonical_delivery_notification_dispatch_v2',
                   status='DELIVERY_SEND_CONFIRMED', send_confirmed=True,
                   target='qqbot:synthetic', delivery_identities=[identity])
        row.update(extra)
        self.d['append_receipt'](row)


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='.offline-', dir=HERE))
        self.n = 0

    def tearDown(self):
        remove_fixture(self.root)

    def rig(self, **kwargs):
        self.n += 1
        return Rig(self.root / str(self.n), **kwargs)

    def test_source_pins_and_syntax(self):
        for name in PINS:
            ast.parse(source(HERE / 'source' / name))
        ast.parse(source(HERE / DISPATCH))

    def test_baseline_skipped_exit_zero_falsely_acks(self):
        g = {'json':json, 'sys':sys, '_SUCCESS_EXIT':0, '_FAILURE_EXIT':1}
        functions(HERE / 'source/send_cmd.py', {'_emit_result'}, g)
        env = {'HERMES_CRON_AUTO_DELIVER_PLATFORM':'qqbot',
               'HERMES_CRON_AUTO_DELIVER_CHAT_ID':'synthetic'}
        context = ModuleType('gateway.session_context')
        context.get_session_env = lambda key, default: env.get(key, default)
        functions(HERE / 'source/send_message_tool.py', {'_maybe_skip_cron_duplicate_send'}, g)
        with patch.dict(sys.modules, {'gateway':ModuleType('gateway'), 'gateway.session_context':context}):
            skipped = g['_maybe_skip_cron_duplicate_send']('qqbot', 'synthetic', None)
        self.assertTrue(skipped['skipped'])
        payload = json.dumps(skipped)
        with contextlib.redirect_stdout(io.StringIO()):
            code = g['_emit_result'](payload, json_mode=True, quiet=False)
        self.assertEqual(code, 0)
        r = self.rig(original=True)
        r.event(); r.outcome = SimpleNamespace(returncode=code, stdout=payload, stderr='')
        self.assertEqual(r.run(), 0)
        self.assertEqual(r.refresh()['notified_delivery_identities'], [IDENTITY])
        self.assertEqual(r.refresh()['canonical_accepted_count'], 0)

    def test_confirmation_shape_matrix(self):
        r = self.rig()
        for payload in ({'success':True, 'skipped':True}, {'success':'true'},
                        {'success':1}, {'success':False}, {'success':True,'error':'failure'},
                        [], None, {}, {'skipped':True}):
            with self.subTest(payload=payload):
                self.assertFalse(r.d['send_confirmed'](SimpleNamespace(returncode=0, stdout=json.dumps(payload))))
        self.assertFalse(r.d['send_confirmed'](SimpleNamespace(returncode=0, stdout='broken')))
        self.assertFalse(r.d['send_confirmed'](SimpleNamespace(returncode=1, stdout='{"success":true}')))
        self.assertTrue(r.d['send_confirmed'](SimpleNamespace(returncode=0, stdout='{"success":true,"message_id":"fixture"}')))

    def test_candidate_skipped_does_not_ack(self):
        r = self.rig(); r.event()
        r.outcome = SimpleNamespace(returncode=0, stdout='{"success":true,"skipped":true}', stderr='')
        self.assertEqual(r.run(), 1)
        self.assertEqual(r.refresh()['pending_notification_count'], 1)
        self.assertEqual(r.refresh()['notified_delivery_identities'], [])

    def test_failed_send_retries_then_success_dedups(self):
        r = self.rig(); r.event()
        r.outcome.returncode = 1
        self.assertEqual(r.run(), 1)
        self.assertEqual(r.refresh()['pending_notification_count'], 1)
        r.outcome.returncode = 0
        self.assertEqual(r.run(), 0)
        self.assertEqual(r.run(), 0)
        self.assertEqual(len(r.sent), 2)
        self.assertEqual(r.refresh()['new_unreviewed_count'], 1)

    def test_timeout_is_unknown_no_ack_no_raw_output(self):
        r = self.rig(); r.event()
        r.outcome = subprocess.TimeoutExpired('INERT', 120, output='SECRET_SENTINEL', stderr='SECRET_SENTINEL')
        self.assertEqual(r.run(), 1)
        self.assertIsNone(r.report()['notification_sent'])
        self.assertEqual(r.report()['send_error_type'], 'TimeoutExpired')
        self.assertNotIn('SECRET_SENTINEL', r.d['RECEIPTS'].read_text())
        self.assertEqual(r.refresh()['notified_delivery_identities'], [])
        self.assertEqual(list(r.root.glob('canonical-delivery-*')), [])

    def test_oserror_no_ack(self):
        r = self.rig(); r.event(); r.outcome = FileNotFoundError('SENSITIVE_PATH_SENTINEL')
        self.assertEqual(r.run(), 1)
        self.assertEqual(r.report()['send_error_type'], 'FileNotFoundError')
        self.assertNotIn('SENSITIVE_PATH_SENTINEL', r.d['RECEIPTS'].read_text())

    def test_raw_backend_output_not_archived(self):
        r = self.rig(); r.event()
        r.outcome = SimpleNamespace(returncode=1, stdout='SECRET_SENTINEL', stderr='SECRET_SENTINEL')
        r.run()
        self.assertNotIn('SECRET_SENTINEL', r.d['RECEIPTS'].read_text() + r.d['REPORT'].read_text())

    def test_baseline_restart_after_send_before_ack_duplicates(self):
        r = self.rig(original=True); r.event()
        ack = r.d['acknowledge_notification']
        r.d['acknowledge_notification'] = lambda value: (_ for _ in ()).throw(Crash())
        with self.assertRaises(Crash): r.run()
        self.assertEqual(r.receipts(), [])
        r.d['acknowledge_notification'] = ack
        r.run()
        self.assertEqual(len(r.sent), 2)

    def test_restart_after_confirmed_receipt_reconciles_without_resend(self):
        r = self.rig(); r.event()
        ack = r.d['acknowledge_notification']
        r.d['acknowledge_notification'] = lambda value: (_ for _ in ()).throw(Crash())
        with self.assertRaises(Crash): r.run()
        self.assertEqual(r.receipts()[0]['status'], 'DELIVERY_SEND_CONFIRMED')
        restarted = Rig(r.root)
        self.assertEqual(restarted.run(), 0)
        self.assertEqual(len(r.sent), 1)
        self.assertEqual(restarted.sent, [])
        self.assertEqual(restarted.report()['status'], 'NOTIFICATION_ACK_RECOVERED_AND_VERIFIED')
        self.assertFalse(restarted.report()['notification_sent'])

    def test_final_report_crash_after_ack_does_not_resend(self):
        r = self.rig(); r.event()
        r.d['atomic_json'] = lambda *args: (_ for _ in ()).throw(Crash())
        with self.assertRaises(Crash): r.run()
        restarted = Rig(r.root)
        self.assertEqual(restarted.run(), 0)
        self.assertEqual(restarted.sent, [])
        self.assertEqual(restarted.refresh()['notified_delivery_identities'], [IDENTITY])

    def test_missing_identity_preflight_no_send(self):
        r = self.rig()
        r.d['refresh'] = lambda: {'pending_notifications':[{}]}
        with self.assertRaisesRegex(ValueError, 'invalid_pending_identity'): r.run()
        self.assertEqual(r.sent, [])

    def test_ambiguous_network_before_receipt_still_can_duplicate(self):
        r = self.rig(); r.event()
        append = r.d['append_receipt']
        r.d['append_receipt'] = lambda row: (_ for _ in ()).throw(Crash())
        with self.assertRaises(Crash): r.run()
        self.assertEqual(r.refresh()['notified_delivery_identities'], [])
        r.d['append_receipt'] = append
        r.run()
        self.assertEqual(len(r.sent), 2)

    def test_archive_failure_never_acks(self):
        r = self.rig(); r.event()
        r.d['append_receipt'] = lambda row: (_ for _ in ()).throw(OSError('disk full'))
        with self.assertRaises(OSError): r.run()
        self.assertEqual(r.refresh()['notified_delivery_identities'], [])

    def test_ack_exception_is_archived_and_recoverable(self):
        r = self.rig(); r.event(); ack = r.d['acknowledge_notification']
        r.d['acknowledge_notification'] = lambda value: (_ for _ in ()).throw(ValueError('fixture'))
        self.assertEqual(r.run(), 1)
        self.assertEqual(r.report()['ack_error_type'], 'ValueError')
        self.assertIsNone(r.report()['pending_count_after'])
        self.assertIsNone(r.report()['canonical_accepted_count_after'])
        r.d['acknowledge_notification'] = ack
        self.assertEqual(r.run(), 0)
        self.assertEqual(len(r.sent), 1)

    def test_partial_batch_ack_recovery_does_not_resend_batch(self):
        r = self.rig(); r.event(); r.event(SUCCESSOR, path='s2_manifest.json')
        ack = r.d['acknowledge_notification']
        def partial(value):
            if value == SUCCESSOR: raise Crash()
            return ack(value)
        r.d['acknowledge_notification'] = partial
        with self.assertRaises(Crash): r.run()
        self.assertEqual(r.refresh()['notified_delivery_identities'], [IDENTITY])
        r.d['acknowledge_notification'] = ack
        r.run()
        self.assertEqual(len(r.sent), 1)
        self.assertEqual(r.refresh()['notified_delivery_identities'], [IDENTITY, SUCCESSOR])

    def test_successor_is_not_suppressed_by_old_receipt_or_ack(self):
        r = self.rig(); r.event(); r.run()
        r.event(SUCCESSOR, event_type='DELIVERY_MANIFEST_MUTATION')
        r.run()
        self.assertEqual(len(r.sent), 2)
        self.assertIn(SUCCESSOR, r.sent[-1])

    def test_legacy_receipt_is_not_trusted_for_recovery(self):
        r = self.rig(); r.event()
        r.archive(schema_version='canonical_delivery_notification_dispatch_v1',
                  status='NOTIFICATION_SENT_AND_ACK_VERIFIED')
        r.run(); self.assertEqual(len(r.sent), 1)

    def test_different_target_receipt_is_not_reused(self):
        r = self.rig(); r.event(); r.archive(target='qqbot:other-synthetic')
        r.run(); self.assertEqual(len(r.sent), 1)

    def test_false_confirmation_receipt_is_not_reused(self):
        r = self.rig(); r.event(); r.archive(send_confirmed=False)
        r.run(); self.assertEqual(len(r.sent), 1)

    def test_truncated_final_journal_does_not_block_future_pending_or_merge_append(self):
        r = self.rig(); r.event(); r.d['RECEIPTS'].write_text('{partial')
        self.assertEqual(r.run(), 0)
        self.assertEqual(len(r.sent), 1)
        self.assertTrue(r.report()['receipt_history']['truncated_final_row'])
        self.assertTrue(r.report()['receipt_history']['dedup_evidence_incomplete'])
        self.assertTrue(r.d['RECEIPTS'].read_bytes().startswith(b'{partial\n{'))
        diagnostics = {}
        self.assertEqual(r.d['confirmed_identities']('qqbot:synthetic', diagnostics), {IDENTITY})
        self.assertEqual(diagnostics['malformed_rows'], 1)
        r.event(SUCCESSOR, event_type='DELIVERY_MANIFEST_MUTATION')
        self.assertEqual(r.run(), 0)
        self.assertEqual(len(r.sent), 2)

    def test_malformed_historical_row_retains_valid_later_confirmation(self):
        r = self.rig(); r.event(); r.d['RECEIPTS'].write_bytes(b'bad historical row\n')
        r.archive()
        self.assertEqual(r.run(), 0)
        self.assertEqual(r.sent, [])
        self.assertEqual(r.report()['receipt_history']['malformed_rows'], 1)
        self.assertTrue(r.report()['receipt_history']['dedup_evidence_incomplete'])

    def test_invalid_confirmation_id_cannot_generate_ack_without_send(self):
        r = self.rig(); r.event(); r.archive(delivery_identities='not-a-list')
        r.outcome.returncode = 1
        self.assertEqual(r.run(), 1)
        self.assertEqual(len(r.sent), 1)
        self.assertEqual(r.refresh()['notified_delivery_identities'], [])
        self.assertEqual(r.report()['receipt_history']['malformed_rows'], 1)

    def test_receipt_byte_and_row_bounds_qualify_lost_dedup_evidence(self):
        r = self.rig(); r.event(); r.archive()
        for i in range(20):
            r.d['append_receipt']({'status':'UNRELATED_SYNTHETIC', 'i':i})
        r.d['RECEIPT_READ_BYTES'] = 250
        r.d['RECEIPT_READ_ROWS'] = 3
        self.assertEqual(r.run(), 0)
        history = r.report()['receipt_history']
        self.assertLessEqual(history['bytes_scanned'], 250)
        self.assertLessEqual(history['rows_scanned'], 3)
        self.assertTrue(history['bounded_tail'])
        self.assertTrue(history['dedup_evidence_incomplete'])
        self.assertEqual(len(r.sent), 1)  # Older proof is outside the bound: resend is explicit.

    def test_valid_confirmation_before_truncated_tail_recovers_without_send(self):
        r = self.rig(); r.event(); r.archive()
        with r.d['RECEIPTS'].open('ab') as handle: handle.write(b'{"incomplete":')
        self.assertEqual(r.run(), 0)
        self.assertEqual(r.sent, [])
        self.assertTrue(r.report()['receipt_history']['truncated_final_row'])

    def test_native_cli_success_json_has_top_level_boolean(self):
        g = {'json':json, 'sys':sys, '_SUCCESS_EXIT':0, '_FAILURE_EXIT':1}
        functions(HERE / 'source/send_cmd.py', {'_emit_result'}, g)
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = g['_emit_result']('{"success":true,"message_id":"synthetic"}', json_mode=True, quiet=False)
        self.assertIs(json.loads(stream.getvalue())['success'], True)
        r = self.rig(); r.event()
        r.outcome = SimpleNamespace(returncode=code, stdout=stream.getvalue(), stderr='')
        self.assertEqual(r.run(), 0)

    def test_pending_projection_disappearance_is_not_ack_proof(self):
        for original in (True, False):
            r = self.rig(original=original); r.event()
            r.d['acknowledge_notification'] = lambda value: False
            def change_projection():
                r.event(status='HISTORICAL_FROZEN_DELIVERY', event_type='DELIVERY_ROLE_RECLASSIFIED')
            r.before_send = change_projection
            self.assertEqual(r.run(), 0 if original else 1)
            self.assertEqual(r.refresh()['notified_delivery_identities'], [])
            self.assertEqual(r.report()['verification_passed'], original)

    def test_real_ack_replay_is_idempotent(self):
        r = self.rig(); r.event()
        self.assertTrue(r.r['acknowledge_notification'](IDENTITY))
        self.assertFalse(r.r['acknowledge_notification'](IDENTITY))
        self.assertEqual(sum(row['event_type'] == 'DELIVERY_NOTIFICATION_ACK' for row in r.rows()), 1)

    def test_unknown_identity_rejected(self):
        r = self.rig()
        for identity in ('', 'registry', SUCCESSOR):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                r.r['acknowledge_notification'](identity)

    def test_historical_only_cannot_be_acked(self):
        r = self.rig(); r.event(event_type='HISTORICAL_MANIFEST_DISCOVERED', status='HISTORICAL_FROZEN_DELIVERY')
        with self.assertRaises(ValueError): r.r['acknowledge_notification'](IDENTITY)

    def test_real_discover_role_transition_is_unackable_candidate_prevents_resend(self):
        for original in (True, False):
            r = self.rig(original=original)
            p = r.r['REPORTS'] / 'transition_manifest.json'; p.parent.mkdir()
            payload = dict(manifest_id='OFFLINE_SYNTHETIC_MISSION', active_root_sha256=ROOT_SHA,
                           immutable_delivery_manifest=True, registry_role='HISTORICAL_FROZEN_DELIVERY')
            p.write_text(json.dumps(payload))
            r.r['discover_new'](set(), [])
            payload['registry_role'] = 'CURRENT_FROZEN_DELIVERY'; p.write_text(json.dumps(payload))
            rows = r.rows(); r.r['discover_new']({row['event_id'] for row in rows}, rows)
            row = r.refresh()['pending_notifications'][0]
            self.assertEqual(row['event_type'], 'DELIVERY_ROLE_RECLASSIFIED')
            if original:
                with self.assertRaisesRegex(ValueError, 'unknown_delivery_identity'):
                    r.run()
                self.assertEqual(len(r.sent), 1)
            else:
                self.assertEqual(r.run(), 1)
                self.assertEqual(r.run(), 1)
                self.assertEqual(len(r.sent), 1)
                self.assertEqual(r.report()['status'], 'DELIVERY_NOTIFICATION_ACK_FAILED')
                self.assertEqual(r.refresh()['pending_notification_count'], 1)
                self.assertEqual(r.refresh()['new_unreviewed_count'], 1)
                self.assertEqual(r.refresh()['canonical_accepted_count'], 0)

    def test_projected_correction_without_discovery_ack_is_rejected_not_repaired(self):
        for event in ('DELIVERY_ROLE_RECLASSIFIED', 'ACTIVE_ROOT_REBIND_ARTIFACT_CORRECTION',
                      'STALE_ACCEPTANCE_PROJECTION_CORRECTION', 'DELIVERY_SUPERSEDE_LINK_CORRECTION',
                      'SUPERSEDE_CONTRACT_REJECTED', 'ACCEPTANCE_CONTRACT_REJECTED'):
            with self.subTest(event=event):
                r = self.rig()
                r.event(event_type=event, status='IDENTITY_MISMATCH' if 'REJECTED' in event else 'NEW_UNREVIEWED')
                self.assertEqual(r.refresh()['pending_notification_count'], 1)
                with self.assertRaisesRegex(ValueError, 'unknown_delivery_identity'):
                    r.r['acknowledge_notification'](IDENTITY)
                self.assertEqual(r.refresh()['canonical_accepted_count'], 0)

    def test_accepted_correction_not_notification_candidate(self):
        r = self.rig()
        r.event(event_type='CANONICAL_ACCEPTANCE_PROJECTION_CORRECTION',
                status='CANONICAL_ACCEPTED', accepted=True,
                acceptance_evidence_sha256=SYNTHETIC_RECEIPT_SHA)
        self.assertEqual(r.refresh()['pending_notification_count'], 0)
        self.assertEqual(r.run(), 0); self.assertEqual(r.sent, [])

    def test_same_identity_correction_does_not_realert_after_ack(self):
        r = self.rig(); r.event(); r.run()
        r.event(event_type='STALE_ACCEPTANCE_PROJECTION_CORRECTION')
        r.run(); self.assertEqual(len(r.sent), 1)
        self.assertEqual(r.refresh()['new_unreviewed_count'], 1)

    def test_ack_is_not_acceptance_and_preserves_existing_exact_receipt(self):
        r = self.rig(); r.event()
        r.event(event_type='CANONICAL_ACCEPTED', status='CANONICAL_ACCEPTED', accepted=True,
                acceptance_evidence_sha256=SYNTHETIC_RECEIPT_SHA,
                acceptance_evidence_path=str(r.root / 'SYNTHETIC_RECEIPT.json'))
        r.r['acknowledge_notification'](IDENTITY)
        row = r.refresh()['deliveries'][0]
        self.assertEqual(row['status'], 'CANONICAL_ACCEPTED')
        self.assertEqual(row['acceptance_evidence_sha256'], SYNTHETIC_RECEIPT_SHA)
        r.event(SUCCESSOR, event_type='DELIVERY_MANIFEST_MUTATION')
        row = r.refresh()['deliveries'][0]
        self.assertEqual(row['status'], 'NEW_UNREVIEWED')
        self.assertFalse(row['canonical_accepted'])

    def test_acceptance_consumption_replay_binds_identity_and_evidence_hash(self):
        r = self.rig()
        accepted = r.event(event_type='CANONICAL_ACCEPTED', status='CANONICAL_ACCEPTED', accepted=True,
                           acceptance_evidence_sha256=SYNTHETIC_RECEIPT_SHA)
        f = r.r['acceptance_already_consumed']
        self.assertTrue(f({'delivery_identity':IDENTITY}, SYNTHETIC_RECEIPT_SHA, [accepted]))
        self.assertFalse(f({'delivery_identity':SUCCESSOR}, SYNTHETIC_RECEIPT_SHA, [accepted]))
        self.assertFalse(f({'delivery_identity':IDENTITY}, 'd' * 64, [accepted]))
        self.assertFalse(f({'delivery_identity':IDENTITY}, SYNTHETIC_RECEIPT_SHA,
                           [{**accepted, 'event_type':'DELIVERY_NOTIFICATION_ACK'}]))

    def test_receipt_recovery_does_not_become_second_queue(self):
        r = self.rig(); r.archive()
        self.assertEqual(r.run(), 0)
        self.assertEqual(r.rows(), []); self.assertEqual(r.sent, [])

    def test_same_identity_duplicate_paths_batched_once(self):
        r = self.rig(); r.event(); r.event(path='other_manifest.json', source_marker='other')
        # Event dedup excludes paths; inject a distinct source event for the same identity.
        row = {**r.rows()[0], 'manifest_path':str(r.r['REPORTS'] / 'other_manifest.json'), 'source':'other'}
        r.append(row)
        self.assertEqual(r.run(), 0)
        self.assertEqual(r.sent[0].count(IDENTITY), 1)
        self.assertEqual(r.report()['ack_count'], 1)

    def test_concurrent_dispatchers_share_existing_file_lock(self):
        r = self.rig(); r.event()
        r.before_send = lambda: time.sleep(0.03)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: r.run(), range(2)))
        self.assertEqual(outcomes, [0, 0]); self.assertEqual(len(r.sent), 1)

    def test_no_pending_does_not_send_or_append_tick_archive(self):
        r = self.rig(); r.run(); r.run()
        self.assertEqual(r.sent, []); self.assertEqual(r.receipts(), [])
        self.assertEqual(r.report()['status'], 'NO_PENDING_NOTIFICATION')

    def test_native_preack_failure_source_boundary(self):
        s = source(HERE / 'source/scheduler.py'); tree = ast.parse(s)
        defs = {n.name:n for n in tree.body if isinstance(n, ast.FunctionDef)}
        launch = ast.get_source_segment(s, defs['_launch_external_cron_worker'])
        worker = ast.get_source_segment(s, defs['_run_external_worker_payload'])
        self.assertIn('stdout=subprocess.DEVNULL', launch)
        self.assertIn('stderr=subprocess.DEVNULL', launch)
        self.assertIn('cron external worker exited before ownership acknowledgement', launch)
        self.assertLess(worker.index('adopt_claimed_execution(execution_id)'), worker.index('json.dump({"pid"'))
        self.assertLess(worker.index('os.fsync(ack_file.fileno())'), worker.index('return run_one_job('))
        self.assertIn('never fall back', launch.lower())

    def test_no_signer_or_evaluator_added_to_candidate(self):
        s = source(HERE / DISPATCH)
        for token in ('hub_canonical_accept', 'run_agent', 'consume_acceptances', 'create_task'):
            self.assertNotIn(token, s)
        source(HERE / 'source' / REGISTRY)
        self.assertFalse((HERE / REGISTRY).exists())


def bundle():
    patches = []
    pins = {}
    for name in (DISPATCH,):
        before = source(HERE / 'source' / name)
        after = source(HERE / name)
        remote = ('09_configs/hermes/scripts/' if name == DISPATCH else '10_scripts/') + name
        patches.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                       fromfile='a/' + remote, tofile='b/' + remote))
        pins[name] = dict(remote_preimage_sha256=REMOTE_DISPATCH_SHA if name == DISPATCH else PINS[name],
                          captured_preimage_sha256=PINS[name],
                          local_candidate_sha256=hashlib.sha256(after.encode()).hexdigest(),
                          recipient_redacted=name == DISPATCH)
    patch = ''.join(patches)
    assert 'REDACTED_RECIPIENT' not in patch
    (HERE / 'candidate.patch').write_text(patch)
    (HERE / 'patch_pins.json').write_text(json.dumps(dict(
        status='BUILDER_CANDIDATE_NOT_DEPLOYED_NOT_ACCEPTED', sources=pins,
        patch_sha256=hashlib.sha256(patch.encode()).hexdigest(),
        live_source_required_to_apply=True, use_redacted_full_file_for_deployment=False), indent=2) + '\n')


if __name__ == '__main__':
    sys.addaudithook(audit)
    for fixture in HERE.glob('.offline-*'):
        remove_fixture(fixture)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CandidateTests)
    names = [test.id() for test in suite]
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    bundle()
    report = dict(status='PASS' if result.wasSuccessful() else 'FAIL', tests_run=result.testsRun,
                  failures=len(result.failures), errors=len(result.errors), tests=names,
                  source_pins=PINS, real_network_calls=0, real_subprocess_calls=0,
                  hub_writes=0, canonical_writes=0, independent_acceptance=False,
                  fixture_scope='LOCAL_SYNTHETIC_ONLY',
                  test_source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (HERE / 'test_results.json').write_text(json.dumps(report, indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
