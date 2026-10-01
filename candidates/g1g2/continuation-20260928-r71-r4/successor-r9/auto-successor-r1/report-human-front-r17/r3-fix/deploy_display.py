"""One-file render-only CAS, reversible probe; never generate or deliver a report."""
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
TARGET = ROOT / '10_scripts/operating_report.py'
BEFORE = '0ad85753a443399203e4a2d4a7d6600efbf70f469113d0ad5fc1bcd5692734ca'
AFTER = '026cc17ec05172422f70a6fd18539a5ac448eb34c873a6a3cd1c30a73d795f69'
DEPENDENCIES = {'reporting_snapshot.py': '3d00c6f7005eb71ef6a0516eee8424f06a5ffd6534c782e3c5eac6bd57e3b850',
                'reporting_dimensions.py': '27d3601f37d0d71585684787ccff5f5015286f99489bd135b056c4bbfc9ab841'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    check(path.resolve() == path and path.is_file() and path.stat().st_size <= 2097152, 'bounded_physical_input')
    return path.read_bytes()


def probe(path, payload):
    spec = importlib.util.spec_from_file_location('_display_probe_' + sha(read(path))[:12], path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Isolate optional historical live annotations, not the sealed input itself.
    module._result_dispositions = lambda: {}
    module._publication_status_line = lambda: (_ for _ in ()).throw(AssertionError('LIVE_PUBLICATION_READ'))
    original = read(payload)
    data = json.loads(original)
    rendered = module.render_markdown(data)
    check(data == json.loads(original) and len(rendered) <= 3900, 'actual_render_snapshot_bound')
    return dict(input_sha256=sha(original), code_sha256=sha(read(path)),
                characters=len(rendered), rendered_sha256=sha(rendered.encode()),
                source_identity=data['source_identity'], report_id=data['report_id'],
                snapshot_unchanged=True, generated=False, delivered=False)


def replace(path, data, mode):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.display-cas-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    check(sys.platform == 'linux' and HERE.is_relative_to(ROOT / '04_reports'), 'authorized_actual_Hub')
    sys.path.insert(0, str(ROOT / '10_scripts'))
    for name, digest in DEPENDENCIES.items():
        check(sha(read(ROOT / '10_scripts' / name)) == digest, 'unchanged_dependency:' + name)
    candidate = HERE / '10_scripts/operating_report.py'
    check(sha(read(candidate)) == AFTER, 'reviewed_candidate')
    review = json.loads(read(HERE / 'independent-results.json'))
    check(review['render_failures'] == 0 and review['input_pins_sha256']['r3-fix/10_scripts/operating_report.py'] == AFTER,
          'independent_affected_render_recheck')
    payload = ROOT / '04_reports/operating_daily/qf-daily-20261001-bj0600/revisions/0001.json'
    preimage = HERE / 'actual-preimage.py'
    mode = TARGET.stat().st_mode & 0o777
    lock = ROOT / '09_configs/.operating-report-display-maintenance.lock'
    with lock.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = read(TARGET)
        check(sha(before) == BEFORE, 'original_one_file_CAS_no_repeated_install')
        with preimage.open('xb') as saved:
            saved.write(before)
            saved.flush()
            os.fsync(saved.fileno())
        original = probe(preimage, payload)
        proposed = probe(candidate, payload)
        with tempfile.TemporaryDirectory(dir=HERE, prefix='rollback-probe-') as directory:
            scratch = Path(directory) / 'restored.py'
            replace(scratch, read(candidate), mode)
            probe(scratch, payload)
            replace(scratch, read(preimage), mode)
            restored = probe(scratch, payload)
            check(restored == original, 'restored_original_behavior_not_only_compile')
        check(read(TARGET) == before, 'no_later_writer')
        try:
            replace(TARGET, read(candidate), mode)
            actual = probe(TARGET, payload)
            check(actual == proposed, 'actual_deployed_render_readback')
        except BaseException:
            check(sha(read(TARGET)) in (BEFORE, AFTER), 'rollback_no_later_writer')
            replace(TARGET, before, mode)
            check(probe(TARGET, payload) == original, 'functional_rollback')
            raise
    receipt = dict(schema_version='display_only_deployment_v1',
        at=datetime.now(timezone.utc).isoformat(), before_sha256=BEFORE, after_sha256=AFTER,
        independent_review_sha256=sha(read(HERE / 'independent-results.json')),
        original_probe=original, candidate_probe=proposed, deployed_probe=actual,
        isolated_restore_probe=restored, sealed_json_unchanged=True,
        generated=False, delivered=False, service_restarted=False,
        acceptance_scope='INDEPENDENT_OFFLINE_SOFTWARE_RECHECK_NOT_HERMES_CANONICAL_OR_NATURAL_DELIVERY',
        next_consumer='existing Beijing 06:00 producer and 06:05 delivery; next natural cycle not yet observed')
    with (HERE / 'deployment.json').open('x') as stream:
        stream.write(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
