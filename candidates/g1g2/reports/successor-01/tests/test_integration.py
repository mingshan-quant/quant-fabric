import ast
import copy
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import operating_report as operating
import reporting_snapshot as snapshot
import reporting_dimensions
import report_render_context as context
from support import (BASE, FRESH, HISTORY, PROOF, LocalCase, annotation_sources, forbid_render_io,
                     freeze, history_copy, load, point_to, publish_fixture, raw_json,
                     real_report, rehash, sha, source_path, write)


class FrozenReportTests(LocalCase):
    def test_actual_runtime_proof_binds_exact_source_and_report(self):
        proof = load(PROOF / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/report-runtime-proof-r1.json')
        self.assertIs(proof['read_ready_original'], False)
        self.assertIs(proof['read_ready_only_publication_line_pinned'], True)
        self.assertEqual(proof['script_sha256'], sha((FRESH / '10_scripts/operating_report.py').read_bytes()))
        self.assertEqual(proof['report_pointer'], load(HISTORY / 'current.json'))
        for kind in ('json', 'md'):
            item = proof['report_pointer'][kind]
            self.assertEqual(item['sha256'], sha((HISTORY / item['path']).read_bytes()))
        changes = [s for s in proof['diff'] if s.startswith(('+', '-')) and not s.startswith(('+++', '---'))]
        self.assertEqual(len(changes), 2)
        self.assertIn('1.4', changes[0])
        self.assertIn('1.9', changes[1])

    def test_imports_are_actual_fresh_dependencies_not_stubs(self):
        self.assertEqual(Path(snapshot.__file__).resolve(), PROOF / '10_scripts/reporting_snapshot.py')
        self.assertEqual(Path(reporting_dimensions.__file__).resolve(), FRESH / '10_scripts/reporting_dimensions.py')
        self.assertIs(operating.collect_snapshot, snapshot.collect_snapshot)
        self.assertIs(operating.json_bytes, snapshot.json_bytes)

    def test_frozen_real_report_is_byte_identical_after_time_and_sources_change(self):
        report = freeze(self.root)
        before = operating.render_markdown(report)
        for key in context.SOURCE_PATHS:
            write(source_path(self.root, key), b'{MUTATED_AND_NOT_JSON')
        with forbid_render_io(operating, snapshot):
            after = operating.render_markdown(json.loads(snapshot.json_bytes(report)))
        self.assertEqual(after, before)
        self.assertEqual(sha(after.encode()), sha(before.encode()))

    def test_all_existing_real_md_lines_except_annotation_marker_preserved(self):
        report = freeze(self.root)
        rendered = operating.render_markdown(report).splitlines()
        # Annotation inputs are synthetic; only matching displayed values are asserted.
        original = (HISTORY / 'revisions/0002.md').read_text().splitlines()
        new_lines = [line for line in rendered if '\u663e\u793a\u6ce8\u8bb0' not in line]
        self.assertEqual(new_lines, original)
        self.assertLessEqual(len(operating.render_markdown(report)), 3900)

    def test_freeze_changes_no_economic_or_original_report_fields(self):
        original = copy.deepcopy(self.report)
        report = freeze(self.root)
        self.assertEqual({k: v for k, v in report.items() if k != 'render_context'}, original)
        self.assertEqual(operating.closed_fact_identity(report), operating.closed_fact_identity(original))
        before = operating.closed_fact_identity(report)
        write(source_path(self.root, 'pending'), {'count': 100, 'bytes': 99999})
        revised_display = freeze(self.root)
        self.assertEqual(operating.closed_fact_identity(revised_display), before)
        for field in ('metrics', 'seven_dimensions', 'changes', 'corrections', 'account_trades', 'formal_acceptance'):
            self.assertEqual(report[field], revised_display[field])

    def test_full_path_and_compact_path_do_not_read_files_or_clock(self):
        # A short-mode branch probe only; it is not a reconstruction of historical facts.
        report = freeze(self.root)
        report.pop('seven_dimensions')
        report['current_state']['research_supply'] = {}
        with patch.object(operating, '_compact_operating_markdown', side_effect=AssertionError('UNEXPECTED_COMPACT')):
            with forbid_render_io(operating, snapshot):
                body = operating.render_markdown(report)
        self.assertIn('1.4', body)
        real = freeze(self.root)
        with forbid_render_io(operating, snapshot):
            body = operating._compact_operating_markdown(real)
        self.assertIn('1.4', body)

    def test_note_display_limit_does_not_lose_frozen_full_note(self):
        note = '\u6ce8\u8bb0' * 1000
        write(source_path(self.root, 'dispositions'), {
            'schema': 'development_result_dispositions_v1', 'entries': {'test-task': {'note': note}}})
        report = freeze(self.root)
        notes = operating._result_dispositions(report)
        self.assertEqual(notes['test-task']['note'], note)
        display = operating._disposition_lines(notes, 'test-task', operating._text)
        self.assertNotIn(note, display[0])
        self.assertIn(note[:170], display[0])

    def test_legacy_render_is_pure_and_explicitly_unbound(self):
        with forbid_render_io(operating, snapshot):
            body = operating.render_markdown(self.report)
        self.assertIn('UNBOUND_DISPLAY', body)
        self.assertNotIn('1.4', body)
        self.assertEqual(self.report, real_report())

    def test_invalid_context_raises_instead_of_unknown_fallback(self):
        report = freeze(self.root)
        report['render_context']['sha256'] = '0' * 64
        with self.assertRaisesRegex(context.RenderContextError, 'HASH_MISMATCH'):
            operating.render_markdown(report)

    def test_fresh_revision_two_remains_not_ready_no_custody_invented(self):
        self.assertIsNone(operating.read_ready(HISTORY, self.report['window']['end']))
        self.assertFalse((HISTORY / 'revision_delivery').exists())

    def test_real_revision_one_original_delivery_custody_still_works(self):
        folder = history_copy(self.root)
        point_to(folder, 1)
        ready = operating.read_ready(folder, self.report['window']['end'])
        self.assertIsNotNone(ready)
        self.assertEqual(ready[1], (HISTORY / 'delivery_message.md').read_bytes())
        self.assertEqual(ready[0], real_report(1))

    def test_legacy_equal_rerender_without_custody_does_not_waive_checks(self):
        folder = history_copy(self.root)
        stored = (folder / 'revisions/0002.md').read_text()
        with patch.object(operating, 'render_markdown', return_value=stored):
            self.assertIsNone(operating.read_ready(folder, self.report['window']['end']))

    def test_real_original_custody_rejects_hash_body_seal_identity_mutation(self):
        for mutation in ('body', 'seal', 'identity', 'receipt_hash', 'delivered_body'):
            root = self.root / mutation
            folder = history_copy(root)
            point_to(folder, 1)
            if mutation == 'body':
                write(folder / 'revisions/0001.md', b'changed')
                point_to(folder, 1)
            elif mutation == 'seal':
                sealed = load(folder / 'seal.json')
                sealed['sealed_at'] = '2020-01-01T00:00:00Z'
                write(folder / 'seal.json', sealed)
            elif mutation == 'identity':
                pointer = load(folder / 'current.json')
                pointer['source_identity'] = 'wrong'
                write(folder / 'current.json', pointer)
            elif mutation == 'receipt_hash':
                receipt = load(folder / 'delivery.json')
                receipt['artifact']['json_sha256'] = '0' * 64
                write(folder / 'delivery.json', receipt)
            else:
                write(folder / 'delivery_message.md', b'wrong body')
            with self.subTest(mutation=mutation):
                self.assertIsNone(operating.read_ready(folder, self.report['window']['end']))

    def test_new_context_readiness_does_not_need_or_forge_delivery(self):
        report = freeze(self.root)
        folder = publish_fixture(self.root, report, operating)
        self.assertIsNotNone(operating.read_ready(folder, report['window']['end']))
        self.assertFalse((folder / 'delivery.json').exists())
        self.assertFalse((folder / 'revision_delivery').exists())

    def test_bad_new_context_or_body_cannot_fall_back_to_custody(self):
        for mutation in ('context_hash', 'body'):
            root = self.root / mutation
            annotation_sources(root, self.report)
            report = freeze(root)
            folder = publish_fixture(root, report, operating)
            if mutation == 'context_hash':
                report['render_context']['sha256'] = '0' * 64
                write(folder / 'revisions/0002.json', report)
            else:
                write(folder / 'revisions/0002.md', b'nonmatching render')
            point_to(folder, 2)
            with self.subTest(mutation=mutation), patch.object(operating, '_correction_delivery_bound', side_effect=AssertionError('CUSTODY_BYPASS')):
                self.assertIsNone(operating.read_ready(folder, report['window']['end']))

    def test_new_context_correction_revision_validation_is_strict(self):
        report = freeze(self.root)
        folder = publish_fixture(self.root, report, operating)
        self.assertEqual(operating._revision(folder, report['window']['end'], 2)[0], report)
        report['render_context']['schema'] = 'unknown'
        rehash(report)
        write(folder / 'revisions/0002.json', report)
        with self.assertRaises(context.RenderContextError):
            operating._revision(folder, report['window']['end'], 2)

    def test_only_expected_existing_functions_changed(self):
        def functions(path):
            return {node.name: ast.dump(node, include_attributes=False)
                    for node in ast.parse(path.read_text()).body if isinstance(node, ast.FunctionDef)}
        original = functions(FRESH / '10_scripts/operating_report.py')
        candidate = functions(Path(operating.__file__))
        self.assertEqual(set(original) - set(candidate), set())
        changed = {name for name in original if original[name] != candidate[name]}
        self.assertEqual(changed, {'_result_dispositions', '_owner_first_screen', '_publication_status_line',
                                  '_compact_operating_markdown', 'render_markdown', 'read_ready', 'generate', '_revision',
                                  '_correction_delivery_bound'})
        for name in ('project_report', 'closed_fact_identity', 'deliver', 'deliver_corrections',
                     '_deliver_correction', '_validate_request', '_correction_state',
                     '_single_body_guard', 'native_sender', 'reconcile_correction'):
            self.assertEqual(original[name], candidate[name])


class GenerationBoundaryTests(LocalCase):
    def generate_at_boundary(self, *, now=None, **kwargs):
        """Real frozen projection double, not a guessed collector/schema replacement."""
        now = now or snapshot.stamp(self.report['generated_at'])
        collector_token = object()
        def projection(snapshot_arg, *, as_of, generated_at, revision):
            self.assertIs(snapshot_arg, collector_token)
            report = copy.deepcopy(self.report)
            report.update(generated_at=snapshot.iso(generated_at), as_of=snapshot.iso(as_of), revision=revision)
            return report
        with patch.object(operating, 'project_report', side_effect=projection):
            return operating.generate(self.root, end=self.report['window']['end'], now=now,
                                      collector=lambda *args, **kwargs: collector_token,
                                      publish_compat=False, **kwargs)

    def test_generate_captures_before_json_and_md_and_roundtrips(self):
        report = self.generate_at_boundary()
        self.assertIn('render_context', report)
        folder = operating.directory(self.root, report['window']['end'])
        ready = operating.read_ready(folder, report['window']['end'])
        self.assertEqual(ready[0], report)
        self.assertEqual(ready[1], operating.render_markdown(report).encode())
        self.assertEqual(report['metrics'], self.report['metrics'])
        self.assertEqual(report['seven_dimensions'], self.report['seven_dimensions'])

    def test_new_revision_is_append_only_and_display_churn_not_economic_correction(self):
        first = self.generate_at_boundary()
        folder = operating.directory(self.root, first['window']['end'])
        saved = {p.name: p.read_bytes() for p in (folder / 'revisions').iterdir()}
        second = self.generate_at_boundary(now=snapshot.stamp(first['generated_at']) + timedelta(hours=12), revise=True)
        self.assertEqual(second['revision'], first['revision'] + 1)
        self.assertEqual(operating.closed_fact_identity(first), operating.closed_fact_identity(second))
        self.assertNotEqual(first['render_context'], second['render_context'])
        for name, raw in saved.items():
            self.assertEqual((folder / 'revisions' / name).read_bytes(), raw)
        self.assertFalse((folder / 'revision_delivery').exists())

    def test_capture_failure_publishes_no_new_pointer_or_partial_revision(self):
        report = self.generate_at_boundary()
        folder = operating.directory(self.root, report['window']['end'])
        pointer = (folder / 'current.json').read_bytes()
        with patch.object(operating, 'capture_render_context', side_effect=context.RenderContextError('CAPTURE_FAILED')):
            with self.assertRaisesRegex(context.RenderContextError, 'CAPTURE_FAILED'):
                self.generate_at_boundary(revise=True)
        self.assertEqual((folder / 'current.json').read_bytes(), pointer)
        self.assertFalse((folder / 'revisions/0002.json').exists())
        self.assertIsNotNone(operating.read_ready(folder, report['window']['end']))

    def test_existing_only_real_unready_legacy_is_not_migrated_by_bypass(self):
        folder = history_copy(self.root)
        pointer = (folder / 'current.json').read_bytes()
        with self.assertRaisesRegex(ValueError, 'PREVIOUS_REPORT_NOT_READY'):
            operating.generate(self.root, end=self.report['window']['end'], now=self.report['generated_at'],
                               existing_only=True, collector=lambda *a, **k: self.fail('COLLECTOR_MUST_NOT_RUN'))
        self.assertEqual((folder / 'current.json').read_bytes(), pointer)


class StubSender:
    destination_identity = 'e' * 64
    def __init__(self, outcome=None, *, error=False, reject=False):
        self.calls = []
        self.outcome = outcome if outcome is not None else {'success': True, 'message_id': 'SYNTHETIC_TEST_ONLY'}
        self.error, self.reject = error, reject
    def preflight(self, body):
        if self.reject:
            raise ValueError('SYNTHETIC_PREFLIGHT_BLOCK')
    def __call__(self, path, timeout):
        self.calls.append((path.read_bytes(), timeout))
        if self.error:
            raise TimeoutError('SYNTHETIC_TEST_ONLY')
        return self.outcome


class DeliveryTests(LocalCase):
    def ready_fixture(self):
        self.frozen = freeze(self.root)
        self.folder = publish_fixture(self.root, self.frozen, operating)
        self.end = snapshot.stamp(self.frozen['window']['end'])

    def deliver(self, sender, *, minute=6):
        return operating.deliver(self.root, sender=sender, now=lambda: self.end + timedelta(minutes=minute),
                                 sleep=lambda _: self.fail('NO_REAL_OR_TEST_SLEEP'), monotonic=lambda: 0)

    def test_main_exact_body_and_reserved_job_semantics_unchanged(self):
        self.ready_fixture()
        sender = StubSender()
        receipt = self.deliver(sender)
        body = (self.folder / 'revisions/0002.md').read_bytes()
        self.assertEqual(sender.calls, [(body, 30)])
        self.assertEqual(receipt['status'], 'SENT')
        self.assertEqual(receipt['job_id'], operating.JOB_ID)
        self.assertEqual(receipt['message_sha256'], sha(body))
        self.assertEqual(receipt['artifact']['json_sha256'], sha((self.folder / 'revisions/0002.json').read_bytes()))

    def test_main_early_window_has_no_send(self):
        self.ready_fixture()
        sender = StubSender()
        self.assertEqual(self.deliver(sender, minute=4)['status'], 'NOT_DUE')
        self.assertEqual(sender.calls, [])

    def test_timeout_is_unknown_and_never_blind_retried(self):
        self.ready_fixture()
        sender = StubSender(error=True)
        first = self.deliver(sender)
        second = self.deliver(sender)
        self.assertEqual(first['status'], 'UNKNOWN')
        self.assertEqual(first, second)
        self.assertEqual(len(sender.calls), 1)

    def test_unverified_transport_response_is_not_sent(self):
        self.ready_fixture()
        sender = StubSender({'success': True, 'message_id': 'SYNTHETIC_TEST_ONLY', 'verified': False})
        self.assertEqual(self.deliver(sender)['status'], 'UNKNOWN')

    def test_preflight_block_creates_no_send_intent(self):
        self.ready_fixture()
        sender = StubSender(reject=True)
        self.assertEqual(self.deliver(sender)['status'], 'BLOCKED_PRE_SEND')
        self.assertFalse((self.folder / 'delivery.json').exists())
        self.assertFalse((self.folder / 'delivery_message.md').exists())
        self.assertEqual(sender.calls, [])

    def test_existing_actual_sent_receipt_is_preserved_without_resend(self):
        self.folder = history_copy(self.root)
        self.end = snapshot.stamp(self.report['window']['end'])
        before = (self.folder / 'delivery.json').read_bytes()
        sender = StubSender()
        receipt = self.deliver(sender)
        self.assertEqual(receipt, json.loads(before))
        self.assertEqual(sender.calls, [])
        self.assertEqual((self.folder / 'delivery.json').read_bytes(), before)

    def test_invalid_context_degrades_explicitly_never_reuses_bad_body(self):
        self.ready_fixture()
        broken = copy.deepcopy(self.frozen)
        broken['render_context']['sha256'] = '0' * 64
        write(self.folder / 'revisions/0002.json', broken)
        point_to(self.folder, 2)
        sender = StubSender({})
        receipt = self.deliver(sender, minute=10)
        self.assertEqual(receipt['kind'], 'DEGRADED')
        self.assertIsNone(receipt['revision'])
        self.assertNotEqual(sender.calls[0][0], (self.folder / 'revisions/0002.md').read_bytes())

    def test_readability_correction_no_receipt_invention_and_hash_checks_preserved(self):
        old = freeze(self.root, real_report(1))
        publish_fixture(self.root, old, operating)
        self.ready_fixture()
        body = (self.folder / 'revisions/0002.md').read_bytes()
        request = operating.request_correction(self.root, end=self.end, revision=2,
                                               expected_md_sha256=sha(body), now=self.end + timedelta(minutes=6))
        self.assertEqual(request['trigger'], 'EXPLICIT_READABILITY_CORRECTION')
        self.assertIsNone(request['initial_delivery_sha256'])
        sender = StubSender()
        response = operating.deliver_corrections(self.root, sender=sender, now=lambda: self.end + timedelta(minutes=6))
        self.assertEqual(response[0]['reason'], 'INITIAL_SEND_NOT_CONFIRMED')
        self.assertEqual(sender.calls, [])
        self.assertFalse((self.folder / 'delivery.json').exists())
        target = self.folder / 'revision_delivery/0002'
        self.assertFalse((target / 'intent.json').exists())
        self.assertFalse((target / 'terminal.json').exists())
        request['message_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            operating._validate_request(self.folder, self.end, request)
