"""Bounded independent review; writes only reports-review* local evidence."""
import contextlib
import copy
import errno
import hashlib
import importlib.abc
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import sysconfig
import traceback
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
REPORTS = BASE / 'reports'
ALERT = Path('/Users/dengmingshan/Downloads/report-alert-proof-r1.json')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def parent():
    run = HERE / ('reports-review-run-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ'))
    run.mkdir()
    profile = ('(version 1)(allow default)(deny network*)(deny file-write*)'
               '(allow file-write* (subpath ' + json.dumps(str(run), ensure_ascii=False) + '))')
    command = ['/usr/bin/sandbox-exec', '-p', profile, sys.executable, '-I', '-B',
               str(Path(__file__).resolve()), '--child', str(run)]
    result = subprocess.run(command, env={'PATH': '/usr/bin:/bin', 'HOME': '/var/empty',
        'PYTHONDONTWRITEBYTECODE': '1', 'REPORT_REVIEW_OS_SANDBOX': '1'},
        capture_output=True, timeout=45)
    (run / 'output.json').write_bytes(result.stdout)
    (run / 'stderr.txt').write_bytes(result.stderr)
    print(json.dumps({'run': str(run), 'exit_code': result.returncode,
                      'stdout_bytes': len(result.stdout), 'stderr_bytes': len(result.stderr)}))
    return result.returncode


