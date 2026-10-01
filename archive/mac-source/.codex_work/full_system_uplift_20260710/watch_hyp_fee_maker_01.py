#!/usr/bin/env python3
"""HYP-FEE-MAKER-01 read-only observer + auto-verdict (no_agent cron).

READ-ONLY: reads tasks.jsonl / evidence inbox / evidence_index / EQ / factory_state.
Writes ONLY its own state + verdict artifacts (never core/append-only ledgers).
Never dispatches tasks, never touches forward/live/funds/API. Never calls Codex.

Emits stdout (delivered to QQ) ONLY on a meaningful transition:
  - first time task is claimed/running (one-shot progress ping)
  - a terminal verdict WARM/COLD (once, then silent)
  - an actionable WAIT_WITH_REASON when evidence arrived but is incomplete /
    baseline not reproduced / trade_count mismatch (once per distinct reason)
Routine "still pending, no evidence" ticks print nothing (silent watchdog).
"""
# LEDGER_READER_MODE: legacy_cold_disabled
import json, os, glob
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
LEDG = ROOT / '14_ledgers'
TASKS = LEDG / 'tasks.jsonl'
EVID_INDEX = LEDG / 'evidence_index.jsonl'
EQ = LEDG / 'execution_quality_ledger.jsonl'
FACTORY = LEDG / 'bnb_factory_state.json'
INBOX = ROOT / '03_evidence' / 'inbox'
STATE = LEDG / 'hyp_fee_maker_01_watcher_state.json'
VERDICT_OUT = ROOT / '04_reports' / 'hyp_fee_maker_01_watcher_verdict.json'

TID = 'hub-hyp-fee-maker-01-l01-20260704'
HYP = 'HYP-FEE-MAKER-01'
EXPECTED = {'FreqAIBoost005_original': 47, 'temporal_aggregate': 70}
MIN_TRADES = 30

def now(): return datetime.now(timezone.utc).isoformat()

def iter_jsonl(p):
    if not p.exists(): return
    with p.open(encoding='utf-8', errors='ignore') as f:
        for line in f:
            line = line.strip()
            if not line: continue
            try: yield json.loads(line)
            except Exception: continue

def load_state():
    try: return json.loads(STATE.read_text())
    except Exception: return {}

def save_state(s):
    try: STATE.write_text(json.dumps(s, ensure_ascii=False, indent=2))
    except Exception: pass

def latest_task():
    rec = None
    for r in iter_jsonl(TASKS):
        if r.get('task_id') == TID:
            rec = r
    return rec

def index_absorbed():
    for r in iter_jsonl(EVID_INDEX):
        b = json.dumps(r, ensure_ascii=False)
        if TID in b or HYP in b:
            return r.get('stored_as') or r.get('filename') or True
    return None

def eq_consumed():
    for r in iter_jsonl(EQ):
        b = json.dumps(r, ensure_ascii=False)
        if TID in b or HYP in b or 'fee_rate_sensitivity_maker_vs_taker' in b:
            return True
    return False

def factory_consumed():
    try:
        t = FACTORY.read_text(errors='ignore')
        return (TID in t) or (HYP in t)
    except Exception:
        return False

def find_evidence_files():
    """Return list of inbox evidence file paths that belong to this task."""
    hits = []
    # 1) via evidence_index stored_as
    for r in iter_jsonl(EVID_INDEX):
        b = json.dumps(r, ensure_ascii=False)
        if TID in b or HYP in b:
            fn = r.get('stored_as') or r.get('filename')
            if fn:
                p = INBOX / fn
                if p.exists() and p not in hits:
                    hits.append(p)
    # 2) direct content scan of recent local-01 json files (fallback link)
    for p in sorted(INBOX.glob('*local-01*.json')):
        try:
            t = p.read_text(errors='ignore')
        except Exception:
            continue
        if TID in t or HYP in t or 'fee_rate_sensitivity_maker_vs_taker' in t:
            if p not in hits:
                hits.append(p)
    return hits

def flatten(obj, prefix=''):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += flatten(v, prefix + '/' + str(k).lower())
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += flatten(v, prefix + '/' + str(i))
    else:
        out.append((prefix, obj))
    return out

def num(x):
    if isinstance(x, bool): return None
    if isinstance(x, (int, float)): return float(x)
    if isinstance(x, str):
        try: return float(x.replace('%', '').strip())
        except Exception: return None
    return None

def candidate_sample_dicts(doc):
    """Find dicts that look like a per-sample result (contain a 'maker'-ish key)."""
    found = []
    def rec(o):
        if isinstance(o, dict):
            keys = ' '.join(str(k).lower() for k in o.keys())
            if 'maker' in keys and ('net' in keys or 'pnl' in keys or 'pf' in keys or 'profit_factor' in keys):
                found.append(o)
            for v in o.values(): rec(v)
        elif isinstance(o, list):
            for v in o: rec(v)
    rec(doc)
    return found or ([doc] if isinstance(doc, dict) else [])

