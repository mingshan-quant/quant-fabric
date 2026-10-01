"""independent-review-04 harness: R6 selector, typed guidance, normalization, strict validator.

Reviewer-authored. Reads frozen bytes read-only; writes only under /tmp/qfir04.
No model calls, no network, no economic dispatch, no writes to frozen target.
"""
import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import traceback

QF = "/opt/quant-fabric"
C = QF + "/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01"
TMP = "/tmp/qfir04"

RESULTS = []
def check(name, ok, detail=""):
    RESULTS.append({"test": name, "ok": bool(ok), "detail": str(detail)[:600]})
    print(("PASS " if ok else "FAIL ") + name + (" | " + str(detail)[:400] if detail else ""))

def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def stable_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def jb(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()

def raises(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except Exception as e:
        return type(e).__name__ + ": " + str(e)[:200]

print("### PART 1: identity recompute (reviewer-owned path)")
man = C + "/grammar-frozen/delivery-manifest.json"
man_sha = sha_file(man)
check("1.1 manifest sha256 == claim 287c23d1...", man_sha == "287c23d1a6a571277994f22c2adbf7cd7e6ae574ee8a814f834588e8cff4307f", man_sha)
MAN = json.load(open(man))
ptr = json.load(open(QF + "/00_root_seed/current_root_package.json"))
root_file = ptr["path"]
root_sha = sha_file(root_file)
check("1.2 active root sha256 == claim 30efd540...", root_sha == "30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619", root_sha)
ident = stable_hash({"manifest_id": MAN["manifest_id"], "manifest_sha256": man_sha,
                     "active_root_sha256": root_sha})
check("1.3 recomputed delivery identity == 7525e2d2...", ident == "7525e2d2e441eea18b1f43ce7d1bef9982c029846701e95d4ac3354779ebbeb6", ident)
check("1.4 manifest.manifest_id matches bound manifest_id",
      MAN["manifest_id"] == "QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1-CONTINUATION-01-GRAMMAR-CORRECTION", MAN["manifest_id"])

print()
print("### PART 2: R6 source byte-binding and historical-reconstruction (structural)")
r6 = QF + "/10_scripts/research_development_supply_contract.py"
r6_sha = sha_file(r6)
check("2.1 deployed R6 sha256 == 11130514...", r6_sha == "11130514fca4971fb3c7371354320557279f9786ff7aade657e3e5f1c8d48a1f", r6_sha)
check("2.2 frozen revision-01 candidate bytes == deployed bytes",
      sha_file(C + "/grammar-r6/revision-01/candidate/research_development_supply_contract.py") == r6_sha)
pd = open(TMP + "/full_delta.diff").read()
hunks = [l for l in pd.splitlines() if l.startswith("@@")]
check("2.3 real-deployed-preimage(2d7a0c25) -> R6 delta has exactly 2 hunks", len(hunks) == 2, hunks)
pre_lines = open(TMP + "/deployed_preimage_2d7a0c25.py").read().splitlines(True)
cur_lines = open(TMP + "/current_contract.py").read().splitlines(True)
check("2.4 preimage head 1..169 byte-identical to R6 head",
      "".join(pre_lines[:169]) == "".join(cur_lines[:169]))
check("2.5 preimage tail 213..244 byte-identical to R6 tail 253..284",
      "".join(pre_lines[212:]) == "".join(cur_lines[252:]), (len(pre_lines), len(cur_lines)))
# legacy request literal present verbatim in both
legacy_lit = "'Develop ONE falsifiable economic research proposal for the existing exposed historical sample. '"
check("2.6 legacy request literal unchanged", legacy_lit in open(TMP + "/deployed_preimage_2d7a0c25.py").read() and legacy_lit in open(TMP + "/current_contract.py").read())

print()
print("### PART 3: differential legacy (no-selector) reconstruction, current vs real preimage")
cur = load("cur", TMP + "/current_contract.py")
pre = load("pre", TMP + "/deployed_preimage_2d7a0c25.py")
DSL_SHA_EXPECTED = "197b87b871796250e27ad4a0a592db13b1b5349c698e35bdb4e74a79fdc65495"
DSL_PATH = C + "/grammar-r6/preimage/deterministic_hypothesis_dsl.py"
check("0.1 frozen preimage DSL bytes == manifest pin 197b87b8...", sha_file(DSL_PATH) == DSL_SHA_EXPECTED, sha_file(DSL_PATH))
check("0.2 deployed 10_scripts deterministic_hypothesis_dsl.py == same frozen bytes",
      sha_file(QF + "/10_scripts/deterministic_hypothesis_dsl.py") == DSL_SHA_EXPECTED,
      sha_file(QF + "/10_scripts/deterministic_hypothesis_dsl.py"))
dsl = load("dsl", TMP + "/deterministic_hypothesis_dsl.py")
POLICY = json.load(open(TMP + "/repair4_policy.json"))
POL = copy.deepcopy(POLICY)
POL.pop("prompt_contract", None)
OBS = {"ohlcv": "declared", "bars": 4320}
CTXS = {
 "empty": {"previous_proposals": [], "development_results": []},
 "projected_empty": {"previous_proposals": [], "development_results": [],
                     "feedback_projection_version": "development_feedback_projection_v1"},
 "projected_prose": {"previous_proposals": [{"hypothesis": "H" * 900, "reason": "R" * 900}],
                     "development_results": [{"mechanism": "M" * 900, "intervention": "I" * 900}],
                     "feedback_projection_version": "development_feedback_projection_v1",
                     "parent_evidence_refs": ["x"]},
 "projected_partial": {"previous_proposals": [{"hypothesis": "a" * 40, "reason": "b" * 40}],
                       "development_results": [], "risk_limits_seen": {"max_loss_fraction": 0.1},
                       "feedback_projection_version": "development_feedback_projection_v1"},
}
for label, ctx in CTXS.items():
    try:
        a = jb(pre.model_request(POL, 1, ctx, OBS))
        b = jb(cur.model_request(POL, 1, ctx, OBS))
        check("3.x no-selector byte-identical vs real preimage [" + label + "]", a == b,
              "len=%d" % len(b))
    except Exception as e:
        check("3.x no-selector byte-identical vs real preimage [" + label + "]", False,
              "raised " + type(e).__name__ + ": " + str(e)[:200])

print()
print("### PART 4: selector semantics")
bad = ["typed_dsl_guidance_v1", "typed_dsl_guidance_v3", "", "TYPED_DSL_GUIDANCE_V2", "typed-dsl-guidance-v2"]
for v in bad:
    p = copy.deepcopy(POL); p["prompt_contract"] = v
    err = raises(cur.model_request, p, 1, CTXS["empty"], OBS)
    check("4.x unknown selector fails: %r" % v, err is not None and "supply_prompt_contract_unknown" in err, err)
p = copy.deepcopy(POL); p["prompt_contract"] = None
err = raises(cur.model_request, p, 1, CTXS["empty"], OBS)
check("4.x explicit null selector fails", err is not None and "supply_prompt_contract_unknown" in err, err)

GOOD = copy.deepcopy(POLICY)
typed = cur.typed_dsl_guidance_v2()
req_t = cur.model_request(GOOD, 1, CTXS["empty"], OBS)
rr_t = req_t["params"]["research_request"]
check("4.5 explicit typed_dsl_guidance_v2 selects typed guidance", rr_t.startswith(typed), rr_t[:120])
check("4.6 typed guidance drops legacy 8-family prose",
      "eight legacy families" not in rr_t and "not a blanket ban" not in rr_t)
check("4.7 typed guidance carries abbreviation grammar",
      "N=int1..240" in rr_t and "W=int2..240" in rr_t and "L=int0..240" in rr_t)
req_l = cur.model_request(POL, 1, CTXS["empty"], OBS)
req_pre_same_policy = pre.model_request(GOOD, 1, CTXS["empty"], OBS)
check("4.8 legacy path does NOT carry typed abbreviation grammar", "N=int1..240" not in req_l["params"]["research_request"])
check("4.9 request+artifact within declared 6200 transport bound",
      len(rr_t) + len(json.dumps(req_t["params"]["input_artifact"], separators=(",", ":"))) <= 6200)

print()
print("### PART 5: legacy identity envelope preserved across selector change")
IDKEYS = ["task_id", "task_type", "target_node", "priority", "source_metric",
          "required_capabilities", "require_worker_version"]
check("5.1 top-level identity envelope identical typed vs legacy", all(req_t[k] == req_l[k] for k in IDKEYS),
      {k: (req_t[k], req_l[k]) for k in IDKEYS if req_t[k] != req_l[k]})
# Same policy bytes through the REAL preimage interpreter: nonce/policy-sha must be identical,
# only the prompt text may differ (that is the whole point of the selector).
PKEYS = ["research_only", "trading_forbidden", "live_forbidden", "deploy_forbidden", "no_trade_guard",
         "no_exchange_data", "challenge_nonce", "timeout_seconds", "supply_policy_sha256", "supply_sequence",
         "dedup_key", "freqtrade_reference"]
check("5.2 params identity/governance envelope identical to real-preimage for identical policy bytes",
      all(req_t["params"][k] == req_pre_same_policy["params"][k] for k in PKEYS),
      {k: (req_t["params"][k], req_pre_same_policy["params"][k]) for k in PKEYS if req_t["params"][k] != req_pre_same_policy["params"][k]})
check("5.2b only the research_request text differs from the legacy interpreter",
      req_t["params"]["research_request"] != req_pre_same_policy["params"]["research_request"]
      and {k: v for k, v in req_t["params"].items() if k != "research_request"}
          == {k: v for k, v in req_pre_same_policy["params"].items() if k != "research_request"})
check("5.2c typed vs legacy policy bytes legitimately yield different nonce/policy-sha (selector is bound)",
      req_t["params"]["challenge_nonce"] != req_l["params"]["challenge_nonce"]
      and req_t["params"]["supply_policy_sha256"] != req_l["params"]["supply_policy_sha256"])
check("5.3 input_artifact identical typed vs legacy",
      jb(req_t["params"]["input_artifact"]) == jb(req_l["params"]["input_artifact"]))
check("5.4 task_id/dedup_key shape",
      req_t["task_id"].endswith("-idea-01") and req_t["params"]["dedup_key"] == req_t["task_id"], req_t["task_id"])
check("5.5 nonce recomputes from digest(policy)+sequence+context on the typed path",
      req_t["params"]["challenge_nonce"] == cur.digest({"policy": cur.digest(GOOD), "sequence": 1,
                                                        "context": CTXS["empty"]})[:32])

print()
print("### PART 6: abstention precedence and required-reason strictness")
def strict_validator(contract):
    return dsl.validate_execution_contract(contract)

valid_draft = {
    "abstain": False,
    "mechanism_class": "volatility_burst_reversal", "hypothesis": "h" * 40,
    "falsifiers": ["f" * 20], "uncertainty": "u" * 20,
    "freqtrade_followup": {
        "execution_contract": {"schema_version": "deterministic_hypothesis_dsl_v2", "research_only": True,
            "live_forbidden": True, "deploy_forbidden": True, "dry_run_forbidden": True,
            "timeframe": "1h", "startup_candle_count": 240, "can_short": True,
            "runtime_inputs": {"informative_pairs": [], "informative_columns": [], "sidecar_fields": [],
                "data_quality": {"schema_version": "feature_sidecar_data_quality_v2",
                    "missing_value_policy": "propagate_missing_no_fill",
                    "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"}},
            "features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 1},
                          "transforms": [{"op": "pct_change", "periods": 1}]}],
            "signals": {"enter_long": {"op": "gt", "feature": "x", "value": 0}, "enter_short": None,
                        "exit_long": {"op": "lt", "feature": "x", "value": 0}, "exit_short": None},
            "risk": {"stoploss": -0.05, "minimal_roi": {"0": 0.05}}},
        "experiment_kind": "MECHANISM", "fresh_reason": "r" * 30,
        "information_source": "observed", "mechanism_relation": "new"}}
