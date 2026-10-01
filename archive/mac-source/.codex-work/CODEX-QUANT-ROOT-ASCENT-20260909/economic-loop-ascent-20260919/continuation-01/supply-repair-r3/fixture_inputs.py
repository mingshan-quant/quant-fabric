"""Portable path adapter over hash-identical retained fixture bytes."""
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent


def inputs():
    values = json.loads((B / 'fixtures/inputs.json').read_bytes())
    for ref in values[1].values():
        path = B / ref['path']
        if hashlib.sha256(path.read_bytes()).hexdigest() != ref['sha256']:
            raise ValueError('portable_fixture_hash')
        ref['path'] = str(path)
    return tuple(values)
