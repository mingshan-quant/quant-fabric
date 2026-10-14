"""One fixed source-only diagnostic, under the original claimed Worker custody.

No configurable module/function/path/command, adoption, native page or window.
Original parent RUNNING/result lifecycle remains in execute_task.
"""
import ast
import builtins
import contextlib
import dis
import functools
import _functools
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.machinery
import json
import os
from pathlib import Path
import stat
import sys
import threading
import time
from types import ModuleType, FunctionType, MethodType

SELECTOR = 'original_finite_positive_config_v6_source_only_v1'
SCHEMA = 'bounded_operational_source_carrier_v1'
PINS = {
 'qf_d_finite_positive_operational_config_v6': '3f27b9abff0aa718b921a43ca7ecec63f0d24d72690e2791c4526da640813ca1',
 'qf_d_operational_diagnostic_v1': '4d845829be76e2754906daf7bce81241e94384e5d9276f07245c06f339c5956c',
 'qf_d_finite_positive_operational_bootstrap_v6': '016a06fa4ce87bbc40ae8b180aa015d9b58421d6494938961060dc659f71d2ef',
 'qf_d_positive_control_config_actual186_v2': '36961b986c221bab24649af6c433fcdd213c4e046177ce676e8757670c7111d4'}
SOURCE_IMPORT_PINS = {'qf_d_storage': '761c302e3f3daf2754008199178e71a23ee0110bbd232c2e87150285728849f8', 'qf_d_storage.checkpoint': '7b41abdef3b4a6681b06dcc5199a691e4654074fdd6963233f59fa3f86696000', 'qf_d_storage.consumer': '877769f2349dee4520ab1b78a20a2f798466aa13e656fabaebd3357bcabed1a9', 'qf_d_claimed_owner_parent_window_actual186_v2': '09402a9a57ade1803a6cfbaba35ef3678c457a9872ba9b48de0ae59874357ced', 'qf_d_claimed_owner_scoped_history_v2': '565118a0dd54826e99d0d65a2ddfa53c1a835cb12e13db75746a0c3373afab6d', 'qf_d_config_origin': '4266723bf9cdb0c27e3608ec14353e8a6ee31bc266a25448877f5e8ba4ea8480', 'qf_d_controlled_parent_participants_v1': '660a0cb6a0b57c9e8413b348a78a246a6591c47348a1c5b4e0852b57e9705057', 'qf_d_current_owner_domain': '5b35ff33551802d3317f45703db4fbb955b1c686d026e1420932d1c85325f7f6', 'qf_d_day_charge': 'fa6b04a2cd8942a34e0cd860bd324a189165431cb645b98e01ec519000bc42b8', 'qf_d_finite_effect_actor_window_v3': 'f747e81e4a98c8ff0857e7e63246b2c0b54f2c72157b7a434ae3b4c54e22a0e6', 'qf_d_finite_effect_mediated_cut_v2': 'b1216632ea2925a187b44efea5da605216b51b62ec55d2e39c17ab166b42c282', 'qf_d_finite_effect_protocol_v1': 'e8b76453a8ebf46f73a93fb1e0ad5db2b5528ea2bc071502d88a71f2fba15dcc', 'qf_d_finite_effect_protocol_v2': '92f845f599c3ac79d8984f413bd5e34c6748a4fee4fbcf8fd1b27fcb2a7d41c5', 'qf_d_finite_effect_stage_v1': '3b5139abdea8fee3f6a72a50b6ca47b1be533b0e8ee7ceca092114ac3cd4e1ac', 'qf_d_finite_effect_worker_v1': '3af6b57908dfa2c17f0dd6227202ea61ec4fba75c4be9348dc28329e2fd5bfec', 'qf_d_finite_effect_worker_v2': '449ecb2b04890796351e3b238fa07f8be54a2a42cb10606f2db7430d48982773', 'qf_d_finite_positive_bootstrap_actual186_v4': 'ba16ea910de6e054f599014c9a247bbcec24bf1ed1c68e4e77faa10a821050dd', 'qf_d_finite_positive_config_adoption_actual186_v3': '2813b8a7ef1ce225a56f5aa11f2b27ee46a11ec3f2f3394244848dad3d630ca8', 'qf_d_finite_positive_operational_bootstrap_v6': '016a06fa4ce87bbc40ae8b180aa015d9b58421d6494938961060dc659f71d2ef', 'qf_d_finite_positive_operational_config_v5': '67eb9a34100ba77dff69eadcfc79b750a038eda8fb74143229956d166d8515a7', 'qf_d_finite_positive_operational_config_v6': '3f27b9abff0aa718b921a43ca7ecec63f0d24d72690e2791c4526da640813ca1', 'qf_d_finite_positive_operational_cut_bridge_v2': '014bea92f865138404346f50a4a7887219c00102e8e077b76d819451286cd459', 'qf_d_finite_positive_operational_day_evidence_v2': '89d530288535b3444ec9416bbccc6cc04c63b23055b0c6db3904093534798456', 'qf_d_finite_positive_registered_init_actual186_v4': 'e05ad40382304d6c82bc9bb6dfec592bad60c80a24b25b5b92ae6db0a688a10f', 'qf_d_first_adopt': '98bf6bb8bc6dcc97caa2e60f30e869f59601932149327936ee6e661babf76504', 'qf_d_forward_maintenance': 'bfa3278505666f2983b002aedf25dfc817bff16d9508237b8f156fd30bc764b6', 'qf_d_ft2026_8_first_control_writer': '3de286fc1a5ac5b461e04659975f0fdceedce7193603bab012344bbcafdfbc92', 'qf_d_ft2026_8_first_stock_evaluated_history': '56dc1a9e3102bbcdca3343f5e895bca2319c66aeca46097c9cae19d0c50810aa', 'qf_d_ft2026_8_parent_control_window_actual186_v2': '6ef4478f07ea88e99220e2832074f2cc50f3cc04ab62cb18b4761cc156bd1dcd', 'qf_d_ft2026_8_result_effects': 'd69a09ba414737bf72d1d2772114fec60bc78e9204f9d9f9c8be7b1a93a75fbf', 'qf_d_ft2026_8_unadopted_preflight_v2': '52af40649f9aa262e7bf25807aad9b86e5fbec9f077ef3675de610b78f14a2ec', 'qf_d_maintenance_source_reader_v1': '45001e7c7dc77989181320823b216eec920ac38a86b327c6de2f8a4d1a95bca2', 'qf_d_native_pages': 'f3d80b1f028eeaf7f38ba91452012c549da4f91919a7a6a37d0ad2ff5c3ae09c', 'qf_d_operational_diagnostic_v1': '4d845829be76e2754906daf7bce81241e94384e5d9276f07245c06f339c5956c', 'qf_d_owned_file_producer': '2f93558f662028f2eabe23bbe9b025bad98b71bea639a6b266f778a6dc26ffa1', 'qf_d_paged_sampling': '2c5d4fc1e311d41006a1cd70420c361d54d9e6a5937e1540be01bba9e4d01a30', 'qf_d_positive_control_config_actual186_v2': '36961b986c221bab24649af6c433fcdd213c4e046177ce676e8757670c7111d4', 'qf_d_positive_control_stage_actual186_v4': '6859d500222c275ffb25c923f98e652e86ab6ae5db18855af180f47b7ddfaa40', 'qf_d_positive_control_writer_actual186_v4': '3bc90ba3c474341dadad60532574012d9dcd38684fd781f846e68e121ae9316c', 'qf_d_process_observation': '945d6798ca07fe670917bd37332420e8f3418a0697ba66ce0512d6354d88d1c0', 'qf_d_project_allocation': 'cee8209ba98c1d096e8d70cf45a5233ee11f19ea11aecac2f2d11e33bc207ac1', 'qf_d_project_native_pages_absence_streams_v2': 'd50339d9d2972c1e8bdad0219ff6e6763a883dbcd1da6c090b87348db42fe654', 'qf_d_project_native_pages_diagnostic_v7': '4657549fdd4c611a7418469a8580ef5859911ce52e7c0d5f919ce7974e6696aa', 'qf_d_project_observer': 'b7b5f325de417dea9f0ebd4bff715f92ea365783a9e626612866f45c007da19d', 'qf_d_project_owned_writer': '9c4fc453493cba21b3f91b6950a9e2c617ee21cb5eb79e21fcdb9a07fe1aa4e9', 'qf_d_project_readonly_absence_streams_v2': '0b1d7f4a2c93127ef09036dbcd248e8dc90b1a1bdd9e4c39be6c9fe54f5047ca', 'qf_d_project_readonly_diagnostic_v7': '64033df225acfd4ec583584c8a07d4335d138b36a72685bbf1c8069db879702b', 'qf_d_readonly_alias_inventory_v1': 'a1b80e997250f9f939d2c09f2edb36f355be039891b53fd1d77d5e2e52e7f03b', 'qf_d_readonly_bootstrap': 'aa018c2793799263bc8eb2b2fcbc747ecb23e9fd9602a917f00d6293cce18658', 'qf_d_resource_producer': 'a6c5cfb3555c18e803af663303d8f352a49d4f6f1b1a89c3b6a003bdedf1101c', 'qf_d_scope_extension': 'd51237229e89180dd7b25132e799393fb84f46bfa6d55bd2e94df80ae949ed69', 'qf_d_scope_forward': '06728cf9b702c5786786c14af109776c73e155075d1d8636a2be7c2e647ca327', 'qf_d_terminal_metadata': '224bb8b266cd4b703db3180c33f532b1a8a4720e2eb4f8c9def7c59c1a7bf616', 'qf_process_scope': '25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326', 'qf_research_d_forward': '44c91ae4a31818b10d7c399ae5361a74be77e7d8011210620d5ffa4a39d8c373', 'qf_research_d_io': '2bc3798c0b12d4fb7dbddb646efcd8acf6d7302333c98ec2ccb753f14e06c49e', 'qf_research_d_live': 'e82472aae0dcab528a52b1f6934091f45c5ed9f22a6aacd25cc4a91259a264ca', 'qf_research_d_owner': '0ca4b873be03ec624c1ed4c4e22e48da0746c81928f2c116a9f0733086e404d9', 'qf_system_executable_custody': '9118bdb7a24e7554455433cf16d506bd4dab4dc76fe00787bc9596c2f07f5d01', 'qf_worker_lifecycle': '2175dad24c8d4f2995e9ce844618459f9d09e3baa861d186a56356b3fe34bdbe', 'qf_d_storage.sampler': '4da46949a21967e830396814dff0ecc6c3e68640554f15595b268576886a4865', 'qf_d_storage.shanghai_zone': 'fc4c3ef3947661676a88342ff3a0c87a60f6fd9b3a14b414c58b96f444584866', 'qf_d_storage.storage_v2': 'c36e0c33a1f9c4f5aae2517a8210ad04089773e83ff5151fff18da355ae5d789'}
SOURCE_IMPORT_TARGETS = {'qf_d_storage': 'qf_d_storage/__init__.py', 'qf_d_storage.checkpoint': 'qf_d_storage/checkpoint.py', 'qf_d_storage.consumer': 'qf_d_storage/consumer.py', 'qf_d_claimed_owner_parent_window_actual186_v2': 'qf_d_claimed_owner_parent_window_actual186_v2.py', 'qf_d_claimed_owner_scoped_history_v2': 'qf_d_claimed_owner_scoped_history_v2.py', 'qf_d_config_origin': 'qf_d_config_origin.py', 'qf_d_controlled_parent_participants_v1': 'qf_d_controlled_parent_participants_v1.py', 'qf_d_current_owner_domain': 'qf_d_current_owner_domain.py', 'qf_d_day_charge': 'qf_d_day_charge.py', 'qf_d_finite_effect_actor_window_v3': 'qf_d_finite_effect_actor_window_v3.py', 'qf_d_finite_effect_mediated_cut_v2': 'qf_d_finite_effect_mediated_cut_v2.py', 'qf_d_finite_effect_protocol_v1': 'qf_d_finite_effect_protocol_v1.py', 'qf_d_finite_effect_protocol_v2': 'qf_d_finite_effect_protocol_v2.py', 'qf_d_finite_effect_stage_v1': 'qf_d_finite_effect_stage_v1.py', 'qf_d_finite_effect_worker_v1': 'qf_d_finite_effect_worker_v1.py', 'qf_d_finite_effect_worker_v2': 'qf_d_finite_effect_worker_v2.py', 'qf_d_finite_positive_bootstrap_actual186_v4': 'qf_d_finite_positive_bootstrap_actual186_v4.py', 'qf_d_finite_positive_config_adoption_actual186_v3': 'qf_d_finite_positive_config_adoption_actual186_v3.py', 'qf_d_finite_positive_operational_bootstrap_v6': 'qf_d_finite_positive_operational_bootstrap_v6.py', 'qf_d_finite_positive_operational_config_v5': 'qf_d_finite_positive_operational_config_v5.py', 'qf_d_finite_positive_operational_config_v6': 'qf_d_finite_positive_operational_config_v6.py', 'qf_d_finite_positive_operational_cut_bridge_v2': 'qf_d_finite_positive_operational_cut_bridge_v2.py', 'qf_d_finite_positive_operational_day_evidence_v2': 'qf_d_finite_positive_operational_day_evidence_v2.py', 'qf_d_finite_positive_registered_init_actual186_v4': 'qf_d_finite_positive_registered_init_actual186_v4.py', 'qf_d_first_adopt': 'qf_d_first_adopt.py', 'qf_d_forward_maintenance': 'qf_d_forward_maintenance.py', 'qf_d_ft2026_8_first_control_writer': 'qf_d_ft2026_8_first_control_writer.py', 'qf_d_ft2026_8_first_stock_evaluated_history': 'qf_d_ft2026_8_first_stock_evaluated_history.py', 'qf_d_ft2026_8_parent_control_window_actual186_v2': 'qf_d_ft2026_8_parent_control_window_actual186_v2.py', 'qf_d_ft2026_8_result_effects': 'qf_d_ft2026_8_result_effects.py', 'qf_d_ft2026_8_unadopted_preflight_v2': 'qf_d_ft2026_8_unadopted_preflight_v2.py', 'qf_d_maintenance_source_reader_v1': 'qf_d_maintenance_source_reader_v1.py', 'qf_d_native_pages': 'qf_d_native_pages.py', 'qf_d_operational_diagnostic_v1': 'qf_d_operational_diagnostic_v1.py', 'qf_d_owned_file_producer': 'qf_d_owned_file_producer.py', 'qf_d_paged_sampling': 'qf_d_paged_sampling.py', 'qf_d_positive_control_config_actual186_v2': 'qf_d_positive_control_config_actual186_v2.py', 'qf_d_positive_control_stage_actual186_v4': 'qf_d_positive_control_stage_actual186_v4.py', 'qf_d_positive_control_writer_actual186_v4': 'qf_d_positive_control_writer_actual186_v4.py', 'qf_d_process_observation': 'qf_d_process_observation.py', 'qf_d_project_allocation': 'qf_d_project_allocation.py', 'qf_d_project_native_pages_absence_streams_v2': 'qf_d_project_native_pages_absence_streams_v2.py', 'qf_d_project_native_pages_diagnostic_v7': 'qf_d_project_native_pages_diagnostic_v7.py', 'qf_d_project_observer': 'qf_d_project_observer.py', 'qf_d_project_owned_writer': 'qf_d_project_owned_writer.py', 'qf_d_project_readonly_absence_streams_v2': 'qf_d_project_readonly_absence_streams_v2.py', 'qf_d_project_readonly_diagnostic_v7': 'qf_d_project_readonly_diagnostic_v7.py', 'qf_d_readonly_alias_inventory_v1': 'qf_d_readonly_alias_inventory_v1.py', 'qf_d_readonly_bootstrap': 'qf_d_readonly_bootstrap.py', 'qf_d_resource_producer': 'qf_d_resource_producer.py', 'qf_d_scope_extension': 'qf_d_scope_extension.py', 'qf_d_scope_forward': 'qf_d_scope_forward.py', 'qf_d_terminal_metadata': 'qf_d_terminal_metadata.py', 'qf_process_scope': 'qf_process_scope.py', 'qf_research_d_forward': 'qf_research_d_forward.py', 'qf_research_d_io': 'qf_research_d_io.py', 'qf_research_d_live': 'qf_research_d_live.py', 'qf_research_d_owner': 'qf_research_d_owner.py', 'qf_system_executable_custody': 'qf_system_executable_custody.py', 'qf_worker_lifecycle': 'qf_worker_lifecycle.py', 'qf_d_storage.sampler': 'qf_d_storage/sampler.py', 'qf_d_storage.shanghai_zone': 'qf_d_storage/shanghai_zone.py', 'qf_d_storage.storage_v2': 'qf_d_storage/storage_v2.py'}
SOURCE_IMPORT_PACKAGES = ('qf_d_storage',)
PARAMS = {'D_operational_source_diagnostic','D_source_diagnostic_schema','worker_source_sha256',
 'read_only','no_model_call','deploy_forbidden','live_forbidden'}
