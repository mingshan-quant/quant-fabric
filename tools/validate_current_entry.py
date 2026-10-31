#!/usr/bin/env python3
"""Offline rules/navigation contract; no network, business imports or deployment writes."""
import argparse
from datetime import datetime, timezone
import hashlib,json,re,stat,os,tempfile,subprocess
from pathlib import Path,PurePosixPath
from urllib.parse import urlsplit,unquote

CURRENT_ID='1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl'
SOP_ID='1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m'
ACTIVE_DOCS=('SOP.md','AGENTS.md','CLAUDE.md','README.md','ROLES_SCOREBOARD.md','PIPELINE.md',
 'docs/CURRENT_STATE.md','docs/ENGINEERING_CORE.md','docs/OPERATING_BOUNDARIES.md',
 'docs/HANDOFF.md','docs/REBUILD.md','docs/VERSION_RELATIONSHIP.md','docs/HISTORY.md')
RULE_ENTRIES=('AGENTS.md','CLAUDE.md','README.md','ROLES_SCOREBOARD.md','PIPELINE.md',
 'docs/ENGINEERING_CORE.md','docs/OPERATING_BOUNDARIES.md','docs/HANDOFF.md','docs/REBUILD.md')
CAPS={'SOP.md':16384,'AGENTS.md':2048,'CLAUDE.md':2048,'README.md':4096,'ROLES_SCOREBOARD.md':6000,
 'PIPELINE.md':3000,'docs/CURRENT_STATE.md':1024,'docs/ENGINEERING_CORE.md':2048}
SUPPORT=('docs/ENTRY_SOURCE_INDEX.json','tools/validate_current_entry.py','tests/test_entry_contract.py',
 'tests/test_r44_entry_contract.py','.github/workflows/entry-contract.yml')

def source_file(root,name,bound=65536):
    root=Path(root).resolve();rel=PurePosixPath(name)
    if rel.is_absolute()or '\\'in name or ':'in name or '\0'in name or any(p in ('','.','..')for p in name.split('/')):raise ValueError('unsafe_relative_path')
    path=root.joinpath(*rel.parts)
    if not path.resolve().is_relative_to(root):raise ValueError('outside_root')
    for item in (path,*path.parents):
        if item==root:break
        if item.is_symlink():raise ValueError('symlink_not_allowed')
    s=path.stat()
    if not stat.S_ISREG(s.st_mode)or s.st_size>bound:raise ValueError('regular_file_or_byte_bound')
    raw=path.read_bytes();a=path.stat()
    if (len(raw),s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)!=(a.st_size,a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns):raise ValueError('changed_while_reading')
    return raw

def utc(value):
    if not isinstance(value,str):raise ValueError('missing_utc')
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds()!=0:raise ValueError('utc_offset_required')
    return parsed.astimezone(timezone.utc)

def projection_freshness(projection,current_source):
    if projection.get('kind')=='static_tag':
        if not re.fullmatch('[0-9a-f]{40}',projection.get('source_commit','')):raise ValueError('static_commit_required')
        return {'status':'STATIC_TAG_NOT_COMPARED_WITH_CURRENT_CLOCK'}
    if projection.get('kind')!='dynamic_projection':raise ValueError('unknown_projection_kind')
    if any(v.get('authority_file_id')!=CURRENT_ID for v in (projection,current_source)):raise ValueError('different_current_authority')
    if any(not re.fullmatch('[0-9a-f]{64}',v.get('source_sha256',''))for v in (projection,current_source)):raise ValueError('source_digest_required')
    lag=(utc(current_source.get('source_observed_utc'))-utc(projection.get('source_observed_utc'))).total_seconds()
    if lag<0:raise ValueError('projection_ahead_of_authority')
    return {'status':'ALERT_STALE_OVER_2H'if lag>7200 else'WITHIN_2H','lag_seconds':lag,'authority_file_id':CURRENT_ID}

def rule_sentences(text):
    rules=[]
    for line in text.splitlines():
        if not re.match(r'^S[0-9]',line):continue
        m=re.fullmatch(r'S([1-9][0-9]*)\. (.+。)',line)
        if not m or m[2].count('。')!=1:raise ValueError('rule_one_plain_sentence')
        rules.append((int(m[1]),m[2]))
    if not 1<=len(rules)<=40 or [n for n,_ in rules]!=list(range(1,len(rules)+1)):raise ValueError('rule_ids_count_or_order')
    return rules

