"""Read-only reproduction against real history; no observer/registration calls."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import traceback


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default='/opt/quant-fabric')
    parser.add_argument('--candidate-dir')
    parser.add_argument('--expect', choices=['program_expired', 'qualified'], required=True)
    args = parser.parse_args()
    root = Path(args.root)
    sys.path.insert(0, str(root / '10_scripts'))
    if args.candidate_dir:
        sys.path.insert(0, str(Path(args.candidate_dir).resolve(strict=True)))
    import research_development_supply as supply
    import research_program_controller as controller
    result = {'utc': datetime.now(timezone.utc).isoformat(), 'read_only': True,
              'expected': args.expect, 'sources': {}}
    for module in (supply, controller):
        path = Path(module.__file__)
        result['sources'][module.__name__] = {'path': str(path),
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    try:
        registry = json.loads((root / '09_configs/research_programs_v1.json').read_bytes())
        keys = supply.observed_execution_keys(root, registry)
        from fresh_behavior_identity import behavior_dsl
        behavior = supply.observed_execution_keys(root, registry, identity=behavior_dsl)
        result['observed_key_count'] = len(keys)
        result['observed_behavior_count'] = len(behavior)
        result['keys_sha256'] = supply.digest(sorted(keys))
        result['behavior_sha256'] = supply.digest(sorted(behavior))
        expired = []
        for reference in registry['programs']:
            program = supply.load(supply.checked(root, reference))
            if controller.timestamp(program['expires_at']) <= datetime.now(timezone.utc):
                try:
                    controller.validate_program(program, datetime.now(timezone.utc))
                except ValueError as error:
                    if str(error) != 'program_expired':
                        raise
                    expired.append(program['program_id'])
                else:
                    raise ValueError('expired_program_gained_current_execution_authority')
        result['expired_programs_still_rejected'] = expired
        result['status'] = 'qualified'
    except Exception as error:
        result.update(status='failure', error=type(error).__name__ + ':' + str(error),
                      traceback=traceback.format_exc())
    passed = (result['status'] == 'qualified' if args.expect == 'qualified' else
              result.get('error') == 'ValueError:program_expired')
    result['expectation_met'] = passed
    print(json.dumps(result, sort_keys=True))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
