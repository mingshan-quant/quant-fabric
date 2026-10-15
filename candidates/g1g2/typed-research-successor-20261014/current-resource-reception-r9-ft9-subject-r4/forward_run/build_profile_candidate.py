"""Pure original RUN profile rebase, no source staging/activation/authority."""
from copy import deepcopy
import hashlib
import json

OLD={'research_program_controller.py':'27e37539edaac37de3dbe31771021bd4054786234d0b4d40fcf010cdef1ba298',
     'development_economic_interpretation.py':'1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6'}
NEW = {'research_program_controller.py': '51d08d9265c0439f95901168a732ad579a09d93d594dd2fe404612d340f0939a', 'development_economic_interpretation.py': 'ded465a1c92bf9b8fcb67be1f5ebc3d823735e4525085982cb0e877e62526fc9'}

def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def candidate(profile, original_bytes, forward_bytes):
 if (type(profile) is not dict or set(profile)!={'schema_version','mission','profiles','dependencies','source_directory'} or
     profile['schema_version']!='deterministic_RUN_role_source_profile_v1' or
     profile['mission']!='CODEX-QUANT-ROOT-ASCENT-20260909' or set(original_bytes)!=set(OLD) or set(forward_bytes)!=set(NEW)):
  raise ValueError('FT9_RUN_PROFILE_SOURCE_FIELDS')
 for name,pin in OLD.items():
  if (type(original_bytes[name]) is not bytes or type(forward_bytes[name]) is not bytes or sha(original_bytes[name])!=pin or
      sha(forward_bytes[name])!=NEW[name] or profile['profiles']['control'].get(name)!=pin):
   raise ValueError('FT9_RUN_ACTUAL_BASE_SOURCE_MISMATCH')
 prior=sha(canonical({'profiles':profile['profiles'],'dependencies':profile['dependencies']}))
 if profile['source_directory']!='11_packages/research_supply/run-source-'+prior+'/runtime':raise ValueError('FT9_RUN_BASE_CONTENT_ADDRESS')
 output=deepcopy(profile)
 output['profiles']['control'].update(NEW)
 identity=sha(canonical({'profiles':output['profiles'],'dependencies':output['dependencies']}))
 output['source_directory']='11_packages/research_supply/run-source-'+identity+'/runtime'
 return output
