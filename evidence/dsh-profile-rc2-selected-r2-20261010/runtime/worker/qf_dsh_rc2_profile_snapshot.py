"""Passive selected-profile projection. Never import Harness, YAML, CLI or plugins."""
from __future__ import annotations
import hashlib, json, ntpath, os, re, shutil, stat, sys
from pathlib import Path
# -I omits the script directory. Load only this pinned adjacent pure parser.
_RELAY_SHA='41aab56bb68e059c81a39e8c737bc40e703b4d99d205936fd9ae4c6f0519f8ca'
_relay_path=Path(__file__).with_name('qf_dsh_rc2_relay.py')
for _p in (_relay_path,*_relay_path.parents):
    _st=_p.lstat()
    if stat.S_ISLNK(_st.st_mode) or getattr(_st,'st_file_attributes',0)&0x400: raise ValueError('QF_RC2_RELAY_REPARSE')
if _relay_path.lstat().st_nlink!=1: raise ValueError('QF_RC2_RELAY_CUSTODY')
_relay_raw=_relay_path.read_bytes()
if hashlib.sha256(_relay_raw).hexdigest()!=_RELAY_SHA: raise ValueError('QF_RC2_RELAY_SOURCE_PIN')
_relay_scope={}
exec(compile(_relay_raw,str(_relay_path),'exec'),_relay_scope)
_routing_launcher_spec=_relay_scope['_routing_launcher_spec']
_routing_local_path=_relay_scope['_routing_local_path']

HOME_SHA='59adeaa6d8a3bf213574d9c660da55d1eb2eb6678ac915b435efce142dc6aed7'
LAUNCHER_SHA='c0b399a128f0bee7f5daa28b81b83ecdde9302f9fde8f000fcc4e992ca910404'
DELEGATE_SHA='cee5d416f179f482763e1d5b218de246f9652defb7b0bf67e3bd70d91566287f'
INSTALL=Path(r'D:\dsh\global\node_modules\@deepseek-ai\dsh')
PKG=re.compile(r'^(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*$')
VER=re.compile(r'^(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$')
SAFE=re.compile(r'^[A-Za-z0-9_@./:+-]{1,160}$')
APIS=('dsh-settings','dsh-agent-default-model','dsh-agent','dsh-agent-loop','dsh-llm','dsh-deepseek-llm-api-extensions','dsh-llm-deepseek-api-key')
def sha(b): return hashlib.sha256(b).hexdigest()
def need(ok,code):
    if not ok: raise ValueError('QF_RC2_'+code)
def strict_json(raw):
    def unique(pairs):
        out={}
        for k,v in pairs:
            need(k not in out,'JSON_DUPLICATE_KEY');out[k]=v
        return out
    def bad(_): raise ValueError('QF_RC2_JSON_NONFINITE')
    return json.loads(raw,object_pairs_hook=unique,parse_constant=bad)
def signature(s): return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)

class Reads:
    def __init__(self): self.rows=[];self.total=0;self.absent=[]
    def read(self,p,role,limit=524288):
        p=Path(p)
        need(p.is_absolute(),'ABSOLUTE_PATH')
        for x in (p,*p.parents):
            s=x.lstat();need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'REPARSE')
        before=p.lstat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size<=limit,'FILE_CUSTODY')
        need(len(self.rows)<64 and self.total+before.st_size<=2097152,'READ_BOUND')
        with p.open('rb') as f:
            need(signature(before)==signature(os.fstat(f.fileno())),'FILE_RACE')
            raw=f.read(limit+1);after=os.fstat(f.fileno())
        need(len(raw)<=limit and signature(before)==signature(after)==signature(p.lstat()),'FILE_RACE')
        self.total+=len(raw);self.rows.append((p,role,signature(after),sha(raw)))
        return raw
    def optional(self,p,role):
        try: return self.read(p,role)
        except FileNotFoundError:
            # Only true ENOENT is absent; reparse/unreadable never becomes absent.
            need(not Path(p).is_symlink(),'REPARSE');self.absent.append(Path(p));return None
    def final(self):
        fresh=Reads()
        for p,role,s,h in self.rows:
            need(sha(fresh.read(p,role))==h and signature(p.lstat())==s,'FINAL_DRIFT')
        for p in self.absent: need(not p.exists() and not p.is_symlink(),'ABSENCE_DRIFT')
    def public(self):
        return [{'role':role,'path_sha256':sha(str(p).encode()),'size_bytes':s[2],'sha256':h} for p,role,s,h in self.rows]