def extract(d):
    f = flatten(d)
    def pick(*needles_groups):
        for kp, v in f:
            if all(any(n in kp for n in grp) for grp in needles_groups):
                nv = num(v)
                if nv is not None:
                    return nv
        return None
    m = {
        'maker_net': pick(['maker'], ['net', 'pnl']),
        'maker_pf': pick(['maker'], ['pf', 'profit_factor']),
        'maker_trades': pick(['maker'], ['trade']),
        'maker_fee_ratio': pick(['maker'], ['fee_ratio', 'fee_rate']),
        'maker_stress': pick(['maker'], ['stress']),
        'taker_net': pick(['taker'], ['net', 'pnl']),
        'taker_pf': pick(['taker'], ['pf', 'profit_factor']),
        'taker_fee_ratio': pick(['taker'], ['fee_ratio', 'fee_rate']),
        'taker_trades': pick(['taker'], ['trade']),
    }
    # generic trades fallback
    if m['maker_trades'] is None:
        m['maker_trades'] = pick(['trade'])
    return m

def name_of(d):
    for k in ('name', 'sample', 'strategy', 'label'):
        if isinstance(d, dict) and d.get(k):
            return str(d[k])
    return 'sample'

def evaluate(files):
    """Return (verdict, reasons_list, per_sample_metrics)."""
    samples = []
    for p in files:
        try:
            doc = json.loads(p.read_text(errors='ignore'))
        except Exception:
            continue
        for sd in candidate_sample_dicts(doc):
            m = extract(sd)
            if any(v is not None for v in m.values()):
                m['_name'] = name_of(sd)
                m['_file'] = p.name
                samples.append(m)
    if not samples:
        return 'WAIT', ['evidence file(s) present but no parseable maker/taker metric fields'], samples
    warm_hits, cold_hits, incomplete = [], [], []
    for m in samples:
        mn, mp, mt = m['maker_net'], m['maker_pf'], m['maker_trades']
        if mn is None or mp is None or mt is None:
            incomplete.append(m); continue
        fee_ok = (m['maker_fee_ratio'] is None or m['taker_fee_ratio'] is None
                  or m['maker_fee_ratio'] < m['taker_fee_ratio'])
        stress_ok = (m['maker_stress'] is None) or (m['maker_stress'] > 0)
        if mn > 0 and mp > 1.0 and mt >= MIN_TRADES and fee_ok and stress_ok:
            warm_hits.append(m)
        elif mn > 0 and mp > 1.0 and mt >= MIN_TRADES and not stress_ok:
            incomplete.append({**m, '_note': 'gross flips positive but stress<=0'})
        else:
            cold_hits.append(m)
    if warm_hits:
        return 'WARM', [f"{m['_name']}: maker_net={m['maker_net']} pf={m['maker_pf']} trades={m['maker_trades']}" for m in warm_hits], samples
    if incomplete and not cold_hits:
        return 'WAIT', ['maker metrics incomplete or stress not passing: ' + '; '.join(
            f"{m['_name']}({m.get('_note','fields missing')})" for m in incomplete)], samples
    # all evaluated samples fail warm -> COLD
    return 'COLD', [f"{m['_name']}: maker_net={m['maker_net']} pf={m['maker_pf']} trades={m['maker_trades']}" for m in (cold_hits or samples)], samples

def baseline_reproduced(samples):
    """Check taker trade_count within +-10% of expected baseline where identifiable."""
    notes = []
    for m in samples:
        nm = m.get('_name', '')
        exp = None
        for key, ev in EXPECTED.items():
            if key.lower()[:8] in nm.lower():
                exp = ev
        tt = m.get('taker_trades') or m.get('maker_trades')
        if exp and tt is not None:
            if abs(tt - exp) > 0.1 * exp:
                notes.append(f"{nm}: trade_count {tt} vs baseline {exp} MISMATCH(>10%)")
    return notes

REQUIRED_SAMPLES = ('freqaiboost005', 'temporal_regime', 'temporal_aggregate')

