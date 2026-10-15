"""Offline exact-function delta; never imports/executes the Worker or SDK.

The caller supplies actual composition sources. Unchanged functions/source bytes
are retained; current entry code-shape compatibility fixes cannot be overlaid.
The original release builder must regenerate its closed loader index/pins.
"""
import ast
import hashlib
from pathlib import Path

CHANGES={}


def sha(raw):return hashlib.sha256(raw).hexdigest()
def segment(raw,name):
    text=raw.decode();nodes=[n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:raise ValueError('FT9_DELTA_FUNCTION')
    n=nodes[0];lines=text.splitlines(keepends=True)
    return ''.join(lines[n.lineno-1:n.end_lineno]).encode(),n.lineno,n.end_lineno


def replacements(source_root,baseline):
    """Only four original functions plus existing evidence flush routing."""
    rows=[]
    specs=[('qf_ft9_kernel_parent_r7/preparation.py','persist_capture'),
           ('qf_ft9_kernel_parent_r7/parent.py','run'),
           ('qf_ft9_kernel_parent_r7/entry.py','execute'),
           ('qf_typed_migration_r2/contract.py','parent_plan')]
    for path,name in specs:
        raw=(source_root/path).read_bytes();body,start,end=segment(raw,name)
        if sha(body)!=baseline[path+':'+name]:raise ValueError('FT9_DELTA_ACTUAL_FUNCTION_CHANGED:'+path)
        text=body.decode()
        if name=='persist_capture':
            old="directory=Path(prepared.io.layout(prepared.task['params'])['backtest_results_path'])"
            new="directory=Path(prepared.io.active['paths']['evidence_outbox'])\n    prepared.window.mkdir(directory)"
        elif name=='run':
            old="return dict(schema='typed_FT9_kernel_parent_return_r7'"
            new="parent_result=dict(schema='typed_FT9_kernel_parent_return_r7'"
        elif name=='execute':
            old=text[text.index(' # Preserve the complete capsule'):]
            new=" # Parent now persists/uploads full evidence on the original outbox.\n # Never replicate its complete cashflow/capsule in active/result metadata.\n model.need(type(result) is dict and result.get('schema')=='typed_FT9_evidence_reference_return_r1' and\n  result.get('task_id')==task_id and result.get('result_status') in ('success','partial') and\n  len(model.encoded(result))<=8192,'ORIGINAL_RESULT_ACK_RECORD_BOUND')\n return result\n"
        else:
            old="'max_created_files': 12 if version=='2026.9'"
            new="'max_created_files': 16 if version=='2026.9'"
        if text.count(old)!=1:raise ValueError('FT9_DELTA_CALLSITE')
        text=text.replace(old,new)
        if name=='run':
            text+="\n from qf_typed_migration_r2 import loaded\n import qf_ft9_evidence_transport_r1 as evidence_transport\n loaded.module(evidence_transport)\n return evidence_transport.finalize(prepared,outcome['capsule'],parent_result)\n"
        # Keep the original FT8 plan byte/value semantics; the new typed FT9
        # inventory changes only names, still inside96MiB/64MiB original limits.
        if name=='parent_plan':
            text=text.replace("return {'schema': SCHEMA", "result={'schema': SCHEMA",1)
            text+="\n    if version=='2026.9' and p.get('D_ft_child_export')=='typed-FT9-finite-backtesting-memory-r5':\n        result['schema']='typed_D_parent_effects_contract_r3_ft9_evidence'\n        result['effects']=result['effects']+['two_immutable_original_evidence_sidecars_result_ACK_and_exact_sidecar_retirement']\n    return result\n"
        lines=raw.decode().splitlines(keepends=True);forward=''.join(lines[:start-1])+text+''.join(lines[end:])
        compile(forward,path,'exec',dont_inherit=True)
        rows.append({'path':path,'function':name,'old_function_sha256':sha(body),
                     'new_function_sha256':sha(text.encode()),'original_sha256':sha(raw),
                     'forward_sha256':sha(forward.encode()),'content':forward})
    return rows


def flush_delta(raw,body_sha):
    text=raw.decode();tree=ast.parse(text)
    klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
    fn=next(n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name=='_flush_evidence_outbox')
    lines=text.splitlines(keepends=True);body=''.join(lines[fn.lineno-1:fn.end_lineno])
    if sha(body.encode())!=body_sha:raise ValueError('FT9_FLUSH_ACTUAL_FUNCTION_CHANGED')
    anchor='                    meta = json.loads(meta_path.read_text(encoding="utf-8"))\n                    # Payload JSON and retry metadata share this directory.'
    added="                    if meta_path.name.startswith(('source-capsule-', 'ft9-result-')) and meta_path.name.endswith(('.zip.json', '.evidence.json')):\n                        import qf_ft9_evidence_transport_r1 as _ft9_evidence\n                        from qf_typed_migration_r2 import loaded as _ft9_loaded\n                        _ft9_loaded.module(_ft9_evidence)\n                        _ft9_evidence.replay(self, meta_path, directory)\n                        continue\n"
    if body.count(anchor)!=1:raise ValueError('FT9_FLUSH_CALLSITE')
    new=body.replace(anchor,added+anchor)
    # Typed metadata never reaches the legacy sidecar mutation/deletion path,
    # even when an exception is raised by custody or upload.
    anchor2='                        if not meta_valid:'
    replacement="                        if meta_path.name.startswith(('source-capsule-', 'ft9-result-')) and meta_path.name.endswith(('.zip.json', '.evidence.json')):\n                            continue\n"+anchor2
    if new.count(anchor2)!=1:raise ValueError('FT9_FLUSH_EXCEPTION_CALLSITE')
    new=new.replace(anchor2,replacement)
    result=''.join(lines[:fn.lineno-1])+new+''.join(lines[fn.end_lineno:])
    compile(result,'local_worker_client.py','exec',dont_inherit=True)
    return result


def compose(bundle_root,index_path,worker_path,output_root):
    """Build a delta beside (never over) the actual preserved composition."""
    import json,re
    here=Path(__file__).absolute().parents[1]
    output_root=Path(output_root)
    if output_root.exists():raise ValueError('FT9_DELTA_OUTPUT_EXISTS')
    bundle_root=Path(bundle_root).absolute();index_path=Path(index_path).absolute()
    original_index=index_path.read_bytes()
    if len(original_index)>256*1024:raise ValueError('FT9_DELTA_INDEX_BOUND')
    index=json.loads(original_index);members=index['members']
    pins=json.loads((here/'integration/BASE_FUNCTION_PINS.json').read_bytes())
    # Use actual row paths (flat Windows package or source-runtime layout).
    by_module={p[:-3].replace('/','.'):p for p in ('qf_ft9_kernel_parent_r7/preparation.py','qf_ft9_kernel_parent_r7/parent.py','qf_ft9_kernel_parent_r7/entry.py','qf_typed_migration_r2/contract.py')}
    import tempfile
    with tempfile.TemporaryDirectory() as temp:
        normalized=Path(temp)
        originals={}
        for module,relative in by_module.items():
            row=members[module];path=bundle_root/row['path'];raw=path.read_bytes()
            if len(raw)>256*1024 or sha(raw)!=row['sha256']:raise ValueError('FT9_DELTA_INDEX_BASE_SOURCE')
            originals[relative]=(row,raw);target=normalized/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
        rows=replacements(normalized,pins)
    outputs={};changed=[]
    for row in rows:
        module=row['path'][:-3].replace('/','.');prior=members[module];raw=row.pop('content').encode()
        outputs[prior['path']]=raw;members[module]=dict(prior,sha256=sha(raw),bytes=len(raw));changed.append(row)
    # Top-level modules share the accepted top-level source directory; no import
    # aliases or obsolete source files are substituted into the current package.
    reference=members['qf_resource_observer_custody_r6']['path'];prefix=str(Path(reference).parent)
    for name in ('qf_ft9_received_cost_r1.py','qf_ft9_evidence_transport_r1.py'):
        module=name[:-3]
        if module in members:raise ValueError('FT9_DELTA_NAMESPACE_COLLISION')
        raw=(here/'runtime'/name).read_bytes();relative=str(Path(prefix)/name)
        outputs[relative]=raw;members[module]={'path':relative,'bytes':len(raw),'sha256':sha(raw)}
    for p in sorted((here/'runtime').glob('ft9_original_*.py')):outputs[str(Path(prefix)/p.name)]=p.read_bytes()
    # Original checker deliberately has no self-entry, avoiding a hash cycle.
    if 'qf_typed_migration_r2.loaded' in members:raise ValueError('FT9_DELTA_CHECKER_SELF_PIN_UNSUPPORTED')
    checker_row_path=str(Path(members['qf_typed_migration_r2.contract']['path']).parent/'loaded.py')
    checker=(bundle_root/checker_row_path).read_bytes();text=checker.decode()
    match=re.search(r"^INDEX_SHA='([0-9a-f]{64})'$",text,re.M)
    if not match or match[1]!=sha(original_index):raise ValueError('FT9_DELTA_ACTUAL_INDEX_BINDING')
    new_index=(json.dumps(index,sort_keys=True,indent=2)+'\n').encode()
    text=text[:match.start(1)]+sha(new_index)+text[match.end(1):]
    outputs[checker_row_path]=text.encode()
    outputs[str(index_path.relative_to(bundle_root))]=new_index
    worker=Path(worker_path).read_bytes()
    if len(worker)>1048576:raise ValueError('FT9_DELTA_WORKER_BOUND')
    outputs['local_worker_client.py']=flush_delta(worker,'ab733b5bfae465b6e47d21256a85e54f1dc9abc93eeffda13f64c7a1fceb5448').encode()
    output_root.mkdir(parents=True)
    for relative,raw in outputs.items():
        path=Path(relative)
        if path.is_absolute() or '..' in path.parts:raise ValueError('FT9_DELTA_SOURCE_PATH')
        target=output_root/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    receipt={'schema':'FT9_future_single_Worker_composition_delta_r1','original_index_sha256':sha(original_index),
        'new_index_sha256':sha(new_index),'base_worker_sha256':sha(worker),
        'new_worker_sha256':sha(outputs['local_worker_client.py']),'function_changes':changed,
        'members':[{'path':p,'bytes':len(raw),'sha256':sha(raw)} for p,raw in sorted(outputs.items())],
        'other_original_bytes_preserved':True,'runtime_adoption':False,'resource_or_grant':False}
    (output_root/'DELTA_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt


if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser()
    parser.add_argument('--bundle-root',required=True);parser.add_argument('--implementation-index',required=True)
    parser.add_argument('--worker-source',required=True);parser.add_argument('--out',required=True)
    args=parser.parse_args()
    result=compose(args.bundle_root,args.implementation_index,args.worker_source,args.out)
    print(json.dumps({'schema':result['schema'],'members':len(result['members']),'runtime_adoption':False}))