def select_home(environ,launcher,reader,*,home_sha=HOME_SHA,launcher_sha=LAUNCHER_SHA,delegate_sha=DELEGATE_SHA):
    """Same conditional-relay HOME semantics; no version gate, node invocation or fallback HOME."""
    launcher=_routing_local_path(launcher)
    raw=reader(launcher,'SELECTED_LAUNCHER',8192)
    need(sha(raw)==launcher_sha,'LAUNCHER_PIN')
    relay=_routing_launcher_spec(raw);need(relay['grammar']=='CONDITIONAL_HOME_DSH_RELAY_V1','CONDITIONAL_RELAY_REQUIRED')
    homes=[v for k,v in environ.items() if k.upper()=='DSH_HOME'];need(len(homes)<=1,'HOME_AMBIGUOUS')
    inherited=homes[0] if homes else ''
    home=_routing_local_path(inherited or relay['home_absolute']);need(sha(home.encode())==home_sha,'HOME_SELECTION_PIN')
    delegate=relay['delegate_absolute'];need(ntpath.normcase(delegate)!=ntpath.normcase(launcher),'RELAY_CYCLE')
    body=reader(delegate,'DELEGATE_LAUNCHER',8192);need(sha(body)==delegate_sha,'DELEGATE_PIN')
    leaf=_routing_launcher_spec(body);need(leaf['grammar']=='NPM_CMD_V1','DELEGATE_TEMPLATE')
    entry=ntpath.normpath(ntpath.join(ntpath.dirname(delegate),leaf['entry_relative']))
    need(ntpath.normcase(entry)==ntpath.normcase(str(INSTALL/'lib'/'bin.js').replace('/','\\')),'INSTALLATION_ENTRY')
    return home,{'basis':'INHERITED_DSH_HOME' if inherited else 'RELAY_DECLARED_DEFAULT','path_sha256':home_sha,
                 'launcher_sha256':sha(raw),'delegate_sha256':sha(body),'node_invoked':False,
                 'node_selection':'NOT_REVALIDATED_BY_STATIC_READER_USE_ORIGINAL_PARENT_CUSTODY'}

