"""One bounded RPT1/RPT2 successor check; no implementation or freeze writes."""
import contextlib
import copy
import errno
import hashlib
import importlib.abc
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import sysconfig
import traceback
from datetime import timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
REPORTS = BASE / 'reports'
SUCCESSOR = REPORTS / 'successor-01'
PARENT_HELPER = HERE / 'reports-review-probe.py'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def child(run):
    assert run.parent == HERE and run.name.startswith('reports-review-run-')
    assert os.environ.get('REPORT_REVIEW_OS_SANDBOX') == '1'
    with socket.socket() as sock:
        assert sock.connect_ex(('127.0.0.1', 9)) in (errno.EPERM, errno.EACCES)
    ZoneInfo('Asia/Shanghai')
    counts = dict(network=0, process=0, outside_reads=0, outside_writes=0, sender=0)
    own_files = {Path(__file__), PARENT_HELPER, HERE / 'reports-review.md',
                 HERE / 'reports-review-addendum-01.md'}
    read_roots = (REPORTS, BASE / 'fresh-report', BASE / 'fresh-report-proof', run,
                  Path(sys.base_prefix).resolve(), Path(sysconfig.get_path('stdlib')).resolve())

    def audit(event, args):
        if event.startswith('socket.'):
            counts['network'] += 1
            raise PermissionError('NETWORK_FORBIDDEN')
        if event.startswith(('subprocess.', 'os.exec', 'os.posix_spawn')) or event in ('os.system', 'os.fork'):
            counts['process'] += 1
            raise PermissionError('PROCESS_FORBIDDEN')
        if event == 'open' and not isinstance(args[0], int):
            name, mode, flags = args
            path = Path(os.fsdecode(name)).resolve()
            writing = any(c in (mode or '') for c in 'wax+') or bool(flags & (
                os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            permitted = path.is_relative_to(run) if writing else (
                path in own_files or any(path.is_relative_to(root) for root in read_roots))
            if not permitted:
                counts['outside_writes' if writing else 'outside_reads'] += 1
                raise PermissionError('OUTSIDE_REVIEW_ALLOWLIST')
            if not writing and path.name == 'google_token.json':
                raise PermissionError('TOKEN_CONTENTS_FORBIDDEN')

    class NoNativeImports(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if any(s in fullname.lower() for s in ('hermes', 'qq_gateway', 'owner_attention',
                                                  'evolution_sentinel', 'mission_live_facts')):
                raise PermissionError('NATIVE_OR_COLLECTOR_IMPORT_FORBIDDEN')
            return None

    sys.addaudithook(audit)
    sys.meta_path.insert(0, NoNativeImports())
    sys.path[:0] = [str(SUCCESSOR / 'candidate'), str(BASE / 'fresh-report-proof/10_scripts'),
                   str(BASE / 'fresh-report/10_scripts'), str(REPORTS / 'tests')]
    import operating_report as O
    import report_render_context as C
    import reporting_snapshot as S
    import reporting_dimensions as D
    import support as H
    assert Path(O.__file__) == SUCCESSOR / 'candidate/operating_report.py'
    watched = set(own_files) | {Path(S.__file__), Path(D.__file__)}
    manifests = {}
    for folder, expected in ((REPORTS, '5a6b71a75958e2b1286afc85e63aaae22194412d610aa24cea657c92081c1b23'),
                             (SUCCESSOR, '4f197c9c1ec7cf4f3d6b2eaa1d82ec4f887804013f9621d39506c81a71c1bdf5')):
        path = folder / 'FREEZE.json'
        raw = path.read_bytes()
        assert sha(raw) == expected
        manifest = json.loads(raw)
        for item in manifest['immutable_files']:
            entry = folder / item['path']
            assert sha(entry.read_bytes()) == item['sha256']
            watched.add(entry)
        watched.add(path)
        manifests[str(path)] = {'sha256': expected, 'entries': len(manifest['immutable_files'])}
    watched.update(p for p in H.HISTORY.rglob('*') if p.is_file())
    before = {str(p): sha(p.read_bytes()) for p in sorted(watched)}
    original = H.real_report()
    end, now = S.stamp(original['window']['end']), S.stamp(original['generated_at'])

    def no_sender(*args, **kwargs):
        counts['sender'] += 1
        raise AssertionError('SENDER_FORBIDDEN')

    def rpt1_exact_counterexample():
        root = run / 'rpt1-exact-history'
        folder = H.history_copy(root)
        old = {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        assert O.read_ready(folder, end) is None
        calls = []
        def forbidden(name):
            def callback(*args, **kwargs):
                calls.append(name)
                raise AssertionError('UNREADY_POINTER_REACHED_' + name)
            return callback
        with contextlib.ExitStack() as stack:
            for name in ('seal', 'project_report', 'capture_render_context', 'atomic_write'):
                stack.enter_context(patch.object(O, name, side_effect=forbidden(name)))
            try:
                O.generate(root, end=end, now=now, revise=True, collector=forbidden('collector'), publish_compat=False)
            except ValueError as exc:
                error = str(exc)
            else:
                raise AssertionError('UNREADY_LEGACY_MIGRATED')
        assert error == 'CURRENT_REPORT_NOT_READY_EXPLICIT_RESOLUTION_REQUIRED'
        assert not calls
        assert all((folder / name).read_bytes() == raw for name, raw in old.items())
        assert not (folder / 'revisions/0003.json').exists()
        assert not (folder / 'revision_delivery').exists()
        assert O.read_ready(folder, end) is None
        return {'error': error, 'collector_seal_capture_publish_calls': calls,
                'all_historical_bytes_and_pointer_preserved': True, 'new_revision_absent': True,
                'actual_legacy_revision_2_still_not_ready': True}

    def generate_boundary(root, target_end, *, material, before_pointer=None):
        target_now = now + (target_end - end)
        annotations = {'consumer': {'status': 'VERIFIED', 'readback_verified': True},
            'lifecycle': {'token_lifecycle': {'issued_at': (target_now - timedelta(days=1.4)).isoformat()}},
            'pending': {'count': 0, 'bytes': 0},
            'dispositions': {'schema': 'development_result_dispositions_v1', 'entries': {}}}
        for key, value in annotations.items():
            H.write(root / C.SOURCE_PATHS[key], value)
        token = object()
        def projection(value, *, as_of, generated_at, revision):
            assert value is token
            report = copy.deepcopy(original)
            for field in ('supersedes_revision', 'revision_trigger', 'render_context', 'delivery_migration', 'seal'):
                report.pop(field, None)
            report.update(report_id=S.report_id(target_end), window=S.window_for(target_end),
                scheduled_at=S.iso(target_end), as_of=S.iso(as_of), generated_at=S.iso(generated_at), revision=revision)
            if material:
                report['metrics']['engineering_failures'].update(value=1, observed_count=1, numerator=1)
                report['seven_dimensions']['retrospective']['1d']['metrics']['engineering_failures'].update(value=1, observed=1)
            return report
        real_atomic = O.atomic_write
        def atomic(path, raw):
            if Path(path).name == 'current.json' and before_pointer:
                before_pointer(Path(path))
            return real_atomic(path, raw)
        with patch.object(O, 'project_report', side_effect=projection), patch.object(O, 'atomic_write', side_effect=atomic):
            return O.generate(root, end=target_end, now=target_now, revise=True,
                collector=lambda *a, **k: token, publish_compat=False)

    def rpt1_valid_correction_positive():
        root = run / 'rpt1-valid-baseline'
        folder = H.history_copy(root)
        H.point_to(folder, 1)
        original_pointer = (folder / 'current.json').read_bytes()
        old = {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        assert O.read_ready(folder, end)[0]['revision'] == 1
        order = []
        def before_pointer(path):
            assert path.read_bytes() == original_pointer
            request = H.load(folder / 'revision_delivery/0003/request.json')
            O._validate_request(folder, end, request)
            assert request['trigger'] == 'MATERIAL_FACT_CORRECTION' and request['baseline_revision'] == 1
            order.append('VALID_REQUEST_BEFORE_CURRENT_POINTER')
        report = generate_boundary(root, end, material=True, before_pointer=before_pointer)
        assert report['revision'] == 3 and report['supersedes_revision'] == 1
        assert O.read_ready(folder, end)[0] == report and len(order) == 1
        assert all((folder / name).read_bytes() == raw for name, raw in old.items() if name != 'current.json')
        absent = []
        for days in (0, 1):
            target_end = end + timedelta(days=days)
            fresh_root = run / ('rpt1-absent-window-' + str(days))
            new = generate_boundary(fresh_root, target_end, material=False)
            assert new['revision'] == 1 and O.read_ready(O.directory(fresh_root, target_end), target_end) is not None
            absent.append({'window_offset_days': days, 'new_revision': 1, 'ready': True})
        return {'revision': 3, 'baseline_revision': 1, 'ordering': order,
                'history_and_main_receipt_preserved': True, 'absent_new_window_controls': absent}

    files = {str(p.relative_to(H.HISTORY)): p.read_bytes() for p in H.HISTORY.rglob('*') if p.is_file()}
    class MemoryPath:
        def __init__(self, name=''):
            self.name = name
        def __truediv__(self, other):
            return MemoryPath('/'.join(x for x in (self.name, str(other)) if x))
        def exists(self):
            return self.name in files
        def read_bytes(self):
            if self.name not in files:
                raise FileNotFoundError(self.name)
            return files[self.name]
    folder = MemoryPath()
    body, raw = files['revisions/0002.md'], files['revisions/0002.json']
    request = dict(schema=O.CORRECTION_SCHEMA, report_id=original['report_id'], revision=2,
        job_id=O.JOB_ID, json_sha256=sha(raw), message_sha256=sha(body), seal_sha256=sha(files['seal.json']),
        source_identity=original['source_identity'], closed_fact_sha256=O.closed_fact_identity(original),
        baseline_revision=1, baseline_json_sha256=sha(files['revisions/0001.json']),
        baseline_closed_fact_sha256=O.closed_fact_identity(H.real_report(1)),
        trigger='EXPLICIT_READABILITY_CORRECTION', destination_identity=None,
        initial_delivery_sha256=None, review_fixture_only=True)
    request['request_id'] = O.digest(O._request_binding(request))
    request_raw = S.json_bytes(request)
    intent = dict(report_id=original['report_id'], revision=2, job_id=O.JOB_ID,
        message_sha256=sha(body), request_id=request['request_id'], request_sha256=sha(request_raw),
        destination_identity='e' * 64, review_fixture_only=True)
    intent_raw = S.json_bytes(intent)
    terminal = dict(report_id=original['report_id'], revision=2, message_sha256=sha(body),
        status='UNKNOWN', intent_sha256=sha(intent_raw), request_id=request['request_id'], review_fixture_only=True)
    for name, value in (('request.json', request_raw), ('intent.json', intent_raw),
                        ('terminal.json', S.json_bytes(terminal)), ('message.md', body)):
        files['revision_delivery/0002/' + name] = value

    def rpt2_valid_binding_positive():
        with patch.object(O, '_safe_file', side_effect=lambda path: path.read_bytes()):
            bound_report, bound_body = O._validate_request(folder, end, request)
            bound_intent, bound_terminal = O._correction_state(folder / 'revision_delivery/0002', request)
            ready = O.read_ready(folder, end)
        assert bound_report == original and bound_body == body
        assert bound_intent == intent and bound_terminal == terminal
        assert ready is not None and ready[0] == original
        return {'valid_content_and_chain': True, 'legacy_read_ready': True,
                'custody_status': 'UNKNOWN', 'fixture_entirely_in_memory_not_channel_receipt': True}

    def rpt2_original_json_drift():
        preserved = dict(files)
        changed = copy.deepcopy(original)
        changed['metrics']['engineering_failures']['value'] = 7
        files['revisions/0002.json'] = S.json_bytes(changed)
        pointer = json.loads(files['current.json'])
        pointer['json']['sha256'] = sha(files['revisions/0002.json'])
        files['current.json'] = S.json_bytes(pointer)
        with patch.object(O, '_safe_file', side_effect=lambda path: path.read_bytes()):
            try:
                O._validate_request(folder, end, request)
            except ValueError as exc:
                error = str(exc)
            else:
                raise AssertionError('FULL_VALIDATOR_ACCEPTED_JSON_DRIFT')
            assert O.read_ready(folder, end) is None
        assert error == 'CORRECTION_REQUEST_TAMPER_OR_BINDING'
        assert all(files[name] == value for name, value in preserved.items()
                   if name not in ('current.json', 'revisions/0002.json'))
        return {'validator_error': error, 'legacy_read_ready': False,
                'updated_pointer_hash_does_not_mask_json_drift': True,
                'old_markdown_request_intent_terminal_unchanged': True}

    results = []
    with patch.object(O, 'native_sender', side_effect=no_sender), patch.object(O, '_native_report_child', side_effect=no_sender):
        for name, callback in (('RPT1_original_counterexample', rpt1_exact_counterexample),
                               ('RPT1_valid_correction_positive', rpt1_valid_correction_positive),
                               ('RPT2_valid_bound_positive', rpt2_valid_binding_positive),
                               ('RPT2_original_json_drift', rpt2_original_json_drift)):
            try:
                results.append({'probe': name, 'result': callback()})
            except Exception as exc:
                results.append({'probe': name, 'unexpected_error': type(exc).__name__ + ':' + str(exc),
                                'traceback': traceback.format_exc(limit=5)})
    unchanged = before == {str(p): sha(p.read_bytes()) for p in sorted(watched)}
    print(json.dumps({'review': 'reports-successor-01-four-targeted-rechecks-only',
        'not_deployed': True, 'not_formal_acceptance': True, 'broad_suite_rerun': False,
        'manifests': manifests, 'counts': counts, 'probes': results,
        'frozen_history_and_prior_evidence_unchanged': unchanged, 'identities': before,
        'os_network_denial_verified': True, 'os_writes_limited_to_review_run': True,
        'collection_project_boundary_doubled_not_live_collection': True}, indent=2))
    return int(not unchanged or any(counts.values()) or any('unexpected_error' in x for x in results))


if __name__ == '__main__':
    if sys.argv[1:2] == ['--child']:
        raise SystemExit(child(Path(sys.argv[2]).resolve()))
    spec = importlib.util.spec_from_file_location('prior_review_parent', PARENT_HELPER)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper.__file__ = __file__
    raise SystemExit(helper.parent())
