"""Explicit Main entrypoint. Default verify is local-only; other modes write Hub artifacts."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import uuid

D = Path(__file__).resolve().parent
C = D.parent.parent


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['verify', 'status', 'qualify', 'apply', 'rollback'], default='verify')
    args = parser.parse_args()
    bundle = D/'bundle'
    plan = json.loads((bundle/'deployment-plan.json').read_bytes())
    native = load(bundle/'native_transaction.py', '_native_transaction')
    native.verify_bundle(bundle, plan)
    if args.mode == 'verify':
        print(json.dumps({'status': 'LOCAL_VERIFIED_NO_REMOTE_ACTION', 'files': len(plan['files']),
                          'plan_sha256': hashlib.sha256((bundle/'deployment-plan.json').read_bytes()).hexdigest()}))
        return
    context = load(C/'context.py', '_guarded_context')
    receipt = {'mode': args.mode, 'started_at': datetime.now(timezone.utc).isoformat()}
    remote = context.REMOTE+'/terminal-release-integrity/deployment/bundle'
    helper = native.load_helper(bundle, plan)
    transaction_root = str(Path(remote).parent/'transactions'/hashlib.sha256(helper.encoded(plan)).hexdigest()[:20])
    receipt['remote_transaction_root'] = transaction_root
    try:
        if args.mode == 'status':
            code = 'from pathlib import Path\nimport json\np=Path('+repr(transaction_root)+')\n'
            code += "files=[p/n for n in ('intent.json','committed.json','restored.json')]\n"
            code += "files+=sorted(p.glob('*/outcome.json'))[-20:]\n"
            code += "print(json.dumps({'read_only':True,'files':{str(f.relative_to(p)):json.loads(f.read_bytes()) for f in files if f.is_file()}}))\n"
        else:
            files = [bundle/r['path'] for r in plan['files']] + [bundle/'deployment-plan.json']
            receipt['staging'] = context.stage_files(files)
            code = 'import runpy,sys\nsys.argv='+repr(['native_transaction.py', '--bundle', remote,
                   '--action', args.mode])+'\nrunpy.run_path('+repr(remote+'/native_transaction.py')+',run_name="__main__")\n'
        receipt['transaction'] = context.run(code, 300)
    except Exception as exc:
        receipt['transport_or_stage_error_class'] = type(exc).__name__
        receipt['error_message'] = str(exc)[:2000]
        receipt['status'] = 'OUTCOME_REQUIRES_RECONCILIATION_NO_BLIND_RETRY'
        # Remote outcome may exist even if SSH ended; do not call apply again here.
    path = D/'main-receipts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
    path.parent.mkdir(exist_ok=True)
    with path.open('xb') as stream:
        stream.write((json.dumps(receipt, indent=2)+'\n').encode())
    print(json.dumps({'receipt': str(path), 'transaction': receipt.get('transaction'), 'status': receipt.get('status')}))


if __name__ == '__main__':
    main()
