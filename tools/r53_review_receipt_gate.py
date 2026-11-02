"""R53 engineering review receipt gate, not platform authentication/anti-bypass.

Only this checker, independently frozen and pinned by the caller, may extract
Main's retained native read-only Claude stream. Never commit the full stream.
"""
import argparse,ast,datetime,hashlib,json,os,re,stat,subprocess,sys
from pathlib import Path,PurePosixPath

SCHEMA='qf.r53.native-review-subject.v1'
SCHEMA_V2='qf.r53.native-review-subject.v2'
FORMAT_V2='full-after-git-unified-v2'
TIER_POLICY='r55-tiers-a-v1'
LEGACY_V2_EXTRACTOR='fceea0be10ed9e4b084a41103bc7dfa975fac04c62995e8452f23cbd2c296aaa'
# Only this already trusted v1 extractor is retained, not a receipt-supplied pin.
# Source: 9dc8de33b7e277fdf49ec00366102054e0084387, independently frozen.
LEGACY_V1_EXTRACTOR='acacf9fda42dd9aa3562f3409d47cd3151ad9a3cf3767b9b8d27719137e48733'
NAMES=('INPUT_SOURCES.json','process.json','native-init.json','native-result-meta.json','final.md','review-receipt.json')
MODELS={'ordinary':('claude-sonnet-5-5','medium'),'high':('claude-opus-5-5','high')}
REQUIRED_DEPENDENCIES={'AGENTS.md','SOP.md','ROLES_SCOREBOARD.md','PIPELINE.md'}
LEGACY_REQUIRED_DEPENDENCIES=REQUIRED_DEPENDENCIES|{'docs/ENTRY_SOURCE_INDEX.json'}
HIGH_EXACT={'AGENTS.md','CLAUDE.md','SOP.md','ROLES_SCOREBOARD.md','PIPELINE.md',
 'tools/validate_current_entry.py','tools/check_repository_budget.py','tools/build_engineering_delivery.py',
 'docs/HANDOFF.md','docs/OPERATING_BOUNDARIES.md','docs/CURRENT_STATE.md','docs/REBUILD.md','tests/test_pipeline_diagram.py'}
HIGH_PREFIX=('.github/','executor/','producer/','core/','adapters/','runtime/',
 'deploy/','governance/','tools/','docs/sop/','docs/ops/','tests/test_r53_',
 'tests/test_status_v1','tests/test_r40_','tests/test_repository_budget','tests/test_r44_')
