"""Capture the pinned completed review without restarting a model or accepting it."""
import hashlib
import json
import pathlib
import subprocess
import sys

SOURCE = pathlib.Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/governance-reconcile-r2/native-review-journal.txt')
PIN = '8e4e91326a7bdb1c8ca2e83e41b754da59e19e667171b46bed2764a6cbf5bd46'


def keep(path, content):
    if path.exists():
        if path.read_bytes() != content:
            raise RuntimeError('existing evidence differs: ' + str(path))
    else:
        with path.open('xb') as handle:
            handle.write(content)


def main():
    root = pathlib.Path(__file__).resolve().parent
    raw = SOURCE.read_bytes()
    if len(raw) != 71996 or hashlib.sha256(raw).hexdigest() != PIN:
        raise RuntimeError('original review journal identity mismatch')
    target = root / 'original-review-capture'
    target.mkdir(mode=0o700, exist_ok=True)
    records, ignored, payload = [], [], bytearray()
    offset = 0
    for number, line in enumerate(raw.splitlines(keepends=True), 1):
        if line.lstrip().startswith(b'{'):
            item = json.loads(line)
            if not isinstance(item, dict) or not isinstance(item.get('type'), str):
                raise RuntimeError('unexpected native object at line ' + str(number))
            if not line.endswith(b'\n'):
                raise RuntimeError('incomplete native record')
            start = offset + len(line) - len(line.lstrip())
            records.append({'journal_line': number, 'prefix_byte_start': offset,
                            'byte_start': start, 'byte_end': offset + len(line)})
            payload.extend(raw[start:offset + len(line)])
        else:
            ignored.append({'journal_line': number, 'byte_start': offset,
                            'byte_end': offset + len(line),
                            'sha256': hashlib.sha256(line).hexdigest(),
                            'role': 'non_json_original_journal_line_retained'})
        offset += len(line)
    mapping = {'version': 1, 'records': records,
               'reported_execution': {'native_exit_code': 1, 'reason': 'max-turn',
                                      'tools': 17, 'duration_seconds': 77.644}}
    keep(target / 'extracted-native.jsonl', bytes(payload))
    keep(target / 'extraction-map.json', (json.dumps(mapping, sort_keys=True, indent=2)+'\n').encode())
    keep(target / 'non-native-line-index.json', (json.dumps(ignored, sort_keys=True, indent=2)+'\n').encode())
    mode = 'collect' if (target/'state').exists() else 'import'
    command = [sys.executable, '-B', str(root/'native_run.py'), mode,
               '--state-dir', str(target/'state'), '--task-id', 'qf-r71-scoped-review-20260928',
               '--source-id', str(SOURCE), '--run-id', 'native-review-20260928',
               '--attempt-id', 'offline-capture-01']
    if mode == 'import':
        command += ['--authorization-ref', 'user-approved-r71-r3-offline-import',
               '--session-id', '20260928_010257_fddd55',
               '--journal', str(target/'extracted-native.jsonl'),
               '--source-journal', str(SOURCE), '--source-map', str(target/'extraction-map.json'),
               '--source-bytes', '71996', '--source-sha256', PIN]
    completed = subprocess.run(command, capture_output=True, timeout=30)
    # The raw review remains authoritative; collection exit zero is not acceptance.
    keep(target/(mode+'.stdout'), completed.stdout)
    keep(target/(mode+'.stderr'), completed.stderr)
    print(json.dumps({'mode': mode, 'capture_exit': completed.returncode, 'native_records': len(records),
                      'non_native_lines': len(ignored), 'source_sha256': PIN,
                      'economic_calls': 0, 'new_model_calls': 0,
                      'formal_acceptance': False, 'output_directory': str(target)}))
    sys.stdout.buffer.write(completed.stdout)
    sys.stderr.buffer.write(completed.stderr)
    return completed.returncode


if __name__ == '__main__':
    raise SystemExit(main())
