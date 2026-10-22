"""ONE original-READY kernel command. No command/path/environment task input."""
import hashlib,json,os,re,stat,subprocess
from pathlib import Path,PureWindowsPath

MODE='typed-FT9-finite-backtesting-memory-r5'
PROFILE='freqtrade-2026.9-staged-v1'
INDEX_SHA='16e0930db3620f2a76d9bfe394a1f5b0b32ea30f7b9aa2fb2ba3ec27bb047176'
ENTRY_SHA='c635c98e8e857f4a8529d373a23d181f3b42f29575cc5bdfc8e2f607057c1456'
BOOTSTRAP_SHA='a1f7c3bb0baf9b0dbfc1817f8f56e742d31eb66c9037de5d0fbe2d4f6fd334bb'

def need(ok,code):
 if not ok:raise ValueError('FT9_kernel_command:'+code)

def read(path,pin,limit=128*1024):
 need(path.is_absolute() and path.resolve(strict=True)==path,'PHYSICAL_SOURCE')
 for item in (path,*path.parents):
  s=item.lstat();need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'SOURCE_REPARSE')
 before=path.stat();shape=lambda v:(v.st_dev,v.st_ino,v.st_size,v.st_mtime_ns,v.st_ctime_ns,v.st_nlink)
 need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=limit,'SOURCE_SHAPE')
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
 with os.fdopen(fd,'rb') as f:
  need(shape(os.fstat(f.fileno()))==shape(before),'SOURCE_OPEN_CHANGED');raw=f.read(limit+1)
  need(shape(os.fstat(f.fileno()))==shape(before),'SOURCE_READ_CHANGED')
 need(len(raw)==before.st_size and shape(path.stat())==shape(before) and hashlib.sha256(raw).hexdigest()==pin,'SOURCE_IDENTITY')
 return raw

