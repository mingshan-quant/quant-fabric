import ast, hashlib, json, os, re
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
BASE=Path(".codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1")
CANDIDATE=BASE/'finite-migration-r10'
paths={'generator':CANDIDATE/'receiver-compat/regenerate.py','prefreeze':CANDIDATE/'prepare_review.py','prospective':CANDIDATE/'prospective_probe.py'}
data={key:p.read_bytes() for key,p in paths.items()}
trees={key:ast.parse(value) for key,value in data.items()}
for key,value in data.items(): print('SOURCE_SHA256',key,hashlib.sha256(value).hexdigest())
class VPath(PurePosixPath):
 def resolve(self): return VPath('/symlink-target') if str(self) in links else self
 def exists(self): return False
 def is_file(self): return str(self) not in missing
 def is_symlink(self): return str(self) in links
missing=set();links=set()
gen=trees['generator'];plan=next(n for n in gen.body if isinstance(n,ast.FunctionDef) and n.name=='plan')
funcs=[n for n in gen.body if isinstance(n,ast.FunctionDef) and n.name in {'require','sha','encoded','source_bytes','emit_patch'}]
funcs += [n for n in plan.body if isinstance(n,ast.FunctionDef) and n.name in {'put','render'}]
ns={'Path':VPath,'HERE':VPath('/generator'),'hashlib':hashlib,'json':json,'re':re,'outputs':{},'ns':VPath('04_reports/fixture/receiver-compat'),'substitutions':{}}
templates={}
ns['raw']=lambda p:templates[str(p)]
exec(compile(ast.Module(body=funcs,type_ignores=[]),'selected_generator_ast','exec'),ns)
rendered=[]
for trailing in ('','\n','\n\n\n'):
 templates['/generator/templates/helper.py.in']=('value = 21'+trailing).encode()
 ns['outputs'].clear();ref=ns['render']('helper.py'); output=ns['outputs']['helper.py']
 assert output==b'value = 21\n' and ref['sha256']==hashlib.sha256(output).hexdigest()
 patch=ns['emit_patch'](ns['outputs'],VPath('/generator/new-output'))
 emitted='\n'.join(line[1:] for line in patch.splitlines() if line.startswith('+'))+'\n'
 assert emitted.encode()==output
 rendered.append(output)
print('PASS generator zero/one/multiple trailing LF -> exact one LF, hash and emitted patch bytes agree')
for source in (b'value = __UNRESOLVED_TOKEN__\n',b'value = (\n'):
 templates['/generator/templates/helper.py.in']=source;ns['outputs'].clear()
 try: ns['render']('helper.py');raise AssertionError('invalid template accepted')
 except (ValueError,SyntaxError): assert not ns['outputs']
print('PASS unresolved and syntactically invalid templates reject before artifact publication')
original='value = "line\\ninside"\n\n\n'
normalized=original.rstrip('\n')+'\n'
assert ast.dump(ast.parse(original))==ast.dump(ast.parse(normalized))
print('PASS normalization preserves embedded newline string semantics')
closure=next(n for n in trees['prefreeze'].body if isinstance(n,ast.FunctionDef) and n.name=='verify_generated_closure')
root=VPath('/opt/quant-fabric')
relative=VPath('04_reports/fixture/finite-migration-r10/receiver-compat')
compatibility=root/relative
artifact_ref={'path':str(relative/'prepare_native_intake21.py'),'sha256':'a'*64}
hash_calls=[]
cn={'sha':lambda p:hash_calls.append(str(p)) or 'a'*64}
exec(compile(ast.Module(body=[closure],type_ignores=[]),'selected_prefreeze_ast','exec'),cn)
check=cn['verify_generated_closure']
check(root,compatibility,{'artifacts':{'prepare_native_intake21.py':artifact_ref}})
assert hash_calls==[str(root/artifact_ref['path'])]
print('PASS current closure joins ROOT to valid generated relative path and verifies artifact hash; earlier path mismatch cleared')
for label,ref in (
 ('mutated hash',dict(artifact_ref,sha256='b'*64)),
 ('wrong parent',dict(artifact_ref,path=str(relative.parent/'prepare_native_intake21.py'))),
 ('wrong basename',dict(artifact_ref,path=str(relative/'other.py'))),
 ('path traversal',dict(artifact_ref,path=str(relative/'..'/'receiver-compat'/'prepare_native_intake21.py')))):
 try:check(root,compatibility,{'artifacts':{'prepare_native_intake21.py':ref}});raise AssertionError('bad closure accepted')
 except ValueError:print('PASS generated closure rejects '+label)
