"""Bounded Linux filesystem/sandbox proof; no model or production-state writes."""
from datetime import datetime, timezone
import errno
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from unittest import mock

import deploy as D


def main():
    base = Path(__file__).resolve().parent
    if not base.is_relative_to(Path('/opt/quant-fabric/04_reports')):
        raise SystemExit('Hub report fixture scope required')
    results = {}
    with tempfile.TemporaryDirectory(prefix='host-smoke-', dir=base) as directory:
        fixture = Path(directory)
        target = fixture / 'cas.txt'
        D.replace(target, None, b'preimage\n')
        D.replace(target, b'preimage\n', b'candidate\n')
        assert target.read_bytes() == b'candidate\n'
        try:
            D.replace(target, b'wrong-before\n', b'bad\n')
        except ValueError:
            pass
        else:
            raise AssertionError('CAS drift did not fail')
        assert target.read_bytes() == b'candidate\n'
        with mock.patch.object(D, 'sync_parent', side_effect=OSError('post-rename injection')):
            try:
                D.replace(target, b'candidate\n', b'post-rename\n')
            except OSError:
                pass
            else:
                raise AssertionError('injection did not occur')
        assert target.read_bytes() == b'post-rename\n'
        D.replace(target, b'post-rename\n', b'preimage\n')
        assert target.read_bytes() == b'preimage\n'
        D.replace(target, b'preimage\n', None)
        assert not target.exists()
        results['real_filesystem_cas_restore'] = True

        control = fixture / 'protected'
        output = fixture / 'output'
        control.mkdir(mode=0o700)
        output.mkdir()
        marker = control / 'identity.txt'
        marker.write_text('immutable-fixture\n')
        code = """import errno,json,pathlib,sys
p=pathlib.Path(sys.argv[1]);out=pathlib.Path(sys.argv[2])
assert (p/'identity.txt').read_text()=='immutable-fixture\\n'
try:
 (p/'forbidden').write_text('must not be created')
except OSError as e:
 assert e.errno in (errno.EROFS,errno.EACCES),str(e)
 denied=e.errno
else:
 raise AssertionError('read-only mount did not prevent write')
(out/'proof.json').write_text(json.dumps({'readable':True,'write_denied_errno':denied}))
"""
        unit = 'qf-settlement-sandbox-smoke-' + fixture.name[-8:]
        args = ['systemd-run', '--wait', '--pipe', '--collect', '--unit=' + unit,
                '--property=RuntimeMaxSec=20', '--property=MemoryMax=128M',
                '--property=CPUQuota=20%', '--property=ProtectSystem=strict',
                '--property=ProtectHome=yes', '--property=PrivateNetwork=yes',
                '--property=ReadWritePaths=' + str(fixture),
                '--property=ReadOnlyPaths=' + str(control),
                sys.executable, '-B', '-c', code, str(control), str(output)]
        run = subprocess.run(args, capture_output=True, text=True, timeout=35)
        assert run.returncode == 0, run.stderr[-2000:]
        assert not (control / 'forbidden').exists()
        assert marker.read_text() == 'immutable-fixture\n'
        results['systemd_nested_read_only'] = json.loads((output / 'proof.json').read_text())
        results['native_unit_exit'] = run.returncode
        results['native_stderr'] = run.stderr[-2000:]
    results.update(at_utc=datetime.now(timezone.utc).isoformat(), host=socket.gethostname(),
                   interpreter=sys.executable, python=sys.version, isolated=True,
                   economic_calls=0, production_state_changed=False,
                   source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    data = D.R.encoded(results)
    D.R.freeze(base / ('host-smoke-' + D.R.sha(data)[:16] + '.json'), data)
    print(data.decode())


if __name__ == '__main__':
    main()
