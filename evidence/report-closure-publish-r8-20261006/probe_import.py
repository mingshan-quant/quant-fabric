"""Read-only import-ABI probe for the producer interpreter; never calls report main."""
import argparse
import ast
import hashlib
import importlib
import json
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scripts',required=True)
    parser.add_argument('--expected-spec-id',required=True)
    parser.add_argument('--expected-generation',choices=['old','new'],required=True)
    parser.add_argument('--wrapper')
    args=parser.parse_args()
    directory=Path(args.scripts).absolute()
    if directory.resolve(strict=True)!=directory:raise ValueError('PROBE_PATH_ALIAS')
    if args.wrapper:
        wrapper=Path(args.wrapper).absolute()
        if wrapper.resolve(strict=True)!=wrapper or wrapper.name!='daily_report_v6.py':raise ValueError('WRAPPER_PATH_IDENTITY')
        raw=wrapper.read_bytes()
        if len(raw)!=69839 or hashlib.sha256(raw).hexdigest()!='5625da72bd146f171c5e78d8f8d7849fa42617fa44944a98bdc8c8e8ae9e6474':raise ValueError('WRAPPER_PIN_DRIFT')
        nodes=ast.parse(raw).body
        function=next(n for n in nodes if isinstance(n,ast.FunctionDef) and n.name=='main')
        if (len(function.body)!=2 or not isinstance(function.body[0],ast.ImportFrom) or function.body[0].module!='operating_report' or function.body[0].names[0].name!='main' or not isinstance(function.body[1],ast.Return) or function.body[1].value.func.id!='operating_main'):raise ValueError('WRAPPER_IMPORT_ABI')
    sys.path.insert(0,str(directory))
    module=importlib.import_module('operating_report')
    identity=getattr(module,'_QF_REPORT_CLOSURE_IDENTITY',None)
    if not isinstance(identity,dict) or identity['spec_id']!=args.expected_spec_id or identity['generation']!=args.expected_generation:
        raise ValueError('BRIDGE_NOT_LOADED_OR_GENERATION_MISMATCH')
    print(json.dumps({'identity':identity,'report_main_called':False,
                      'wrapper':'STATIC_EXACT_SOURCE_ABI_NOT_EXECUTED' if args.wrapper else 'NOT_READ'},sort_keys=True))

if __name__=='__main__':main()