def body_without_code(text):
    return re.sub(r'(?ms)^(```|~~~)[^\n]*\n.*?^\1[^\n]*$', '', text)

def local_anchors(text):
    counts={};result=set()
    for label in re.findall(r'^#{1,6}\s+(.+?)\s*#*$',body_without_code(text),re.M):
        slug=re.sub(r'[^\w\s-]','',label.lower()).strip().replace(' ','-')
        n=counts.get(slug,0);counts[slug]=n+1;result.add(slug if not n else slug+'-'+str(n))
    result.update(re.findall(r'<a\s+(?:id|name)=["\']([^"\']+)["\']',text))
    return result

def authority_link_issues(name,label,target,index):
    if name not in RULE_ENTRIES:return []
    parts=urlsplit(target.strip('<>'));explicit=bool(re.search(r'现役|现行|当前(?:生效)?|规则正本|唯一(?:规则|权威)|正式SOP',label))
    if not explicit:return []
    phase=index.get('authority',{}).get('phase');out=[]
    if parts.hostname=='drive.google.com'and SOP_ID in parts.path:
        if phase=='GIT_ACTIVE':out.append('parallel_active_authority:'+name)
    elif parts.hostname=='github.com':
        m=re.fullmatch(r'/aba415319ming/quant-fabric/blob/([^/]+)/SOP.md',parts.path)
        if m:
            if not re.fullmatch('[0-9a-f]{40}',m[1]):out.append('rule_authority_fixed_reference:'+name)
            elif phase=='TRANSITION_READY':out.append('parallel_active_authority:'+name)
            elif m[1]!=index.get('authority',{}).get('current',{}).get('commit'):out.append('rule_authority_fixed_reference:'+name)
    return out

INDEX_LOCATOR='https://github.com/aba415319ming/quant-fabric/blob/main/docs/ENTRY_SOURCE_INDEX.json'
NAV_ID='1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB'

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _shape(value,keys,reason):
    _need(type(value)is dict and set(value)==set(keys),reason)

def _pin(value):
    _shape(value,('path','bytes','sha256'),'original_pin_fields')
    path=value['path'];_need(type(path)is str and 0<len(path)<=1024 and '\0'not in path and '\\'not in path,'original_path')
    u=urlsplit(path)
    if u.scheme:
        _need(u.scheme=='https'and u.hostname in('drive.google.com','github.com','47.239.19.85')and not u.username and not u.password and not u.query and not u.fragment,'original_origin')
        if u.hostname=='drive.google.com':
            m=re.fullmatch('/file/d/([A-Za-z0-9_-]{10,100})/view',u.path)
            _need(m is not None and m[1]not in(SOP_ID,NAV_ID,CURRENT_ID),'original_not_current_projection')
        if u.hostname=='github.com':
            _need(re.fullmatch('/aba415319ming/quant-fabric/blob/[0-9a-f]{40}/.+',u.path)is not None
              and not u.path.endswith(('/ENTRY_SOURCE_INDEX.json','/DOCS_ENTRY_VALIDATION.json','/SOP.md')),'original_not_moving_or_self_index')
    else:_need(path.startswith(('/opt/quant-fabric/04_reports/','/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/'))and'..'not in PurePosixPath(path).parts,'original_location')
    _need(type(value['bytes'])is int and 0<value['bytes']<=50000 and re.fullmatch('[0-9a-f]{64}',value['sha256']or''),'original_pin')

def _time(value,latest):
    at=utc(value);_need(at<=latest and at<=datetime.now(timezone.utc),'receipt_future_or_order');return at

def _fixed_rules(value,rules,sop):
    _shape(value,('kind','path','commit','bytes','sha256','version'),'fixed_rule_fields')
    _need(value['kind']=='GIT_FIXED_RULES'and value['path']=='SOP.md'and re.fullmatch('[0-9a-f]{40}',value['commit']or'')
      and value['bytes']==len(sop)and value['sha256']==rules['sha256']and value['version']==rules['version'],'fixed_rule_identity')

def _file_receipt(value,file_id,maximum):
    _shape(value,('file_id','sha256','bytes','version','full_readback_verified'),'file_receipt_fields')
    _need(value['file_id']==file_id and type(value['bytes'])is int and 0<value['bytes']<=maximum
      and re.fullmatch('[0-9a-f]{64}',value['sha256']or'')and type(value['version'])is str
      and re.fullmatch('[1-9][0-9]*',value['version'])and value['full_readback_verified']is True,'file_receipt_identity')

