"""Independent engineering initial-material semantics; NEVER runtime admission.

Fixed original function closures, no production loader, migration resolver,
marker, Registry, allocations, reservation, network or strategy execution.
Run in a separate readonly one-shot process on the data-owning integrator.
"""
import argparse
import ast
import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys
import types
import zipfile

SCHEMA='quant-fabric/engineering-initial-material-preflight/1'
PINS={
 'research_development_supply_contract.py':'e5f2131c0579caa3cfd62c67500d225ffe01c44f1c6776154935933580812259',
 'research_development_material_reopen.py':'eebf006288be1cef340723396951bb993d6477381c90bd6b345db6d05ca5ddb2',
 'research_material_projection.py':'44e8ca16ea71e6e59e8b570dfabffb05c800d9ff74679cf8fa2ba423f55d3e59',
 'research_supply_migration.py':'4732b76090c0abd08818ce9397d81905ba4cc1b004957e95d92ea1048cdd40eb',
 'research_proposal_interface.py':'19a7e86f78f3732096aab35fd0de55139b50d59417a7dc9e3d4cd2a8ac8773e1',
 'artifact_rebind_template.py':'e70a30c81969c6a48cccd04d2a79573b76ad498a68c5aea2f8cfb6f705d9d6d6',
 'research_development_materializer.py':'037686db3f351f63272e09f0ef0701d3a64745041a94463f32e5379c25e1d14f',
 'deterministic_hypothesis_dsl.py':'7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300'}
SAFE_DATA_PREFIXES=('11_packages/research_supply/','11_packages/research_artifacts/',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/')
MAX_UNIQUE_DATA_BYTES=2*1024*1024

def require(ok,reason):
    if not ok:raise ValueError('engineering_preflight:'+reason)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def parse(raw):
    def pairs(items):
        result={}
        for k,v in items:require(k not in result,'DUPLICATE_JSON_KEY');result[k]=v
        return result
    def invalid(value):raise ValueError('engineering_preflight:NONFINITE_JSON')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)

def bound_ref(root,ref):
    require(type(ref) is dict and set(ref)=={'path','sha256'},'REFERENCE_SHAPE')
    name=ref['path'];require(type(name) is str and name.startswith(SAFE_DATA_PREFIXES),'DATA_ROLE_OUTSIDE_ENGINEERING_SCOPE')
    p=PurePosixPath(name)
    require(not p.is_absolute() and '..' not in p.parts and str(p)==name and '\\' not in name and
            not any(ord(c)<32 for c in name),'REFERENCE_PATH')
    require(type(ref['sha256']) is str and re.fullmatch('[0-9a-f]{64}',ref['sha256']),'REFERENCE_PIN')
    target=root/name
    require(target.resolve()==target,'REFERENCE_SYMLINK')
    if target.exists():require(target.is_file() and target.stat().st_size<=MAX_UNIQUE_DATA_BYTES,'DATA_SIZE_OR_KIND')
    return target

