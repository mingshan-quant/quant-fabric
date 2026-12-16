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
Edits (#1409/7740225875): REST keeps only the latest body. Creation time places a comment in the
window and in counts. A body edited before CUT is provable only from its last edit, yet it may
have stood from any moment in [created, last edit] (intermediate edits leave no trace); text we
cannot see is never inferred. Every time-ordered pairing (handoff answers, first verdict, last GO
before merge, baton gaps) orders by the last edit, and a pairing that could come out differently
anywhere in those intervals is reported as timing unknown, not as a success, a miss or a latency.
"""
import argparse, json, os, re, subprocess, sys, statistics, collections
from datetime import datetime, timezone, timedelta
CUT = START = None
def t(s): return datetime.fromisoformat(s.replace('Z','+00:00'))
SEATS = [  # (seat, family, regex on head text)
 ('Main','O', r'^Main(?:$|[（(\s])'),
 ('GPT深审','O', r'GPT\s*深审'),
 ('Claude深审','A', r'Claude\s*深审'),
 ('GPT主聊天','O', r'GPT\s*(?:主聊天|对话|独立审计|（OpenAI)|^GPT$'),
 ('Claude主聊天','A', r'Claude\s*主聊天|Claude·独立审计|Claude\s*独立审计|Claude\s*项目对话|^独立审计|^Claude(?:$|[（(])'),
 ('Duet','A', r'^Duet'),
 ('Dots','O', r'^Dots?(?:$|[（(\s])'),
 ('云端Claude施工','A', r'云端\s*Claude|Cloud\s*Claude|迁移线程|Claude·云端|Claude·目录迁移'),
 ('MacminiClaude','A', r'Mac\s*mini\s*Claude'),
 ('MiniCodex','O', r'Mac\s*mini\s*Codex|Mini\s*Codex|Codex\s*审查|Codex\s*批量'),
 ('Hermes','O', r'Hermes'),
]
def seat_of(c):
    if c['user']['login'].startswith('chatgpt-codex-connector'): return 'Codex连接器'
    b=c['body'].lstrip()
    if b.startswith('@codex review'): return 'codex触发'
    if b.startswith('<!--') and 'codex' in b[:40]: return 'Codex连接器'
    head=re.sub(r'^[#*\s]+','',b.split('\n',1)[0][:300])
    segs=[x.strip() for x in re.split(r'[｜|]',head)]
    if len(segs)<2: return '未识别'     # no signature segment: unknown, never guessed from the text
    # A seat signs only at the very start of a segment. The next segment is read only after a
    # verdict or a known label; a seat named anywhere else (e.g. the addressee) never signs.
    for k,sig in enumerate(segs[:3]):
        for s,f,rx in SEATS:
            if re.match(rx,sig): return s
        if not (VERDICT_SEG.match(sig) or sig in LABELS): break
    return '未识别'
VERDICT_SEG=re.compile(r'^(?:GO|NO-GO|NEEDS_EVIDENCE)\b')
LABELS={'交叉期，不是施工令'}
FAM={s:f for s,f,_ in SEATS}; FAM.update({'Codex连接器':'O','codex触发':'?','未识别':'?'})
def q(xs,p):
    if not xs: return None
    xs=sorted(xs); k=(len(xs)-1)*p; f=int(k); c=min(f+1,len(xs)-1)
    return round(xs[f]+(xs[c]-xs[f])*(k-f),2)
def hrs(a,b): return (b-a).total_seconds()/3600
def share(n,d): return round(n/d,3) if d else None
def before(x): return bool(x) and t(x)<CUT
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
SKIP={'未识别','codex触发','正文未知'}
NOCHANGE = re.compile(r'无变化|无新(?:证|增|事件|发现|问题|进展)?|未变|同上轮|无需新增|no change|nothing new|保持原观察|无需动作')
def measure(d):
    L=lambda n: json.load(open(os.path.join(d,n),encoding='utf-8'))
    C=[c for c in L('comments.json') if START<=t(c['created_at'])<CUT]
    P=L('pulls.json'); I=L('issues.json'); RUNS=L('runs.json')
    edited=0; edited_in=0
    for c in C:
        c['thread']=int(c['issue_url'].rsplit('/',1)[1]); c['t']=t(c['created_at'])
        u=t(c['updated_at']) if c.get('updated_at') else c['t']
        c['tv']=c['t']; c['amb']=False
        if u>=CUT:
            # The as-of-CUT text is not recoverable from REST: keep the record, never use its body.
            edited+=1; c['seat']='正文未知'; c['body']=''
        else:
            c['seat']=seat_of(c)
            # The current text is provable only from the edit time; it may or may not have stood earlier.
            if u>c['t']: c['tv']=u; c['amb']=True; edited_in+=1
    meta=os.path.join(d,'meta.json')
    out={'window_utc':[START.isoformat(),CUT.isoformat()],'snapshot_utc':json.load(open(meta)).get('fetched_at') if os.path.exists(meta) else 'UNKNOWN',
         'comments':len(C),'comments_body_unknown_at_cut':edited,'comments_edited_before_cut':edited_in}
    vol=collections.Counter(c['seat'] for c in C); out['volume_by_seat']=dict(vol.most_common())
    by=collections.defaultdict(list)
    for c in sorted(C,key=lambda x:x['t']): by[c['thread']].append(c)
    out['threads_active']=len(by)
    # 1. baton gaps: next post by a different named seat in same thread
    gaps=[]; pair=collections.defaultdict(list); mono=0; total=0; gap_unknown=0
    for th,cs in by.items():
        for a,b in zip(cs,cs[1:]):
            if a['seat'] in SKIP or b['seat'] in SKIP: continue
            if a['amb'] or b['amb']: gap_unknown+=1; continue   # signer provable only from the edit time
            total+=1
            if a['seat']==b['seat']: mono+=1; continue
            g=hrs(a['t'],b['t']); gaps.append(g); pair[(a['seat'],b['seat'])].append(g)
    out['baton_gap_h']={'n':len(gaps),'p50':q(gaps,.5),'p90':q(gaps,.9),'same_seat_followups_share':share(mono,total),'timing_unknown':gap_unknown}
    out['baton_gap_top_pairs']={f'{a}->{b}':{'n':len(v),'p50':q(v,.5),'p90':q(v,.9)} for (a,b),v in sorted(pair.items(),key=lambda kv:-len(kv[1]))[:10]}
    # 2. explicit handoffs: named target responds in same thread?
    resp=[]; dropped=0; reping=0; hand=0; unknown=0; per_target=collections.defaultdict(lambda:[0,0,[],0])
    far=datetime.min.replace(tzinfo=timezone.utc)
    for th,cs in by.items():
        for c in cs:
            c['asks']=[(frozenset(tseat(m)),m.replace(' ','')) for m in set(HANDOFF.findall(c['body'][:4000]))
                       if tseat(m) and c['seat'] not in tseat(m)]
        pending={}      # seat-set key -> (first ask comment, target name as written)
        last_answer={}  # seat-set key -> provable time of the previous answer in this thread
        def earlier_edited_asks(key,a):
            # edited asks for this key whose text may have stood before a and after the previous answer;
            # a re-ping must not absorb that uncertainty into the first-ask time
            return [x for x in cs if x['amb'] and x is not a and any(k==key for k,_ in x['asks'])
                    and x['t']<a['t'] and x['tv']>last_answer.get(key,far)]
        def edited_answer_within(key,lo,hi,c):
            # an edited post by the named seat whose text may have stood inside (lo,hi)
            return any(x['amb'] and x is not c and x['seat'] in key and x['t']<hi and x['tv']>lo for x in cs)
        for c in sorted(cs,key=lambda x:(x['tv'],x['t'])):   # ordered by provable text time
            # resolve pending asks answered by this comment
            for key in list(pending):
                if c['seat'] in key:
                    a,name=pending.pop(key)
                    if a['amb'] or c['amb'] or earlier_edited_asks(key,a) or edited_answer_within(key,a['t'],c['tv'],c):
                        unknown+=1; per_target[name][3]+=1
                    else: resp.append(hrs(a['tv'],c['tv'])); per_target[name][2].append(resp[-1])
                    last_answer[key]=c['tv']
            for ts,name in c['asks']:
                hand+=1; per_target[name][0]+=1
                if ts in pending: reping+=1
                else: pending[ts]=(c,name)
        for key,(a,name) in pending.items():
            # the first ask may have stood from lo; a post by the named seat whose text may stand after
            # lo could be its answer
            lo=min([a['t']]+[x['t'] for x in earlier_edited_asks(key,a)])
            if (a['amb'] or lo<a['t']) and any(x['seat'] in key and x['tv']>=lo for x in cs):
                unknown+=1; per_target[name][3]+=1
            else: dropped+=1; per_target[name][1]+=1
    out['handoffs']={'asks':hand,'answered_in_thread':len(resp),'never_answered_in_thread':dropped,'timing_unknown':unknown,
                     'reping_before_answer':reping,'answer_h_p50':q(resp,.5),'answer_h_p90':q(resp,.9),
                     'answered_within_1h_share':share(sum(1 for r in resp if r<=1),len(resp)+dropped)}
    # per-target rows count every ask including re-pings; they do not add up to the deduplicated total
    out['handoffs']['distinct_asks']=len(resp)+dropped+unknown
    out['handoffs_by_target_name_as_written']={k:{'asks_incl_repings':v[0],'distinct_unanswered':v[1],'timing_unknown':v[3],'p50_h':q(v[2],.5),'p90_h':q(v[2],.9)} for k,v in sorted(per_target.items(),key=lambda kv:-kv[1][0])}
    # 3. supervisory/scheduled posts with no new state
    sup={}
    for s in ('Duet','Dots','Claude深审','GPT深审'):
        xs=[c for c in C if c['seat']==s]
        sup[s]={'posts':len(xs),'no_change_marker_share':share(sum(1 for c in xs if NOCHANGE.search(c['body'][:600])),len(xs))}
    out['scheduled_posts']=sup
    # 4. PR flow
    # Every column is evaluated as of CUT: later merges, closes, opens and states never leak backwards.
    def open_at_cut(p): return t(p['created_at'])<CUT and not before(p.get('merged_at')) and not before(p.get('closed_at'))
    prs=[p for p in P if START<=t(p['created_at'])<CUT]                       # arrivals
    merged_all=[p for p in P if p.get('merged_at') and START<=t(p['merged_at'])<CUT]  # completions
    merged=[p for p in prs if before(p.get('merged_at'))]                     # arrived and completed
    censored=[p for p in prs if open_at_cut(p)]
    o2m=[hrs(t(p['created_at']),t(p['merged_at'])) for p in merged_all]
    verdict=re.compile(r'^\s*(GO|NO-GO|NEEDS_EVIDENCE)\b')
    first_v=[];go2m=[];nogo_rounds=[];first_unknown=0;go_unknown=0
    for p in prs:
        cs=by.get(p['number'],[])
        vs=sorted((c for c in cs if verdict.match(c['body'])),key=lambda x:(x['tv'],x['t']))
        if vs:
            # definite only if the first provable verdict is unedited and no edited verdict was created before it
            if vs[0]['amb'] or any(c['amb'] and c['t']<vs[0]['tv'] for c in vs[1:]): first_unknown+=1
            else: first_v.append(hrs(t(p['created_at']),vs[0]['tv']))
        nogo_rounds.append(sum(1 for c in vs if not c['body'].lstrip().startswith('GO')))
        if before(p.get('merged_at')):
            mt=t(p['merged_at'])
            gos=[c for c in vs if c['body'].lstrip().startswith('GO')]
            pre=[c for c in gos if c['tv']<=mt]   # provably GO by the merge
            # an edited GO whose interval [created, last edit] spans the merge may have read GO at any
            # moment up to the merge (e.g. via an untraced intermediate edit), so no last GO is provable
            late=[c for c in gos if c['amb'] and c['t']<=mt<c['tv']]
            if (pre and pre[-1]['amb']) or late: go_unknown+=1
            elif pre: go2m.append(hrs(pre[-1]['tv'],mt))
    openp=[p for p in P if open_at_cut(p)]
    out['prs']={'created_in_window':len(prs),'merged_in_window':len(merged_all),'created_and_merged_in_window':len(merged),
        'created_still_open_at_cut':len(censored),
        'closed_unmerged':sum(1 for p in prs if before(p.get('closed_at')) and not before(p.get('merged_at'))),
        'open_to_merge_h_p50_all_merged':q(o2m,.5),'open_to_merge_h_p90_all_merged':q(o2m,.9),
        'with_verdict_comment':len(first_v)+first_unknown,'open_to_first_verdict_h_p50':q(first_v,.5),'open_to_first_verdict_h_p90':q(first_v,.9),
        'first_verdict_timing_unknown':first_unknown,
        'last_go_to_merge_h_p50':q(go2m,.5),'last_go_to_merge_h_p90':q(go2m,.9),'last_go_timing_unknown':go_unknown,
        'nonGO_verdicts_per_pr_mean':round(statistics.mean(nogo_rounds),2) if nogo_rounds else None,
        'open_at_cut':len(openp),'open_age_h_p50':q([hrs(t(p['created_at']),CUT) for p in openp],.5),'open_age_h_max':q([hrs(t(p['created_at']),CUT) for p in openp],1)}
    # Issue activity comes from in-window comments only; updated_at may move after CUT.
    seen={}; oi=[]
    for x in I:
        if 'pull_request' in x or x['number'] in seen: continue
        seen[x['number']]=1
        if t(x['created_at'])<CUT and not before(x.get('closed_at')): oi.append(x)
    last={th:cs[-1]['t'] for th,cs in by.items()}
    idle=[hrs(last.get(x['number']) or max(t(x['created_at']),START),CUT) for x in oi]
    out['issues_open_at_cut']={'n':len(oi),'no_comment_24h':sum(1 for h in idle if h>24),'no_comment_72h':sum(1 for h in idle if h>72)}
    # 5. CI
    R=[r for r in RUNS if START<=t(r['created_at'])<CUT]
    # Finished = completed with a terminal conclusion, evidenced before CUT; everything else is pending as of CUT.
    done=[r for r in R if r.get('status')=='completed' and r.get('conclusion') and before(r.get('updated_at'))]
    concl=collections.Counter(r['conclusion'] for r in done)
    mins=[hrs(t(r['run_started_at']),t(r['updated_at']))*60 for r in done if r.get('run_started_at')]
    per_head=collections.Counter((r['head_sha'],r['name']) for r in R)
    out['ci']={'runs':len(R),'pending_or_unknown_at_cut':len(R)-len(done),'by_conclusion_finished':dict(concl),'wall_minutes_sum_finished':round(sum(mins)),'cancelled_share':share(concl.get('cancelled',0),len(done)),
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
          'issues.json':gh_list(f'{R}/issues?state=all&since={since}&per_page=100')+gh_list(f'{R}/issues?state=open&per_page=100'),
          'runs.json':gh_list(f'{R}/actions/runs?created=%3E%3D{since}&per_page=100')}
    data['meta.json']={'fetched_at':datetime.now(timezone.utc).isoformat(),'repo':repo}
    for n,v in data.items():
        with open(os.path.join(d,n),'w',encoding='utf-8') as f: json.dump(v,f)
    return {n:(len(v) if isinstance(v,list) else v) for n,v in data.items()}

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('step',choices=('fetch','measure'))
    ap.add_argument('--end',required=True); ap.add_argument('--days',type=float,default=7)
    ap.add_argument('--dir',default='.'); ap.add_argument('--out'); ap.add_argument('--repo',default='quant-fabric-labs/quant-fabric')
    a=ap.parse_args(); CUT=t(a.end); START=CUT-timedelta(days=a.days)
    res=fetch(a.repo,a.out or a.dir) if a.step=='fetch' else measure(a.dir)
    json.dump(res,sys.stdout,ensure_ascii=False,indent=1); print()
