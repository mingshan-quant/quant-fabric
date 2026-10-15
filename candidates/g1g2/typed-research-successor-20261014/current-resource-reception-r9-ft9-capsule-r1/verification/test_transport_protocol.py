"""Source-owned protocol fixture with explicit fake writer/network/native retirement.

No original SDK, RuleR2, Windows Job, API, DB or qualification routine executes.
This verifies ordering/retention/reference capacity, never physical custody.
"""
from pathlib import Path
from types import SimpleNamespace,ModuleType
import sys,json,tempfile,runpy
HERE=Path(__file__).resolve().parents[1];sys.dont_write_bytecode=True
fixture={'__file__':str(HERE/'verification/test_received.py')}
fixture_source=(HERE/'verification/test_received.py').read_text().split('cases=[]',1)[0]
exec(compile(fixture_source,'own_receipt_fixture_setup','exec'),fixture)
h,t,raw,parent,task=(fixture[k] for k in ('h','t','raw','parent','task'))
original_upload=t.upload;original_retire=t.retire_sidecar
package=ModuleType('qf_ft9_kernel_parent_r7');preparation=ModuleType('qf_ft9_kernel_parent_r7.preparation')
package.preparation=preparation;sys.modules[package.__name__]=package;sys.modules[preparation.__name__]=preparation
migration=ModuleType('qf_typed_migration_r2');migration.loaded=SimpleNamespace(module=lambda m:None);sys.modules[migration.__name__]=migration
cases=[]
def check(name,value):assert value,name;cases.append({'name':name,'status':'PASS'})
for mode in ('success','lost_capsule_ACK','lost_result_ACK','ACK_receipt_write_failure'):
 with tempfile.TemporaryDirectory() as directory:
    root=Path(directory);calls=[];writes=[];deletes=[]
    def write_new(prepared,path,data):
        if mode=='ACK_receipt_write_failure' and path.suffix=='.ack':raise OSError('SYNTHETIC_PRIVATE_TEXT_MUST_NOT_EXPORT')
        assert not path.exists();path.write_bytes(data);writes.append(path.name);return {'synthetic':True}
    preparation.write_new=write_new
    window=SimpleNamespace(budget_check=lambda:True,mkdir=lambda p:p.mkdir(exist_ok=True))
    actual=SimpleNamespace(active={'paths':{'evidence_outbox':root}})
    prepared=SimpleNamespace(task=task,window=window,io=actual)
    p=json.loads(json.dumps(parent));cap=root/('source-capsule-'+h.digest(p['capsule_reference']['context'])[:24]+'.zip');cap.write_bytes(raw);p['capsule_reference']['path']=str(cap)
    def upload(prepared,path,data,kind):
        calls.append(kind)
        assert sorted(x.name for x in root.glob('*.json'))==sorted([cap.name+'.json','ft9-result-'+h.digest(p['capsule_reference']['context'])[:24]+'.evidence.json'])
        if (mode=='lost_capsule_ACK' and kind==h.TYPE) or (mode=='lost_result_ACK' and kind=='freqtrade_min_backtest'):raise TimeoutError('SYNTHETIC_PRIVATE_TEXT_MUST_NOT_EXPORT')
        return t.ack(data,{'status':'stored','file_id':path.name,'size_bytes':len(data),'content_sha256':h.sha(data)})
    def retire(prepared,path,expected):
        assert path.read_bytes()==expected and any(root.glob('*.ack'));deletes.append(path.name);path.unlink()
    t.upload=upload;t.retire_sidecar=retire
    result=t.finalize(prepared,raw,p)
    check(mode+'_small_reference',len(h.encoded(result))<=8192 and 'D_FT9_kernel' not in result and 'trade_cashflow_evidence' not in result)
    check(mode+'_raw_exception_not_exported','SYNTHETIC_PRIVATE_TEXT' not in h.encoded(result).decode())
    check(mode+'_capsule_and_report_retained',cap.exists() and len(list(root.glob('*.evidence')))==1)
    check(mode+'_no_refund_or_rerun',result['refund'] is False and result['automatic_retry'] is False and result['old_charge_released'] is False)
    if mode=='success':
        check('strict_ACK_order',calls==[h.TYPE,'freqtrade_min_backtest'])
        check('ACK_receipt_before_exact_sidecar_retirement',len(deletes)==2 and len(list(root.glob('*.ack')))==1)
        check('original_pending_JSON_scan_empty_after_success',not list(root.glob('*.json')))
        check('only_three_additional_names_beside_capsule_report',len(writes)==4) # report+2sidecars+ACK
    else:
        check(mode+'_partial_and_pending',result['result_status']=='partial' and result['queue_metadata_pending'] is not False and len(list(root.glob('*.json')))==2 and not deletes)
        if mode=='lost_capsule_ACK':check('result_not_sent_without_capsule_ACK',calls==[h.TYPE])
    check(mode+'_meta_no_token_or_params',all('lease_token' not in f.read_text() and 'strategy_file_content' not in f.read_text() for f in root.glob('*.json')))
