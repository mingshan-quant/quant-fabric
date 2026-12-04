#!/usr/bin/env python3
"""Reproduce this one-off evidence in a fresh directory; not a production gate.

From a repository with main, PR1042 and PR1065 objects:
  python docs/research_evidence/20261204_gpt_u7_loop_and_supply/reproduce.py
Only missing Git objects require fetching those existing refs. No network or live API
is called by this script. --snapshot-cache is for the author's verified local inputs.
"""
import argparse,base64,hashlib,json,os,resource,shutil,subprocess,sys,tempfile,time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
p=argparse.ArgumentParser()
p.add_argument("--repo",type=Path,default=ROOT.parents[2])
p.add_argument("--snapshot-cache",type=Path)
p.add_argument("--output",type=Path)
args=p.parse_args()
out=args.output or Path(tempfile.mkdtemp(prefix="qf-u7-replay-"))
if args.output:
    out.mkdir(parents=True,exist_ok=False)
for folder in ("fourarm","prompt","pr1065"):
    shutil.copytree(ROOT/folder,out/folder)
def sha(x): return hashlib.sha256(x).hexdigest()
def blob(raw): return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
def get_blob(expected,cache):
    if args.snapshot_cache:
        raw=(args.snapshot_cache/cache).read_bytes()
        if blob(raw)!=expected and raw.endswith(b"\n") and blob(raw[:-1])==expected:
            raw=raw[:-1]
    else:
        raw=subprocess.check_output(["git","cat-file","blob",expected],cwd=args.repo)
    if blob(raw)!=expected: raise ValueError("source blob mismatch: "+expected)
    return raw
def write(rel,raw):
    dest=out/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
pins=json.loads((ROOT/"fourarm/source_pins.json").read_text())
for row in pins["files"]:
    write("fourarm/originals/"+row["path"],
          get_blob(row["git_blob_sha1"],Path("fourarm/originals")/row["path"]))
prior="29fa104680eff97e295d440c2f75ecef375e3e06"
cap="docs/research_evidence/20261203_gpt_six_item_review/capacity/evidence/"
if args.snapshot_cache:
    old=(args.snapshot_cache/"fourarm/originals/pr1042_evidence.json").read_bytes()
else:
    old=subprocess.check_output(["git","show",prior+":"+cap+"evidence.json"],cwd=args.repo)
write("fourarm/originals/pr1042_evidence.json",old)
for target,old_file in [
    ("metrics_old.bin","BTCUSDT_metrics_2025_01_01.zip.base64.txt"),
    ("metrics_recent.bin","BTCUSDT_metrics_2026_11_01.zip.base64.txt")]:
    if args.snapshot_cache:
        raw=(args.snapshot_cache/"fourarm/public"/target).read_bytes()
    else:
        raw=base64.b64decode(subprocess.check_output(
            ["git","show",prior+":"+cap+old_file],cwd=args.repo))
    write("fourarm/public/"+target,raw)
manifest=json.loads((ROOT/"pr1065/source_manifest.json").read_text())
for row in manifest["sources"]:
    write("pr1065/originals/"+row["file"],
          get_blob(row["blob_sha"],Path("pr1065_review/external_agent/originals")/row["file"]))
records=[]
env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"}
for rel in ("prompt/repro.py","fourarm/repro.py","pr1065/reproduce_witnesses.py"):
    before=resource.getrusage(resource.RUSAGE_CHILDREN);t=time.perf_counter()
    proc=subprocess.run([sys.executable,str(out/rel)],capture_output=True,text=True,env=env)
    after=resource.getrusage(resource.RUSAGE_CHILDREN)
    record={"script":rel,"exit_code":proc.returncode,"wall_seconds":time.perf_counter()-t,
            "child_cpu_seconds":after.ru_utime+after.ru_stime-before.ru_utime-before.ru_stime,
            "cumulative_child_peak_rss_kib":after.ru_maxrss,"stdout":proc.stdout,"stderr":proc.stderr}
    records.append(record)
    if proc.returncode: raise RuntimeError(json.dumps(record,ensure_ascii=False))
matches={}
for rel in ("prompt/COUNTEREXAMPLES.json","fourarm/RESULT.json"):
    matches[rel]=sha((ROOT/rel).read_bytes())==sha((out/rel).read_bytes())
if not all(matches.values()): raise AssertionError(matches)
result={"scope":"One-off logical/source diagnostics; not an economic backtest or live run",
        "input_mode":"verified_local_snapshots" if args.snapshot_cache else "git_objects",
        "output_directory":str(out),"matches_frozen_outputs":matches,"runs":records}
(out/"REPLAY_RECEIPT.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
print(json.dumps({"output":str(out),"matches":matches,"all_exit_zero":True},ensure_ascii=False))

