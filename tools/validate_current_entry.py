#!/usr/bin/env python3
"""Offline rules/navigation contract; no network, business imports or deployment writes."""
import argparse
from datetime import datetime, timezone
import hashlib,json,re,stat,os,tempfile,subprocess,sys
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
R53_CODE_SHA='828b5b9362b5ae43623c5989936ce8c0585d0650983620db3e1c67b079b09a82'
R53_AUDIT_SHA='293e57c176ddc164e278bad1955c73db38b4a4b3ffe090285785483bac54743a'
R53_EXPECTED_CASES=['反馈32行截断', 'consume_feedback无后继即break阻塞', 'sequence=trade_id跨源假设', 'BTC最小名义额超过50U上限', '缓存result.json冒充新执行', '静态文件hash冒充主机身份', '同身份换钥导致旧包验签失败', '研究并行共用.core-research.lock和backtest_results目录', 'Windows默认路径残留', '聊天外补充导致指令分叉']
R53_OLD_INDEX_SHA='287d600c0521dda4172ae833278d2a5f06e9821092485c1120766bbdc188cb81'
R53_AUTHORITY_RECEIPT='docs/sop/R53_SOP_AUTHORITY_SWITCH_RECEIPT.json'
R53_AUTHORITY_BINDING='docs/sop/R53_SOP_AUTHORITY_SWITCH_BINDING.json'
R53_ORIGINAL_RECEIPT_SHA='1bb6095228748a00b58e0363d9a363d9b963a0fc3b3e46c9ed9fcb4619c7f5da'
R53_HEADER_CANDIDATE='R53；状态按同版回证核定；生效切换须Main风险审查、固定发布、冷读和Drive固定ID指针全文回读；01最新有效Owner原话优先。'
R53_FIXED_COMMIT='1927a677f10bf2dfee17d29032de309b8158e5a5'
R53_FIXED_TAG='r53-entry-20261030'
R53_FIXED_TAG_OBJECT='61af4a20bc6545ac0d9b79574474c3da4e4628ed'
R53_FIXED_SOP_SHA='dc16ae33b489c2e8175f23f8c15a62e640c5d070ab3732172d8e7b4150136f5a'
R53_COLD_READ='docs/sop/R53_SOP_COLD_READ_ORIGINAL.json'
R53_POINTER_RAW='docs/sop/R53_SOP_POINTER_FULL_READBACK.md'
R53_COLD_READ_SHA='797260c225aed65b722774a1c9b2526ebbb68930447f5659417f5cf5ac9a3415'
R53_POINTER_RAW_SHA='084ea85df6a92e79d75fc4ebf994b15dbb64acb19580cf198c509192cde711e5'
R53_REVIEW_DIR='docs/reviews/r53/entry-r53-opus-high-r6'
R53_ENGINEERING_DIRS=('core/producer','core/runner','core/dashboard','producer','executor','adapters/windows')
R53_EVENT_FOLDER='1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn'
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

