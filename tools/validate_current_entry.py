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


R53_ARCHIVE='docs/archive/entry-pre-r53-9a8a0d9e'
R53_CODE_SHA='f0e23a8f066d21bdcae7d9d7cbd1cd85412152a0e830b0d72b96f588f93613bd'
R53_AUDIT_SHA='ff6dd6d81b499945d5976b1506a53bf93305d0582b62ec67cafed8e50aa0346c'
R53_EXPECTED_CASES=['反馈32行截断', 'consume_feedback无后继即break阻塞', 'sequence=trade_id跨源假设', 'BTC最小名义额超过50U上限', '缓存result.json冒充新执行', '静态文件hash冒充主机身份', '同身份换钥导致旧包验签失败', '研究并行共用.core-research.lock和backtest_results目录', 'Windows默认路径残留', '聊天外补充导致指令分叉']
R53_OLD_INDEX_SHA='287d600c0521dda4172ae833278d2a5f06e9821092485c1120766bbdc188cb81'
R53_DRIVE_MAP='docs/sop/R53_DRIVE_SUBCLAUSE_MAP.json'
R53_DRIVE_MAP_SHA='b3e102ee3f68f59b9591d88478cf6ab34d22487569856c546ed3916664fe93de'
R53_DRIVE_PARTS_SHA='a80597fb763fa059054526a51b6b386b2ce12b977697630c014f083080462cd8'

def drive_subclause_issues(text,rules,roles,sop=None):
    """Pin all original fragments and literal targets, not semantic audit GO."""
    issues=[]
    try:
        if hashlib.sha256(text.encode()).hexdigest()!=R53_DRIVE_MAP_SHA:issues.append('drive_subclause_map_bytes_changed')
        value=json.loads(text);rows=value['rules']
        if (value['schema']!='qf.r53.drive-subclause-map.v2'or value['source_raw_sha256']!='dc32b5f6d92c1d8943d5a112079c89d4a4487214716338b6002131113cd7cc78'
            or [row['drive']for row in rows]!=list(range(1,20))):raise ValueError('source')
        original=[[row['drive'],[part['q']for part in row['parts']]]for row in rows]
        raw=json.dumps(original,ensure_ascii=False,separators=(',',':')).encode()
        if hashlib.sha256(raw).hexdigest()!=R53_DRIVE_PARTS_SHA:issues.append('drive_subclause_source_changed')
        for row in rows:
            if not row['parts']:raise ValueError('empty_mapping')
            for part in row['parts']:
                if part['s']not in('P','R'):raise ValueError('state')
                target=part['t'];needle=part['n']
                if target not in {'S'+str(n)for n in range(1,38)}|{'ROLES'}:raise ValueError('target')
                if part['s']=='R'and part.get('e')not in value['replacements']:raise ValueError('replacement_without_source')
                if part['s']=='P'and'e'in part:raise ValueError('preserved_with_replacement')
                source=roles if target=='ROLES'else rules[int(target[1:])]
                if type(needle)is not str or not needle or needle not in source:issues.append('drive_clause_missing:D'+str(row['drive'])+':'+target)
        framing=value['framing']
        if framing['prefix_sha256']!='9f7df9563b05d63ec9a1b050ad9101395027fe789c04a445762307e7bedfe6c3'or framing['tail_sha256']!='3e8d1ba8a872d3189383dd13e3f9d37e9736bad7479de9f6dfe085dbbdea57b9':raise ValueError('framing_source')
        if sop is not None:
            for target,needle in framing['checks']:
                source=sop.split('S1. ')[0]if target=='HEAD'else sop.split('\n\n')[-1]if target=='TAIL'else rules[int(target[1:])]
                if not needle or needle not in source:issues.append('drive_framing_missing:'+target)
    except(ValueError,KeyError,TypeError,IndexError):issues.append('drive_subclause_map_invalid')
    return issues

LEDGER_SHA='fd2d83270244832dab443d6384b8e930acfe772966322b41d69ecb27cd161d23'

