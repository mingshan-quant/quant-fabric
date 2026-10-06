"""Independent bounded synthetic checks. No candidate edits or runtime dispatch."""
import ast
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import types

HERE = Path(__file__).resolve().parent
PKG = HERE.parent / 'runtime-r6/evidence/runtime-state-adoption-r6-20261006'
sys.dont_write_bytecode = True


def load(name, path):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


I = load('independent_images', PKG / 'candidate/prepare_images.py')
O = load('independent_patch', PKG / 'candidate/observer_patch.py')
T = load('independent_transaction', PKG / 'candidate/state_transaction.py')
IO, LOCKS = T.modules(PKG / 'original-helpers/installer.py', PKG / 'original-helpers/adopt_r2.py')
GUARD = load('independent_filter', PKG / 'candidate/os_guard.py')


class Shutdown(BaseException):
    pass


def fixture(root):
    text = (PKG / 'candidate/hub_cognitive_observer.py').read_text()
    tree = ast.parse(text)
    hook = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run_github_delivery_consumer')
    # Restore only the exact original hook, then require the indexed old bytes.
    lines = text.splitlines(keepends=True)
    old_observer = (''.join(lines[:hook.lineno - 1]) + IO.FUNCTION.lstrip('\n') + ''.join(lines[hook.end_lineno:])).encode()
    assert len(old_observer) == 39226 and sha(old_observer) == O.BASE_SHA
    old_config = I.encoded({'schema': 'quant-fabric/hub-github-receiver-config/1',
                           'enabled': True, 'production_execution': False, 'synthetic': 'NO_SECRET'})
    sources = {}
    for name in I.ORDER:
        folder = 'candidate' if name in ('reader_process.py', 'state_gateway.py', 'hub_github_delivery.py') else 'fixed-external'
        sources[I.PATHS[name]] = (PKG / folder / name).read_bytes()
    for name in I.HELPERS:
        folder = 'fixed-external' if name == 'trusted_parent.py' else 'candidate'
        sources[I.PREFIX + '/' + name] = (PKG / folder / name).read_bytes()
    images, pins = I.build(root, old_config, old_observer, sources,
                          {n: sha(b) for n, b in sources.items()}, observer_patcher=O,
                          old_function=IO.FUNCTION, reader_entry=sys.executable,
                          reader_sha=sha(Path(sys.executable).resolve().read_bytes()))
    before = {'10_scripts/hub_github_delivery.py': b'# synthetic baseline receiver\n',
              '10_scripts/hub_cognitive_observer.py': old_observer,
              '09_configs/github-delivery/receiver.json': old_config}
    before[T.REPORT + '/receipt.json'] = T.encoded({'transaction': T.PRIOR,
        'receiver_sha256': sha(before['10_scripts/hub_github_delivery.py']),
        'observer_sha256': sha(old_observer), 'config_sha256': sha(old_config)})
    base = {n: (len(b), sha(b), 0o755 if n.endswith('observer.py') else 0o600) for n, b in before.items()}
    for name, raw in before.items():
        IO.atomic(root / name, raw, base[name][2])
    journal = T.encoded({'schema': 'quant-fabric/github-receiver-install-transaction/3',
                        'transaction': T.PRIOR, 'status': 'COMMITTED'})
    IO.atomic(root / T.REPORT / ('transaction-' + T.PRIOR + '.json'), journal)
    IO.atomic(root / T.MARKER, T.MARKER_BYTES)
    outer = root / 'existing-outer.lock'
    IO.atomic(outer, b'')
    IO.atomic(root / '11_packages/github-delivery/receiver.lock', b'')
    T.BASE, T.PRIOR_JOURNAL_SHA = base, sha(journal)
    return images, pins, outer


def snapshot(root):
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}


