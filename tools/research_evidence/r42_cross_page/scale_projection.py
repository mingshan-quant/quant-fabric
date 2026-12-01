"""Single-process synthetic scaling measurement, only the derived incremental CPU is timed."""
import json
from pathlib import Path
import sys
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
here = Path(__file__).resolve().parent
source_root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else here.parents[2]
sys.path[:0] = [str(source_root/'tools'), str(here)]
import run_research_block as R
import rank_receipt_projection as RP

ms, opn, close, qvol, funding = R.V.synthetic(T=1050, N=12, seed=3, gaps=False)
known = np.ones_like(close, dtype=bool)
values = (ms, opn, close, qvol, funding, known)
pool = [f'C{i:02d}USDT' for i in range(12)]
names = [f'grammar:momentum:{i}' for i in range(8)]
blocks = R.enumerate_blocks(names, ms[744], ms[-1] + R.HOUR, [pool], fee_bps=15.0,
                           capital=600.0, min_n=6, draws=3, warmup=744, partial_quarters=True)
results, lines = [], []
with TemporaryDirectory() as temp:
    state = Path(temp)
    existing_reps = 0
    for n, block in enumerate(blocks, start=1):
        with patch.object(R.L, 'load', return_value=(*values, dict(kept=pool, uncovered=[]))):
            attempt = R.run_block(state, block['spec'], dict(symbols=set(pool), tasks={}), [])
        assert attempt[1] == 'DONE', attempt[:4]
        line, _ = R.commit(state, block, attempt, 0.0, lines)
        lines.append(line)
        start = time.process_time()
        snapshot = RP.persist_prefix(state, lines, lambda spec, out: values, state/'index.json')
        cpu = time.process_time() - start
        pages = next(iter(snapshot['scopes'].values()))
        new_reps = len(pages[-1]['representatives'])
        results.append(dict(page=n, prior_reps_recomputed=existing_reps, new_reps=new_reps,
                            cpu_seconds=round(cpu, 4), cache_bytes=(state/'index.json').stat().st_size))
        existing_reps += new_reps
print(json.dumps(dict(source='859c838141035c36301852ff46a2dac6fca25064',
                      fixture='8 momentum pages x 100, T=1050 N=12 seed=3, BLAS=1', timings=results), indent=2))