# Current consumer uses only the reviewed historical interface. Historical
# evidence cannot activate this revision; a new same-version publication/data
# receipt and its reviewed consumer integration remain required.
import importlib.util
_sop_spec=importlib.util.spec_from_file_location('r53_sop_authority',Path(__file__).resolve().with_name('r53_sop_authority.py'))
_sop_api=importlib.util.module_from_spec(_sop_spec);_sop_spec.loader.exec_module(_sop_api)
EVENT_FOLDER='1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn'
CURRENT_SUPPORT=('tools/validate_current_entry.py','tools/r53_sop_authority.py',
 'tests/test_entry_contract.py','tests/test_r44_entry_contract.py','tests/test_r53_entry_docs.py',
 'tests/test_r53_sop_authority.py','tests/test_pipeline_diagram.py','tests/test_r53_pipeline_consumers.py',
 'tools/pipeline_diagram.py','tools/check_repository_budget.py','tests/test_repository_budget.py',
 '.github/workflows/entry-contract.yml','governance/git-file-policy.json',
 R53_DRIVE_MAP,R53_ARCHIVE+'/docs/ENTRY_SOURCE_INDEX.json',
 _sop_api.R53_AUTHORITY_RECEIPT,_sop_api.R53_AUTHORITY_BINDING,_sop_api.R53_COLD_READ,_sop_api.R53_POINTER_RAW)
