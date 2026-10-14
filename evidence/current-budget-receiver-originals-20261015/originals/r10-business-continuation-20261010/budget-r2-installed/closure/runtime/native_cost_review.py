"""Fixed affected-source review CLI; preparation is not acceptance."""
import argparse,hashlib,json,sys
from pathlib import Path
ENTRY_PINS = {'task_authority.py': 'eb3f57751a28f7c0e602c634f11940844a0197c3a75ac943a8a1f5aefaf45a49', 'task_ledger.py': '1150d602a89d46251466ec068a5e204f50aa6499dde0a2b1144226895878d742', 'decoded_protocol.py': 'f19f083ba8ab394b0e46c71dbfd9f4164e91c6d1d2ce94bf81c313560cc1e4b8', 'shared_peak_send.py': '847731f0afdda62f502f6aacd0c0718c7ea1969c7b58be482f4afcb93dd14bfc', 'outbound_budget_20261005.py': '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903', 'repair_contract.py': 'b38bfdc53799a634f2299eebf3bd6ff126dba95cabdc2d9cb160c7a34495591f', 'sdk_once_policy.py': '9cbf46d3d3ee9e2f0e606a7f7834c68e4ec1c8806ba6107a112009d200173f45', 'cost_review_scope.py': 'ff019157d14fb7f4fcdff18866555d6c8529ee3b3126999d21970114f6685eae', 'review_phase_contract.py': '777900c3edd211e44120098d61fcc172f63c226186c645d747d4a9124d9e4bb9', 'consumer_capture.py': '5d546102b99423a14ae516ffdb761f803ae4b453ec00a1e98fb18c01b638c004', 'ledger_recovery.py': '972b8fa65973d74579208da425c9300cf4978245eda0947117a0af16599dc59e', 'native_governance_shared.py': 'c62667e4eec391e32623cbd7a78ac12fc1ee095e2b2e7bfd9667c530c636c98d', 'business_day_budget.py': '4ca6ce9d792f7a6bf99b90021a7ff7230530e9cbf8a77ffbbf1ce1808eda86fc', 'daily_wire_gate.py': 'f6ad667f25b5f67c9773a5e4c1e4f60d8cc5d101983dd6bc185ebce1fa488d77', 'daily_native_entry.py': '346bf324bb96aa6cdd8e83201ec9b99e67dc2d3547829acbb66793db1733d50d', 'daily_review_binding.py': 'c5cfe081dd76f4a59a2298121fce8fcaac3ee50d1ecf4acda28b0d3162ff449c', 'review_terminal_observation.py': '38b4effdceccabc54fe7a8fe0acecb9d663d2353a78fd03ff99e0a552caabb2b', 'resource_decision_handoff.py': 'be4fb01afa9601ee0120c72a4b367f52545aab3a19cc63d5244125625208dc91'}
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
        if not args.recover_readonly:prepared_request(args.directory,args.review_stage)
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
