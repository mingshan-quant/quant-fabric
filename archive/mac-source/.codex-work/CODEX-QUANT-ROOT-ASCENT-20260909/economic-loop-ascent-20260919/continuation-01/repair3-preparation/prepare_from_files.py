"""Local fact files to candidate stdout only. No SSH, writes or activation."""
import argparse
from pathlib import Path
from repair3 import load, prepare, json_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--facts', required=True)
    parser.add_argument('--trusted', required=True)
    parser.add_argument('--expected-trusted-sha256', required=True)
    parser.add_argument('--now', required=True)
    args = parser.parse_args()
    spec = load(Path(args.facts).read_bytes())
    raw_keys = ('original_raw', 'repair1_policy_raw', 'repair1_receipt_raw',
                'predecessor_raw', 'repair2_receipt_raw', 'settlement_raw',
                'failure_raw', 'request_raw', 'decision_raw', 'manifest_raw', 'preflight_raw',
                'reviewed_helper_raw', 'reviewed_guard_raw', 'reviewed_pins_raw')
    facts = {key: Path(spec[key]).read_bytes() for key in raw_keys}
    facts.update({key: load(Path(spec[key]).read_bytes())
                  for key in ('failure_history', 'preflight_history', 'fresh_state')})
    candidate = prepare(facts, Path(args.trusted).read_bytes(), args.expected_trusted_sha256, args.now)
    print(json_bytes(candidate).decode(), end='')


if __name__ == '__main__':
    main()