POLICY_GUARDS={
 1:('原Mission/12目标地址/指标映射/T_run/期限/事故/失败/账/UNKNOWN费用','不代业务'),
 2:('未知先查状态','已成未失效不重做','保旧pending/游标及反馈继承去重原证','类型引用不冒首GET原件'),
 3:('Mini唯一Main独写Core/Hub/Git集成/共享治理','保护214/Host/Guard/FT/原数据/私钥/账/outbox','退役先核消费者/恢复依赖'),
 4:('未核UNKNOWN','能力/授权/采用/签名分证','云不接Main'),
 5:('32槽','不派新研究或承接重历史计算','过期/风控只停新开并管存量','不依Mini心跳'),
 6:('语义去重/小批原子预留','耗尽仅合法新输入/既定规则解除','禁人工造批/复跑凑量','OOS/最终留出调参','旧票帽不复活','两次真实耗尽须自然续研/受控在途恢复','先同输入串行/2通过再4并发','崩溃不重领串果'),
 7:('禁跨源等同sequence/trade_id或假定连续','首GET保全原件/持久处置再ACK','无候选后继或满队列仍追齐','UNKNOWN不签完整','未确认留≥7天/提前告警','有据无漏才进游标','终态且订单对平才结案'),
 8:('IS/OOS/最终留出隔离','正负零交易/失败都保已试/多重检验分母','<30笔经济证据不足且不晋级','≥30不自动充分','禁见收益后延窗调参'),
 9:('CPU约70%/内存余≥25%','包/轻量结果分账','SQL聚合分页','结果≤4096条/8192传输/8000000B','含索引WAL备份且读写恢复同帽','80%告警背压','≥七天预计净产量余量实测后启新身份上传/并发/观察窗','保UNKNOWN/HELD'),
 10:('只沿已登记producer可信HTTPS','不借214令牌','私钥本机保管','受限传输不可用才','不向真人派工程','不绕UIA/UAC拒绝'),
 11:('资金/身份/密钥/订单/风控变动完整分证','固定tag/commit/清单/认证取件/暂存冒烟/任务边界单实例CAS','禁自动pull main','保数据/账/去重/outbox','不倒账或成交'),
 12:('保健康服务','禁reset/clean/盲杀盲删现役junction/任意命令入口','先收容恢复者','移动不算回收'),
 13:('正常轮换先验新再撤旧','泄露即限权撤销','旧证不复活','输出白名单/敏感键递归屏蔽','401/断网/离线分因告警/暂停/有界退避并实测','保任务/lease/outbox'),
 14:('02为唯一人读当前','按as_of/window/revision对平','source_at不随刷新改','缺源UNKNOWN','旧绿不盖未解红','无在途且无有效等待','等待列起点/原因/解除条件/下检/程序'),
 15:('原五项分别验','Owner真钱回执','包hash至对账身份贯通','ACK/回测/组件/页面不代业务','TEST/经济分列','原诊断窗口不补单'),
 16:('TEST仅无交易密钥模拟','真钱默认关闭','Agent禁读交易密钥或代启用下单','资格/身份/配置/账/数据库分开','一个交易账户只有一个下单写者'),
 17:('Drive00≤2000B','02同源串行换文≤3000B禁长hash/PID/路径','日新增≤2MB','原件独立受控/发布全读回','大件保ID归原证库','满30日核独立备份且无恢复依赖才删','保首阻/UNKNOWN/源时刻'),
 18:('原日报任务/发送ID不变','JST07:00封口/07:05目标且07:10内投递','与02同源','TEST不代自然投递','wall乘核不算CPU','工程/复制/日志/临时/膨胀不计研究'),
 19:('禁调阈值造翻转','同因2h无新证/无新证重复2次或2轮无进展即换可检验路线','原错入原事件'),
 20:('同一候选修订链','L2/适用多重检验','至少14天成本后为正前向影子/中枢同向模拟','Owner按准入开小额实盘','诊断包不晋级'),
 21:('NO_CHANGE不升级','反馈接收/处置/资格等待/后继分账','应用另计'),
 22:('24h无人催/72h零MacBook/7天仅资金方向需Owner介入','原观察起点不重置','到期不自动过','故障/无证空档不洗掉','停工不算'),
 23:('默认关闭并冻结时区窗口','实时minQty/stepSize/minNotional/数量单位','1倍且单笔名义≤50USDT','contractSize不是最小下单量','不重发'),
 24:('签策略包或入L4前须同冻结输入lookahead/recursive实际PASS','至少五折walk-forward/双倍成本仍正/适用多重检验','不证盈利/经济充分/实盘准入'),
 25:('持续资本≤500USDT','单策略保证金≤分配资本20%/单币≤40%/单笔≤10%/杠杆≤3倍','当前另限1倍且单笔名义≤50USDT','UTC日界/分母','日亏5%停新开','回撤20%全停新开/管存量'),
 26:('先查原单对账','disable仅停新开并继续撤单管存量','平仓不反向开仓','真钱API禁提现且限实际出口IP','对账异常停新开','未知单不换ID盲重下'),
 27:('无密钥、无工程定时','最多两项独占切片','不给私钥/生产写权/Google授权','投影凭证不扩权限','不让Owner重配'),
 28:('禁用隔离/恢复实测','满14完整日无引用/恢复资料独立保管后依授权移除','OAuth/通信/发布/保护/负例不盲删','Jev仅消费者0才删密钥','秘密不归档'),
 29:('正文仅根SOP','不复制≥20字完整规则句','固定发布/冷读→原Drive固定ID指该版且全文回读','未齐pending','不自指未来commit','00/检查器同批迁移'),
 30:('原scope时钟不重置','隔离准入下跑含修复固定版keyless TEST','原事故/账/观察窗分证'),
 31:('保失败窗','PRICE_ONLY/完整成本/不可比较分明','无实际改变即NO_CHANGE','不增cost文件/换候选或调阈值造成功'),
 32:('旧身份拒新业务写/旧包照验','有据历史不完整降级不阻新研','旧果不重签冒发现','不迁214/不重claim','唯一24h含R51演练','未验不签业务接班','旧身份连续24h无新件且无业务恢复依赖才关机冷备','Mini24h通过后满14完整日无回滚需才重置'),
 33:('一条主线≤2切片/在途≤3','独占写面/串行集成','下载≤2GB','沿原授权按S2逐项接续','普通选择自主'),
 34:('禁周期LLM工程定时','一个幂等有期限且触发删除的一次性唤醒','不复活Dot定时','退出Codex/终端后业务持续须实证','重启/断电分证','未知UNKNOWN'),
 35:('待主线后择取','候选不冒交付或抢首阻'),
 36:('高风险NO_GO未解不发布','到限停高风险/低风险继续','资金/权限/证据实质降档须独立审计GO','未变模块凭有效绑定复用','≤200000B且预检token','真拆模块/不截关键/不原样重试'),
 37:('独立2h核官方稳定升级/一致性HOME备份/实回退','JST06:30—07:30冻结窗','超时保现役','不挡主线','停旧研究派发/技能自改')}

