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

def authority_issues(index,sop):
    issues=[];rules=index.get('rules',{});a=index.get('authority',{});navigation=index.get('navigation',{})
    if index.get('schema')!='qf.current-entry.v4':issues.append('index_schema')
    version=re.search(r'^版本：([^；\n]+)',sop.decode('utf-8'),re.M)
    if (rules.get('path')!='SOP.md'or version is None or rules.get('version')!=version[1]
        or rules.get('sha256')!=hashlib.sha256(sop).hexdigest()):issues.append('rules_version_or_hash')
    try:
        if rules.get('rule_count')!=len(rule_sentences(sop.decode('utf-8'))):issues.append('rules_count_index')
    except (ValueError,UnicodeError):issues.append('rules_invalid')
    phase=a.get('phase');current=a.get('current',{})
    if phase=='TRANSITION_READY':
        if (current!={'kind':'DRIVE_FIXED_ID','file_id':SOP_ID}or a.get('candidate')!={'kind':'GIT_ROOT_FILE','path':'SOP.md'}
            or a.get('cutover_receipt')!='NOT_EXECUTED'):issues.append('transition_authority')
    elif phase=='GIT_ACTIVE':
        if (current.get('kind')!='GIT_FIXED_RULES'or current.get('path')!='SOP.md'
            or not re.fullmatch('[0-9a-f]{40}',current.get('commit',''))
            or current.get('sha256')!=rules.get('sha256')or a.get('candidate') is not None
            or type(a.get('cutover_receipt'))is not dict
            or a['cutover_receipt'].get('fixed_drive_id')!=SOP_ID
            or a['cutover_receipt'].get('full_readback_sha256')is None
            or not re.fullmatch('[0-9a-f]{64}',a['cutover_receipt'].get('full_readback_sha256',''))
            or a['cutover_receipt'].get('consumer_readback')!='VERIFIED'):issues.append('active_authority_receipt')
    else:issues.append('authority_phase')
    if navigation.get('ai')!='AGENTS.md'or navigation.get('current_file_id')!=CURRENT_ID:issues.append('navigation_authority')
    history=index.get('history',{})
    if history.get('withdrawn_sop220')!='WITHDRAWN_NOT_ADOPTED':issues.append('withdrawn_sop_promoted')
    if not re.fullmatch('[0-9a-f]{40}',index.get('source_baseline','')):issues.append('source_baseline_not_fixed')
    return issues

def validate(root,check_record=True):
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
    if index.get('authority',{}).get('phase')=='GIT_ACTIVE':
        fixed=index['authority'].get('current',{}).get('commit','')
        try:
            def git(*args):return subprocess.check_output(['git','-C',str(root),'--no-replace-objects',*args],stderr=subprocess.DEVNULL,timeout=5)
            if git('cat-file','-t',fixed).strip()!=b'commit':raise ValueError('active_rules_commit_object')
            if not 0<int(git('cat-file','-s',fixed+':SOP.md'))<=16384:raise ValueError('active_rules_blob_bound')
            row=git('ls-tree','-z',fixed,'--','SOP.md').split(b'\0')
            if len(row)!=2 or not row[0].startswith((b'100644 blob ',b'100755 blob ')):raise ValueError('active_rules_regular_blob')
            if git('show',fixed+':SOP.md')!=texts['SOP.md'].encode('utf-8'):issues.append('active_rules_fixed_git_blob')
        except (OSError,ValueError,subprocess.SubprocessError):issues.append('active_rules_fixed_git_blob')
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

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--write-record',action='store_true');a=p.parse_args()
    result=validate(a.root,check_record=not a.write_record)
    if a.write_record and result['ok']:
        root=a.root.resolve();target=root/'docs/DOCS_ENTRY_VALIDATION.json'
        if target.is_symlink()or target.parent.resolve()!=root/'docs':raise ValueError('unsafe_validation_record_target')
        raw=(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
        fd,name=tempfile.mkstemp(prefix='.entry-validation-',dir=target.parent)
        try:
            with os.fdopen(fd,'wb')as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
            os.replace(name,target)
        finally:
            if os.path.exists(name):os.unlink(name)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True));return int(not result['ok'])
if __name__=='__main__':raise SystemExit(main())
