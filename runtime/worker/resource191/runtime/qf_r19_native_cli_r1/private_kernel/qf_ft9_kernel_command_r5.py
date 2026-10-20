"""ONE original-READY kernel command. No command/path/environment task input."""
import hashlib,json,os,re,stat,subprocess
from pathlib import Path,PureWindowsPath

MODE='typed-FT9-finite-backtesting-memory-r5'
PROFILE='freqtrade-2026.9-staged-v1'
INDEX_SHA='ddbcd43069298d4e74ac49499e1f1121c84c194b370b20308c3c4f37f4037913'
ENTRY_SHA='63ae3429781a137a64ddb5347b555339130df5673657f8af38dbbc05fbd1ca93'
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
