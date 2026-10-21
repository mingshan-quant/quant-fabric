"""Reconstruct one frozen historical m daemon. No authority, import or deployment."""
import argparse
import hashlib
import json
import os
from pathlib import Path

BASE = 'runtime/hub/self_operating_daemon.py'
OLD = 'tests/source_fixtures/owned_v2/R12/hook/fixed_r12_tick.fragment.Source.py'
NEW = 'tools/root_ops/original_daemon/gen13_m/historical_bound/fixed_m_tick.fragment.Source.py'
PINS = {
    BASE: (191742, 'd92ddf6e370056018fca705c60fc8b3d59584ab4fd7af3936545b3dbc262db2a'),
    OLD: (37915, 'cebbf4f236f1e56f5b83495915fdc178b1406dd3c1dbf58b6340d7c7a84cdb76'),
    NEW: (42947, 'd94718b5f16d2d929c4f71bd49094c891dc1f43bf3275919557f4f263de50732'),
}
RESULT = (196774, '938615d47d063f44cfeb30fb998a1223f6e33233ad644d80699b8ee601df71fa')


def need(ok, code):
    if not ok:
        raise ValueError('historical_m_Source:' + code)


def source(root):
    root = Path(root).resolve(strict=True)
    bodies = {}
    for name, pin in PINS.items():
        p = root/name
        need(p.is_file() and not any(q.is_symlink() for q in (p, *p.parents)) and
             p.resolve().is_relative_to(root) and p.stat().st_size == pin[0], 'REGULAR_SOURCE')
        raw = p.read_bytes()
        need((len(raw), hashlib.sha256(raw).hexdigest()) == pin, 'INPUT_WHOLE')
        bodies[name] = raw
    need(bodies[BASE].count(bodies[OLD]) == 1, 'ONE_OLD_FRAGMENT')
    raw = bodies[BASE].replace(bodies[OLD], bodies[NEW], 1)
    need((len(raw), hashlib.sha256(raw).hexdigest()) == RESULT, 'EXACT_9386_WHOLE')
    compile(raw, '<historical m Source syntax only>', 'exec', dont_inherit=True)
    return raw


def rebuild(root, output):
    root = Path(root).resolve(strict=True)
    output = Path(output).absolute()
    need(output.parent.resolve(strict=True) == output.parent and not output.exists() and
         not output.is_symlink() and not output.is_relative_to(root), 'NEW_EXTERNAL_PHYSICAL_OUTPUT')
    raw = source(root)
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, 'wb', closefd=False) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(fd)
    finally:
        os.close(fd)
    return dict(bytes=len(raw), sha256=RESULT[1], Source_only=True,
                historical_expired_m_case=True, runtime_GO=False, deployed=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(rebuild(args.root, args.output), sort_keys=True))