def historical_authority(root):
    value=_sop_api.inspect_historical(root)
    if (type(value)is not dict or value.get('ok')is not True
      or value.get('authority_phase')!='HISTORICAL_RECEIPT_GIT_SINGLE_CANONICAL'
      or value.get('authority_evidence_basis')!='OFFLINE_HISTORICAL'
      or any(value.get(k)is not False for k in ('entry_step0_complete','business_or_consumer_adoption','online_link_readback_verified'))
      or type(value.get('authority_binding'))is not dict
      or value['authority_binding'].get('fixed_commit')!=_sop_api.R53_FIXED_COMMIT
      or value['authority_binding'].get('fixed_sop_sha256')!=_sop_api.R53_FIXED_SOP_SHA
      or value['authority_binding'].get('current_sop_sha256')is not None
      or value['authority_binding'].get('current_change_review_verified')is not False):
        return {'ok':False,'issues':['historical_authority_contract'],'authority_binding':{}}
    return value

def policy_issues(sop,roles):
    issues=[]
    try:
        rules=rule_sentences(sop);by_id=dict(rules)
        if len(rules)!=37:raise ValueError('r53_rule_count')
        if len(sop.encode('utf-8'))>10000 or any(len('S'+str(n)+'. '+s)>150 for n,s in rules):issues.append('sop_size_or_rule_length')
        for n,needles in POLICY_GUARDS.items():
            if any(needle not in by_id[n]for needle in needles):issues.append('policy_boundary:S'+str(n))
        if '状态按同版回证核定'not in sop or '仅候选'not in sop:issues.append('sop_candidate_header')
    except(ValueError,KeyError):rules=[];issues.append('rules_invalid')
    try:
        code=roles[roles.index('## 代码审查Claude\n'):roles.index('\n### 反例台账')].rstrip()
        audit=roles[roles.index('## Claude·独立审计\n'):roles.index('\n## 计分与身份')].rstrip()
        if hashlib.sha256(code.encode()).hexdigest()!=R53_CODE_SHA or hashlib.sha256(audit.encode()).hexdigest()!=R53_AUDIT_SHA:issues.append('r53_owner_claude_verbatim')
        table=roles.split('### 反例台账',1)[1].split('## Claude·独立审计',1)[0]
        rows=[line for line in table.splitlines()if re.match(r'^\|(代码|指令|执行)\|',line)]
        if not 1<=len(rows)<=30:issues.append('r53_counterexample_count')
        if hashlib.sha256(table.encode()).hexdigest()!=LEDGER_SHA:issues.append('r53_counterexample_content')
    except ValueError:issues.append('r53_owner_claude_sections')
    return rules,issues

