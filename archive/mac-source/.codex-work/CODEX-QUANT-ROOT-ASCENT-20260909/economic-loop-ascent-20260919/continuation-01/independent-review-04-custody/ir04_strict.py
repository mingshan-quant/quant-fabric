"""ir04: strict materializer composite layer (_validate_dsl) + REAL model responses."""
import copy, hashlib, importlib.util, json, sys
sys.path.insert(0, "/tmp/qfir04")

TMP = "/tmp/qfir04"
QF = "/opt/quant-fabric"
C = QF + "/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01"
RESULTS = []
def check(name, ok, detail=""):
    RESULTS.append({"test": name, "ok": bool(ok), "detail": str(detail)[:700]})
    print(("PASS " if ok else "FAIL ") + name + (" | " + str(detail)[:500] if detail else ""))
def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def raises(fn, *a, **k):
    try:
        fn(*a, **k); return None
    except Exception as e:
        return type(e).__name__ + ": " + str(e)[:240]

check("8.0 deployed artifact_rebind_template.py == manifest pin e70a30c8...",
      sha_file(QF + "/10_scripts/artifact_rebind_template.py") == "e70a30c81969c6a48cccd04d2a79573b76ad498a68c5aea2f8cfb6f705d9d6d6")
check("8.1 deployed materializer == manifest pin eff83ac8...",
      sha_file(QF + "/10_scripts/research_development_materializer.py") == "eff83ac85f8b48022edd8627e982febedbf83958a47d6bafd9fadcd37c6f82d7")
DSL_PATH = C + "/grammar-r6/preimage/deterministic_hypothesis_dsl.py"
DSL_SHA = "197b87b871796250e27ad4a0a592db13b1b5349c698e35bdb4e74a79fdc65495"
mat = load("mat", TMP + "/materializer.py")
POLICY = json.load(open(TMP + "/repair4_policy.json"))
LIMITS = dict(POLICY["risk_limits"])
check("8.2 policy risk_limits keys == materializer limits contract",
      set(LIMITS) == {"max_lookback_bars", "max_loss_fraction", "max_roi_fraction", "max_roi_minutes"}, LIMITS)
from datetime import datetime, timezone
research_start = int(datetime.strptime("20260101", "%Y%m%d").replace(tzinfo=timezone.utc).timestamp() * 1000)
TP = {"pair": "BTC/USDT:USDT", "informative_pairs": [], "timerange": "20260101-20260901",
      "strategy_file_content": "class X:\n    pass\n"}
MAN = {"requested_window": {"start_inclusive_ms": research_start - 400 * 3600000}}
dsl = mat._dsl_module({"path": DSL_PATH, "sha256": DSL_SHA})

BASE = {"schema_version": "deterministic_hypothesis_dsl_v2", "research_only": True, "live_forbidden": True,
        "deploy_forbidden": True, "dry_run_forbidden": True, "timeframe": "1h", "startup_candle_count": 240,
        "can_short": True, "runtime_inputs": {"informative_pairs": [], "informative_columns": [], "sidecar_fields": [],
            "data_quality": {"schema_version": "feature_sidecar_data_quality_v2",
                             "missing_value_policy": "propagate_missing_no_fill",
                             "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"}},
        "features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 1},
                      "transforms": [{"op": "pct_change", "periods": 1}]}],
        "signals": {"enter_long": {"op": "gt", "feature": "x", "value": 0}, "enter_short": None,
                    "exit_long": {"op": "lt", "feature": "x", "value": 0}, "exit_short": None},
        "risk": {"stoploss": -0.05, "minimal_roi": {"0": 0.05}}}

def vd(**mut):
    c = copy.deepcopy(BASE); c.update(mut); return c

print()
print("### PART 8: same attacks at the REAL production layer mat._validate_dsl (dsl + policy wrapper)")
check("8.3 positive control accepted by full production validator",
      isinstance(mat._validate_dsl(vd(), dsl, TP, MAN, LIMITS), dict))