def run_case(kind):
    with tempfile.TemporaryDirectory(prefix='synthetic-', dir=HERE) as name:
        root = Path(name)
        images, pins, outer = fixture(root)
        if kind == 'late_baseline_drift':
            original = T.current_base
            changed = b'# newer receiver after fixed baseline check\n'
            def check_then_change(r):
                before = original(r)
                IO.atomic(r / '10_scripts/hub_github_delivery.py', changed)
                return before
            T.current_base = check_then_change
            try:
                result = T.install(root, images, pins, IO, LOCKS, outer=outer)
            finally:
                T.current_base = original
            journal = json.loads(Path(result['transaction_path']).read_bytes())
            row = next(r for r in journal['targets'] if r['path'] == '10_scripts/hub_github_delivery.py')
            assert result['status'] == 'COMMITTED' and row['before']['sha256'] == sha(changed)
            return {'case': kind, 'status': result['status'], 'baseline_sha256': T.BASE[row['path']][1],
                    'accepted_before_sha256': row['before']['sha256'], 'late_change_overwritten':
                    (root / row['path']).read_bytes() == images[row['path']]}
        if kind == 'observer_release_mismatch':
            key = I.PREFIX + '/release.json'
            images[key] += b'\n'
            pins[key] = sha(images[key])
            I.validate(root, images)
            result = T.install(root, images, pins, IO, LOCKS, outer=outer)
            observer = images['10_scripts/hub_cognitive_observer.py'].decode()
            assert pins[key] not in observer
            observer_tree = ast.parse(observer)
            constructor = next(n for n in ast.walk(observer_tree) if isinstance(n, ast.Call)
                               and isinstance(n.func, ast.Attribute) and n.func.attr == 'BoundParent')
            embedded_pin = ast.literal_eval(constructor.args[2])
            trusted = load('independent_trusted_parent', PKG / 'fixed-external/trusted_parent.py')
            try:
                trusted.BoundParent(root, root / key, embedded_pin)
                raise AssertionError('mismatched observer must fail startup')
            except ValueError as exc:
                assert str(exc) == 'state_parent:TRUSTED_RELEASE_PIN'
            before = snapshot(root)
            recovery = T.recover(root, Path(result['transaction_path']), IO, LOCKS, outer=outer)
            assert recovery['verified_state'] == 'COMMITTED' and before == snapshot(root)
            return {'case': kind, 'status': result['status'], 'new_release_sha256': pins[key],
                    'observer_contains_installed_release_pin': False,
                    'effect': 'state_parent:TRUSTED_RELEASE_PIN', 'committed_recovery_writes': 0}
        def interrupted_atomic(path, raw, mode=0o600):
            if path.name == 'state_gateway.py':
                raise Shutdown('synthetic process stop before target replace')
            return IO.atomic(path, raw, mode)
        try:
            T.install(root, images, pins, types.SimpleNamespace(atomic=interrupted_atomic), LOCKS, outer=outer)
            raise AssertionError('expected shutdown')
        except Shutdown:
            pass
        path = next(p for p in (root / T.REPORT).glob('transaction-*.json') if p.name != 'transaction-' + T.PRIOR + '.json')
        if kind == 'unknown_recovery':
            IO.atomic(root / '10_scripts/hub_github_delivery.py', b'# current unknown receiver: preserve\n')
            before = snapshot(root)
            try:
                T.recover(root, path, IO, LOCKS, outer=outer)
                raise AssertionError('must hold unknown state')
            except ValueError as exc:
                assert 'UNKNOWN_FILE_OR_MODE' in str(exc)
                assert before == snapshot(root)
                return {'case': kind, 'result': str(exc), 'writes_during_recovery': 0}
        result = T.recover(root, path, IO, LOCKS, outer=outer)
        assert result['status'] == 'RECOVERED_ROLLBACK' and not (root / T.PREFIX).exists()
        return {'case': kind, 'result': result['status']}


def filter_result(syscall, args):
    # Execute the received classic-BPF subset against synthetic seccomp_data.
    raw = struct.pack('<iIQQQQQQQ', syscall, 0xc000003e, 0, *args)
    pc, accumulator = 0, 0
    while True:
        code, jt, jf, k = GUARD.OPS[pc]
        if code == 32:
            accumulator = struct.unpack_from('<I', raw, k)[0]
        elif code == 84:
            accumulator &= k
        elif code == 21:
            pc += jt if accumulator == k else jf
        elif code == 53:
            pc += jt if accumulator >= k else jf
        elif code == 6:
            return k
        else:
            raise AssertionError(code)
        pc += 1


def main():
    manifest = json.loads((PKG / 'delivery-manifest.json').read_bytes())
    prefix = Path('evidence/runtime-state-adoption-r6-20261006')
    assert len(manifest['files']) == 23
    for row in manifest['files']:
        raw = (PKG / Path(row['path']).relative_to(prefix)).read_bytes()
        assert len(raw) == row['size_bytes'] and sha(raw) == row['sha256']
    sources = json.loads((PKG / 'source-index.json').read_bytes())
    for row in sources['six_unchanged_runtime_sources']:
        raw = (PKG / 'fixed-external' / Path(row['path']).name).read_bytes()
        assert len(raw) == row['size_bytes'] and sha(raw) == row['sha256']
    cases = [run_case(k) for k in ('late_baseline_drift', 'observer_release_mismatch', 'shutdown_recovery', 'unknown_recovery')]
    checks = {'write_fd3': (1, [3, 0, 1, 0, 0, 0]), 'writev_fd3': (20, [3, 0, 1, 0, 0, 0]),
              'pwrite_fd3': (18, [3, 0, 1, 0, 0, 0]), 'execve': (59, [0] * 6),
              'open_write': (2, [0, 1, 0, 0, 0, 0]), 'unlink': (87, [0] * 6),
              'stdout_allowed': (1, [1, 0, 1, 0, 0, 0]), 'stderr_allowed': (1, [2, 0, 1, 0, 0, 0])}
    bpf = {name: filter_result(nr, args) for name, (nr, args) in checks.items()}
    assert all(v == (0x50000 | 13) for k, v in bpf.items() if not k.endswith('_allowed'))
    assert bpf['stdout_allowed'] == bpf['stderr_allowed'] == 0x7fff0000
    result = {'payload_commit': manifest['commit'], 'payload_hashes_match': True, 'payload_members': 23,
              'payload_bytes': sum(r['size_bytes'] for r in manifest['files']), 'external_hashes_match': True,
              'synthetic_cases': cases, 'filter_static': {'sha256': sha(GUARD.encoded_filter()),
              'instructions': len(GUARD.OPS), 'results': bpf, 'kernel_filter_run': False},
              'interpreter': sys.version.split()[0], 'production_execution': False}
    (HERE / 'bounded-evidence.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