def patch_shape(raw):
    """Lexical projection, not YAML decoding, patch application or expression evaluation.
    Config subtrees are never projected. Unrecognized structure stays UNKNOWN.
    """
    text=raw.decode('utf-8');need(len(text.splitlines())<=8192,'PATCH_LINES')
    rows=[];current=None;indent=None;opaque=0;uncertain=False;config_indent=None
    for line in text.splitlines():
        if '\t' in line: uncertain=True;continue
        trimmed=line.strip()
        if not trimmed or trimmed.startswith('#'): continue
        n=len(line)-len(line.lstrip(' '))
        if config_indent is not None:
            if n>config_indent: continue
            config_indent=None
        if re.match(r'^config:',trimmed):
            config_indent=n
            if current is not None and n==indent+2:current['fields']['config']='PRESENT_VALUES_OMITTED'
            continue
        if re.match(r'^- id:\s*',trimmed):
            value=trimmed.split(':',1)[1].strip().strip("'\"")
            if SAFE.fullmatch(value):
                current={'id':value,'name':None,'fields':{}};rows.append(current);indent=n
            else: current=None;uncertain=True
            continue
        if current is None or n!=indent+2: continue
        m=re.fullmatch(r'(name|disabled|isolate|intercept|filter|inject|config|group):(?:\s+(.*))?',trimmed)
        if not m: continue
        k,v=m.group(1),m.group(2) or ''
        if k=='name':
            v=v.strip("'\"")
            if PKG.fullmatch(v) or re.fullmatch(r'@deepseek-ai/[a-z0-9._-]+/[a-z0-9._/-]+',v):current['name']=v
            else: current['fields'][k]='OPAQUE_UNSUPPORTED';uncertain=True
        elif k=='config':current['fields'][k]='PRESENT_VALUES_OMITTED'
        elif v in ('true','false'): current['fields'][k]=v=='true'
        elif v.startswith('!!js'):
            current['fields'][k]='UNEVALUATED_EXPRESSION';opaque+=1
        elif k=='inject' and v.startswith('[') and v.endswith(']'):
            names=[x.strip().strip("'\"") for x in v[1:-1].split(',') if x.strip()]
            current['fields'][k]=names if all(SAFE.fullmatch(x) for x in names) else 'OPAQUE_UNSUPPORTED'
        else:current['fields'][k]='PRESENT_UNRESOLVED';uncertain=True
    need(len(rows)<=256,'PATCH_ENTRY_BOUND')
    return {'basis':'STATIC_LEXICAL_NOT_COMPOSED','entries':rows,'unevaluated_flag_expressions':opaque,'unsupported_shapes':uncertain,
            'config_values_output':False,'effective_entries_qualified':False}

def exemptions(raw):
    if raw is None:return {'state':'ABSENT','accepted':{},'invalid_records':0}
    try:
        data=strict_json(raw);need(isinstance(data,dict) and len(data)<=64,'EXEMPTION_SHAPE')
    except (ValueError,UnicodeError):return {'state':'INVALID_AUTHORIZES_NOTHING','accepted':{},'invalid_records':1}
    good={};bad=0
    for k,v in data.items():
        name,sep,version=k.rpartition('@')
        if not (sep and PKG.fullmatch(name) and VER.fullmatch(version) and isinstance(v,list) and len(v)<=16 and all(isinstance(x,str) and VER.fullmatch(x) for x in v)):
            bad+=1;continue
        good[k]=v
    return {'state':'OBSERVED_NOT_GRANTED','accepted':good,'invalid_records':bad}

def peer_status(meta,ex,runtime):
    peers=meta.get('peerDependencies',{});need(isinstance(peers,dict),'PEER_SHAPE')
    relevant={k:v for k,v in peers.items() if k=='@deepseek-ai/dsh' or k.startswith('@deepseek-ai/dsh-')}
    need(all(PKG.fullmatch(k) and isinstance(v,str) and len(v)<=128 for k,v in relevant.items()),'PEER_SHAPE')
    unknown=any(v not in (runtime,'workspace:^','workspace:~','workspace:*') and not VER.fullmatch(v) for v in relevant.values())
    wrong=any(VER.fullmatch(v) and v!=runtime for v in relevant.values())
    exempt=runtime in ex['accepted'].get(meta['name']+'@'+meta['version'],[])
    return {'state':'UNKNOWN_SEMVER_RANGE' if unknown else 'INCOMPATIBLE_EXEMPTION_OBSERVED' if wrong and exempt else 'SKIPPED_EXACT_PEER_MISMATCH' if wrong else 'EXACT_PEERS_COMPATIBLE',
            'exemption_observed':exempt,'exemption_is_runtime_authorization':False}

def safe_manifest(raw,expected=None):
    m=strict_json(raw);need(isinstance(m,dict),'MANIFEST_SHAPE')
    if expected:
        need(m.get('name')==expected and isinstance(m.get('version'),str) and VER.fullmatch(m['version']),'PACKAGE_IDENTITY')
    return m

