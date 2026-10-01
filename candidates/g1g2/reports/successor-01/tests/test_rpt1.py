"""RPT1: exact downloaded history, isolated projection double, no real sends."""
import ast
import copy
import types
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import operating_report as operating
import reporting_snapshot as snapshot
from support import (REPORTS, HISTORY, LocalCase, annotation_sources, history_copy,
                     load, point_to, real_report, sha, write)

ERROR = 'CURRENT_REPORT_NOT_READY_EXPLICIT_RESOLUTION_REQUIRED'
PREVIOUS = REPORTS.parent
EVIDENCE = {}


def artifact_hashes(folder):
    return {str(path.relative_to(folder)): sha(path.read_bytes())
            for path in sorted(folder.rglob('*')) if path.is_file() and not path.name.endswith('.lock')}


class NeverSender:
    def __init__(self):
        self.calls = 0
    def preflight(self, *args):
        self.calls += 1
        raise AssertionError('RPT1_SENDER_MUST_NOT_RUN')
    def __call__(self, *args):
        self.calls += 1
        raise AssertionError('RPT1_SENDER_MUST_NOT_RUN')


class RPT1Tests(LocalCase):
    def setUp(self):
        super().setUp()
        self.end = snapshot.stamp(self.report['window']['end'])
        self.now = snapshot.stamp(self.report['generated_at'])

    def generated(self, module, root, *, material=True, end=None, **flags):
        """Same material-change fields as Russell's counterexample; no guessed collector."""
        end = snapshot.stamp(end or self.end)
        now = self.now + (end - self.end)
        token = {'source_watermarks': copy.deepcopy(self.report['source_watermarks'])}
        def projection(value, *, as_of, generated_at, revision):
            self.assertIs(value, token)
            report = copy.deepcopy(self.report)
            for field in ('supersedes_revision', 'revision_trigger', 'render_context', 'delivery_migration', 'seal'):
                report.pop(field, None)
            report.update(as_of=snapshot.iso(as_of), generated_at=snapshot.iso(generated_at), revision=revision)
            if end != self.end:
                # Window-identity branch probe only, not evidence of new economic activity.
                report.update(report_id=snapshot.report_id(end), window=snapshot.window_for(end),
                              scheduled_at=snapshot.iso(end))
                for metric in report['metrics'].values():
                    if isinstance(metric, dict) and 'window' in metric:
                        metric['window'] = copy.deepcopy(report['window'])
            if material:
                report['metrics']['engineering_failures'].update(value=1, observed_count=1, numerator=1)
                report['seven_dimensions']['retrospective']['1d']['metrics']['engineering_failures'].update(value=1, observed=1)
            return report
        with patch.object(module, 'project_report', side_effect=projection):
            return module.generate(root, end=end, now=now, collector=lambda *a, **k: token,
                                   publish_compat=False, **flags)

    def assert_no_sender_and_main_still_one(self, root, module=operating):
        sender = NeverSender()
        receipt = module.deliver(root, sender=sender, now=lambda: self.end + timedelta(minutes=10),
                                 sleep=lambda _: self.fail('NO_SLEEP'), monotonic=lambda: 0)
        self.assertEqual((receipt['status'], receipt['revision']), ('SENT', 1))
        self.assertEqual(module.deliver_corrections(root, sender=sender, now=lambda: self.now), [])
        self.assertEqual(sender.calls, 0)
        return sender.calls

    def assert_unready_rejected(self, flags, name):
        folder = history_copy(self.root)
        before = artifact_hashes(folder)
        self.assertEqual(before, artifact_hashes(HISTORY))
        self.assertIsNone(operating.read_ready(folder, self.end))
        collector = Mock(side_effect=AssertionError('NO_COLLECTION_BEFORE_RESOLUTION'))
        with patch.object(operating, 'project_report') as projection, \
                patch.object(operating, 'seal') as seal, \
                patch.object(operating, 'capture_render_context') as capture, \
                patch.object(operating, 'atomic_write') as publication:
            with self.assertRaisesRegex(ValueError, '^' + ERROR + '$'):
                operating.generate(self.root, end=self.end, now=self.now, collector=collector, **flags)
            for boundary in (collector, projection, seal, capture, publication):
                boundary.assert_not_called()
        self.assertEqual(artifact_hashes(folder), before)
        self.assertFalse((folder / 'revisions/0003.json').exists())
        self.assertFalse((folder / 'revision_delivery').exists())
        self.assertIsNone(operating.read_ready(folder, self.end))
        calls = self.assert_no_sender_and_main_still_one(self.root)
        self.assertEqual(artifact_hashes(folder), before)
        EVIDENCE[name] = {'flags': flags, 'error': ERROR, 'collection_calls': 0,
                          'seal_capture_publication_calls': 0, 'sender_calls': calls,
                          'current_ready': False, 'main_revision': 1, 'revision_3_created': False,
                          'pointer_and_history_unchanged': True,
                          'current_pointer_sha256': before['current.json'],
                          'main_receipt_sha256': before['delivery.json']}

    def test_actual_rev2_normal_generation_rejected_before_collection(self):
        self.assert_unready_rejected({}, 'unready_rev2_normal')

    def test_actual_rev2_revise_rejected_before_collection(self):
        self.assert_unready_rejected({'revise': True}, 'unready_rev2_revise')

    def test_actual_rev2_if_changed_rejected_before_collection(self):
        self.assert_unready_rejected({'if_changed': True}, 'unready_rev2_if_changed')

    def test_actual_rev2_revise_if_changed_rejected_before_collection(self):
        self.assert_unready_rejected({'revise': True, 'if_changed': True}, 'unready_rev2_revise_if_changed')

    def test_rejected_revise_followed_by_if_changed_stays_explicitly_unready(self):
        folder = history_copy(self.root)
        before = artifact_hashes(folder)
        for flags in ({'revise': True}, {'revise': True, 'if_changed': True}):
            with self.assertRaisesRegex(ValueError, '^' + ERROR + '$'):
                self.generated(operating, self.root, **flags)
        self.assertEqual(artifact_hashes(folder), before)
        self.assertIsNone(operating.read_ready(folder, self.end))
        self.assert_no_sender_and_main_still_one(self.root)
        EVIDENCE['rejected_revise_then_if_changed'] = {'both_raise': ERROR, 'pointer_unchanged': True,
                                                       'current_ready': False, 'sender_calls': 0}

    def test_truly_absent_first_generation_still_works(self):
        folder = operating.directory(self.root, self.end)
        self.assertFalse((folder / 'current.json').exists())
        report = self.generated(operating, self.root, material=False)
        self.assertEqual(report['revision'], 1)
        self.assertIsNotNone(operating.read_ready(folder, self.end))
        self.assertFalse((folder / 'delivery.json').exists())
        self.assertFalse((folder / 'revision_delivery').exists())
        EVIDENCE['absent_first_generation'] = {'revision': 1, 'ready': True, 'sender_calls': 0,
                                              'delivery_receipt_created': False}

    def test_next_new_window_not_blocked_by_previous_unready_window(self):
        old_folder = history_copy(self.root)
        before = artifact_hashes(old_folder)
        next_end = self.end + timedelta(days=1)
        new_folder = operating.directory(self.root, next_end)
        self.assertFalse((new_folder / 'current.json').exists())
        report = self.generated(operating, self.root, material=False, end=next_end)
        self.assertEqual(report['revision'], 1)
        self.assertEqual(report['report_id'], snapshot.report_id(next_end))
        self.assertIsNotNone(operating.read_ready(new_folder, next_end))
        self.assertEqual(artifact_hashes(old_folder), before)
        self.assertIsNone(operating.read_ready(old_folder, self.end))
        self.assertFalse((new_folder / 'delivery.json').exists())
        EVIDENCE['next_new_window'] = {'report_id': report['report_id'], 'revision': 1,
                                      'ready': True, 'previous_pointer_unchanged': True, 'sender_calls': 0}

    def test_valid_custodied_rev1_material_change_queues_before_pointer(self):
        folder = history_copy(self.root)
        point_to(folder, 1)  # Local fixture selection of the existing exact MAIN custody.
        before = artifact_hashes(folder)
        self.assertEqual(operating.read_ready(folder, self.end)[0], real_report(1))
        original_write = operating.atomic_write
        queue_at_pointer = []
        def checked_write(path, raw):
            if Path(path) == folder / 'current.json':
                request = load(folder / 'revision_delivery/0003/request.json')
                operating._validate_request(folder, self.end, request)
                queue_at_pointer.append(request['request_id'])
            return original_write(path, raw)
        with patch.object(operating, 'atomic_write', side_effect=checked_write):
            report = self.generated(operating, self.root, revise=True)
        self.assertEqual(report['revision'], 3)
        self.assertEqual(report['supersedes_revision'], 1)
        pending = list((folder / 'revision_delivery').glob('*/request.json'))
        self.assertEqual(len(pending), 1)
        request = load(pending[0])
        self.assertEqual((request['trigger'], request['baseline_revision']), ('MATERIAL_FACT_CORRECTION', 1))
        self.assertEqual(queue_at_pointer, [request['request_id']])
        self.assertNotEqual(request['closed_fact_sha256'], request['baseline_closed_fact_sha256'])
        self.assertEqual(request['baseline_json_sha256'], before['revisions/0001.json'])
        operating._validate_request(folder, self.end, request)
        self.assertIsNotNone(operating.read_ready(folder, self.end))
        after = artifact_hashes(folder)
        for name, digest in before.items():
            if name != 'current.json':
                self.assertEqual(after[name], digest)
        second = self.generated(operating, self.root, revise=True, if_changed=True)
        self.assertEqual(second['revision'], 3)
        self.assertEqual(artifact_hashes(folder), after)
        self.assertFalse((pending[0].parent / 'intent.json').exists())
        self.assertFalse((pending[0].parent / 'terminal.json').exists())
        EVIDENCE['custodied_rev1_material_control'] = {
            'new_revision': 3, 'ready': True, 'supersedes_revision': 1, 'baseline_revision': 1,
            'trigger': request['trigger'], 'request_count': 1, 'valid_request_before_pointer': True,
            'subsequent_if_changed_revision': 3, 'request_retained_unchanged': True,
            'old_revision_and_main_bytes_unchanged': True, 'sender_calls': 0,
            'request_sha256': sha(pending[0].read_bytes())}

    def test_previous_frozen_variant_reproduces_rpt1_in_same_isolation(self):
        path = PREVIOUS / 'candidate/operating_report.py'
        raw = path.read_bytes()
        self.assertEqual(sha(raw), 'dcd48aee6920990b6498bc86aa48441cae7e51b82c08ec00ef5278e99de91588')
        old = types.ModuleType('_rpt1_previous_frozen')
        old.__file__ = str(path)
        exec(compile(raw, str(path), 'exec'), old.__dict__)
        folder = history_copy(self.root)
        before = artifact_hashes(folder)
        self.assertIsNone(old.read_ready(folder, self.end))
        report = self.generated(old, self.root, revise=True)
        self.assertEqual(report['revision'], 3)
        self.assertNotIn('supersedes_revision', report)
        self.assertIsNotNone(old.read_ready(folder, self.end))
        self.assertNotEqual(old.closed_fact_identity(report), old.closed_fact_identity(self.report))
        self.assertFalse((folder / 'revision_delivery').exists())
        second = self.generated(old, self.root, revise=True, if_changed=True)
        self.assertEqual(second['revision'], 3)
        self.assert_no_sender_and_main_still_one(self.root, old)
        after = artifact_hashes(folder)
        for name, digest in before.items():
            if name != 'current.json':
                self.assertEqual(after[name], digest)
        EVIDENCE['previous_frozen_counterexample'] = {
            'candidate_sha256': sha(raw), 'defect_reproduced_not_acceptance': True,
            'prior_ready': False, 'new_revision': 3, 'new_ready': True, 'supersedes_revision': None,
            'material_facts_changed': True, 'request_count': 0, 'second_if_changed_revision': 3,
            'main_revision': 1, 'sender_calls': 0, 'old_revision_and_main_bytes_unchanged': True}

    def test_malformed_existing_pointer_is_not_absent(self):
        folder = history_copy(self.root)
        write(folder / 'current.json', b'{BROKEN_POINTER')
        before = artifact_hashes(folder)
        with self.assertRaisesRegex(ValueError, '^' + ERROR + '$'):
            self.generated(operating, self.root, revise=True)
        self.assertEqual(artifact_hashes(folder), before)

    def test_dangling_pointer_is_not_absent(self):
        folder = history_copy(self.root)
        path = folder / 'current.json'
        path.unlink()
        path.symlink_to('missing-pointer-target.json')
        self.assertFalse(path.exists())
        with self.assertRaisesRegex(ValueError, '^' + ERROR + '$'):
            self.generated(operating, self.root, revise=True)
        self.assertTrue(path.is_symlink())
        self.assertFalse((folder / 'revisions/0003.json').exists())

    def test_pointer_inspection_permission_error_cannot_mean_first_generation(self):
        folder = operating.directory(self.root, self.end)
        target = folder / 'current.json'
        original = Path.lstat
        def unreadable(path, *args, **kwargs):
            if path == target:
                raise PermissionError('SYNTHETIC_POINTER_INSPECTION_DENIED')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'lstat', unreadable):
            with self.assertRaises(PermissionError):
                self.generated(operating, self.root)
        self.assertFalse(target.exists())
        self.assertFalse((folder / 'seal.json').exists())

    def test_only_rpt1_rpt2_functions_changed_from_previous_runtime_variant(self):
        def functions(path):
            return {node.name: ast.dump(node, include_attributes=False)
                    for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.FunctionDef)}
        previous = functions(PREVIOUS / 'candidate/operating_report.py')
        successor = functions(Path(operating.__file__))
        self.assertEqual(set(previous), set(successor))
        self.assertEqual({name for name in previous if previous[name] != successor[name]},
                         {'generate', '_correction_delivery_bound'})
        self.assertEqual((PREVIOUS / 'candidate/report_render_context.py').read_bytes(),
                         (REPORTS / 'candidate/report_render_context.py').read_bytes())
