"""Pure content-addressed RUN rebase. Main alone stages/adopts the candidate."""
from copy import deepcopy
import hashlib
import json

OLD={'research_program_controller.py':'27e37539edaac37de3dbe31771021bd4054786234d0b4d40fcf010cdef1ba298',
     'development_economic_interpretation.py':'1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6'}
NEW={'research_program_controller.py': '4264198406bb9dff5af21bf01e72aaedd5d315bc8f5384261cb6b79f5e3e4b47', 'development_economic_interpretation.py': 'ded465a1c92bf9b8fcb67be1f5ebc3d823735e4525085982cb0e877e62526fc9', 'ft9_original_qf_native_execution_contract.py': 'bb584ea7505a29cb6429768f7f41c285b841c94c9f97cc49beeee5d16cbd558b', 'ft9_original_qf_ft9_capsule_forward_r2.py': '2c2110a0ea086cd21595fc69244091fb6d8f1e21c5d61bb8fae4de953ec6e667', 'ft9_original_qf_native_cashflow_v2.py': 'bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603', 'ft9_original_qf_research_cashflow.py': 'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b', 'ft9_original_qf_ft9_memory_export_r1.py': 'ac6590349ab36c3bcb46196790baea728c0904c9cf68e2a1aa50f56f885f775d', 'qf_ft9_received_cost_r1.py': '00ac4591871d5d96610392dd11f782c76e824801e0a792a49efe4e639bfa2514'}

def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def candidate(profile,original_bytes,forward_bytes):
    if (type(profile) is not dict or set(profile)!={'schema_version','mission','profiles','dependencies','source_directory'} or
        profile['schema_version']!='deterministic_RUN_role_source_profile_v1' or
        profile['mission']!='CODEX-QUANT-ROOT-ASCENT-20260909' or set(original_bytes)!=set(OLD) or set(forward_bytes)!=set(NEW)):
        raise ValueError('FT9_RUN_SOURCE_FIELDS')
    for name,pin in OLD.items():
        if (type(original_bytes[name]) is not bytes or sha(original_bytes[name])!=pin or
            profile['profiles']['control'].get(name)!=pin):raise ValueError('FT9_RUN_ACTUAL_BASE_SOURCE')
    for name,pin in NEW.items():
        if type(forward_bytes[name]) is not bytes or sha(forward_bytes[name])!=pin:raise ValueError('FT9_RUN_FORWARD_SOURCE')
    before=sha(canonical({'profiles':profile['profiles'],'dependencies':profile['dependencies']}))
    if profile['source_directory']!='11_packages/research_supply/run-source-'+before+'/runtime':raise ValueError('FT9_RUN_BASE_CONTENT_ADDRESS')
    output=deepcopy(profile)
    for name,pin in NEW.items():
        if name in OLD:output['profiles']['control'][name]=pin
        else:
            if any(name in role for role in output['profiles'].values()):raise ValueError('FT9_RUN_NAMESPACE_COLLISION')
            output['profiles']['material'][name]=pin
    helper='qf_ft9_received_cost_r1.py';data=sorted(set(NEW)-set(OLD)-{helper})
    output['dependencies'][helper]=data
    for name in data:output['dependencies'][name]=[]
    output['dependencies']['research_program_controller.py']=sorted(set(output['dependencies']['research_program_controller.py'])|{helper})
    if any(len(role)>32 for role in output['profiles'].values()):raise ValueError('FT9_RUN_ORIGINAL_ROLE_COUNT_BOUND')
    after=sha(canonical({'profiles':output['profiles'],'dependencies':output['dependencies']}))
    output['source_directory']='11_packages/research_supply/run-source-'+after+'/runtime'
    return output
