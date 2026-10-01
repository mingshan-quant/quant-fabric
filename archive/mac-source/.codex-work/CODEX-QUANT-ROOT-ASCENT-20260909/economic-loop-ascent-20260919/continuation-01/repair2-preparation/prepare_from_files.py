"""Read local Main-captured facts, print candidate; never SSH or mutate files."""
import argparse
from pathlib import Path
from repair2 import load, prepare, json_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--facts', required=True, help='JSON paths to raw bytes and canonical captures')
    parser.add_argument('--trusted', required=True, help='Main reviewed repair2_main_frozen_inputs_v1')
    parser.add_argument('--expected-trusted-sha256', required=True, help='Main out-of-band frozen SHA')
    parser.add_argument('--now', required=True, help='Fresh timezone-aware evaluation timestamp')
    args = parser.parse_args()
    spec = load(Path(args.facts).read_bytes())
    raw_keys = ('original_raw', 'predecessor_raw', 'repair1_receipt_raw', 'settlement_raw',
                'failure_raw', 'request_raw', 'decision_raw', 'manifest_raw', 'preflight_raw',
                'reviewed_helper_raw', 'reviewed_guard_raw', 'reviewed_pins_raw')
    json_keys = ('failure_history', 'preflight_history', 'fresh_state')
    facts = {k: Path(spec[k]).read_bytes() for k in raw_keys}
    facts.update({k: load(Path(spec[k]).read_bytes()) for k in json_keys})
    candidate = prepare(facts, Path(args.trusted).read_bytes(), args.expected_trusted_sha256, args.now)
    print(json_bytes(candidate).decode(), end='')


if __name__ == '__main__':
    main()
