#!/usr/bin/env python3
"""Independent (Hermes acceptor) verification of the frozen R9 material/finite
manifest bindings. Read-only. Recomputes every pinned digest from bytes."""
import hashlib, json, os, sys

M = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01/manifest.json"
ROOT = "/opt/quant-fabric"
EXPECT = "a8b68443c117d7156176ab04125b38e4475b767b62a637bc0777e9f6c73c85b2"


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


man = load(M)
out = {"manifest_sha256": sha(M), "manifest_sha_expected": EXPECT,
       "manifest_identity_ok": sha(M) == EXPECT, "bindings": {}, "packed_vs_choices": {},
       "problems": [], "caps_hits": []}

# ---- 1. seven qualification_bindings -------------------------------------
bind = man["qualification_bindings"]
files_index = {f["path"]: f for f in man["files"]}


def walk_refs(node, acc):
    if isinstance(node, dict):
        if "path" in node and "sha256" in node:
            acc.append((node["path"], node["sha256"]))
        for v in node.values():
            walk_refs(v, acc)
    elif isinstance(node, list):
        for v in node:
            walk_refs(v, acc)


for name in sorted(bind):
    entry = bind[name]
    if name == "source_pins":
        for fname, want in sorted(entry.items()):
            cand = os.path.join(ROOT, "10_scripts", fname)
            got = sha(cand) if os.path.isfile(cand) else None
            ok = got == want
            out["bindings"][f"source_pins::{fname}"] = {"path": cand, "pinned": want,
                                                        "recomputed": got, "ok": ok,
                                                        "in_files_index": cand in files_index}
            if not ok:
                out["problems"].append(f"source_pin_mismatch::{fname}")
        continue
    refs = []
    walk_refs(entry, refs)
    for path, want in refs:
        abs_path = path if path.startswith("/") else os.path.join(ROOT, path)
        got = sha(abs_path) if os.path.isfile(abs_path) else None
        ok = got == want
        out["bindings"][f"{name}::{path}"] = {"path": abs_path, "pinned": want,
                                              "recomputed": got, "ok": ok,
                                              "in_files_index": abs_path in files_index}
        if not ok:
            out["problems"].append(f"binding_mismatch::{name}::{path}")

# ---- 2. corrected native choice vs its raw capture ------------------------
INT = os.path.join(ROOT, "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/installed-finite-intake-r1")
CORR = os.path.join(ROOT, "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/installed-finite-correction-r1/capture/"
                    "b653a13d67e687b87ad939970411d24963c814a3401b8c91692eb41eb882a233/"
                    "95c305be06278e23305a173518104eb6bcbf278dcdd9bf392ebb000d2b436b4e")
corr_choices_path = os.path.join(INT, "choices.contract-correction-r1.native.json")
orig_choices_path = os.path.join(INT, "choices.native.json")
corr_choices = load(corr_choices_path)
orig_choices = load(orig_choices_path)
res_txt = load(os.path.join(CORR, "result.jsonl"))["text"]
raw = open(os.path.join(CORR, "stdout.raw"), "rb").read()
res_bytes = load(os.path.join(CORR, "receipt.json"))["result_slice"]["stdout_byte_range"]
packed_c = json.dumps(corr_choices, ensure_ascii=False, sort_keys=True)
result_c = json.dumps(json.loads(res_txt), ensure_ascii=False, sort_keys=True)
out["packed_vs_choices"]["corrected_choice_equals_result_text_semantics"] = packed_c == result_c
out["packed_vs_choices"]["result_is_exact_stdout_slice"] = raw[res_bytes[0]:res_bytes[1]].decode() == res_txt
out["packed_vs_choices"]["raw_capture_complete_flag"] = load(os.path.join(CORR, "execution.json"))["raw_complete"]
out["packed_vs_choices"]["corrected_caps"] = corr_choices["caps"]
out["packed_vs_choices"]["original_caps"] = orig_choices["caps"]
out["packed_vs_choices"]["model_seconds_delta"] = [orig_choices["caps"]["max_model_seconds"],
                                                   corr_choices["caps"]["max_model_seconds"]]

