#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Existing weekly no-agent entry: sample capacity and maintain approved caches."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
sys.path.insert(0, str(ROOT / '10_scripts'))
from cache_maintenance import bounded_run, identity, plan, run_cycle
from capacity_sampling import observer_hook


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=('audit', 'dry-run', 'recurring', 'execute'), default='recurring')
    parser.add_argument('--run-id', default='')
    args = parser.parse_args()
    # Bulk legacy execute must not reactivate historical release/directory globs.
    if args.mode == 'execute':
        parser.error('legacy bulk execute disabled; use reviewed recurring policy/manifest')
    with bounded_run():
        identity()
        if args.mode in ('audit', 'dry-run'):
            result = {'mode': args.mode, 'capacity': observer_hook(ROOT, persist=False)}
            if args.mode == 'dry-run':
                result['cache_manifest'] = plan(ROOT)
        else:
            result = {'mode': 'recurring', 'capacity_before': observer_hook(ROOT)}
            policy_path = ROOT / '09_configs/weekly_cache_retention_policy.json'
            if not policy_path.exists():
                result['maintenance'] = {'status': 'DISABLED_MISSING_MAIN_POLICY'}
            else:
                policy = json.loads(policy_path.read_text())
                result['maintenance'] = run_cycle(policy, ROOT)
            result['capacity_after'] = observer_hook(ROOT)
    print(json.dumps(result, sort_keys=True))
    maintenance = result.get('maintenance', {})
    return 2 if maintenance.get('status') == 'BLOCKED' or maintenance.get('previous_status') in ('BLOCKED', 'IN_PROGRESS') else 0


if __name__ == '__main__':
    raise SystemExit(main())