links={str(root/artifact_ref['path'])}
try:check(root,compatibility,{'artifacts':{'prepare_native_intake21.py':artifact_ref}});raise AssertionError('symlink accepted')
except ValueError:print('PASS generated closure rejects symlink/nonphysical artifact')
links=set()
check(root,compatibility,{'artifacts':{}})
print('CONFIRMED_P2 empty artifacts map passes prefreeze closure; exact required eight-artifact set is not enforced here')
check(root,compatibility,{'artifacts':{'prepare_native_intake21.py':artifact_ref}})
print('CONFIRMED_P2 incomplete one-of-eight artifacts map also passes prefreeze closure; later accepted resolver has separate fixed-set guards')
child=next(n for n in trees['prospective'].body if isinstance(n,ast.FunctionDef) and n.name=='child')
class ReachedExec(Exception):pass
root=VPath('/fixture');ledger=str(root/'14_ledgers');wal=ledger+'/v8_canonical_core.sqlite3-wal';shm=ledger+'/v8_canonical_core.sqlite3-shm'
def exercise(missing_set=(),links_set=(),bad_mode=None):
 global missing,links
 missing=set(missing_set);links=set(links_set);calls=[];writable=set()
 def mount(*args):
  calls.append(args)
  if args[0]=='-o' and args[1].startswith('remount,bind,'):
   if args[1].endswith(',rw'):writable.add(args[2])
   else:writable.discard(args[2])
 def statvfs(p):
  ro=str(p) not in writable
  if str(p)==bad_mode:ro=not ro
  return SimpleNamespace(f_flag=os.ST_RDONLY if ro else 0)
 def execve(*args):raise ReachedExec()
 n={'os':SimpleNamespace(readlink=lambda p:'private-child',statvfs=statvfs,ST_RDONLY=os.ST_RDONLY,execve=execve,environ={}), 'mount':mount,'D':SimpleNamespace(ROOT=root,HERE=root/'candidate',OUT=root/'scope',sha=lambda b:'pin',raw=lambda p:b'{}')}
 exec(compile(ast.Module(body=[child],type_ignores=[]),'selected_prospective_ast','exec'),n)
 try:n['child']('parent',root/'registry');raise AssertionError('did not reach exec')
 except ReachedExec:return calls,writable
calls,writable=exercise();assert writable=={shm}
assert ('-o','remount,bind,ro',wal) in calls
assert not any(a[0]=='-o' and a[1]=='remount,bind,rw' and a[2]==ledger for a in calls)
print('PASS prospective simulated mounts: WAL RO, only SHM RW, no writable ledger directory')
for s in ('-wal','-shm'):
 try:exercise(missing_set={ledger+'/v8_canonical_core.sqlite3'+s});raise AssertionError('missing sidecar accepted')
 except ValueError:print('PASS missing '+s+' rejects before consumer exec')
try:exercise(links_set={wal});raise AssertionError('symlink accepted')
except ValueError:print('PASS nonphysical WAL rejects before consumer exec')
for path in (wal,shm,ledger,ledger+'/v8_canonical_core.sqlite3',ledger+'/tasks.jsonl',ledger+'/evidence_index.jsonl'):
 try:exercise(bad_mode=path);raise AssertionError('wrong mount mode accepted')
 except ValueError:print('PASS wrong mount mode rejects '+path.rsplit('/',1)[-1])
assert isinstance(trees['prospective'].body[7],ast.Import) or any(isinstance(n,ast.Import) and any(a.name=='deploy_accepted' for a in n.names) for n in trees['prospective'].body)
assert not any(isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='insert' for n in trees['prospective'].body)
print('PASS prospective imports same-folder deploy_accepted with no added sibling sys.path')
print('LIMITS AST-selected/in-memory probes only; no full generator/prepare/prospective execution, Linux mount, fixture repeat, SSH, provider, paid/native, signing, deployment or candidate writes.')

binding_path=CANDIDATE/'receiver-compat/receiver-binding.json'
if binding_path.exists():
 binding=json.loads(binding_path.read_bytes())
 expected=ast.literal_eval(next(n.value for n in trees['generator'].body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='ARTIFACTS' for t in n.targets)))
 assert set(binding['artifacts'])==set(expected)
 for name,ref in binding['artifacts'].items():
  assert ref['path']==str(PurePosixPath(binding['namespace'])/name)
  p=CANDIDATE/'receiver-compat'/name
  assert p.resolve()==p.absolute() and p.is_file() and not p.is_symlink()
  assert hashlib.sha256(p.read_bytes()).hexdigest()==ref['sha256'],name
  if name.endswith('.py'):compile(p.read_bytes(),str(p),'exec')
 print('PASS actual locally generated eight-artifact binding: exact set, namespace, physical files, hashes and Python compilation')
 print('GENERATED_BINDING_SHA256',hashlib.sha256(binding_path.read_bytes()).hexdigest())
else:print('GENERATED_BINDING_NOT_YET_LOCAL')
test_path=CANDIDATE/'test_generated_closure.py'
print('TEST_SOURCE_SHA256',hashlib.sha256(test_path.read_bytes()).hexdigest())
for key,path in paths.items():assert path.read_bytes()==data[key],'source changed during probes: '+key
print('PASS source hashes stable across this final probe execution')
