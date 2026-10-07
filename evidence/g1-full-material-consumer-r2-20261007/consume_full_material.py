"""Read the fixed complete archive on its data-owning node; engineering only.

No Provider/SDK, admission, ledger, order, PnL, network, merge substitution,
archive extraction or original-file writes. Stdout is a bounded summary only.
"""
import argparse
import ast
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import time
import types
import zipfile

HERE=Path(__file__).resolve().parent
SCHEMA='quant-fabric/engineering-full-material-consumer/1'
JOB_SHA='0d5346fc85047582db4ffdbd5310a0e5faf6d1ec5dc5ce30ccc1bd6fdbfa4393'
CONTRACT_SHA='28eed4d8054702d74d55c54309a198825b25257c248ba3641cffc41ec84d6cc6'
RENDERED_SHA='8a4e72696b9ef3857bb7fda1ca3f7e567117a1006b80e99a51d40ccdce9f60de'
METHOD_IDENTITY_SCHEMA='quant-fabric/rendered-method-identity/2'
# Fixed six-method AST with only absent/empty FunctionDef.type_params omitted.
# The full rendered UTF-8 source remains independently pinned above.
METHOD_SEMANTIC_SHA='0119442470ef1042471c99e3db6d7e4d80eff26a488044cc4dc87976f4dde1a5'
METHOD_NAMES=('_source_series','_transform','_condition','populate_indicators',
              'populate_entry_trend','populate_exit_trend')
REUSE_PINS={'preflight_material.py':'8fd0fb8ea32c9f4b78330b153fc7d46ccc106e29cfb1e58e8cff276734ad8557',
 'consume_candidate.py':'ab465ed19e756f8b2c884266cae1c2568f64a9329d3feb646280d6ac0200017e',
 'research_proposal_feasibility.py':'615c6256415870839f35a421892de85b32b6bbb0362b4e8a1f72a29b0f471c0f'}
MAX_BYTES=2*1024*1024
MAX_FILES=9
HOUR=3600000


def require(ok,reason):
    if not ok:raise ValueError('full_material:'+reason)


def sha(raw):return hashlib.sha256(raw).hexdigest()


def method_identity(source):
    require(type(source) is str and sha(source.encode())==RENDERED_SHA,'ORIGINAL_RENDERED_SOURCE_CHANGED')
    classes=[n for n in ast.parse(source).body if isinstance(n,ast.ClassDef)]
    require(len(classes)==1 and classes[0].name=='QFBasisCompressionConfirmationR1','METHOD_CLASS')
    selected=[n for n in classes[0].body if isinstance(n,ast.FunctionDef) and n.name in METHOD_NAMES]
    require(tuple(n.name for n in selected)==METHOD_NAMES,'SIX_METHOD_ORDER_OR_CARDINALITY')
    tree=ast.Module(body=copy.deepcopy(selected),type_ignores=[])
    raw_pin=sha(ast.dump(tree,include_attributes=False).encode())
    for node in ast.walk(tree):
        if isinstance(node,ast.FunctionDef):
            # Normalize just the proven 3.11/3.12 representation difference.
            # Nonempty/malformed parameters and every other AST field survive
            # as a rejection; these diagnostic copies are never compiled.
            if 'type_params' in node._fields or hasattr(node,'type_params'):
                require(type(getattr(node,'type_params',None)) is list and not node.type_params,
                        'METHOD_TYPE_PARAMS_NOT_EMPTY')
                node._fields=tuple(f for f in node._fields if f!='type_params')
                del node.type_params
    semantic_pin=sha(ast.dump(tree,include_attributes=False).encode())
    require(semantic_pin==METHOD_SEMANTIC_SHA,'ORIGINAL_SIX_METHODS_CHANGED')
    return {'schema':METHOD_IDENTITY_SCHEMA,'rendered_source_sha256':RENDERED_SHA,
            'ordered_methods':list(METHOD_NAMES),'semantic_ast_sha256':semantic_pin,
            'interpreter_ast_sha256':raw_pin,'python':sys.version.split()[0],
            'normalization':'OMIT_ONLY_ABSENT_OR_EMPTY_FUNCTIONDEF_TYPE_PARAMS_ON_DIAGNOSTIC_COPY'}


def encode(value):
    return (json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode()


def parse(raw):
    def pairs(items):
        result={}
        for k,v in items:require(k not in result,'DUPLICATE_JSON_KEY');result[k]=v
        return result
    def invalid(_):raise ValueError('full_material:NONFINITE_JSON')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)


