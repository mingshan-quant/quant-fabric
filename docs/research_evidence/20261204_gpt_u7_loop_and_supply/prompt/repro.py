"""Deterministic instruction counterexamples, not production/backtest evidence.
Run: python3 /workspace/scratch/48ad96244375/u7/prompt_independent/repro.py
"""
import json
from pathlib import Path

cases = []
def witness(name, input_, strict_result, bounded_result, assertion):
    assert assertion, name
    cases.append(dict(name=name, input=input_, unconditional_rule=strict_result,
                      scoped_rule=bounded_result, witness_verified=True))

# A valid observation can contain no improving target metric at all.
before = {"G1_net": 0, "O1": 1, "G2_adopted": 0}
after = {"G1_net": -1, "O1": 1, "G2_adopted": 0}
improving = [k for k in before if after[k] > before[k]]
witness("must_improve_every_round", {"before": before, "after": after},
        {"truthful_compliance_possible": bool(improving)},
        {"report": "G1恶化；O1/G2未改善；保留原数，决定继续/撤回"},
        not improving)

# Feasible work set may be empty during a valid pause or mature-label wait.
eligible_experiments = []
witness("experiment_always_running", {"eligible": eligible_experiments,
        "state": "人工暂停或全部有解除条件的有效等待"},
        {"running_experiment_required": 1, "feasible": len(eligible_experiments)},
        {"new_experiments": 0, "action": "按原暂停/等待条件续接"},
        len(eligible_experiments) < 1)

# A finite decision problem need not contain three nonduplicate feasible arms.
arms = {"baseline": {"contract_pass": False, "cost": 1},
        "minimal_fix": {"contract_pass": True, "cost": 1}}
witness("baseline_plus_two_for_every_item", {"feasible_distinct_arms": arms},
        {"required_arms": 3, "missing_distinct_arms": 3-len(arms)},
        {"arms": list(arms), "decisive": True}, len(arms) < 3)

# Restarting a naturally maturing 14d observation every two 3h rounds prevents maturity.
required_hours, round_hours = 14*24, 3
strict_age = 0
strict_mature = False
for round_id in range(1, 121):
    strict_age += round_hours
    strict_mature |= strict_age >= required_hours
    if round_id % 2 == 0:
        strict_age = 0
bounded_mature = 120 * round_hours >= required_hours
witness("two_rounds_confused_with_no_final_outcome",
        {"required_hours": required_hours, "round_hours": round_hours, "rounds": 120},
        {"matured": strict_mature}, {"matured": bounded_mature},
        not strict_mature and bounded_mature)

# 'No live reader' is weaker than 'no preservation obligation'.
artifacts = {"failed_trials.csv": {"live_readers": 0, "must_preserve": True},
             "previous_working_release": {"live_readers": 0, "must_preserve": True},
             "redundant_cache": {"live_readers": 0, "must_preserve": False}}
strict_deletes = [k for k, v in artifacts.items() if v["live_readers"] == 0]
bounded_deletes = [k for k, v in artifacts.items()
                   if v["live_readers"] == 0 and not v["must_preserve"]]
witness("delete_without_current_readers", artifacts,
        {"deletes": strict_deletes}, {"deletes": bounded_deletes},
        "failed_trials.csv" in strict_deletes and
        "failed_trials.csv" not in bounded_deletes)

# Staggering does not establish mutual exclusion for a valid long task.
a, b = (0, 110), (90, 180)
overlap = max(0, min(a[1], b[1]) - max(a[0], b[0]))
witness("stagger_is_not_single_writer", {"A_minutes": a, "B_minutes": b},
        {"same_domain_overlap_minutes": overlap},
        {"action": "同写域有效在途续接，B交反例或做独立域，不另起写者"},
        overlap == 20)

# An older comment can be materially edited after a newer comment was created.
posts = [{"id": 10, "created": 100, "updated": 300, "material_edit": True},
         {"id": 11, "created": 200, "updated": 200, "material_edit": False}]
safe_read_boundary = 250
latest = max(posts, key=lambda p: p["created"])
increment = [p["id"] for p in posts if p["updated"] > safe_read_boundary]
witness("only_previous_post_misses_old_edit", {"posts": posts, "safe_boundary": 250},
        {"reads": [latest["id"]]}, {"reads": increment},
        10 not in [latest["id"]] and 10 in increment)

# Whole-account net equity must exclude external flows; internal transfers cancel.
wallets_before = {"spot": 100, "futures": 50, "earn": 50}
wallets_after = {"spot": 130, "futures": 40, "earn": 50}
external_net_flow = 20
net_pnl = sum(wallets_after.values()) - sum(wallets_before.values()) - external_net_flow
witness("wallet_scope_and_external_flow", {"before": wallets_before,
        "after": wallets_after, "external_net_flow": external_net_flow},
        {"raw_equity_delta_claimed_as_profit": 20, "futures_only_delta": -10},
        {"whole_account_net_profit": net_pnl}, net_pnl == 0)

result = {"scope": "指令逻辑与最小算术反例；不代表生产收益或真实事故",
          "source_commit": "1188188389d5e788c1bb2d52c17b133e30f09365",
          "cases_verified": len(cases), "cases": cases}
output = Path(__file__).with_name("COUNTEREXAMPLES.json")
output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({"cases_verified": len(cases), "output": str(output)}, ensure_ascii=False))
