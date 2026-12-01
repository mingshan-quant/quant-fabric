from pathlib import Path
import json
import sys
import tempfile

import numpy as np
sys.path.insert(0,'tools')
import run_research_block as R
A, V = R.A, R.V

def run():
    ms, opn, close, qvol, funding = data = V.synthetic(T=1500,N=30,seed=42,gaps=False)
    start, end = 750, 1499
    window = [R.B._iso(ms[start]), R.B._iso(ms[end])]
    pool = [f'C{j:02d}' for j in range(30)]
    genes = [R.expressions(f'grammar:funding:{p}') for p in (3,4)]
    pair = [genes[0][37],genes[1][87]]
    views = {}
    summary = []
    with tempfile.TemporaryDirectory() as tmp:
        state=Path(tmp)
        lines=[]
        for page, members, target in zip((3,4), genes, pair):
            name=f'grammar:funding:{page}'
            spec=dict(generator=name, window=window, pool=pool,capital=600,fee_bps=35,min_n=6)
            block=dict(spec=spec,block_id=R._sha(spec))
            out=A.factory(*data,members,start=start,end=end,window=window,pool=pool,
                          draws=19,seed=1,fee_bps=35)
            fam=out['families'][0]
            top=fam['best']
            ids=out['effective_ids']
            res=dict(tool=out,verdict=fam['verdict'],p=fam['p'] or fam.get('p_low'),
                     p_exact=fam['p'] is not None,best=dict(top,question_id=top['id']),
                     coordinates=out['counts']['coordinates'],effective_ids=ids,
                     clusters=len({r['expr'] for r in out['rows'] if r['id'] in set(ids)}))
            line,_=R.commit(state,block,(R._sha(window),'DONE',None,None,res),1.0,lines)
            lines.append(line)
            receipt=json.loads(R.bound_receipt_bytes(state,line))
            selected=[r for r in out['rows'] if r['expr']==target.expr]
            summary.append(dict(page=page,expr=target.expr,ids=[r['id'] for r in selected],
                                net=[r['net_usdt'] for r in selected],legs=[r['legs'] for r in selected],
                                credited=[r['id'] in receipt['net_new_ids'] for r in selected],
                                new_count=line['counts']['net_new_effective']))
        pair_out=A.factory(*data,pair,start=start,end=end,window=window,pool=pool,draws=19,seed=1,fee_bps=35)
        view=[]
        for r in pair_out['rows']:
            view.append([r['rebalance'],r['expr'],r['redundancy'],r['rho_max_accepted']])
        final=R.credited_ids(state,lines)
        return dict(claims=summary,current_handoff_m=R.current_handoff(state)['m'],
                    four_ids_bound_to_original_credits=all(final.get(q)==lines[i]['block_id']
                                                            for i,x in enumerate(summary) for q in x['ids']),
                    together=view)
if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