def collect(home,installation,worker_root,*,reads=None,late_check=lambda:None):
    """Fixture-capable pure seam. Production uses only hash-bound relay-selected home."""
    reads=reads or Reads();home=Path(home);installation=Path(installation);worker_root=Path(worker_root)
    global_root=installation.parents[2];profile=home/'profiles'/'headless'
    plan_raw=reads.read(Path(__file__).with_name('qf_dsh_rc2_source_plan.json'),'OWN_SOURCE_PLAN')
    need(sha(plan_raw)=='c312baf64d913c1ecdfe60f355681b6bee3149ed91c736ce9612b78289fb507c','SOURCE_PLAN_PIN')
    plan=safe_manifest(plan_raw)
    result={'schema':'qf_dsh_rc2_selected_profile_public_v1','status':'HELD','files':[],
      'bundles':[],'bundle_sources':[],'api_sources':[],'skippedBundles':{'state':'NOT_RUNTIME_EVALUATED','items':[]},
      'profile_qualified':False,'wire_qualified':False,'paid_authorized':False,'model_calls':0,'cli_started':False,
      'foreign_code_loaded':False,'env_files_read':False,'config_values_output':False,'first_failure':None}
    def read(p,role,limit=524288):return reads.read(p,role,limit)
    def resolve_package(name):
        need(bool(PKG.fullmatch(name)),'PACKAGE_NAME')
        # Match upstream installation-first, then profile-local search order.
        # Search is purposefully bounded; global Node paths outside these roots are NOT read.
        candidates=[]
        for anchor,root,label in ((installation,global_root,'INSTALLATION'),(profile,home,'PROFILE_LOCAL')):
            d=anchor
            while d==root or root in d.parents:
                if d.name!='node_modules':candidates.append((d/'node_modules'/name,label,root))
                if d==root:break
                d=d.parent
        for d,label,root in candidates:
            raw=reads.optional(d/'package.json','PACKAGE_MANIFEST:'+name)
            if raw is not None:return d,label,safe_manifest(raw,name),raw
        return None
    try:
        topraw=read(installation/'package.json','CLI_PACKAGE');top=safe_manifest(topraw,'@deepseek-ai/dsh')
        need(top['version']=='0.2.0-rc.2' and top.get('bin')=={'dsh':'lib/bin.js'} and sha(topraw)==plan['cli_package_sha256'],'CLI_PIN')
        appboot=resolve_package('@deepseek-ai/dsh-app-boot');need(appboot is not None,'APP_BOOT_MISSING')
        for filename,expected in plan['app_boot'].items():need(sha(read(appboot[0]/filename,'APP_BOOT_SOURCE'))==expected,'APP_BOOT_PIN')
        pmeta=safe_manifest(read(profile/'package.json','SELECTED_HEADLESS_PACKAGE'))
        selected=pmeta.get('dsh',{}).get('profile',{}).get('bundles',[])
        need(isinstance(selected,list) and len(selected)<=16 and all(isinstance(x,str) and PKG.fullmatch(x) for x in selected) and len(set(selected))==len(selected),'BUNDLES_SHAPE')
        result['bundles']=selected
        ex=exemptions(reads.optional(profile/'compatibility.json','PROFILE_COMPATIBILITY'));result['version_exemptions']=ex
        for name in selected:
            resolved=resolve_package(name)
            if resolved is None:
                result['skippedBundles']['items'].append({'package':name,'reason':'NOT_FOUND_IN_BOUND_SEARCH_GLOBAL_FALLBACK_NOT_OBSERVED'});continue
            d,label,meta,mraw=resolved
            b=meta.get('dsh',{}).get('bundle');need(isinstance(b,dict),'BUNDLE_DECLARATION')
            paths=b.get('patch');paths=[paths] if isinstance(paths,str) else paths
            need(isinstance(paths,list) and 1<=len(paths)<=8,'BUNDLE_PATCH_LIST')
            state=peer_status(meta,ex,appboot[2]['version'])
            row={'package':name,'version':meta['version'],'origin':label,'package_path_sha256':sha(str(d).encode()),'manifest_sha256':sha(mraw),'peer_check':state,'patches':[]}
            result['bundle_sources'].append(row)
            if state['state']=='SKIPPED_EXACT_PEER_MISMATCH':
                result['skippedBundles']['items'].append({'package':name,'reason':state['state']});continue
            for rel in paths:
                need(isinstance(rel,str) and re.fullmatch(r'(?:\./)?[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\.(?:yml|yaml)',rel) and all(x not in ('.','..') for x in rel.removeprefix('./').split('/')),'BUNDLE_PATCH_PATH')
                raw=read(d/rel,'BUNDLE_PATCH:'+name);row['patches'].append({'relative_path':rel,'sha256':sha(raw),'size_bytes':len(raw),'shape':patch_shape(raw)})
        for p,role in ((profile/'cordis.patch.yml','PROFILE_PATCH'),(home/'cordis.patch.yml','HOME_PATCH')):
            raw=reads.optional(p,role)
            result[role.lower()]={'state':'ABSENT'} if raw is None else {'sha256':sha(raw),'size_bytes':len(raw),'shape':patch_shape(raw)}
        for name in APIS:
            qualified='@deepseek-ai/'+name;resolved=resolve_package(qualified)
            if resolved is None:result['api_sources'].append({'package':qualified,'state':'MISSING_IN_BOUND_SCOPE'});continue
            d,label,meta,mraw=resolved;row={'package':qualified,'version':meta['version'],'origin':label,'manifest_sha256':sha(mraw),'files':[]}
            for rel,pin in plan['api'][qualified].items():
                raw=reads.optional(d/rel,'API_PUBLIC_SOURCE:'+qualified)
                row['files'].append({'relative_path':rel,'sha256':sha(raw) if raw is not None else None,'official_rc2_match':raw is not None and sha(raw)==pin})
            row['official_rc2_match']=row['version']=='0.2.0-rc.2' and sha(mraw)==plan['api'][qualified]['package.json'] and all(f['official_rc2_match'] for f in row['files'])
            result['api_sources'].append(row)
        for name,pin in plan['project'].items():need(sha(read(worker_root/name,'PROJECT_GUARD_INPUT'))==pin,'PROJECT_GUARD_PIN')
        late_check();reads.final();result['status']='STATIC_PUBLIC_PROFILE_OBSERVED_NOT_QUALIFIED'
    except (OSError,ValueError,KeyError,TypeError,UnicodeError) as e:
        result['first_failure']=str(e) if str(e).startswith('QF_RC2_') and re.fullmatch(r'QF_RC2_[A-Z_]+',str(e)) else 'QF_RC2_READ_OR_PARSE_FAILURE'
    result['files']=reads.public();result['read_bytes']=reads.total
    return result

def main(argv):
    need(argv==['--collect-selected-headless'],'FIXED_CLI')
    need(os.name=='nt','WINDOWS_ONLY')
    # Python must be invoked -I -B by the existing maintenance parent. Native
    # binary/ACL custody remains that parent's responsibility, not this reader.
    need(sys.flags.isolated and sys.dont_write_bytecode,'ISOLATED_PYTHON_REQUIRED')
    reads=Reads();launcher=shutil.which('dsh');need(launcher is not None,'NO_SELECTED_LAUNCHER')
    home,selection=select_home(dict(os.environ),launcher,reads.read)
    result=collect(home,INSTALL,Path(__file__).parent,reads=reads);result['home_selector']=selection
    raw=json.dumps(result,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()
    need(len(raw)<=131072,'RESPONSE_BOUND');sys.stdout.write(raw.decode()+'\n')
    return 0 if result['status']=='STATIC_PUBLIC_PROFILE_OBSERVED_NOT_QUALIFIED' else 2
if __name__=='__main__':
    try:sys.exit(main(sys.argv[1:]))
    except Exception:print('{"status":"HELD","first_failure":"QF_RC2_PRE_COLLECTION_FAILURE","model_calls":0}');sys.exit(2)
