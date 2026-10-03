"""Versioned exact-path adapter; retain signed R1 guards and four-fence CAS.

Only named AST path/binding sites change. The retained whole source SHA is
checked before extraction. No old deployment main or legacy imports execute.
"""
import argparse
import ast
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import types

import bindings as B
import runtime_plan as A

ROOT=B.ROOT
NS=B.PAYLOAD
REVIEW_NS=B.REVIEW
R4=B.R4
BASE=B.BASE
REGISTRY=Path('09_configs/research_programs_v1.json')
FLOOR=4294967296
SCOPE='SOURCE24_INITIAL_TRANSPORT_V2_HELD_CODE_SWITCH'
PINS={'common':('pending-consumer-r8/deployment/common.py',B.EXTERNAL_CODE[str(R4/'pending-consumer-r8/deployment/common.py')]),
      'recovery':('deployment/deploy.py',B.EXTERNAL_CODE[str(R4/'deployment/deploy.py')])}
RETAIN=('require','sha','encode','raw','checked','load','held_registry','acceptance',
        'drycheck','lock_paths','guarded_recovery','transact')


def retained_functions(root):
    path=NS/'qualified_deploy.py';body=B.read(root,path,B.RETAINED_DEPLOY_SHA)
    nodes=[n for n in ast.parse(body).body if isinstance(n,ast.FunctionDef) and n.name in RETAIN]
    B.require({n.name for n in nodes}==set(RETAIN) and len(nodes)==len(RETAIN),'retained_function_set')
    counts={k:0 for k in ('review_path','signed_paths','purpose_namespace','deployer_path','live_build','cas_path')}
    class Mapping(ast.NodeTransformer):
        def visit_Assign(self,node):
            if len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id=='required_code':
                counts['signed_paths']+=1
                node.value=ast.parse('B.signed_paths(root,manifest)',mode='eval').body
            return self.generic_visit(node)
        def visit_Call(self,node):
            text=ast.unparse(node)
            if text=="str(NS / 'review-v2/manifest.json')":
                counts['review_path']+=1;return ast.parse("str(REVIEW_NS/'review-v2/manifest.json')",mode='eval').body
            if text=='str(NS)':
                counts['purpose_namespace']+=1;return ast.parse('str(REVIEW_NS)',mode='eval').body
            if text=='A.build()':
                counts['live_build']+=1;return ast.parse('A.build(root)',mode='eval').body
            return self.generic_visit(node)
        def visit_BinOp(self,node):
            text=ast.unparse(node)
            if text=="root / NS / 'qualified_deploy.py'":
                counts['deployer_path']+=1;return ast.parse("root/REVIEW_NS/'qualified_deploy.py'",mode='eval').body
            if text=="root / NS.parent / 'loader-integration-r1/prewrite_r14.py'":
                counts['cas_path']+=1;return ast.parse('root/B.CAS_PATH',mode='eval').body
            return self.generic_visit(node)
    tree=Mapping().visit(ast.Module(body=nodes,type_ignores=[]))
    B.require(counts==dict(review_path=1,signed_paths=1,purpose_namespace=1,deployer_path=1,live_build=1,cas_path=1),'exact_six_mapping_sites:'+str(counts))
    exec(compile(ast.fix_missing_locations(tree),str(root/path),'exec'),globals())
    return counts


def native_helpers(root):
    U=load(root/BASE/'rollout-r18/deploy_accepted.py',B.EXTERNAL_CODE[str(BASE/'rollout-r18/deploy_accepted.py')])
    P=load(root/BASE/'layout-resume-r24/deploy_accepted.py',B.EXTERNAL_CODE[str(BASE/'layout-resume-r24/deploy_accepted.py')])
    require((root/BASE/'rollout-r18/retained/deploy_accepted.py').is_file(),'exact_observed_retained_first_branch')
    U.ROOT=root;U.BASE=root/BASE
    R=U.retained_helpers();R.OUT=root/NS/'accepted'
    require(R.SERVICES==('quant-fabric-self-operating-daemon.service','cloud-hub-api.service','cloud-hub-api-tls.service'),'exact_original_service_owners')
    factory=load(root/B.FACTORY_PATH,B.FACTORY_SHA)
    return factory,R,lambda:P.quiescent(U,R)


def main():
    B.require(sys.platform=='linux' and Path(__file__).resolve()==ROOT/REVIEW_NS/'qualified_deploy.py','original_Mac_actual_Hub_only')
    retained_functions(ROOT)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest-sha256',required=True);parser.add_argument('--actor-path',required=True)
    parser.add_argument('--actor-sha256',required=True);parser.add_argument('--apply-held',action='store_true')
    args=parser.parse_args();factory,R,quiet=native_helpers(ROOT)
    verify=lambda:drycheck(ROOT,dict(path=str(REVIEW_NS/'review-v2/manifest.json'),sha256=args.manifest_sha256),dict(path=args.actor_path,sha256=args.actor_sha256),factory)
    if args.apply_held:print(json.dumps(transact(ROOT,verify,quiet,R,guarded_recovery(ROOT))))
    else:
        verify();quiet();print(json.dumps(dict(status='QUALIFIED_DRYCHECK_HELD_ONLY',production_written=False,runtime_qualified=False,request002_release=False)))


if __name__=='__main__':main()
