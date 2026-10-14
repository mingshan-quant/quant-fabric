import ast,hashlib,json,sys,types
from datetime import datetime,timedelta,timezone
from pathlib import Path
sys.dont_write_bytecode=True
B=Path(__file__).absolute().parent.parent;S=B/'finite-subject-r2';O=Path(__file__).absolute().parent;N=B/'finite-subject-r2-delivery-scope-note-r1'
note_raw=(N/'CLARIFICATION.json').read_bytes();assert len(note_raw)==4843 and hashlib.sha256(note_raw).hexdigest()=='3379a93f928f5edc6cad0958a01182229a9872c62f9a2db6a1ad6b301a683e9c';note=json.loads(note_raw);rows=[]
for row in note['source_evidence']:
 raw=(S/row['path']).read_bytes();assert len(raw)==row['bytes'] and hashlib.sha256(raw).hexdigest()==row['sha256'];rows.append(row)
rule_raw=(S/'metadata/GENERATION_RULE.json').read_bytes();assert hashlib.sha256(rule_raw).hexdigest()==note['frozen_rule_sha256'];rule=json.loads(rule_raw)
refs=json.loads((S/'metadata/FROZEN_SUBJECT_REFS.json').read_bytes());manifest=json.loads((S/'root'/refs['manifest']['path']).read_bytes());scope=manifest['deterministic_issuer_delegation'];plan=json.loads((S/'root'/scope['epoch_plan']['path']).read_bytes());E=datetime.fromisoformat(plan['epochs'][0]['not_before']);cases=[]
def need(ok,code):
 if not ok:raise ValueError(code)
def passed(name,ok):assert ok,name;cases.append({'name':name,'status':'PASS'})
tree=ast.parse((S/'runtime/check_forward_window.py').read_bytes());functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('need','rule_check','delivery')];env={'datetime':datetime};exec(compile(ast.Module(body=functions,type_ignores=[]),'<source-only-delivery-functions>','exec'),env)
for name,ts,expected in [('author_qualification',note['actual_source_guard_runs'][0]['UTC'],True),('independent_qualification',note['actual_source_guard_runs'][1]['UTC'],True),('author_reported_conservative_emission',note['remote_publication_and_all123_files_readback_proven_no_later_than_UTC'],True),('Main_reported_pureprepare_later',note['Main_actual_reported_pureprepare_UTC'],False)]:
 try:env['delivery'](rule,scope,plan,datetime.fromisoformat(ts))
 except ValueError:passed('source_delivery_'+name,not expected)
 else:passed('source_delivery_'+name,expected)
pub=datetime.fromisoformat(note['remote_publication_and_all123_files_readback_proven_no_later_than_UTC']);commit=datetime.fromisoformat(note['git_commit_committer_UTC'])
passed('author_emission_arithmetic_upper_bound',(E-pub).total_seconds()==note['conservative_emission_remaining_seconds']==11270.889289 and (E-commit).total_seconds()==note['first_fixed_git_emission_remaining_seconds']==11353.889289)
intake=(S/'runtime/original-intake/hermes_deterministic_intake.py').read_bytes();grant=(S/'runtime/original-intake/research_deterministic_grant.py').read_bytes();prepare=(S/'runtime/original-intake/prepare_deterministic_intake_request.py').read_bytes()
for name,raw in [('intake',intake),('grant',grant),('prepare',prepare),('ready_config', (S/'runtime/rebind_ready_config.py').read_bytes())]:
 passed('runtime_'+name+'_does_not_load_generation_rule',all(t not in raw for t in [b'GENERATION_RULE',b'check_forward_window',b'minimum_delivery_lead_seconds']))
# Actual clock guards only; neither full prepare/enroll nor P2 nor native called.
final=next(n for n in ast.parse(intake).body if isinstance(n,ast.FunctionDef) and n.name=='final_window')
validate=next(n for n in ast.parse(grant).body if isinstance(n,ast.FunctionDef) and n.name=='validate_intake_delegation');vguard=validate.body[-2];assert isinstance(vguard,ast.Expr) and vguard.value.args[1].value=='issuer_delegation_expired'
prep=next(n for n in ast.parse(prepare).body if isinstance(n,ast.FunctionDef) and n.name=='prepare');pguard=next(n for n in prep.body if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and len(n.value.args)>1 and isinstance(n.value.args[1],ast.Constant) and n.value.args[1].value=='WINDOW_CHANGED')
for name,at,ok in [('Main_pureprepare',datetime.fromisoformat(note['Main_actual_reported_pureprepare_UTC']),True),('scope_expiration',datetime.fromisoformat(scope['expires_at']),False)]:
 class Clock:
  @staticmethod
  def now(tz):return at
 g=types.SimpleNamespace(require=need,timestamp=datetime.fromisoformat);e={'datetime':Clock,'timezone':timezone,'g':g,'need':need,'require':need,'timestamp':datetime.fromisoformat,'grant':g,'scope':scope,'now':at,'_NATIVE_EXECUTION':None}
 exec(compile(ast.Module(body=[final],type_ignores=[]),'<actual-intake-final-window>','exec'),e)
 activation={'not_before':(at-timedelta(seconds=10)).isoformat(),'expires_at':(at+timedelta(seconds=60)).isoformat()}
 for gate,call in [('original_validate_clock',lambda:exec(compile(ast.Module(body=[vguard],type_ignores=[]),'<exact-validate-clock>','exec'),e)),('original_prepare_clock',lambda:exec(compile(ast.Module(body=[pguard],type_ignores=[]),'<exact-prepare-clock>','exec'),e)),('original_final_window',lambda:e['final_window'](activation,scope))]:
  try:call()
  except ValueError:passed(gate+'_'+name,not ok)
  else:passed(gate+'_'+name,ok)
# AST call sites inside fixed package runtime: delivery() only resides in qualification run().
calls=[]
for p in (S/'runtime').glob('*.py'):
 t=ast.parse(p.read_bytes())
 for n in ast.walk(t):
  if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='delivery':calls.append({'path':str(p.relative_to(S)),'line':n.lineno})
passed('delivery_calls_only_source_qualification',len(calls)==2 and all(r['path']=='runtime/check_forward_window.py' for r in calls))
res={'schema':'generation_delivery_action_scope_independent_v1','status':'SOURCE_SEMANTICS_CONFIRMED_NOT_NATIVE','tests':len(cases),'cases':cases,'source_evidence':rows,'delivery_calls':calls,'frozen_rule_sha256':hashlib.sha256(rule_raw).hexdigest(),'note_sha256':hashlib.sha256(note_raw).hexdigest(),'remote_timestamps':'Arithmetic over pinned author report; exact remote ref update not independently fetched in this narrow source review. Committer is commit metadata only.','original_rule_unchanged':True,'full_P2_rerun':False,'full_prepare_or_enroll_called':False,'native':False,'production':False}
(O/'RESULTS.json').write_text(json.dumps(res,indent=2)+'\n');print(json.dumps({'status':res['status'],'tests':len(cases)}))
