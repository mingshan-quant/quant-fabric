"""Fixed affected-source review CLI; preparation is not acceptance."""
import argparse,hashlib,json,sys
from pathlib import Path
ENTRY_PINS = {'task_authority.py': 'b7e5b489ae7623b5f57586f484cc45b3bc8c202a0b61180152bc0d831835f82a', 'task_ledger.py': '1a0869e624849df22f99033c97b13c727a5decf39bb7f5b70ce8f1c413c9fdf5', 'decoded_protocol.py': 'f19f083ba8ab394b0e46c71dbfd9f4164e91c6d1d2ce94bf81c313560cc1e4b8', 'shared_peak_send.py': '2c512a7286784660a9609f6a4533ba2b9e15c3bb2c91a2d1375a5820f0e8523d', 'outbound_budget_20261005.py': '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903', 'repair_contract.py': 'b38bfdc53799a634f2299eebf3bd6ff126dba95cabdc2d9cb160c7a34495591f', 'sdk_once_policy.py': 'c8af2f12d892d3b79b25c0aba248fb32130a864584b76b25d216be822004e3e5', 'cost_review_scope.py': 'f0bcee5b0af84f6d326f88ad8c52c8d2ef101ae50b6cad13efa9a8cc80cd56d4', 'ledger_recovery.py': 'cd71b459fc44aa81f8e1be8e71eae419bb2e956b05c304f4831b1ff86f0d835f', 'consumer_capture.py': '5d546102b99423a14ae516ffdb761f803ae4b453ec00a1e98fb18c01b638c004', 'native_governance_shared.py': '04afd3441e152a161f6ae78a007e7c192c82ba8cea65c8cf0478d9458c486c8e'}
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
    for name in ('prepare-review','preflight-review','execute-review','consume-review','recover-readonly'):
        modes.add_argument('--'+name,action='store_true')
    parser.add_argument('--directory',type=Path,required=True)
    parser.add_argument('--review-stage',choices=a.REVIEW_STAGES,default=a.REVIEW_STAGE)
    parser.add_argument('--scope-file');parser.add_argument('--scope-sha256')
    parser.add_argument('--stage-record-file');parser.add_argument('--stage-record-sha256')
    args=parser.parse_args(argv)
    a.need(args.directory==a.STATE,'same_fixed_state')
    if args.prepare_review:
        a.need(args.stage_record_file is None and args.stage_record_sha256 is None,'prepare_args')
        ref={'file':args.scope_file,'sha256':args.scope_sha256}
        from cost_review_scope import load_scope
        scope,_,_=load_scope(args.directory,ref)
        a.need(scope.get('review_stage',a.REVIEW_STAGE)==args.review_stage,'prepare_stage_scope')
        result=prepare(args.directory,ref)
    else:
        a.need(args.scope_file is None and args.scope_sha256 is None,'prepared_scope_only')
        prepared_request(args.directory,args.review_stage)
        if args.consume_review or args.recover_readonly:
            a.need(args.stage_record_file is None and args.stage_record_sha256 is None,'consume_args')
            if args.recover_readonly:
                from cost_review_scope import recover_readonly
                result=recover_readonly(args.directory,args.review_stage)
            else:result=consume(args.directory,args.review_stage)
        else:
            a.need(args.stage_record_file is not None and args.stage_record_sha256 is not None,'review_stage_args')
            from ledger_recovery import continuation
            from task_ledger import Ledger
            reg=a.registration(args.directory,require_fresh=False)
            proof=continuation(args.directory,reg,Ledger(args.directory,reg).rows(),
                {'file':args.stage_record_file,'sha256':args.stage_record_sha256})
            a.need(proof['stage']==args.review_stage and proof['actor']=='Hermes','review_stage_only')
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
