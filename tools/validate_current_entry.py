#!/usr/bin/env python3
"""Offline bounded reads, links and stale-state checks; no authority records."""
import argparse
import json,re,stat
from pathlib import Path,PurePosixPath
from urllib.parse import urlsplit,unquote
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
 'PIPELINE.md','docs/ENGINEERING_CORE.md','docs/HISTORY.md','docs/REBUILD.md',
 'core/README.md','producer/INTERFACE.md','deploy/README.md','deploy/hermes/SOUL.md',
 'deploy/hermes/cron-hub-operations/SKILL.md',
 'deploy/hermes/quant-fabric-self-operating/references/hermes-version-audit-file-only.md',
 'docs/GPT_REVIEW.md','docs/CLAUDE_AUDIT.md','docs/CLAUDE_FIELD_CHECK.md','docs/OPERATING_BOUNDARIES.md',
 'tools/cloud/README.md','tools/cloud/start.md')

def retired_navigation_link(parts):
    """Keep old execution manuals out of current navigation; raw evidence is allowed."""
    path=unquote(parts.path)
    if parts.hostname=='github.com':
        match=re.fullmatch(r'/aba415319ming/quant-fabric/(?:blob|raw|tree)/([^/]+)/(.+)',path)
    elif parts.hostname=='raw.githubusercontent.com':
        match=re.fullmatch(r'/aba415319ming/quant-fabric/([^/]+)/(.+)',path)
    else:return False
    if not match:return False
    ref,name=match.groups()
    if name in ('docs/ENTRY_SOURCE_INDEX.json','docs/VERSION_RELATIONSHIP.md'):return True
    retired={
        ('6959856e05ef37fe73bd5867a85218bdd028ccdd','docs/HISTORY.md'),
        ('6959856e05ef37fe73bd5867a85218bdd028ccdd','AGENTS.md'),
        ('6959856e05ef37fe73bd5867a85218bdd028ccdd','SOP.md'),
        ('d2f3c247dbced0cfd10532d7f83d0738b2d144c0','producer/INTERFACE.md')}
    return (ref,name) in retired or name.startswith('docs/archive/entry-pre-')

def link_closure_issues(plain):
    """Scan each inline link destination the way GFM does (CommonMark 6.3).

    Only a ']' that closes an unescaped '[' outside inline code starts a link.
    A full-width '）' is an ordinary destination character: a pointer ending
    in it either never closes (no link at all) or swallows the prose behind
    it. A '）' that is merely the last character of a closed URL stays legal.
    """
    found=[]
    plain=re.sub(r'(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)',lambda m:' '*len(m.group(0)),plain)
    def escaped(i):
        n=0
        while i-n-1>=0 and plain[i-n-1]=='\\':n+=1
        return n%2==1
    def opened(p):
        depth=0;i=p-1
        while i>=0 and plain[i]!='\n':
            if plain[i] in '[]' and not escaped(i):
                if plain[i]==']':depth+=1
                elif not depth:return True
                else:depth-=1
            i-=1
        return False
    for m in re.finditer(r'\]\(',plain):
        if escaped(m.start()) or not opened(m.start()):continue
        j=m.end();n=len(plain)
        ws=re.compile(r'[ \t]*(?:\n[ \t]*)?')
        j=ws.match(plain,j).end()
        if j<n and plain[j]=='<':
            k=j+1
            while k<n and plain[k] not in '<>\n':k+=2 if plain[k]=='\\' else 1
            if k>=n or plain[k]!='>':found.append('link_unclosed');continue
            dest=plain[j+1:k];j=k+1
        else:
            k=j;depth=0
            while k<n:
                c=plain[k]
                if ord(c)<=0x20 or c=='\x7f':break
                if c=='\\':k+=2;continue
                if c=='(':depth+=1
                elif c==')':
                    if not depth:break
                    depth-=1
                k+=1
            dest=plain[j:k];j=k
        j=ws.match(plain,j).end()
        if j<n and plain[j] in '"\'(':
            close={'"':'"',"'":"'",'(':')'}[plain[j]];k=plain.find(close,j+1)
            j=k+1 if k>=0 else n
            j=ws.match(plain,j).end()
        if j>=n or plain[j]!=')':found.append('link_unclosed');continue
        # Closed, yet sentence punctuation follows a '）' inside the target.
        if re.search(r'）[。，；：、]',dest):found.append('link_fullwidth_close')
    return sorted(set(found))

def validate(root,check_record=True):
    """Check bounded navigation only; check_record is an ignored caller compatibility argument."""
    root=Path(root).resolve();issues=[];pins=[];texts={};links=0;external=[]
    for name in CURRENT_DOCS:
        try:
            raw=source_file(root,name)
            text=raw.decode('utf-8')
            if raw.startswith(b'\xef\xbb\xbf') or b'\0' in raw or not text.strip():
                raise ValueError('invalid_text')
            texts[name]=text
            pins.append({'path':name,'bytes':len(raw),'encoding':'utf-8'})
        except(OSError,ValueError,UnicodeError)as exc:
            issues.append('entry_read:'+name+':'+type(exc).__name__)
    active=set(CURRENT_DOCS)-{'docs/HISTORY.md'}
    for name,text in texts.items():
        plain=body_without_code(text)
        if name in active:
            if re.search(r'Drive为规则源|Git为候选|入口修订候选|本版入口仍是候选|根SOP仍是候选|切换全文回读前',plain):
                issues.append('stale_active_state:'+name)
        issues.extend(x+':'+name for x in link_closure_issues(plain))
        for label,target in re.findall(r'\[([^\]]+)\]\(([^)]+)\)',plain):
            target=target.strip('<>');parts=urlsplit(target)
            if parts.scheme or parts.netloc:
                if parts.scheme!='https' or not parts.hostname:
                    issues.append('external_link_scheme:'+name)
                if retired_navigation_link(parts):
                    issues.append('retired_entry_dependency:'+name+':'+target)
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
                if normalized.relative_to(root).as_posix() in ('docs/ENTRY_SOURCE_INDEX.json','docs/VERSION_RELATIONSHIP.md'):
                    issues.append('retired_entry_dependency:'+name)
                if parts.fragment:
                    target_name=normalized.relative_to(root).as_posix()
                    # Reuse this run's bounded, validated entry text for anchors.
                    target_text=texts[target_name] if target_name in texts else source_file(root,target_name).decode('utf-8')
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
