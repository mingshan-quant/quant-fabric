#!/usr/bin/env python3
"""Bounded, redacted timing of the installed shared proof's read-only phases."""
import hashlib
import json
from pathlib import Path
import signal
import sys
import time

sys.path.insert(0, '/opt/quant-fabric/10_scripts')
import pre_mutation_consumer_proof as proof


def timeout(signum, frame):
    raise TimeoutError('phase_deadline')


signal.signal(signal.SIGALRM, timeout)
root = Path('/opt/quant-fabric')
target = Path('/var/cache/dnf/alinux3-os.solv')
result = {'python': sys.version.split()[0], 'proof_source_sha256': hashlib.sha256(Path(proof.__file__).read_bytes()).hexdigest(), 'phases': {}}
for name, function, args in (
        ('control', proof._control_surface, (root,)),
        ('symlinks', proof._symlink_references, (target, root)),
        ('processes', proof._process_references, (target,)),
        ('open_files', proof._open_references, (target,))):
    started = time.monotonic()
    signal.alarm(12)
    try:
        value = function(*args)
        if isinstance(value, dict):
            summary = {'files': len(value.get('files', [])), 'unknowns': len(value.get('unknowns', []))}
        else:
            summary = {'hits': len(value[0]), 'unknowns': len(value[1])}
        result['phases'][name] = dict(summary, status='RETURNED')
    except Exception as exc:
        result['phases'][name] = {'status': type(exc).__name__}
    finally:
        signal.alarm(0)
        result['phases'][name]['elapsed_seconds'] = time.monotonic() - started
print(json.dumps(result, sort_keys=True))
