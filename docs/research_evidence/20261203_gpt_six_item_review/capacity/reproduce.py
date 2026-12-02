#!/usr/bin/env python3
"""Minimal frozen-source and raw-archive counterexamples; no production state."""
import argparse,base64,copy,csv,datetime,hashlib,io,json,pathlib,sys,tempfile,zipfile
ROOT=pathlib.Path(__file__).resolve().parent
from source_contract import use_checkout
PARSER=argparse.ArgumentParser(description=__doc__)
PARSER.add_argument("--checkout",required=True)
PARSER.add_argument("--out",required=True)
ARGS=PARSER.parse_args()
CHECKOUT,SOURCE_BLOBS=use_checkout(ARGS.checkout)
EVIDENCE=json.loads((ROOT/"evidence/evidence.json").read_bytes())
import metrics_adapter as M
import alpha_factory as A
import vec_panel_screen as V
import research_batch as B
from producer import pit_history as P

def caught(fn):
    try:fn()
    except ValueError as exc:return str(exc)
    raise AssertionError("EXPECTED_REJECTION")

def fixture_zip(rows, name):
    body=io.StringIO();writer=csv.DictWriter(body,fieldnames=M.COLUMNS);writer.writeheader();writer.writerows(rows)
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:z.writestr(name[:-4]+".csv",body.getvalue())
    raw=out.getvalue();meta={"status":200,"url":"https://data.binance.vision/"+name,"completed_at":"2026-12-02T18:43:11Z",
                          "sha256":M.sha(raw),"bytes":len(raw)}
    return raw,(M.sha(raw)+"  "+name+"\n").encode(),meta

def main():
    out=pathlib.Path(ARGS.out).resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError("OUTPUT_MUST_BE_EMPTY_TO_PRESERVE_ORIGINALS")
    report={"source_sha":"35d7d264d68c827184eb39d2f78a59c6f2d30438","observed_at":datetime.datetime.now(datetime.timezone.utc).isoformat()}
    raw=base64.b64decode((ROOT/"evidence/BTCUSDT_metrics_2025_01_01.zip.base64.txt").read_bytes())
    checksum=EVIDENCE["checksums"]["2025_01_01"].encode()
    meta=EVIDENCE["requests"]["archive_2025_01_01"]
    report["source_blobs"]=SOURCE_BLOBS
    report["archive_validation"]={}
    for day in ("2025_01_01","2026_11_01"):
        archive=base64.b64decode((ROOT/("evidence/BTCUSDT_metrics_"+day+".zip.base64.txt")).read_bytes())
        normalized,summary=M.normalize_archive(archive,EVIDENCE["checksums"][day].encode(),EVIDENCE["requests"]["archive_"+day])
        report["archive_validation"][day]=summary
        (out/("metrics_"+day+".jsonl")).write_text("".join(json.dumps(row,sort_keys=True)+"\n" for row in normalized))
    rows,validation=M.normalize_archive(raw,checksum,meta)
    a,b=rows[0]["event_label_ms"],rows[-1]["event_label_ms"]
    checks={"raw_archive_rows":len(rows),"sorted_without_changing_cardinality":len(rows)==288 and all(x["event_label_ms"]<y["event_label_ms"] for x,y in zip(rows,rows[1:])),
            "tampered_checksum":caught(lambda:M.normalize_archive(raw,b"0"*64+b"  BTCUSDT-metrics-2025-01-01.zip\n",meta)),
            "historical_decision":M.observed_asof(rows,"BTCUSDT",b,max_age_ms=300000),
            "late_download_staleness":M.observed_asof(rows,"BTCUSDT",rows[0]["observed_at_ms"],max_age_ms=300000)}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        original=list(csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode())))
    sample=[dict(original[0]),dict(original[0])]; sample[-1]["sum_open_interest"]="1"
    checks["conflicting_duplicate"]=caught(lambda:M.normalize_archive(*fixture_zip(sample,"BTCUSDT-metrics-2025-01-01.zip")))
    sample=[dict(original[0])];sample[0]["sum_open_interest"]=""
    normalized,_=M.normalize_archive(*fixture_zip(sample,"BTCUSDT-metrics-2025-01-01.zip"))
    checks["missing_stays_unknown"]=normalized[0]["values"]["sum_open_interest"] is None
    report["metrics_checks"]=checks
    task={"kind":"metrics","start_ms":a,"end_ms":b+300000}
    report["current_pit_parser"]=caught(lambda:P.decode_archive(raw,"BTCUSDT-metrics-2025-01-01.zip",task))
    data=V.synthetic(T=2161,N=30,seed=52,gaps=False)
    report["current_alpha_field"]=caught(lambda:A.Panel(*data,extras={"sum_open_interest":data[1]}))
    window=[A._iso(data[0][800]),A._iso(data[0][2160])]
    pool=["SYNTHETIC"+str(i) for i in range(30)]
    outputs=[]
    for expr,family in [("ret_1h","momentum"),("log_qvol","liquidity")]:
        result=A.factory(*data,[(expr,family)],start=800,end=2160,rebalances=(24,),q=.2,min_n=6,
                         capital=600,fee_bps=35,draws=199,seed=52,early_not=False,verified_settlement_marks=True,
                         window=window,pool=pool)
        (out/("same_window_"+family+".json")).write_text(json.dumps(A._clean(result),indent=2))
        outputs.append(result)
    with tempfile.TemporaryDirectory() as temporary:
        journal=pathlib.Path(temporary)/"ids.txt"
        first=A.commit_new(journal,outputs[0]["effective_ids"])
        second=A.commit_new(journal,outputs[1]["effective_ids"])
        repeat=A.commit_new(journal,outputs[1]["effective_ids"])
        saved=journal.read_text()
    report["same_development_window_new_hypothesis"]={
        "input":"SYNTHETIC_COMMON_DATA_NO_FINANCIAL_CLAIM","window":window,
        "expressions":["ret_1h","log_qvol"],"families":["momentum","liquidity"],
        "counts":[r["counts"] for r in outputs],
        "net_new_first":first,"net_new_distinct_second":second,"net_new_repeat":repeat,
        "journal_lines":saved.splitlines(),"same_window":outputs[0]["window"]==outputs[1]["window"],
        "economic_qualification":"NOT_GRANTED","statistical_independence":"NOT_CLAIMED",
    }
    assert len(first)==1 and len(second)==1 and not repeat and first!=second
    w,ps,merged=B.canonical_jobs([(1700000000000//V.HOUR*V.HOUR,1700000000000//V.HOUR*V.HOUR+2160*V.HOUR)],[pool],6)
    report["resident_batch_shape"]={"windows":len(w),"pools":len(ps),"jobs":len(w)*len(ps),
                                   "requested_workers":18,"active_workers_by_actual_rule":min(18,len(w)*len(ps))}
    report["daily_original_arithmetic"]={
        "main_7332603458_asof_jst":"2026-12-02T11:11:55+09:00","adjacent_12h":[23829,20898],
        "sum_24h":23829+20898,"main_7333444725_asof_jst":"2026-12-02T11:54:00+09:00",
        "adjacent_12h_later":[30214,20898],"sum_24h_later":30214+20898,
        "claim_28000":"SOURCE_NOT_YET_IDENTIFIED",
        "rate_1h":[7919,8610],"cpu_seconds_1h":[2941.409,2936.902],
        "observed_coarse_average_cores":[2941.409/3600,2936.902/3600],
        "warning":"Main-reported originals; no local production log and no extrapolated daily completion."
    }
    (out/"reproductions.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()