def pin_index(pins):
    raw=json.dumps(pins,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return {'schema':'qf.current-entry-pin-index.v1','files_count':len(pins),'files_sha256':hashlib.sha256(raw).hexdigest()}

def stale_authority(text):
    return bool(re.search(r'Drive.{0,12}(?:仍是|仍为|为|是|作为).{0,8}(?:规则源|权威|正本)|Git.{0,8}(?:仍是|仍为).{0,4}候选',body_without_code(text)))

def validate(root,check_record=True):
    root=Path(root).resolve();issues=[];pins=[];texts={};links=0;external=[]
    bounds=dict(CAPS,**{'SOP.md':10000,'ROLES_SCOREBOARD.md':10000,'tools/validate_current_entry.py':60000})
    for name in (*ACTIVE_DOCS,*CURRENT_SUPPORT):
        try:
            raw=source_file(root,name,bounds.get(name,32768));text=raw.decode('utf-8')
            if raw.startswith(b'\xef\xbb\xbf')or b'\0'in raw:raise ValueError('encoding')
            texts[name]=text;pins.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
        except(OSError,ValueError,UnicodeError)as exc:issues.append('entry_read:'+name+':'+type(exc).__name__)
    a=texts.get('AGENTS.md','');roles=texts.get('ROLES_SCOREBOARD.md','');pipeline=texts.get('PIPELINE.md','');sop=texts.get('SOP.md','')
    if len(a.splitlines())>5 or not all(x in a for x in ('按AGENTS.md续接quant-fabric','/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json',CURRENT_ID,EVENT_FOLDER,'SOP.md','ROLES_SCOREBOARD.md','PIPELINE.md','代码审查不读Hub/Drive','云端')):issues.append('r53_agents_contract')
    if 'ENTRY_SOURCE_INDEX'in a or (root/'docs/ENTRY_SOURCE_INDEX.json').exists():issues.append('active_entry_index_retired')
    c=texts.get('CLAUDE.md','')
    if len(c.splitlines())!=1 or 'ROLES_SCOREBOARD.md#代码审查claude'not in c:issues.append('r53_claude_navigation')
    rules,policy=policy_issues(sop,roles);issues.extend(policy)
    current_roles=roles.split('## 代码审查Claude')[0]
    if any(x in current_roles for x in ('|巡检/Dot|','|原驻场/CodeBuddy|','|Jev|','串行承接Main租约')):issues.append('retired_roles_current')
    if '研究工蜂一号＋唯一Main'not in current_roles or '随Windows退出转历史'not in current_roles:issues.append('r53_role_scope')
    if any(x in pipeline for x in ('Mini待接替','工蜂D／','接替(S32)','ARM64到场')):issues.append('r53_pipeline_stale')
    for name in RULE_ENTRIES+('docs/VERSION_RELATIONSHIP.md',):
        text=texts.get(name,'').split('## A0历史',1)[0]
        if stale_authority(text):issues.append('stale_authority:'+name)
    current=texts.get('docs/CURRENT_STATE.md','')
    if CURRENT_ID not in current or '唯一人读当前'not in current or '同一状态'not in current or 'as_of/window/revision'not in current:issues.append('current_single_source')
    if 'ENTRY_SOURCE_INDEX'in current:issues.append('current_retired_index')
    version=texts.get('docs/VERSION_RELATIONSHIP.md','')
    if not all(x in version for x in (_sop_api.R53_FIXED_COMMIT,'新修订候选','独立同版回证','不证明当前在线')):issues.append('version_publication_boundary')
    ci=texts.get('.github/workflows/entry-contract.yml','')
    if not re.search(r'^\s+fetch-depth: 0$',ci,re.M):issues.append('r53_current_ci_full_history')
    for path in ('tools/check_repository_budget.py','tests/test_pipeline_diagram.py','tools/r53_status_projection.py','tests/test_r53_status_projection.py'):
        if "- '"+path+"'"not in ci:issues.append('r53_ci_trigger:'+path)
    for command in ('python3 -I -B tests/test_r53_entry_docs.py -v','python3 -I -B tests/test_pipeline_diagram.py -v','python3 -I -B -S tests/test_r53_review_workflow.py -v','python3 -I -B tests/test_r40_windows_board.py -v','python3 -I -B -S tests/test_r53_review_receipt_gate.py -v'):
        if command not in ci:issues.append('r53_ci_command:'+command)
    if '- \'docs/**\''not in ci:issues.append('r53_ci_source_receipts')
    if R53_OLD_INDEX_SHA!=hashlib.sha256(texts.get(R53_ARCHIVE+'/docs/ENTRY_SOURCE_INDEX.json','').encode()).hexdigest():issues.append('historical_index_bytes_changed')
    for name in ACTIVE_DOCS:
        text=texts.get(name,'')
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',text):
            target=target.strip('<>');parts=urlsplit(target)
            if parts.scheme:
                if parts.scheme!='https'or not parts.hostname:issues.append('external_link_scheme:'+name)
                elif parts.hostname.endswith(('.invalid','.test','.example'))or parts.hostname=='localhost':issues.append('external_link_unverified:'+name)
                external.append({'source':name,'url':target,'verification':'OFFLINE_SHAPE_ONLY_NOT_READBACK'});continue
            file=(root/name).parent/unquote(parts.path)
            if parts.path:
                if not file.resolve().is_relative_to(root)or not file.exists()or file.is_symlink():issues.append('local_link_target:'+name+':'+parts.path)
                elif parts.fragment:
                    try:
                        t=source_file(root,str(file.relative_to(root))).decode('utf-8')
                        if unquote(parts.fragment)not in local_anchors(t):issues.append('local_link_anchor:'+name)
                    except(OSError,ValueError,UnicodeError):issues.append('local_link_anchor:'+name)
                links+=1
        if name in RULE_ENTRIES:
            for number,sentence in rules:
                if len(sentence.rstrip('。'))>=20 and sentence in body_without_code(text):issues.append('copied_rule_sentence:'+name+':S'+str(number))
    readme=texts.get('README.md','');destinations=set(re.findall(r'\[[^\]]+\]\(([^)]+)\)',readme))
    if destinations!={'AGENTS.md','SOP.md','ROLES_SCOREBOARD.md','PIPELINE.md','https://drive.google.com/file/d/'+CURRENT_ID+'/view'}:issues.append('r53_readme_five_links')
    authority=historical_authority(root)
    if not authority['ok']:issues.extend(authority['issues'])
    # No current receipt has been published for these candidate bytes. Do not
    # derive ACTIVE from the old receipt, a GO, a header or a refreshed clock.
    result={'schema':'qf.current-entry-validation.r53','ok':not issues,'issues':issues,'files':pins,'rules':len(rules),
      'authority_phase':'HEADER_PUBLICATION_PENDING'if authority['ok']else'UNKNOWN_UNVERIFIED',
      'authority_evidence_basis':'OFFLINE_HISTORICAL','historical_authority_binding':authority['authority_binding'],
      'current_version_readback_verified':False,'entry_step0_complete':False,'business_or_consumer_adoption':False,
      'online_link_readback_verified':False,'local_link_targets_checked':links,'external_links':external,
      'historical_acceptance_reclassified':False,'scope':'candidate_entry_current_revision_not_activated'}
    if check_record:
        try:
            record=json.loads(source_file(root,'docs/DOCS_ENTRY_VALIDATION.json',1024))
            expected=pin_index(pins)
            if type(record)is not dict or set(record)!=set(expected)or type(record.get('files_count'))is not int or record!=expected:issues.append('author_validation_pin_record_drift')
        except(OSError,ValueError,UnicodeError,RecursionError):issues.append('validation_record_read')
        result['ok']=not issues
    return result

def report_bytes(result):
    return (json.dumps(result,ensure_ascii=False,sort_keys=True)+'\n').encode('utf-8')

def quiet_report(result):
    raw=report_bytes(result)
    return {key:result[key]for key in ('schema','ok','issues','authority_phase','authority_evidence_basis','current_version_readback_verified','entry_step0_complete','business_or_consumer_adoption','online_link_readback_verified')}|{'kind':'COMPLETE_REPORT_INDEX_NOT_BODY','file_pins':pin_index(result['files']),'full_report_bytes':len(raw),'full_report_sha256':hashlib.sha256(raw).hexdigest()}

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--write-record',action='store_true');p.add_argument('--quiet',action='store_true');a=p.parse_args()
    result=validate(a.root,check_record=not a.write_record)
    raw=report_bytes(result)
    if a.write_record and result['ok']:
        root=a.root.resolve();target=root/'docs/DOCS_ENTRY_VALIDATION.json'
        if target.is_symlink()or target.parent.resolve()!=root/'docs':raise ValueError('unsafe_validation_record_target')
        fd,name=tempfile.mkstemp(prefix='.entry-validation-',dir=target.parent)
        try:
            with os.fdopen(fd,'wb')as stream:stream.write(report_bytes(pin_index(result['files'])));stream.flush();os.fsync(stream.fileno())
            os.replace(name,target)
        finally:
            if os.path.exists(name):os.unlink(name)
    if a.quiet:raw=report_bytes(quiet_report(result))
    import sys
    sys.stdout.buffer.write(raw)
    return int(not result['ok'])
if __name__=='__main__':raise SystemExit(main())
