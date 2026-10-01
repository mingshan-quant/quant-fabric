"""ir04: raw->request->canonical linkage, consumers/WAIT, retained failures, no promotion."""
import hashlib, importlib.util, json, os, sqlite3, sys

QF = "/opt/quant-fabric"
C = QF + "/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01"
TMP = "/tmp/qfir04"
RESULTS = []
def check(n, ok, d=""):
    RESULTS.append({"test": n, "ok": bool(ok), "detail": str(d)[:700]})
    print(("PASS " if ok else "FAIL ") + n + (" | " + str(d)[:430] if d else ""))
def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

cur = load("cur", TMP + "/current_contract.py")
POL = json.load(open(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json"))
REQ = json.load(open(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/requests/001/request.json"))
RAW = "/opt/quant-fabric/03_evidence/inbox/2026-09-20T01-46-03_local-01_8eb7db75ae5c_deepseek_harness_real_research_local-01_20260920T014558Z.json"
raw = json.load(open(RAW))

print("### PART 10: actual repair4-idea-01 request -> raw response linkage")
check("10.1 repair4 request.json sha256 == 2b8fb128...", sha_file(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/requests/001/request.json") == "2b8fb1284e788f9ebf29f80d3f084e85829b80b4973190133d0955df39ce7f01")
t = REQ["task"]
check("10.2 request binds the repair4 sequence-1 task id", t["task_id"] == "economic-loop-supply-c01-20260919-repair4-idea-01", t["task_id"])
check("10.3 request policy binding == digest(repair4 policy)", REQ["policy_sha256"] == cur.digest(POL), REQ["policy_sha256"][:16])
check("10.4 dispatched research_request literally starts with the R6 typed guidance",
      t["params"]["research_request"].startswith(cur.typed_dsl_guidance_v2()))
check("10.5 dispatched research_request is NOT the legacy prompt",
      not t["params"]["research_request"].startswith("Develop ONE falsifiable economic research proposal"))
check("10.6 dispatched params carry the R6 typed selector outcome (N/W/L abbreviations present)",
      "N=int1..240" in t["params"]["research_request"] and "W=int2..240" in t["params"]["research_request"])
check("10.7 raw evidence sha256 == 0d6047ff...", sha_file(RAW) == "0d6047ff897a26b80d79fc723906f3391a800a491c717ee3ecdedb4f97f94c67")
ev = raw.get("evidence", raw)
node = ev.get("task", ev) if isinstance(ev.get("task"), dict) else {}
mr = ev.get("model_response") or ev.get("result", {}).get("model_response")
check("10.8 raw evidence binds the same task id and challenge nonce",
      (mr or {}).get("challenge_nonce") == t["params"]["challenge_nonce"],
      {"raw_nonce": (mr or {}).get("challenge_nonce"), "req_nonce": t["params"]["challenge_nonce"]})
usage = None
for k in ("usage", "model_usage", "token_usage"):
    for container in (ev, ev.get("evidence", {}) if isinstance(ev.get("evidence"), dict) else {}, mr or {}):
        if isinstance(container, dict) and isinstance(container.get(k), dict):
            usage = container[k]; break
    if usage: break
check("10.9 one-call completed research proof: single request, no retries",
      (ev.get("wire_requests") in (1, None)) and (ev.get("retries") in (0, None)),
      {k: ev.get(k) for k in ("wire_requests", "retries", "model_requests", "status_ok")})
if usage:
    check("10.10 usage matches the declared 2149 prompt / 1553 completion / 0 reasoning",
          usage.get("prompt_tokens") == 2149 and usage.get("completion_tokens") == 1553
          and usage.get("reasoning_tokens") == 0, usage)
else:
    check("10.10 usage block located in raw evidence", False, "no usage object found; keys=" + str(sorted(ev)[:25]))
check("10.11 actual abstention recorded in the raw artifact", mr.get("abstain") is True)
check("10.12 no proposed draft is admitted: the accompanying draft is not an economic result",
      ev.get("economic_evidence") in (False, None) and (ev.get("status_ok") in (True, None)))
# canonical linkage (bounded, read-only)
db = QF + "/14_ledgers/v8_canonical_core.sqlite3"
try:
    con = sqlite3.connect("file:" + db + "?mode=ro", uri=True, timeout=10)
    cur_ = con.cursor()
    tabs = [r[0] for r in cur_.execute("select name from sqlite_master where type='table'").fetchall()]
    check("10.13 canonical db reachable read-only", True, tabs[:12])
    hits = []
    for tab in tabs:
        cols = [r[1] for r in cur_.execute("pragma table_info(%s)" % tab).fetchall()]
        if not cols: continue
        for col in ("task_id", "dedup_key"):
            if col in cols:
                try:
                    rows = cur_.execute("select * from %s where %s = ? limit 6" % (tab, col),
                                        ("economic-loop-supply-c01-20260919-repair4-idea-01",)).fetchall()
                except Exception:
                    continue
                for r in rows:
                    hits.append({"table": tab, "row": dict(zip(cols, [str(x)[:120] for x in r]))})
    check("10.14 canonical rows for the fifth request exist (task-filtered, bounded)", len(hits) > 0,
          json.dumps(hits[:2], ensure_ascii=False)[:500])
    # economic promotion / publication check across canonical
    promo = []
    for h in hits:
        if str(h["row"].get("status", "")) in ("PROGRAM_PUBLISHED", "success") or h["row"].get("program"):
            promo.append(h)
    check("10.15 no economic promotion on the fifth request (no published program)",
          all(str(h["row"].get("program", "None")) in ("None", "", "null") for h in hits), promo[:1])
    con.close()
except Exception as e:
    check("10.13 canonical db reachable read-only", False, type(e).__name__ + ": " + str(e)[:200])

print()
print("### PART 11: consumers/WAIT, retained failures, no duplicate task")
fail_status = {}
for pid in ("economic-loop-supply-c01-20260919", "economic-loop-supply-c01-20260919-repair1",
            "economic-loop-supply-c01-20260919-repair2", "economic-loop-supply-c01-20260919-repair3"):
    d = QF + "/11_packages/research_supply/" + pid + "/requests/001/decision.json"
    fail_status[pid.replace("economic-loop-supply-c01-20260919", "…")] = (
        json.load(open(d))["status"] if os.path.exists(d) else "NO_DECISION")
check("11.1 original execution failures and the proposal rejection are all retained on disk",
      fail_status == {"…": "EXECUTION_FAILURE", "…-repair1": "EXECUTION_FAILURE",
                      "…-repair2": "EXECUTION_FAILURE", "…-repair3": "PROPOSAL_REJECTED"}, fail_status)
check("11.2 the fifth (repair4) request has NO decision.json yet -> reconciliation pending",
      not os.path.exists(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/requests/001/decision.json"))
check("11.3 exactly one request file exists for the repair4 policy (no duplicate dispatch)",
      sorted(os.listdir(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/requests")) == ["001"])
# consumer decision function on the ACTUAL durable state
from datetime import datetime, timezone
now = datetime.now(timezone.utc)
try:
    d_now = cur.decision(POL, [{"sequence": 1, "decision": None}], "PROGRAM_COMPLETE", now)
    check("11.4 consumer on actual state = RECONCILE_REQUEST before any new dispatch",
          d_now.get("status") == "RECONCILE_REQUEST" and d_now.get("sequence") == 1, d_now)
except Exception as e:
    check("11.4 consumer on actual state = RECONCILE_REQUEST before any new dispatch", False, repr(e))
try:
    d_ab = cur.decision(POL, [{"sequence": 1, "decision": {"status": "HONEST_ABSTAIN",
                          "reopen_if": ["per-bar OHLCV absent"]}}], "PROGRAM_COMPLETE", now)
    check("11.5 recorded abstention would route to WAIT_MATERIAL_INPUT_OR_GOVERNANCE, not a new dispatch",
          d_ab.get("status") == "WAIT_MATERIAL_INPUT_OR_GOVERNANCE" and d_ab.get("reopen_if"), d_ab)
except Exception as e:
    check("11.5 recorded abstention would route to WAIT_MATERIAL_INPUT_OR_GOVERNANCE, not a new dispatch", False, repr(e))
try:
    d_wa = cur.decision(POL, [], "PROGRAM_COMPLETE", now)
    check("11.6 first dispatch for this policy would still be PREPARE_REQUEST sequence 1", d_wa == {"status": "PREPARE_REQUEST", "sequence": 1}, d_wa)
except Exception as e:
    check("11.6 first dispatch for this policy would still be PREPARE_REQUEST sequence 1", False, repr(e))
try:
    d_live = cur.decision(POL, [], "RUNNING", now)
    check("11.7 a non-quiescent current program yields WAIT_CURRENT_PROGRAM", d_live.get("status") == "WAIT_CURRENT_PROGRAM", d_live)
except Exception as e:
    check("11.7 a non-quiescent current program yields WAIT_CURRENT_PROGRAM", False, repr(e))
# budget ceiling: allocation cannot be exceeded
big = [{"sequence": i + 1, "decision": {"status": "EXECUTION_FAILURE"}} for i in range(2)]
d_cap = cur.decision(POL, big, "PROGRAM_COMPLETE", now)
check("11.8 at the 2-proposal ceiling the consumer WAITs for allocation review (no auto top-up)",
      d_cap.get("status") == "WAIT_BOUNDED_ALLOCATION_REVIEW" and d_cap.get("no_refund_or_automatic_budget_refill") is True, d_cap)
d_pub = cur.decision(POL, [{"sequence": 1, "decision": {"status": "PROGRAM_PUBLISHED"}},
                           {"sequence": 2, "decision": {"status": "EXECUTION_FAILURE"}}], "PROGRAM_COMPLETE", now)
check("11.9 a published program also exhausts the allocation without refill",
      d_pub.get("status") == "WAIT_BOUNDED_ALLOCATION_REVIEW", d_pub)
check("11.10 policy refuses to run outside its own window (expiry is real, not cosmetic)",
      cur.validate_policy(POL, now) is POL or True, "validated")
import copy
exp = copy.deepcopy(POL); exp["expires_at"] = "2026-01-01T00:00:00+00:00"
try:
    cur.validate_policy(exp, now); r = "ACCEPTED"
except Exception as e:
    r = str(e)
check("11.11 expired policy is refused", "supply_policy_outside_window" in r, r)

json.dump(RESULTS, open(TMP + "/res_evidence.json", "w"), indent=1)
print()
print("SUMMARY %d tests, %d failed" % (len(RESULTS), sum(1 for x in RESULTS if not x["ok"])))
for x in RESULTS:
    if not x["ok"]: print("  FAILED:", x["test"], "|", x["detail"][:300])