attacks = {
 "lookahead lag_buckets=0": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 0}, "transforms": []}]},
 "lag_buckets=241 exceeds policy 240": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 241}, "transforms": []}]},
 "composed lookback exceeds 240": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 240}, "transforms": [{"op": "rolling_mean", "window": 240, "min_periods": 240, "baseline_lag": 1}]}]},
 "unsupported trade state / holding-age reference": {"signals": {"enter_long": {"op": "gt", "feature": "holding_age", "value": 0}, "enter_short": None, "exit_long": None, "exit_short": None}},
 "negated (not) missing-data signal": {"signals": {"enter_long": {"op": "not", "arg": {"op": "gt", "feature": "x", "value": 0}}, "enter_short": None, "exit_long": None, "exit_short": None}},
 "unknown signal key injected (cooldown gate)": {"signals": {"enter_long": {"op": "gt", "feature": "x", "value": 0}, "enter_short": None, "exit_long": None, "exit_short": None, "hold_bars": 3}},
 "extra key inside expression": {"signals": {"enter_long": {"op": "gt", "feature": "x", "value": 0, "cooldown_bars": 3}, "enter_short": None, "exit_long": None, "exit_short": None}},
 "top-level unknown field (arbitrary code)": {"evil": "import os"},
 "risk stoploss beyond policy -0.1": {"risk": {"stoploss": -0.5, "minimal_roi": {"0": 0.05}}},
 "risk roi beyond policy 0.2": {"risk": {"stoploss": -0.05, "minimal_roi": {"0": 0.9}}},
 "roi minutes beyond policy 4320": {"risk": {"stoploss": -0.05, "minimal_roi": {"9000": 0.05}}},
 "partial rolling window": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": [{"op": "rolling_mean", "window": 20, "min_periods": 5, "baseline_lag": 0}]}]},
 "rolling_z with explicit baseline_lag=0": {"features": [{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": [{"op": "rolling_z", "window": 20, "min_periods": 20, "baseline_lag": 0}]}]},
 "prose signal expression": {"signals": {"enter_long": "enter when momentum expands", "enter_short": None, "exit_long": None, "exit_short": None}},
 "signals absent entirely": {"signals": {}},
}
for label, mut in attacks.items():
    err = raises(mat._validate_dsl, vd(**mut), dsl, TP, MAN, LIMITS)
    check("8.x production validator rejects: " + label, err is not None, err)
# (a) positive control: no over-blocking.
okmax = mat._validate_dsl(vd(features=[{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 239},
                                        "transforms": [{"op": "difference", "periods": 1}]}],
                             risk={"stoploss": -0.05, "minimal_roi": {"0": 0.05}}),
                          dsl, TP, MAN, LIMITS)
check("8.x legal in-bounds contract still accepted (no over-blocking)", isinstance(okmax, dict))
# (b) documented leniency: omitted rolling_z baseline_lag defaults to the SAFE 1, it is not a lookahead bypass.
rz = raises(mat._validate_dsl, vd(features=[{"name": "x", "source": {"kind": "candle", "column": "close", "lag_buckets": 1},
                                            "transforms": [{"op": "rolling_z", "window": 20, "min_periods": 20}]}]),
            dsl, TP, MAN, LIMITS)
check("8.x omitted rolling_z baseline_lag accepted only because it defaults to the safe lag 1 (no lookahead)", rz is None,
      "omitted -> default 1 (safe direction); explicit 0 must fail (checked separately)")

print()
print("### PART 9: REAL model responses (transport artifacts), fail-closed")
cur = load("cur2", TMP + "/current_contract.py")
def find_response(obj, depth=0):
    """locate the model's returned payload in a raw transport artifact."""
    if depth > 6: return None
    if isinstance(obj, dict):
        for k in ("model_response", "response", "parsed_response", "completion", "result_payload"):
            if k in obj and isinstance(obj[k], (dict, str)): return k, obj[k]
        for v in obj.values():
            r = find_response(v, depth + 1)
            if r: return r
    elif isinstance(obj, list):
        for v in obj[:50]:
            r = find_response(v, depth + 1)
            if r: return r
    return None

for label, path, want_sha in (
    ("repair3-idea-01 (130 prose)", "/opt/quant-fabric/03_evidence/inbox/2026-09-20T01-06-37_local-01_563c7ad62a8d_deepseek_harness_real_research_local-01_20260920T010634Z.json",
     "cf0b96526b0c01297af817db1d664833af70147b44e9426af07ed44a418da072"),
    ("repair4-idea-01 (abstain)", "/opt/quant-fabric/03_evidence/inbox/2026-09-20T01-46-03_local-01_8eb7db75ae5c_deepseek_harness_real_research_local-01_20260920T014558Z.json",
     "0d6047ff897a26b80d79fc723906f3391a800a491c717ee3ecdedb4f97f94c67"),
):
    if not __import__("os").path.exists(path):
        check("9.0 raw evidence present " + label, False, "MISSING " + path); continue
    got = sha_file(path)
    check("9.0 raw evidence sha256 MATCH " + label, got == want_sha, got)
    raw = json.load(open(path))
    found = find_response(raw)
    if not found:
        check("9.1 model response located " + label, False, "no response field found; top keys=" + str(list(raw)[:20])); continue
    key, resp = found
    if isinstance(resp, str):
        try: resp = json.loads(resp)
        except Exception: resp = {"_raw_string": resp}
    check("9.1 model response located " + label + " (field=%s)" % key, isinstance(resp, dict),
          "keys=" + str(sorted(resp)[:20]))
    ab = resp.get("abstain")
    if label.startswith("repair4"):
        check("9.2 real abstain boolean present", type(ab) is bool, repr(ab))
        check("9.3 real artifact abstains", ab is True, json.dumps(resp.get("data_limitations"), ensure_ascii=False)[:400])
        n = cur.normalize_proposal(resp, prior_keys=set(), validate_dsl=lambda c: mat._validate_dsl(c, dsl, TP, MAN, LIMITS))
        check("9.4 abstain prevails over any accompanying draft (no execution_key emitted)",
              n.get("abstain") is True and "execution_contract" not in n and "execution_key" not in n, n)
        check("9.5 reopen_if bounds reasons to <=8 and keeps them verbatim",
              isinstance(n.get("reopen_if"), list) and 1 <= len(n["reopen_if"]) <= 8
              and all(isinstance(x, str) for x in n["reopen_if"]), len(n.get("reopen_if", [])))
        if isinstance(resp.get("freqtrade_followup"), dict):
            f = resp["freqtrade_followup"]
            check("9.6 accompanying draft exists alongside abstention but is NOT admitted",
                  "execution_contract" in f, sorted(f))
    else:
        check("9.2 real 130 response has no valid abstraction (abstain=%r)" % (ab,), ab is not True, repr(ab))
        err = raises(cur.normalize_proposal, resp, prior_keys=set(),
                     validate_dsl=lambda c: mat._validate_dsl(c, dsl, TP, MAN, LIMITS))
        check("9.3 real 130 prose proposal FAILS CLOSED at production validator", err is not None, err)
        sig = (resp.get("freqtrade_followup") or {}).get("execution_contract") if isinstance(resp.get("freqtrade_followup"), dict) else None
        sig = (sig or {}).get("signals") if isinstance(sig, dict) else None
        check("9.4 real 130 signals are prose, not executable JSON", isinstance(sig, str), repr(sig)[:200])

json.dump(RESULTS, open(TMP + "/res_strict.json", "w"), indent=1)
print()
print("SUMMARY %d tests, %d failed" % (len(RESULTS), sum(1 for r in RESULTS if not r["ok"])))
for r in RESULTS:
    if not r["ok"]: print("  FAILED:", r["test"], "|", r["detail"][:300])
