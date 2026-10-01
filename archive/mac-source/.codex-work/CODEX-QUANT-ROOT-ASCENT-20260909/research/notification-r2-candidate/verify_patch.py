#!/usr/bin/env python3
"""Apply only the dispatcher diff to an isolated local capture and compare bytes."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
NAME = 'canonical_delivery_notification_dispatch.py'
RELATIVE = Path('09_configs/hermes/scripts') / NAME


def main():
    pins = json.loads((HERE / 'patch_pins.json').read_text())
    patch = (HERE / 'candidate.patch').read_bytes()
    assert hashlib.sha256(patch).hexdigest() == pins['patch_sha256']
    assert set(pins['sources']) == {NAME}
    assert patch.decode().count('--- a/') == 1
    assert patch.decode().count('+++ b/') == 1
    assert 'REDACTED_RECIPIENT' not in patch.decode()
    before = (HERE / 'source' / NAME).read_bytes()
    assert hashlib.sha256(before).hexdigest() == pins['sources'][NAME]['captured_preimage_sha256']
    with tempfile.TemporaryDirectory(prefix='.patch-check-', dir=HERE) as directory:
        directory = Path(directory)
        target = directory / RELATIVE
        target.parent.mkdir(parents=True)
        target.write_bytes(before)
        result = subprocess.run(['/usr/bin/patch', '-t', '-N', '-F', '0', '-p', '1',
                                 '-d', str(directory), '-i', str(HERE / 'candidate.patch')],
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, 'OFFLINE_PATCH_APPLICATION_FAILED'
        actual = target.read_bytes()
        expected = (HERE / NAME).read_bytes()
        assert actual == expected
        assert not list(directory.rglob('*.rej'))
        assert not list(directory.rglob('*.orig'))
        compile(actual, str(target), 'exec')
    report = dict(status='PASS', touched_paths=[str(RELATIVE)], fuzzy_hunks_allowed=0,
                  resulting_bytes_match_candidate=True, syntax='PASS',
                  remote_preimage_sha256=pins['sources'][NAME]['remote_preimage_sha256'],
                  patch_sha256=pins['patch_sha256'],
                  candidate_sha256=hashlib.sha256(expected).hexdigest(),
                  remote_writes=0, real_notification_calls=0, fixture_removed=not directory.exists())
    (HERE / 'patch_verification.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
