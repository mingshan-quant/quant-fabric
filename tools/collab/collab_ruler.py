#!/usr/bin/env python3
"""#1408 collaboration ruler: how batons pass among AI seats, measured from GitHub originals.

Read-only. Two steps, rerunnable by any seat for any window:
  python3 tools/collab/collab_ruler.py fetch --end 2026-12-15T14:45:00Z --days 7 --out DIR   # needs `gh` auth
  python3 tools/collab/collab_ruler.py measure --end 2026-12-15T14:45:00Z --days 7 --dir DIR  # offline
Inputs are raw REST payloads (issue comments, pulls, issues, Actions runs). All seats share one
GitHub account, so a seat is parsed from each comment's first line; unparsed comments stay
"未识别" and are reported, never guessed. A handoff "ask" is a request verb plus a seat name
(the name as written, not the invocation path); answered means the named seat posts later in
the same thread. Answers given elsewhere count as unanswered: read results as bounds.
Denominators (#1408/7738954648): PR arrivals, completions and their intersection are reported
separately; per-target ask rows include re-pings and do not sum to the distinct total. Non-GO
verdict counts are diagnostics only; quality is judged on a non-builder fixed defect set.
"""
import argparse, json, os, re, subprocess, sys, statistics, collections
from datetime import datetime, timezone, timedelta
CUT = START = None
def t(s): return datetime.fromisoformat(s.replace('Z','+00:00'))
SEATS = [  # (seat, family, regex on head text)
 ('Main','O', r'^(?:[A-Z_-]+\s*`?[0-9a-f]{7,40}`?[^｜|\n]*[｜|]\s*)?Main[（(｜|\s]'),
 ('GPT深审','O', r'GPT\s*深审'),
 ('Claude深审','A', r'Claude\s*深审'),
 ('GPT主聊天','O', r'GPT\s*(?:主聊天|对话|独立审计|（OpenAI)|^GPT[｜|]'),
 ('Claude主聊天','A', r'Claude\s*主聊天|Claude·独立审计|Claude\s*独立审计|Claude\s*项目对话|^独立审计|^Claude[｜|（(]'),
 ('Duet','A', r'^(?:[#*\s]*)Duet'),
 ('Dots','O', r'^(?:[#*\s]*)Dots?[｜|（(\s]'),
 ('云端Claude施工','A', r'云端\s*Claude|迁移线程|Claude·云端|Claude·目录迁移'),
 ('MacminiClaude','A', r'Mac\s*mini\s*Claude'),
 ('MiniCodex','O', r'Mac\s*mini\s*Codex|Mini\s*Codex|Codex\s*审查|Codex\s*批量'),
 ('Hermes','O', r'Hermes'),
]
def seat_of(c):
    if c['user']['login'].startswith('chatgpt-codex-connector'): return 'Codex连接器'
    b=c['body'].lstrip()
    if b.startswith('@codex review'): return 'codex触发'
    if b.startswith('<!--') and 'codex' in b[:40]: return 'Codex连接器'
    head=b[:160]
    head=re.sub(r'^(?:GO|NO-GO|NEEDS_EVIDENCE)\b[^｜|\n]*[｜|]\s*','',head)
    head=re.sub(r'^[#*\s]+','',head)
    for s,f,rx in SEATS:
        if re.search(rx,head[:60]): return s
    return '未识别'
FAM={s:f for s,f,_ in SEATS}; FAM.update({'Codex连接器':'O','codex触发':'?','未识别':'?'})
def q(xs,p):
    if not xs: return None
    xs=sorted(xs); k=(len(xs)-1)*p; f=int(k); c=min(f+1,len(xs)-1)
    return round(xs[f]+(xs[c]-xs[f])*(k-f),2)
def hrs(a,b): return (b-a).total_seconds()/3600
TARGET = {'Main':r'Main','GPT':r'GPT','Claude主聊天':r'Claude\s*主聊天','Claude深审':r'Claude\s*深审',
          'MacminiClaude':r'Mac\s*mini\s*Claude','云端Claude施工':r'云端\s*Claude','Hermes':r'Hermes'}
HANDOFF = re.compile(r'(?:请|交给?|转交?|点名|由|待)\s*(Main|GPT\s*(?:主聊天|深审)?|Claude\s*(?:主聊天|深审)|Mac\s*mini\s*Claude(?:\s*Code)?|云端\s*Claude(?:\s*施工位)?|Hermes)')
def tseat(name):
    name=re.sub(r'\s+','',name)
    if name.startswith('Main'): return {'Main'}
    if name=='GPT': return {'GPT主聊天','GPT深审'}
    if name.startswith('GPT主聊天'): return {'GPT主聊天'}
    if name.startswith('GPT深审'): return {'GPT深审'}
    if name.startswith('Claude主聊天'): return {'Claude主聊天'}
    if name.startswith('Claude深审'): return {'Claude深审'}
    if name.startswith('Macmini'): return {'MacminiClaude'}
    if name.startswith('云端'): return {'云端Claude施工'}
    if name.startswith('Hermes'): return {'Hermes'}
    return set()
