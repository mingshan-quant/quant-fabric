#!/usr/bin/env python3
"""Run selected source functions on synthetic inputs, without importing agents."""
import ast
import hashlib
import json
import pathlib
import re
import types

HERE=pathlib.Path(__file__).resolve().parent
WORKER=HERE/"source/active_local_worker_client.py"
ABSORBER=HERE/"source/evidence_index_bnb_min_backtest_absorber.py"

def select_functions(path,names,namespace):
    tree=ast.parse(path.read_text())
    nodes=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes}==set(names)
    for n in nodes:
        n.decorator_list=[]
    module=ast.Module(body=nodes,type_ignores=[])
    exec(compile(ast.fix_missing_locations(module),str(path),"exec"),namespace)
    return {n.name:{"line":n.lineno,"end_line":n.end_lineno} for n in nodes}

worker={"Path":pathlib.Path,"file_hash":lambda p:"synthetic-no-file"}
wlines=select_functions(WORKER,["_float_or","_futures_risk_evidence","_extract_backtest_metrics"],worker)
harness=types.SimpleNamespace()
harness._extract_exit_summary_item=lambda item:("signal_exit",item["count"],"synthetic_summary")
harness._extract_exit_reason_from_trade=lambda item:("signal_exit","synthetic_trade")
harness._recover_exit_reason_counts_from_stdout=lambda s:({}, {})
harness._normalize_market_type=lambda p,pairs:"futures"
harness._futures_risk_evidence=types.MethodType(worker["_futures_risk_evidence"],harness)

funding=[]
for n in (1,2,10):
    actual=harness._futures_risk_evidence({"pair":"BTC/USDT:USDT","stake_amount":100,
        "total_trades":n,"avg_duration":480,"profit_total_abs":0},
        {"funding_rate_assumption":0.001,"slippage_assumption":0.0005},"futures")
    expected=100*n*0.001
    funding.append({"trade_count":n,"hold_minutes":480,"per_8h_rate":0.001,
                    "actual_funding_estimate":actual["funding_cost_estimate"],
                    "linear_equal_trade_expected":expected,
                    "inflation_factor":actual["funding_cost_estimate"]/expected})
assert [r["inflation_factor"] for r in funding]==[1,2,10]

synthetic_export={"strategy":{"Synthetic":{"total_trades":1,"wins":1,"losses":0,
    "profit_total_abs":1,"profit_total":0.01,"exit_reason_summary":[{"count":1}],
    "trades":[{"stake_amount":60,"trade_duration":60,"fee_open":0.0005,"fee_close":0.0005,"profit_abs":1}]}}}
metrics=worker["_extract_backtest_metrics"](harness,synthetic_export,"Synthetic","BTC/USDT:USDT",
    "1h","20000101-20000102",None,{"stdout":"","stderr":""},
    {"stake_amount":100,"fee":0.0005,"slippage_assumption":0.0005})
assert metrics["profit_total_pct"]==0.01
assert metrics["slippage_cost_estimate"]==0.1
assert metrics["fee_estimate"]==0.06

hub={"re":re,"now_iso":lambda:"2000-01-01T00:00:00+00:00",
     "SOURCE":"synthetic_probe","PNL_SEMANTICS_VERSION":"copied_source",
     "VERDICT_SEMANTICS_VERSION":"copied_source","DATA_CONTINUITY_SEMANTICS_VERSION":"synthetic_pass",
     "CANDIDATE_GATE_PROJECTION_SEMANTICS_VERSION":"synthetic_pass",
     "data_continuity_evaluation":lambda doc,p:{"passed":True},"research_identity":lambda task:{}}
hlines=select_functions(ABSORBER,["is_strategy_artifact_task","verdict","minimum_trades_gate","candidate_gate_evaluation","build_records"],hub)
gates={"minimum_trades":20,"minimum_profit_factor":1.05,"minimum_net_pnl":0,
       "minimum_slippage_stress_net":0,"maximum_drawdown":0.15,"maximum_unknown_exit_ratio":0.05}
params={"task_family":"bnb_strategy_family_artifact_v1","candidate_id":"SYNTHETIC_ONLY",
        "candidate_stage":"discovery","research_only":True,"stake_amount":100,
        "slippage_assumption":0.0005,"success_gates":gates}
verdicts=[]
for n,net,pf in [(0,0,0),(2,5,2),(30,5,2)]:
    summary={"total_trades":n,"profit_total_abs":net,"profit_factor":pf,"max_drawdown":0,
             "unknown_ratio":0,"fee_estimate":0,"result_file":"synthetic.json"}
    direct=hub["verdict"](summary,20)[0]
    built,_=hub["build_records"]({"task_id":"SYNTHETIC_ONLY","stored_as":"SYNTHETIC_ONLY.json"},
                {"created_at":"2000-01-01T00:00:00+00:00"},summary,"synthetic",{"params":params})
    verdicts.append({"trade_count":n,"net":net,"direct_verdict":direct,
                     "final_verdict":built["verdict"],"failed_checks":built["candidate_gate"]["failed_checks"]})
assert [(v["direct_verdict"],v["final_verdict"]) for v in verdicts]==[
    ("NO_TRADES","NEGATIVE"),("INCONCLUSIVE_THIN_SAMPLE","NEGATIVE"),("POSITIVE","POSITIVE")]

out={"purpose":"implementation semantics only; synthetic, not economic evidence",
     "remote_writes":False,"dispatch":False,"protected_results_read":False,
     "source_hashes":{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (WORKER,ABSORBER)},
     "source_function_lines":{"worker":wlines,"hub":hlines},
     "funding_scaling":funding,
     "stake_basis":{"requested_stake":100,"actual_synthetic_trade_stake":60,"fee_diagnostic":metrics["fee_estimate"],
                    "reported_slippage":metrics["slippage_cost_estimate"],"actual_equal_rate_stake_proxy_slippage":0.06},
     "percentage_unit":{"input_profit_total_ratio":0.01,"reported_profit_total_pct":metrics["profit_total_pct"],"expected_percent":1.0},
     "terminal_status_overwrite":verdicts,"all_assertions_passed":True}
(HERE/"semantic_probes.json").write_text(json.dumps(out,indent=2)+"\n")
print(json.dumps({k:v for k,v in out.items() if k not in {"source_function_lines","source_hashes"}},indent=2))
