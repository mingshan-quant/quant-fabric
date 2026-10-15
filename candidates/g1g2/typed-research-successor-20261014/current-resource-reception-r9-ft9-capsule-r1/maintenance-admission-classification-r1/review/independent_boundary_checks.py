import json,runpy
from pathlib import Path
from datetime import datetime,timezone
ns=runpy.run_path('tests/run.py',run_name='__main__')
m=ns['m'];cases=[]
def check(name,value):
 assert value,name
 cases.append({'name':name,'status':'PASS'})
r=ns['raw']();r['maintenance_binding']={'schema':'producer-data-not-context'}
out=ns['normalized'](r)
check('payload_binding_field_cannot_enable_privileged_argument',out['params']['research_only'] is True and 'maintenance_admission' not in out)
r=ns['raw']();b=ns['binding'](r)
out=ns['normalized'](r,b)
check('bound_classification_does_not_claim_research_authority',out['maintenance_admission']['research_authority_created'] is False)
check('original_handler_schema_mutation_scope_retained',out['params']['handler_schema']=='worker_self_update_stage_v1' and out['params']['mutation_scope']=='worker_release_staging_and_system_workerhost_handoff')
check('all_safe_flags_true',all(out['params'][k] is True for k in m.SAFE_FLAGS))
for field in ('strategy','file_path','target_path','maintenance_binding'):
 r=ns['raw']();r['params'][field]='SYNTHETIC_FORBIDDEN';b=ns['binding'](r)
 try:ns['normalized'](r,b)
 except ValueError as error:check('closed_parameter_'+field,str(error)=='maintenance_admission:PARAMETER_SCOPE')
 else:raise AssertionError(field)
# check_context intentionally validates only metadata/shape/time, not truth of authority.
r=ns['raw']();b=ns['binding'](r)
m.validate_raw(r,'synthetic-authorized-ingestor',b)
check('opaque_synthetic_reference_is_not_an_authenticator',b.authority_ref=='synthetic:not-an-authority')
Path('INDEPENDENT_OWN_FIXTURE_RESULTS.json').write_text(json.dumps({'schema':'independent_maintenance_boundary_fixtures','cases':cases,'checks':len(cases),'actual_authority_or_publication_created':False,'native_or_network_actions':0},indent=2)+'\n')
