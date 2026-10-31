"""Exact existing five-file closure adaptation; local Main sealing defaults OFF.

No Root/network/service actions. Main supplies the fresh captured five physical
files under inputs/current/ and confirms their exact pins only after readback.
Unknown versions refuse: this is not a general updater or whole-W replacement.
"""
from pathlib import Path
import ast,hashlib,json,os,sys

MAIN_CURRENT_CLOSURE_PINS=None
EXPECTED={
 'operating_report.py':{'bytes':158730,'sha256':'63da6bde140e1b88446820ff4a2637ceecbe8738ed1fef5e6629f3bd5b709973'},
 'reporting_snapshot.py':{'bytes':142445,'sha256':'1ceed527dbe0bac5ee1eb928799bf71567647b491d8d81345bec5e4c805a333c'},
 'reporting_dimensions.py':{'bytes':42065,'sha256':'819d62f64c5fb29bc0b483135bd725e6f60282cbdff9db3e8aec52e2300f91d4'},
 'reporting_evidence.py':{'bytes':48079,'sha256':'2cab89bf7e3736ce0d05d666e52481f86debe8cd280ee3f5e305320f16a5b305'},
 'reporting_front.py':{'bytes':18522,'sha256':'b15cd1b7dc4b9fa22505e79f63c1033b9611ee6058192ef080d9815f6392df6b'}}
HELPER_SHA256='ef87c2e2a67248771fc878d7ab8b2ba1ef7fecd78ba6ef05dac3604d60720166'
CHANGED=('_ri_readonly','_ri_intake','collect_research_operating_v1','render_research_operating_v1')
ADDED='_ri_research_result_receipts'
OLD_HOOK="    result['source_watermarks']['research_operating_v1'] = result['research_operating_v1']['sources']['research_intake']\n"
NEW_HOOK=OLD_HOOK+"    result['source_watermarks']['research_result_receipts'] = result['research_operating_v1']['sources']['research_result_receipts']\n"

def pin(b):return {'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def funcs(raw):return {n.name:n for n in ast.parse(raw).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
def section(lines,node):return ''.join(lines[node.lineno-1:node.end_lineno])
def adapt(snapshot,helper):
 if pin(snapshot)!=EXPECTED['reporting_snapshot.py']or pin(helper)['sha256']!=HELPER_SHA256:raise ValueError('FIXED_SOURCE_PIN')
 old=funcs(snapshot);new=funcs(helper)
 if ADDED in old or ADDED not in new or any(n not in old for n in CHANGED):raise ValueError('EXACT_FUNCTION_SET')
 # Every other helper object already in the snapshot is preserved exactly.
 for name,node in new.items():
  if name not in(*CHANGED,ADDED)and(name not in old or ast.dump(node,include_attributes=False)!=ast.dump(old[name],include_attributes=False)):raise ValueError('UNRELATED_HELPER_OBJECT_CHANGED')
 old_lines=snapshot.decode().splitlines(keepends=True);new_lines=helper.decode().splitlines(keepends=True)
 replacements=[]
 for name in CHANGED:
  replacement=section(new_lines,new[name])+'\n'
  if name=='_ri_intake':replacement=section(new_lines,new[ADDED])+'\n\n\n'+replacement
  replacements.append((old[name].lineno-1,old[name].end_lineno,replacement))
 for start,end,replacement in sorted(replacements,reverse=True):old_lines[start:end]=[replacement]
 out=''.join(old_lines)
 if out.count(OLD_HOOK)!=1 or NEW_HOOK in out:raise ValueError('EXACT_WATERMARK_HOOK')
 out=out.replace(OLD_HOOK,NEW_HOOK)
 if not any(isinstance(n,ast.Import)and any(a.name=='re'for a in n.names)for n in ast.parse(snapshot).body):raise ValueError('EXISTING_STDLIB_RE_REQUIRED')
 compile(out,'reporting_snapshot.py','exec')
 return out.encode()
def build(captured,helper):
 if set(captured)!=set(EXPECTED)or {n:pin(b)for n,b in captured.items()}!=EXPECTED:raise ValueError('COMPLETE_ORIGINAL_FIVE_PIN')
 result=dict(captured);result['reporting_snapshot.py']=adapt(captured['reporting_snapshot.py'],helper)
 if any(result[n]!=captured[n]for n in EXPECTED if n!='reporting_snapshot.py'):raise ValueError('UNCHANGED_FOUR')
 return result
def main():
 if MAIN_CURRENT_CLOSURE_PINS!=EXPECTED or sys.argv[1:]:raise ValueError('DEFAULT_OFF_FRESH_MAIN_FIVE_PINS_REQUIRED')
 if os.geteuid()==0:raise ValueError('LOCAL_GENERATION_ONLY')
 base=Path(__file__).resolve().parent;captured={}
 for name in EXPECTED:
  p=base/'inputs/current'/name
  if not p.is_file()or p.is_symlink()or p.resolve()!=p.absolute():raise ValueError('FIXED_PHYSICAL_INPUT')
  captured[name]=p.read_bytes()
 helper=(base/'source/executor/reporting_intake_v1.py').read_bytes();result=build(captured,helper)
 out=base/'generated-current';out.mkdir(mode=0o700)
 receipt={'schema':'R44_DAILY_RESULT_COVERAGE_BUILD_V1','original_five':EXPECTED,'helper':pin(helper),
  'result_five':{n:pin(b)for n,b in result.items()},'changed_runtime_members':['reporting_snapshot.py'],
  'new_runtime_module_count':0,'Root_calls':0,'actual_deployment_verified':False,
  'authority':'CANDIDATE_BYTES_ONLY_MAIN_ORIGINAL_CLOSURE_VALIDATION_AND_CAS_REQUIRED'}
 files=dict(result)
 files['BUILD_RECEIPT.json']=(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode()
 for name,raw in files.items():
  fd=os.open(out/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
  with os.fdopen(fd,'wb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
 return {'output':str(out),'receipt':pin(files['BUILD_RECEIPT.json']),'published':False}
if __name__=='__main__':print(json.dumps(main(),sort_keys=True))
