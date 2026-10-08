"""Persist exact native Linux CRT-C1 fixtures; never delete/retry either tree."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch


def replay(installer, root):
    root.mkdir(parents=True, exist_ok=False)
    spec = importlib.util.spec_from_file_location('crt_c1_persistent', installer)
    n = importlib.util.module_from_spec(spec); spec.loader.exec_module(n)
    parent = root / n.PARENT; parent.mkdir(parents=True, mode=0o700)
    members = {'source/synthetic.py': b'# persistent CRT-C1 synthetic evidence\n'}
    pins = {k: n.sha(v) for k, v in members.items()}
    original = n.no_replace; cancel = KeyboardInterrupt('SYNTHETIC_CRT_C1')
    count = 0; same_exception = False
    def fault(source, target):
        nonlocal count
        count += 1; original(source, target); raise cancel
    with patch.object(n, 'no_replace', side_effect=fault):
        try:
            n.stage(root, members, pins, n.parent_identity(parent))
        except KeyboardInterrupt as observed:
            same_exception = observed is cancel
        else:
            raise AssertionError('expected synthetic cancellation')
    journal = next(parent.glob('.cost-ns-journal-*'))
    terminal = n.decode((journal / 'HELD.json').read_bytes())
    result = {'installer_sha256': hashlib.sha256(installer.read_bytes()).hexdigest(),
        'root': str(root), 'journal': str(journal), 'raw_terminal': terminal,
        'inspect': n.inspect(root, journal.name), 'primary_exception_identity_preserved': same_exception,
        'no_replace_calls': count, 'target_present': (parent / n.TARGET).is_dir(),
        'body_present': (journal / 'body').exists(), 'committed_present': (journal / 'COMMITTED.json').exists(),
        'target_file_sha256': hashlib.sha256((parent / n.TARGET / 'source/synthetic.py').read_bytes()).hexdigest(),
        'journal_files': {p.name: {'size_bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
                          for p in journal.iterdir() if p.is_file()},
        'synthetic_fault': True, 'native_linux_renameat2_called': True,
        'production_execution': False, 'signature_or_resource': False, 'fixtures_retained': True}
    assert same_exception and count == 1 and result['target_present'] and not result['body_present']
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--work', required=True, type=Path)
    a = p.parse_args()
    old = Path('/workspace/source-namespace-runtime-r1-20261009/delivery/namespace_installer.py')
    fixed = Path(__file__).resolve().parent / 'namespace_installer.py'
    records = {'R1': replay(old, a.work / 'R1'), 'R2': replay(fixed, a.work / 'R2')}
    assert records['R1']['raw_terminal']['state'] == 'HELD'
    assert records['R2']['raw_terminal']['state'] == 'UNKNOWN'
    assert all(row['inspect']['state'] == 'UNKNOWN' for row in records.values())
    print(json.dumps(records, sort_keys=True, indent=2))
