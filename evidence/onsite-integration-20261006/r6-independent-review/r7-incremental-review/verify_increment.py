"""Same independent review: two R6 counterexamples and affected R7 checks only."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REVIEW = HERE.parent
BASE = REVIEW.parent
R6 = BASE / 'runtime-r6/evidence/runtime-state-adoption-r6-20261006'
R7 = BASE / 'runtime-r7/evidence/runtime-state-adoption-r7-20261006'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name, path):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


def verify_custody():
    manifest = json.loads((R7 / 'delivery-manifest.json').read_bytes())
    assert len(manifest['files']) == 9 and sum(r['size_bytes'] for r in manifest['files']) == 61615
    for row in manifest['files']:
        path = R7 / Path(row['path']).relative_to('evidence/runtime-state-adoption-r7-20261006')
        raw = path.read_bytes()
        assert len(raw) == row['size_bytes'] and sha(raw) == row['sha256'], row['path']
    index = json.loads((R7 / 'source-index.json').read_bytes())
    dep = index['adjacent_constructor_dependency']
    raw = (R7 / dep['materialize_relative_path']).read_bytes()
    assert len(raw) == dep['size_bytes'] and sha(raw) == dep['sha256']
    assert raw == (R6 / 'candidate/observer_patch.py').read_bytes()
    for row in index['independent_counterexample_originals']['files']:
        raw = (REVIEW / row['path']).read_bytes()
        assert len(raw) == row['size_bytes'] and sha(raw) == row['sha256'], row['path']
    for row in index['six_unchanged_runtime_sources']:
        raw = (R6 / 'fixed-external' / Path(row['path']).name).read_bytes()
        assert len(raw) == row['size_bytes'] and sha(raw) == row['sha256']
    for name, key in (('installer', 'installer_sha256'), ('adopt_r2', 'adopt_r2_sha256')):
        assert sha((R6 / 'original-helpers' / (name + '.py')).read_bytes()) == index['original_installer_helpers'][key]
    return {'payload_commit': manifest['commit'], 'manifest_sha256': sha((R7 / 'delivery-manifest.json').read_bytes()),
            'payloads': 9, 'bytes': 61615, 'old_review_commit': index['independent_counterexample_originals']['commit'],
            'old_review_four_files_unchanged': True, 'observer_dependency_matches': True,
            'six_external_and_two_helper_pins_match': True,
            'metadata_local_sha256': {n: sha((R7 / n).read_bytes()) for n in ('delivery-manifest.json', 'publication-readback.json')}}


CUSTODY = verify_custody()
# Reuse this reviewer's frozen fixture, not the author's 20/11-case suites.
F = load('fixed_independent_r6_fixture', REVIEW / 'bounded_review.py')
OLD_IMAGES = F.I
I = load('independent_r7_images', R7 / 'candidate/prepare_images.py')
T = load('independent_r7_transaction', R7 / 'candidate/state_transaction.py')
F.I, F.T, F.HERE = I, T, HERE
IO, LOCKS, O = F.IO, F.LOCKS, F.O
assert I.OLD_HOOK == IO.FUNCTION
assert I.FILE_TARGETS == T.FILE_TARGETS == OLD_IMAGES.FILE_TARGETS


def snapshot(root):
    return {str(p.relative_to(root)): (sha(p.read_bytes()), p.stat().st_mode, p.stat().st_uid)
            for p in root.rglob('*') if p.is_file()}


def journal_paths(root):
    return {p.name for p in (root / T.REPORT).glob('transaction-*.json')}


def expect_error(action, expected):
    try:
        action()
    except ValueError as exc:
        assert expected in str(exc), str(exc)
        return str(exc)
    raise AssertionError('Expected refusal: ' + expected)


def reject_install(root, images, pins, outer, reason):
    before, journals = snapshot(root), journal_paths(root)
    error = expect_error(lambda: T.install(root, images, pins, IO, LOCKS, outer=outer), reason)
    assert snapshot(root) == before and journal_paths(root) == journals
    assert not (root / I.PREFIX).exists()
    return {'error': error, 'runtime_target_writes': 0, 'new_transaction_journals': 0}


def run_case(kind):
    with tempfile.TemporaryDirectory(prefix='synthetic-', dir=HERE) as name:
        root = Path(name)
        images, pins, outer = F.fixture(root)
        original_bytes = {n: (root / n).read_bytes() for n in T.BASE}
        if kind == 'original_race':
            original = T.current_base
            changed = b'# newer receiver after fixed baseline check\n'
            writes = []
            def check_then_change(r):
                before = original(r)
                IO.atomic(r / '10_scripts/hub_github_delivery.py', changed)
                return before
            def tracked_atomic(p, raw, mode=0o600):
                writes.append(str(p.relative_to(root)))
                return IO.atomic(p, raw, mode)
            T.current_base = check_then_change
            journals = journal_paths(root)
            try:
                error = expect_error(lambda: T.install(root, images, pins,
                    types.SimpleNamespace(atomic=tracked_atomic), LOCKS, outer=outer), 'VERIFIED_BASE_CHANGED')
            finally:
                T.current_base = original
            assert (root / '10_scripts/hub_github_delivery.py').read_bytes() == changed
            assert not writes and journal_paths(root) == journals and not (root / I.PREFIX).exists()
            return {'case': kind, 'error': error, 'installer_atomic_calls': 0,
                    'late_bytes_preserved': True, 'new_transaction_journals': 0}
        if kind == 'backup_window_race':
            changed = b'# newer receiver after backup sampling\n'
            original = IO.atomic
            trigger = 'preimage-' + sha(original_bytes[T.REPORT + '/receipt.json']) + '.bin'
            def backup_then_change(p, raw, mode=0o600):
                original(p, raw, mode)
                if p.name == trigger:
                    original(root / '10_scripts/hub_github_delivery.py', changed)
            journals = journal_paths(root)
            error = expect_error(lambda: T.install(root, images, pins,
                types.SimpleNamespace(atomic=backup_then_change), LOCKS, outer=outer), 'VERIFIED_BASE_CHANGED')
            assert (root / '10_scripts/hub_github_delivery.py').read_bytes() == changed
            assert not (root / I.PREFIX).exists() and journal_paths(root) == journals
            for n, raw in original_bytes.items():
                assert (root / T.REPORT / ('preimage-' + sha(raw) + '.bin')).read_bytes() == raw
            return {'case': kind, 'error': error, 'runtime_target_writes': 0,
                    'backups_are_verified_original_bytes': True, 'late_bytes_preserved': True}
        if kind == 'snapshot_read_mutation':
            target = root / '10_scripts/hub_github_delivery.py'
            original = Path.read_bytes
            def read_then_change(p):
                raw = original(p)
                if p == target:
                    IO.atomic(target, b'# changed during snapshot observation\n')
                return raw
            Path.read_bytes = read_then_change
            try:
                error = expect_error(lambda: T.file_snapshot(target), 'SNAPSHOT_CHANGED')
            finally:
                Path.read_bytes = original
            return {'case': kind, 'error': error, 'mutation_rejected': True}
        if kind == 'original_stale_release':
            key = I.PREFIX + '/release.json'
            images[key] += b'\n'
            pins[key] = sha(images[key])
            return {'case': kind, **reject_install(root, images, pins, outer, 'EXACT_OBSERVER_LAUNCH_GRAPH')}
        if kind == 'affected_observer_checks':
            helper_images = dict(images)
            key = I.PREFIX + '/parent_launch.py'
            helper_images[key] += b'\n'
            helper_pins = dict(pins)
            helper_pins[key] = sha(helper_images[key])
            helper = reject_install(root, helper_images, helper_pins, outer, 'EXACT_OBSERVER_LAUNCH_GRAPH')
            body_images = dict(images)
            key = '10_scripts/hub_cognitive_observer.py'
            body_images[key] += b'\n# unexpected observer-body edit\n'
            body_pins = dict(pins)
            body_pins[key] = sha(body_images[key])
            body = reject_install(root, body_images, body_pins, outer, 'EXACT_ORIGINAL_OBSERVER_BODY')
            return {'case': kind, 'stale_parent_launcher': helper, 'changed_original_body': body}
        if kind == 'coherent_rebuild_positive':
            sources = {n: images[n] for n in I.SOURCE_PATHS}
            args = (root, original_bytes['09_configs/github-delivery/receiver.json'],
                    original_bytes['10_scripts/hub_cognitive_observer.py'], sources,
                    {n: sha(b) for n, b in sources.items()})
            old, oldpins = OLD_IMAGES.build(*args, observer_patcher=O, old_function=IO.FUNCTION,
                reader_entry=sys.executable, reader_sha=sha(Path(sys.executable).resolve().read_bytes()))
            assert old == images and oldpins == pins
            # Check exact unchanged public normal graph at proposed root, using
            # synthetic config only; not actual interpreter/config qualification.
            public, _ = I.build(Path('/opt/quant-fabric'), *args[1:], observer_patcher=O, old_function=IO.FUNCTION)
            manifest = json.loads((R6 / 'delivery-manifest.json').read_bytes())
            public_pins = {Path(r['path']).name: (r['size_bytes'], r['sha256']) for r in manifest['files'] if '/candidate/' in r['path']}
            source_index = json.loads((R6 / 'source-index.json').read_bytes())
            public_pins.update({Path(r['path']).name: (r['size_bytes'], r['sha256']) for r in source_index['six_unchanged_runtime_sources']})
            public_rows = {n: b for n, b in public.items() if n not in ('09_configs/github-delivery/receiver.json', T.REPORT + '/receipt.json')}
            assert len(public_rows) == 14
            assert all((len(b), sha(b)) == public_pins[Path(n).name] for n, b in public_rows.items())
            key = I.PREFIX + '/release.json'
            images[key] += b'\n'
            pins[key] = sha(images[key])
            observer_key = '10_scripts/hub_cognitive_observer.py'
            images[observer_key] = O.patch(original_bytes[observer_key], IO.FUNCTION,
                                           pins[key], pins[I.PREFIX + '/parent_launch.py'])
            pins[observer_key] = sha(images[observer_key])
            I.validate(root, images)
            result = T.install(root, images, pins, IO, LOCKS, outer=outer)
            assert result['status'] == 'COMMITTED'
            return {'case': kind, 'normal_16_images_equal_R6': True, 'normal_public_14_pins_match_frozen_R6': True,
                    'coherently_regenerated_observer_install': result['status']}
        if kind == 'normal_commit_recover_inverse':
            shield = T.history_shield(root)
            result = T.install(root, images, pins, IO, LOCKS, outer=outer)
            path = Path(result['transaction_path'])
            before = snapshot(root)
            recovery = T.recover(root, path, IO, LOCKS, outer=outer)
            assert recovery['verified_state'] == 'COMMITTED' and snapshot(root) == before
            journal = json.loads(path.read_bytes())
            for row in journal['targets']:
                if row['path'] in T.BASE:
                    raw = original_bytes[row['path']]
                    assert row['before']['sha256'] == sha(raw)
                    assert (root / T.REPORT / ('preimage-' + sha(raw) + '.bin')).read_bytes() == raw
            forward_bytes = path.read_bytes()
            inverse = T.inverse(root, path, IO, LOCKS, outer=outer)
            assert inverse['status'] == 'COMMITTED' and path.read_bytes() == forward_bytes
            assert not (root / I.PREFIX).exists() and T.history_shield(root) == shield
            for n, raw in original_bytes.items():
                if n != T.REPORT + '/receipt.json':
                    assert (root / n).read_bytes() == raw
            inverse_path = Path(inverse['transaction_path'])
            before = snapshot(root)
            assert T.recover(root, inverse_path, IO, LOCKS, outer=outer)['verified_state'] == 'COMMITTED'
            assert snapshot(root) == before
            return {'case': kind, 'install': result['status'], 'committed_recovery_writes': 0,
                    'before_and_backup_bytes_match': True, 'inverse': inverse['status'],
                    'inverse_committed_recovery_writes': 0, 'original_history_preserved': True}
        if kind == 'shutdown_unknown_recovery':
            def interrupted(p, raw, mode=0o600):
                if p.name == 'state_gateway.py':
                    raise F.Shutdown('synthetic clean pre-replace stop')
                return IO.atomic(p, raw, mode)
            try:
                T.install(root, images, pins, types.SimpleNamespace(atomic=interrupted), LOCKS, outer=outer)
                raise AssertionError('expected interruption')
            except F.Shutdown:
                pass
            path = next(p for p in (root / T.REPORT).glob('transaction-*.json') if p.name != 'transaction-' + T.PRIOR + '.json')
            unknown = root / '10_scripts/hub_github_delivery.py'
            IO.atomic(unknown, b'# current unknown receiver: preserve\n')
            before = snapshot(root)
            error = expect_error(lambda: T.recover(root, path, IO, LOCKS, outer=outer), 'UNKNOWN_FILE_OR_MODE')
            assert before == snapshot(root)
            # Test-only restoration of synthetic baseline enables the recognized
            # state control. No production restore or retry is performed.
            IO.atomic(unknown, original_bytes['10_scripts/hub_github_delivery.py'])
            recognized = T.recover(root, path, IO, LOCKS, outer=outer)
            assert recognized['status'] == 'RECOVERED_ROLLBACK' and not (root / I.PREFIX).exists()
            for n, raw in original_bytes.items():
                assert (root / n).read_bytes() == raw
            return {'case': kind, 'unknown_error': error, 'unknown_recovery_writes': 0,
                    'recognized_recovery': recognized['status']}
        raise AssertionError(kind)


def main():
    kinds = ('original_race', 'original_stale_release', 'backup_window_race', 'snapshot_read_mutation',
             'affected_observer_checks', 'coherent_rebuild_positive', 'normal_commit_recover_inverse',
             'shutdown_unknown_recovery')
    results = [run_case(k) for k in kinds]
    final = verify_custody()
    assert final == CUSTODY and not list(HERE.glob('synthetic-*'))
    result = {'custody': CUSTODY, 'cases': results, 'scenario_count': len(results),
              'local_interpreter': sys.version.split()[0], 'old_author_suites_run': False,
              'kernel_or_runtime_chain_run': False, 'candidate_modified': False, 'Hub_access': False}
    (HERE / 'evidence.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