def command(original_binding):
 b=original_binding
 if type(b)is dict and b.get('execution_contract_version')=='r19_owned_worker_leaf_execution_contract_v2':
  return _owned_command(b)
 need(type(b) is dict and b.get('runtime_profile')==PROFILE and b.get('version')=='2026.9' and
      b.get('source_commit')=='1f394eaebc2f46a83d26971388628707802f8602' and
      b.get('freqtradebot_sha256')=='74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294' and
      b.get('source_readonly_required') is True,'ORIGINAL_READY_PROFILE')
 e=b.get('expected_loaded');layout=b.get('layout');candidate=PureWindowsPath(b.get('candidate_path',''))
 need(type(e) is dict and type(layout) is dict and candidate.is_absolute() and candidate.drive.upper()=='D:' and '..' not in candidate.parts,'ORIGINAL_LAYOUT')
 same=lambda a,c:type(a) is str and type(c) is str and PureWindowsPath(a)==PureWindowsPath(c)
 need(same(e.get('executable'),str(candidate/'.venv/Scripts/python.exe')) and same(layout.get('python_exe'),e['executable']) and
      same(e.get('prefix'),str(candidate/'.venv')) and not same(e.get('base_prefix'),e['prefix']) and
      same(e.get('module_path'),str(candidate/'repo/freqtrade/__init__.py')) and
      same(e.get('client_path'),str(candidate/'repo/ft_client/freqtrade_client/__init__.py')),'ORIGINAL_READY_PATHS')
 need(all(e.get(k)=='2026.9' for k in ('version','module_version','client_version')) and
      type(e.get('python')) is list and len(e['python'])==3 and all(type(n) is int for n in e['python']) and tuple(e['python'][:2])>=(3,11),'ORIGINAL_READY_VERSIONS')
 cwd=b.get('cwd');need(type(cwd) is str and PureWindowsPath(cwd).is_absolute() and PureWindowsPath(cwd).drive.upper()=='D:' and '..' not in PureWindowsPath(cwd).parts,'ORIGINAL_D_CWD')
 checks=b.get('launch_checks');need(type(checks) is dict and 0<len(checks)<=128 and
      all(type(k) is str and len(k)<=1024 and type(v) is str and re.fullmatch('[0-9a-f]{64}',v) for k,v in checks.items()),'ORIGINAL_LAUNCH_CHECKS')
 for required in (e['executable'],str(candidate/'.venv/pyvenv.cfg'),str(candidate/'state.json')):
  need(any(same(k,required) for k in checks),'ORIGINAL_LAUNCH_OBJECT_MISSING')
 checks=dict(checks);root=Path(__file__).resolve().parent
 index_path=root/'SOURCE_INDEX.json';index=json.loads(read(index_path,INDEX_SHA));checks[str(index_path)]=INDEX_SHA
 need(type(index) is dict and len(index)<=32,'PRIVATE_INDEX')
 for name,row in index.items():
  need(type(name) is str and type(row) is dict and set(row)=={'path','bytes','sha256'} and not Path(row['path']).is_absolute() and '..' not in Path(row['path']).parts,'PRIVATE_INDEX_MEMBER')
  path=root/row['path'];raw=read(path,row['sha256']);need(len(raw)==row['bytes'],'PRIVATE_SOURCE_SIZE');checks[str(path)]=row['sha256']
 entry=root/'qf_ft9_kernel_entry_r5.py';read(entry,ENTRY_SHA);checks[str(entry)]=ENTRY_SHA
 bootstrap=root/'FT9_KERNEL_BOOTSTRAP.source.txt';body=read(bootstrap,BOOTSTRAP_SHA).decode('utf-8');checks[str(bootstrap)]=BOOTSTRAP_SHA
 payload=json.dumps(dict(checks=checks,loaded=e,cwd=cwd,kernel_entry=str(entry),mode=MODE),sort_keys=True,separators=(',',':'),allow_nan=False)
 argv=[e['executable'],'-I','-B','-c',body,payload,MODE]
 need(len(payload.encode())<=32768 and len(subprocess.list2cmdline(argv).encode('utf-16-le'))//2+1<=32767,'WINDOWS_COMMAND_BOUND')
 return dict(schema='FT9_fixed_source_limited_kernel_command_r5',argv=argv,cwd=cwd,mode=MODE,
             stdin_max_bytes=1024*1024,stdout_max_bytes=9*1024*1024,Job_or_claim_qualified=False,
             source_readonly_means='ORIGINAL_INSTALLED_SOURCE_IDENTITY',OS_readonly_claimed=False,execution_eligible=False)

# Fixed Source literals are bound once offline before final modulefacts.
OWNED_COMMAND_BINDINGS={'BNB/USDT:USDT': {'execution_contract_version': 'r19_owned_worker_leaf_execution_contract_v2', 'runtime_profile': 'freqtrade-2026.9-staged-v1', 'version': '2026.9', 'candidate_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001', 'expected_loaded': {'executable': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe', 'prefix': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv', 'base_prefix': 'C:\\Users\\v1784\\AppData\\Roaming\\uv\\python\\cpython-3.11.15-windows-x86_64-none', 'python': [3, 11, 15], 'module_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\__init__.py', 'client_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\ft_client\\freqtrade_client\\__init__.py', 'version': '2026.9', 'module_version': '2026.9', 'client_version': '2026.9'}, 'launch_checks': {'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe': 'da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\__init__.py': '95845714fc8f4a97c0379e2d2980181e3aac0d81398b89ff134254fe69d5c817', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\persistence\\trade_model.py': '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\exchange\\exchange.py': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\optimize\\backtesting.py': '1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\freqtradebot.py': '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'}, 'cwd': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001', 'layout': {'python_exe': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe', 'user_data_path': 'D:\\quant-fabric\\freqtrade-runtime', 'data_path': 'D:\\quant-fabric\\freqtrade-runtime\\inputs', 'strategies_path': 'D:\\quant-fabric\\freqtrade-runtime\\strategies'}, 'task_id': 'ft9-first-real-research-20261018-r1-owned-v2-bnb-001', 'source_readonly_required': True, 'ready_sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}, 'BTC/USDT:USDT': {'execution_contract_version': 'r19_owned_worker_leaf_execution_contract_v2', 'runtime_profile': 'freqtrade-2026.9-staged-v1', 'version': '2026.9', 'candidate_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001', 'expected_loaded': {'executable': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe', 'prefix': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv', 'base_prefix': 'C:\\Users\\v1784\\AppData\\Roaming\\uv\\python\\cpython-3.11.15-windows-x86_64-none', 'python': [3, 11, 15], 'module_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\__init__.py', 'client_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\ft_client\\freqtrade_client\\__init__.py', 'version': '2026.9', 'module_version': '2026.9', 'client_version': '2026.9'}, 'launch_checks': {'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe': 'da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\__init__.py': '95845714fc8f4a97c0379e2d2980181e3aac0d81398b89ff134254fe69d5c817', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\persistence\\trade_model.py': '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\exchange\\exchange.py': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\optimize\\backtesting.py': '1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\freqtradebot.py': '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'}, 'cwd': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001', 'layout': {'python_exe': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe', 'user_data_path': 'D:\\quant-fabric\\freqtrade-runtime', 'data_path': 'D:\\quant-fabric\\freqtrade-runtime\\inputs', 'strategies_path': 'D:\\quant-fabric\\freqtrade-runtime\\strategies'}, 'task_id': 'ft9-first-real-research-20261018-r1-owned-v2-btc-001', 'source_readonly_required': True, 'ready_sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}, 'ETH/USDT:USDT': {'execution_contract_version': 'r19_owned_worker_leaf_execution_contract_v2', 'runtime_profile': 'freqtrade-2026.9-staged-v1', 'version': '2026.9', 'candidate_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001', 'expected_loaded': {'executable': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe', 'prefix': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv', 'base_prefix': 'C:\\Users\\v1784\\AppData\\Roaming\\uv\\python\\cpython-3.11.15-windows-x86_64-none', 'python': [3, 11, 15], 'module_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\__init__.py', 'client_path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\ft_client\\freqtrade_client\\__init__.py', 'version': '2026.9', 'module_version': '2026.9', 'client_version': '2026.9'}, 'launch_checks': {'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe': 'da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\__init__.py': '95845714fc8f4a97c0379e2d2980181e3aac0d81398b89ff134254fe69d5c817', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\persistence\\trade_model.py': '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\exchange\\exchange.py': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\optimize\\backtesting.py': '1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1', 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\freqtradebot.py': '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'}, 'cwd': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001', 'layout': {'python_exe': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe', 'user_data_path': 'D:\\quant-fabric\\freqtrade-runtime', 'data_path': 'D:\\quant-fabric\\freqtrade-runtime\\inputs', 'strategies_path': 'D:\\quant-fabric\\freqtrade-runtime\\strategies'}, 'task_id': 'ft9-first-real-research-20261018-r1-owned-v2-eth-001', 'source_readonly_required': True, 'ready_sha256': 'acb7d20f8516172a0e3c5ca7bbb876d54e8faa370c1dd12abdf6bd3925efddd1'}}

def _owned_command(binding):
 need(type(OWNED_COMMAND_BINDINGS)is dict and set(OWNED_COMMAND_BINDINGS)==
      {'BNB/USDT:USDT','BTC/USDT:USDT','ETH/USDT:USDT'},'OWNED_CLOSED_SOURCE_UNBOUND')
 encode=lambda v:json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
 need(any(type(v)is dict and encode(binding)==encode(v)for v in OWNED_COMMAND_BINDINGS.values()),
      'OWNED_EXACT_SOURCE_BINDING')
 e=binding['expected_loaded'];checks=dict(binding['launch_checks'])
 need(binding['runtime_profile']==PROFILE and binding['version']=='2026.9'and
      e['python']==[3,11,15]and all(e[k]=='2026.9'for k in('version','module_version','client_version'))and
      checks[e['executable']]=='da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6'and
      checks[e['module_path']]=='95845714fc8f4a97c0379e2d2980181e3aac0d81398b89ff134254fe69d5c817',
      'OWNED_FIXED_D_INTERPRETER_AND_LOADED_PROFILE')
 root=Path(__file__).resolve().parent
 index_path=root/'SOURCE_INDEX.json';index=json.loads(read(index_path,INDEX_SHA));checks[str(index_path)]=INDEX_SHA
 need(type(index)is dict and 0<len(index)<=32,'PRIVATE_INDEX')
 for name,row in index.items():
  need(type(name)is str and type(row)is dict and set(row)=={'path','bytes','sha256'}and
       not Path(row['path']).is_absolute()and '..'not in Path(row['path']).parts,'PRIVATE_INDEX_MEMBER')
  path=root/row['path'];raw=read(path,row['sha256']);need(len(raw)==row['bytes'],'PRIVATE_SOURCE_SIZE')
  checks[str(path)]=row['sha256']
 entry=root/'qf_ft9_kernel_entry_r5.py';read(entry,ENTRY_SHA);checks[str(entry)]=ENTRY_SHA
 bootstrap=root/'FT9_KERNEL_BOOTSTRAP.source.txt';body=read(bootstrap,BOOTSTRAP_SHA).decode('utf-8');checks[str(bootstrap)]=BOOTSTRAP_SHA
 payload=json.dumps(dict(checks=checks,loaded=e,cwd=binding['cwd'],kernel_entry=str(entry),mode=MODE),
                    sort_keys=True,separators=(',',':'),allow_nan=False)
 argv=[e['executable'],'-I','-B','-c',body,payload,MODE]
 need(len(payload.encode())<=32768 and len(subprocess.list2cmdline(argv).encode('utf-16-le'))//2+1<=32767,
      'WINDOWS_COMMAND_BOUND')
 return dict(schema='FT9_fixed_source_owned_leaf_kernel_command_v2',argv=argv,cwd=binding['cwd'],mode=MODE,
             stdin_max_bytes=1024*1024,stdout_max_bytes=9*1024*1024,Job_or_claim_qualified=False,
             source_readonly_means='FIXED_RELEVANT_SOURCE_HASH_AND_ACTUAL_LOADED_IDENTITY',
             OS_readonly_claimed=False,execution_eligible=False)
