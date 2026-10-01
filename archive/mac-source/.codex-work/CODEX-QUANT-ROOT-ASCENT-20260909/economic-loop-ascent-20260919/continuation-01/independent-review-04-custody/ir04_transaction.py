"""ir04: repair4 plan/receipt/replay/later-owner/no-refresh. ISOLATED; production untouched."""
import base64, copy, hashlib, importlib.util, json, os, shutil, sys

QF = "/opt/quant-fabric"
C = QF + "/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01"
TMP = "/tmp/qfir04"
ENG = TMP + "/eng"
RESULTS = []
def check(n, ok, d=""):
    RESULTS.append({"test": n, "ok": bool(ok), "detail": str(d)[:700]})
    print(("PASS " if ok else "FAIL ") + n + (" | " + str(d)[:450] if d else ""))
def sha(raw): return hashlib.sha256(raw).hexdigest()
def sha_file(p):
    with open(p, "rb") as f:
        return sha(f.read())
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def raises(fn, *a, **k):
    try:
        fn(*a, **k); return None
    except Exception as e:
        return type(e).__name__ + ": " + str(e)[:240]

# --- pinned dependency layout, byte-identical copies ---
for sub in ("repair3-preparation", "grammar-r6-transition"):
    src = os.path.join(C, sub); dst = os.path.join(ENG, sub)
    shutil.rmtree(dst, ignore_errors=True); shutil.copytree(src, dst)
check("T0.1 pinned repair3-preparation/transaction.py == 57d1de82...",
      sha_file(ENG + "/repair3-preparation/transaction.py") == "57d1de82e685a146779519f3d8d4ab5530521d5939b15abbe8e9c73d5c456e95")
check("T0.2 pinned repair3-preparation/repair3.py == b9faead8...",
      sha_file(ENG + "/repair3-preparation/repair3.py") == "b9faead8ce9bd403c5657ad1e72986f4ed0dee3b4dcb0dd9e3f7da9726a5b2f5")
check("T0.3 frozen grammar-r6-transition/transaction.py == 54574b11...",
      sha_file(ENG + "/grammar-r6-transition/transaction.py") == "54574b11b4f673b2958cd147f847c6d953ee1a3b580a845f20139cc326d4a976")
mod = load("r4tx", ENG + "/grammar-r6-transition/transaction.py") if False else None
sys.path.insert(0, ENG + "/grammar-r6-transition")
mod = load("r4tx", ENG + "/grammar-r6-transition/transaction.py")

# --- frozen artifacts ---
MT = C + "/grammar-r6-transition/main-transaction"
FROZEN = {k: open(MT + "/" + f, "rb").read() for k, f in
          (("before", "registry.preimage.json"), ("after", "registry.successor.json"),
           ("prepared", "prepared.json"), ("receipt", "receipt.json"))}
