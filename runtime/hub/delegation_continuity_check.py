#!/usr/bin/env python3
"""Delegation continuity checker (R43).

Durable guarantee for subagent delegations: every terminal delegation must be
either consumed (marked handled) by a live session, or surfaced so a recovery
agent takes over.  Deterministic, stdlib only, no LLM.

Modes:
  --mode scan     update the state file; print one alert line iff any pending
                  (unhandled terminal older than the threshold, age>60m)
  --mode monitor  print ONLY stable lines "<id>:<status>:fresh|old" for every
                  unhandled terminal delegation (for a cron monitor gate);
                  also refreshes the state file
  --mode mark     --id <delegation_id> --disposition <text>   append a handled event

A delegation is terminal when its live transcript ends with
"final | [end] status=<status>".  Unhandled = terminal and no handled event in
14_ledgers/delegation_continuity.jsonl.
"""
import argparse, json, re, time
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LIVE_DEFAULT = ROOT / "09_configs/hermes/cache/delegation/live"
LEDGER = ROOT / "14_ledgers/delegation_continuity.jsonl"
STATE = ROOT / "04_reports/delegation_continuity_state.json"
TERMINAL = re.compile(r"final\s+\|\s+(?:end\s+)?status=(\w+)")

def latest_terminal(text):
    m = None
    for m2 in TERMINAL.finditer(text):
        m = m2
    return m.group(1) if m else None

def handled_map():
    out = {}
    if LEDGER.exists():
        for line in LEDGER.read_text(errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("event") == "handled" and d.get("delegation_id"):
                out[d["delegation_id"]] = d
    return out

def collect(live_dir, threshold_min):
    now = time.time()
    handled = handled_map()
    entries = []
    for d in sorted(live_dir.glob("deleg*")):
        log = d / "task-0.log"
        if not log.is_file():
            continue
        try:
            text = log.read_text(errors="replace")
            mtime = log.stat().st_mtime
        except OSError:
            continue
        terminal = latest_terminal(text)
        if not terminal:
            continue
        age_min = round((now - mtime) / 60.0, 1)
        h = handled.get(d.name)
        entries.append({"delegation_id": d.name, "terminal": terminal,
                        "last_activity_age_min": age_min, "handled": bool(h),
                        "disposition": (h or {}).get("disposition"),
                        "handled_at": (h or {}).get("at")})
    return entries

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["scan", "monitor", "mark"], default="scan")
    ap.add_argument("--live-dir", default=str(LIVE_DEFAULT))
    ap.add_argument("--threshold-min", type=float, default=60.0)
    ap.add_argument("--id")
    ap.add_argument("--disposition", default="")
    args = ap.parse_args()

    if args.mode == "mark":
        if not args.id or not args.disposition:
            raise SystemExit("mark requires --id and --disposition")
        event = {"event": "handled", "delegation_id": args.id,
                 "disposition": args.disposition,
                 "at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
                 "by": "cloud-hub-01/hermes"}
        with LEDGER.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        print(json.dumps(event, ensure_ascii=False))
        return 0

    entries = collect(Path(args.live_dir), args.threshold_min)
    pending = [e for e in entries if not e["handled"]]
    old = [e for e in pending if e["last_activity_age_min"] >= args.threshold_min]
    state = {"schema": "delegation_continuity_state_v1",
             "as_of": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
             "threshold_min": args.threshold_min,
             "delegations": entries,
             "pending_unhandled": [e["delegation_id"] for e in pending],
             "pending_old": [e["delegation_id"] for e in old]}
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    if args.mode == "monitor":
        for e in pending:
            cls = "old" if e["last_activity_age_min"] >= args.threshold_min else "fresh"
            print(f"{e['delegation_id']}:{e['terminal']}:{cls}")
        return 0
    if old:
        print("DELEGATION_CONTINUITY_PENDING " + ",".join(e["delegation_id"] for e in old))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