n = cur.normalize_proposal(valid_draft, prior_keys=set(), validate_dsl=strict_validator)
check("6.1 positive control: valid draft normalizes (abstain False)", n.get("abstain") is False and len(n.get("execution_key", "")) == 64)

ab = dict(valid_draft); ab["abstain"] = True
ab["data_limitations"] = ["per-bar input absent", "parent lineage omitted"]
n2 = cur.normalize_proposal(ab, prior_keys=set(), validate_dsl=strict_validator)
check("6.2 abstain=true takes precedence over an accompanying whole draft",
      n2.get("abstain") is True and "execution_contract" not in n2 and "execution_key" not in n2 and n2.get("reopen_if") == ab["data_limitations"], n2)
for badv in [1, 0, "true", "false", None]:
    m = dict(valid_draft); m["abstain"] = badv
    err = raises(cur.normalize_proposal, m, prior_keys=set(), validate_dsl=strict_validator)
    check("6.x non-boolean abstain rejected %r" % (badv,), err is not None and "proposal_abstain_boolean_required" in err, err)
m = dict(valid_draft); m["abstain"] = True
err = raises(cur.normalize_proposal, m, prior_keys=set(), validate_dsl=strict_validator)
check("6.x abstain without data_limitations rejected", err is not None and "abstain_requires_specific_reopen_conditions" in err, err)
m = dict(valid_draft); m["abstain"] = True; m["data_limitations"] = ["  "]
err = raises(cur.normalize_proposal, m, prior_keys=set(), validate_dsl=strict_validator)
check("6.x abstain with blank reason rejected", err is not None and "abstain_requires_specific_reopen_conditions" in err, err)
m = dict(valid_draft); m["abstain"] = False
m["freqtrade_followup"] = dict(valid_draft["freqtrade_followup"])
dup = cur.normalize_proposal(valid_draft, prior_keys=set(), validate_dsl=strict_validator)
err = raises(cur.normalize_proposal, valid_draft, prior_keys={dup["execution_key"]}, validate_dsl=strict_validator)
check("6.x duplicate executable semantics refused even with renamed mechanics",
      err is not None and "duplicate_executable_semantics" in err, err)

