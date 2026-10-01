"""Bounded local source/ZIP integrity checks and public official references."""
import ast
import hashlib
import json
import subprocess
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
MISSION = HERE.parent.parent
OFFICIAL = ('commands/cli_options.py', 'commands/arguments.py',
            'configuration/configuration.py', 'configuration/environment_vars.py',
            'configuration/load_config.py', 'wallets.py', 'misc.py',
            'util/dry_run_wallet.py', 'optimize/optimize_reports/optimize_reports.py')
METHODS = ('_write_public_freqtrade_config', '_run_structured_backtest',
           '_deep_merge_preserve', '_write_json_config_preserve',
           '_freqtrade_execution_command')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    records = {'observed_at': datetime.now(timezone.utc).isoformat(), 'workers': {}, 'official': []}
    for version, directory in ((104, 'worker-transport'), (106, 'worker-v106')):
        base = MISSION / directory
        source_path = base / 'local_worker_client.py'
        source = source_path.read_bytes()
        manifest_path = base / f'local-worker-client_windows_v1_v{version}_manifest.json'
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
        archive_path = base / f'local-worker-client_windows_v1_v{version}.zip'
        assert archive_path.stat().st_size < 20 * 1024 * 1024
        archive_sha = digest(archive_path.read_bytes())
        with zipfile.ZipFile(archive_path) as archive:
            members = [x for x in archive.infolist() if Path(x.filename).name == 'local_worker_client.py']
            assert len(members) == 1 and members[0].file_size < 4 * 1024 * 1024
            archived = archive.read(members[0])
        assert digest(source) == digest(archived) == manifest['source_hash']
        assert archive_sha == manifest['zip_sha256']
        text = source.decode('utf-8')
        methods = {}
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.FunctionDef) and node.name in METHODS:
                methods[node.name] = {'line': node.lineno, 'end_line': node.end_lineno,
                                      'ast_sha256': digest(ast.dump(node, include_attributes=False).encode())}
        records['workers'][str(version)] = {
            'version': manifest['worker_version'], 'source_path': str(source_path),
            'source_sha256': digest(source), 'zip_path': str(archive_path),
            'zip_sha256': archive_sha, 'zip_member': members[0].filename,
            'manifest_path': str(manifest_path), 'manifest_sha256': digest(manifest_bytes),
            'all_three_source_hashes_match': True,
            'initial_balance_occurrences': text.count('initial_balance'),
            'wallet_cli_occurrences': text.count('--dry-run-wallet'), 'methods': methods,
        }
    records['methods_equal_104_106'] = {
        method: records['workers']['104']['methods'][method]['ast_sha256'] ==
        records['workers']['106']['methods'][method]['ast_sha256'] for method in METHODS}
    for relative in OFFICIAL:
        url = 'https://raw.githubusercontent.com/freqtrade/freqtrade/2026.8/freqtrade/' + relative
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read(1_048_577)
        assert len(data) <= 1_048_576
        ast.parse(data)
        path = HERE / 'official-2026.8' / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        records['official'].append({'path': str(path.relative_to(HERE)), 'url': url,
                                    'bytes': len(data), 'sha256': digest(data)})
    (HERE / 'source_inventory.json').write_text(json.dumps(records, indent=2) + '\n')
    command = ['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'),
               '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
               'root@47.239.19.85', 'python3 -B -']
    probe = subprocess.run(command, input=(HERE / 'read_frozen_params.py').read_text(),
                           text=True, capture_output=True, timeout=90)
    if probe.returncode:
        sys.stderr.write(probe.stderr)
        raise SystemExit(probe.returncode)
    frozen = json.loads(probe.stdout)
    (HERE / 'frozen_v6_params.json').write_text(json.dumps(frozen, indent=2) + '\n')
    print(json.dumps({'sources_verified': list(records['workers']),
                      'methods_equal': records['methods_equal_104_106'],
                      'official_files': len(records['official']), 'frozen': frozen}, indent=2))


if __name__ == '__main__':
    main()