# Regression: first exact sidecar retired, second native retirement fails.
# Next original-window replay must consume the saved immutable ACK pair rather
# than require the now-retired sibling metadata to reappear.
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory);window=SimpleNamespace(budget_check=lambda:True,mkdir=lambda p:p.mkdir(exist_ok=True))
 io=SimpleNamespace(active={'paths':{'evidence_outbox':root}},_typed_window=window,_task=task)
 worker=SimpleNamespace(_research_d_io=io);prepared=SimpleNamespace(task=task,window=window,io=io,worker=worker)
 preparation.write_new=lambda prepared,path,data:(path.write_bytes(data) if not path.exists() else (_ for _ in ()).throw(ValueError('fixture overwrite')))
 p=json.loads(json.dumps(parent));cap=root/('source-capsule-'+h.digest(p['capsule_reference']['context'])[:24]+'.zip');cap.write_bytes(raw);p['capsule_reference']['path']=str(cap)
 uploads=[]
 def strict_upload(prepared,path,data,kind):
  uploads.append(kind);return t.ack(data,{'status':'stored','file_id':path.name,'size_bytes':len(data),'content_sha256':h.sha(data)})
 def fail_second(prepared,path,expected):
  assert path.read_bytes()==expected
  if path.name.endswith('.evidence.json'):raise OSError('synthetic second retirement failure')
  path.unlink()
 t.upload=strict_upload;t.retire_sidecar=fail_second
 first=t.finalize(prepared,raw,p);remaining=list(root.glob('*.json'))
 check('partial_retirement_preserves_ACK_and_remaining_sidecar',first['result_status']=='partial' and len(remaining)==1 and len(list(root.glob('*.ack')))==1 and not cap.with_name(cap.name+'.json').exists())
 parent_module=ModuleType('qf_ft9_kernel_parent_r7.parent');parent_module.prepare=lambda w,task:prepared;package.parent=parent_module;sys.modules[parent_module.__name__]=parent_module
 t.retire_sidecar=lambda prepared,path,expected:(None if path.read_bytes()!=expected else path.unlink())
 replay=t.replay(worker,remaining[0],root)
 check('remaining_sidecar_replay_recovers_missing_retired_sibling',replay['status']=='stored' and not list(root.glob('*.json')))
 check('partial_retirement_recovery_keeps_payload_ACK_bytes',cap.read_bytes()==raw and len(list(root.glob('*.evidence')))==1 and len(list(root.glob('*.ack')))==1)
 check('recovery_did_not_rerun_native_kernel',uploads==[h.TYPE,'freqtrade_min_backtest',h.TYPE,'freqtrade_min_backtest'])
t.upload=original_upload;t.retire_sidecar=original_retire
# Same byte framing as the actual original193 method; pure bytes only.
import ast
packet=json.loads((HERE/'inputs/c1090b57/worker193-transport-original-slices.json').read_bytes())
body=next(r['original_utf8'] for r in packet['slices'] if r['symbol']=='LocalWorker._encode_multipart')
import textwrap
namespace={};exec(compile(textwrap.dedent(body),'original193:_encode_multipart','exec'),namespace)
fields={'node_id':'local-01','task_id':task['task_id'],'evidence_type':h.TYPE};boundary='fixedPureFixtureBoundary'
expected=namespace['_encode_multipart'](None,fields,{'file':('capsule.zip',raw)},boundary)
check('actual193_original_multipart_bytes_equal',t.multipart(task['task_id'],'capsule.zip',h.TYPE,raw,boundary)==expected)
print(json.dumps({'schema':'FT9_original_outbox_protocol_fixture_r1','tests':len(cases),'cases':cases,'explicit_boundary_doubles':['temporary writer','fake stored ACK network','fake native sidecar retirement'],'actual_Windows_or_transport_qualification':False,'production_calls':0},sort_keys=True))
