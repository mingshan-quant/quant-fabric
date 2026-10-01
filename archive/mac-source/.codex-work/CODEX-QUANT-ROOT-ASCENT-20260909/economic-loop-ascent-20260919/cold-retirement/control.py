"""Main-only transport. prepare is readonly on Hub; execute is explicitly gated."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare', 'execute'])
    parser.add_argument('--operation', default='old-hermes-retirement-r1')
    parser.add_argument('--plan', type=Path, default=BASE / 'main-reviewed-plan.json')
    parser.add_argument('--plan-sha256')
    parser.add_argument('--main-authorized-retire-two-old', action='store_true')
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('batch_context', BASE.parent / 'context.py')
    context = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(context)
    source = (BASE / 'retire.py').read_text()
    code = 'exec(compile(' + repr(source) + ',' + repr(str(BASE / 'retire.py')) + ',"exec"))\n'
    code += 'require(os.geteuid() == 0 and sys.platform == "linux", "ROOT_LINUX_REQUIRED")\n'
    if args.action == 'prepare':
        supports = [context.REMOTE + '/independent-review-02/' + name for name in ('P1.json', 'P2.json', 'decision.json')]
        code += 'PLAN=prepare(' + repr(args.operation) + ',' + repr(supports) + ')\n'
        code += 'PLAN["retirement_tool_sha256"]=' + repr(hashlib.sha256(source.encode()).hexdigest()) + '\nprint(json.dumps(PLAN))\n'
    else:
        if not args.main_authorized_retire_two_old or not args.plan_sha256:
            parser.error('execute requires explicit Main flag and reviewed --plan-sha256')
        raw = args.plan.read_bytes()
        if hashlib.sha256(raw).hexdigest() != args.plan_sha256:
            parser.error('reviewed local plan hash mismatch')
        plan = json.loads(raw)
        if plan.get('retirement_tool_sha256') != hashlib.sha256(source.encode()).hexdigest():
            parser.error('retirement tool changed after readonly plan')
        code += 'PLAN=' + repr(plan) + '\nCOMMON,CHECK=helpers()\nprint(json.dumps(execute(PLAN,COMMON,CHECK,authorized=True)))\n'
    result = context.run(code, 1800)
    output = args.plan if args.action == 'prepare' else BASE / ('main-execution-receipt-' + args.operation + '.json')
    with output.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps({'status': result.get('status', 'READONLY_PLAN_CREATED'), 'path': str(output),
                      'sha256': hashlib.sha256(output.read_bytes()).hexdigest()}, indent=2))


if __name__ == '__main__':
    main()
