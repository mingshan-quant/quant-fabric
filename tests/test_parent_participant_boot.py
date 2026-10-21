"""Local-only constructor Source fixture, never a Windows/Worker launch.
All Worker methods keep their actual code identities. Only synthetic config
open, virtual mkdir and get_system_info are substituted in this subprocess.
No actual config/credential/TLS/SYSTEM/Host behavior is qualified by this test.
"""
import ast
import builtins
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import sys
import threading
import time
import types

HERE = Path(__file__).absolute().parent
assert sys.platform != 'win32', 'LOCAL_CI_FIXTURE_NOT_WINDOWS_EXECUTION'
ROOT = (Path(sys.argv[1]).absolute() if len(sys.argv) >= 2 else HERE.parent / 'runtime/worker')
PARTICIPANT = (Path(sys.argv[2]).absolute() if len(sys.argv) == 3 else ROOT / 'qf_d_controlled_parent_participants_v1.py')
assert len(sys.argv) <= 3
PINS = {}
for name, path in {
 'local_worker_client': ROOT/'local_worker_client.py',
 'qf_d_current_owner_domain': ROOT/'qf_d_current_owner_domain.py',
 'qf_d_controlled_parent_participants_v1': PARTICIPANT,
}.items():
 raw = path.read_bytes()
 PINS[name] = (path, len(raw), hashlib.sha256(raw).hexdigest())
