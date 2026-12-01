"""Use frozen real grammar pages, block runner and receipt writer. Only PIT prices are synthetic."""
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np

here = Path(__file__).resolve().parent
source_root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else here.parents[2]
sys.path.insert(0, str(source_root / 'tools'))
import run_research_block as R
sys.path.insert(0, str(here))
import rank_receipt_projection as RP

ms, opn, close, qvol, funding = R.V.synthetic(T=1050, N=12, seed=3, gaps=False)
pool = [f'C{i:02d}USDT' for i in range(12)]
warmup = 744
window = [R.B._iso(ms[warmup]), R.B._iso(ms[-1] + R.HOUR)]
generators = ['grammar:momentum:0', 'grammar:momentum:1']
blocks = R.enumerate_blocks(generators, ms[warmup], ms[-1] + R.HOUR, [pool], fee_bps=15.0, capital=600.0,
                           min_n=6, draws=3, warmup=warmup, partial_quarters=True)
assert len(blocks) == 2 and blocks[0]['spec']['window'] == window
all_known = np.ones_like(close, dtype=bool)
report = dict(kept=pool, uncovered=[])
index = dict(symbols=set(pool), tasks={})
lines, effective = [], set()
with tempfile.TemporaryDirectory() as tmp:
    state = Path(tmp)
    for block in blocks:
        with patch.object(R.L, 'load', return_value=(ms, opn, close, qvol, funding, all_known, report)):
            attempt = R.run_block(state, block['spec'], index, [])
        assert attempt[1] == 'DONE', attempt[:4]
        line, _ = R.commit(state, block, attempt, 0.0, lines)
        lines.append(line)
        effective.update(attempt[-1]['effective_ids'])
    effective_before = len(effective)
    replay = R.B.commit_new(str(state / 'ids.txt'), sorted(effective))
    exact_inputs = (ms, opn, close, qvol, funding, all_known)
    def load_inputs(spec, output):
        return exact_inputs
    file = state/'rank-projection.json'
    journal_path = state/'blocks.jsonl'
    journal_sha = R.P.digest(journal_path.read_bytes())
    start_cpu = time.process_time()
    partial = RP.persist_prefix(state, lines[:1], load_inputs, file)
    finished = RP.persist_prefix(state, lines, load_inputs, file)
    incremental_cpu = time.process_time() - start_cpu
    restored = RP.persist_prefix(state, lines, load_inputs, file)
    assert restored == finished and R.P.digest(journal_path.read_bytes()) == journal_sha
    legacy = dict(finished, projection_engine='previous-implementation', scopes={})
    R.P.atomic(file, dict(projection=legacy, sha256=R._sha(legacy)))
    assert RP.persist_prefix(state, lines, load_inputs, file) == finished
    file.write_text('{}')  # the derived file is disposable
    assert RP.persist_prefix(state, lines, load_inputs, file) == finished
    wrong = list(exact_inputs)
    wrong[2] = close.copy()
    wrong[2][0, 0] *= 1.001
    try:
        RP.rank_scope(attempt[-1]['tool'], wrong)
    except ValueError as exc:
        assert str(exc) == 'projection_replay_inputs_differ'
    else:
        raise AssertionError('changed prices accepted')
    pages = next(iter(finished['scopes'].values()))
    assert len(finished['scopes']) == 1
    projection_ids = {q for page in pages for q in page['complete_member_ids']}
    cache_bytes = file.stat().st_size
    unknown = sum(len(page['correlation_undefined']) for page in pages)

plans = [a for name in generators for a in R.expressions(name)]
ready, waits = R.A.warmup_split(plans, warmup)
joint = R.A.factory(ms, opn, close, qvol, funding, ready, start=warmup, end=len(ms)-1,
                    cost_known=all_known, rebalances=R.FACTORY['rebalances'], q=R.FACTORY['quantile'],
                    rho_max=R.FACTORY['rho_max'], min_n=6, capital=600.0, fee_bps=15.0,
                    draws=3, seed=R.SEED, alpha=R.ALPHA, pool=pool, window=window)
lost = [r for r in joint['rows'] if r['id'] in effective and r['redundancy'] == 'REDUNDANT']
page0 = set(a.expr for a in R.expressions(generators[0]))
cross = [r for r in lost if r['expr'] not in page0 and r['redundant_of'] in page0]
out = dict(source='859c838141035c36301852ff46a2dac6fca25064', input='synthetic FIXTURE, seed=3, T=1050, N=12',
           generators=generators, per_page_net_new=[l['counts']['net_new_effective'] for l in lines],
           unique_credited_ids=effective_before, same_id_retry_new=len(replay), joint_effective=len(joint['effective_ids']),
           split_credited_joint_redundant=len(lost), cross_page_prior_representative=len(cross),
           sample=[{k:r[k] for k in ('expr','redundant_of','rho_max_accepted','rebalance','id')} for r in cross[:2]])
oracle_ids = {r['id'] for r in joint['rows'] if r['status']=='COMPLETE' and r['redundancy']=='NEW'}
assert oracle_ids == projection_ids and cross and not replay
out['candidate'] = dict(per_page_joint_rank_complete_coordinates=[len(page['complete_member_ids']) for page in pages],
                        joint_oracle_matched=len(projection_ids), original_journal_unchanged=True,
                        restart_idempotent=True, disposable_cache_rebuilt=True, changed_projector_rebuilt=True, altered_input_rejected=True,
                        correlation_undefined=unknown, cache_bytes=cache_bytes,
                        reference_projection_cpu_seconds=round(incremental_cpu,3))
print(json.dumps(out, ensure_ascii=False, indent=2))