def _cutover_receipt(receipt,source,active):
    # Original once event/file receipt names stay intact. All originals remain
    # in existing 01/publication custody; this is only their compact index view.
    _shape(receipt,('event_id','source_commit','fixed_drive_id','full_readback_sha256','consumer_readback',
      'consumer_scope','consumer_receipts','attempt','started_at','observed_at','outcome','publication_order',
      'SOP_update','00_update','remote_atomic_CAS','legacy_publication_state_modified'),'cutover_fields')
    _need(type(receipt['event_id'])is str and re.fullmatch('[A-Za-z0-9_.-]{1,160}',receipt['event_id'])
      and receipt['source_commit']==source['commit']and receipt['fixed_drive_id']==SOP_ID,'cutover_identity')
    _need(receipt['remote_atomic_CAS']=='NOT_AVAILABLE_NOT_CLAIMED'and receipt['legacy_publication_state_modified']is False,'cutover_existing_semantics')
    _pin(receipt['attempt']);observed=_time(receipt['observed_at'],datetime.now(timezone.utc));started=_time(receipt['started_at'],observed)
    scope=receipt['consumer_scope'];_shape(scope,('required_ids','original'),'consumer_scope_fields');_pin(scope['original'])
    ids=scope['required_ids'];_need(type(ids)is list and 0<len(ids)<=24 and all(type(i)is str and re.fullmatch('[A-Za-z0-9_.:-]{1,120}',i)for i in ids)and len(set(ids))==len(ids),'consumer_scope_ids')
    rows=receipt['consumer_receipts'];_need(type(rows)is list and len(rows)==len(ids),'consumer_receipt_count');seen=set();complete=True
    for row in rows:
        _shape(row,('consumer_id','reader_identity','source_commit','rules_sha256','read_at','content_readback','wiring_adoption','original'),'consumer_receipt_fields')
        _need(row['consumer_id']in ids and row['consumer_id']not in seen,'consumer_receipt_identity');seen.add(row['consumer_id'])
        _need(type(row['reader_identity'])is str and 0<len(row['reader_identity'])<=512
          and row['source_commit']==source['commit']and row['rules_sha256']==source['sha256'],'consumer_source_or_reader')
        if row['content_readback']==row['wiring_adoption']=='VERIFIED':
            _pin(row['original']);_time(row['read_at'],started)
            _need(row['reader_identity']!='UNKNOWN','consumer_unknown_reader')
        else:
            _need(row['content_readback']in('UNKNOWN','NOT_RUN_OWNER_PROHIBITED','PAUSED')and row['wiring_adoption']=='UNKNOWN'
              and row['original']is None and row['read_at']is None,'consumer_unverified_shape');complete=False
    _need(receipt['consumer_readback']==('VERIFIED'if complete else'PENDING'),'consumer_verified_without_receipts')
    order=receipt['publication_order'];_need(order in(['00_update','SOP_update'],['SOP_update','00_update']),'publication_order')
    count=0;unknown=False;last=started
    for name in order:
        row=receipt[name];fid=SOP_ID if name=='SOP_update'else NAV_ID
        _shape(row,('status','before','payload','attempted_at','readback_at','after','original'),'document_fields')
        _file_receipt(row['before'],fid,50000);_pin(row['original'])
        payload=row['payload'];_shape(payload,('bytes','sha256'),'payload_fields')
        _need(type(payload['bytes'])is int and 0<payload['bytes']<=(16384 if name=='SOP_update'else 2048)
          and re.fullmatch('[0-9a-f]{64}',payload['sha256']or''),'payload_pin')
        if name=='SOP_update':
            body=('https://github.com/aba415319ming/quant-fabric/blob/'+source['commit']+'/SOP.md\n').encode()
            _need(payload=={'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()},'SOP_pointer_not_fixed_C')
        status=row['status'];_need(status in('NOT_STARTED','OUTCOME_UNKNOWN','READBACK_UNKNOWN','VERIFIED'),'document_status')
        if status=='NOT_STARTED':
            _need(row['attempted_at']is row['readback_at']is row['after']is None,'document_not_started_fields')
            continue
        _need(not unknown and count==order.index(name),'second_write_before_first_verified')
        attempt=_time(row['attempted_at'],observed);_need(attempt>=last,'document_attempt_order')
        if name=='SOP_update':_need(complete,'SOP_write_before_consumer_evidence')
        if status=='VERIFIED':
            readback=_time(row['readback_at'],observed);_need(readback>=attempt,'document_readback_order')
            _file_receipt(row['after'],fid,16384 if name=='SOP_update'else 2048)
            _need(int(row['after']['version'])>int(row['before']['version'])and all(row['after'][k]==payload[k]for k in('bytes','sha256')),'document_readback_payload_or_version')
            count+=1;last=readback
        else:_need(row['readback_at']is row['after']is None,'unknown_document_has_readback');unknown=True
    outcome='COMPLETE'if count==2 else'PARTIAL'if count else'UNKNOWN'if unknown else'IN_PROGRESS'
    _need(receipt['outcome']==outcome and (not active or outcome=='COMPLETE'and complete),'cutover_outcome')
    full=receipt['SOP_update']['payload']['sha256']if receipt['SOP_update']['status']=='VERIFIED'else None
    _need(receipt['full_readback_sha256']==full,'SOP_readback_not_actual_status')

def authority_issues(index,sop):
    issues=[];rules=index.get('rules',{});a=index.get('authority',{});navigation=index.get('navigation',{})
    if index.get('schema')!='qf.current-entry.v4':issues.append('index_schema')
    version=re.search(r'^版本：([^；\n]+)',sop.decode('utf-8'),re.M)
    if (rules.get('path')!='SOP.md'or version is None or rules.get('version')!=version[1]
        or rules.get('sha256')!=hashlib.sha256(sop).hexdigest()):issues.append('rules_version_or_hash')
    try:
        if rules.get('rule_count')!=len(rule_sentences(sop.decode('utf-8'))):issues.append('rules_count_index')
    except(ValueError,UnicodeError):issues.append('rules_invalid')
    if ('[切换记录导航（非规则正文版本）]('+INDEX_LOCATOR+')')not in sop.decode('utf-8'):
        issues.append('rules_current_index_locator')
    phase=a.get('phase');current=a.get('current',{});candidate=a.get('candidate')
    try:
        _shape(a,('phase','current','candidate','cutover_receipt','order'),'authority_fields')
        _need(a['order']=='fixed_source_then_consumer_readback_then_Drive_fixed_ID_pointer_last','authority_order')
        if phase=='TRANSITION_READY':
            _need(current=={'kind':'DRIVE_FIXED_ID','file_id':SOP_ID}and a['cutover_receipt']=='NOT_EXECUTED','transition_authority')
            if candidate!={'kind':'GIT_ROOT_FILE','path':'SOP.md'}:_fixed_rules(candidate,rules,sop)
        elif phase=='CUTOVER_PENDING_READBACK':
            _need(current=={'kind':'DRIVE_FIXED_ID','file_id':SOP_ID},'pending_entry_locator');_fixed_rules(candidate,rules,sop)
            _cutover_receipt(a['cutover_receipt'],candidate,False)
            _need(a['cutover_receipt']['outcome']!='COMPLETE','pending_complete_requires_post_receipt_D')
        elif phase=='GIT_ACTIVE':
            _fixed_rules(current,rules,sop);_need(candidate is None,'active_has_second_candidate');_cutover_receipt(a['cutover_receipt'],current,True)
        else:raise ValueError('authority_phase')
    except(ValueError,KeyError,TypeError,AttributeError)as e:
        issues.append('active_authority_receipt'if phase=='GIT_ACTIVE'else'pending_authority_receipt'if phase=='CUTOVER_PENDING_READBACK'else'transition_authority')
        issues.append('authority_contract:'+str(e))
    if navigation.get('ai')!='AGENTS.md'or navigation.get('current_file_id')!=CURRENT_ID:issues.append('navigation_authority')
    history=index.get('history',{})
    if history.get('withdrawn_sop220')!='WITHDRAWN_NOT_ADOPTED':issues.append('withdrawn_sop_promoted')
    if not re.fullmatch('[0-9a-f]{40}',index.get('source_baseline','')):issues.append('source_baseline_not_fixed')
    return issues


def validate_legacy(root,check_record=True):
    root=Path(root).resolve();issues=[];pins=[];texts={};links=0
    for name in ACTIVE_DOCS:
        try:
            raw=source_file(root,name,CAPS.get(name,16384));text=raw.decode('utf-8')
            if raw.startswith(b'\xef\xbb\xbf')or b'\0'in raw:raise ValueError('invalid_text_encoding')
            texts[name]=text;pins.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
        except (OSError,ValueError,UnicodeError)as exc:issues.append('entry_read:'+name+':'+type(exc).__name__)
    if 'SOP.md'not in texts:return {'schema':'qf.current-entry-validation.v4','ok':False,'issues':issues,'files':pins}
    try:rules=rule_sentences(texts['SOP.md'])
    except ValueError as exc:rules=[];issues.append(str(exc))
    for name in RULE_ENTRIES:
        text=body_without_code(texts.get(name,''))
        for number,sentence in rules:
            if len(sentence.rstrip('。'))>=20 and sentence in text:issues.append('copied_rule_sentence:'+name+':S'+str(number))
    try:index=json.loads(source_file(root,'docs/ENTRY_SOURCE_INDEX.json',16384))
    except (OSError,ValueError,UnicodeError):index={}
    external_links=[]
    for name,text in texts.items():
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',text):
            target=target.strip('<>');parts=urlsplit(target)
            if parts.scheme:
                if parts.scheme!='https'or not parts.hostname:issues.append('external_link_scheme:'+name)
                host=parts.hostname or ''
                if host.endswith(('.invalid','.test','.example'))or host in('invalid','localhost'):
                    issues.append('external_link_unverified:'+name)
                external_links.append({'source':name,'url':target,'verification':'OFFLINE_URL_SHAPE_ONLY_NOT_ONLINE_READBACK'})
                continue
            relative=unquote(parts.path)
            if not relative:continue
            file=(root/name).parent/relative
            if not file.resolve().is_relative_to(root)or not file.is_file()or file.is_symlink():issues.append('local_link_target:'+name+':'+relative)
            elif parts.fragment:
                try:
                    target_text=source_file(root,str(file.relative_to(root))).decode('utf-8')
                    if unquote(parts.fragment)not in local_anchors(target_text):issues.append('local_link_anchor:'+name+':'+relative)
                except (OSError,ValueError,UnicodeError):issues.append('local_link_anchor:'+name+':'+relative)
            links+=1
        for label,url in re.findall(r'\[([^\]]+)\]\(([^)]+)\)',text):
            issues.extend(authority_link_issues(name,label,url,index))
            if any(p in url for p in ('SOP-2.20-CORE-CANDIDATE','SOP-2.20-APPENDIX-CANDIDATE'))and re.search('现役|现行|已采用|正式',label):issues.append('withdrawn_sop_promoted:'+name)
    if len(texts.get('CLAUDE.md','').splitlines())>3:issues.append('claude_not_short_navigation')
    if texts.get('ROLES_SCOREBOARD.md','').count('## Claude·独立审计')!=1:issues.append('claude_role_header')
    if '## Claude审计角色卡'in texts.get('ROLES_SCOREBOARD.md',''):issues.append('duplicate_claude_role_title')
    try:
        index=json.loads(source_file(root,'docs/ENTRY_SOURCE_INDEX.json',16384));issues.extend(authority_issues(index,texts['SOP.md'].encode()))
    except (OSError,ValueError,UnicodeError,KeyError,TypeError)as exc:index={};issues.append('index_read:'+type(exc).__name__)
    active=index.get('authority',{}).get('phase')=='GIT_ACTIVE'
    candidate=index.get('authority',{}).get('candidate')
    fixed_ref=index.get('authority',{}).get('current',{})if active else candidate if type(candidate)is dict and candidate.get('kind')=='GIT_FIXED_RULES'else None
    if fixed_ref is not None:
        fixed=fixed_ref.get('commit','')
        fixed_issue='active_rules_fixed_git_blob'if active else'candidate_rules_fixed_git_blob'
        try:
            def git(*args):return subprocess.check_output(['git','-C',str(root),'--no-replace-objects',*args],stderr=subprocess.DEVNULL,timeout=5)
            if git('cat-file','-t',fixed).strip()!=b'commit':raise ValueError('active_rules_commit_object')
            if not 0<int(git('cat-file','-s',fixed+':SOP.md'))<=16384:raise ValueError('active_rules_blob_bound')
            row=git('ls-tree','-z',fixed,'--','SOP.md').split(b'\0')
            if len(row)!=2 or not row[0].startswith((b'100644 blob ',b'100755 blob ')):raise ValueError('active_rules_regular_blob')
            if git('show',fixed+':SOP.md')!=texts['SOP.md'].encode('utf-8'):issues.append(fixed_issue)
        except (OSError,ValueError,subprocess.SubprocessError):issues.append(fixed_issue)
    for name in ('AGENTS.md','README.md','CLAUDE.md'):
        text=texts.get(name,'')
        if not re.search(r'\]\((?:SOP\.md|AGENTS\.md|docs/ENTRY_SOURCE_INDEX\.json)',text):issues.append('current_entry_navigation:'+name)
        # Phase-aware explicit authority declarations are checked across every current entry above.
    state=texts.get('docs/CURRENT_STATE.md','')
    if CURRENT_ID not in state or any(s in state for s in ('current_task=','heartbeat_ok=','研究0B')):issues.append('static_current_pointer')
    for name in SUPPORT:
        try:
            raw=source_file(root,name,32768);pins.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
        except (OSError,ValueError)as exc:issues.append('support_read:'+name+':'+type(exc).__name__)
    if check_record:
        try:
            record=json.loads(source_file(root,'docs/DOCS_ENTRY_VALIDATION.json',32768))
            if record.get('schema')!='qf.current-entry-validation.v4'or record.get('files')!=pins:issues.append('author_validation_pin_record_drift')
        except (OSError,ValueError,UnicodeError):issues.append('validation_record_read')
    return {'schema':'qf.current-entry-validation.v4','ok':not issues,'issues':issues,'files':pins,'local_link_targets_checked':links,
      'rules':len(rules),'authority_phase':index.get('authority',{}).get('phase'),'business_or_consumer_adoption':False,
      'historical_acceptance_reclassified':False,'external_links':external_links,'online_link_readback_verified':False,'scope':'offline_rule_authority_and_navigation_only'}


# Current navigation is independent of historical authority/cutover APIs.
CURRENT_DOCS=('AGENTS.md','CLAUDE.md','SOP.md','ROLES_SCOREBOARD.md','README.md',
 'PIPELINE.md','docs/ENGINEERING_CORE.md','docs/CURRENT_STATE.md','docs/HISTORY.md')
CURRENT_CAPS=dict(CAPS,**{'SOP.md':10000,'ROLES_SCOREBOARD.md':12000,'README.md':8192})
LEDGER='/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json'

def pin_index(pins):
    raw=json.dumps(pins,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return {'schema':'qf.current-entry-pin-index.v1','files_count':len(pins),'files_sha256':hashlib.sha256(raw).hexdigest()}

def validate(root,check_record=True):
    """Bounded offline entry checks, not policy review or business acceptance.

    Legacy fixture helpers above keep their original semantics. Old validation
    records are historical evidence, never a prerequisite for current entry.
    """
    root=Path(root).resolve();issues=[];pins=[];texts={};links=0;external=[]
    for name in CURRENT_DOCS:
        try:
            raw=source_file(root,name,CURRENT_CAPS.get(name,16384))
            text=raw.decode('utf-8')
            if raw.startswith(b'\xef\xbb\xbf') or b'\0' in raw or not text.strip():
                raise ValueError('invalid_text')
            texts[name]=text
            pins.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
        except(OSError,ValueError,UnicodeError)as exc:
            issues.append('entry_read:'+name+':'+type(exc).__name__)
    agents=texts.get('AGENTS.md','');roles=texts.get('ROLES_SCOREBOARD.md','')
    if len(agents.splitlines())>5 or not all(x in agents for x in
      ('按AGENTS.md续接quant-fabric',LEDGER,CURRENT_ID,'SOP.md','ROLES_SCOREBOARD.md','PIPELINE.md')):
        issues.append('agents_navigation')
    if not all(x in agents for x in ('代码审查不读Hub/Drive','冻结Git','云端','派工快照','不接Main')):
        issues.append('role_routing')
    if any(roles.count(x)!=1 for x in ('## 代码审查Claude\n','## Claude·独立审计\n')):
        issues.append('role_sections')
    if '只读本机冻结的Git' not in roles or '不当Main' not in roles:
        issues.append('role_routing')
    if len(texts.get('CLAUDE.md','').splitlines())!=1 or 'ROLES_SCOREBOARD.md#代码审查claude' not in texts.get('CLAUDE.md',''):
        issues.append('claude_navigation')
    sop=texts.get('SOP.md','');clauses=[l for l in sop.splitlines() if l and not l.startswith('#')]
    if not clauses or any(len(l)>150 for l in clauses):issues.append('sop_clause_length')
    if '根SOP现役唯一规则' not in sop:issues.append('root_sop_authority')
    current=texts.get('docs/CURRENT_STATE.md','')
    if CURRENT_ID not in current:issues.append('current_fixed_id')
    active=set(CURRENT_DOCS)-{'docs/HISTORY.md'}
    for name,text in texts.items():
        plain=body_without_code(text)
        if name in active:
            if re.search(r'Drive为规则源|Git为候选|入口修订候选|本版入口仍是候选|根SOP仍是候选|切换全文回读前',plain):
                issues.append('stale_active_state:'+name)
        for label,target in re.findall(r'\[([^\]]+)\]\(([^)]+)\)',plain):
            target=target.strip('<>');parts=urlsplit(target)
            if parts.scheme or parts.netloc:
                if parts.scheme!='https' or not parts.hostname:
                    issues.append('external_link_scheme:'+name)
                external.append({'source':name,'url':target,'verification':'OFFLINE_SHAPE_ONLY_NOT_READBACK'})
                if name=='docs/CURRENT_STATE.md' and ('当前' in label or label=='02') and CURRENT_ID not in parts.path:
                    issues.append('current_fixed_id')
                continue
            rel=unquote(parts.path);file=(root/name).parent/rel if rel else root/name
            try:
                normalized=file.resolve()
                if not normalized.is_relative_to(root):raise ValueError('outside_root')
                for item in (file,*file.parents):
                    if item==root:break
                    if item.is_symlink():raise ValueError('symlink_not_allowed')
                if not file.exists():raise ValueError('missing_target')
                if name in active and normalized.relative_to(root).as_posix() in ('docs/ENTRY_SOURCE_INDEX.json',):
                    issues.append('retired_entry_dependency:'+name)
                if parts.fragment:
                    target_text=source_file(root,normalized.relative_to(root).as_posix()).decode('utf-8')
                    if unquote(parts.fragment) not in local_anchors(target_text):
                        issues.append('local_link_anchor:'+name+':'+target)
                elif not(file.is_file() or file.is_dir()):raise ValueError('not_file_or_directory')
            except(OSError,ValueError,UnicodeError):issues.append('local_link_target:'+name+':'+target)
            links+=1
    result={'schema':'qf.current-entry-validation.r55','ok':not issues,'issues':issues,'files':pins,
      'rules':len(re.findall(r'^S[0-9]+\.',sop,re.M)),
      'authority_phase':'GIT_ROOT_SOP','business_or_consumer_adoption':False,
      'online_link_readback_verified':False,'local_link_targets_checked':links,'external_links':external,
      'scope':'offline_navigation_only','record_status':'NOT_CHECKED'}
    if check_record:
        record=root/'docs/DOCS_ENTRY_VALIDATION.json'
        if record.exists():
            try:
                value=json.loads(source_file(root,'docs/DOCS_ENTRY_VALIDATION.json',65536))
                if value.get('schema')==result['schema']:
                    result['record_status']='CURRENT_SCHEMA_CHECKED'
                    if value.get('files')!=pins:issues.append('author_validation_pin_record_drift')
                else:result['record_status']='HISTORICAL_SCHEMA_NOT_CURRENT_DEPENDENCY'
            except(OSError,ValueError,UnicodeError):issues.append('validation_record_read')
        else:result['record_status']='ABSENT_NOT_CURRENT_DEPENDENCY'
    result['ok']=not issues
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--write-record',action='store_true');a=p.parse_args()
    result=validate(a.root,check_record=not a.write_record)
    if a.write_record and result['ok']:
        root=a.root.resolve();target=root/'docs/DOCS_ENTRY_VALIDATION.json'
        if target.is_symlink()or target.parent.resolve()!=root/'docs':raise ValueError('unsafe_validation_record_target')
        raw=(json.dumps(pin_index(result['files']),ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
        fd,name=tempfile.mkstemp(prefix='.entry-validation-',dir=target.parent)
        try:
            with os.fdopen(fd,'wb')as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
            os.replace(name,target)
        finally:
            if os.path.exists(name):os.unlink(name)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True));return int(not result['ok'])
if __name__=='__main__':raise SystemExit(main())
