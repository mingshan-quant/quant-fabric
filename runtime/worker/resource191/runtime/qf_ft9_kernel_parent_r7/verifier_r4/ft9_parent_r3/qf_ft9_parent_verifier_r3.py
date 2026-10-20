"""Fixed READY-bound pure verifier argv, not execution or arbitrary bridge.

Consumes the original read_runtime_binding output and authenticated active
package manifest. Original parent still owns Job/RAM/claim/lease/current-cut
and effect/window gates. This builder spawns nothing and modifies no binding.
"""
import hashlib,json,os,re,stat
from pathlib import Path,PureWindowsPath
MODE='typed-ft9-pure-verifier-r3'
PROFILE='freqtrade-2026.9-staged-v1'
RELATIVE='ft9_verifier_r2'
PINS={'qf_ft9_verifier_entry_r2.py': 'c1745e57a00a055eccb39516c546d4033d02216b356328b98e9a164abc09cd45', 'qf_ft9_capsule_forward_r2.py': '906633aabf57594692ad9ef462c8a91831afb48139408312d0e912bf7723e72a', 'qf_ft9_memory_export_r1.py': 'f70d98a5cf4bb6a6b3e932af1949a62235ee9034155f6de1ab73c9cd77d80ec0', 'qf_native_execution_contract.py': 'bb584ea7505a29cb6429768f7f41c285b841c94c9f97cc49beeee5d16cbd558b', 'qf_native_cashflow_v2.py': 'bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603', 'qf_research_cashflow.py': 'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b', 'qf_ft9_exact_r4_adapter_r2.py': 'e390749a38f9d81c2f0d7ac757c5ffe73f855388852c51f0c9474d47a1a62cfd'}
BOOTSTRAP_SHA='66caa918273bdd039934478c921a73a6335a8d85ddcb806943e9cfb5c7b72d93'

def need(ok,code):
 if not ok:raise ValueError('ft9_parent_verifier:'+code)

def same_path(a,b):
 need(type(a) is str and type(b) is str,'binding_path_types')
 return PureWindowsPath(a)==PureWindowsPath(b)

def physical_read(path,pin):
 need(path.is_absolute() and path.resolve(strict=True)==path,'source_physical')
 for item in (path,*path.parents):
  st=item.lstat();need(not stat.S_ISLNK(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x400,'source_reparse')
 shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
 before=path.lstat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=128*1024,'source_shape')
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
 with os.fdopen(fd,'rb') as stream:
  need(shape(os.fstat(stream.fileno()))==shape(before),'source_open_changed');raw=stream.read(128*1024+1)
  need(shape(os.fstat(stream.fileno()))==shape(before),'source_read_changed')
 need(len(raw)==before.st_size and shape(path.lstat())==shape(before) and hashlib.sha256(raw).hexdigest()==pin,'source_hash')
 return raw

def command(binding,authenticated_package_manifest):
 """ONE fixed mode; no task path, arbitrary args, cwd, env or shell selector."""
 need(type(binding) is dict and binding.get('runtime_profile')==PROFILE and binding.get('version')=='2026.9' and
      binding.get('source_commit')=='1f394eaebc2f46a83d26971388628707802f8602' and
      binding.get('freqtradebot_sha256')=='74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294' and
      binding.get('source_readonly_required') is True,'original_read_binding_profile')
 need(type(binding.get('launch_checks')) is dict and binding['launch_checks'] and
      type(binding.get('expected_loaded')) is dict,'original_read_binding_required')
 e=binding['expected_loaded'];layout=binding.get('layout')
 need(type(layout) is dict and same_path(layout.get('python_exe'),e.get('executable')),'original_ready_executable')
 candidate=PureWindowsPath(binding.get('candidate_path',''))
 need(candidate.is_absolute() and candidate.drive.upper()=='D:' and '..' not in candidate.parts,'D_candidate')
 need(same_path(e.get('executable'),str(candidate/'.venv/Scripts/python.exe')) and
      same_path(e.get('prefix'),str(candidate/'.venv')) and
      same_path(e.get('module_path'),str(candidate/'repo/freqtrade/__init__.py')) and
      same_path(e.get('client_path'),str(candidate/'repo/ft_client/freqtrade_client/__init__.py')),'original_ready_layout')
 need(not same_path(e.get('base_prefix'),e['prefix']),'original_venv_base')
 version=e.get('python');need(type(version) is list and len(version)==3 and all(type(v) is int for v in version) and tuple(version[:2])>=(3,11),'original_ready_python')
 need(all(e.get(k)=='2026.9' for k in ('version','module_version','client_version')),'original_ready_versions')
 cwd=binding.get('cwd');need(type(cwd) is str and PureWindowsPath(cwd).is_absolute() and
      PureWindowsPath(cwd).drive.upper()=='D:' and '..' not in PureWindowsPath(cwd).parts,'original_D_workspace')
 checks=dict(binding['launch_checks']);need(len(checks)<=128 and all(type(k) is str and len(k)<=1024 and type(v) is str and re.fullmatch('[0-9a-f]{64}',v) for k,v in checks.items()),'fixed_launch_checks')
 for path in (layout['python_exe'],str(candidate/'.venv/pyvenv.cfg'),str(candidate/'state.json')):
  need(any(same_path(p,path) for p in checks),'missing_original_launch_object')
 manifest=authenticated_package_manifest
 need(type(manifest) is dict and type(manifest.get('files')) is list,'authenticated_package_manifest')
 root=Path(__file__).resolve().parent
 for leaf,pin in PINS.items():
  relative=RELATIVE+'/'+leaf;rows=[v for v in manifest['files'] if type(v) is dict and v.get('path')==relative]
  need(len(rows)==1 and rows[0].get('sha256')==pin,'manifest_private_verifier_pin')
  path=root/RELATIVE/leaf;physical_read(path,pin);checks[str(path)]=pin
 bootstrap=root/'FT9_PURE_BOOTSTRAP.source.txt';body=physical_read(bootstrap,BOOTSTRAP_SHA).decode('utf-8')
 rows=[v for v in manifest['files'] if type(v) is dict and v.get('path')=='FT9_PURE_BOOTSTRAP.source.txt']
 need(len(rows)==1 and rows[0].get('sha256')==BOOTSTRAP_SHA,'manifest_bootstrap_pin')
 checks[str(bootstrap)]=BOOTSTRAP_SHA
 entry=root/RELATIVE/'qf_ft9_verifier_entry_r2.py'
 payload=dict(checks=checks,loaded=dict(e),cwd=cwd,verifier_entry=str(entry))
 raw=json.dumps(payload,sort_keys=True,separators=(',',':'),allow_nan=False)
 need(len(raw.encode('utf-8'))<=32768,'bootstrap_payload_bound')
 return dict(schema='FT9_fixed_pure_verifier_command_r3',mode=MODE,
             argv=[layout['python_exe'],'-I','-B','-S','-c',body,raw,MODE],cwd=cwd,
             stdin_max_bytes=12*1024*1024,stdout_max_bytes=2*1024*1024,
             executable_from_original_READY=True,package_source_fixed=True,
             Job_or_claim_or_resource_qualified=False,execution_eligible=False)
