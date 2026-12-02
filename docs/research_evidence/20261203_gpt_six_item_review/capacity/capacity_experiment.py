#!/usr/bin/env python3
"""Replayable small compute experiment against frozen source. Synthetic, not production capacity."""
import argparse, concurrent.futures, datetime, hashlib, json, os, pathlib, platform, resource, sys, time
ROOT=pathlib.Path(__file__).resolve().parent
from source_contract import use_checkout
PARSER=argparse.ArgumentParser(description=__doc__)
PARSER.add_argument("--checkout",required=True)
PARSER.add_argument("--out",required=True)
PARSER.add_argument("--workers",type=int,default=1)
PARSER.add_argument("--symbols",type=int,default=30)
ARGS=PARSER.parse_args()
SOURCES,SOURCE_BLOBS=use_checkout(ARGS.checkout)
import numpy as np
import alpha_factory as A
import vec_panel_screen as V

def work(job):
    symbols, seed = job
    data=V.synthetic(T=2161,N=symbols,seed=seed,gaps=False)
    alphas=[a for a in A.enumerate_expressions() if a.family=="momentum"][:12]
    t,c=time.perf_counter(),time.process_time()
    result=A.factory(*data,alphas,start=800,end=2160,rebalances=(24,168),q=.2,min_n=6,
                     capital=600,fee_bps=35,draws=199,seed=52,early_not=False,
                     verified_settlement_marks=True)
    semantic={k:v for k,v in result.items() if k!='timing'}
    return dict(symbols=symbols,seed=seed,alphas=len(alphas),counts=result["counts"],
                compute_wall_seconds=time.perf_counter()-t,compute_cpu_seconds=time.process_time()-c,
                process_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,
                result_sha256=hashlib.sha256(json.dumps(A._clean(semantic),sort_keys=True).encode()).hexdigest())

def main():
    a=ARGS
    jobs=[(a.symbols,s) for s in range(52,56)]
    t=time.perf_counter();start=datetime.datetime.now(datetime.timezone.utc).isoformat()
    if a.workers==1:results=[work(j) for j in jobs]
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as ex:results=list(ex.map(work,jobs))
    wall=time.perf_counter()-t
    result={"source_sha":"35d7d264d68c827184eb39d2f78a59c6f2d30438","kind":"SYNTHETIC_COMPUTE_ONLY_NO_PRODUCTION_RATE",
            "started_at":start,"finished_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "workers":a.workers,"wall_seconds_including_data_generation":wall,"jobs":results,
            "sum_task_compute_cpu_seconds":sum(r["compute_cpu_seconds"] for r in results),
            "environment":{"python":sys.version,"platform":platform.platform(),"cpu_count":os.cpu_count(),
                           "affinity_cores":len(os.sched_getaffinity(0)),"numpy":np.__version__,
                           "blas_threads":{n:os.environ.get(n) for n in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS")}}}
    result["source_blobs"]=SOURCE_BLOBS
    out=pathlib.Path(a.out).resolve();out.mkdir(parents=True,exist_ok=True)
    if (out/f"synthetic_{a.symbols}_symbols_{a.workers}_workers.json").exists():raise ValueError("OUTPUT_ALREADY_EXISTS")
    (out/f"synthetic_{a.symbols}_symbols_{a.workers}_workers.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()

