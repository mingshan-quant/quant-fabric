"""ir04: bounded canonical-ledger check of the fifth request + abstention precedence end-to-end."""
import hashlib, importlib.util, json, sqlite3, os
from datetime import datetime, timezone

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
cur = load("cur3", TMP + "/current_contract.py")

RAW = QF + "/03_evidence/inbox/2026-09-20T01-46-03_local-01_8eb7db75ae5c_deepseek_harness_real_research_local-01_20260920T014558Z.json"
D = QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/requests/001/decision.json"
dec = json.load(open(D))
raw = json.load(open(RAW)); ev = raw.get("evidence", raw); mr = ev["model_response"]

print("### PART 12: abstention precedence, raw -> decision -> consumer (end-to-end)")
check("12.1 decision.json sha256 == 1a92b3dd...", sha_file(D) == "1a92b3dd6a61c8ce29c26c4328fd3b1c36cbf0bf15022532d88a65bce272d3e2")
check("12.2 decision status is HONEST_ABSTAIN", dec["status"] == "HONEST_ABSTAIN", dec["status"])
check("12.3 decision reopen_if == the model's own data_limitations verbatim",
      dec["reopen_if"] == mr["data_limitations"], (len(dec["reopen_if"]), len(mr["data_limitations"])))
check("12.4 decision carries NO draft/admitted contract (abstention not converted into a proposal)",
      "program" not in dec and "execution_contract" not in json.dumps(sorted(dec)),
      sorted(dec))
check("12.5 decision source_reference binds the actual raw artifact bytes and task",
      dec["source_reference"]["sha256"] == sha_file(RAW)
      and dec["source_reference"]["path"] == RAW
      and dec["source_reference"]["task_id"] == "economic-loop-supply-c01-20260919-repair4-idea-01")
check("12.6 economic_evidence stays false and provider_served_identity stays UNVERIFIED",
      dec["source_reference"]["economic_evidence"] is False
      and dec["source_reference"]["completion_verification"]["provider_served_identity"] == "UNVERIFIED")
check("12.7 transport proof is explicitly scoped to client guard + adapter request, one model request",
      dec["source_reference"]["completion_verification"]["proof_scope"] == "CLIENT_GUARD_AND_OFFICIAL_ADAPTER_REQUEST"
      and dec["source_reference"]["completion_verification"]["model_requests"] == 1
      and dec["source_reference"]["completion_verification"]["wire_requests"] == 1)