MAX_FILE = 2 * 1024 * 1024
MAX_READ = 16 * 1024 * 1024
MAX_REPLY = 16384
MAX_SECONDS = 10
CODES = frozenset(('SELECTOR', 'CLAIM', 'LEASE', 'WORKER_SOURCE', 'CUSTODY',
 'ACTIVE_STATE', 'LOADED_SOURCE', 'SOURCE_FILE', 'SOURCE_BOUND', 'EFFECT_FORBIDDEN',
 'REPLAY', 'CALL_LIMIT', 'RESPONSE', 'DEADLINE', 'CLOCK', 'UNMAPPED',
 'CLAIM_TASK_SHAPE','CLAIM_RESPONSE','CLAIM_PRODUCER','CLAIM_RECEIPT',
 'CLAIM_RECEIPT_BODY','CLAIM_STATUS_CONFLICT','CLAIM_FENCE_CONFLICT',
 'CLAIM_OWNER_CONFLICT','CLAIM_TARGET','CLAIM_RISK','CLAIM_GENERATION',
 'CLAIM_TASK_ID','CLAIM_ID','CLAIM_TOKEN','CLAIM_CONTEXT','CLAIM_EXPIRY',
 'IMPORT_GRAPH','IMPORT_IDENTITY','IMPORT_CONCURRENT'))
