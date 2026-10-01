"""RPT2 custody fixtures live only in memory and are not provider receipts."""
import contextlib
import copy
import json
import types
from unittest.mock import patch

import operating_report as operating
import reporting_snapshot as snapshot
from support import (REPORTS, HISTORY, LocalCase, freeze, history_copy, load,
                     point_to, publish_fixture, real_report, sha)

EVIDENCE = {}


class RPT2Tests(LocalCase):
    def setUp(self):
        super().setUp()
        self.end = snapshot.stamp(self.report['window']['end'])

    @contextlib.contextmanager
    def memory_custody(self, module=operating):
        files = {str(path.relative_to(HISTORY)): path.read_bytes()
                 for path in HISTORY.rglob('*') if path.is_file()}
        class MemoryPath:
            def __init__(self, name=''):
                self.name = name
            def __truediv__(self, other):
                return MemoryPath('/'.join(part for part in (self.name, str(other)) if part))
            def read_bytes(self):
                if self.name not in files:
                    raise FileNotFoundError(self.name)
                return files[self.name]
            def exists(self):
                return self.name in files
        folder = MemoryPath()
        body, raw = files['revisions/0002.md'], files['revisions/0002.json']
        request = dict(schema=module.CORRECTION_SCHEMA, report_id=self.report['report_id'], revision=2,
                       job_id=module.JOB_ID, json_sha256=sha(raw), message_sha256=sha(body),
                       seal_sha256=sha(files['seal.json']), source_identity=self.report['source_identity'],
                       closed_fact_sha256=module.closed_fact_identity(self.report), baseline_revision=1,
                       baseline_json_sha256=sha(files['revisions/0001.json']),
                       baseline_closed_fact_sha256=module.closed_fact_identity(real_report(1)),
                       trigger='EXPLICIT_READABILITY_CORRECTION', destination_identity=None,
                       initial_delivery_sha256=None, review_fixture_only=True)
        request['request_id'] = module.digest(module._request_binding(request))
        request_raw = snapshot.json_bytes(request)
        intent = dict(report_id=self.report['report_id'], revision=2, job_id=module.JOB_ID,
                      message_sha256=sha(body), request_id=request['request_id'],
                      request_sha256=sha(request_raw), destination_identity='e' * 64, review_fixture_only=True)
        intent_raw = snapshot.json_bytes(intent)
        terminal = dict(report_id=self.report['report_id'], revision=2, message_sha256=sha(body),
                        status='UNKNOWN', intent_sha256=sha(intent_raw), request_id=request['request_id'],
                        review_fixture_only=True)
        for name, value in (('request.json', request_raw), ('intent.json', intent_raw),
                            ('terminal.json', snapshot.json_bytes(terminal)), ('message.md', body)):
            files['revision_delivery/0002/' + name] = value
        with patch.object(module, '_safe_file', side_effect=lambda path: path.read_bytes()):
            module._validate_request(folder, self.end, request)
            module._correction_state(folder / 'revision_delivery/0002', request)
            yield folder, files, request

    def json_only_drift(self, files):
        report = copy.deepcopy(self.report)
        report['metrics']['engineering_failures']['value'] = 7
        files['revisions/0002.json'] = snapshot.json_bytes(report)
        pointer = json.loads(files['current.json'])
        pointer['json']['sha256'] = sha(files['revisions/0002.json'])
        files['current.json'] = snapshot.json_bytes(pointer)

    def test_actual_main_rev1_valid_actual_rev2_still_rejected(self):
        folder = history_copy(self.root)
        self.assertIsNone(operating.read_ready(folder, self.end))
        self.assertFalse((folder / 'revision_delivery').exists())
        point_to(folder, 1)
        ready = operating.read_ready(folder, self.end)
        self.assertEqual(ready[0], real_report(1))
        self.assertEqual(ready[1], (HISTORY / 'delivery_message.md').read_bytes())
        EVIDENCE['actual_history'] = {'current_rev2_ready': False, 'custodied_main_rev1_ready': True,
                                    'synthetic_custody_added_to_history': False, 'sender_calls': 0}

    def test_correctly_bound_unknown_correction_is_custody_not_sent(self):
        with self.memory_custody() as (folder, files, request):
            with patch.object(operating, '_validate_request', wraps=operating._validate_request) as validator, \
                    patch.object(operating, '_correction_state', wraps=operating._correction_state) as chain:
                ready = operating.read_ready(folder, self.end)
            self.assertIsNotNone(ready)
            self.assertEqual(ready[0], self.report)
            validator.assert_called_once()
            chain.assert_called_once()
            self.assertEqual(json.loads(files['revision_delivery/0002/terminal.json'])['status'], 'UNKNOWN')
            EVIDENCE['correctly_bound_synthetic_correction'] = {
                'ready': True, 'request_validator_called': True, 'intent_terminal_validator_called': True,
                'status': 'UNKNOWN', 'provider_delivery_claim': False, 'sender_calls': 0,
                'in_memory_only': True, 'bound_json_sha256': request['json_sha256']}

    def test_json_only_drift_with_updated_pointer_hash_fails_closed(self):
        with self.memory_custody() as (folder, files, request):
            before = dict(files)
            self.json_only_drift(files)
            with self.assertRaisesRegex(ValueError, 'CORRECTION_REQUEST_TAMPER_OR_BINDING'):
                operating._validate_request(folder, self.end, request)
            self.assertIsNone(operating.read_ready(folder, self.end))
            for name, raw in before.items():
                if name not in ('revisions/0002.json', 'current.json'):
                    self.assertEqual(files[name], raw)
            EVIDENCE['json_only_drift'] = {
                'ready': False, 'request_validator_error': 'CORRECTION_REQUEST_TAMPER_OR_BINDING',
                'drift_field': 'metrics.engineering_failures.value', 'drift_value': 7,
                'pointer_hash_updated': True, 'md_request_intent_terminal_unchanged': True,
                'in_memory_only': True, 'sender_calls': 0}

    def test_missing_request_intent_or_terminal_fails_closed(self):
        for name in ('request.json', 'intent.json', 'terminal.json'):
            with self.subTest(missing=name), self.memory_custody() as (folder, files, request):
                del files['revision_delivery/0002/' + name]
                self.assertIsNone(operating.read_ready(folder, self.end))

    def test_invalid_request_and_intent_terminal_linkage_fail_closed(self):
        mutations = (
            ('request.json', 'json_sha256', '0' * 64),
            ('request.json', 'source_identity', '0' * 64),
            ('request.json', 'baseline_json_sha256', '0' * 64),
            ('intent.json', 'request_sha256', '0' * 64),
            ('intent.json', 'request_id', '0' * 64),
            ('intent.json', 'revision', 3),
            ('terminal.json', 'intent_sha256', '0' * 64),
            ('terminal.json', 'request_id', '0' * 64),
            ('terminal.json', 'revision', 3),
            ('terminal.json', 'status', 'SENT'),  # No provider response was supplied.
        )
        for name, field, value in mutations:
            with self.subTest(name=name, field=field), self.memory_custody() as (folder, files, request):
                path = 'revision_delivery/0002/' + name
                record = json.loads(files[path])
                record[field] = value
                files[path] = snapshot.json_bytes(record)
                self.assertIsNone(operating.read_ready(folder, self.end))

    def test_malformed_chain_objects_fail_closed(self):
        for name in ('request.json', 'intent.json', 'terminal.json'):
            with self.subTest(name=name), self.memory_custody() as (folder, files, request):
                files['revision_delivery/0002/' + name] = b'[]'
                self.assertIsNone(operating.read_ready(folder, self.end))

    def test_current_contents_must_match_validated_request_json_bytes(self):
        with self.memory_custody() as (folder, files, request):
            contents = {'json': files['revisions/0002.json'] + b' ', 'md': files['revisions/0002.md']}
            self.assertFalse(operating._correction_delivery_bound(folder, self.report, contents, self.end))

    def test_new_context_still_requires_exact_render_without_custody_fallback(self):
        report = freeze(self.root)
        folder = publish_fixture(self.root, report, operating)
        with patch.object(operating, '_correction_delivery_bound', side_effect=AssertionError('NO_LEGACY_FALLBACK')):
            self.assertIsNotNone(operating.read_ready(folder, self.end))
        EVIDENCE['new_context'] = {'ready_without_legacy_custody': True, 'sender_calls': 0}

    def test_previous_frozen_variant_reproduces_rpt2_json_drift(self):
        path = REPORTS.parent / 'candidate/operating_report.py'
        raw = path.read_bytes()
        self.assertEqual(sha(raw), 'dcd48aee6920990b6498bc86aa48441cae7e51b82c08ec00ef5278e99de91588')
        old = types.ModuleType('_rpt2_previous_frozen')
        old.__file__ = str(path)
        exec(compile(raw, str(path), 'exec'), old.__dict__)
        with self.memory_custody(old) as (folder, files, request):
            self.json_only_drift(files)
            with self.assertRaisesRegex(ValueError, 'CORRECTION_REQUEST_TAMPER_OR_BINDING'):
                old._validate_request(folder, self.end, request)
            ready = old.read_ready(folder, self.end)
            self.assertIsNotNone(ready)
            self.assertEqual(ready[0]['metrics']['engineering_failures']['value'], 7)
        EVIDENCE['previous_frozen_counterexample'] = {
            'candidate_sha256': sha(raw), 'defect_reproduced_not_acceptance': True,
            'drifted_json_ready': True, 'request_validator_rejected': True,
            'in_memory_only': True, 'sender_calls': 0}