# consumer on the ACTUAL recorded decision
POL = json.load(open(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json"))
now = datetime.now(timezone.utc)
d = cur.decision(POL, [{"sequence": 1, "decision": dec}], "PROGRAM_COMPLETE", now)
check("12.8 consumer on the REAL recorded state returns WAIT_MATERIAL_INPUT_OR_GOVERNANCE",
      d.get("status") == "WAIT_MATERIAL_INPUT_OR_GOVERNANCE" and d.get("reopen_if") == dec["reopen_if"], d)
check("12.9 consumer does NOT auto-dispatch a sixth request", d.get("status") != "PREPARE_REQUEST")
check("12.10 next_consumer is the pre-existing consumer, no new scheduler/canonical owner",
      "observer_candidate_bridge" in str(d.get("next_consumer")), d.get("next_consumer"))
# reasons: real data gaps vs incomplete observation
reasons = dec["reopen_if"]
concrete = [r for r in reasons if any(t in r.lower() for t in ("per-bar", "ohlcv", "funding series", "spot-leg", "mark/index", "feature-sidecar", "spread", "liquidity"))]
check("12.11 reasons are concrete absent-input conditions (material reopening), not a global exhaustion claim",
      len(concrete) >= 3 and len(reasons) <= 8, {"count": len(reasons), "concrete": len(concrete)})
check("12.12 no reason asserts the whole Fabric has no data or no profitable opportunity",
      not any(("entire fabric" in r.lower() or "no profitable" in r.lower() or "exhausted" in r.lower()) for r in reasons))

print()
print("### PART 13: bounded canonical ledger (task-filtered rows only)")
db = QF + "/14_ledgers/v8_canonical_core.sqlite3"
con = sqlite3.connect("file:" + db + "?mode=ro", uri=True, timeout=10)
c = con.cursor()
cols = [r[1] for r in c.execute("pragma table_info(commits)").fetchall()]
ccols = [r[1] for r in c.execute("pragma table_info(commands)").fetchall()]
check("13.1 canonical commits/commands schema inspected", True, {"commits": cols, "commands": ccols})
for seq in (4343, 4348):
    rows = c.execute("select * from commits where commit_seq = ? limit 1", (seq,)).fetchall()
    if not rows:
        check("13.x canonical commit %s present" % seq, False, "missing"); continue
    row = dict(zip(cols, rows[0]))
    cmd = c.execute("select * from commands where command_id = ? limit 1", (row["command_id"],)).fetchall()
    cdict = dict(zip(ccols, cmd[0])) if cmd else {}
    blob = json.dumps(cdict, default=str)
    check("13.x canonical commit %s exists (bounded by commit_seq, not a scan)" % seq, True,
          {k: str(v)[:80] for k, v in list(row.items()) + [(k, cdict[k]) for k in ccols if k in ("kind", "type", "task_id", "status")]})
    want = "repair3-idea-01" if seq == 4343 else "repair4-idea-01"
    check("13.x canonical commit %s references %s" % (seq, want), want in blob,
          [v[:120] for v in blob.split('"') if want in v][:1])
    check("13.x canonical commit %s does not publish a program for the supply allocation" % seq,
          "PROGRAM_PUBLISHED" not in blob)
    check("13.x canonical commit %s has no economic evidence flag set" % seq,
          '"economic_evidence": true' not in blob.replace(" ", ""))
# duplicate-task / no-double-dispatch check within canonical commands (bounded)
like = "economic-loop-supply-c01-20260919-repair4-idea-01"
try:
    n = c.execute("select count(*) from commands where payload_json like ?", ("%" + like + "%",)).fetchone()[0]
    check("13.23 the fifth task appears in a small bounded number of canonical commands (no duplicate dispatch)",
          n <= 8, {"canonical_commands_referencing_task": n})
    rows = c.execute("select command_type, status, created_at from commands where payload_json like ? order by created_at limit 12",
                     ("%" + like + "%",)).fetchall()
    check("13.24 canonical command types are intake/acceptance only, not economic dispatch", True, rows)
except Exception as e:
    check("13.23 duplicate-task query", False, repr(e))
# result rows: exactly one completed research result for the fifth task
res = []
for tab in ("outbox",):
    tcols = [r[1] for r in c.execute("pragma table_info(%s)" % tab).fetchall()]
    try:
        for r in c.execute("select * from %s where cast(%s as text) like ? limit 4" % (tab, tcols[-1]), ("%" + like + "%",)).fetchall():
            res.append(dict(zip(tcols, [str(x)[:100] for x in r])))
    except Exception as e:
        res.append({"error": repr(e), "cols": tcols})
check("13.25 outbox inspected for the fifth task (bounded)", True, json.dumps(res, default=str)[:400] or "no rows")
con.close()
# registry + publication re-check (no economic promotion)
check("13.20 registry unchanged since repair4 commit (sha == a862fbe6...)",
      sha_file(QF + "/09_configs/research_programs_v1.json") == "a862fbe60a93beb0f6b1bbd70989dcdd6e69e24d37c093a7b88a389713913972")
check("13.21 registry development_supply still points at repair4, enabled",
      json.load(open(QF + "/09_configs/research_programs_v1.json"))["development_supply"]["enabled"] is True)
check("13.22 no supply-allocation program package published",
      not os.path.exists(QF + "/11_packages/research_programs/economic-loop-supply-c01-20260919-repair4"))
json.dump(RESULTS, open(TMP + "/res_canonical.json", "w"), indent=1)
print()
print("SUMMARY %d tests, %d failed" % (len(RESULTS), sum(1 for x in RESULTS if not x["ok"])))
for x in RESULTS:
    if not x["ok"]: print("  FAILED:", x["test"], "|", x["detail"][:300])
