#!/usr/bin/env python3
"""Verify .json.gz.b64.txt data transport and replay original plus appended research.

Uses only the Python standard library. No network, credentials, order placement,
background process, installation, or production configuration changes.
"""
import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check-out', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / 'DELIVERY_MANIFEST.json').read_text())
    for item in manifest['files']:
        data = (root / item['path']).read_bytes()
        if len(data) != item['bytes'] or sha256(data) != item['sha256']:
            raise SystemExit('Package file hash or size mismatch: ' + item['path'])
    with tempfile.TemporaryDirectory(prefix='qf-public-replay-') as temp:
        temp_root = Path(temp)
        for item in manifest['public_raw_inputs']:
            name = item['original_filename']
            if Path(name).name != name:
                raise SystemExit('Invalid raw filename')
            encoded = (root / item['encoded_path']).read_bytes()
            compressed = base64.b64decode(b''.join(encoded.split()), validate=True)
            if sha256(compressed) != item['gzip_sha256']:
                raise SystemExit('Compressed hash mismatch: ' + name)
            data = gzip.decompress(compressed)
            if len(data) != item['original_bytes'] or sha256(data) != item['original_sha256']:
                raise SystemExit('Original byte hash or size mismatch: ' + name)
            (temp_root / name).write_bytes(data)
        run = subprocess.run(
            [sys.executable, str(root / 'run_public_feasibility.py'), '--root', str(temp_root)],
            check=True, capture_output=True, text=True,
        )
        actual = json.loads((temp_root / 'PUBLIC_FEASIBILITY_RESULT.json').read_text())
        expected = json.loads((root / 'PUBLIC_FEASIBILITY_RESULT.json').read_text())
        if actual != expected:
            raise SystemExit('Replay differs from the preserved original result')
        if json.loads(run.stdout) != actual:
            raise SystemExit('Script stdout differs from its result file')
        focused = json.loads((root / 'FOCUSED_RESULT.json').read_text())
        quotes = json.loads((temp_root / 'usdsm_book_ticker_raw.json').read_text())['result']
        first = next(q for q in quotes if q['symbol'] == 'TLMUSDT')
        bid, ask = float(first['bidPrice']), float(first['askPrice'])
        first_spread = (ask-bid)/((ask+bid)/2)*10000
        if abs(focused['tlm_first_snapshot']['spread_bps']-first_spread) > 1e-12:
            raise SystemExit('Focused TLM spread does not match original snapshot')
        if focused['counts'] != expected['counts']:
            raise SystemExit('Focused counts do not match original result')
        appended_reports = []
        for experiment in manifest.get('appended_experiments', []):
            child = subprocess.run(
                [sys.executable, str(root / experiment['analyzer_path']), '--check'],
                check=True, capture_output=True, text=True,
            )
            appended_reports.append(json.loads(child.stdout))
        report = {
            'status': 'PASS',
            'scope': 'BYTE_IDENTICAL_PUBLIC_INPUTS_AND_ORIGINAL_RESULT_REPLAY_ONLY',
            'raw_inputs_verified': len(manifest['public_raw_inputs']),
            'package_files_verified': len(manifest['files']),
            'reproduced_counts': actual['counts'],
            'account_actual_fee': 'UNKNOWN',
            'real_fills_observed': 0,
            'profit_proven': False,
            'economic_or_live_qualification': False,
            'background_work_started': False,
            'appended_experiment_replays': appended_reports,
        }
        output = json.dumps(report, ensure_ascii=False, indent=2)+'\n'
        if args.check_out:
            args.check_out.write_text(output)
        print(output, end='')


if __name__ == '__main__':
    main()