def pinned(path,pin,limit=131072):
    path=Path(path)
    require(path.is_absolute() and path.resolve(strict=True)==path and path.is_file(),'SOURCE_PATH')
    require(path.stat().st_size<=limit,'SOURCE_SIZE')
    raw=path.read_bytes();require(len(raw)<=limit and sha(raw)==pin,'SOURCE_PIN:'+path.name)
    return raw


def module(path,raw,name):
    m=types.ModuleType(name);m.__file__=str(path)
    exec(compile(raw,str(path),'exec'),m.__dict__)
    return m


def full_members(bundle,manifest,manifest_raw):
    """After original complete-archive validation, retain all rows in memory."""
    components=manifest['components'];by_role={}
    require(len(components)==3 and {c['component'] for c in components}=={'ohlcv','mark','funding'},'THREE_COMPONENTS')
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        infos=z.infolist()
        require(len(infos)==4 and len({i.filename for i in infos})==4,'ZIP_INVENTORY')
        require(set(z.namelist())=={'manifest.json'}|{c['artifact_path'] for c in components},'ZIP_INVENTORY')
        require(all(0<=i.file_size<=MAX_BYTES and not i.flag_bits&1 and
                    (i.external_attr>>16)&0o170000!=0o120000 for i in infos),'ZIP_MEMBER_BOUND')
        require(sum(i.file_size for i in infos)<=MAX_BYTES,'ZIP_TOTAL_BOUND')
        require(z.read('manifest.json')==manifest_raw,'EMBEDDED_MANIFEST')
        for c in components:
            raw=z.read(c['artifact_path'])
            require(len(raw)==c['byte_size'] and sha(raw)==c['sha256'],'MEMBER_PIN:'+c['component'])
            rows=parse(raw)
            require(type(rows) is list and len(rows)==c['row_count'],'MEMBER_ROWS:'+c['component'])
            # The unchanged material function already checked all timestamps,
            # cadence, duplicates, bounds and six-column finite numbers.
            # Mark geometry previously covered only the old 48-row projection.
            if c['component']=='mark':
                require(all(type(r) is list and len(r)==6 and all(type(v) in (int,float)
                            and math.isfinite(v) for v in r[1:]) for r in rows),'FULL_MARK_NUMBERS')
                require(all(0<r[3]<=min(r[1],r[4])<=max(r[1],r[4])<=r[2] and r[5]>=0
                            for r in rows),'FULL_MARK_GEOMETRY')
            by_role[c['component']]=rows
    require([r[0] for r in by_role['ohlcv']]==[r[0] for r in by_role['mark']],'FULL_TIMESTAMP_PARITY')
    return by_role


def execution_summary(result,contract,research_start,research_end):
    """Count predicate events only; no trades, positions or financial outcomes."""
    import numpy as np
    import pandas as pd
    require(len(result)>0,'EMPTY_EXECUTION')
    names=[x['name'] for x in contract['features']]
    require(all(n in result for n in names),'FEATURE_NOT_EXECUTED')
    timestamps=result['timestamp_ms'].to_numpy(dtype=np.int64)
    finite={n:np.isfinite(pd.to_numeric(result[n],errors='raise').to_numpy()) for n in names}
    all_finite=np.logical_and.reduce(list(finite.values()))
    startup=contract['startup_candle_count']
    require(type(startup) is int,'STARTUP_TYPE')
    window=(timestamps>=research_start)&(timestamps<research_end)
    after_startup=np.arange(len(result))>=startup
    eligible=window&after_startup&all_finite
    signals={};feature_pins={}
    for n in names:
        values=result[n].to_numpy()
        require(not np.isinf(values).any(),'NONFINITE_FEATURE:'+n)
        feature_pins[n]=sha(encode([None if not ok else float(v) for v,ok in zip(values,finite[n])]))
    for n in ('enter_long','enter_short','exit_long','exit_short'):
        require(n in result,'SIGNAL_NOT_EXECUTED')
        values=result[n].to_numpy()
        require(np.isin(values,[0,1]).all(),'SIGNAL_VALUE')
        active=values==1;valid=active&eligible
        # Frozen entry conjunctions need every feature; exit-any may legally
        # match one finite branch while another branch is still unavailable.
        if n in ('enter_long','enter_short'):
            require(not (active&~all_finite).any(),'ENTRY_WITH_MISSING_FEATURES')
        signals[n]={'raw_predicate_events':int(active.sum()),'after_startup_window_finite_events':int(valid.sum()),
            'first_eligible_signal_candle_open_ms':int(timestamps[valid][0]) if valid.any() else None,
            'first_eligible_signal_candle_close_ms':int(timestamps[valid][0]+HOUR) if valid.any() else None,
            'signal_vector_sha256':sha(encode([int(v) for v in values]))}
    active_entries=sum(signals[n]['after_startup_window_finite_events'] for n in ('enter_long','enter_short'))
    return {'input_rows':len(result),'rows_lost':0,'startup_candle_count':startup,
        'rows_before_startup':int((~after_startup).sum()),'rows_in_research_window':int(window.sum()),
        'after_startup_window_rows':int((window&after_startup).sum()),'eligible_all_feature_rows':int(eligible.sum()),
        'finite_rows_by_feature':{n:int(mask.sum()) for n,mask in finite.items()},
        'feature_vector_sha256':feature_pins,'signals':signals,
        'entry_trigger_scope':'PREDICATE_ACTIVITY_ONLY_NOT_ECONOMIC_VALUE',
        'entry_trigger_diagnostic':'HAS_ELIGIBLE_ENTRY_PREDICATES' if active_entries else 'NO_ELIGIBLE_ENTRY_PREDICATES',
        'time_semantics':{'event':'UTC_CANDLE_OPEN_MS','values_available':'AFTER_CANDLE_CLOSE',
            'input_lag_min_bars':1,'historical_revision_availability':'NOT_PROVEN_BY_RETAINED_ARCHIVE'},
        'informative_merge':'EXACT_ORIGINAL_TIMESTAMP_PARITY_ENGINEERING_ONLY_REAL_FREQTRADE_MERGE_NOT_RUN'}


