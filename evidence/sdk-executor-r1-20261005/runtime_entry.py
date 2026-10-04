"""Explicit invocation by existing Hermes machinery; no scheduler or queue.

Source verification precedes import. This file is a candidate and is never
executed against the Hub by Cloud. --check performs authenticated reads only.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
_adapter_path=Path(__file__).with_name('engineering_adapter.py')
if hashlib.sha256(_adapter_path.read_bytes()).hexdigest()!='c474f36e07a369f9cfd428e2bd063141d96342ab07e369bea3166c626ec09d14':
    raise ValueError('runtime_entry:adapter_source_pin')
import engineering_adapter as A

ROOT_LOADER_SHA='d6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68'
REGISTRY_SHA='e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff'
BINDING_SHA='4eb8c328d0d03ca61c640a55579f7854e62adf64c2e5cfe5230d73651c083a70'


def load(name, root, relative, expected):
    path=(root/relative).resolve()
    A.need(path.is_relative_to(root) and hashlib.sha256(path.read_bytes()).hexdigest()==expected,'runtime_source_pin')
    spec=importlib.util.spec_from_file_location(name,path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',required=True)
    p.add_argument('--capture-path',required=True,help='exact installed original capture path relative to Root')
    p.add_argument('--action',choices=['check','admit','start','recover','consume','expire-unstarted'],required=True)
    p.add_argument('--request-ref');p.add_argument('--grant-ref');p.add_argument('--acceptance-ref')
    p.add_argument('--work');p.add_argument('--receipt-ref');p.add_argument('--binding-path')
    args=p.parse_args(argv);root=Path(args.root).resolve()
    os.environ['QF_ROOT']=str(root)
    sys.modules['active_root_contract']=load('active_root_contract',root,'10_scripts/active_root_contract.py',ROOT_LOADER_SHA)
    reg=load('_engineering_registry',root,'10_scripts/canonical_delivery_registry.py',REGISTRY_SHA)
    kernel=load('_existing_kernel',root,'10_scripts/v8_canonical_kernel.py',A.KERNEL_SHA)
    capture=load('_original_capture',root,args.capture_path,A.CAPTURE_SHA)
    engine=A.Adapter(root,reg,kernel,capture)
    def ref(value):
        A.need(value is not None,'reference_argument_required');return json.loads(value)
    if args.action in ('check','admit'):
        refs=[ref(x) for x in (args.request_ref,args.grant_ref,args.acceptance_ref)]
        if args.action=='check':
            request,grant,_,_,_=engine.resource(*refs,A.datetime.now(A.timezone.utc),True)
            result={'status':'RESOURCE_CONTRACT_VERIFIED_NO_CLAIM','request':request['task_id'],
                    'limits':grant['limits'],'provider_executor_not_yet_verified':True,'native_started':False}
        else:
            # Authenticate BEFORE importing a runtime executor. On failure admit
            # records refusal using the original journal, without a claim/start.
            try:
                _,grant,_,_,_=engine.resource(*refs,A.datetime.now(A.timezone.utc),True)
                source=grant['executor_source']
                engine.executor=load('_verified_provider_executor',root,source['path'],source['sha256'])
            except (ValueError,KeyError,OSError,TypeError,ArithmeticError):
                engine.admit(*refs)  # Persists source/resource refusal then raises.
                raise
            result=engine.admit(*refs)
    else:
        A.need(args.work is not None,'work_required')
        if args.action=='start':
            record=A.latest(engine.history(),args.work);A.need(record is not None,'claim_missing')
            if record['phase']=='CLAIMED':
                _,grant,_,_,_=engine.resource(record['request_ref'],record['grant_ref'],record['acceptance_ref'],A.datetime.now(A.timezone.utc),True)
                source=grant['executor_source']
                engine.executor=load('_verified_provider_executor',root,source['path'],source['sha256'])
            result=engine.start(args.work)
        elif args.action=='expire-unstarted':result=engine.expire_unstarted(args.work)
        elif args.action=='recover':result=engine.recover(args.work,ref(args.receipt_ref))
        else:
            A.need(args.binding_path is not None,'binding_path_required')
            binding=load('_signed_P2_binding',root,args.binding_path,BINDING_SHA)
            result=engine.consume_result(args.work,binding)
    print(json.dumps(result,sort_keys=True));return 0


if __name__=='__main__':raise SystemExit(main())
