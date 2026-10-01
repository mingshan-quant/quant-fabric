#!/usr/bin/env python3
"""Proposal gate non-triviality check (read-only, deterministic).
Scores how many bars a proposed DSL gate actually excludes on the frozen sample.
Tautological gates (|x|>0 style) exclude 0 bars and must not qualify as signal logic.
Usage: gate_nontriviality_check.py BUNDLE_ZIP  (evaluates the clause set {gt0 on abs-features})"""
import json, zipfile, sys
import pandas as pd, numpy as np
from pathlib import Path
bundle=Path(sys.argv[1] if len(sys.argv)>1 else "/opt/quant-fabric/11_packages/research_artifacts/qf_research_artifact_economic-loop-c01-governed-r10-child-05-run-02-trial_v1.zip")
with zipfile.ZipFile(bundle) as z:
    ohlcv=json.loads(z.read([n for n in z.namelist() if n.endswith("-futures.json")][0]))
df=pd.DataFrame(ohlcv,columns=["ts","open","high","low","close","volume"])
close=df["close"].astype(float); s1=close.shift(1)
pct_abs=s1.pct_change(1,fill_method=None).abs()
zsrc=close.shift(1); mean=zsrc.rolling(90,min_periods=90).mean().shift(1); scale=zsrc.rolling(90,min_periods=90).std().shift(1)
z=((zsrc-mean)/scale.replace(0,float("nan"))).abs()
research=df.index>=240
clauses={
 "close_pct1_abs>0":(pct_abs>0),
 "z_close_90_abs>0":(z>0)}
for name,c in clauses.items():
    inc=float(c[research].mean()); print(f"{name}: includes {inc*100:.4f}% of research bars -> excludes {(1-inc)*100:.4f}%")
gate=clauses["close_pct1_abs>0"]&clauses["z_close_90_abs>0"]
inc=float(gate[research].mean())
print(f"combined gate includes {inc*100:.4f}% -> non-triviality score (excluded fraction) = {(1-inc)*100:.4f}%")
print("VERDICT:", "TAUTOLOGICAL_GATE_NO_SIGNAL_VALUE" if (1-inc)<0.005 else "nontrivial" if (1-inc)>=0.05 else "weak")
