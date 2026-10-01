"""Read-only production smoke plus isolated cold-fixture recovery exercise."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

import batch_cleanup as b
import restore_fixture

BASE = Path(__file__).resolve().parent


def call(args, **kwargs):
    p = subprocess.run(args, capture_output=True, timeout=90, **kwargs)
    return {'argv': args, 'exit': p.returncode,
            'stdout': p.stdout.decode(errors='replace')[:8000],
            'stderr': p.stderr.decode(errors='replace')[:4000]}


def execute():
    os.umask(0o077)
    os.nice(10)
    out = {'at': b.now(), 'before': b.fs(), 'smoke': b.smoke()}
    assert (BASE/'phase-b-result.json').exists()
    dst = BASE/'isolated-restored-fixture'
    group = 'fixture-qf-r9-ctx-hvyj_8oi'
    out['cold_restore'] = restore_fixture.restore(dst, group)
    index = json.loads((BASE/'fixture-custody/custody-index.json').read_text())
    selected = [g for g in index['groups'] if Path(g['source_manifest']).parent.name == group][0]
    behavior = []
    file_count = 0
    for x in selected['items']:
        p = dst/x['path'].lstrip('/')
        if x['kind'] != 'file':
            continue
        assert b.digest(p) == x['sha256']
        file_count += 1
        if p.suffix == '.json' and x['size'] <= 5000000:
            try:
                value = json.loads(p.read_text())
                behavior.append({'path': x['path'], 'restored_sha256': x['sha256'],
                                 'consumer': 'json.loads', 'result_type': type(value).__name__})
            except (json.JSONDecodeError, UnicodeError):
                behavior.append({'path': x['path'], 'result': 'ORIGINAL_NEGATIVE_INPUT_BYTES_PRESERVED'})
    out['cold_restore']['files_rehashed'] = file_count
    out['cold_restore']['deserialization_behavior'] = behavior
    assert behavior, 'no actual restored input consumed'
    # The drill contains no original production files and can be regenerated from its custody map.
    shutil.rmtree(dst)
    out['cold_restore']['isolated_drill_removed'] = True
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', NO_COLOR='1')
    versions = []
    for runtime in [Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve(),
                    Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')]:
        result = call([str(runtime/'venv/bin/hermes'), '--version'], cwd=runtime, env=env)
        versions.append(result)
    out['preserved_hermes_cli_behavior'] = versions
    out['preserved_freqtrade_cli_behavior'] = call(
        ['/opt/quant-fabric/06_services/freqtrade/venv/bin/freqtrade', '--version'], env=env)
    out['installed_rpm_offline_query'] = call(['rpm', '-q', 'rpm', 'python3', 'systemd', 'rsyslog'])
    out['cleanup_adversarial_tests'] = call([sys.executable, '-m', 'unittest', 'discover',
                                           '-s', str(BASE), '-p', 'test_cleanup.py', '-v'], env=env)
    out['after_smoke'] = b.smoke()
    out['after'] = b.fs()
    b.put(BASE/'functional-recovery-smoke.json', out)
    print(json.dumps({'at': b.now(), 'restored_files': file_count,
                      'json_consumers': len(behavior),
                      'hermes_exits': [x['exit'] for x in versions],
                      'freqtrade_exit': out['preserved_freqtrade_cli_behavior']['exit'],
                      'tests_exit': out['cleanup_adversarial_tests']['exit']}))


if __name__ == '__main__':
    execute()
