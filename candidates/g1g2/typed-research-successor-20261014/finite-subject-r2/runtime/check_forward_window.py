"""Finite timing/diff qualification; source-only, no native invocation."""
import copy, hashlib, json
from datetime import datetime,timedelta,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
def need(ok,code):
 if not ok:raise ValueError(code)
def rule_check(rule):
 need(type(rule['scope_seconds']) is int and rule['scope_seconds']==25200,'scope_rule')
 need(type(rule['epoch_start_offset_seconds']) is int and rule['epoch_start_offset_seconds']==14400,'lead_rule')
 need(rule['epoch_seconds']==10800 and rule['scope_seconds']-rule['epoch_start_offset_seconds']==rule['epoch_seconds'],'epoch_rule')
 need(rule['max_epochs']==1 and rule['max_total_executions']==3 and rule['new_budget'] is False and rule['unknown_charges_retained'] is True,'caps_or_old_charge')
def delivery(rule,scope,plan,now):
 rule_check(rule);start=datetime.fromisoformat(scope['not_before']);E=datetime.fromisoformat(plan['epochs'][0]['not_before']);end=datetime.fromisoformat(scope['expires_at'])
 need(datetime.fromisoformat(rule['registered_at'])<start,'preregister_before_sample')
 need((E-start).total_seconds()==rule['epoch_start_offset_seconds'] and (end-E).total_seconds()==rule['epoch_seconds'],'exact_instance_window')
 need(start<=now and (E-now).total_seconds()>=rule['minimum_delivery_lead_seconds'],'delivery_lead')
def run():
 rule=json.loads((HERE/'metadata/GENERATION_RULE.json').read_bytes());refs=json.loads((HERE/'metadata/FROZEN_SUBJECT_REFS.json').read_bytes());raw=(HERE/'root'/refs['manifest']['path']).read_bytes();need(hashlib.sha256(raw).hexdigest()==refs['manifest']['sha256'],'manifest_pin');scope=json.loads(raw)['deterministic_issuer_delegation'];plan=json.loads((HERE/'root'/scope['epoch_plan']['path']).read_bytes());now=datetime.now(timezone.utc);delivery(rule,scope,plan,now);cases=['actual_preregistered_future_instance_delivery_lead']
 for name,mut in [('bool_scope',lambda r:r.update(scope_seconds=True)),('early_epoch',lambda r:r.update(epoch_start_offset_seconds=1800)),('long_epoch',lambda r:r.update(epoch_seconds=10801)),('new_budget',lambda r:r.update(new_budget=True)),('more_trials',lambda r:r.update(max_total_executions=4)),('refund_unknown',lambda r:r.update(unknown_charges_retained=False))]:
  bad=copy.deepcopy(rule);mut(bad)
  try:rule_check(bad)
  except ValueError:cases.append(name+'_refused')
  else:raise AssertionError(name)
 E=datetime.fromisoformat(plan['epochs'][0]['not_before'])
 for name,t in [('late_delivery',E-timedelta(seconds=10799)),('past_issue_start',E+timedelta(seconds=1))]:
  try:delivery(rule,scope,plan,t)
  except ValueError:cases.append(name+'_refused')
  else:raise AssertionError(name)
 old=HERE.parent/'finite-subject-r1';old_manifest=json.loads((old/'metadata/FROZEN_SUBJECT_REFS.json').read_bytes())['manifest'];need(hashlib.sha256((old/'root'/old_manifest['path']).read_bytes()).hexdigest()==old_manifest['sha256']=='9b072bcbdeb46dd5fa743dc869450b24a3293eb32e8e8d088e551dc43ad309e1','old_subject_changed');cases.append('old_frozen_subject_exact_preserved')
 result={'schema':'finite_forward_timing_rule_actual_run_v1','status':'PASS','actual_utc':now.isoformat(),'subject_manifest_sha256':refs['manifest']['sha256'],'tests':len(cases),'cases':cases,'epoch_not_before':E.isoformat(),'scope_expires_at':scope['expires_at'],'delivery_lead_seconds':(E-now).total_seconds(),'native_job':False,'new_grant':False,'production':False}
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':run()
