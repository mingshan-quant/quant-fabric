#!/usr/bin/env python3
"""Read-only: 双机是否真实互相相成运行？聚焦 task 闭环而非心跳。"""
import datetime
import json
import os
import sys

sys.path.insert(0, "/opt/quant-fabric/10_scripts")
from owner_attention_gate import should_deliver

OUT = "/tmp/dual_machine_flow.txt"
L = []
def p(*a):
    L.append(" ".join(str(x) for x in a))

def tail(path, n=20):
    """Bounded tail: read at most the final ~256 KiB instead of whole-file readlines().
    heartbeats.jsonl is >1 GiB and the worker memory cap is half of RAM; the previous
    whole-file reads blew that cap and got OOM-killed on 2026-09-26 (exit -9)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            block = min(262144, size)
            f.seek(size - block)
            data = f.read(block)
        text = data.decode("utf-8", errors="replace")
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines = lines[:-1]
        if size > block and lines:
            lines = lines[1:]  # drop possibly-partial first line
        return [ln + "\n" for ln in lines[-n:]]
    except Exception as e:
        return [f"ERR {e}"]

base = "/opt/quant-fabric/14_ledgers"
p("=== 双机真实运行流 ===")
p("time_utc:", datetime.datetime.utcnow().isoformat() + "Z")

# 1. heartbeats tail (实时)
p("\n### heartbeats.jsonl 尾部(实时源)")
for ln in tail(os.path.join(base, "heartbeats.jsonl"), 3):
    try:
        o = json.loads(ln)
        p("- ts:", o.get("timestamp") or o.get("received_at"), "| ver:", o.get("worker_version"),
          "| pid:", o.get("runtime_pid"), "| started:", (o.get("process_started_at") or "")[:19],
          "| task:", o.get("current_task") or "", "| claim:", o.get("current_claim_id") or "")
    except Exception as e:
        p("- RAW", ln[:120])

# 2. tasks.jsonl tail (任务闭环: claimed/running/completed/failed)
p("\n### tasks.jsonl 尾部(最近20条)")
for ln in tail(os.path.join(base, "tasks.jsonl"), 20):
    try:
        o = json.loads(ln)
        p(f"- {o.get('timestamp','')[:19]} | {o.get('task_id','')[:50]} | {o.get('task_type','')} | {o.get('status') or o.get('event','')}")
    except Exception as e:
        p("- RAW", ln[:120])

# 3. 最近 evidence 由谁产出 (executor/node)
p("\n### evidence_index 尾部 executor 分布")
import glob
files = sorted(glob.glob("/opt/quant-fabric/03_evidence/inbox/*.json"), key=os.path.getmtime, reverse=True)
for f in files[:12]:
    try:
        o = json.load(open(f, encoding="utf-8", errors="replace"))
        node = o.get("node_id") or o.get("executor") or "?"
        tt = o.get("task_type") or o.get("task_id") or "?"
        p(f"- {os.path.basename(f)[:60]} | node={node} | type={str(tt)[:40]}")
    except Exception as e:
        p(f"- {os.path.basename(f)[:60]} | PARSE_ERR")

# 4. results.jsonl tail
p("\n### results.jsonl 尾部")
for ln in tail(os.path.join(base, "results.jsonl"), 3):
    try:
        o = json.loads(ln)
        p("- ts:", (o.get('timestamp') or '')[:19], "| node:", o.get('node_id'), "| task:", str(o.get('task_id'))[:40], "| ok:", o.get('status_ok'))
    except Exception:
        p("- RAW", ln[:120])

with open(OUT, "w") as f:
    f.write("\n".join(L))
message = "WROTE {} lines {}".format(OUT, len(L))
if should_deliver("dual-machine-flow", message, "dual_machine_flow"):
    print(message)