print()
print("### PART 7: strict materializer DSL validator — lookahead / trade state / injection attacks")
def contract(**mut):
    c = copy.deepcopy(valid_draft["freqtrade_followup"]["execution_contract"])
    c.update(mut)
    return c

base = dsl.validate_execution_contract(contract())
check("7.0 positive control: valid DSL accepted by frozen strict validator", isinstance(base, dict) and "features" in base)

attacks = {
 "lookahead lag_buckets=0": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 0}, "transforms": []}]},
 "lookahead lag_buckets=241 > policy 240": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 241}, "transforms": []}]},
 "composed lookback exceeds 240": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 240}, "transforms": [{"op": "rolling_mean", "window": 240, "min_periods": 240, "baseline_lag": 1}]}]},
 "unsupported trade state (holding age feature)": {"features": [{"name": "holding_age", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": []}],
     "signals": {"enter_long": {"op": "gt", "feature": "holding_age", "value": 0}, "enter_short": None, "exit_long": None, "exit_short": None}},
 "undefined feature referenced": {"signals": {"enter_long": {"op": "gt", "feature": "never_defined", "value": 0}, "enter_short": None, "exit_long": None, "exit_short": None}},
 "cooldown op injected": {"signals": {"enter_long": {"op": "cooldown", "feature": "x", "value": 0}, "enter_short": None, "exit_long": None, "exit_short": None}},
 "negated (not) missing-data signal": {"signals": {"enter_long": {"op": "not", "arg": {"op": "gt", "feature": "x", "value": 0}}, "enter_short": None, "exit_long": None, "exit_short": None}},
 "prose string as signal expression": {"signals": {"enter_long": "buy when momentum is strong", "enter_short": None, "exit_long": None, "exit_short": None}},
 "all signals null": {"signals": {"enter_long": None, "enter_short": None, "exit_long": None, "exit_short": None}},
 "unknown signal key injected": {"signals": {"enter_long": {"op": "gt", "feature": "x", "value": 0}, "enter_short": None, "exit_long": None, "exit_short": None, "hold": None}},
 "extra key inside expression": {"signals": {"enter_long": {"op": "gt", "feature": "x", "value": 0, "cooldown_bars": 3}, "enter_short": None, "exit_long": None, "exit_short": None}},
 "top-level unknown field (arbitrary code)": {"evil": "import os"},
 "risk stoploss beyond -0.1": {"risk": {"stoploss": -0.5, "minimal_roi": {"0": 0.05}}},
 "risk roi beyond 0.2": {"risk": {"stoploss": -0.05, "minimal_roi": {"0": 0.9}}},
 "roi minutes beyond 4320": {"risk": {"stoploss": -0.05, "minimal_roi": {"9000": 0.05}}},
 "partial rolling window": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": [{"op": "rolling_mean", "window": 20, "min_periods": 5, "baseline_lag": 0}]}]},
 "rolling_z without baseline_lag": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": [{"op": "rolling_z", "window": 20, "min_periods": 20}]}]},
 "feature overwrites runtime column": {"features": [{"name": "close", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": []}]},
 "empty signals object": {"signals": {}},
}
for label, mut in attacks.items():
    err = raises(dsl.validate_execution_contract, contract(**mut))
    check("7.x attack rejected: " + label, err is not None, err)

print()
RESULTS_JSON = RESULTS
json.dump(RESULTS_JSON, open(TMP + "/res_grammar_part1.json", "w"), indent=1)
print()
print("SUMMARY %d tests, %d failed" % (len(RESULTS), sum(1 for r in RESULTS if not r["ok"])))
for r in RESULTS:
    if not r["ok"]:
        print("  FAILED:", r["test"], "|", r["detail"])