STAGES = frozenset(('SELECTOR','CUSTODY','SOURCE_IDENTITY','SOURCE_DIAGNOSE','TERMINAL'))
_audit = threading.local()
_hook_installed = False
_hook_lock = threading.Lock()
_SEAL = object()

AUDIT_EVENTS = frozenset(('OPEN_WRITE','MKDIR','NATIVE_LOAD','NATIVE_CALL','NETWORK',
 'PROCESS','DATABASE','NAMESPACE_MUTATION','OTHER_FORBIDDEN'))
PATH_CLASSES = frozenset(('PACKAGE_CACHE','PACKAGE_SOURCE','PACKAGE_OTHER',
 'STDLIB_CACHE','STDLIB_SOURCE','STDLIB_OTHER','OTHER','NOT_A_PATH'))

class Refused(ValueError):
 def __init__(self, code, context=None):
  self.code=code if code in CODES else 'UNMAPPED'
  self.context=context
  super().__init__(self.code)

def need(value, code):
 if not value: raise Refused(code)

def encoded(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def shape(s):return(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_nlink)
def read(path):
 path=Path(path)
 need(path.is_absolute() and path.resolve(strict=True)==path,'SOURCE_FILE')
 before=path.lstat()
 need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=MAX_FILE
  and not(getattr(before,'st_file_attributes',0)&1024),'SOURCE_FILE')
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_CLOEXEC',0)|getattr(os,'O_NOFOLLOW',0))
 with os.fdopen(fd,'rb') as f:
  need(shape(os.fstat(f.fileno()))==shape(before),'SOURCE_FILE')
  raw=f.read(MAX_FILE+1)
  need(len(raw)==before.st_size and shape(os.fstat(f.fileno()))==shape(before),'SOURCE_FILE')
 need(shape(path.lstat())==shape(before),'SOURCE_FILE')
 return raw

def code_member(code, name):
 values=[v for v in code.co_consts if type(v) is type(code) and v.co_name==name]
 need(len(values)==1,'LOADED_SOURCE');return values[0]

def stdlib_builtin_bindings(code,module):
 need(vars(module).get('__builtins__') is vars(builtins),'LOADED_SOURCE')
 for instruction in dis.get_instructions(code):
  if instruction.opname=='LOAD_GLOBAL' and hasattr(builtins,instruction.argval):
   need(instruction.argval not in vars(module),'LOADED_SOURCE')
 for nested in code.co_consts:
  if type(nested) is type(code):stdlib_builtin_bindings(nested,module)