VIRTUAL = Path('/__qf_fixed212_synthetic_never_created__')
CONFIG = VIRTUAL / 'config.json'
RAW = {}
for name, (leaf, size, pin) in PINS.items():
 p = leaf
 before = p.stat()
 raw = p.read_bytes()
 shape = lambda x: (x.st_dev,x.st_ino,x.st_mode,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
 assert shape(before) == shape(p.stat()) and len(raw) == size and hashlib.sha256(raw).hexdigest() == pin
 RAW[name] = raw
BASE = Path(sys.base_prefix)
ALLOWED = {str(leaf.absolute()) for leaf,_,_ in PINS.values()}
STDLIB = tuple(str(BASE / name) for name in ('lib','Lib','DLLs'))

class Refused(Exception): pass

def audit(event, args):
 if event == 'open':
  path,mode,flags = args
  if mode and any(x in mode for x in 'wax+') or int(flags or 0) & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
   raise Refused('WRITE')
  text = str(Path(path).absolute()) if not isinstance(path,int) else ''
  if text not in ALLOWED and not any(text == p or text.startswith(p + os.sep) for p in STDLIB):
   raise Refused('READ')
 elif event.startswith(('socket.','subprocess.','winreg.','ctypes.')):
  raise Refused('NETWORK_CHILD_NATIVE')
 elif event in ('os.mkdir','os.remove','os.rename','os.rmdir','os.link','os.symlink','os.system','os.startfile','os.kill','os.chmod','os.chown','os.truncate','os.utime'):
  raise Refused('MUTATION')

os.environ = types.MappingProxyType({})
sys.addaudithook(audit)

def load(name):
 leaf,_,_ = PINS[name]
 path = leaf
 spec = importlib.util.spec_from_file_location(name,path)
 module = importlib.util.module_from_spec(spec)
 sys.modules[name] = module
 exec(compile(RAW[name],str(path),'exec',dont_inherit=True),module.__dict__)
 return module

original = load('qf_d_current_owner_domain')
participants = load('qf_d_controlled_parent_participants_v1')
m = load('local_worker_client')
original_open, original_mkdir = builtins.open, Path.mkdir
original_system_info = m.get_system_info
methods_before = {name:value for name,value in vars(m.LocalWorker).items() if callable(value)}
baseline = {'node_id':'local-01','hub_api_url':'http://synthetic.invalid',
 'worker_api_token':'SYNTHETIC_NOT_A_CREDENTIAL_NEVER_USED',
 'work_dir':str(VIRTUAL/'work'),'evidence_dir':str(VIRTUAL/'evidence'),
 'log_dir':str(VIRTUAL/'logs'),'outbox_dir':str(VIRTUAL/'outbox')}
cases = []

def one(label):
 cfg = deepcopy(baseline)
 if label == 'missing_CA':
  cfg.update(hub_api_url='https://synthetic.invalid',hub_ca_file=str(VIRTUAL/'MISSING_PUBLIC_CA.pem'))
 stages = []
 mkdirs = []
 opened_synthetic = []
 def opened(path,*args,**kwargs):
  if Path(path) == CONFIG:
   opened_synthetic.append(True)
   return io.StringIO('{' if label == 'malformed_config' else json.dumps(cfg))
  return original_open(path,*args,**kwargs)
 def mkdir(path,*args,**kwargs):
  if path != VIRTUAL and VIRTUAL not in path.parents:
   raise Refused('MKDIR_OUTSIDE_VIRTUAL_ROOT')
  mkdirs.append(str(path.relative_to(VIRTUAL)))
  if label == 'mkdir_denied':
   raise PermissionError(13,'SYNTHETIC_DENIAL_NOT_FOR_OUTPUT')
 def system_info():
  stages.append('SYSTEM_INFO_SYNTHETIC')
  return {'hostname':'SYNTHETIC','os':'SYNTHETIC','python':'3.11.15','local_ip':'127.0.0.1'}
 watched = {m.LocalWorker._load_config.__code__:'CONFIG_CORE',
  m.LocalWorker._setup_logging.__code__:'LOGGER_DELAYED_CORE',
  m.ApiClient.__init__.__code__:'API_CORE',m.LoadValve.__init__.__code__:'LOAD_CORE',
  m.ModelCallValve.__init__.__code__:'MODEL_CORE',m.HubBackpressureValve.__init__.__code__:'HUB_CORE',
  m.SelfReflection.__init__.__code__:'REFLECTION_CORE',m.SelfImmunity.__init__.__code__:'IMMUNITY_CORE',
  participants.install_from_constructor.__code__:'PARTICIPANT_CORE'}
 def profile(frame,event,arg):
  if event == 'return' and frame.f_code in watched:
   stages.append(watched[frame.f_code])
 builtins.open = opened
 Path.mkdir = mkdir
 m.get_system_info = system_info
 worker = None
 result = {'case':label,'stage_returns':stages,'real_config_read':False,'real_mkdir':False,
  'TLS_or_SYSTEM_or_Host_proof':False}
 sys.setprofile(profile)
 try:
  worker = m.LocalWorker(str(CONFIG))
  result.update(status='CONSTRUCTED_SYNTHETIC_ONLY',
   participant_epoch=type(getattr(worker,participants.FIELD)) is participants.Epoch,
   no_worker_thread=worker._heartbeat_thread is None and worker._running is False,
   delayed_log_stream_none=all(getattr(h,'stream',None) is None for h in worker.logger.handlers
     if isinstance(h,m.RotatingFileHandler)))
  # Only routing dependencies are test doubles. The four installed callbacks,
  # participant enter/leave and constructor keep their actual code identities.
  saved = {name:sys.modules.get(name) for name in (
   'qf_r19_owned_cli_v2','qf_r19_owned_cli_v2.control',
   'qf_worker_lifecycle','qf_active_state_results')}
  package = types.ModuleType('qf_r19_owned_cli_v2'); package.__path__ = []
  control = types.ModuleType('qf_r19_owned_cli_v2.control')
  lifecycle = types.ModuleType('qf_worker_lifecycle')
  active = types.ModuleType('qf_active_state_results')
  active.PreparedRecord = type('PreparedRecord',(),{})
  calls = []; branch = {'owned':False}
  marker = {'SYNTHETIC_OWNED_RETURN':True}
  def queue(*args):
   calls.append('owned_queue')
   return marker if branch['owned'] else None
  def flush(*args):
   calls.append('owned_flush')
   return branch['owned']
  control.queue_original_result = queue; control.flush_original_results = flush
  lifecycle.queue_result = lambda *args: {'SYNTHETIC_LEGACY_QUEUE':True}
  for name, module in zip(saved,(package,control,lifecycle,active)):
   sys.modules[name] = module
  try:
   epoch = getattr(worker,participants.FIELD)
   epoch.window = object()
   held = worker._queue_evidence_outbox('synthetic-task',str(CONFIG),'synthetic',RuntimeError())
   held_result = worker._queue_pending_result({'task_id':'synthetic-task'},RuntimeError())
   flushes = (worker._flush_evidence_outbox(),worker._flush_result_outbox())
   assert held['status'] == held_result['status'] == 'held' and flushes == (None,None)
   assert not epoch.inflight
   branch['owned'] = True
   owned = worker._queue_pending_result({'task_id':'synthetic-task'},RuntimeError())
   worker._flush_result_outbox()
   if len(ast.parse(RAW['local_worker_client']).body) > 0:
    cls = next(x for x in ast.parse(RAW['local_worker_client']).body if isinstance(x,ast.ClassDef) and x.name == 'LocalWorker')
    has_owned = len(next(x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name == '_queue_pending_result').body) > 4
   assert (owned is marker) if has_owned else owned['status'] == 'held'
   epoch.window = None; branch['owned'] = False
   legacy = worker._queue_pending_result({'task_id':'synthetic-task'},RuntimeError())
   assert legacy == {'SYNTHETIC_LEGACY_QUEUE':True} and not epoch.inflight
   # The original evidence callback catches the denied synthetic file read;
   # its actual finally must still release its original participant permit.
   denied = worker._queue_evidence_outbox('synthetic-task',str(CONFIG),'synthetic',RuntimeError())
   assert denied['status'] == 'failed' and not epoch.inflight
   worker._flush_evidence_outbox(); worker._flush_result_outbox()
   assert not epoch.inflight
   refused = []
   for name, invoke in (
    ('foreign_enter',lambda:participants.enter(worker,'_queue_evidence_outbox')),
    ('late_install',lambda:participants.install_from_constructor(worker))):
    try: invoke()
    except ValueError: refused.append(name)
   assert refused == ['foreign_enter','late_install']
   result['callback_semantics'] = {'original_four_held':True,'owned_exact_routing':has_owned,
    'legacy_queue_return_and_finally':True,'denied_evidence_finally':True,
    'foreign_frame_and_late_install_refused':True,'managed_inflight_final':len(epoch.inflight),
    'owned_business_or_resource_proof':False,'routing_dependencies':'EXPLICIT_TEST_DOUBLES'}
  finally:
   for name, prior in saved.items():
    if prior is None: sys.modules.pop(name,None)
    else: sys.modules[name] = prior
 except BaseException as error:
  tb = error.__traceback__;frames = []
  while tb:
   frames.append([Path(tb.tb_frame.f_code.co_filename).name,tb.tb_lineno]);tb=tb.tb_next
  result.update(status='REFUSED',error_class=type(error).__name__,frames=frames[-6:],raw_message_exported=False)
 finally:
  sys.setprofile(None)
  builtins.open = original_open
  Path.mkdir = original_mkdir
  m.get_system_info = original_system_info
 result.update(synthetic_config_open_count=len(opened_synthetic),virtual_mkdir_intents=mkdirs,
  all_Worker_method_objects_unchanged=all(vars(m.LocalWorker).get(k) is v for k,v in methods_before.items()))
 expected = {'positive':None,'malformed_config':'JSONDecodeError','mkdir_denied':'PermissionError','missing_CA':'RuntimeError'}[label]
 result['pass'] = ((worker is not None and result.get('participant_epoch') is True)
   if expected is None else result.get('error_class') == expected)
 assert result['all_Worker_method_objects_unchanged']
 return result

started = time.monotonic()
for name in ('positive','malformed_config','mkdir_denied','missing_CA'):
 cases.append(one(name))
answer = {'schema':'actual_source_boot_constructor_synthetic_IO_CI_fixture_v1',
 'CPython':list(sys.version_info[:3]),'platform':sys.platform,'cases':cases,
 'all_pass':all(v['pass'] for v in cases),'wall_seconds':time.monotonic()-started,
 'peak_RSS_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024),
 'commit_peak_or_OS_hard_cap':'UNKNOWN_NOT_MEASURED','actual_Windows_execution':False,
 'fixture_not_runtime_or_Signer_GO':True,
 'Source_refs':{n:{'bytes':v[1],'sha256':v[2]} for n,v in PINS.items()},
 'not_covered':['real cfg/credential','real mkdir or access permission','HTTPS CA loading',
  'SYSTEM token/Host environment or inherited stdio','main/run/HB/claim/engine']}
raw = (json.dumps(answer,sort_keys=True,separators=(',',':'))+'\n').encode()
assert len(raw) <= 8192
os.write(1,raw)
raise SystemExit(0 if answer['all_pass'] else 2)