def child(run):
    assert run.parent == HERE and run.name.startswith('reports-review-run-')
    assert os.environ.get('REPORT_REVIEW_OS_SANDBOX') == '1'
    with socket.socket() as sock:
        code = sock.connect_ex(('127.0.0.1', 9))
        assert code in (errno.EPERM, errno.EACCES), 'OS_NETWORK_ISOLATION_REQUIRED'
    ZoneInfo('Asia/Shanghai')
    counts = dict(network=0, process=0, outside_reads=0, outside_writes=0, sender=0)
    read_roots = (REPORTS, BASE / 'fresh-report', BASE / 'fresh-report-proof', run,
                  Path(sys.base_prefix).resolve(), Path(sysconfig.get_path('stdlib')).resolve())

    def audit(event, args):
        if event.startswith('socket.'):
            counts['network'] += 1
            raise PermissionError('NETWORK_FORBIDDEN')
        if event.startswith(('subprocess.', 'os.exec', 'os.posix_spawn')) or event in ('os.system', 'os.fork'):
            counts['process'] += 1
            raise PermissionError('PROCESS_FORBIDDEN')
        if event == 'open':
            name, mode, flags = args
            if isinstance(name, int):
                return  # fdopen only follows the path-checked os.open calls here.
            path = Path(os.fsdecode(name)).resolve()
            writing = any(c in (mode or '') for c in 'wax+') or bool(flags & (
                os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            permitted = path.is_relative_to(run) if writing else (
                path in (ALERT, Path(__file__)) or any(path.is_relative_to(root) for root in read_roots))
            if not permitted:
                counts['outside_writes' if writing else 'outside_reads'] += 1
                raise PermissionError('OUTSIDE_LOCAL_REVIEW_ALLOWLIST')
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
    sys.path[:0] = [str(REPORTS / 'candidate'), str(BASE / 'fresh-report-proof/10_scripts'),
                   str(BASE / 'fresh-report/10_scripts'), str(REPORTS / 'tests')]
    import operating_report as O
    import report_render_context as C
    import reporting_snapshot as S
    import reporting_dimensions as D
    import support as H

    freeze_raw = (REPORTS / 'FREEZE.json').read_bytes()
    freeze = json.loads(freeze_raw)
    watched = [REPORTS / row['path'] for row in freeze['immutable_files']]
    watched += [REPORTS / 'FREEZE.json', Path(S.__file__), Path(D.__file__), ALERT]
    watched += [p for p in H.HISTORY.rglob('*') if p.is_file()]
    before = {str(p): sha(p.read_bytes()) for p in watched}
    assert all(before[str(REPORTS / row['path'])] == row['sha256'] for row in freeze['immutable_files'])
    assert before[str(ALERT)] == '2d8e7d9662433ca7721cee82abf351f54a2c94213b6a511b677f6b3e00aa3da9'
    original = H.real_report()
    end = S.stamp(original['window']['end'])
    now = S.stamp(original['generated_at'])

    def annotations(root):
        data = {'consumer': {'status': 'VERIFIED', 'readback_verified': True},
            'lifecycle': {'token_lifecycle': {'issued_at': (now - timedelta(days=1.4)).isoformat()}},
            'pending': {'count': 0, 'bytes': 0},
            'dispositions': {'schema': 'development_result_dispositions_v1', 'entries': {}}}
        for key, value in data.items():
            H.write(root / C.SOURCE_PATHS[key], value)

    class NeverSender:
        def preflight(self, *args):
            counts['sender'] += 1
            raise AssertionError('NO_SENDER_PREFLIGHT_EXPECTED')

        def __call__(self, *args):
            counts['sender'] += 1
            raise AssertionError('NO_SENDER_CALL_EXPECTED')

    def request_error(root):
        raw = (O.directory(root, end) / 'revisions/0002.md').read_bytes()
        try:
            O.request_correction(root, end=end, revision=2, expected_md_sha256=sha(raw), now=now)
        except ValueError as exc:
            return str(exc)
        raise AssertionError('UNCUSTODIED_LEGACY_REVISION_ACCEPTED')

    def history_boundary():
        root = run / 'history-boundary'
        folder = H.history_copy(root)
        assert O.read_ready(folder, end) is None
        assert not (folder / 'revision_delivery').exists()
        stored = (folder / 'revisions/0002.md').read_text()
        with patch.object(O, 'render_markdown', return_value=stored):
            assert O.read_ready(folder, end) is None
        error = request_error(root)
        pointer = (folder / 'current.json').read_bytes()
        try:
            O.generate(root, end=end, now=now, existing_only=True,
                       collector=lambda *a, **k: (_ for _ in ()).throw(AssertionError('NO_COLLECTOR')))
        except ValueError as exc:
            assert str(exc) == 'PREVIOUS_REPORT_NOT_READY'
        else:
            raise AssertionError('EXISTING_ONLY_DID_NOT_FAIL_CLOSED')
        assert pointer == (folder / 'current.json').read_bytes()
        H.point_to(folder, 1)
        ready = O.read_ready(folder, end)
        assert ready is not None and ready[0]['revision'] == 1
        assert ready[1] == (H.HISTORY / 'delivery_message.md').read_bytes()
        return {'actual_revision_2_ready': False, 'equal_rerender_cannot_bypass_custody': True,
                'explicit_revision_2_correction_error': error, 'existing_only_fail_closed': True,
                'exact_revision_1_main_custody_ready': True}

    def pure_rendering():
        root = run / 'pure-rendering'
        annotations(root)
        report = H.freeze(root)
        persisted = S.json_bytes(report)
        compact = O._compact_operating_markdown(report)
        standard = O.render_markdown(report)
        short = copy.deepcopy(report)
        short.pop('seven_dimensions')
        short['current_state']['research_supply'] = {}
        short_before = O.render_markdown(short)
        for key in ('consumer', 'lifecycle', 'pending', 'dispositions'):
            H.write(root / C.SOURCE_PATHS[key], b'NOT_JSON_AFTER_FREEZE')
        with H.forbid_render_io(O, S):
            assert standard == O.render_markdown(json.loads(persisted))
            assert compact == O._compact_operating_markdown(report)
            with patch.object(O, '_compact_operating_markdown', side_effect=AssertionError('UNEXPECTED_COMPACT')):
                assert short_before == O.render_markdown(short)
            assert 'UNBOUND_DISPLAY' in O.render_markdown(original)
        assert persisted == S.json_bytes(report)
        assert O.closed_fact_identity(report) == O.closed_fact_identity(original)
        return {'source_and_clock_changes_do_not_change_bytes': True,
                'full_and_compact_and_legacy_no_io': True, 'input_not_mutated': True,
                'closed_fact_identity_unchanged': True, 'body_characters': len(standard),
                'body_sha256': sha(standard.encode())}

    def bad_new_context():
        root = run / 'bad-new-context'
        annotations(root)
        H.history_copy(root)
        report = H.freeze(root)
        folder = H.publish_fixture(root, report, O)
        assert O.read_ready(folder, end) is not None
        report['render_context']['sha256'] = '0' * 64
        H.write(folder / 'revisions/0002.json', report)
        H.point_to(folder, 2)
        with patch.object(O, '_correction_delivery_bound', side_effect=AssertionError('NO_CUSTODY_FALLBACK')):
            assert O.read_ready(folder, end) is None
        try:
            O._revision(folder, end, 2)
        except C.RenderContextError as exc:
            error = str(exc)
        else:
            raise AssertionError('BAD_CONTEXT_CORRECTION_ACCEPTED')
        return {'new_context_no_legacy_fallback': True, 'correction_error': error}

    def legacy_correction_json_drift():
        # Synthetic custody records exist only in memory, never as channel receipts.
        files = {str(p.relative_to(H.HISTORY)): p.read_bytes()
                 for p in H.HISTORY.rglob('*') if p.is_file()}
        class MemoryPath:
            def __init__(self, name=''):
                self.name = name
            def __truediv__(self, other):
                return MemoryPath('/'.join(x for x in (self.name, str(other)) if x))
            def read_bytes(self):
                if self.name not in files:
                    raise FileNotFoundError(self.name)
                return files[self.name]
        folder = MemoryPath()
        body, raw = files['revisions/0002.md'], files['revisions/0002.json']
        baseline = H.real_report(1)
        request = dict(schema=O.CORRECTION_SCHEMA, report_id=original['report_id'], revision=2,
            job_id=O.JOB_ID, json_sha256=sha(raw), message_sha256=sha(body),
            seal_sha256=sha(files['seal.json']), source_identity=original['source_identity'],
            closed_fact_sha256=O.closed_fact_identity(original), baseline_revision=1,
            baseline_json_sha256=sha(files['revisions/0001.json']),
            baseline_closed_fact_sha256=O.closed_fact_identity(baseline),
            trigger='EXPLICIT_READABILITY_CORRECTION', destination_identity=None,
            initial_delivery_sha256=None, review_fixture_only=True)
        request['request_id'] = O.digest(O._request_binding(request))
        request_raw = S.json_bytes(request)
        intent = dict(report_id=original['report_id'], revision=2, job_id=O.JOB_ID,
            message_sha256=sha(body), request_id=request['request_id'], request_sha256=sha(request_raw),
            destination_identity='e' * 64, review_fixture_only=True)
        intent_raw = S.json_bytes(intent)
        terminal = dict(report_id=original['report_id'], revision=2, message_sha256=sha(body),
            status='UNKNOWN', intent_sha256=sha(intent_raw), request_id=request['request_id'],
            review_fixture_only=True)
        for name, value in (('request.json', request_raw), ('intent.json', intent_raw),
                            ('terminal.json', S.json_bytes(terminal)), ('message.md', body)):
            files['revision_delivery/0002/' + name] = value
        with patch.object(O, '_safe_file', side_effect=lambda p: p.read_bytes()):
            O._validate_request(folder, end, request)
            assert O.read_ready(folder, end) is not None
            changed = copy.deepcopy(original)
            changed['metrics']['engineering_failures']['value'] = 7
            files['revisions/0002.json'] = S.json_bytes(changed)
            pointer = json.loads(files['current.json'])
            pointer['json']['sha256'] = sha(files['revisions/0002.json'])
            files['current.json'] = S.json_bytes(pointer)
            try:
                O._validate_request(folder, end, request)
            except ValueError as exc:
                rejected = str(exc)
            else:
                raise AssertionError('FULL_CORRECTION_VALIDATOR_DID_NOT_REJECT_DRIFT')
            ready = O.read_ready(folder, end)
            assert ready is not None and ready[0]['metrics']['engineering_failures']['value'] == 7
        return {'finding_reproduced': True, 'fixture_is_in_memory_not_current_hub_state': True,
            'original_request_fully_validated': True, 'correction_validator_rejects_drift': rejected,
            'legacy_read_ready_accepts_changed_json': True, 'stored_md_and_custody_unchanged': True,
            'actual_current_revision_2_has_no_such_custody': True}

    # Only the collector/project boundary is doubled. All revision, queue, custody
    # and rendering behavior below executes the frozen candidate functions.
    def generated(root, *, material_change, revise=True, if_changed=False):
        token = {'source_watermarks': copy.deepcopy(original['source_watermarks'])}
        def projection(value, *, as_of, generated_at, revision):
            assert value is token
            report = copy.deepcopy(original)
            for field in ('supersedes_revision', 'revision_trigger', 'render_context', 'delivery_migration', 'seal'):
                report.pop(field, None)
            report.update(as_of=S.iso(as_of), generated_at=S.iso(generated_at), revision=revision)
            if material_change:
                report['metrics']['engineering_failures'].update(value=1, observed_count=1, numerator=1)
                report['seven_dimensions']['retrospective']['1d']['metrics']['engineering_failures'].update(value=1, observed=1)
            return report
        with patch.object(O, 'project_report', side_effect=projection):
            return O.generate(root, end=end, now=now, revise=revise, if_changed=if_changed,
                collector=lambda *a, **k: token, publish_compat=False)

    def migration(material_change, *, ready_control=False):
        name = ('ready-control' if ready_control else 'unready-legacy') + ('-material' if material_change else '-display')
        root = run / name
        folder = H.history_copy(root)
        annotations(root)
        if ready_control:
            H.point_to(folder, 1)
        before_old = {p.name: p.read_bytes() for p in (folder / 'revisions').iterdir()}
        main_bytes = (folder / 'delivery.json').read_bytes()
        assert (O.read_ready(folder, end) is not None) == ready_control
        produced = generated(root, material_change=material_change)
        assert produced['revision'] == 3 and O.read_ready(folder, end) is not None
        for name, raw in before_old.items():
            assert (folder / 'revisions' / name).read_bytes() == raw
        pending = list((folder / 'revision_delivery').glob('*/request.json'))
        changed = O.closed_fact_identity(produced) != O.closed_fact_identity(original)
        result = {'prior_current_ready': ready_control, 'new_revision': produced['revision'],
            'new_revision_ready': True, 'synthetic_material_change': material_change,
            'changed_closed_facts_from_actual_revision_2': changed,
            'supersedes_revision': produced.get('supersedes_revision'),
            'automatic_correction_request_count': len(pending), 'old_revision_bytes_unchanged': True}
        if ready_control:
            assert material_change and len(pending) == 1
            request = H.load(pending[0])
            O._validate_request(folder, end, request)
            assert request['trigger'] == 'MATERIAL_FACT_CORRECTION'
            result['correction_baseline_revision'] = request['baseline_revision']
        else:
            assert not pending
            if material_change:
                assert changed
                unchanged = generated(root, material_change=True, if_changed=True)
                assert unchanged['revision'] == 3
                receipt = O.deliver(root, sender=NeverSender(), now=lambda: end + timedelta(minutes=10),
                    sleep=lambda _: (_ for _ in ()).throw(AssertionError('NO_SLEEP')), monotonic=lambda: 0)
                assert receipt['status'] == 'SENT' and receipt['revision'] == 1
                assert O.deliver_corrections(root, sender=NeverSender(), now=lambda: now) == []
                assert main_bytes == (folder / 'delivery.json').read_bytes()
                result.update(finding_reproduced=True, second_if_changed_revision=unchanged['revision'],
                    main_still_revision=receipt['revision'], correction_lane_empty=True, sender_calls=counts['sender'])
        return result

    results = []
    for name, callback in (
        ('legacy_custody_and_explicit_correction_boundary', history_boundary),
        ('pure_frozen_rendering', pure_rendering),
        ('invalid_new_context_no_custody_escape', bad_new_context),
        ('legacy_correction_custody_json_drift', legacy_correction_json_drift),
        ('unready_legacy_material_revision_loses_automatic_correction', lambda: migration(True)),
        ('ready_legacy_material_revision_control', lambda: migration(True, ready_control=True)),
        ('display_only_migration_control', lambda: migration(False))):
        try:
            results.append({'probe': name, 'result': callback()})
        except Exception as exc:
            results.append({'probe': name, 'unexpected_error': type(exc).__name__ + ':' + str(exc),
                            'traceback': traceback.format_exc(limit=5)})
    alert = json.loads(ALERT.read_bytes())
    selected = [{k: row[k] for k in ('timestamp', 'action', 'confirmed_sent_receipt', 'issues')}
                for row in alert['rows']]
    unchanged = before == {str(p): sha(p.read_bytes()) for p in watched}
    print(json.dumps({'review': 'bounded-reports-independent-review', 'frozen_manifest_sha256': sha(freeze_raw),
        'candidate_deployed': False, 'formal_acceptance': False,
        'os_network_denial_verified': True, 'os_writes_limited_to_review_run': True,
        'counts': counts, 'probes': results, 'historical_alert_rows': selected,
        'source_and_newton_freeze_unchanged': unchanged, 'identities': before,
        'collector_project_boundary_doubled_not_live_collection': True}, indent=2))
    return int(not unchanged or any(counts.values()) or any('unexpected_error' in x for x in results))


if __name__ == '__main__':
    raise SystemExit(child(Path(sys.argv[2]).resolve()) if sys.argv[1:2] == ['--child'] else parent())