def scan_exec_health(files):
    """Surface concrete execution-failure / mis-scope signals for a WAIT verdict."""
    notes = []
    for p in files:
        try:
            doc = json.loads(p.read_text(errors='ignore'))
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        blob = json.dumps(doc, ensure_ascii=False).lower()
        pe = doc.get('parse_error'); fr = doc.get('failure_reason')
        if pe: notes.append(f"{p.name}: parse_error={pe}")
        if fr: notes.append(f"{p.name}: failure_reason={fr}")
        if 'is a required property' in blob or 'configuration error' in blob:
            notes.append(f"{p.name}: freqtrade 2026.6 config schema error (e.g. telegram 'token'/api 'jwt' required property)")
        strat = str(doc.get('strategy_class') or doc.get('strategy') or '').lower()
        if strat and not any(s in strat for s in REQUIRED_SAMPLES):
            notes.append(f"{p.name}: executed strategy '{doc.get('strategy_class') or doc.get('strategy')}' != required samples (FreqAIBoost005 / temporal_regime)")
        tr = doc.get('timerange')
        if tr and str(tr) not in ('', '20251201-20260601'):
            notes.append(f"{p.name}: timerange {tr} != baseline window; maker-vs-taker not run on the baseline sample")
        if doc.get('task_id') and 'maker' not in blob:
            notes.append(f"{p.name}: no maker-fee recompute present (single-variable taker->maker not applied by the automated handler)")
    seen = set(); out = []
    for n in notes:
        if n not in seen:
            seen.add(n); out.append(n)
    return out

def emit(msg):
    print(msg)

def main():
    st = load_state()
    if st.get('terminal'):  # verdict already delivered -> stay silent
        return
    task = latest_task()
    status = (task or {}).get('status')
    files = find_evidence_files()
    idx = index_absorbed()
    eqc = eq_consumed()
    fac = factory_consumed()

    # Stage progress ping (once) when claimed/running with no evidence yet
    if not files:
        if status in ('claimed', 'running') and not st.get('progress_pinged'):
            st['progress_pinged'] = True
            st['updated_at'] = now()
            save_state(st)
            emit(f"[HYP-FEE-MAKER-01 观察] task 已被 local-01 {status}；evidence 未到，继续观察。task_id={TID}")
        else:
            # routine wait -> silent
            save_state({**st, 'updated_at': now()})
        return

    # Evidence present -> evaluate
    verdict, reasons, samples = evaluate(files)
    bmism = baseline_reproduced(samples)
    if bmism and verdict != 'WARM':
        verdict = 'WAIT'
        reasons = bmism + reasons
    if verdict == 'WAIT':
        health = scan_exec_health(files)
        if health:
            reasons = health + reasons

    stages = {
        'claimed': status in ('claimed', 'running', 'completed', 'partial') or bool(files),
        'execution_done': status in ('completed', 'partial') or bool(files),
        'result_or_evidence': bool(files),
        'evidence_files': [p.name for p in files],
        'evidence_index_absorbed': bool(idx),
        'eq_consumed': eqc,
        'factory_consumed': fac,
    }

    verdict_doc = {
        'event': 'hyp_fee_maker_01_watcher_verdict',
        'task_id': TID, 'hypothesis_id': HYP,
        'generated_at': now(), 'verdict': verdict,
        'reasons': reasons, 'stages': stages,
        'samples': samples,
        'trade_boundary': 'read-only observation; no dispatch/forward/live/funds/API',
    }
    try: VERDICT_OUT.write_text(json.dumps(verdict_doc, ensure_ascii=False, indent=2))
    except Exception: pass

    sig = f"{verdict}|{sorted(stages['evidence_files'])}|{reasons}"
    if st.get('last_sig') == sig:
        return  # nothing new since last emit -> silent
    st['last_sig'] = sig
    st['updated_at'] = now()
    if verdict in ('WARM', 'COLD'):
        st['terminal'] = True
        st['terminal_verdict'] = verdict
    save_state(st)

    lines = [f"[HYP-FEE-MAKER-01 自动裁决] {verdict}"]
    lines.append(f"task_id={TID} · owner=local-01")
    lines.append("阶段: claim={} exec={} evidence={} index={} EQ={} factory={}".format(
        'Y' if stages['claimed'] else 'N',
        'Y' if stages['execution_done'] else 'N',
        'Y' if stages['result_or_evidence'] else 'N',
        'Y' if stages['evidence_index_absorbed'] else 'N',
        'Y' if stages['eq_consumed'] else 'N',
        'Y' if stages['factory_consumed'] else 'N'))
    lines.append("evidence: " + (', '.join(stages['evidence_files']) or '—'))
    lines.append("依据: " + ' | '.join(reasons))
    if verdict == 'WARM':
        lines.append("→ 裁 WARM：fee wall 是主要缺口之一。等待是否需 local-02 承接 limit-order 成交矩阵 / OOS / walk-forward / risk evidence（需明山点头再派；本 watcher 不自动派）。")
    elif verdict == 'COLD':
        lines.append("→ 裁 COLD：换 maker 不能翻正/不足穿越 stress，关闭该方向；父系继续冷归档。")
    else:
        lines.append("→ 裁 WAIT_WITH_REASON：见上缺口；不臆测数值。待补齐后自动复裁。")
    lines.append("交易轴不变：无 forward/live_small/实盘/资金/API 变更。")
    emit('\n'.join(lines))

if __name__ == '__main__':
    main()
