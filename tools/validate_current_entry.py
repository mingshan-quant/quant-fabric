#!/usr/bin/env python3
"""Offline existence, size, link and stale-state checks; no authority records."""
import argparse
from datetime import datetime, timezone
import json,re,stat
from pathlib import Path,PurePosixPath
from urllib.parse import urlsplit,unquote
CURRENT_ID='1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl'
CAPS={'SOP.md': 10000,'AGENTS.md':2048,'CLAUDE.md':2048,'README.md':4096,
 'ROLES_SCOREBOARD.md':5000,'PIPELINE.md':3000,'docs/CURRENT_STATE.md':1024,'docs/ENGINEERING_CORE.md':2048}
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

def body_without_code(text):
    return re.sub(r'(?ms)^(```|~~~)[^\n]*\n.*?^\1[^\n]*$', '', text)

def local_anchors(text):
    counts={};result=set()
    for label in re.findall(r'^#{1,6}\s+(.+?)\s*#*$',body_without_code(text),re.M):
        slug=re.sub(r'[^\w\s-]','',label.lower()).strip().replace(' ','-')
        n=counts.get(slug,0);counts[slug]=n+1;result.add(slug if not n else slug+'-'+str(n))
    result.update(re.findall(r'<a\s+(?:id|name)=["\']([^"\']+)["\']',text))
    return result

CURRENT_DOCS=('AGENTS.md','CLAUDE.md','SOP.md','ROLES_SCOREBOARD.md','README.md',
 'PIPELINE.md','docs/ENGINEERING_CORE.md','docs/CURRENT_STATE.md','docs/HISTORY.md')
CURRENT_CAPS=dict(CAPS,**{'ROLES_SCOREBOARD.md':5000,'README.md':4096})

def validate(root,check_record=True):
    """Check bounded navigation only; check_record is an ignored caller compatibility argument."""
    root=Path(root).resolve();issues=[];pins=[];texts={};links=0;external=[]
    for name in CURRENT_DOCS:
        try:
            raw=source_file(root,name,CURRENT_CAPS.get(name,16384))
            text=raw.decode('utf-8')
            if raw.startswith(b'\xef\xbb\xbf') or b'\0' in raw or not text.strip():
                raise ValueError('invalid_text')
            texts[name]=text
            pins.append({'path':name,'bytes':len(raw),'encoding':'utf-8'})
        except(OSError,ValueError,UnicodeError)as exc:
            issues.append('entry_read:'+name+':'+type(exc).__name__)
    if len(texts.get('AGENTS.md','').splitlines())>5:issues.append('agents_navigation')
    sop=texts.get('SOP.md','')
    # Operating clauses are numbered rules and their bullets; Owner prefaces are prose.
    clauses=[l for l in sop.splitlines() if re.match(r'^(?:S\d+\.|-\s)',l)]
    if not clauses or any(len(l)>150 for l in clauses):issues.append('sop_clause_length')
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
    return {'schema':'qf.current-entry-navigation.v1','ok':not issues,'issues':issues,'files':pins,
      'business_or_consumer_adoption':False,'online_link_readback_verified':False,
      'local_link_targets_checked':links,'external_links':external,'scope':'offline_navigation_only'}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    args=parser.parse_args();result=validate(args.root)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True));return int(not result['ok'])
if __name__=='__main__':raise SystemExit(main())
