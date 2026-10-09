"""Fixed four-source review CLI; preparation is not acceptance."""
import argparse,hashlib,json,sys
from pathlib import Path
ENTRY_PINS = {'task_authority.py': '5bda3849b27f96afe98761c1dae2620807857308c7e2ec1d11ad93de86988174', 'task_ledger.py': '8c06f75a2d4d27427544e027550c476af058a507b58be1de7db38ef10d85802e', 'decoded_protocol.py': 'f19f083ba8ab394b0e46c71dbfd9f4164e91c6d1d2ce94bf81c313560cc1e4b8', 'shared_peak_send.py': '3489cc98d6f3f8bcc90b14a26fd9d80af79ac4ab8b1d2a08f3c7e796ef117f51', 'outbound_budget_20261005.py': '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903', 'repair_contract.py': 'b38bfdc53799a634f2299eebf3bd6ff126dba95cabdc2d9cb160c7a34495591f', 'sdk_once_policy.py': 'c8af2f12d892d3b79b25c0aba248fb32130a864584b76b25d216be822004e3e5', 'cost_review_scope.py': '641e77854927aca828d18cf8dbd044993efd5a20636e0e78f1d980cf6a6ec137', 'ledger_recovery.py': '49804fa44d369d7943408234d3a12f58652fad0fc96275df81c3eb7e9cb9dcbb', 'native_governance_shared.py': '53f32bdfaf39e9db4c13f24671162aaa7d7e62f4eb359833a182baaca0bcae01'}
h=lambda raw:hashlib.sha256(raw).hexdigest()


def main(argv=None):
    runtime=Path(__file__).resolve().parent
    if not ENTRY_PINS:raise RuntimeError('cost_review:unfrozen_entry')
    for name,pin in ENTRY_PINS.items():
        p=runtime/name
        if p.is_symlink() or p.resolve()!=p or h(p.read_bytes())!=pin:
            raise RuntimeError('cost_review:adjacent_pin')
    sys.path.insert(0,str(runtime))
    import task_authority as a
    from cost_review_scope import prepare,prepared_request,consume
    import native_governance_shared as entry
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    for name in ('prepare-review','preflight-review','execute-review','consume-review'):
        modes.add_argument('--'+name,action='store_true')
    parser.add_argument('--directory',type=Path,required=True)
    parser.add_argument('--scope-file');parser.add_argument('--scope-sha256')
    parser.add_argument('--stage-record-file');parser.add_argument('--stage-record-sha256')
    args=parser.parse_args(argv)
    a.need(args.directory==a.STATE,'same_fixed_state')
    if args.prepare_review:
        a.need(args.stage_record_file is None and args.stage_record_sha256 is None,'prepare_args')
        result=prepare(args.directory,{'file':args.scope_file,'sha256':args.scope_sha256})
    else:
        a.need(args.scope_file is None and args.scope_sha256 is None,'prepared_scope_only')
        prepared_request(args.directory)
        if args.consume_review:
            a.need(args.stage_record_file is None and args.stage_record_sha256 is None,'consume_args')
            result=consume(args.directory)
        else:
            a.need(args.stage_record_file is not None and args.stage_record_sha256 is not None,'review_stage_args')
            from ledger_recovery import continuation
            from task_ledger import Ledger
            reg=a.registration(args.directory,require_fresh=False)
            proof=continuation(args.directory,reg,Ledger(args.directory,reg).rows(),
                {'file':args.stage_record_file,'sha256':args.stage_record_sha256})
            a.need(proof['stage']==a.REVIEW_STAGE and proof['actor']=='Hermes','review_stage_only')
            return entry.main(['--preflight-stage' if args.preflight_review else '--execute-stage',
                '--directory',str(args.directory),'--stage-record-file',args.stage_record_file,
                '--stage-record-sha256',args.stage_record_sha256])
    print(json.dumps(result,allow_nan=False));return 0


if __name__=='__main__':
    try:code=main()
    except SystemExit:raise
    except BaseException as exc:
        print(json.dumps({'status':'HELD_OR_UNKNOWN_REVIEW_NO_RETRY',
            'exception_type':type(exc).__name__,'acceptance_claimed':False}));code=2
    raise SystemExit(code)