def contextmanager_dependencies():
 """Qualify the dispatch actually reached by the stdlib helper.

 A class pointer alone does not prove its mutable methods. These are the exact
 source-declared manager bodies/base pointers, not a version-name allowlist.
 """
 raw=read(Path(contextlib.__file__));tree=ast.parse(raw)
 compiled=compile(raw,str(Path(contextlib.__file__)),'exec',dont_inherit=True)
 factory=vars(contextlib).get('contextmanager')
 need(type(factory) is FunctionType and factory.__code__==code_member(compiled,'contextmanager')
  and factory.__globals__ is vars(contextlib) and factory.__builtins__ is vars(builtins)
  and factory.__defaults__ is None and factory.__kwdefaults__ is None
  and factory.__closure__ is None and vars(factory)=={},'LOADED_SOURCE')
 names=('AbstractContextManager','ContextDecorator','_GeneratorContextManagerBase','_GeneratorContextManager')
 for name in names:
  nodes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name]
  need(len(nodes)==1,'LOADED_SOURCE');node=nodes[0];cls=getattr(contextlib,name,None)
  need(type(cls) in (type,type(contextlib.AbstractContextManager))
   and type(cls).__call__ is type.__call__ and cls.__new__ is object.__new__,'LOADED_SOURCE')
  expected=[]
  for base in node.bases:
   if isinstance(base,ast.Name):expected.append(object if base.id=='object' else getattr(contextlib,base.id,None))
   elif isinstance(base,ast.Attribute) and isinstance(base.value,ast.Name):
    expected.append(getattr(getattr(contextlib,base.value.id,None),base.attr,None))
   else:raise Refused('LOADED_SOURCE')
  need(cls.__bases__==tuple(expected or [object]),'LOADED_SOURCE')
  cc=code_member(compiled,name)
  members={m.name for m in node.body if isinstance(m,ast.FunctionDef)}|{'__module__','__doc__'}
  for assignment in node.body:
   if isinstance(assignment,ast.Assign):
    members.update(t.id for t in assignment.targets if isinstance(t,ast.Name))
  if cls.__bases__==(object,) or name=='AbstractContextManager':members|={'__dict__','__weakref__'}
  if name in ('AbstractContextManager','_GeneratorContextManager'):
   members|={'__abstractmethods__','_abc_impl'}
   need(cls.__abstractmethods__==(frozenset({'__exit__'}) if name=='AbstractContextManager' else frozenset()),'LOADED_SOURCE')
  for metadata in ('__firstlineno__','__static_attributes__'):
   if metadata in vars(cls):members.add(metadata)
  need(set(vars(cls))==members,'LOADED_SOURCE')
  for method in node.body:
   if not isinstance(method,ast.FunctionDef):continue
   fn=vars(cls).get(method.name)
   if type(fn) in (classmethod,staticmethod):fn=fn.__func__
   need(type(fn) is FunctionType and not hasattr(fn,'__wrapped__')
    and fn.__code__==code_member(cc,method.name) and fn.__globals__ is vars(contextlib) and fn.__builtins__ is vars(builtins)
    and fn.__defaults__ is None and fn.__kwdefaults__ is None
    and (fn.__closure__ is None or fn.__code__.co_freevars==('__class__',)
     and len(fn.__closure__)==1 and fn.__closure__[0].cell_contents is cls),'LOADED_SOURCE')
   stdlib_builtin_bindings(fn.__code__,contextlib)
 need(contextlib._GeneratorContextManager.__init__ is contextlib._GeneratorContextManagerBase.__init__,'LOADED_SOURCE')
 fraw=read(Path(functools.__file__));ftree=ast.parse(fraw)
 fcode=compile(fraw,str(Path(functools.__file__)),'exec',dont_inherit=True)
 defaults=[]
 for name in ('WRAPPER_ASSIGNMENTS','WRAPPER_UPDATES'):
  nodes=[n for n in ftree.body if isinstance(n,ast.Assign)
   and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
  need(len(nodes)==1,'LOADED_SOURCE');value=ast.literal_eval(nodes[0].value)
  need(getattr(functools,name,None)==value,'LOADED_SOURCE');defaults.append(value)
 for name in ('wraps','update_wrapper'):
  fn=getattr(functools,name,None)
  need(type(fn) is FunctionType and not hasattr(fn,'__wrapped__')
   and fn.__code__==code_member(fcode,name) and fn.__globals__ is vars(functools) and fn.__builtins__ is vars(builtins)
   and fn.__defaults__==tuple(defaults) and fn.__kwdefaults__ is None,'LOADED_SOURCE')
  stdlib_builtin_bindings(fn.__code__,functools)
 need(contextlib.wraps is functools.wraps and functools.partial is _functools.partial,'LOADED_SOURCE')
 stdlib_builtin_bindings(code_member(compiled,'contextmanager'),contextlib)
 return compiled

def function(fn, code, module, decorators=()):
 if type(fn) in (classmethod,staticmethod):fn=fn.__func__
 allowed_context = list(decorators) in (['contextmanager'],['contextlib.contextmanager'])
 if allowed_context:
  # Verify the function that would actually be invoked, not just a claimed
  # __wrapped__ body. This exact stdlib wrapper closes over one original func.
  stdcode=contextmanager_dependencies()
  if list(decorators)==['contextmanager']:
   need(vars(module).get('contextmanager') is vars(contextlib)['contextmanager'],'LOADED_SOURCE')
  else:
   need(vars(module).get('contextlib') is sys.modules.get('contextlib')
    and vars(vars(module)['contextlib']).get('contextmanager') is vars(contextlib)['contextmanager'],'LOADED_SOURCE')
  wrapper=code_member(code_member(stdcode,'contextmanager'),'helper')
  need(type(fn) is FunctionType and fn.__code__==wrapper
   and fn.__globals__ is vars(contextlib) and fn.__builtins__ is vars(builtins) and type(fn.__closure__) is tuple
   and len(fn.__closure__)==1 and fn.__defaults__ is None and fn.__kwdefaults__ is None,'LOADED_SOURCE')
  original=fn.__closure__[0].cell_contents
  need(getattr(fn,'__wrapped__',None) is original and not hasattr(original,'__wrapped__'),'LOADED_SOURCE')
  fn=original
 else:
  need(not hasattr(fn,'__wrapped__'),'LOADED_SOURCE')
 need(type(fn) is FunctionType and fn.__code__==code and fn.__globals__ is vars(module) and fn.__builtins__ is vars(builtins),'LOADED_SOURCE')

def qualify(module, expected_sha):
 need(sys.modules.get(module.__name__) is module,'LOADED_SOURCE')
 raw=read(Path(module.__file__))
 need(hashlib.sha256(raw).hexdigest()==expected_sha,'SOURCE_FILE')
 code=compile(raw,str(Path(module.__file__)),'exec',dont_inherit=True)
 if module is sys.modules.get(__name__):
  tree=ast.parse(raw)
  for name in ('PINS','SOURCE_IMPORT_PINS','SOURCE_IMPORT_TARGETS','SOURCE_IMPORT_PACKAGES','CODES','STAGES','AUDIT_EVENTS','PATH_CLASSES'):
   nodes=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
   need(len(nodes)==1,'IMPORT_IDENTITY')
   value=nodes[0].value
   expected=(frozenset(ast.literal_eval(value.args[0])) if isinstance(value,ast.Call)
    and isinstance(value.func,ast.Name) and value.func.id=='frozenset' and len(value.args)==1
    else ast.literal_eval(value))
   need(type(vars(module).get(name)) is type(expected) and vars(module)[name]==expected,'IMPORT_IDENTITY')
  fixed_import_classes(raw,code)
 for node in ast.parse(raw).body:
  if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
   function(vars(module).get(node.name),code_member(code,node.name),module,
    [ast.unparse(d) for d in node.decorator_list])
  elif isinstance(node,ast.ClassDef):
   cls=vars(module).get(node.name);need(type(cls) is type,'LOADED_SOURCE')
   cc=code_member(code,node.name)
   for method in node.body:
    if isinstance(method,(ast.FunctionDef,ast.AsyncFunctionDef)):
     function(vars(cls).get(method.name),code_member(cc,method.name),module,
      [ast.unparse(d) for d in method.decorator_list])
 return raw

def audit_path_class(value,state):
 # A finite category only: never raw filename, argv, DLL name or error text.
 if type(value) not in (str,bytes):return 'NOT_A_PATH'
 state['checking']=True
 try:
  p=Path(os.fsdecode(value)).absolute()
  for root,label in zip(state['roots'],('PACKAGE','STDLIB')):
   if p.is_relative_to(root):
    if '__pycache__' in p.relative_to(root).parts or p.suffix in ('.pyc','.pyo'):return label+'_CACHE'
    return label+'_SOURCE' if p.suffix=='.py' else label+'_OTHER'
  return 'OTHER'
 except (ValueError,TypeError,OSError):return 'OTHER'
 finally:state['checking']=False

def forbidden(event,args,state):
 if event=='open':kind='OPEN_WRITE'
 elif event=='os.mkdir':kind='MKDIR'
 elif event=='ctypes.dlopen':kind='NATIVE_LOAD'
 elif event=='ctypes.call_function':kind='NATIVE_CALL'
 elif event.startswith('socket.'):kind='NETWORK'
 elif event.startswith('sqlite3.'):kind='DATABASE'
 elif event.startswith('subprocess.') or event in ('os.system','os.posix_spawn','os.fork','os.exec'):kind='PROCESS'
 elif event.startswith('os.'):kind='NAMESPACE_MUTATION'
 else:kind='OTHER_FORBIDDEN'
 path=args[0] if args and kind in ('OPEN_WRITE','MKDIR','NAMESPACE_MUTATION') else None
 context={'schema':'bounded_source_audit_refusal_v1','event':kind,
  'path_class':audit_path_class(path,state),
  'source_member_ordinal':state.get('source_member_ordinal'),
  'source_sha256':state.get('source_sha256'),'raw_arguments_exported':False}
 raise Refused('EFFECT_FORBIDDEN',context)

def audit(event,args):
 state=getattr(_audit,'state',None)
 if state is None or state.get('checking'):return
 if event.startswith(('socket.','subprocess.','sqlite3.')) or event in {
  'os.system','os.posix_spawn','os.fork','os.exec','ctypes.dlopen','ctypes.call_function',
  'os.remove','os.rename','os.mkdir','os.rmdir','os.link','os.symlink','os.truncate','os.chmod','os.chown'}:
  forbidden(event,args,state)
 if event!='open':return
 path,mode,flags=args
 if (isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)):
  forbidden(event,args,state)
 if isinstance(path,int):return
 state['checking']=True
 try:
  p=Path(path).absolute();s=p.stat()
  fixed_zone = p in {Path('/usr/share/zoneinfo/Asia/Shanghai'),Path('/usr/lib/zoneinfo/Asia/Shanghai')}
  need((any(p.is_relative_to(root) for root in state['roots']) or fixed_zone) and p.resolve(strict=True)==p
   and stat.S_ISREG(s.st_mode) and s.st_nlink==1 and 0<s.st_size<=MAX_FILE,'SOURCE_BOUND')
  if p not in state['files']:
   state['files'].add(p);state['bytes']+=s.st_size
   need(len(state['files'])<=160 and state['bytes']<=MAX_READ,'SOURCE_BOUND')
 finally:state['checking']=False