def parent_gap(request,task):
    context=request['context']
    return {'status':'FORMAL_FOLLOWUP_NOT_CONSTRUCTED_NOT_ADMITTED',
        'relation':'SAME_BASIS_FAMILY_MECHANISM_IMPROVEMENT_NOT_INDEPENDENT_MECHANISM',
        'original_data_task_id':task.get('task_id'),'dispatch_action':'NOT_CREATED_OR_CLAIMED',
        'template_lineage':task['params'].get('parent_lineage'),
        'actual_context_parent_lineage':context.get('parent_lineage'),
        'actual_context_parent_trial':context.get('parent_trial'),
        'actual_context_parent_evidence_refs':context.get('parent_evidence_refs'),
        'required_followup_fields':['execution_contract','experiment_kind','fresh_reason','parent_lineage','information_source','mechanism_relation'],
        'missing_actual_parent_binding':not bool(context.get('parent_lineage') and context.get('parent_trial') and context.get('parent_evidence_refs')),
        'required_real_bindings':['Actual canonical parent trial and source/evidence relation from original consumer',
            'Original normalize_proposal prior execution keys/semantic duplicate decision',
            'Applicable current Source24 code/runtime/independent acceptance',
            'Original for_admission=True consumer with actual resources/current Root/Registry/admission switches',
            'Actual Freqtrade informative merge and execution qualification'],
        'construction_requires_own_future_signature':False,'owner_text_or_template_is_grant':False}