NOCHANGE = re.compile(r'无变化|无新(?:证|增|事件|发现|问题|进展)?|未变|同上轮|无需新增|no change|nothing new|保持原观察|无需动作')
def measure(d):
    L=lambda n: json.load(open(os.path.join(d,n),encoding='utf-8'))
    C=[c for c in L('comments.json') if START<=t(c['created_at'])<CUT]
    P=L('pulls.json'); I=L('issues.json'); RUNS=L('runs.json')
    for c in C: c['seat']=seat_of(c); c['thread']=int(c['issue_url'].rsplit('/',1)[1]); c['t']=t(c['created_at'])
    out={'window_utc':[START.isoformat(),CUT.isoformat()],'comments':len(C)}
    vol=collections.Counter(c['seat'] for c in C); out['volume_by_seat']=dict(vol.most_common())
    by=collections.defaultdict(list)
    for c in sorted(C,key=lambda x:x['t']): by[c['thread']].append(c)
    out['threads_active']=len(by)
    # 1. baton gaps: next post by a different named seat in same thread
    gaps=[]; pair=collections.defaultdict(list); mono=0; total=0
    for th,cs in by.items():
        for a,b in zip(cs,cs[1:]):
            if a['seat'] in('未识别','codex触发') or b['seat'] in('未识别','codex触发'): continue
            total+=1
            if a['seat']==b['seat']: mono+=1; continue
            g=hrs(a['t'],b['t']); gaps.append(g); pair[(a['seat'],b['seat'])].append(g)
    out['baton_gap_h']={'n':len(gaps),'p50':q(gaps,.5),'p90':q(gaps,.9),'same_seat_followups_share':round(mono/max(total,1),3)}
    out['baton_gap_top_pairs']={f'{a}->{b}':{'n':len(v),'p50':q(v,.5),'p90':q(v,.9)} for (a,b),v in sorted(pair.items(),key=lambda kv:-len(kv[1]))[:10]}
    # 2. explicit handoffs: named target responds in same thread?
    resp=[]; dropped=0; reping=0; hand=0; per_target=collections.defaultdict(lambda:[0,0,[]])
    for th,cs in by.items():
        pending={}  # seat-set key -> first ask time
        for i,c in enumerate(cs):
            # resolve pending asks answered by this comment
            for key in list(pending):
                if c['seat'] in key:
                    resp.append(hrs(pending[key][0],c['t'])); per_target[pending[key][1]][2].append(resp[-1]); del pending[key]
            for m in set(HANDOFF.findall(c['body'][:4000])):
                ts=frozenset(tseat(m))
                if not ts or c['seat'] in ts: continue
                hand+=1; per_target[m.replace(' ','')][0]+=1
                if ts in pending: reping+=1
                else: pending[ts]=(c['t'],m.replace(' ',''))
        for key,(at,name) in pending.items():
            dropped+=1; per_target[name][1]+=1
    out['handoffs']={'asks':hand,'answered_in_thread':len(resp),'never_answered_in_thread':dropped,
                     'reping_before_answer':reping,'answer_h_p50':q(resp,.5),'answer_h_p90':q(resp,.9),
                     'answered_within_1h_share':round(sum(1 for r in resp if r<=1)/max(len(resp)+dropped,1),3)}
    # per-target rows count every ask including re-pings; they do not add up to the deduplicated total
    out['handoffs']['distinct_asks']=len(resp)+dropped
    out['handoffs_by_target_name_as_written']={k:{'asks_incl_repings':v[0],'distinct_unanswered':v[1],'p50_h':q(v[2],.5),'p90_h':q(v[2],.9)} for k,v in sorted(per_target.items(),key=lambda kv:-kv[1][0])}
    # 3. supervisory/scheduled posts with no new state
    sup={}
    for s in ('Duet','Dots','Claude深审','GPT深审'):
        xs=[c for c in C if c['seat']==s]
        sup[s]={'posts':len(xs),'no_change_marker_share':round(sum(1 for c in xs if NOCHANGE.search(c['body'][:600]))/max(len(xs),1),3)}
    out['scheduled_posts']=sup
    # 4. PR flow
    prs=[p for p in P if START<=t(p['created_at'])<CUT]                       # arrivals
    merged_all=[p for p in P if p.get('merged_at') and START<=t(p['merged_at'])<CUT]  # completions
    merged=[p for p in prs if p.get('merged_at') and t(p['merged_at'])<CUT]   # arrived and completed
    censored=[p for p in prs if not (p.get('merged_at') and t(p['merged_at'])<CUT) and not (p.get('closed_at') and t(p['closed_at'])<CUT)]
    o2m=[hrs(t(p['created_at']),t(p['merged_at'])) for p in merged_all]
    verdict=re.compile(r'^\s*(GO|NO-GO|NEEDS_EVIDENCE)\b')
    first_v=[];go2m=[];nogo_rounds=[]
    for p in prs:
        cs=by.get(p['number'],[])
        vs=[c for c in cs if verdict.match(c['body'])]
        if vs: first_v.append(hrs(t(p['created_at']),vs[0]['t']))
        nogo_rounds.append(sum(1 for c in vs if not c['body'].lstrip().startswith('GO')))
        gos=[c for c in vs if c['body'].lstrip().startswith('GO') and (not p.get('merged_at') or c['t']<=t(p['merged_at']))]
        if gos and p.get('merged_at'): go2m.append(hrs(gos[-1]['t'],t(p['merged_at'])))
    openp=[p for p in P if p['state']=='open']
    out['prs']={'created_in_window':len(prs),'merged_in_window':len(merged_all),'created_and_merged_in_window':len(merged),
        'created_still_open_at_cut':len(censored),
        'closed_unmerged':sum(1 for p in prs if p['state']=='closed' and not p.get('merged_at')),
        'open_to_merge_h_p50_all_merged':q(o2m,.5),'open_to_merge_h_p90_all_merged':q(o2m,.9),
        'with_verdict_comment':len(first_v),'open_to_first_verdict_h_p50':q(first_v,.5),'open_to_first_verdict_h_p90':q(first_v,.9),
        'last_go_to_merge_h_p50':q(go2m,.5),'last_go_to_merge_h_p90':q(go2m,.9),
        'nonGO_verdicts_per_pr_mean':round(statistics.mean(nogo_rounds),2) if nogo_rounds else None,
        'open_now':len(openp),'open_age_h_p50':q([hrs(t(p['created_at']),CUT) for p in openp],.5),'open_age_h_max':q([hrs(t(p['created_at']),CUT) for p in openp],1)}
    oi=[x for x in I if 'pull_request' not in x and x['state']=='open']
    idle=[hrs(t(x['updated_at']),CUT) for x in oi]
    out['issues_open_now']={'n':len(oi),'no_activity_24h':sum(1 for h in idle if h>24),'no_activity_72h':sum(1 for h in idle if h>72)}
    # 5. CI
    R=[r for r in RUNS if START<=t(r['created_at'])<CUT]
    concl=collections.Counter(r.get('conclusion') or r.get('status') for r in R)
    mins=[hrs(t(r['run_started_at']),t(r['updated_at']))*60 for r in R if r.get('run_started_at') and r.get('updated_at')]
    per_head=collections.Counter((r['head_sha'],r['name']) for r in R)
    out['ci']={'runs':len(R),'by_conclusion':dict(concl),'wall_minutes_sum':round(sum(mins)),'cancelled_share':round(concl.get('cancelled',0)/max(len(R),1),3),
               'same_head_same_workflow_reruns':sum(v-1 for v in per_head.values() if v>1),
               'by_event':dict(collections.Counter(r['event'] for r in R))}
    # 6. human relay proxy
    relay=re.compile(r'明山(?:转|贴|转发|转贴|转交|手动|一键)|一键(?:复制|指令)|转贴|人工转递')
    out['human_relay_mentions']=sum(1 for c in C if relay.search(c['body']))
    return out