def effective_sop_authority(root,receipt,sop):
    """An immutable published Git object and its original evidence, not a phase label."""
    issues=[];phase='UNKNOWN_UNVERIFIED';binding={}
    def git(*args):
        env={k:v for k,v in os.environ.items()if not k.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.check_output(['git','-C',str(root),'--no-replace-objects',*args],stderr=subprocess.DEVNULL,timeout=5,env=env)
    try:
        if type(receipt)is not dict:raise ValueError('receipt_shape')
        if (receipt.get('runtime_or_producer_adopted')is not False
          or type(receipt.get('migration_deliveries_accepted'))is not int
          or receipt.get('migration_deliveries_accepted')!=0
          or receipt.get('observation_24h')!='NOT_STARTED'):raise ValueError('historical_business_status')
        original=source_file(root,R53_AUTHORITY_RECEIPT,2048)
        if len(original)!=1064 or hashlib.sha256(original).hexdigest()!=R53_ORIGINAL_RECEIPT_SHA:
            raise ValueError('original_receipt_bytes')
        source_binding=json.loads(source_file(root,R53_AUTHORITY_BINDING,2048))
        expected_binding={'schema':'qf.r53.sop-authority-switch-binding.v2','original_receipt_path':R53_AUTHORITY_RECEIPT,'original_receipt_bytes':1064,'original_receipt_sha256':R53_ORIGINAL_RECEIPT_SHA,'fixed_sop_bytes':16368,'fixed_sop_sha256':R53_FIXED_SOP_SHA,'historical_r6_review_receipt_path':R53_REVIEW_DIR+'/review-receipt.json','historical_r6_review_receipt_sha256':'328b1b43a587e77b35254c9b4702bf2c1ed5cd4a8913ec384ad8dfa8cc52b16b','historical_r6_review_input_sources_sha256':'7f26ebce75ca55fa238c2feed9891696c9d478c2935605f2d2bcc8a672cc1110','cold_read_receipt_path':R53_COLD_READ,'drive_pointer_path':R53_POINTER_RAW}
        if type(source_binding)is not dict or set(source_binding)!=set(expected_binding):raise ValueError('binding_shape')
        if any(type(source_binding[k])is not type(value)or source_binding[k]!=value for k,value in expected_binding.items()):
            raise ValueError('binding_identity')
        if Path(git('rev-parse','--show-toplevel').decode().strip()).resolve()!=root:
            raise ValueError('published_repository_root')
        if (receipt.get('state')!='GIT_SOP_SINGLE_CANONICAL_AUTHORITY_EFFECTIVE'
          or receipt.get('fixed_git_commit')!=R53_FIXED_COMMIT
          or receipt.get('tag')!=R53_FIXED_TAG or receipt.get('tag_annotated_object')!=R53_FIXED_TAG_OBJECT
          or receipt.get('drive_fixed_file_id')!=SOP_ID or receipt.get('full_raw_readback_equal')is not True):
            raise ValueError('receipt_identity')
        if (git('cat-file','-t',R53_FIXED_COMMIT).strip()!=b'commit'
          or git('cat-file','-t',R53_FIXED_TAG_OBJECT).strip()!=b'tag'
          or git('rev-parse','refs/tags/'+R53_FIXED_TAG).strip().decode()!=R53_FIXED_TAG_OBJECT
          or git('rev-parse','refs/tags/'+R53_FIXED_TAG+'^{}').strip().decode()!=R53_FIXED_COMMIT):
            raise ValueError('published_tag_chain')
        fixed=git('cat-file','blob',R53_FIXED_COMMIT+':SOP.md')
        if len(fixed)!=source_binding.get('fixed_sop_bytes')or hashlib.sha256(fixed).hexdigest()!=R53_FIXED_SOP_SHA:
            raise ValueError('fixed_sop_blob')
        review_path=R53_REVIEW_DIR+'/review-receipt.json'
        review_raw=git('cat-file','blob',R53_FIXED_COMMIT+':'+review_path)
        if hashlib.sha256(review_raw).hexdigest()!=source_binding.get('historical_r6_review_receipt_sha256'):raise ValueError('review_receipt_hash')
        review=json.loads(review_raw)
        for name,digest in review['files'].items():
            if name not in {'INPUT_SOURCES.json','final.md','native-init.json','native-result-meta.json','process.json'}:
                raise ValueError('review_file_name')
            raw=git('cat-file','blob',R53_FIXED_COMMIT+':'+R53_REVIEW_DIR+'/'+name)
            if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('review_file_hash')
        subject=git('cat-file','blob',R53_FIXED_COMMIT+':'+R53_REVIEW_DIR+'/INPUT_SOURCES.json')
        if (hashlib.sha256(subject).hexdigest()!=source_binding.get('historical_r6_review_input_sources_sha256')
          or review.get('subject_sha256')!=source_binding.get('historical_r6_review_input_sources_sha256')):raise ValueError('review_subject_hash')
        final=git('cat-file','blob',R53_FIXED_COMMIT+':'+R53_REVIEW_DIR+'/final.md').decode('utf-8')
        lines=[x.strip()for x in final.splitlines()if x.strip()]
        if lines[0]!='# Verdict: **GO**'or lines[-2:]!=['INPUT_SOURCES.json SHA256: '+review['subject_sha256'],'Blockers: 0']:
            raise ValueError('original_review_not_GO')
        cold_raw=source_file(root,R53_COLD_READ,16384);pointer=source_file(root,R53_POINTER_RAW,4096)
        if (hashlib.sha256(cold_raw).hexdigest()!=R53_COLD_READ_SHA or receipt.get('cold_read_receipt_sha256')!=R53_COLD_READ_SHA
          or hashlib.sha256(pointer).hexdigest()!=R53_POINTER_RAW_SHA or receipt.get('pointer_sha256')!=R53_POINTER_RAW_SHA
          or len(pointer)!=receipt.get('pointer_bytes')):
            raise ValueError('original_evidence_hash')
        cold=json.loads(cold_raw)
        if cold.get('merge_commit')!=R53_FIXED_COMMIT or R53_FIXED_COMMIT.encode()not in pointer:raise ValueError('original_evidence_commit')
        binding={'fixed_commit':R53_FIXED_COMMIT,'tag_object':R53_FIXED_TAG_OBJECT,'fixed_sop_sha256':hashlib.sha256(fixed).hexdigest(),'current_sop_sha256':hashlib.sha256(sop).hexdigest(),'historical_r6_review_subject_sha256':review['subject_sha256'],'current_change_review_verified':False}
        parts=fixed.split(b'\n\n',2)
        candidate=parts[0]+b'\n\n'+R53_HEADER_CANDIDATE.encode()+b'\n\n'+parts[2]
        if sop==candidate:
            phase='HEADER_PUBLICATION_PENDING'
        elif fixed==sop:phase='GIT_SINGLE_CANONICAL_EFFECTIVE'
        else:
            issues.append('sop_unpublished_amendment_claimed_current');phase='GIT_FIXED_CANONICAL_CURRENT_AMENDMENT_UNPUBLISHED'
    except (OSError,ValueError,KeyError,TypeError,UnicodeError,IndexError,subprocess.SubprocessError):
        issues.append('r53_effective_authority_original_evidence')
    return phase,binding,issues

def stale_authority_issues(name,text):
    """Reject current authority claims, while keeping history and amendment candidates."""
    if name=='SOP.md':return []
    current=body_without_code(text)
    if name=='docs/HISTORY.md':
        current=current.split('\n## 原导入',1)[0]+('\n## 当前权威来源'+current.split('\n## 当前权威来源',1)[1]if'\n## 当前权威来源'in current else'')
    if name=='docs/HANDOFF.md':current=current.split('\n## A0历史',1)[0]
    forbidden=(r'Drive为规则源',r'以Drive[^。\n]{0,12}为准',r'Git[^。\n]{0,8}(?:为|是|仍是)候选',r'切换全文回读前[^。\n]*(?:Drive|规则源)')
    issues=['stale_active_rule_authority:'+name]if any(re.search(p,current)for p in forbidden)else[]
    definitions=re.findall(r'唯一(?:人读)?当前[：:]([^。；;\n]+)',current)
    only='[02](https://drive.google.com/file/d/'+CURRENT_ID+'/view)'
    if (name=='docs/CURRENT_STATE.md'and definitions!=[only])or any(v.strip()!=only for v in definitions):
        issues.append('r53_unique_current_02:'+name)
    return issues

def current_source_pin_record(pins):
    raw=(json.dumps(pins,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
    return {'schema':'qf.r53.entry-source-pins.v1','files_count':len(pins),'files_sha256':hashlib.sha256(raw).hexdigest()}

def validate(root,check_record=True):
    """R53 offline entry only; actual Git/Drive adoption is never inferred."""
    root=Path(root).resolve();issues=[];pins=[];texts={};links=0;external=[]
    bounds=dict(CAPS,**{'ROLES_SCOREBOARD.md':8192,'tools/validate_current_entry.py':50000})
    support=('tools/validate_current_entry.py','tests/test_entry_contract.py','tests/test_r44_entry_contract.py',
      'tests/test_r53_entry_docs.py','tools/pipeline_diagram.py','tools/check_repository_budget.py',
      '.github/workflows/entry-contract.yml','docs/sop/R53_MERGE_DIFF.md',R53_DRIVE_MAP,R53_AUTHORITY_RECEIPT,R53_AUTHORITY_BINDING,R53_COLD_READ,R53_POINTER_RAW,R53_ARCHIVE+'/docs/ENTRY_SOURCE_INDEX.json')
    for name in (*ACTIVE_DOCS,*support):
        try:
            raw=source_file(root,name,bounds.get(name,32768));text=raw.decode('utf-8')
            if raw.startswith(b'\xef\xbb\xbf')or b'\0'in raw:raise ValueError('encoding')
            texts[name]=text;pins.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
        except(OSError,ValueError,UnicodeError)as exc:issues.append('entry_read:'+name+':'+type(exc).__name__)
    a=texts.get('AGENTS.md','');roles=texts.get('ROLES_SCOREBOARD.md','');pipeline=texts.get('PIPELINE.md','');sop=texts.get('SOP.md','')
    if len(a.splitlines())>5 or not all(x in a for x in ('按AGENTS.md续接quant-fabric','/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json',CURRENT_ID,'SOP.md','ROLES_SCOREBOARD.md','PIPELINE.md')):issues.append('r53_agents_contract')
    if 'ENTRY_SOURCE_INDEX'in a or (root/'docs/ENTRY_SOURCE_INDEX.json').exists():issues.append('active_entry_index_retired')
    if '现役规则取'not in texts.get('docs/VERSION_RELATIONSHIP.md','')or '1927历史切换回证'not in texts.get('docs/VERSION_RELATIONSHIP.md',''):issues.append('r6_version_navigation_phase')
    if len(texts.get('CLAUDE.md','').splitlines())!=1 or 'ROLES_SCOREBOARD.md#代码审查claude'not in texts.get('CLAUDE.md',''):issues.append('r53_claude_navigation')
    try:
        code=roles[roles.index('## 代码审查Claude\n'):roles.index('\n### 固定反例集')].rstrip()
        audit=roles[roles.index('## Claude·独立审计\n'):roles.index('\n## 计分与身份')].rstrip()
        if hashlib.sha256(code.encode()).hexdigest()!=R53_CODE_SHA or hashlib.sha256(audit.encode()).hexdigest()!=R53_AUDIT_SHA:issues.append('r53_owner_claude_verbatim')
        table=roles[roles.index('### 固定反例集'):roles.index('## Claude·独立审计')]
        rows=re.findall(r'^\|([1-9][0-9]?)\|([^|]+)\|$',table,re.M)
        if len(rows)!=10:issues.append('r53_counterexample_count')
        if [int(n)for n,_ in rows]!=list(range(1,11))or[v for _,v in rows]!=R53_EXPECTED_CASES:issues.append('r53_counterexample_content')
    except ValueError:issues.append('r53_owner_claude_sections')
    current_roles=roles.split('## 代码审查Claude')[0]
    if any(x in current_roles for x in ('|巡检/Dot|','|原驻场/CodeBuddy|','|Jev|','串行承接Main租约')):issues.append('retired_roles_current')
    if '研究工蜂一号＋唯一Main'not in current_roles or '随Windows退出转历史'not in current_roles:issues.append('r53_role_scope')
    if any(x in pipeline for x in ('Mini待接替','工蜂D／','接替(S32)','ARM64到场')):issues.append('r53_pipeline_stale')
    try:
        rules=rule_sentences(sop)
        if len(rules)!=37:issues.append('r53_rule_count')
        by_id=dict(rules)
        issues.extend(drive_subclause_issues(texts.get(R53_DRIVE_MAP,''),by_id,roles,sop))
        r5={2:('最后调用、当前进程与版本、实际加载、在途、task、锁、租约、outbox及已知和未知副作用',),3:('沿固定包独写Windows现场','共享发布与治理'),4:('模型四层、原证和能力日期按ROLES记录','未核UNKNOWN'),6:('扫描既有batch只证取件','OOS及最终留出调参或凑产量','同输入串行基线、2通过再4金丝雀'),7:('不假定为连续传输序号','未知接受先查原回执且不盲重算'),10:('通信须沿已登记producer可信HTTPS','一次性导出仅在受限工件传输不可用时','固定小附件及唯一命令','不向真人派工程','UIA、自动UAC等平台拒绝不绕过'),11:('源码实收字节','独立写面PR和确定性CI','原认证取件','暂存核包冒烟','任务边界单实例CAS'),14:('原机器账为源而Hub同源投影仅作视图','无在途且无有效等待超过可配120分钟即判停摆'),15:('本人真实交易回执','ACK、回测、组件和页面不代业务','TEST与经济分列'),16:('资格、身份、配置、账与数据库分开','一个交易账户只有一个下单写者'),17:('Git仅存源码','前三行依次为做了什么、结果、下一步','不堆长hash、PID或机器路径','不删首阻、UNKNOWN或源时刻'),28:('Git与运行物均须禁用或隔离、恢复实测、满14完整日且无引用且恢复资料独立保管后依原授权移除','Jev仅按R53明确退役例外'),29:('入口只引规则编号且不复制至少20字的完整规则句','00与检查器同批迁移','原Drive固定ID不变'),36:('须经Claude·独立审计GO，获GO前不得发布或采用该降级','其他新议题或Owner新增按ROLES适用审查后发布采用')}
        for number,needles in r5.items():
            if any(x not in by_id[number]for x in needles):issues.append('r5_preserved_boundary:S'+str(number))
        r6={2:('再处理首断点、更新原账与01/02并登记候选',),10:('停领取同此限定',),17:('02从同一状态JSON串行替换不超3000B','不复制每次前像'),19:('同因两小时无新证','换有据可检验路线'),20:('同一经济候选修订链','L2及适用多重检验','至少14天成本后为正的前向影子','中枢模拟同向','Owner依既有准入启用小额实盘','启用、成交及经济结果另列','诊断包不得晋级'),21:('反馈真实改变决定并采用','采用后可比窗改善','每实测CPU小时合格候选数周环比提升','改变、采用、改善分证','NO_CHANGE不升改变决定等级'),22:('真实任务与覆盖记录','24小时无人催续','72小时零MacBook','7天仅资金或方向需Owner介入','观察按原起点收证且到时不自动通过','故障与无证空档不靠重开时钟洗掉','业务、恢复与改进实运转且连续72小时零MacBook才退应急','停工不算'),28:('删除密钥并归档非秘密配置',),30:('原scope有限恢复按已登记首次执行时刻计24小时且不重置','到期未恢复须在真实隔离与准入下运行包含修复的固定版keyless TEST','新TEST仅证明补丁并与原事故、账和观察窗分别保留'),36:('R53令立即吸收',)}
        for number,needles in r6.items():
            if any(x not in by_id[number]for x in needles):issues.append('r6_preserved_boundary:S'+str(number))
        if '不得跨源等同'not in by_id[7]or'sequence=trade_id'in by_id[7]:issues.append('feedback_identity_cross_source')
        for number,needles in {16:('真钱默认关闭','不读取交易密钥'),23:('1倍','50USDT'),25:('资本不超500USDT','单策略保证金不超分配资本20%','单币不超40%','单笔不超10%','杠杆不超3倍','本轮另维持1倍且单笔名义不超50USDT','UTC日界','日亏5%','回撤20%','持续管理存量'),26:('API禁提现','先查原单','平仓不反向开仓','限实际出口IP','对账异常停新开','未知订单不换ID盲重下')}.items():
            if any(x not in by_id[number]for x in needles):issues.append('money_boundary:S'+str(number))
        for number,needles in {3:('保护214','Host','Guard','现役FT'),4:('实际能力、授权、采用和签名',),6:('两次自然触发','受控在途恢复','不人工造批','不复活旧一次性试验帽'),8:('lookahead','recursive','同冻结输入','不得签策略包或入L4'),9:('4096条','8192传输','8000000B','80%告警','七天预计净产量余量'),11:('资金、账户、风控、订单写者、密钥及改变这些边界的规则走完整分证',),24:('五折walk-forward','双倍成本仍正','lookahead','recursive'),27:('不给私钥','Google授权','只读投影凭证不得扩成发布或命令权限','配置原文核收后纳入tools/cloud固定版本'),32:('不迁214',),34:('工具等待、平台中断和任务结束据日志分记且未知就写UNKNOWN',)}.items():
            if any(x not in by_id[number]for x in needles):issues.append('preserved_boundary:S'+str(number))
    except(ValueError,KeyError):rules=[];issues.append('rules_invalid')
    if ('Drive为规则源' in a or '1SR8lu9WQPY_FmWORr02Z9kGjUD7Afavr' in a
            or R53_EVENT_FOLDER not in a or not all(x in a for x in ('Main','只读代码审查','云切片','Git SOP'))):
        issues.append('r53_active_authority_and_role_routes')
    try:
        phase,authority_binding,authority_issues=effective_sop_authority(root,json.loads(texts[R53_AUTHORITY_RECEIPT]),sop.encode())
        issues.extend(authority_issues)
    except (KeyError,ValueError,TypeError):
        phase='UNKNOWN_UNVERIFIED';authority_binding={};issues.append('r53_effective_authority_original_evidence')
    for name in ACTIVE_DOCS:issues.extend(stale_authority_issues(name,texts.get(name,'')))
    for directory in R53_ENGINEERING_DIRS:
        path=root/directory
        if not path.is_dir()or path.is_symlink()or not path.resolve().is_relative_to(root):issues.append('engineering_directory_missing:'+directory)
    if 'Main排他公告'in a or '[S33排他规范](SOP.md)'not in a:issues.append('r53_main_exclusion_link')
    mac=root/'adapters/macos'
    if mac.exists()or'没有 `adapters/macos/`'not in texts.get('docs/ENGINEERING_CORE.md',''):issues.append('r53_macos_adapter_status')
    ci=texts.get('.github/workflows/entry-contract.yml','')
    if "- 'docs/**'"not in ci:issues.append('r53_ci_docs_scope')
    if not re.search(r'^\s+fetch-depth: 0$',ci,re.M):issues.append('r53_current_ci_full_history')
    for name in ('tools/check_repository_budget.py','tests/test_pipeline_diagram.py','tools/r53_status_projection.py','tests/test_r53_status_projection.py'):
        if "- '"+name+"'"not in ci:issues.append('r53_ci_trigger:'+name)
    if 'python3 -I -B tests/test_pipeline_diagram.py -v'not in ci:issues.append('r53_ci_pipeline_tests')
    for command,reason in (('python3 -I -B -S tests/test_r53_review_workflow.py -v','r53_ci_review_workflow_tests'),('python3 -I -B tests/test_r40_windows_board.py -v','r53_ci_dashboard_tests'),('python3 -I -B -S tests/test_r53_review_receipt_gate.py -v','r53_ci_review_gate_tests')):
        if command not in ci:issues.append(reason)
    for name in ('README.md','PIPELINE.md','ROLES_SCOREBOARD.md','AGENTS.md','CLAUDE.md'):
        text=body_without_code(texts.get(name,''))
        text=re.sub(r'(?ms)^## 命名对照\n.*?(?=^## |\Z)','',text)
        text=re.sub(r'`[^`]*`|https://[^\s)]+|(?m:^>.*$)','',text)
        if any(word in text for word in ('研究工蜂·一号','研究工峰','Mini待接替','工蜂D／')):
            issues.append('r53_active_display_spelling:'+name)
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
                if not file.resolve().is_relative_to(root)or not file.is_file()or file.is_symlink():issues.append('local_link_target:'+name+':'+parts.path)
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
    result={'schema':'qf.current-entry-validation.r53','ok':not issues,'issues':issues,'files':pins,'rules':len(rules),
      'authority_phase':phase,'authority_binding':authority_binding,'entry_step0_complete':False,
      'header_publication_status':{'HEADER_PUBLICATION_PENDING':'PENDING_NEW_FIXED_TAG_COLD_READ_AND_DRIVE_FULL_READBACK','GIT_SINGLE_CANONICAL_EFFECTIVE':'NO_HEADER_CANDIDATE'}.get(phase,'UNKNOWN'),'business_or_consumer_adoption':False,
      'online_link_readback_verified':False,'local_link_targets_checked':links,'external_links':external,
      'historical_acceptance_reclassified':False,'scope':'C1_offline_entry_only_no_Drive_pointer_write'}
    if check_record:
        try:
            record=json.loads(source_file(root,'docs/DOCS_ENTRY_VALIDATION.json',32768))
            if type(record)is not dict:raise ValueError('record_shape')
            expected=current_source_pin_record(pins)
            if (set(record)!=set(expected)or any(type(record[k])is not type(v)or record[k]!=v for k,v in expected.items())):
                issues.append('author_validation_pin_record_drift')
        except(OSError,ValueError,UnicodeError):issues.append('validation_record_read')
        result['ok']=not issues
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--write-record',action='store_true');p.add_argument('--quiet',action='store_true');a=p.parse_args()
    result=validate(a.root,check_record=not a.write_record)
    if a.write_record and result['ok']:
        root=a.root.resolve();target=root/'docs/DOCS_ENTRY_VALIDATION.json'
        if target.is_symlink()or target.parent.resolve()!=root/'docs':raise ValueError('unsafe_validation_record_target')
        raw=(json.dumps(current_source_pin_record(result['files']),ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
        fd,name=tempfile.mkstemp(prefix='.entry-validation-',dir=target.parent)
        try:
            with os.fdopen(fd,'wb')as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
            os.replace(name,target)
        finally:
            if os.path.exists(name):os.unlink(name)
    raw=(json.dumps(result,ensure_ascii=False,sort_keys=True)+'\n').encode()
    if a.quiet:
        output={k:result[k]for k in ('ok','issues','authority_phase','authority_binding','entry_step0_complete','header_publication_status','business_or_consumer_adoption','online_link_readback_verified')}
        output.update(schema='qf.r53.entry-report-index.v1',representation='FULL_REPORT_INDEX_NOT_BODY',files=current_source_pin_record(result['files']),full_report_bytes=len(raw),full_report_sha256=hashlib.sha256(raw).hexdigest())
        sys.stdout.buffer.write((json.dumps(output,ensure_ascii=False,sort_keys=True)+'\n').encode())
    else:sys.stdout.buffer.write(raw)
    return int(not result['ok'])
if __name__=='__main__':raise SystemExit(main())