def install_audit():
 global _hook_installed
 with _hook_lock:
  if not _hook_installed:sys.addaudithook(audit);_hook_installed=True

def fixed_import_classes(raw=None,compiled=None):
 module=sys.modules[__name__]
 if raw is None:raw=read(Path(module.__file__))
 if compiled is None:compiled=compile(raw,str(Path(module.__file__)),'exec',dont_inherit=True)
 tree=ast.parse(raw)
 # The target/package tables are fixed source literals, never task input.
 for key in ('SOURCE_IMPORT_PINS','SOURCE_IMPORT_TARGETS','SOURCE_IMPORT_PACKAGES'):
  nodes=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==key for t in n.targets)]
  need(len(nodes)==1,'IMPORT_IDENTITY');expected=ast.literal_eval(nodes[0].value)
  need(type(vars(module).get(key)) is type(expected) and vars(module)[key]==expected,'IMPORT_IDENTITY')
 for name in ('FixedSourceLoader','FixedSourceFinder','Refused'):
  cls=vars(module).get(name)
  base=ValueError if name=='Refused' else object
  need(type(cls) is type and cls.__bases__==(base,) and type(cls).__call__ is type.__call__
   and cls.__new__ is base.__new__ and cls.__getattribute__ is base.__getattribute__,'IMPORT_IDENTITY')
  nodes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name]
  need(len(nodes)==1,'IMPORT_IDENTITY');node=nodes[0];cc=code_member(compiled,name)
  methods=[n for n in node.body if isinstance(n,ast.FunctionDef)]
  allowed={'__module__','__doc__','__weakref__'}|{n.name for n in methods}
  if name!='Refused':allowed.add('__dict__')
  for metadata in ('__firstlineno__','__static_attributes__'):
   if metadata in vars(cls):allowed.add(metadata)
  need(set(vars(cls))==allowed and cls.__module__==module.__name__,'IMPORT_IDENTITY')
  for method in methods:
   fn=vars(cls).get(method.name)
   need(type(fn) is FunctionType and fn.__code__==code_member(cc,method.name)
    and fn.__globals__ is vars(module) and fn.__builtins__ is vars(builtins)
    and (fn.__closure__ is None or fn.__code__.co_freevars==('__class__',)
     and len(fn.__closure__)==1 and fn.__closure__[0].cell_contents is cls) and vars(fn)=={}
    and fn.__defaults__==(tuple(ast.literal_eval(v) for v in method.args.defaults) or None)
    and fn.__kwdefaults__ is None and not method.decorator_list,'IMPORT_IDENTITY')
   stdlib_builtin_bindings(fn.__code__,module)

def fixed_import_instance(instance,cls,keys):
 need(type(instance) is cls and set(vars(instance))==set(keys),'IMPORT_IDENTITY')
 for name in ('find_spec',) if cls is FixedSourceFinder else ('create_module','exec_module'):
  method=getattr(instance,name)
  need(type(method) is MethodType and method.__self__ is instance
   and method.__func__ is vars(cls)[name],'IMPORT_IDENTITY')

class FixedSourceLoader:
 def __init__(self,name,path,sha):self.name=name;self.path=path;self.sha=sha
 def create_module(self,spec):
  fixed_import_classes();fixed_import_instance(self,FixedSourceLoader,('name','path','sha'))
  return None
 def exec_module(self,module):
  fixed_import_classes();fixed_import_instance(self,FixedSourceLoader,('name','path','sha'))
  need(module.__name__==self.name and sys.modules.get(self.name) is module,'IMPORT_IDENTITY')
  raw=read(self.path);need(hashlib.sha256(raw).hexdigest()==self.sha,'SOURCE_FILE')
  module.__file__=str(self.path)
  module.__cached__=None
  # Exactly the pinned source CodeType in the original module namespace.
  # No SourceFileLoader.get_code/cache lookup/set_data/atomic write is reached.
  state=getattr(_audit,'state',None);need(type(state) is dict,'IMPORT_IDENTITY')
  prior=(state.get('source_member_ordinal'),state.get('source_sha256'))
  state['source_member_ordinal']=tuple(SOURCE_IMPORT_PINS).index(self.name)
  state['source_sha256']=self.sha
  try:
   exec(compile(raw,str(self.path),'exec',dont_inherit=True),vars(module))
   need(hashlib.sha256(read(self.path)).hexdigest()==self.sha,'SOURCE_FILE')
  finally:state['source_member_ordinal'],state['source_sha256']=prior

class FixedSourceFinder:
 def __init__(self,package):self.package=package;self.thread=threading.get_ident()
 def find_spec(self,fullname,path=None,target=None):
  state=getattr(_audit,'state',None)
  if state is None or threading.get_ident()!=self.thread:return None
  fixed_import_classes();fixed_import_instance(self,FixedSourceFinder,('package','thread'))
  if fullname not in SOURCE_IMPORT_PINS:
   # Preserve ordinary stdlib import and every existing audit refusal. No
   # arbitrary package/source/function can be selected by task fields.
   if fullname.startswith('qf_') or fullname in ('__init__','checkpoint','consumer','sampler','shanghai_zone','storage_v2'):raise Refused('IMPORT_GRAPH')
   return None
  need(target is None,'IMPORT_GRAPH')
  parent=fullname.rpartition('.')[0]
  if parent:
   need(parent in SOURCE_IMPORT_PACKAGES and type(path) in (list,tuple)
    and len(path)==1 and type(path[0]) is str
    and path[0]==str(self.package/parent.replace('.','/')),'IMPORT_GRAPH')
   loaded=sys.modules.get(parent)
   need(type(loaded) is ModuleType and type(getattr(loaded,'__path__',None)) is list
    and loaded.__path__==list(path),'IMPORT_IDENTITY')
  else:need(path is None,'IMPORT_GRAPH')
  source=self.package/SOURCE_IMPORT_TARGETS[fullname]
  loader=FixedSourceLoader(fullname,source,SOURCE_IMPORT_PINS[fullname])
  is_package=fullname in SOURCE_IMPORT_PACKAGES
  spec=importlib.machinery.ModuleSpec(fullname,loader,origin=str(source),is_package=is_package)
  if is_package:spec.submodule_search_locations=[str(source.parent)]
  return spec

def import_fixed_sources(package):
 # Module imports retain the interpreter's own locks. This finder is active
 # only for this claimed thread and is removed even on a partial import.
 # Other threads receive None and keep their original import behaviour.
 fixed_import_classes()
 contextmanager_dependencies()  # qualify the actual decorator factory BEFORE a cold module body
 finder=FixedSourceFinder(package);fixed_import_instance(finder,FixedSourceFinder,('package','thread'))
 before=tuple(sys.meta_path)
 need(type(sys.meta_path) is list and not any(type(x) is FixedSourceFinder for x in before),'IMPORT_CONCURRENT')
 sys.meta_path.insert(0,finder)
 try:
  module=importlib.import_module('qf_d_finite_positive_operational_config_v6')
  for name,sha in SOURCE_IMPORT_PINS.items():
   loaded=sys.modules.get(name)
   if loaded is not None:
    need(Path(loaded.__file__).absolute()==package/SOURCE_IMPORT_TARGETS[name],'IMPORT_IDENTITY')
    if name in SOURCE_IMPORT_PACKAGES or '.' in name:
     spec=getattr(loaded,'__spec__',None)
     need(type(spec) is importlib.machinery.ModuleSpec and spec.name==name
      and spec.origin==str(package/SOURCE_IMPORT_TARGETS[name]),'IMPORT_IDENTITY')
     if name in SOURCE_IMPORT_PACKAGES:
      search=[str((package/SOURCE_IMPORT_TARGETS[name]).parent)]
      need(type(spec.submodule_search_locations) is list and spec.submodule_search_locations==search
       and type(getattr(loaded,'__path__',None)) is list and loaded.__path__==search
       and loaded.__package__==name,'IMPORT_IDENTITY')
     else:need(spec.submodule_search_locations is None and loaded.__package__==name.rpartition('.')[0],'IMPORT_IDENTITY')
    need(hashlib.sha256(read(Path(loaded.__file__))).hexdigest()==sha,'SOURCE_FILE')
  return module
 finally:
  # Never restore an entire stale sys.meta_path snapshot over concurrent work.
  if finder in sys.meta_path:sys.meta_path.remove(finder)
  need(tuple(sys.meta_path)==before,'IMPORT_CONCURRENT')


