#!/usr/bin/env python3
"""Offline bounded reads, links and stale-state checks; no authority records.

--strict also keeps volatile text (comment links, other issue/PR numbers, dates,
model names, build state) out of the rule documents; the default run is unchanged."""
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

def body_without_code(text,keep_lines=False):
    # keep_lines blanks fenced code but keeps its line count, so reports cite source lines.
    return re.sub(r'(?ms)^(```|~~~)[^\n]*\n.*?^\1[^\n]*$',
        lambda m:'\n'*m.group(0).count('\n') if keep_lines else '', text)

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
 'docs/GPT_REVIEW.md','docs/CLAUDE_AUDIT.md','docs/CLAUDE_FIELD_CHECK.md','docs/GLOSSARY.md',
 'tools/cloud/README.md','tools/cloud/start.md')

# Rule documents hold long-lived rules only. Current state lives in the queue #233 body;
# dated quotes and old cases live in docs/HISTORY.md, which is deliberately not listed here.
RULE_DOCS=('README.md','AGENTS.md','CLAUDE.md','SOP.md','PIPELINE.md','ROLES_SCOREBOARD.md',
 'docs/CLAUDE_AUDIT.md','docs/CLAUDE_FIELD_CHECK.md','docs/GPT_REVIEW.md','docs/overview.md',
 'docs/GLOSSARY.md')
VOLATILE_CHECKS=(
 # A link or REST path to one comment, review or review thread.
 ('volatile_comment_link','评论链接',re.compile(
  r'issuecomment-\d+|/issues/comments/\d+|discussion_r\d+|pullrequestreview-\d+')),
 # Any issue/PR number except the queue itself.
 ('volatile_issue_ref','#233以外的issue/PR编号',re.compile(
  r'(?<![&A-Za-z0-9_])#(?!233(?!\d))\d{3,5}(?!\d)|/(?:issues|pull)/(?!233(?!\d))\d+')),
 # 11/23, 12/02 18:00, 11-23 04:34, 2026-12-02, 2026.11, 2025 Q4, 12月, 12月3日.
 # Bare clock times and "每月1日" are recurring schedules, not calendar dates.
 ('volatile_date','日期、带日期的时刻或日历版本号',re.compile(
  r'(?<![\d/.])(?:0[1-9]|1[0-2])/(?:0[1-9]|[12]\d|3[01])(?![\d/])(?:\s+\d{1,2}:\d{2})?'
  r'|(?<![\d-])(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\s+\d{1,2}:\d{2}'
  r'|(?<![\dA-Za-z])20[2-9]\d(?:年(?:\d{1,2}月(?:\d{1,2}[日号])?)?|\s?Q[1-4]|[-/.]\d{1,2}(?:[-/.]\d{1,2})?)'
  r'|(?<![\d.])(?:1[0-2]|0?[1-9])月(?:\d{1,2}[日号]?)?(?!\d)')),
 ('volatile_model_name','模型或档位名',re.compile(
  r'(?<![A-Za-z])(?:Opus|Sonnet|Haiku|Fable|Astra|Ultra|xhigh)(?![A-Za-z])'
  r'|(?<![A-Za-z])GPT-?\d+(?:\.\d+)?|档(?:high|medium|low|max)(?![A-Za-z])',re.I)),
 ('volatile_build_state','建设状态词',re.compile(
  r'待实现|待建(?!立)|未接(?![受续收到触])|尚未装|已合未装|当前无读者')),
)
VOLATILE_FIX='易变内容移到#233正文或docs/HISTORY.md；确需保留的，在VOLATILE_ALLOW按文件写原句与理由'
# Deliberate exceptions: {rule document: {exact text as it appears in that file: reason}}.
# The exact text must contain the whole reported match. An entry whose text has left the
# file is reported, so the list cannot outlive what it excuses.
VOLATILE_ALLOW={
 'ROLES_SCOREBOARD.md':{
  '①②④用Opus档high，③用Sonnet档medium，不用max':
   'Main每次调用代码审查都要照这句选档，替代规则也以它为触发条件；只此一处',
 },
}

def validate_volatile(root,allow=None):
    """Strict rule-text check for RULE_DOCS only; reads nothing else and proves no adoption."""
    root=Path(root).resolve();allow=VOLATILE_ALLOW if allow is None else allow
    issues=[];counts={}
    for name in sorted(set(allow)-set(RULE_DOCS)):
        issues.append('volatile_allow_unused:'+name+' → 不是规则文档，删掉这条例外')
    for name in RULE_DOCS:
        try:plain=body_without_code(source_file(root,name).decode('utf-8'),keep_lines=True)
        except(OSError,ValueError,UnicodeError)as exc:
            issues.append('entry_read:'+name+':'+type(exc).__name__);continue
        for kept,reason in allow.get(name,{}).items():
            if not kept.strip() or not str(reason).strip():
                issues.append('volatile_allow_reason:'+name+':'+kept+' → 例外须有原句和理由');continue
            if kept not in plain:
                issues.append('volatile_allow_unused:'+name+':'+kept+' → 原句已不在文件，删掉这条例外')
            plain=plain.replace(kept,re.sub(r'[^\n]',' ',kept))
        for number,line in enumerate(plain.split('\n'),1):
            for code,label,pattern in VOLATILE_CHECKS:
                for match in pattern.finditer(line):
                    item=code+':'+name+':'+str(number)+':'+match.group(0)+' → '+label+'，移到#233正文或docs/HISTORY.md'
                    if item in issues:continue
                    issues.append(item);per=counts.setdefault(name,{});per[code]=per.get(code,0)+1
    return {'schema':'qf.rule-docs-volatile.v1','ok':not issues,'issues':issues,'counts':counts,
      'fix':VOLATILE_FIX,'scope':'offline_rule_text_only'}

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

def validate(root,check_record=True,strict=False):
    """Check bounded navigation only; check_record is an ignored caller compatibility argument.

    strict adds validate_volatile's issues; without it the reads and the result are unchanged."""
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
    result={'schema':'qf.current-entry-navigation.v1','ok':not issues,'issues':issues,'files':pins,
      'business_or_consumer_adoption':False,'online_link_readback_verified':False,
      'local_link_targets_checked':links,'external_links':external,'scope':'offline_navigation_only'}
    if strict:
        volatile=validate_volatile(root)
        issues+=[x for x in volatile['issues'] if x not in issues]
        result.update(ok=not issues,volatile_counts=volatile['counts'],fix=volatile['fix'])
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--strict',action='store_true',help='also reject volatile text in the rule documents')
    args=parser.parse_args();result=validate(args.root,strict=args.strict)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True));return int(not result['ok'])
if __name__=='__main__':raise SystemExit(main())