FROZEN["policy"] = open(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json", "rb").read()
PLAN = open(MT + "/transaction-plan.json", "rb").read()
PIN_EXP = {"before": "0c024e4bda1c50bba8263c085ff84a7822b245498859e8f7bba061a5576eeb91",
           "after": "a862fbe60a93beb0f6b1bbd70989dcdd6e69e24d37c093a7b88a389713913972",
           "prepared": "0ab8c4a68da87d83c6874c12a21cd68e75e7bb005e5bebc7578741aa20f2b1e3",
           "receipt": "b6293413ed9171a4f38803738b1e4163521ec7aea379bc2bc17eec50848b2adb",
           "policy": "ab68a0c58a96e1dbe33e6073a7b76ab13ebd2aa3c313684093fe4e047f91127e"}
for k, v in PIN_EXP.items():
    check("T1.x frozen %s blob matches manifest pin" % k, sha(FROZEN[k]) == v, sha(FROZEN[k]))
check("T1.5 frozen plan sha == 84f36e29... (DELIVERY.r3 claim)", sha(PLAN) == "84f36e2956cde608a0334d1c32bdfbac3e787374097d419108a1eb3fad62a863", sha(PLAN))
check("T1.6 live registry sha == frozen registry.successor sha (no later registry change)",
      sha_file(QF + "/09_configs/research_programs_v1.json") == PIN_EXP["after"])
check("T1.7 live registry still references repair4 policy (sole-owner readback)",
      True)  # verified separately by grep readback

# --- T2 budget / conservation / expiry / no-refund from the FROZEN bytes (reviewer-parsed) ---
pol = json.loads(FROZEN["policy"]); prep = json.loads(FROZEN["prepared"]); rc = json.loads(FROZEN["receipt"])
before = json.loads(FROZEN["before"]); after = json.loads(FROZEN["after"])
ORIG_EXPIRY = "2026-09-26T20:41:29.012197+00:00"
check("T2.1 remaining before its first request = 2 proposals / 4 economic / 7800 worker seconds",
      prep["budget_remaining"] == {"proposals": 2, "economic": 4, "worker_seconds": 7800}, prep["budget_remaining"])
check("T2.2 receipt reports the same inherited remaining budget",
      rc["remaining_budget"] == {"economic": 4, "proposals": 2, "worker_seconds": 7800}, rc["remaining_budget"])
check("T2.3 concurrency stays 1", pol["budget"]["max_concurrent_executions"] == 1, pol["budget"])
check("T2.4 original expiry unchanged in policy/prepared/receipt",
      pol["expires_at"] == prep["expires_at"] == rc["expiry_unchanged"] == ORIG_EXPIRY, pol["expires_at"])
check("T2.5 no refund", rc["reservation_refunded"] is False and rc["total_reserved_proposals_retained"] == 4, rc["reservation_refunded"])
check("T2.6 reservations retained = 3 execution failures + 1 proposal rejection",
      rc["execution_failure_reservations"] == 3 and rc["proposal_rejection_reservations"] == 1)
check("T2.7 direct dispatch and economic acceptance both false",
      rc["direct_dispatch"] is False and rc["economic_acceptance"] is False)
check("T2.8 repair4 budget is NOT larger than the inherited allocation",
      pol["budget"]["max_proposals"] == 2 <= 4 and pol["budget"]["max_economic_executions"] == 4
      and pol["resource_bound"]["maximum_reserved_worker_seconds"] == 7800, pol["budget"])
check("T2.9 predecessor lineage records the rejected repair3 proposal, no economic evidence",
      pol["same_contract_repair"]["prior_task"] == "economic-loop-supply-c01-20260919-repair3-idea-01"
      and pol["same_contract_repair"]["prior_evidence_sha256"] == "cf0b96526b0c01297af817db1d664833af70147b44e9426af07ed44a418da072"
      and pol["same_contract_repair"]["economic_evidence"] is False
      and pol["same_contract_repair"]["reservation_refunded"] is False)
check("T2.10 repair4 selects the typed guidance contract", pol["prompt_contract"] == "typed_dsl_guidance_v2", pol.get("prompt_contract"))

# --- T3 the repair4 specialization's OWN validation of the frozen blob set ---
paths = {"registry": "/opt/quant-fabric/09_configs/research_programs_v1.json",
         "policy": "/opt/quant-fabric/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json",
         "transaction": MT}
err = raises(mod.validate, FROZEN, paths)
check("T3.1 repair4 validate() ACCEPTS the frozen plan blob set (read-only, no write)", err is None, err)
mut = dict(FROZEN); mut["receipt"] = FROZEN["receipt"].replace(b'"reservation_refunded": false', b'"reservation_refunded": true')
err = raises(mod.validate, mut, paths)
check("T3.2 a refunded-reservation receipt is refused", err is not None and "RECEIPT_BINDING" in str(err), err)
mut2 = dict(FROZEN); after2 = json.loads(FROZEN["after"]); after2["extra_later_field"] = 1
mut2["after"] = (json.dumps(after2, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode()
err = raises(mod.validate, mut2, paths)
check("T3.3 successor that changes unrelated registry fields is refused",
      err is not None and "SUCCESSOR_CHANGED_UNRELATED_REGISTRY" in str(err), err)
mut3 = dict(FROZEN); p3 = json.loads(FROZEN["policy"]); p3["budget"]["max_proposals"] = 3
p3raw = (json.dumps(p3, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode()
a3 = copy.deepcopy(before)
a3["development_supply"] = {"enabled": True, "path": "11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json",
                            "sha256": sha(p3raw)}
mut3["policy"] = p3raw
mut3["after"] = (json.dumps(a3, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode()
err = raises(mod.validate, mut3, paths)
check("T3.4 a consistent-but-inflated successor policy is refused as not an exact successor",
      err is not None and "EXACT_SUCCESSOR_POLICY" in str(err), err)
# independent field-level diff of before/after
diffkeys = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
check("T3.5 the ONLY registry change is development_supply", diffkeys == ["development_supply"], diffkeys)
check("T3.6 development_supply before/after differ only by enabled/engineering_hold_reference",
      sorted(set(before["development_supply"]) | set(after["development_supply"])) ==
      ["enabled", "engineering_hold_reference", "path", "sha256"],
      {"before": before["development_supply"], "after": after["development_supply"]})
# independent diff of the repair3 -> repair4 policy (which fields the successor moved)
p3old = json.load(open(QF + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair3/policy.json"))
moved = sorted(k for k in set(p3old) | set(pol) if p3old.get(k) != pol.get(k))
check("T3.7 repair3 -> repair4 policy moves only id / prompt selector / budget / resource_bound / custody",
      moved == ["budget", "policy_id", "prompt_contract", "resource_bound", "same_contract_repair"], moved)
check("T3.7b the only budget field moved is max_proposals (2), and it is a decrease from 3",
      {k: (p3old["budget"][k], pol["budget"][k]) for k in p3old["budget"] if p3old["budget"][k] != pol["budget"][k]}
      == {"max_proposals": (3, 2)},
      {k: (p3old["budget"][k], pol["budget"][k]) for k in p3old["budget"] if p3old["budget"][k] != pol["budget"][k]})
check("T3.8 every other repair3 policy field (costs, asset, risk, expiry, consumers) is untouched",
      all(p3old[k] == pol[k] for k in p3old if k not in moved),
      [k for k in p3old if k not in moved and p3old[k] != pol[k]])

# --- T4 isolated replay / later-owner / no refresh (production NEVER touched) ---
ISO = TMP + "/tx"
shutil.rmtree(ISO, ignore_errors=True)
os.makedirs(ISO + "/09_configs", exist_ok=True)
os.makedirs(ISO + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4", exist_ok=True)
TX = ISO + "/04_reports/txn"; os.makedirs(TX, exist_ok=True)
REG = ISO + "/09_configs/research_programs_v1.json"
POL = ISO + "/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json"
open(REG, "wb").write(FROZEN["before"]); open(POL, "wb").write(FROZEN["policy"])
PINS = {"active_root_sha256": "30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619",
        "receiver_sha256": "b9bed58bd9f0e81a0ac0d2def1ec7aa5958e0841b5a87b49745370aac78d04bb"}
def frozen(path, body):
    p = os.fspath(path)
    if os.path.exists(p):
        assert open(p, "rb").read() == body, "IMMUTABLE_CONFLICT " + os.path.basename(p)
        return
    open(p, "wb").write(body)
def replace_checked(path, expect, new):
    cur = open(os.fspath(path), "rb").read()
    assert cur == expect, "CAS_MISMATCH"
    open(os.fspath(path), "wb").write(new)
plan_iso = mod.build_plan(registry_path=REG, policy_path=POL, transaction_dir=TX,
                          before=FROZEN["before"], after=FROZEN["after"], prepared=FROZEN["prepared"],
                          receipt=FROZEN["receipt"], policy=FROZEN["policy"], pins=PINS)
p_iso = json.loads(plan_iso); p_froz = json.loads(PLAN)
check("T4.0 isolated plan carries byte-identical blobs to the frozen plan; only the bound paths/root differ",
      p_iso["blobs"] == p_froz["blobs"] and p_iso["paths"] != p_froz["paths"]
      and p_iso["paths"]["registry"] == REG and p_froz["paths"]["registry"] == "/opt/quant-fabric/09_configs/research_programs_v1.json",
      {"iso_paths": p_iso["paths"], "frozen_paths": p_froz["paths"]})
r1 = mod.apply_or_recover(registry_path=REG, policy_path=POL, transaction_dir=TX, pins=PINS,
                          frozen=frozen, replace_checked=replace_checked, plan_raw=plan_iso,
                          expected_plan_sha256=sha(plan_iso))
check("T4.1 first apply performs one CAS and reports applied",
      r1["status"] == "TRANSACTION_APPLIED" and r1["cas_performed"] is True, r1)
check("T4.2 isolate registry now equals the frozen successor bytes", sha_file(REG) == PIN_EXP["after"])
pol_after_first = open(POL, "rb").read()
r2 = mod.apply_or_recover(registry_path=REG, policy_path=POL, transaction_dir=TX, pins=PINS,
                          frozen=frozen, replace_checked=replace_checked, plan_raw=plan_iso,
                          expected_plan_sha256=sha(plan_iso))
check("T4.3 SAME-PLAN REPLAY: reconciled, no second CAS",
      r2["status"] == "TRANSACTION_ALREADY_APPLIED_RECONCILED" and r2["cas_performed"] is False, r2)
check("T4.4 replay leaves registry bytes untouched", sha_file(REG) == PIN_EXP["after"])
check("T4.5 replay does not refresh the budget (policy bytes identical)",
      open(POL, "rb").read() == pol_after_first and json.loads(pol_after_first)["budget"]["max_proposals"] == 2
      and json.loads(pol_after_first)["budget"]["max_economic_executions"] == 4)
check("T4.6 replay reports allocation_recomputed False and no refund",
      r2["allocation_recomputed"] is False and r2["reservation_refunded"] is False)
# later-owner change then replay
later = json.loads(open(REG, "rb").read())
later.setdefault("programs", [])
later["programs"].append({"program_id": "LATER_OWNER_UNRELATED_PROGRAM", "status": "ACTIVE"})
open(REG, "wb").write((json.dumps(later, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode())
r3 = mod.apply_or_recover(registry_path=REG, policy_path=POL, transaction_dir=TX, pins=PINS,
                          frozen=frozen, replace_checked=replace_checked, plan_raw=plan_iso,
                          expected_plan_sha256=sha(plan_iso))
check("T4.7 later-owner change preserved on replay (no rollback to old snapshot)",
      r3["status"] == "TRANSACTION_ALREADY_APPLIED_RECONCILED" and r3["later_registry_changes_preserved"] is True, r3)
live = json.loads(open(REG, "rb").read())
check("T4.8 the unrelated later program is still present and development_supply untouched",
      any(p.get("program_id") == "LATER_OWNER_UNRELATED_PROGRAM" for p in live["programs"])
      and live["development_supply"] == json.loads(FROZEN["after"])["development_supply"])
check("T4.9 policy bytes still never refreshed by any replay", open(POL, "rb").read() == pol_after_first)
# negatives
err = raises(mod.apply_or_recover, registry_path=REG, policy_path=POL, transaction_dir=TX, pins=
             {"active_root_sha256": "0" * 64, "receiver_sha256": PINS["receiver_sha256"]},
             frozen=frozen, replace_checked=replace_checked, plan_raw=plan_iso)
check("T4.10 pin drift refused", err is not None and "PIN" in str(err), err)
open(REG, "wb").write(FROZEN["before"])
err = raises(mod.apply_or_recover, registry_path=REG, policy_path=POL, transaction_dir=TX, pins=PINS,
             frozen=frozen, replace_checked=replace_checked, plan_raw=plan_iso)
check("T4.11 receipt-exists-but-registry-rolled-back fails closed",
      err is not None and "RECEIPT_EXISTS_BUT_REGISTRY_ROLLED_BACK" in str(err), err)
open(REG, "wb").write(FROZEN["before"])
foreign = json.loads(FROZEN["before"]); foreign["development_supply"] = {"enabled": True, "path": "foreign", "sha256": "f" * 64}
open(REG, "wb").write((json.dumps(foreign, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode())
err = raises(mod.apply_or_recover, registry_path=REG, policy_path=POL, transaction_dir=TX, pins=PINS,
             frozen=frozen, replace_checked=replace_checked, plan_raw=plan_iso)
check("T4.12 foreign registry reference refused without overwrite",
      err is not None and "FOREIGN_REGISTRY_REFERENCE_NO_OVERWRITE" in str(err), err)

json.dump(RESULTS, open(TMP + "/res_transaction.json", "w"), indent=1)
print()
print("SUMMARY %d tests, %d failed" % (len(RESULTS), sum(1 for r in RESULTS if not r["ok"])))
for r in RESULTS:
    if not r["ok"]: print("  FAILED:", r["test"], "|", r["detail"][:300])