def claim_fields(worker,task,when):
 """Lease-bearing public task shape; absent ledger-only fields are not invented.

 Acceptance additionally requires the sealed original claim_task response proof
 below. A present ledger field must agree, including explicit null/False.
 """
 need(type(task) is dict and type(task.get('params')) is dict,'CLAIM_TASK_SHAPE')
 need(task.get('task_risk_class')=='OBSERVABILITY_READ_ONLY','CLAIM_RISK')
 need(type(worker.node_id) is str and task.get('target_node')==worker.node_id,'CLAIM_TARGET')
 need(task.get('worker_generation')==worker._runtime_instance_id,'CLAIM_GENERATION')
 for key,code in (('task_id','CLAIM_TASK_ID'),('claim_id','CLAIM_ID'),
                  ('lease_token','CLAIM_TOKEN'),('worker_generation','CLAIM_GENERATION')):
  need(type(task.get(key)) is str and 0<len(task[key])<=512,code)
 context=getattr(worker,'_current_claim_context',None)
 need(type(context) is dict and set(context)=={'task_id','claim_id','lease_token','worker_generation'}
  and all(context[key]==task[key] for key in context),'CLAIM_CONTEXT')
 need(worker._claim_context_for_task(task['task_id'])==context,'CLAIM_CONTEXT')
 for key,allowed,code in (
  ('status',('claimed','running'),'CLAIM_STATUS_CONFLICT'),
  ('claimed_by',(worker.node_id,),'CLAIM_OWNER_CONFLICT')):
  need(key not in task or type(task[key]) is str and task[key] in allowed,code)
 need('lease_fencing_required' not in task or task['lease_fencing_required'] is True,'CLAIM_FENCE_CONFLICT')
 need(type(task.get('lease_expires_at')) is str and len(task['lease_expires_at'])<=64,'CLAIM_EXPIRY')
 try:expiry=datetime.fromisoformat(task['lease_expires_at'].replace('Z','+00:00'))
 except (ValueError,TypeError):raise Refused('CLAIM_EXPIRY') from None
 need(expiry.tzinfo is not None and when<expiry,'LEASE')
 body=encoded(task);need(len(body)<=MAX_REPLY,'CLAIM_TASK_SHAPE')
 return hashlib.sha256(body).hexdigest(),hashlib.sha256(encoded(context)).hexdigest()

def claim_worker_source(worker,source_pin):
 module=sys.modules.get(type(worker).__module__)
 need(module is not None and type(worker) is getattr(module,'LocalWorker',None),'WORKER_SOURCE')
 raw=read(Path(module.__file__))
 need(hashlib.sha256(raw).hexdigest()==source_pin==worker._runtime_source_hash,'WORKER_SOURCE')
 cc=code_member(compile(raw,str(Path(module.__file__)),'exec',dont_inherit=True),'LocalWorker')
 for name in ('__init__','claim_task','execute_task','_claim_context_for_task','_write_active_task_state',
              '_research_d_atomic_active_state'):
  fn=getattr(worker,name,None)
  need(type(fn) is MethodType and fn.__self__ is worker
   and fn.__func__ is vars(type(worker)).get(name),'WORKER_SOURCE')
  function(fn.__func__,code_member(cc,name),module)
 return module,cc

def capture_claim(worker,task,response,carrier_sha256):
 """Fixed selector only: retain an in-memory proof from original claim_task.

 No source probe or adoption. Failures stay bounded in memory for the original
 execute_task carrier to report; claim transport is not replaced or retried.
 """
 lock=None;acquired=False;started=time.monotonic()
 try:
  params=task.get('params') if type(task) is dict else None
  need(type(params) is dict and set(params)==PARAMS and params['D_operational_source_diagnostic']==SELECTOR
   and params['D_source_diagnostic_schema']==SCHEMA
   and all(params[k] is True for k in ('read_only','no_model_call','deploy_forbidden','live_forbidden')),'SELECTOR')
  need(getattr(worker,'_research_d_io',None) is None,'CUSTODY')
  lock=worker._research_d_state_lock;need(type(lock) is type(threading.RLock()),'CUSTODY')
  acquired=lock.acquire(blocking=False);need(acquired,'CUSTODY')
  qualify(sys.modules[__name__],carrier_sha256)
  module,cc=claim_worker_source(worker,params['worker_source_sha256'])
  frame=sys._getframe(1)
  need(frame.f_code==code_member(cc,'claim_task') and frame.f_globals is vars(module)
   and frame.f_locals.get('self') is worker and frame.f_locals.get('task') is task
   and frame.f_locals.get('resp') is response,'CLAIM_PRODUCER')
  need(type(response) is dict and response.get('status')=='claimed'
   and response.get('task') is task,'CLAIM_RESPONSE')
  need(all(type(response.get(k)) is str and response[k]==task.get(k)
   for k in ('claim_id','lease_token','worker_generation','lease_expires_at')),'CLAIM_RESPONSE')
  when=datetime.now(timezone.utc);body,context=claim_fields(worker,task,when)
  active=json.loads(read(worker._active_task_state_path))
  need(active.get('phase')=='CLAIMED' and active.get('node_id')==worker.node_id
   and active.get('runtime_instance_id')==worker._runtime_instance_id
   and active.get('task_id')==task['task_id'] and active.get('task')==task,'ACTIVE_STATE')
  need(time.monotonic()-started<=MAX_SECONDS,'DEADLINE')
  worker._d_source_claim_v2=(_SEAL,task,body,context,params['worker_source_sha256'],None)
 except Exception as error:
  fields=object.__getattribute__(error,'__dict__') if type(error) is Refused else {}
  code=dict.get(fields,'code') if type(fields) is dict else None
  # Immutable CodeType constant; do not trust mutable module enums at an early failure.
  code=code if type(code) is str and code in ('SELECTOR', 'CLAIM', 'LEASE', 'WORKER_SOURCE', 'CUSTODY', 'ACTIVE_STATE', 'LOADED_SOURCE', 'SOURCE_FILE', 'SOURCE_BOUND', 'EFFECT_FORBIDDEN', 'REPLAY', 'CALL_LIMIT', 'RESPONSE', 'DEADLINE', 'CLOCK', 'UNMAPPED', 'CLAIM_TASK_SHAPE', 'CLAIM_RESPONSE', 'CLAIM_PRODUCER', 'CLAIM_RECEIPT', 'CLAIM_RECEIPT_BODY', 'CLAIM_STATUS_CONFLICT', 'CLAIM_FENCE_CONFLICT', 'CLAIM_OWNER_CONFLICT', 'CLAIM_TARGET', 'CLAIM_RISK', 'CLAIM_GENERATION', 'CLAIM_TASK_ID', 'CLAIM_ID', 'CLAIM_TOKEN', 'CLAIM_CONTEXT', 'CLAIM_EXPIRY', 'IMPORT_GRAPH', 'IMPORT_IDENTITY', 'IMPORT_CONCURRENT') else 'UNMAPPED'
  worker._d_source_claim_v2=(_SEAL,task,None,None,None,code)
 finally:
  if acquired:lock.release()