# ---- 3. packed native set vs corrected choice -----------------------------
nd = os.path.join(INT, "native")
packed_dec, packed_pol = load(os.path.join(nd, "decision.json")), load(os.path.join(nd, "policy.json"))
packed_res, packed_rcv = load(os.path.join(nd, "resource.json")), load(os.path.join(nd, "receiving.json"))
packed_pr = load(os.path.join(nd, "packing-receipt.json"))
caps = corr_choices["caps"]
checks = {
    "ids_match_across_choice_decision_resource_policy": (
        corr_choices["policy_id"] == packed_dec["policy"]["policy_id"] == packed_res["policy_id"] == packed_pol["policy_id"],
        corr_choices["decision_id"] == packed_dec["decision_id"] == packed_res["decision_id"]
        == packed_pol["finite_allocation"]["decision_id"],
        corr_choices["resource_id"] == packed_res["resource_id"] == packed_pol["finite_allocation"]["resource_id"]),
    "windows_match": (corr_choices["at_utc"], corr_choices["not_before"], corr_choices["expires_at"])
    == (packed_dec["at_utc"], packed_res["not_before"], packed_res["expires_at"])
    == (packed_pol["not_before"], packed_pol["expires_at"], packed_dec["policy"]["expires_at"]),
    "budget_model_seconds_300_everywhere": {packed_dec["policy"]["budget"]["max_model_seconds"],
                                            packed_pol["budget"]["max_model_seconds"],
                                            packed_res["limits"]["max_model_seconds"]} == {caps["max_model_seconds"]},
    "budget_tokens/proposals/tasks/concurrency_match": all([
        packed_dec["policy"]["budget"]["max_proposals"] == caps["max_proposals"] == packed_pol["budget"]["max_proposals"] == packed_res["limits"]["max_proposals"],
        packed_dec["policy"]["budget"]["max_task_seconds"] == caps["max_task_seconds"] == packed_pol["budget"]["max_task_seconds"] == packed_res["limits"]["max_task_seconds"],
        packed_dec["policy"]["budget"]["max_concurrent_executions"] == caps["max_concurrent_executions"] == packed_pol["budget"]["max_concurrent_executions"] == packed_res["limits"]["max_concurrent_executions"],
        packed_dec["policy"]["budget"]["max_economic_executions"] == caps["max_economic_executions"] == packed_pol["budget"]["max_economic_executions"] == packed_res["limits"]["max_economic_executions"],
        packed_res["limits"]["max_output_tokens_per_call"] == caps["max_output_tokens_per_call"],
        packed_dec["policy"]["resource_bound"] == packed_pol["resource_bound"],
    ]),
    "extra_resource_limits": {"max_model_calls": packed_res["limits"]["max_model_calls"],
                              "maximum_reserved_worker_seconds": packed_res["limits"]["maximum_reserved_worker_seconds"]},
    "resource_new_reservation_not_predecessor_balance": packed_res["basis"] == "NEW_EXCLUSIVE_RESERVATION_NOT_PREDECESSOR_BALANCE",
    "no_refill_refund_carryover": (packed_res["no_refill"], packed_res["no_refund"], packed_res["no_carryover"]) == (True, True, True),
    "resource_source_ids_map_to_source_references": corr_choices["resource_source_ids"]
    == [f"governance_candidates:{i}" for i in range(1, len(packed_res["source_references"]) + 1)],
    "receiving_binds_packed_decision_digest": packed_rcv["decision"]["sha256"] == sha(os.path.join(nd, "decision.json")),
    "receiving_status_not_acceptance": packed_rcv["status"] == "RECEIVED_NOT_ACCEPTANCE",
    "packing_receipt_binds_corrected_choice": packed_pr["native_choices"]["sha256"] == sha(corr_choices_path),
    "packing_receipt_capture_is_correction_run": packed_pr["native_capture"]["binding"]["run_key"]
    == "b653a13d67e687b87ad939970411d24963c814a3401b8c91692eb41eb882a233",
    "packing_receipt_not_signed_not_registered": (packed_pr["signed"], packed_pr["registered"], packed_pr["acceptance"]) == (False, False, False),
    "packing_receipt_pins_match_manifest_source_pins": packed_pr["source_pins"] == bind["source_pins"],
    "role_is_not_acceptor": packed_dec["role"] == packed_res["role"] == "OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR",
    "predecessor_policy_bound_in_decision": packed_dec["predecessor_policy"]["sha256"] == bind["predecessor_policy"]["sha256"],
}
for k, v in checks.items():
    ok = all(v) if isinstance(v, tuple) else (v if isinstance(v, bool) else None)
    out["packed_vs_choices"][k] = {"ok": ok, "detail": v}
    if ok is False:
        out["problems"].append(f"packed_check_failed::{k}")

# ---- 4. any binding artifact still carrying the superseded 600 ------------
scan = [corr_choices_path, os.path.join(nd, "decision.json"), os.path.join(nd, "policy.json"),
        os.path.join(nd, "resource.json"), os.path.join(nd, "receiving.json"),
        os.path.join(nd, "packing-receipt.json"), os.path.join(INT, "proposal_interface.json"),
        os.path.join(INT, "material_contract.json"), os.path.join(INT, "consumer_version.json"),
        bind["predecessor_policy"]["path"] if bind["predecessor_policy"]["path"].startswith("/")
        else os.path.join(ROOT, bind["predecessor_policy"]["path"])]
for p in scan:
    try:
        txt = open(p, encoding="utf-8").read()
    except OSError:
        continue
    if "600" in txt:
        out["caps_hits"].append({"path": p, "hits": txt.count("600")})
if out["caps_hits"]:
    out["problems"].append("superseded_value_present_in_binding_artifact")

# intakes / custody for cross-check (recorded, not bindings)
for p in [os.path.join(INT, "intake.json"), orig_choices_path,
          os.path.join(INT, "main-packing-receipt.json"),
          os.path.join(INT, "capture/a849bc038bc8f738644c5396a2c987c538a1f3df923ddd67d3ce8f395a7b1564/fbfd19a6437536dea6f10c0c8d606ca02ba6c258ccab707029e6a8cf62cbddf9/result.jsonl")]:
    txt = open(p, encoding="utf-8").read()
    out.setdefault("non_binding_600_locations", []).append({"path": p, "count_600": txt.count("600")})

print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
print("PROBLEMS:", len(out["problems"]))
