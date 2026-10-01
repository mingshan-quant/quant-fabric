"""Pure replay of hash-bound recovered stats bytes; no economic evaluation."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[1] / 'worker-publication/targets/v130/stage-v130'
sys.path.insert(0, str(STAGE))
from qf_research_cashflow import CashflowError, MAX_EXPORT_BYTES, load_export_bytes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('stats', type=Path)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    path = args.stats.resolve(strict=True)
    if not 0 < path.stat().st_size <= MAX_EXPORT_BYTES:
        raise ValueError('bounded_stats_required')
    with path.open('rb') as handle:
        raw = handle.read(MAX_EXPORT_BYTES + 1)
    digest = hashlib.sha256(raw).hexdigest()
    if len(raw) > MAX_EXPORT_BYTES or digest != args.sha256:
        raise ValueError('stats_hash_or_size_mismatch')
    result = {'classification': 'STRICT_STATS_PARSER_REPLAY_NOT_CUSTODY_OR_ECONOMIC_ACCEPTANCE',
              'path': str(path), 'sha256': digest, 'bytes': len(raw),
              'parser_sha256': hashlib.sha256((STAGE / 'qf_research_cashflow.py').read_bytes()).hexdigest(),
              'original_custody_verified_here': False, 'economic_execution': False, 'acceptance': False}
    try:
        load_export_bytes(raw)
    except CashflowError as exc:
        result.update(parser_passed=False, exception='CashflowError', code=exc.code,
                      field=exc.field, stage='load_export_bytes')
    else:
        result.update(parser_passed=True, stage='load_export_bytes',
                      caveat='Parsing success does not establish cashflow or native execution conformance.')
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