def custody(worker,task,source_pin,when):
 module,_=claim_worker_source(worker,source_pin)
 body,context=claim_fields(worker,task,when)
 need(getattr(worker,'_research_d_io',None) is None,'CUSTODY')
 receipt=getattr(worker,'_d_source_claim_v2',None)
 need(type(receipt) is tuple and len(receipt)==6 and receipt[0] is _SEAL and receipt[1] is task,'CLAIM_RECEIPT')
 if receipt[5] is not None:raise Refused(receipt[5])
 need(receipt[2]==body and receipt[3]==context and receipt[4]==source_pin,'CLAIM_RECEIPT_BODY')
 need(worker.config.get('current_task')==task['task_id']
  and getattr(worker,'_instance_lock_handle',None) is not None
  and getattr(worker._instance_lock_handle,'closed',True) is False,'CUSTODY')
 need(task.get('require_worker_version')==getattr(module,'VERSION',None),'WORKER_SOURCE')
 active=read(worker._active_task_state_path)
 value=json.loads(active)
 need(value.get('phase')=='RUNNING' and value.get('node_id')==worker.node_id
  and value.get('runtime_instance_id')==worker._runtime_instance_id
  and value.get('task_id')==task['task_id'] and value.get('task')==task,'ACTIVE_STATE')
 need(getattr(worker,'_research_d_io',None) is None,'CUSTODY')
 last_body,last_context=claim_fields(worker,task,when)
 need((last_body,last_context)==(body,context) and receipt is worker._d_source_claim_v2,'CLAIM_RECEIPT_BODY')
 need(worker.config.get('current_task')==task['task_id']
  and getattr(worker._instance_lock_handle,'closed',True) is False,'CUSTODY')
 return hashlib.sha256(active).hexdigest()

def safe_probe(probe,module):
 need(type(probe) is dict,'RESPONSE')
 if probe.get('status')=='SOURCE_CHECKS_ONLY':
  need(probe.get('schema')=='bounded_operational_source_probe_v1'
   and probe.get('source_sha256')==PINS[module.__name__]
   and probe.get('D_initialization_effect_attempted') is False,'RESPONSE')
  return {'schema':probe['schema'],'status':'SOURCE_CHECKS_ONLY',
   'source_sha256':probe['source_sha256'],'D_initialization_effect_attempted':False}
 need(probe.get('status')=='failed' and type(probe.get('details')) is dict,'RESPONSE')
 d=probe['details'];need(d.get('schema')=='bounded_operational_positive_failure_v3','RESPONSE')
 need(d.get('source_layer') in ('CONFIG_ADAPTER','POSITIVE_SOURCE','UNAVAILABLE')
  and d.get('predicate') in set(module.CONFIG_CODES)|set(module.POSITIVE_CODES)|{'UNMAPPED'}
  and d.get('stage') in module.diagnostic.STAGES and d.get('raw_error_exported') is False
  and d.get('engine_started') is False and d.get('admission_issued') is False
  and d.get('effect_boundary_entered') is False
  and (d.get('D_initialization_effect_attempted') is False or d.get('D_initialization_effect_attempted') is None),'RESPONSE')
 keys=('schema','source_layer','predicate','stage','exception_class','first_failure_preserved',
  'effect_boundary_entered','D_initialization_effect_attempted','raw_error_exported','engine_started','admission_issued')
 return {'status':'failed','details':{k:d.get(k) for k in keys}}

def safe_audit_context(error):
 fields=object.__getattribute__(error,'__dict__') if type(error) is Refused else {}
 context=dict.get(fields,'context') if type(fields) is dict else None
 if (type(context) is dict and set(context)=={'schema','event','path_class','source_member_ordinal','source_sha256','raw_arguments_exported'}
  and context.get('schema')=='bounded_source_audit_refusal_v1'
  and type(context.get('event')) is str and context['event'] in ('OPEN_WRITE', 'MKDIR', 'NATIVE_LOAD', 'NATIVE_CALL', 'NETWORK', 'PROCESS', 'DATABASE', 'NAMESPACE_MUTATION', 'OTHER_FORBIDDEN')
  and type(context.get('path_class')) is str and context['path_class'] in ('PACKAGE_CACHE', 'PACKAGE_SOURCE', 'PACKAGE_OTHER', 'STDLIB_CACHE', 'STDLIB_SOURCE', 'STDLIB_OTHER', 'OTHER', 'NOT_A_PATH')
  and ((context.get('source_member_ordinal') is None and context.get('source_sha256') is None)
   or (type(context.get('source_member_ordinal')) is int and 0<=context['source_member_ordinal']<63
    and context.get('source_sha256')==('761c302e3f3daf2754008199178e71a23ee0110bbd232c2e87150285728849f8', '7b41abdef3b4a6681b06dcc5199a691e4654074fdd6963233f59fa3f86696000', '877769f2349dee4520ab1b78a20a2f798466aa13e656fabaebd3357bcabed1a9', '09402a9a57ade1803a6cfbaba35ef3678c457a9872ba9b48de0ae59874357ced', '565118a0dd54826e99d0d65a2ddfa53c1a835cb12e13db75746a0c3373afab6d', '4266723bf9cdb0c27e3608ec14353e8a6ee31bc266a25448877f5e8ba4ea8480', '660a0cb6a0b57c9e8413b348a78a246a6591c47348a1c5b4e0852b57e9705057', '5b35ff33551802d3317f45703db4fbb955b1c686d026e1420932d1c85325f7f6', 'fa6b04a2cd8942a34e0cd860bd324a189165431cb645b98e01ec519000bc42b8', 'f747e81e4a98c8ff0857e7e63246b2c0b54f2c72157b7a434ae3b4c54e22a0e6', 'b1216632ea2925a187b44efea5da605216b51b62ec55d2e39c17ab166b42c282', 'e8b76453a8ebf46f73a93fb1e0ad5db2b5528ea2bc071502d88a71f2fba15dcc', '92f845f599c3ac79d8984f413bd5e34c6748a4fee4fbcf8fd1b27fcb2a7d41c5', '3b5139abdea8fee3f6a72a50b6ca47b1be533b0e8ee7ceca092114ac3cd4e1ac', '3af6b57908dfa2c17f0dd6227202ea61ec4fba75c4be9348dc28329e2fd5bfec', '449ecb2b04890796351e3b238fa07f8be54a2a42cb10606f2db7430d48982773', 'ba16ea910de6e054f599014c9a247bbcec24bf1ed1c68e4e77faa10a821050dd', '2813b8a7ef1ce225a56f5aa11f2b27ee46a11ec3f2f3394244848dad3d630ca8', '016a06fa4ce87bbc40ae8b180aa015d9b58421d6494938961060dc659f71d2ef', '67eb9a34100ba77dff69eadcfc79b750a038eda8fb74143229956d166d8515a7', '3f27b9abff0aa718b921a43ca7ecec63f0d24d72690e2791c4526da640813ca1', '014bea92f865138404346f50a4a7887219c00102e8e077b76d819451286cd459', '89d530288535b3444ec9416bbccc6cc04c63b23055b0c6db3904093534798456', 'e05ad40382304d6c82bc9bb6dfec592bad60c80a24b25b5b92ae6db0a688a10f', '98bf6bb8bc6dcc97caa2e60f30e869f59601932149327936ee6e661babf76504', 'bfa3278505666f2983b002aedf25dfc817bff16d9508237b8f156fd30bc764b6', '3de286fc1a5ac5b461e04659975f0fdceedce7193603bab012344bbcafdfbc92', '56dc1a9e3102bbcdca3343f5e895bca2319c66aeca46097c9cae19d0c50810aa', '6ef4478f07ea88e99220e2832074f2cc50f3cc04ab62cb18b4761cc156bd1dcd', 'd69a09ba414737bf72d1d2772114fec60bc78e9204f9d9f9c8be7b1a93a75fbf', '52af40649f9aa262e7bf25807aad9b86e5fbec9f077ef3675de610b78f14a2ec', '45001e7c7dc77989181320823b216eec920ac38a86b327c6de2f8a4d1a95bca2', 'f3d80b1f028eeaf7f38ba91452012c549da4f91919a7a6a37d0ad2ff5c3ae09c', '4d845829be76e2754906daf7bce81241e94384e5d9276f07245c06f339c5956c', '2f93558f662028f2eabe23bbe9b025bad98b71bea639a6b266f778a6dc26ffa1', '2c5d4fc1e311d41006a1cd70420c361d54d9e6a5937e1540be01bba9e4d01a30', '36961b986c221bab24649af6c433fcdd213c4e046177ce676e8757670c7111d4', '6859d500222c275ffb25c923f98e652e86ab6ae5db18855af180f47b7ddfaa40', '3bc90ba3c474341dadad60532574012d9dcd38684fd781f846e68e121ae9316c', '945d6798ca07fe670917bd37332420e8f3418a0697ba66ce0512d6354d88d1c0', 'cee8209ba98c1d096e8d70cf45a5233ee11f19ea11aecac2f2d11e33bc207ac1', 'd50339d9d2972c1e8bdad0219ff6e6763a883dbcd1da6c090b87348db42fe654', '4657549fdd4c611a7418469a8580ef5859911ce52e7c0d5f919ce7974e6696aa', 'b7b5f325de417dea9f0ebd4bff715f92ea365783a9e626612866f45c007da19d', '9c4fc453493cba21b3f91b6950a9e2c617ee21cb5eb79e21fcdb9a07fe1aa4e9', '0b1d7f4a2c93127ef09036dbcd248e8dc90b1a1bdd9e4c39be6c9fe54f5047ca', '64033df225acfd4ec583584c8a07d4335d138b36a72685bbf1c8069db879702b', 'a1b80e997250f9f939d2c09f2edb36f355be039891b53fd1d77d5e2e52e7f03b', 'aa018c2793799263bc8eb2b2fcbc747ecb23e9fd9602a917f00d6293cce18658', 'a6c5cfb3555c18e803af663303d8f352a49d4f6f1b1a89c3b6a003bdedf1101c', 'd51237229e89180dd7b25132e799393fb84f46bfa6d55bd2e94df80ae949ed69', '06728cf9b702c5786786c14af109776c73e155075d1d8636a2be7c2e647ca327', '224bb8b266cd4b703db3180c33f532b1a8a4720e2eb4f8c9def7c59c1a7bf616', '25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326', '44c91ae4a31818b10d7c399ae5361a74be77e7d8011210620d5ffa4a39d8c373', '2bc3798c0b12d4fb7dbddb646efcd8acf6d7302333c98ec2ccb753f14e06c49e', 'e82472aae0dcab528a52b1f6934091f45c5ed9f22a6aacd25cc4a91259a264ca', '0ca4b873be03ec624c1ed4c4e22e48da0746c81928f2c116a9f0733086e404d9', '9118bdb7a24e7554455433cf16d506bd4dab4dc76fe00787bc9596c2f07f5d01', '2175dad24c8d4f2995e9ce844618459f9d09e3baa861d186a56356b3fe34bdbe', '4da46949a21967e830396814dff0ecc6c3e68640554f15595b268576886a4865', 'fc4c3ef3947661676a88342ff3a0c87a60f6fd9b3a14b414c58b96f444584866', 'c36e0c33a1f9c4f5aae2517a8210ad04089773e83ff5151fff18da355ae5d789')[context['source_member_ordinal']]))
  and context.get('raw_arguments_exported') is False):
  return dict(context)
 return None