def consume(root,job):
    out={'schema':SCHEMA,'status':'NOT_QUALIFIED','outcome':'NOT_RUN','stage':'INPUT_BINDING',
        'sample_class':'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS','full_history_consumed':False,
        'production_execution':False,'provider_worker_calls':0,'reservation_ledger_queue_writes':0,
        'original001_unchanged':True,'request002_released':False,'financial_admission':'HELD',
        'historical_fees':'UNKNOWN','worker_backtest':False,'orders_simulated':False,'pnl':None,
        'actual_cashflow_funding':'NOT_RUN','sources':[],'read_references':[],'calls':[]}
    deadline=time.monotonic()+15;references={};source_raw={};last=None
    def budget():require(time.monotonic()<deadline,'BOUNDED_RUNTIME_EXHAUSTED')
    try:
        root=Path(root);require(root.is_absolute() and root.resolve(strict=True)==root,'DATA_ROOT')
        require(type(job) is dict and set(job)=={'schema','mode','archive_reference','manifest_reference','task_reference','policy_reference','request_reference'}
            and job['schema']==SCHEMA and job['mode']=='FULL_FIXED_ARCHIVE_ENGINEERING_ONLY','INPUT_JOB')
        require(job==parse(pinned(HERE/'input-job.json',JOB_SHA,8192)),'FIXED_INPUT_JOB')
        # Fixed legacy helper imports standard library only; it never starts its
        # CLI main. Every original source is pinned before fragment execution.
        helper_path=HERE/'reuse/preflight_material.py';raw=pinned(helper_path,REUSE_PINS[helper_path.name]);source_raw[helper_path]=raw
        helper=module(helper_path,raw,'_full_material_pure_helper')
        def read(ref):
            nonlocal last
            budget();last=copy.deepcopy(ref);path=helper.bound_ref(root,ref)
            if not path.exists():raise FileNotFoundError('required original unavailable')
            require(path.is_file() and path.stat().st_size<=MAX_BYTES,'ORIGINAL_FILE_BOUND')
            raw=path.read_bytes();require(sha(raw)==ref['sha256'],'ORIGINAL_PIN')
            record={'reference':copy.deepcopy(ref),'size_bytes':len(raw),'sha256':sha(raw)}
            references.setdefault(ref['path'],(path,raw,record))
            require(len(references)<=MAX_FILES and sum(len(x[1]) for x in references.values())<=MAX_BYTES,'ORIGINAL_READ_BUDGET')
            return raw
        bundle=read(job['archive_reference']);manifest_raw=read(job['manifest_reference']);task_raw=read(job['task_reference'])
        policy=parse(read(job['policy_reference']));request=parse(read(job['request_reference']))
        manifest=parse(manifest_raw);task=parse(task_raw)
        out['stage']='COMPLETE_ORIGINAL_MATERIAL_AND_OLD_CONTEXT'
        sources={name:str(HERE/'originals'/name) for name in helper.PINS}
        with helper.pure_closure(sources) as (loaded,receipts,_):
            out['sources']=receipts
            base=loaded['research_development_supply_contract'];projection=loaded['research_material_projection']
            require(request.get('context_sha256')==base.digest(request['context']),'ORIGINAL_CONTEXT')
            context=request['context'];require('material_initial' in context and 'material_reopen' not in context,'INITIAL_CONTEXT')
            descriptor=parse(read(context['material_initial']['descriptor_reference']))
            expected_refs={'bundle':job['archive_reference'],'manifest':job['manifest_reference'],'task':job['task_reference']}
            require(descriptor['source_inputs']==expected_refs,'DESCRIPTOR_SOURCE_BINDING')
            specification=parse(read(descriptor['specification_reference']))
            require(descriptor['projection_reference']==context['material_initial']['projection_reference'],'PROJECTION_REFERENCE')
            original_projection=projection.build_feature_material_projection(bundle,manifest_raw,task_raw,specification)
            out['calls'].append('UNCHANGED research_material_projection.build_feature_material_projection (all-member validator; old48 output retained)')
            require(original_projection==context['material_projection'],'ORIGINAL_48_CONTEXT_CHANGED')
            require(original_projection['material_fingerprint']==descriptor['material_fingerprint']==context['material_initial']['material_fingerprint'],'MATERIAL_FINGERPRINT')
            full=full_members(bundle,manifest,manifest_raw);budget()
            out['member_scope']=[{k:c[k] for k in ('component','artifact_path','sha256','byte_size','row_count')} for c in manifest['components']]
            out['stage']='UNCHANGED_CANDIDATE_COMPILATION'
            contract=parse(pinned(HERE/'execution-contract.json',CONTRACT_SHA));params=task['params']
            dsl=loaded['deterministic_hypothesis_dsl']
            validated=loaded['research_proposal_interface'].strict_validate(contract,dsl,params,manifest,policy['risk_limits'])
            require(helper.parse(encode(validated))==contract,'FROZEN_CANDIDATE_CHANGED')
            p=Path(sources['research_development_supply_contract.py'])
            tools,proof=helper.selected_module('_full_feature_scope',p,p.read_bytes(),
                {'validate_proposal_feature_scope','semantic_dsl','typed_dsl_guidance_v2'},{**base.__dict__,'copy':copy})
            tools.validate_proposal_feature_scope(validated,original_projection['feature_scope']);out['feature_scope']=copy.deepcopy(original_projection['feature_scope'])
            fp=HERE/'reuse/research_proposal_feasibility.py';raw=pinned(fp,REUSE_PINS[fp.name]);source_raw[fp]=raw
            feasibility=module(fp,raw,'_full_material_feasibility');out['feasibility']=feasibility.reject_provably_impossible_entries(validated)
            rendered=dsl.render_strategy_source('QFBasisCompressionConfirmationR1',validated)
            require(sha(rendered.encode())==RENDERED_SHA,'ORIGINAL_RENDERED_SOURCE_CHANGED')
            out['method_identity']=method_identity(rendered)
            cp=HERE/'reuse/consume_candidate.py';raw=pinned(cp,REUSE_PINS[cp.name]);source_raw[cp]=raw
            methods,method_closure=helper.selected_module('_full_original_methods',cp,raw,{'generated_methods','evaluate'},
                {'ast':ast,'copy':copy,'sha':sha})
            obj,method_pin=methods.generated_methods(rendered,validated)
            require(method_pin==out['method_identity']['interpreter_ast_sha256'],'ORIGINAL_METHOD_EXTRACTION_CHANGED')
            out['calls']+=['research_proposal_interface.strict_validate','research_development_materializer._validate_dsl',
                'research_development_supply_contract.validate_proposal_feature_scope',
                'research_proposal_feasibility.reject_provably_impossible_entries','deterministic_hypothesis_dsl.render_strategy_source',
                'Six exact original rendered dataframe methods on every futures/mark row']
            out['source_sha256']=sha(rendered.encode());out['rendered_methods_ast_sha256']=method_pin
            out['feature_scope_closure']=proof;out['generated_method_consumer_closure']=method_closure
            out['stage']='ALL_ROWS_DATAFRAME_EXECUTION';budget()
            import numpy as np
            import pandas as pd
            frame=pd.DataFrame(full['ohlcv'],columns=['timestamp_ms','open','high','low','close','volume'])
            frame['mark_close']=[r[4] for r in full['mark']]
            frame['date']=pd.to_datetime(frame['timestamp_ms'],unit='ms',utc=True)
            result=methods.evaluate(obj,frame)
            require(len(result)==len(frame) and result['timestamp_ms'].tolist()==frame['timestamp_ms'].tolist(),'EXECUTED_ROWS_LOST')
            begin,end=(int(datetime.strptime(s,'%Y%m%d').replace(tzinfo=timezone.utc).timestamp()*1000) for s in params['timerange'].split('-'))
            out['execution']=execution_summary(result,validated,begin,end)
            out['funding_scope']={'rows':len(full['funding']),'role':'FULL_RETAINED_EVENTS_CHECKED_NOT_FEATURES_OR_POSITION_CASHFLOWS'}
            out['formal_parent_contract']=parent_gap(request,task)
            out['runtime_dependencies']={'python':sys.version.split()[0],'pandas':pd.__version__,'numpy':np.__version__}
            out['stage']='FINAL_BYTE_IDENTITY';budget()
            for path,raw,_ in references.values():require(path.read_bytes()==raw,'ORIGINAL_CHANGED_DURING_CONSUMPTION')
            for path,raw in source_raw.items():require(path.read_bytes()==raw,'REUSED_SOURCE_CHANGED')
        # pure_closure also rechecks all eight complete originals on exit.
        out['full_history_consumed']=True
        out['outcome']='FULL_FIXED_MATERIAL_ENGINEERING_CONSUMED_NOT_ADMITTED'
        out['stage']='ENGINEERING_COMPLETE_FORMAL_GAPS_RETAINED'
    except (FileNotFoundError,NotADirectoryError):
        out['outcome']='INCOMPLETE_REQUIRED_ORIGINAL';out['missing_reference']=last
    except (ValueError,RuntimeError,KeyError,TypeError,AttributeError,OSError,SyntaxError,OverflowError,zipfile.BadZipFile) as error:
        out['outcome']='REJECTED';out['error_class']=type(error).__name__
        out['reason']=str(error)[:400] if isinstance(error,(ValueError,RuntimeError)) else type(error).__name__
    except Exception as error:
        out['outcome']='FAILED_CLOSED_PROGRAM_ERROR';out['error_class']=type(error).__name__
    finally:
        out['read_references']=[x[2] for x in references.values()]
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True);p.add_argument('--input',type=Path,default=HERE/'input-job.json');args=p.parse_args()
    require(args.input.is_file() and not args.input.is_symlink() and args.input.stat().st_size<=8192,'INPUT_FILE_BOUND')
    result=consume(args.root,parse(args.input.read_bytes()))
    sys.stdout.buffer.write(encode(result))
    return 0 if result['outcome']=='FULL_FIXED_MATERIAL_ENGINEERING_CONSUMED_NOT_ADMITTED' else 2


if __name__=='__main__':raise SystemExit(main())
