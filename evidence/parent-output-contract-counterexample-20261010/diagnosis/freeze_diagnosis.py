"""Create-only local diagnosis index; no remote execution."""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path
B=Path(__file__).resolve().parent
sha=lambda raw:hashlib.sha256(raw).hexdigest()


def put(name,value):
    with (B/name).open('x') as stream:json.dump(value,stream,indent=2,sort_keys=True);stream.write('\n')


def main():
    observed=json.loads((B/'REMOTE_READONLY_R2.json').read_bytes())
    contract=json.loads((B/'REMOTE_CONTRACT.json').read_bytes())
    original=B.parent/'cost-r7-parent-main-helpers/MAIN_NATIVE_RESULT.json'
    tests=json.loads((B/'PURE_COUNTEREXAMPLES.json').read_bytes())
    put('RESULT.json',{'status':'MODEL_OUTPUT_CONTRACT_UNMET_NOT_ACCEPTANCE',
        'final_content_sha256':contract['native_final']['content_sha256'],
        'native_original_sha256':'a4d40848089b5f304ca445331ed7226d36ea6dd0e0454ce55f67c70adda631fa',
        'Main_receipt':{'path':str(original),'sha256':sha(original.read_bytes())},
        'wire_sha256':observed['wire_sha256'],'response_format_present':False,
        'tools_present':False,'structured_tool_calls':0,'provider_content_equals_sdk_final':True,
        'SDK_request_overrides_path_source_verified':True,'new_full_SDK_wire_validation_performed':False,
        'prompt_specific_causality_proven':False,'decision_can_be_recovered_by_stripping_DSML':False,
        'tests':tests,'readonly_SSH_calls':4,'Provider_calls':0,'SDK_constructs':0,'remote_writes':0,
        'Cloud_source_modified':False,'old_frozen_artifacts_modified':False,'signatures':0,
        'raw_reasoning_exported':False,'same_stage_retry_permitted':False,
        'risk_micro_cny_retained_per_Main':11075584,'actual_charge':None,
        'official_sources':['https://api-docs.deepseek.com/guides/json_mode/',
                            'https://api-docs.deepseek.com/api/create-chat-completion/']})
    files=[]
    for p in sorted(B.iterdir()):
        if p.is_file() and p.name!='MANIFEST.json':
            raw=p.read_bytes();files.append({'path':p.name,'bytes':len(raw),'sha256':sha(raw)})
    put('MANIFEST.json',{'schema':'qf_parent_terminal_readonly_diagnosis_v1',
        'created_utc':datetime.now(timezone.utc).isoformat(),'files':files,
        'file_count':len(files),'total_bytes':sum(x['bytes'] for x in files)})
    print(json.dumps({'manifest_sha256':sha((B/'MANIFEST.json').read_bytes()),
                     'files':len(files),'bytes':sum(x['bytes'] for x in files)}))


if __name__=='__main__':main()