def selected_module(name,path,raw,names,globals_,constants=()):
    tree=ast.parse(raw,filename=str(path));selected=[]
    for n in tree.body:
        if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names:selected.append(n)
        elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in constants for t in n.targets):selected.append(n)
    found={n.name for n in selected if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    require(found==set(names),'SOURCE_FUNCTION_CLOSURE')
    fragment=ast.Module(body=selected,type_ignores=[])
    module=types.ModuleType(name);module.__file__=str(path);module.__dict__.update(globals_)
    exec(compile(fragment,str(path),'exec'),module.__dict__)
    return module,{'function_ast_sha256':sha(ast.dump(fragment,include_attributes=False).encode()),
                   'functions':[{'name':n.name,'first_line':n.lineno,'last_line':n.end_lineno}
                                for n in selected if isinstance(n,(ast.FunctionDef,ast.ClassDef))]}

@contextmanager
def pure_closure(source_paths):
    require(type(source_paths) is dict and set(source_paths)==set(PINS),'EXACT_EIGHT_SOURCE_ROLES')
    sources={};receipts=[]
    # Verify every full source before compiling any fragment, including constants.
    for name,pin in PINS.items():
        p=Path(source_paths[name]);require(p.is_absolute() and p.resolve(strict=True)==p and p.name==name,'SOURCE_MAPPING')
        raw=p.read_bytes();require(len(raw)<=131072 and sha(raw)==pin,'SOURCE_PIN_DRIFT:'+name)
        sources[name]=(p,raw);receipts.append({'role':name,'path':str(p),'sha256':pin,'size_bytes':len(raw)})
    names=[n[:-3] for n in PINS]
    require(not any(n in sys.modules for n in names),'SOURCE_NAMESPACE_ALREADY_LOADED')
    env={'ast':ast,'copy':copy,'hashlib':hashlib,'io':io,'json':json,'math':math,'re':re,
         'datetime':datetime,'timezone':timezone,'Path':Path,'PurePosixPath':PurePosixPath,'zipfile':zipfile}
    loaded={}
    def install(file,functions,extra=None,constants=()):
        p,raw=sources[file];name=file[:-3]
        m,proof=selected_module(name,p,raw,functions,{**env,**(extra or {})},constants)
        sys.modules[name]=m;loaded[name]=m
        next(r for r in receipts if r['role']==file).update(proof)
        return m
    try:
        contract=install('research_development_supply_contract.py',{'encoded','sha','digest'},constants={'SAMPLE'})
        artifact=install('artifact_rebind_template.py',{'canonical','sha','digest','require'})
        projection_names={'require','sha','canonical','encoded','digest','integer','keys','reference','load','aware',
            'normalized_numbers','parent_semantics','parent_excerpts','material_fingerprint','build_material_projection',
            'build_feature_material_projection','verify_material_projection'}
        projection=install('research_material_projection.py',projection_names,constants={'CONTRACT','FEATURE_CONTRACT','SAMPLE','SHA','MAX_SOURCE_BYTES','MAX_PACKET_BYTES'})
        reopen=install('research_development_material_reopen.py',{'require','read_reference','json_reference','initial_material'},
            {'SAMPLE':contract.SAMPLE,'sha':contract.sha,'encoded':contract.encoded,'digest':contract.digest},constants={'INITIAL_SCHEMA'})
        install('research_development_materializer.py',{'integer','number','keys','_validate_dsl'},
                {'require':artifact.require},constants={'COLUMNS'})
        interface=install('research_proposal_interface.py',{'InterfaceDrift','require','strict_validate','fixture','request_expression_v3'})
        p,raw=sources['deterministic_hypothesis_dsl.py'];dsl=types.ModuleType('deterministic_hypothesis_dsl');dsl.__file__=str(p)
        exec(compile(raw,str(p),'exec'),dsl.__dict__);sys.modules[dsl.__name__]=dsl;loaded[dsl.__name__]=dsl
        tree=ast.parse(sources['research_supply_migration.py'][1]);grammar=[n for n in tree.body if isinstance(n,ast.Assign)
            and any(isinstance(t,ast.Name) and t.id=='REQUEST_GRAMMAR' for t in n.targets)]
        require(len(grammar)==1,'GRAMMAR_CONSTANT_MISSING');request_grammar=ast.literal_eval(grammar[0].value)
        next(r for r in receipts if r['role']=='research_supply_migration.py')['execution']='NOT_LOADED_CONSTANT_AST_ONLY_NO_RESOLVE'
        yield loaded,receipts,request_grammar
        for name,(p,raw) in sources.items():require(p.read_bytes()==raw,'SOURCE_CHANGED_DURING_PREFLIGHT:'+name)
    finally:
        for name in loaded:
            require(not hasattr(loaded[name],'_QF_VERIFIED_SOURCE_SHA'),'NO_RUNTIME_MARKER')
            sys.modules.pop(name,None)

def preflight(root,source_paths,job):
    result={'schema':SCHEMA,'status':'NOT_QUALIFIED','outcome':'NOT_RUN','authority':'ENGINEERING_SEMANTICS_ONLY',
        'production_execution':False,'formal_admission':False,'runtime_acceptance':False,
        'financial_admission':'HELD_UNCHANGED','historical_fees':'UNKNOWN_UNCHANGED',
        'model_or_provider_or_worker_calls':0,'reservation_or_ledger_writes':0,'sources':[],
        'read_references':[],'function_trace':[],'stage':'INPUT_BINDING'}
    refs={};last=None;old_profile=sys.getprofile();expected_interface_error=None
    try:
        root=Path(root);require(root.is_absolute() and root.resolve(strict=True)==root,'DATA_ROOT_BINDING')
        require(type(job) is dict and set(job)=={'schema','mode','policy_reference','request_reference'} and
                job['schema']==SCHEMA and job['mode']=='HISTORICAL_INITIAL_CONTEXT_WITH_GRAMMAR','INPUT_SCOPE')
        with pure_closure(source_paths) as (loaded,receipts,grammar):
            result['sources']=receipts;reopen=loaded['research_development_material_reopen'];contract=loaded['research_development_supply_contract']
            expected_interface_error=loaded['research_proposal_interface'].InterfaceDrift
            def observe(frame,event,arg):
                nonlocal last
                module=frame.f_globals.get('__name__')
                if module not in loaded:return
                if event=='call' and frame.f_code.co_name in {'initial_material','verify_material_projection','build_material_projection',
                        'build_feature_material_projection','request_expression_v3','strict_validate','_validate_dsl','validate_execution_contract'}:
                    result['function_trace'].append({'function':module+'.'+frame.f_code.co_name,'path':frame.f_code.co_filename,'line':frame.f_code.co_firstlineno})
                    require(len(result['function_trace'])<=64,'FUNCTION_TRACE_BOUND')
                if frame.f_code is reopen.read_reference.__code__:
                    if event=='call':
                        require(frame.f_locals['root']==root,'READ_ROOT_CHANGED')
                        ref=frame.f_locals['ref'];last=copy.deepcopy(ref);p=bound_ref(root,ref)
                        if not p.exists():raise FileNotFoundError('required engineering original missing')
                        if p.exists():
                            refs.setdefault(ref['path'],{'reference':copy.deepcopy(ref),'size_bytes':p.stat().st_size,'verified':False})
                            require(len(refs)<=24 and sum(v['size_bytes'] for v in refs.values())<=MAX_UNIQUE_DATA_BYTES,'DATA_BUDGET')
                    elif event=='return' and isinstance(arg,bytes):
                        ref=frame.f_locals['ref'];refs[ref['path']]['verified']=True
                        refs[ref['path']]['observed_sha256']=sha(arg)
            sys.setprofile(observe)
            policy=reopen.json_reference(root,job['policy_reference']);request=reopen.json_reference(root,job['request_reference'])
            result['input_identity']={'policy_file_sha256':job['policy_reference']['sha256'],'policy_object_digest':contract.digest(policy),
                'request_file_sha256':job['request_reference']['sha256']}
            context=request['context'];require(type(context) is dict,'CONTEXT_OBJECT')
            require(request.get('context_sha256')==contract.digest(context),'FROZEN_CONTEXT_DIGEST')
            require('material_initial' in context and 'material_reopen' not in context,'INITIAL_ONLY')
            require(context.get('feedback_correction') is None,'INITIAL_NO_CORRECTION')
            result['stage']='INITIAL_MATERIAL_RECONSTRUCTION'
            proof=reopen.initial_material(root,policy,context['material_initial']['descriptor_reference'])
            result['stage']='ENGINEERING_CONTEXT_BINDING'
            require(context['material_initial']==proof['context'] and context.get('material_projection')==proof['projection'],'INITIAL_CONTEXT_CHANGED')
            refs_in=proof['descriptor']['source_inputs'];task=reopen.json_reference(root,refs_in['task']);manifest=reopen.json_reference(root,refs_in['manifest'])
            result['stage']='ENGINEERING_RENDERER_INPUTS'
            template=reopen.json_reference(root,policy['template']);renderer=template['materializer']['dsl_source']
            require(renderer=={'path':'10_scripts/deterministic_hypothesis_dsl.py','sha256':PINS['deterministic_hypothesis_dsl.py']},'EXACT_RETAINED_RENDERER')
            # Fixed source-mapped renderer is a pure closure, never runtime-loaded
            # or authenticated by the old migration/accepted loader.
            result['stage']='ENGINEERING_GRAMMAR_SEMANTICS'
            require(loaded['research_proposal_interface'].request_expression_v3(proof['projection']['feature_scope'],
                (loaded['deterministic_hypothesis_dsl'],task['params'],manifest,policy['risk_limits'])),'GRAMMAR_CAPABILITY')
            expected={'schema_version':grammar['schema_version'],'execution_schema':'deterministic_hypothesis_dsl_v3','renderer':renderer}
            require(context.get('request_grammar_projection')==expected,'ENGINEERING_GRAMMAR_BINDING')
            for record in refs.values():
                require(record['verified'] and sha(bound_ref(root,record['reference']).read_bytes())==record['reference']['sha256'],'DATA_CHANGED_DURING_PREFLIGHT')
            result['outcome']='ENGINEERING_INITIAL_CONTEXT_SEMANTICS_VALID'
            result['stage']='ENGINEERING_COMPLETE_RUNTIME_NOT_QUALIFIED'
            result['material_summary']={'projection_object_digest':contract.digest(proof['projection']),
                'material_fingerprint':proof['context']['material_fingerprint'],'ohlcv_rows':len(proof['projection']['ohlcv']['rows']),
                'feature_rows':[len(x['rows']) for x in proof['projection'].get('feature_materials',[])],
                'sample_class':proof['projection']['sample_class'],'grammar_field_engineering_match':True,
                'renderer_runtime_authentication':'NOT_QUALIFIED','signals_evaluated':False,'risk_spend_authorized':False,
                'new_information_or_independent_OOS':False}
    except (FileNotFoundError,NotADirectoryError):
        result['outcome']='INCOMPLETE_REQUIRED_ORIGINAL';result['reason']='MISSING_REQUIRED_ORIGINAL';result['missing_reference']=last
    except (ValueError,KeyError,TypeError,OSError,AttributeError,SyntaxError,OverflowError) as error:
        result['outcome']='REJECTED';result['reason']=str(error) if isinstance(error,ValueError) else type(error).__name__
        result['error_class']=type(error).__name__
    except RuntimeError as error:
        result['error_class']=type(error).__name__
        if expected_interface_error is not None and type(error) is expected_interface_error:
            result['outcome']='REJECTED';result['reason']=str(error)
            result['error_module']='research_proposal_interface'
        else:
            result['outcome']='FAILED_CLOSED_PROGRAM_ERROR';result['reason']='UNEXPECTED_PROGRAM_ERROR'
    except Exception as error:
        # Do not disclose unknown exception text/trace or relabel it a semantic pass.
        result['outcome']='FAILED_CLOSED_PROGRAM_ERROR';result['reason']='UNEXPECTED_PROGRAM_ERROR'
        result['error_class']=type(error).__name__
    finally:
        sys.setprofile(old_profile);result['read_references']=list(refs.values())
    result['remaining_stages']=['original installed loader/source identity','applicable independent Hermes acceptance',
        'current Root/Registry/runtime qualification','actual finite resource/consumption and finance admission']
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',required=True)
    parser.add_argument('--source-map',type=Path,required=True);parser.add_argument('--input',type=Path,required=True);args=parser.parse_args()
    for p in (args.source_map,args.input):require(p.is_file() and not p.is_symlink() and p.stat().st_size<=16384,'CLI_INPUT_BOUND')
    result=preflight(args.root,parse(args.source_map.read_bytes()),parse(args.input.read_bytes()))
    sys.stdout.write(json.dumps(result,sort_keys=True,allow_nan=False)+'\n')
    return 0 if result['outcome']=='ENGINEERING_INITIAL_CONTEXT_SEMANTICS_VALID' else 2

if __name__=='__main__':raise SystemExit(main())