def gh_list(path):
    raw=subprocess.run(['gh','api','--paginate',path],capture_output=True,text=True,check=True).stdout.strip()
    dec=json.JSONDecoder(); i=0; items=[]
    while i<len(raw):
        obj,i=dec.raw_decode(raw,i)
        while i<len(raw) and raw[i].isspace(): i+=1
        if isinstance(obj,list): items+=obj
        elif isinstance(obj,dict) and 'workflow_runs' in obj: items+=obj['workflow_runs']
    return items

def fetch(repo,d):
    os.makedirs(d,exist_ok=True); since=START.strftime('%Y-%m-%dT%H:%M:%SZ'); R=f'repos/{repo}'
    def keep(p): return any((p.get(k) or '')>=since for k in ('created_at','merged_at','closed_at')) or p['state']=='open'
    data={'comments.json':gh_list(f'{R}/issues/comments?since={since}&per_page=100'),
          'pulls.json':[p for p in gh_list(f'{R}/pulls?state=all&sort=created&direction=desc&per_page=100') if keep(p)],
          'issues.json':gh_list(f'{R}/issues?state=all&since={since}&per_page=100'),
          'runs.json':gh_list(f'{R}/actions/runs?created=%3E%3D{since}&per_page=100')}
    for n,v in data.items():
        with open(os.path.join(d,n),'w',encoding='utf-8') as f: json.dump(v,f)
    return {n:len(v) for n,v in data.items()}

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('step',choices=('fetch','measure'))
    ap.add_argument('--end',required=True); ap.add_argument('--days',type=float,default=7)
    ap.add_argument('--dir',default='.'); ap.add_argument('--out'); ap.add_argument('--repo',default='quant-fabric-labs/quant-fabric')
    a=ap.parse_args(); CUT=t(a.end); START=CUT-timedelta(days=a.days)
    res=fetch(a.repo,a.out or a.dir) if a.step=='fetch' else measure(a.dir)
    json.dump(res,sys.stdout,ensure_ascii=False,indent=1); print()
