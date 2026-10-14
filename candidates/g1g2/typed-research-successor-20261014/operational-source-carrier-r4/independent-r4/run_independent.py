"""Exact final clock/lease statements only; no repeated61 graph or native."""
import ast,hashlib,importlib.util,json,sys,types
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.dont_write_bytecode=True
BASE=Path(__file__).absolute().parent.parent;C=BASE/'operational-source-carrier-r4';OLD=BASE/'operational-source-carrier-r3';OUT=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='aa72362e1a35ce2fdd6f8407fd7bcd6b0fde0f20d4c3115006f3049484e940dc'
m=json.loads(raw);rows=[]
for row in m['files']:
 b=(C/row['path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row.get('git_blob_sha1',row.get('git_blob'));rows.append(dict(row,match=True))
source=(C/'runtime/qf_d_operational_source_carrier_v1.py').read_bytes();prior=(OLD/'runtime/qf_d_operational_source_carrier_v1.py').read_bytes()
newtree=ast.parse(source);oldtree=ast.parse(prior)
funcs=lambda t:{n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,ast.FunctionDef)}
a,b=funcs(oldtree),funcs(newtree);assert set(a)==set(b) and [k for k in a if a[k]!=b[k]]==['run']
fn=next(n for n in newtree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
selected=next(n for n in ast.walk(fn) if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='end')
guard_lines=[line for line in source.decode().splitlines(keepends=True)[selected.lineno-1:selected.lineno+2]]
removed=''.join(source.decode().splitlines(keepends=True)[:selected.lineno-1]+source.decode().splitlines(keepends=True)[selected.lineno+2:]).encode()
assert removed==prior
segment=ast.parse(''.join(line[2:] for line in guard_lines));assert len(segment.body)==4 or len(segment.body)==3
# Source has two semicolon-separated need calls on the middle physical line.
assert len(segment.body)==4
spec=importlib.util.spec_from_file_location('independent_carrier_r4',C/'runtime/qf_d_operational_source_carrier_v1.py');carrier=importlib.util.module_from_spec(spec);sys.modules[spec.name]=carrier;spec.loader.exec_module(carrier)
base=datetime(2026,10,14,4,0,tzinfo=timezone.utc);cases=[]
def test(name,end,mono,lease,expected=None):
 class Clock:
  @staticmethod
  def now(tz):return end
  @staticmethod
  def fromisoformat(text):return datetime.fromisoformat(text)
 env=dict(datetime=Clock,timezone=timezone,now=base,time=types.SimpleNamespace(monotonic=lambda:mono),started=0.,MAX_SECONDS=10,task={'lease_expires_at':lease.isoformat()},need=carrier.need)
 try:exec(compile(segment,'<exact-final-guard-AST>','exec'),env)
 except carrier.Refused as exc:
  assert exc.code==expected,(name,exc.code,expected)
 else:assert expected is None,name
 cases.append(dict(name=name,status='PASS',expected_predicate=expected))
test('valid_final_guard',base+timedelta(seconds=1),9.,base+timedelta(seconds=20))
test('exact_10s_allowed_inside_lease',base+timedelta(seconds=1),10.,base+timedelta(seconds=20))
test('late_C_read_11s_refused',base+timedelta(seconds=1),11.,base+timedelta(seconds=20),'DEADLINE')
test('one_tick_above_10s_refused',base+timedelta(seconds=1),10.000001,base+timedelta(seconds=20),'DEADLINE')
test('UTC_rollback_after_C_read_refused',base-timedelta(microseconds=1),1.,base+timedelta(seconds=20),'CLOCK')
test('lease_equal_final_time_refused',base+timedelta(seconds=2),2.,base+timedelta(seconds=2),'LEASE')
test('lease_expired_during_C_read_refused',base+timedelta(seconds=3),3.,base+timedelta(seconds=2),'LEASE')
record=json.loads((C/'verification/AUTHOR_RESULTS.json').read_bytes());assert record['tests']==30
(OUT/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),files=len(rows),bytes=sum(r['bytes'] for r in rows),rows=rows,author_record_cases=30,author_full61_not_rerun=True),indent=2)+'\n')
(OUT/'INDEPENDENT_RESULTS.json').write_text(json.dumps(dict(schema='source_carrier_final_clock_guard_independent_r4',cases=cases,count=len(cases),exact_three_physical_lines_four_AST_statements_only=True,all_other_carrier_bytes_equal_R3=True,source_or_native_probe_executed=False,Windows=False,API=False,Provider=False,production=False,candidate_source_edits=False),indent=2)+'\n')
print(json.dumps(dict(tests=len(cases),all_members_match=True,only_final_guard_bytes_changed=True)))