class Refused(ValueError):pass
def need(ok,why):
 if not ok:raise Refused(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()
def decode(b):
 def pairs(rows):
  out={}
  for k,v in rows:
   need(k not in out,'DUPLICATE_JSON_KEY');out[k]=v
  return out
 return json.loads(b.decode(),object_pairs_hook=pairs,parse_constant=lambda v:(_ for _ in ()).throw(Refused('NONFINITE_JSON')))
def read(p,limit=1048576):
 p=Path(p);a=p.lstat();need(stat.S_ISREG(a.st_mode)and a.st_nlink==1 and 0<=a.st_size<=limit,'REGULAR_SINGLE_BOUNDED_INPUT')
 fd=os.open(str(p),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb')as f:
  b=f.read(limit+1);z=os.fstat(f.fileno())
 need(len(b)==a.st_size and(a.st_dev,a.st_ino,a.st_mtime_ns,a.st_ctime_ns)==(z.st_dev,z.st_ino,z.st_mtime_ns,z.st_ctime_ns),'INPUT_CHANGED')
 return b
def write_new(p,b):
 fd=os.open(str(p),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,'wb')as f:f.write(b);f.flush();os.fsync(f.fileno())
def safe(p):return isinstance(p,str)and p and not p.startswith('/')and all(x not in ('','.','..')for x in p.split('/'))and not any(x in p for x in ('\x00','\r','\n'))
def git_environment():
 return dict(os.environ,GIT_OPTIONAL_LOCKS='0',GIT_NO_REPLACE_OBJECTS='1',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
def git(repo,*args):
 r=subprocess.run(['git','--no-replace-objects','-c','core.fsmonitor=false','-C',str(repo),*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,env=git_environment())
 need(r.returncode==0,'GIT_READ_FAILED');return r.stdout
def commit(repo,ref):
 need(ref=='HEAD'or re.fullmatch('[0-9a-f]{40}',ref)is not None,'COMMIT_LITERAL_REQUIRED')
 x=git(repo,'rev-parse','--verify',ref+'^{commit}').decode().strip();need(re.fullmatch('[0-9a-f]{40}',x)is not None,'COMMIT');return x
def proof_paths(directory):
 need(safe(directory)and re.fullmatch('docs/reviews/r53/[a-z0-9][a-z0-9-]{7,63}',directory)is not None,'FIXED_PROOF_DIRECTORY')
 return {directory+'/'+n for n in NAMES}
def tree(repo,ref,excluded):
 raw=git(repo,'ls-tree','-rz','--full-tree',ref);rows={}
 for item in raw.split(b'\0'):
  if not item:continue
  meta,name=item.split(b'\t',1);mode,kind,oid=meta.decode().split();name=name.decode()
  need(safe(name),'TREE_PATH');need(kind=='blob'and mode in ('100644','100755','120000'),'UNSUPPORTED_GIT_OBJECT')
  if name in excluded:continue
  rows[name]={'mode':mode,'git_blob':oid}
 need(len(rows)<=20000,'TRACKED_FILE_COUNT_CAP')
 # One persistent cat-file process; hash every tracked blob, including unchanged configs.
 proc=subprocess.Popen(['git','--no-replace-objects','-c','core.fsmonitor=false','-C',str(repo),'cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=git_environment())
 try:
  total=0
  for name in sorted(rows):
   proc.stdin.write((rows[name]['git_blob']+'\n').encode());proc.stdin.flush()
   header=proc.stdout.readline(256).decode().strip().split();need(len(header)==3 and header[0]==rows[name]['git_blob']and header[1]=='blob','GIT_BLOB_HEADER')
   n=int(header[2]);need(0<=n<=33554432,'BLOB_SIZE_CAP');total+=n;need(total<=1073741824,'TREE_BYTES_CAP')
   h=hashlib.sha256();identity=hashlib.sha1(('blob '+str(n)+'\x00').encode());left=n
   while left:
    b=proc.stdout.read(min(left,1048576));need(bool(b),'GIT_BLOB_TRUNCATED');left-=len(b);h.update(b);identity.update(b)
   need(identity.hexdigest()==rows[name]['git_blob'],'GIT_BLOB_IDENTITY_MISMATCH')
   need(proc.stdout.read(1)==b'\n','GIT_BLOB_TRAILER');rows[name].update(bytes=n,sha256=h.hexdigest())
  proc.stdin.close();need(proc.wait(timeout=5)==0,'GIT_CATFILE_EXIT')
 finally:
  if proc.poll()is None:proc.kill();proc.wait(timeout=5)
  proc.stdout.close();proc.stderr.close()
 return rows
def tree_pin(rows):return {'sha256':sha(canon(rows)),'files':len(rows)}
def changes(a,b):return {p:{'before':a.get(p),'after':b.get(p)}for p in sorted(set(a)|set(b))if a.get(p)!=b.get(p)}
POINTER_PATH='docs/ops/r53-review-pointer.json'
def risk_for(changed,requested,pointer_after=None,receipt_dir=None):
 need(requested in MODELS,'RISK')
 # The exact canonical pointer alone may be low risk. It remains in tree/delta.
 row=changed.get(POINTER_PATH);after=row.get('after')if isinstance(row,dict)else None
 pointer_ok=(isinstance(receipt_dir,str)and re.fullmatch('docs/reviews/r53/[a-z0-9][a-z0-9-]{7,63}',receipt_dir)is not None
  and isinstance(pointer_after,bytes)and pointer_after==canon({'receipt_dir':receipt_dir})
  and isinstance(after,dict)and after.get('mode')=='100644'and after.get('bytes')==len(pointer_after)and after.get('sha256')==sha(pointer_after))
 return'high'if requested=='high'or any((p in HIGH_EXACT or p.startswith(HIGH_PREFIX))and not(p==POINTER_PATH and pointer_ok)for p in changed)else'ordinary'
def subject_format(m):
 need('tier_policy'not in m or(m.get('tier_policy')==TIER_POLICY and m.get('schema')==SCHEMA_V2),'TIER_POLICY_OR_FORMAT')
 if m.get('schema')==SCHEMA:
  need('render_format'not in m,'MANIFEST_SCHEMA');return 'v1'
 need(m.get('schema')==SCHEMA_V2 and m.get('render_format')==FORMAT_V2,'MANIFEST_SCHEMA');return 'v2'
def snapshot(repo,base,reviewed,directory,risk,dependencies=(),artifacts=None,render_format='v1',review_tiers=False):
 need(render_format in ('v1','v2'),'RENDER_FORMAT');need(type(review_tiers)is bool and(not review_tiers or render_format=='v2'),'REVIEW_TIERS_REQUIRE_V2')
 base=commit(repo,base);reviewed=commit(repo,reviewed);excluded=proof_paths(directory)
 git(repo,'merge-base','--is-ancestor',base,reviewed)
 a=tree(repo,base,excluded);b=tree(repo,reviewed,excluded);delta=changes(a,b)
 need(bool(delta),'EMPTY_SOURCE_REVIEW');dependencies=set(dependencies)|{p for p in(REQUIRED_DEPENDENCIES if review_tiers else LEGACY_REQUIRED_DEPENDENCIES)if p in b};need(all(safe(p)and p in b for p in dependencies),'DEPENDENCY_NOT_IN_TRACKED_TREE')
 pointer_after=git(repo,'show','--no-textconv',reviewed+':'+POINTER_PATH)if POINTER_PATH in delta and delta[POINTER_PATH]['after']is not None else None
 out={'schema':SCHEMA if render_format=='v1'else SCHEMA_V2,'base_commit':base,'reviewed_commit':reviewed,'receipt_dir':directory,'risk':risk_for(delta,risk,pointer_after,directory),'base_tree':tree_pin(a),'source_tree':tree_pin(b),'changes':delta,'dependencies':{p:b[p]for p in sorted(set(dependencies))},'artifact_entries':artifacts or{},'scope':'all tracked files including unchanged configuration; exact six receipt files alone excluded'}
 if render_format=='v2':out['render_format']=FORMAT_V2
 if review_tiers:out.update(tier_policy=TIER_POLICY,risk=max((risk,classify_changes(repo,base,reviewed,delta)['risk']),key=TIER_RANK.get))
 return out
def check_source(repo,m,head):
 fmt=subject_format(m);excluded=proof_paths(m['receipt_dir']);head=commit(repo,head)
 need(commit(repo,'HEAD')==head,'CHECKED_OUT_HEAD_MISMATCH')
 git(repo,'merge-base','--is-ancestor',m['reviewed_commit'],head)
 wanted=snapshot(repo,m['base_commit'],m['reviewed_commit'],m['receipt_dir'],m['risk'],m['dependencies'],m['artifact_entries'],fmt,review_tiers=('tier_policy'in m))
 need(wanted==m,'SUBJECT_MANIFEST_MISMATCH')
 current=tree(repo,head,excluded);need(tree_pin(current)==m['source_tree'],'LATE_SOURCE_OR_CONFIG_MODIFICATION')
 need(changes(tree(repo,m['base_commit'],excluded),current)==m['changes'],'FULL_BASE_TO_HEAD_DIFF_MISMATCH')
 # Index flags must not hide changed working bytes from Git diff.
 flags=git(repo,'ls-files','-v','-z').split(b'\0')
 need(all(not row or(row[:1].isupper()and row[:1]!=b'S')for row in flags),'HIDDEN_INDEX_WORKTREE_FLAGS')
 # Tracked dirty bytes cannot be published under a clean HEAD review.
 dirty=git(repo,'diff','--no-ext-diff','--no-textconv','--name-only','-z','HEAD','--').split(b'\0')
 need(all(not x or x.decode()in excluded for x in dirty),'DIRTY_TRACKED_SOURCE')
 untracked=git(repo,'ls-files','--others','--exclude-standard','-z').split(b'\0')
 need(all(not x or x.decode()in excluded for x in untracked),'UNTRACKED_SOURCE')
 return head

def rendered_input_v1(repo,m):
 # Full changed before/after source and declared/current rule dependencies, framed
 # by path+side+hash. The retained private prompt must contain these exact bytes.
 out=b'R53_REVIEW_SUBJECT\n'+canon(m)
 wanted={}
 for path,row in m['changes'].items():
  for side in ('before','after'):
   if row[side]is not None:wanted[(path,side)]=row[side]
 for path,pin in m['dependencies'].items():wanted[(path,'after')]=pin
 for (path,side),pin in sorted(wanted.items()):
  ref=m['base_commit']if side=='before'else m['reviewed_commit']
  body=git(repo,'show','--no-textconv',ref+':'+path)
  need(len(body)==pin['bytes']and sha(body)==pin['sha256'],'REVIEW_PACKET_SOURCE_BYTES')
  try:body.decode('utf-8')
  except UnicodeDecodeError:raise Refused('BINARY_CHANGED_SOURCE_NEEDS_SEPARATE_REVIEW_CONTRACT')
  need(re.search(br'(?m)^<<<',body)is None,'SOURCE_FRAME_DELIMITER_IN_BODY')
  frame=('\n<<<SOURCE '+side+' '+path+' '+pin['sha256']+' mode='+pin['mode']+'>>>\n').encode()
  out+=frame+body+b'\n<<<END SOURCE>>>\n'
 need(len(out)<=16777216,'REVIEW_PACKET_BYTES_CAP');return out

def full_unified_diff(repo,m,path):
 # Data-only Git operation: never apply a patch or invoke a diff/textconv driver.
 env=git_environment();env.update(LC_ALL='C',GIT_ATTR_NOSYSTEM='1')
 for key in ('GIT_EXTERNAL_DIFF','GIT_DIFF_OPTS'):env.pop(key,None)
 argv=['git','--no-replace-objects','--literal-pathspecs','-C',str(repo),
  '-c','core.fsmonitor=false','-c','core.quotePath=true','-c','core.attributesFile='+os.devnull,
  '-c','diff.suppressBlankEmpty=false','diff','--no-ext-diff','--no-textconv','--no-color',
  '--full-index','--no-renames','--no-relative','--text','--diff-algorithm=myers',
  '--no-indent-heuristic','--unified=3','--inter-hunk-context=0','--src-prefix=a/','--dst-prefix=b/',
  '--output-indicator-new=+','--output-indicator-old=-','--output-indicator-context= ',
  m['base_commit'],m['reviewed_commit'],'--',path]
 r=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,env=env)
 need(r.returncode==0 and bool(r.stdout),'COMPLETE_GIT_UNIFIED_DIFF_REQUIRED')
 # Optional function labels depend on local userdiff regexes. Hunk coordinates
 # and every context/added/deleted byte stay intact; no patch is interpreted.
 return re.sub(br'(?m)^(@@ -[0-9]+(?:,[0-9]+)? \+[0-9]+(?:,[0-9]+)? @@)[^\n]*',br'\1',r.stdout)
def rendered_input_v2(repo,m):
 out=b'R53_REVIEW_SUBJECT_V2\n'+canon(m);after={}
 for path,row in sorted(m['changes'].items()):
  for side,pin in row.items():
   if pin is None:continue
   body=git(repo,'show','--no-textconv',(m['base_commit']if side=='before'else m['reviewed_commit'])+':'+path)
   need(len(body)==pin['bytes']and sha(body)==pin['sha256'],'REVIEW_PACKET_SOURCE_BYTES')
   try:body.decode('utf-8')
   except UnicodeDecodeError:raise Refused('BINARY_CHANGED_SOURCE_NEEDS_SEPARATE_REVIEW_CONTRACT')
   need(b'\0'not in body,'BINARY_CHANGED_SOURCE_NEEDS_SEPARATE_REVIEW_CONTRACT')
   need(re.search(br'(?m)^<<<',body)is None,'SOURCE_FRAME_DELIMITER_IN_BODY')
   if side=='after':after[path]=(pin,body)
 for path,pin in sorted(m['dependencies'].items()):
  body=git(repo,'show','--no-textconv',m['reviewed_commit']+':'+path)
  need(len(body)==pin['bytes']and sha(body)==pin['sha256'],'REVIEW_PACKET_SOURCE_BYTES')
  try:body.decode('utf-8')
  except UnicodeDecodeError:raise Refused('BINARY_CHANGED_SOURCE_NEEDS_SEPARATE_REVIEW_CONTRACT')
  need(b'\0'not in body,'BINARY_CHANGED_SOURCE_NEEDS_SEPARATE_REVIEW_CONTRACT')
  need(re.search(br'(?m)^<<<',body)is None,'SOURCE_FRAME_DELIMITER_IN_BODY');after[path]=(pin,body)
 for path,(pin,body)in sorted(after.items()):
  out+=('\n<<<SOURCE after '+path+' '+pin['sha256']+' mode='+pin['mode']+'>>>\n').encode()+body+b'\n<<<END SOURCE>>>\n'
 for path,row in sorted(m['changes'].items()):
  out+=b'\n<<<GIT_DIFF '+canon({'path':path,**row}).rstrip(b'\n')+b'>>>\n'+full_unified_diff(repo,m,path)+b'<<<END GIT_DIFF>>>\n'
 need(len(out)<=200000,'OWNER_PROMPT_BYTE_LIMIT');return out
def rendered_input(repo,m):
 return rendered_input_v1(repo,m)if subject_format(m)=='v1'else rendered_input_v2(repo,m)
def private_prompt_check(repo,m,p,pb,reason):
 if subject_format(m)=='v2':need(len(pb)<=200000,'OWNER_PROMPT_BYTE_LIMIT')
 need(sha(pb)==p.get('stdin_sha256')and rendered_input(repo,m)in pb,reason)

def verdict(text,subject_sha):
 need(len(text.encode())>=200 and len(text.split())>=25,'RAW_FINAL_TOO_SHORT_NOT_REVIEW')
 lines=[x.strip()for x in text.splitlines()if x.strip()]
 need(bool(lines)and re.fullmatch(r'#{0,3}\s*Verdict:\s*\*{0,2}GO\*{0,2}',lines[0])is not None,'NATIVE_FINAL_NOT_UNCONDITIONAL_GO')
 need(re.findall(r'(?m)^INPUT_SOURCES\.json SHA256: ([0-9a-f]{64})\s*$',text)==[subject_sha],'FINAL_SUBJECT_BINDING')
 need(re.findall(r'(?m)^Blockers: ([0-9]+)\s*$',text)==['0'],'BLOCKERS_NOT_ZERO')
 need(lines[-2:]==['INPUT_SOURCES.json SHA256: '+subject_sha,'Blockers: 0'],'FINAL_REQUIRED_TAIL')
def flag(argv,name):
 vals=[]
 for i,x in enumerate(argv):
  if x==name:need(i+1<len(argv),'CLI_FLAG_VALUE');vals.append(argv[i+1])
  elif x.startswith(name+'='):vals.append(x.split('=',1)[1])
 need(len(vals)==1,'EXACT_CLI_FLAG_'+name);return vals[0]
def fixed_cli(model,effort):
 return ['--safe-mode','--restricted','--tools','','--strict-mcp-config',
  '--setting-sources','','--no-chrome','--disable-slash-commands',
  '--no-session-persistence','--permission-mode','dontAsk','--permission-prompts','none',
  '--model',model,'--effort',effort,'--output-format','stream-json','--verbose','--include-hook-events','-p']
def checked_argv(argv,model,effort,init):
 need(all(len(x.encode())<=128 for x in argv),'CLI_ARGUMENT_BYTES')
 if argv[:2]==['/usr/bin/sandbox-exec','-f']:
  need(len(argv)>4 and isinstance(init.get('cwd'),str)and argv[2]==init['cwd']+'/sandbox-profile.sb','FIXED_SANDBOX_PROFILE_ARGUMENT')
  argv=argv[3:]
 need(argv[:1]in(['claude'],['/Users/macmini/.local/bin/claude'])and argv[1:]==fixed_cli(model,effort),'CLI_ARGV_NOT_FIXED_READONLY_STDIN')
PROCESS_KEYS={'capture_kind','exit_code','session_id','argv','input_manifest_sha256','stdin_sha256',
 'fast_mode_disabled','api_fallback','credential_copies','auth_status_snapshot',
 'private_stream_sha256','private_stream_bytes','final_sha256','init_sha256','result_meta_sha256',
 'started_utc','finished_utc','source_unchanged','timeout_seconds','reviewed_commit','requested_model','requested_effort',
 'sandbox_profile_sha256'}
def sandbox_profile_check(p,i,actual=False):
 wrapped=p.get('argv',[])[:2]==['/usr/bin/sandbox-exec','-f']
 if not wrapped:
  need('sandbox_profile_sha256'not in p,'SANDBOX_HASH_WITHOUT_PROFILE');return
 need(re.fullmatch('[0-9a-f]{64}',str(p.get('sandbox_profile_sha256','')))is not None,'SANDBOX_PROFILE_HASH_REQUIRED')
 # CI validates the retained hash/argv; only extraction and local release have
 # the private profile. Never add its contents or a seventh Git proof file.
 if actual:
  need(p['argv'][2]==i.get('cwd','')+'/sandbox-profile.sb','FIXED_SANDBOX_PROFILE_ARGUMENT')
  need(sha(read(p['argv'][2],32768))==p['sandbox_profile_sha256'],'SANDBOX_PROFILE_BYTES_CHANGED')
def metadata_only(value):
 if isinstance(value,dict):
  for key,item in value.items():
   need(not ((key in ('content','messages','thinking','thinking_text')and bool(item))or('thinking'in key.lower()and isinstance(item,str)and bool(item))),'THINKING_OR_MESSAGE_BODY_IN_MACHINE_METADATA')
   metadata_only(item)
 elif isinstance(value,list):
  for item in value:metadata_only(item)

INIT_KEYS=set('type subtype session_id model tools mcp_servers permissionMode apiKeySource per_turn_effort_active fast_mode_state additional_directories agents analytics_disabled capabilities claude_code_version cwd fast_mode_disabled_reason original_cwd output_style plugins product_feedback_disabled skills slash_commands uuid view_mode'.split())
RESULT_KEYS=set('type subtype session_id is_error terminal_reason stop_reason modelUsage fast_mode_state permission_denials api_error_status duration_api_ms duration_ms fast_mode_disabled_reason first_content_frame_ms num_turns queued_turn_count result_index safety_stops subagent_stats time_to_request_ms total_cost_usd ttft_ms ttft_stream_ms usage uuid'.split())
MODEL_USAGE_KEYS=set('cacheCreationInputTokens cacheReadInputTokens canonicalModel contextWindow costBasis costUSD inputTokens maxOutputTokens outputTokens provider thinkingTokens webSearchRequests'.split())
USAGE_KEYS=set('cache_creation cache_creation_input_tokens cache_read_input_tokens fallback_credit inference_geo input_tokens iterations output_tokens output_tokens_details server_tool_use service_tier speed'.split())
NESTED_KEYS={
 ('plugins','*'):set('name path source'.split()),
 ('usage',):USAGE_KEYS,
 ('usage','cache_creation'):set('ephemeral_1h_input_tokens ephemeral_5m_input_tokens'.split()),
 ('usage','output_tokens_details'):{'thinking_tokens'},
 ('usage','server_tool_use'):set('web_fetch_requests web_search_requests'.split()),
 ('usage','iterations','*'):set('cache_creation cache_creation_input_tokens cache_read_input_tokens input_tokens output_tokens type'.split()),
 ('usage','iterations','*','cache_creation'):set('ephemeral_1h_input_tokens ephemeral_5m_input_tokens'.split()),
 ('subagent_stats',):set('by_type completed failed killed max_depth refused requested spawned spawned_by_subagents started_in_background'.split()),
 ('subagent_stats','requested'):set('background foreground unset'.split()),
 ('subagent_stats','killed'):set('parent system user'.split()),
 ('subagent_stats','refused'):set('budget concurrency_limit depth_limit'.split()),
 ('subagent_stats','by_type'):set(),
}
def native_metadata(value,kind):
 need(isinstance(value,dict)and set(value)<=(INIT_KEYS if kind=='init'else RESULT_KEYS),'NATIVE_METADATA_UNKNOWN_FIELD')
 def walk(v,path):
  if isinstance(v,dict):
   if path==('modelUsage',):allowed=set(x[0]for x in MODELS.values())
   elif len(path)==2 and path[0]=='modelUsage':allowed=MODEL_USAGE_KEYS
   else:allowed=NESTED_KEYS.get(path,set())
   need(set(v)<=allowed,'NATIVE_METADATA_UNKNOWN_NESTED_FIELD')
   for key,item in v.items():walk(item,path+(key,))
  elif isinstance(v,list):
   for item in v:walk(item,path+('*',))
  elif isinstance(v,str):
   need(re.search(r'[A-Za-z0-9_.+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|-----BEGIN[^\n]*PRIVATE KEY|sk-ant-[A-Za-z0-9_-]{12,}',v)is None,'NATIVE_METADATA_PII_OR_SECRET')
 for key,item in value.items():walk(item,(key,))

AUTH_KEYS=('loggedIn','authMethod','apiProvider','subscriptionType')
def auth_reference(raw):
 a=decode(raw)
 need(isinstance(a,dict),'AUTH_STATUS_SNAPSHOT_OBJECT')
 # CLI 2.1.308 auth status does not emit apiKeySource. Preserve its raw hash;
 # the native init independently must report no API key. Never invent a field.
 need(a.get('apiKeySource')in(None,'none'),'SUBSCRIPTION_FIRSTPARTY_AUTH_STATUS')
 ref={'source':'claude auth status','sha256':sha(raw)}
 for k in AUTH_KEYS:need(k in a,'AUTH_STATUS_REQUIRED_FIELD');ref[k]=a[k]
 auth_check(ref);return ref
def auth_check(ref):
 need(isinstance(ref,dict)and set(ref)==set(AUTH_KEYS)|{'source','sha256'},'AUTH_STATUS_REFERENCE_SCHEMA')
 need(ref['source']=='claude auth status'and re.fullmatch('[0-9a-f]{64}',str(ref['sha256']))is not None,'AUTH_STATUS_REFERENCE_SOURCE_HASH')
 need(ref['loggedIn']is True and ref['authMethod']=='claude.ai'and ref['apiProvider']=='firstParty'and ref['subscriptionType']in('pro','max','team','enterprise'),'SUBSCRIPTION_FIRSTPARTY_AUTH_STATUS')

def native(m,p,i,r,text,subject_sha):
 metadata_only(i);metadata_only(r);native_metadata(i,'init');native_metadata(r,'result')
 model,effort=MODELS[m['risk']]
 need(set(p)<=PROCESS_KEYS,'PROCESS_PRIVATE_OR_UNKNOWN_FIELD')
 if 'tier_policy'in m:need(m.get('tier_policy')==TIER_POLICY and p.get('source_unchanged')is True and p.get('reviewed_commit')==m['reviewed_commit'],'TIERS_CAPTURE_SOURCE_BINDING')
 need(p.get('capture_kind')=='main-native-claude-readonly-stream-v1'and p.get('exit_code')==0,'NATIVE_PROCESS_RECEIPT')
 need(p.get('input_manifest_sha256')==subject_sha,'PROCESS_SUBJECT_BINDING')
 need(p.get('fast_mode_disabled')is True and p.get('api_fallback')is False and p.get('credential_copies')is False,'PROCESS_FAST_API_CREDENTIAL_POLICY')
 auth_check(p.get('auth_status_snapshot'))
 need(isinstance(p.get('argv'),list)and all(isinstance(x,str)for x in p['argv']),'ARGV')
 need(flag(p['argv'],'--model')==model and flag(p['argv'],'--effort')==effort,'MODEL_OR_EFFORT_REQUEST')
 checked_argv(p['argv'],model,effort,i)
 sandbox_profile_check(p,i)
 for k in ('started_utc','finished_utc'):
  if k in p:need(isinstance(p[k],str)and len(p[k])<=40 and datetime.datetime.fromisoformat(p[k].replace('Z','+00:00')).utcoffset()is not None,'PROCESS_TIME')
 if 'requested_model'in p:need(p['requested_model']==model,'PROCESS_REQUESTED_MODEL')
 if 'requested_effort'in p:need(p['requested_effort']==effort,'PROCESS_REQUESTED_EFFORT')
 if 'reviewed_commit'in p:need(p['reviewed_commit']==m['reviewed_commit'],'PROCESS_REVIEWED_COMMIT')
 if 'source_unchanged'in p:need(p['source_unchanged']is True,'PROCESS_SOURCE_CHANGED')
 if 'timeout_seconds'in p:need(type(p['timeout_seconds'])is int and 0<p['timeout_seconds']<=1200,'PROCESS_TIMEOUT')
 need(i.get('type')=='system'and i.get('subtype')=='init'and i.get('model')==model,'NATIVE_INIT_MODEL')
 need(i.get('tools')==[]and i.get('mcp_servers')==[]and i.get('permissionMode')=='dontAsk'and 'apiKeySource'in i and i.get('apiKeySource')in(None,'none')and i.get('per_turn_effort_active')is True,'READONLY_NATIVE_INIT')
 need(i.get('fast_mode_state')=='off'and r.get('fast_mode_state')=='off','NATIVE_FAST_MODE_NOT_OFF')
 need(r.get('type')=='result'and r.get('subtype')=='success'and r.get('is_error')is False and r.get('terminal_reason')=='completed'and r.get('stop_reason')=='end_turn','NATIVE_RESULT_SUCCESS')
 need(i.get('session_id')==r.get('session_id')==p.get('session_id')and bool(i.get('session_id')),'SESSION_BINDING')
 usage=r.get('modelUsage')
 need(isinstance(usage,dict)and set(usage)=={model}and r.get('permission_denials')==[],'NATIVE_RESULT_MODEL_OR_DENIAL')
 need(all(isinstance(row,dict)and row.get('provider')=='firstParty'and row.get('canonicalModel')==model for row in usage.values()),'NATIVE_RESULT_FIRSTPARTY_CANONICAL_MODEL')
 need(p.get('final_sha256')==sha(text.encode())and p.get('init_sha256')==sha(canon(i))and p.get('result_meta_sha256')==sha(canon(r)),'NATIVE_EXTRACTION_HASHES')
 for k in ('private_stream_sha256','stdin_sha256'):
  need(re.fullmatch('[0-9a-f]{64}',str(p.get(k,'')))is not None,'PRIVATE_CAPTURE_HASH')
 verdict(text,subject_sha)
def artifact_check(entries,root):
 need(isinstance(entries,dict)and all(safe(p)for p in entries),'ARTIFACT_PATHS')
 if not entries:need(root is None,'UNDECLARED_ARTIFACT_ROOT');return
 need(root is not None,'ARTIFACT_BYTES_REQUIRED_IN_CI_AND_RELEASE');root=Path(root)
 actual={}
 for d,dirs,files in os.walk(str(root),followlinks=False):
  for n in dirs:need(not(Path(d)/n).is_symlink(),'ARTIFACT_SYMLINK_DIRECTORY')
  for n in files:
   path=Path(d)/n;b=read(path,33554432);actual[path.relative_to(root).as_posix()]={'bytes':len(b),'sha256':sha(b)}
 need(actual==entries,'CURRENT_ARTIFACT_EXACT_SET_OR_BYTES')
def self_pin(expected):need(re.fullmatch('[0-9a-f]{64}',expected)is not None and sha(read(Path(__file__),1048576))==expected,'EXTERNAL_FROZEN_CHECKER_PIN')
OWNER_TEST_POLICY_PATH='docs/ops/r55-owner-test-adoption.json'
OWNER_TEST_SOURCE_PATH='docs/ops/r55-owner-test-adoption-owner.md'
OWNER_TEST_SOURCE_SHA='710225a91d50aad765ed4163fff1a579c7a252765d1a43194d868de68e86224e'
OWNER_TEST_REPOSITORY='aba415319ming/quant-fabric'
def owner_test_authorization(repo,head,expected_base,artifact_root=None):
 # Only the explicitly supplied external commit opts in. A PR's files cannot
 # turn this on; the target workflow obtains these values from repository vars.
 authorized=os.environ.get('R55_TEST_AUTHORIZED_HEAD','')
 if not authorized:return None
 need(re.fullmatch('[0-9a-f]{40}',authorized)is not None,'OWNER_TEST_EXTERNAL_HEAD_LITERAL')
 need(os.environ.get('BASE_REPOSITORY')==OWNER_TEST_REPOSITORY,'OWNER_TEST_REPOSITORY')
 need(os.environ.get('R55_TEST_OWNER_AUTHORIZATION_SHA256')==OWNER_TEST_SOURCE_SHA,'OWNER_TEST_EXTERNAL_AUTHORIZATION_HASH')
 need(isinstance(expected_base,str)and re.fullmatch('[0-9a-f]{40}',expected_base)is not None,'OWNER_TEST_EXPECTED_BASE_LITERAL')
 if os.environ.get('EXPECTED_BASE')is not None:need(os.environ['EXPECTED_BASE']==expected_base,'OWNER_TEST_EXTERNAL_BASE_MISMATCH')
 repo=Path(repo).resolve();head=commit(repo,head);base=commit(repo,expected_base)
 need(head==authorized and commit(repo,'HEAD')==head,'OWNER_TEST_EXACT_AUTHORIZED_HEAD')
 git(repo,'merge-base','--is-ancestor',base,head)
 flags=git(repo,'ls-files','-v','-z').split(b'\0')
 need(all(not row or(row[:1].isupper()and row[:1]!=b'S')for row in flags),'HIDDEN_INDEX_WORKTREE_FLAGS')
 need(not git(repo,'diff','--no-ext-diff','--no-textconv','--name-only','HEAD','--').strip(),'DIRTY_TRACKED_SOURCE')
 need(not git(repo,'ls-files','--others','--exclude-standard','-z'),'UNTRACKED_SOURCE')
 classification=classify_changes(repo,base,head)
 expected={'schema':'qf.r55.owner-test-adoption.v1','repository':OWNER_TEST_REPOSITORY,
  'scope':'TEST','live_enabled':False,'owner_source':OWNER_TEST_SOURCE_PATH,
  'owner_sha256':OWNER_TEST_SOURCE_SHA,'claude_review':'DEFERRED_REQUIRED'}
 for path,maximum in ((OWNER_TEST_POLICY_PATH,4096),(OWNER_TEST_SOURCE_PATH,50000)):
  row=git(repo,'ls-tree','-z',head,'--',path).split(b'\0')
  need(len(row)==2 and row[0].startswith(b'100644 blob '),'OWNER_TEST_TRACKED_REGULAR_SOURCE')
  raw=git(repo,'show','--no-textconv',head+':'+path)
  need(read(repo/path,maximum)==raw,'OWNER_TEST_SOURCE_WORKTREE_BINDING')
  if path==OWNER_TEST_POLICY_PATH:
   value=decode(raw);need(value==expected and raw==canon(expected),'OWNER_TEST_FIXED_TEST_POLICY')
  else:need(sha(raw)==OWNER_TEST_SOURCE_SHA,'OWNER_TEST_ORIGINAL_SOURCE_HASH')
 # This exception concerns the Claude receipt only. It cannot silently replace
 # artifact_check: fixed node manifests and actual LIVE OFF still need readback.
 need(artifact_root is None,'OWNER_TEST_ARTIFACT_REQUIRES_SEPARATE_FIXED_MANIFEST_CHECK')
 return {'state':'OWNER_AUTHORIZED_TEST_PENDING_CLAUDE','head':head,'base':base,
  'repository':OWNER_TEST_REPOSITORY,'scope':'TEST','declared_live_enabled':False,
  'owner_authorization_sha256':OWNER_TEST_SOURCE_SHA,'review_debt':'PENDING_CLAUDE_REQUIRED',
  'model':None,'requested_effort':None,'artifact_verified':False,
  'actual_runtime_live_off_verified':False,'fixed_node_manifest_and_runtime_readback_required':True,
  'business_acceptance':False,'not_a_Claude_GO':True,'current_classification':classification}
def head_proof_bytes(repo,head,relative,directory):
 result={}
 for name in NAMES:
  path=relative+'/'+name;row=git(repo,'ls-tree','-z',head,'--',path).split(b'\0')
  need(len(row)==2 and bool(row[0]),'PROOF_NOT_TRACKED_IN_HEAD')
  meta,actual_path=row[0].split(b'\t',1);mode,kind,oid=meta.decode().split()
  need(actual_path.decode()==path and kind=='blob'and mode in('100644','100755'),'PROOF_NOT_REGULAR_HEAD_BLOB')
  cap=32768 if name.endswith('.md')else 50000
  size=int(git(repo,'cat-file','-s',oid).strip());need(0<=size<=cap,'SMALL_GIT_PROOF_FILE_CAP')
  body=git(repo,'show','--no-textconv',head+':'+path)
  need(len(body)==size and hashlib.sha1(('blob '+str(size)+'\x00').encode()+body).hexdigest()==oid,'PROOF_HEAD_BLOB_IDENTITY')
  need(read(directory/name,cap)==body,'PROOF_DIFFERS_FROM_HEAD')
  result[name]=body
 return result
def verify(repo,directory,expected,head='HEAD',artifact_root=None,expected_base=None,private_prompt=None,private_stream=None,private_auth_status=None):
 self_pin(expected);pending=owner_test_authorization(repo,head,expected_base,artifact_root)
 if pending is not None:return pending
 repo=Path(repo).resolve();d=Path(directory);d=d if d.is_absolute()else repo/d
 rel=d.relative_to(repo).as_posix();proof_paths(rel)
 for parent in [d]+list(d.parents):
  if parent==repo:break
  need(not parent.is_symlink(),'PROOF_SYMLINK_PARENT')
 need({x.name for x in d.iterdir()}==set(NAMES),'EXACT_SMALL_PROOF_SET')
 for name in NAMES:need((d/name).lstat().st_size<=(32768 if name.endswith('.md')else 50000),'SMALL_GIT_PROOF_FILE_CAP')
 head=commit(repo,head);proof=head_proof_bytes(repo,head,rel,d)
 raw=proof['INPUT_SOURCES.json'];m=decode(raw);need(raw==canon(m)and m.get('receipt_dir')==rel,'CANONICAL_MANIFEST_AND_DIRECTORY');h=sha(raw)
 p=decode(proof['process.json']);i=decode(proof['native-init.json']);r=decode(proof['native-result-meta.json']);text=proof['final.md'].decode()
 need(expected_base is not None and m['base_commit']==commit(repo,expected_base),'EXTERNAL_EXPECTED_BASE_REQUIRED_OR_MISMATCH')
 native(m,p,i,r,text,h);receipt=decode(proof['review-receipt.json'])
 wanted={'schema':'qf.r53.native-review-receipt.v1','subject_sha256':h,'files':{n:sha(proof[n])for n in NAMES if n!='review-receipt.json'},'extractor_sha256':expected,'review_only_not_deploy_permission':True}
 legacy=dict(wanted,extractor_sha256=LEGACY_V1_EXTRACTOR);legacy_v2=dict(wanted,extractor_sha256=LEGACY_V2_EXTRACTOR)
 need(receipt==wanted or('tier_policy'not in m and((subject_format(m)=='v1'and receipt==legacy)or(subject_format(m)=='v2'and receipt==legacy_v2))),'RECEIPT_FILE_BINDING_OR_EXTRACTOR_PIN');head=check_source(repo,m,head);artifact_check(m['artifact_entries'],artifact_root)
 private_checked=False
 if private_prompt is not None or private_stream is not None or private_auth_status is not None:
  need(private_prompt is not None and private_stream is not None and private_auth_status is not None,'ALL_PRIVATE_INPUTS_REQUIRED')
  sandbox_profile_check(p,i,actual=True)
  need(auth_reference(read(private_auth_status,65536))==p['auth_status_snapshot'],'RELEASE_PRIVATE_AUTH_STATUS_HASH_OR_FIELDS')
  pb=read(private_prompt,16777216);sb=read(private_stream,67108864)
  private_prompt_check(repo,m,p,pb,'RELEASE_PRIVATE_PROMPT_FRAMES')
  need(sha(sb)==p['private_stream_sha256'],'RELEASE_PRIVATE_STREAM_HASH')
  ev=[decode(x)for x in sb.splitlines()if x.strip()];ii=[x for x in ev if x.get('type')=='system'and x.get('subtype')=='init'];rr=[x for x in ev if x.get('type')=='result']
  need(len(ii)==len(rr)==1 and ev[-1]is rr[0],'RELEASE_NATIVE_EVENTS')
  rm=dict(rr[0]);rt=rm.pop('result');need(ii[0]==i and rm==r and rt==text,'RELEASE_RAW_NATIVE_READBACK')
  private_checked=True
 return {'state':'REVIEW_RECEIPT_AND_CURRENT_SCOPE_VERIFIED','scope':'engineering gate, not platform authenticity/anti-bypass','head':head,'subject_sha256':h,'model':MODELS[m['risk']][0],'requested_effort':MODELS[m['risk']][1],'effective_effort_platform_attested':False,'artifact_verified':bool(m['artifact_entries']),'private_prompt_and_stream_verified_here':private_checked,'private_sandbox_profile_verified_here':private_checked and p['argv'][:2]==['/usr/bin/sandbox-exec','-f']}
def extract(repo,manifest,process,prompt,stream,dest,expected,auth_status=None):
 self_pin(expected);raw=read(manifest);m=decode(raw);need(raw==canon(m),'CANONICAL_MANIFEST');h=sha(raw)
 check_source(repo,m,'HEAD');p=decode(read(process));pb=read(prompt,16777216);sb=read(stream,67108864)
 need(len(pb)<=200000,'OWNER_PROMPT_BYTE_LIMIT')
 need(auth_status is not None,'PRIVATE_AUTH_STATUS_REQUIRED');need(auth_reference(read(auth_status,65536))==p.get('auth_status_snapshot'),'PRIVATE_AUTH_STATUS_HASH_OR_FIELDS')
 private_prompt_check(repo,m,p,pb,'ACTUAL_PROMPT_MANIFEST_BINDING')
 events=[decode(x)for x in sb.splitlines()if x.strip()];ii=[x for x in events if x.get('type')=='system'and x.get('subtype')=='init'];rr=[x for x in events if x.get('type')=='result']
 need(len(ii)==len(rr)==1 and events[-1]is rr[0],'ONE_NATIVE_INIT_AND_TERMINAL_FINAL')
 i=ii[0];r=dict(rr[0]);text=r.pop('result');need(isinstance(text,str),'RAW_FINAL_TEXT')
 p=dict(p,private_stream_sha256=sha(sb),private_stream_bytes=len(sb),final_sha256=sha(text.encode()),init_sha256=sha(canon(i)),result_meta_sha256=sha(canon(r)))
 native(m,p,i,r,text,h);sandbox_profile_check(p,i,actual=True);d=Path(dest);d.mkdir(mode=0o700,parents=True,exist_ok=False)
 data={'INPUT_SOURCES.json':raw,'process.json':canon(p),'native-init.json':canon(i),'native-result-meta.json':canon(r),'final.md':text.encode()}
 need(all(len(b)<=(32768 if n.endswith('.md')else 50000)for n,b in data.items()),'SMALL_GIT_PROOF_FILE_CAP')
 for n,b in data.items():write_new(d/n,b)
 receipt={'schema':'qf.r53.native-review-receipt.v1','subject_sha256':h,'files':{n:sha(b)for n,b in data.items()},'extractor_sha256':expected,'review_only_not_deploy_permission':True};write_new(d/'review-receipt.json',canon(receipt))
 return {'state':'EXTRACTED_NATIVE_FINAL_ONLY_FULL_STREAM_REMAINS_PRIVATE','subject_sha256':h,'output':str(d)}
# A classifies actual deltas; it does not reuse candidates or load remote proof.
TIER_RANK={'ci_only':0,'ordinary':1,'high':2}
TIER_RULES={'AGENTS.md','CLAUDE.md','SOP.md','ROLES_SCOREBOARD.md','PIPELINE.md',
 'docs/HANDOFF.md','docs/OPERATING_BOUNDARIES.md','docs/REBUILD.md',
 'docs/CURRENT_STATE.md','docs/ENGINEERING_CORE.md','docs/VERSION_RELATIONSHIP.md','docs/HISTORY.md'}
TIER_MEDIUM=('docs/rules/','docs/sop/','docs/ops/')
TIER_MEDIUM_PY={'core/producer/historical_research_v1.py','core/producer/throughput.py',
 'core/dashboard/board.py','core/dashboard/view_contract.py',
 'tools/validate_current_entry.py','tools/check_repository_budget.py'}
TIER_HIGH_TOOLS=('tools/r53_review_','tools/build_','tools/mini_launch','tools/root_')
TIER_PROTECTED_PREFIXES=('.github/','executor/','producer/','core/','adapters/','runtime/','deploy/','governance/','tools/','docs/reviews/','docs/archive/','tests/fixtures/','tests/source_fixtures/')+TIER_MEDIUM

# This exact human-readable index has no runtime/deployment consumer. Other
# release JSON (including report/build specs) stays high; this is not a folder
# exemption, artifact authorization, adoption receipt or evidence validator.
FACTUAL_RELEASE_INDEX='docs/RELEASES/index.json'
def factual_release_index(raw):
 need(type(raw)is bytes and len(raw)<=16384 and not raw.startswith(b'\xef\xbb\xbf'),'FACTUAL_RELEASE_INDEX_SCHEMA')
 value=decode(raw)
 def check(ok):need(ok,'FACTUAL_RELEASE_INDEX_SCHEMA')
 def text(v):return type(v)is str and bool(v.strip())and not re.search(r'[\x00-\x1f\x7f]',v)
 def literal(v,pattern):return type(v)is str and re.fullmatch(pattern,v)is not None
 def event(v):
  prefix='/var/lib/quant-fabric-r51-engineering/events/'
  return(type(v)is str and v.startswith(prefix)and safe(v[len(prefix):])
   and re.fullmatch(r'[A-Za-z0-9._/-]+\.json',v[len(prefix):])is not None)
 def index_url(v):return literal(v,r'https://github\.com/aba415319ming/quant-fabric/blob/[0-9a-f]{40}/docs/RELEASES/index\.json')
 def identity(row):
  check(all(text(row.get(p))for p in('role','release')))
  check(literal(row['release'],r'[a-z0-9][a-z0-9._-]*'))
  check(literal(row.get('source_commit'),r'[0-9a-f]{40}'))
 def timestamp(v):
  check(type(v)is str)
  try:parsed=datetime.datetime.fromisoformat(v.replace('Z','+00:00'))
  except ValueError:raise Refused('FACTUAL_RELEASE_INDEX_SCHEMA')
  check(parsed.tzinfo is not None and parsed.utcoffset()is not None)
 root={'schema','historical_source_index','previous_adopted_release_index','releases','scope'}
 check(type(value)is dict and root<=set(value)<=root|{'prepared_not_adopted'})
 check(value['schema']=='qf.release-source-index.v1'and text(value['scope']))
 history=value['historical_source_index']
 check(type(history)is dict and set(history)=={'includes','scope','url'})
 check(type(history['includes'])is list and bool(history['includes'])and all(literal(x,r'[A-Za-z0-9][A-Za-z0-9._-]*')for x in history['includes']))
 check(text(history['scope'])and index_url(history['url'])and index_url(value['previous_adopted_release_index']))
 check(type(value['releases'])is list and bool(value['releases']))
 revisions={'adoption_ledger_revision','adoption_verified_ledger_revision','adoption_authority_revision'}
 required={'role','release','source_commit','adoption_event'}
 optional=revisions|{'freqtrade_version','platform','manifest_digest','adoption_observed_at','scope'}
 for row in value['releases']:
  check(type(row)is dict and required<=set(row)<=required|optional);identity(row)
  check(event(row['adoption_event']))
  present=revisions&set(row);check(len(present)<=1)
  check(bool(present)or'adoption_observed_at'in row)
  for name in present:check(type(row[name])is int and row[name]>0)
  if 'freqtrade_version'in row:check(literal(row['freqtrade_version'],r'[0-9]{4}\.[0-9]{1,2}'))
  if 'platform'in row:check(row['platform']in('linux/arm64','linux/amd64'))
  if 'manifest_digest'in row:check(literal(row['manifest_digest'],r'sha256:[0-9a-f]{64}'))
  if 'adoption_observed_at'in row:timestamp(row['adoption_observed_at'])
  if 'scope'in row:check(text(row['scope']))
 prepared=value.get('prepared_not_adopted',[]);check(type(prepared)is list)
 for row in prepared:
  check(type(row)is dict and set(row)=={'role','release','source_commit','state','prepare_event','prepare_ledger_revision','scope'});identity(row)
  check(row['state']=='SOURCE_STAGED_PAIRED_CONTROL_PREPARED_NOT_LOADED')
  check(event(row['prepare_event'])and type(row['prepare_ledger_revision'])is int and row['prepare_ledger_revision']>0 and text(row['scope']))
 return value

def legacy_pointer(raw):
 value=decode(raw);need(type(value)is dict and set(value)=={'receipt_dir'}and type(value['receipt_dir'])is str,'LEGACY_POINTER_SCHEMA');proof_paths(value['receipt_dir'])
 need(raw==canon(value),'CANONICAL_LEGACY_POINTER');return value['receipt_dir']

def path_tier(path):
 if path==POINTER_PATH:return 'ci_only'
 if any(path.casefold().startswith(p)and not path.startswith(p)for p in TIER_PROTECTED_PREFIXES):return 'high'
 parts=[p.casefold()for p in PurePosixPath(path).parts];name=parts[-1]
 if any(p in('.claude','.codex','.agents')for p in parts)or(name in('agents.md','agents.override.md','claude.md','claude.local.md','skill.md')and path not in('AGENTS.md','CLAUDE.md')):return 'high'
 if path not in TIER_RULES and path.casefold()in{p.casefold()for p in TIER_RULES}:return 'high'
 if re.fullmatch(r'(requirements|constraints).*\.txt',name)or name.endswith('.in')or(name.endswith('.txt')and any(p in('requirements','constraints')for p in parts[:-1])):return 'high'
 if path=='docs/DOCS_ENTRY_VALIDATION.json':return 'ci_only'
 if path in TIER_RULES or path in TIER_MEDIUM_PY or(path.startswith(TIER_MEDIUM)and path.endswith(('.md','.txt','.rst'))):return 'ordinary'
 if path.startswith(('.github/','executor/','producer/','core/','adapters/','runtime/','deploy/','governance/'))or path.startswith(TIER_HIGH_TOOLS):return 'high'
 if path.startswith(('docs/reviews/','docs/archive/','tests/fixtures/','tests/source_fixtures/')):return 'ci_only'if PurePosixPath(path).suffix.casefold()in('.json','.txt','.csv','.md','.rst')else'high'
 if path.endswith(('.md','.txt','.rst')):return 'ci_only'if path.startswith('docs/')or path in('README.md','README.txt','README.rst')else'ordinary'
 if path in('tests/test_r53_review_receipt_gate.py','tests/test_r53_review_workflow.py','tests/test_r53_review_render_v2.py'):return 'high'
 return 'high'

def unused_python_deletion(repo,head,path,row):
 # Only an ordinary source may seek this narrow declaration-only exemption.
 # Off-repo consumers are invisible; uncertain real-tree discovery fails closed.
 if path_tier(path)!='ordinary':return False
 if row['after']is not None or not path.endswith('.py')or row['before']['mode']!='100644':return False
 try:
  raw=git(repo,'show','--no-textconv',row['before']['git_blob']);nodes=ast.parse(raw).body
  if any(not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))and not(isinstance(n,ast.Expr)and isinstance(n.value,ast.Constant)and isinstance(n.value.value,str))for n in nodes):return False
  stem=Path(path).stem
  if len(stem)<4:return False
  names=git(repo,'ls-tree','-r','--name-only','-z',head).decode().split('\0')
  for name in names:
   if not name or name==path or name=='tools/r53_review_receipt_gate.py':continue
   text=git(repo,'show','--no-textconv',head+':'+name).decode('utf-8')
   if path in text or Path(path).name in text or re.search(r'(?<![A-Za-z0-9_])'+re.escape(stem)+r'(?![A-Za-z0-9_])',text):return False
   if name.endswith('.py'):
    if any(isinstance(n,(ast.Import,ast.ImportFrom,ast.Call,ast.Attribute))for n in ast.walk(ast.parse(text))):return False
   elif not name.endswith(('.md','.txt','.rst','.json','.csv','.toml','.ini','.lock')):return False
  return True
 except(SyntaxError,UnicodeError):return False

def casefold_paths(repo,head,delta):
 # New/changed paths are compared with every tracked head path, including
 # directory components. Git index fixtures cover collisions on casefold Macs.
 aliases={}
 for name in git(repo,'ls-tree','-r','--name-only','-z',head).decode().split('\0'):
  if not name:continue
  need(safe(name),'TREE_PATH')
  parts=name.split('/')
  for i in range(1,len(parts)+1):
   prefix='/'.join(parts[:i]);aliases.setdefault(prefix.casefold(),set()).add(prefix)
 for path,row in delta.items():
  if row['after']is None:continue
  parts=path.split('/')
  for i in range(1,len(parts)+1):need(len(aliases.get('/'.join(parts[:i]).casefold(),()))==1,'CASEFOLD_HEAD_PATH_COLLISION')

def classify_changes(repo,base,head,delta=None):
 base=commit(repo,base);head=commit(repo,head)
 if delta is None:delta=changes(tree(repo,base,set()),tree(repo,head,set()))
 casefold_paths(repo,head,delta)
 rows={}
 for path,row in delta.items():
  if path==POINTER_PATH and row['after']is not None:legacy_pointer(git(repo,'show','--no-textconv',head+':'+path))
  tier='high'if path==POINTER_PATH and row['after']is None else path_tier(path)
  if path==FACTUAL_RELEASE_INDEX:
   if row['after']is None:tier='high'
   else:
    # Reject unknown/behavior fields on either side, not merely the new name.
    for side,ref in(('before',base),('after',head)):
     if row[side]is not None:factual_release_index(git(repo,'show','--no-textconv',ref+':'+path))
    tier='ci_only'
  if path=='docs/DOCS_ENTRY_VALIDATION.json':
   if row['after']is None:tier='high'
   else:
    raw=git(repo,'show','--no-textconv',head+':'+path);v=decode(raw)
    need(type(v)is dict and set(v)=={'schema','files_count','files_sha256'}and v.get('schema')=='qf.current-entry-pin-index.v1'and type(v.get('files_count'))is int and v['files_count']>0 and re.fullmatch('[0-9a-f]{64}',str(v.get('files_sha256','')))is not None and raw==canon(v),'DERIVED_ENTRY_PIN_SCHEMA')
    # This data is recomputed by entry CI, never authority for source or release.
  if tier=='ci_only'and row['before']is not None and path not in(POINTER_PATH,'docs/DOCS_ENTRY_VALIDATION.json'):
   archived=any(q.startswith('docs/archive/')and x['before']is None and x['after']==row['before']for q,x in delta.items())
   if path.startswith(('docs/reviews/','docs/archive/','tests/fixtures/','tests/source_fixtures/')):tier='high'
   elif row['after']is None and archived:pass
   elif row['after']is None:tier='ordinary'
  if any(pin is not None and pin['mode']!='100644'for pin in row.values()):tier='high'
  if tier=='ci_only'and row['after']is not None:
   body=git(repo,'show','--no-textconv',head+':'+path)
   try:body.decode('utf-8')
   except UnicodeError:tier='high'
   if b'\0'in body:tier='high'
  if tier=='ordinary'and unused_python_deletion(repo,head,path,row):tier='ci_only'
  rows[path]=tier
 return {'risk':max(rows.values(),key=TIER_RANK.get)if rows else'ci_only','paths':rows,'ci_only_is_not_deployment_or_business_permission':True}

def verify_tiers(repo,expected,head,expected_base,artifact_root=None):
 self_pin(expected);pending=owner_test_authorization(repo,head,expected_base,artifact_root)
 if pending is not None:return pending
 need(expected_base is not None,'EXTERNAL_EXPECTED_BASE_REQUIRED');repo=Path(repo).resolve();head=commit(repo,head);base=commit(repo,expected_base)
 need(commit(repo,'HEAD')==head,'CHECKED_OUT_HEAD_MISMATCH');git(repo,'merge-base','--is-ancestor',base,head)
 flags=git(repo,'ls-files','-v','-z').split(b'\0');need(all(not x or(x[:1].isupper()and x[:1]!=b'S')for x in flags),'HIDDEN_INDEX_WORKTREE_FLAGS')
 need(not git(repo,'diff','--no-ext-diff','--no-textconv','--name-only','HEAD','--').strip(),'DIRTY_TRACKED_SOURCE');need(not git(repo,'ls-files','--others','--exclude-standard','-z'),'UNTRACKED_SOURCE')
 classification=classify_changes(repo,base,head)
 if classification['risk']=='ci_only':
  need(artifact_root is None,'CI_ONLY_NOT_ARTIFACT_ADOPTION');return dict(classification,state='CI_ONLY_VERIFIED',head=head,base=base,model=None,requested_effort=None,native_review_required=False)
 directory=legacy_pointer(read(repo/POINTER_PATH,4096))
 raw=git(repo,'show','--no-textconv',head+':'+directory+'/INPUT_SOURCES.json');m=decode(raw);need(type(m)is dict,'MANIFEST_SCHEMA');subject_format(m)
 need('tier_policy'in m,'NEW_CI_REQUIRES_TIER_MARKER')
 result=verify(repo,directory,expected,head,artifact_root=artifact_root,expected_base=base)
 need(result['model']in tuple(x[0]for x in MODELS.values()),'REVIEW_MODEL');actual='high'if result['model']==MODELS['high'][0]else'ordinary'
 need(TIER_RANK[actual]>=TIER_RANK[classification['risk']],'CURRENT_TIER_REVIEW_TOO_LOW');return dict(result,current_classification=classification)

def main():
 a=argparse.ArgumentParser();a.add_argument('mode',choices=['snapshot','render','extract','verify','verify-release','verify-tiers']);a.add_argument('--repo',required=True);a.add_argument('--base');a.add_argument('--head',default='HEAD');a.add_argument('--receipt-dir');a.add_argument('--risk',choices=MODELS,default='ordinary');a.add_argument('--dependency',action='append',default=[]);a.add_argument('--manifest');a.add_argument('--process');a.add_argument('--prompt');a.add_argument('--stream');a.add_argument('--output');a.add_argument('--trusted-checker-sha256');a.add_argument('--artifact-root');a.add_argument('--artifact-index');a.add_argument('--expected-base');a.add_argument('--auth-status')
 a.add_argument('--render-format',choices=('v1','v2'));a.add_argument('--review-tiers',action='store_true')
 x=a.parse_args()
 if x.mode=='snapshot':
  need(x.base and x.receipt_dir and x.output,'SNAPSHOT_ARGS');arts=decode(read(x.artifact_index))if x.artifact_index else{};v=snapshot(x.repo,x.base,x.head,x.receipt_dir,x.risk,x.dependency,arts,x.render_format or 'v1',review_tiers=x.review_tiers);write_new(x.output,canon(v));print(sha(canon(v)));return
 need(x.render_format is None and not x.review_tiers,'RENDER_FORMAT_SELECTED_BY_SUBJECT')
 if x.mode=='render':
  need(x.manifest and x.output,'RENDER_ARGS');write_new(x.output,rendered_input(x.repo,decode(read(x.manifest))));return
 need(x.trusted_checker_sha256 is not None,'EXTERNAL_TRUST_PIN_REQUIRED')
 if x.mode=='verify-tiers':v=verify_tiers(x.repo,x.trusted_checker_sha256,x.head,x.expected_base,x.artifact_root)
 elif x.mode=='extract':v=extract(x.repo,x.manifest,x.process,x.prompt,x.stream,x.output,x.trusted_checker_sha256,x.auth_status)
 else:
  if x.mode=='verify-release':
   self_pin(x.trusted_checker_sha256);pending=owner_test_authorization(x.repo,x.head,x.expected_base,x.artifact_root)
   if pending is not None:print(json.dumps(pending,sort_keys=True));return
   need(x.prompt and x.stream and x.auth_status,'RELEASE_PRIVATE_INPUTS_REQUIRED')
  v=verify(x.repo,x.receipt_dir,x.trusted_checker_sha256,x.head,x.artifact_root,x.expected_base,x.prompt if x.mode=='verify-release'else None,x.stream if x.mode=='verify-release'else None,x.auth_status if x.mode=='verify-release'else None)
 print(json.dumps(v,sort_keys=True))
if __name__=='__main__':
 try:main()
 except(Refused,OSError,ValueError,KeyError,TypeError,RecursionError,MemoryError,subprocess.SubprocessError)as e:print(json.dumps({'state':'REFUSED','reason':str(e)}));sys.exit(2)
