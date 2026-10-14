import ast,hashlib,json,sys,tempfile
from pathlib import Path
from datetime import datetime,timezone,timedelta
sys.dont_write_bytecode=True
O=Path(__file__).absolute().parent;B=O.parent;C=B/'typed-ft8-ack-forward-r6'
p=C/'verification/cp_writer_binding.py';tree=ast.parse(p.read_bytes());at=next(i for i,n in enumerate(tree.body) if isinstance(n,ast.With))
env={'__file__':str(p),'__name__':'independent_started_CP_definitions'}
exec(compile(ast.fix_missing_locations(ast.Module(body=tree.body[:at],type_ignores=[])),str(p),'exec'),env)
cpmod=env['cp'];meta=env['meta'];consumer=env['consumer'];resource=env['resource'];day=env['day']
cpmod.uuid=__import__('uuid');resource.require=consumer.require;day.c=consumer;day.timedelta=timedelta
from qf_typed_migration_r2 import resources
with tempfile.TemporaryDirectory(prefix='ACK-STARTED-inventory-CE-') as directory:
 scope={'project_id':'SYNTHETIC_CP_ONLY','persistent_roots':[rf'D:\quant-fabric\root{i}' for i in range(11)]}
 cp=meta.MetadataCheckpoint(Path(directory),scope,lambda:None)
 state,head=cp.load();state['reservations']['TASK']={'status':'STARTED','request':{'persistent_growth_bound_bytes':107118592,'peak_bound_bytes':107118592},'claim_id':'CLAIM','generation':'GEN'}
 cp.commit(state,head,{'source':'EXPLICIT_SCRATCH_INITIAL_HEAD'},'SYNTHETIC_STARTED')
 recovery=cp.recovery();assert recovery['reservations']['TASK']['recovery_class']=='UNKNOWN_OCCUPIED_NO_RETRY_OR_REFUND'
 inventory=resource.checkpoint_inventory(recovery)
 assert inventory['unknown_task_ids']==['TASK'] and inventory['checkpoint_growth_reservation_bytes'] is None and inventory['checkpoint_peak_reservation_bytes'] is None
 now=datetime.now(timezone.utc);at=now.isoformat();business_day=day.day(now)
 usage={'schema':'typed_actual_day_usage_upper_r2','scope_sha256':cp.scope_hash,'daily_net_growth_upper_bytes':123,'old_charge_released':False,'observed_at':at,'business_day':business_day}
 observation={'pending_charge_unknown':False,'owned_day_reserved_bytes':107118592,'business_day':business_day}
 import types
 io=types.SimpleNamespace(scope_hash=cp.scope_hash)
 try:resources.project(types.SimpleNamespace(),io,{},usage,observation,{'original_checkpoint_inventory':inventory},{},{},at=at)
 except ValueError as error:
  assert str(error)=='typed_engine_r1:resource_old_CP_charge_UNKNOWN';predicate=str(error)
 else:raise AssertionError('STARTED inventory accepted')
 result={'schema':'independent_R6_STARTED_ACK_inventory_composition_CE','actual_utc':datetime.now(timezone.utc).isoformat(),'status':'SOURCE_COMPOSITION_COUNTEREXAMPLE','original_CP_recovery_CodeType':True,'original_inventory_CodeType':True,'typed_project_CodeType':True,'numeric_request_valid':True,'pending_intent':False,'recovery_class':recovery['reservations']['TASK']['recovery_class'],'checkpoint_growth_reservation_bytes':None,'checkpoint_peak_reservation_bytes':None,'unknown_task_ids':['TASK'],'actual_project_predicate':predicate,'synthetic_usage_and_day_inputs_for_prefix_guards':True,'all_native_resources_or_grant_observed':False,'scratch_only':True,'source_changed':False,'production':False}
(O/'STARTED_INVENTORY_CE.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'status':result['status'],'predicate':predicate}))