def run(worker,task,carrier_sha256):
 stage='SELECTOR';started=time.monotonic();utc=datetime.now(timezone.utc)
 lock=None;acquired=False;source_result=None
 try:
  params=task.get('params')
  need(task.get('task_type') in ('system_observability','worker_system_observability')
   and type(params) is dict and set(params)==PARAMS
   and params['D_operational_source_diagnostic']==SELECTOR
   and params['D_source_diagnostic_schema']==SCHEMA
   and all(params[k] is True for k in ('read_only','no_model_call','deploy_forbidden','live_forbidden')),'SELECTOR')
  pin=params['worker_source_sha256'];need(type(pin) is str and len(pin)==64
   and all(c in '0123456789abcdef' for c in pin),'SELECTOR')
  stage='CUSTODY';lock=worker._research_d_state_lock
  need(type(lock) is type(threading.RLock()),'CUSTODY')
  acquired=lock.acquire(blocking=False);need(acquired,'CUSTODY')
  first=custody(worker,task,pin,utc)
  occupied=getattr(worker,'_d_operational_source_probe_v1',None)
  if occupied is None:occupied=(_SEAL,set());worker._d_operational_source_probe_v1=occupied
  need(type(occupied) is tuple and len(occupied)==2 and occupied[0] is _SEAL
   and type(occupied[1]) is set,'REPLAY')
  marker=(task['task_id'],task['claim_id']);need(marker not in occupied[1],'REPLAY')
  need(len(occupied[1])<128,'CALL_LIMIT');occupied[1].add(marker)
  stage='SOURCE_IDENTITY';install_audit()
  package=Path(sys.modules[type(worker).__module__].__file__).parent.resolve()
  _audit.state={'roots':(package,Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
  try:
   qualify(sys.modules[__name__],carrier_sha256)
   module=import_fixed_sources(package)
   need(Path(module.__file__).parent.resolve()==package,'LOADED_SOURCE')
   for name,expected in PINS.items():
    m=sys.modules.get(name);need(m is not None and Path(m.__file__).parent.resolve()==package,'LOADED_SOURCE')
    qualify(m,expected)
   stage='SOURCE_DIAGNOSE'
   source_result=safe_probe(module.diagnose_source(),module)
   for name,expected in PINS.items():qualify(sys.modules[name],expected)
   qualify(sys.modules[__name__],carrier_sha256)
  finally:_audit.state=None
  stage='TERMINAL';now=datetime.now(timezone.utc)
  need(now>=utc,'CLOCK');need(time.monotonic()-started<=MAX_SECONDS,'DEADLINE')
  need(custody(worker,task,pin,now)==first,'ACTIVE_STATE')
  end=datetime.now(timezone.utc)
  need(end>=now,'CLOCK');need(time.monotonic()-started<=MAX_SECONDS,'DEADLINE')
  need(end<datetime.fromisoformat(task['lease_expires_at'].replace('Z','+00:00')),'LEASE')
  response={'status':'success' if source_result.get('status')=='SOURCE_CHECKS_ONLY' else 'failed',
   'summary':'D_operational_source_checks_only','details':{'schema':SCHEMA,'stage':'TERMINAL',
    'source_probe':source_result,'native_execution_proven':False,'engine_started':False,
    'admission_issued':False,'D_initialization_effect_attempted':False,
    'automatic_retry':False,'raw_error_exported':False,'failure_reason':'SOURCE_DIAGNOSTIC_ONLY'},'evidence_count':0}
  need(len(encoded(response))<=MAX_REPLY,'RESPONSE');return response
 except Exception as error:
  fields=object.__getattribute__(error,'__dict__') if type(error) is Refused else {}
  code=dict.get(fields,'code') if type(fields) is dict else None
  # Immutable CodeType constant; do not trust mutable module enums at an early failure.
  code=code if type(code) is str and code in ('SELECTOR', 'CLAIM', 'LEASE', 'WORKER_SOURCE', 'CUSTODY', 'ACTIVE_STATE', 'LOADED_SOURCE', 'SOURCE_FILE', 'SOURCE_BOUND', 'EFFECT_FORBIDDEN', 'REPLAY', 'CALL_LIMIT', 'RESPONSE', 'DEADLINE', 'CLOCK', 'UNMAPPED', 'CLAIM_TASK_SHAPE', 'CLAIM_RESPONSE', 'CLAIM_PRODUCER', 'CLAIM_RECEIPT', 'CLAIM_RECEIPT_BODY', 'CLAIM_STATUS_CONFLICT', 'CLAIM_FENCE_CONFLICT', 'CLAIM_OWNER_CONFLICT', 'CLAIM_TARGET', 'CLAIM_RISK', 'CLAIM_GENERATION', 'CLAIM_TASK_ID', 'CLAIM_ID', 'CLAIM_TOKEN', 'CLAIM_CONTEXT', 'CLAIM_EXPIRY', 'IMPORT_GRAPH', 'IMPORT_IDENTITY', 'IMPORT_CONCURRENT') else 'UNMAPPED'
  return {'status':'failed','summary':'D_operational_source_carrier_held',
   'details':{'schema':SCHEMA,'stage':stage if stage in STAGES else 'CUSTODY','predicate':code,
    'failure_reason':'D_SOURCE_DIAGNOSTIC_'+code,'first_failure_preserved':True,
    'audit_refusal':safe_audit_context(error),
    'source_probe':source_result,'raw_error_exported':False,'engine_started':False,
    'admission_issued':False,'D_initialization_effect_attempted':False,'automatic_retry':False},'evidence_count':0}
 finally:
  _audit.state=None
  if acquired:lock.release()
