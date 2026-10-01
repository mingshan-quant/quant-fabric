"""Append a scoped operational receipt; never mutate a frozen delivery or acceptance."""
import datetime
import hashlib
import json

from context import B, REMOTE, save, stage_files


def read(name):
    return json.loads((B / name).read_bytes())


def ref(name):
    raw = (B / name).read_bytes()
    return {"path": REMOTE + "/" + name,
            "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def main():
    acceptance = read("r8-acceptance-consumed-readback.json")
    observation_name = "closeout-observations/20260920T034138834202Z.json"
    observation = read(observation_name)
    identity = read("feasibility-frozen/identity.json")
    assert identity == acceptance["identity"]
    assert acceptance["signed_record"]["decision"] == "ACCEPTED_WITH_NOTES"
    assert acceptance["registry_event"]["canonical_accepted"] is True
    assert observation["supply_state"]["status"] == "WAIT_BOUNDED_ALLOCATION_REVIEW"
    assert [r["sequence"] for r in observation["requests"]] == [1, 2]
    assert not any(r["publication_exists"] for r in observation["requests"])
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    records = [
        "MISSION.received.md", "DELIVERY.r5.md",
        "feasibility-frozen/delivery-manifest.json", "feasibility-frozen/identity.json",
        "material-frozen/delivery-manifest.json", "material-frozen/identity.json",
        "r7-acceptance-consumed-readback.json", "r8-acceptance-consumed-readback.json",
        "independent-review-08/scope-decision.md", "independent-review-08/receipt.json",
        "r8-native-qualification-final.json", "r8-native-recovery-qualification.json",
        "proposal-feasibility-r8-install.json", "proposal-feasibility-r8-pins.json",
        observation_name,
    ]
    receipt = {
        "schema": "qf_continuation_operational_closeout_v1", "generated_at": now,
        "fact_cutoff": observation["at"],
        "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
        "batch": "QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1",
        "continuation": "CONTINUATION-01",
        "state": "PARTIAL: R7/R8 engineering independently accepted and consumed; new economic results 0; bounded proposal allocation exhausted, allocation authority not established.",
        "whole_mission_complete": False,
        "frozen_target": "feasibility-frozen",
        "delivery_identity": identity["delivery_identity"],
        "actual_changes": "Worker130 completed the real source-backed research chain. New data-free entry-feasibility and recovery checks rejected rolling_std<0 with raw-bound proof at 03:25Z; the natural 03:35Z replay entered bounded WAIT without a new task. Hermes R8 ACCEPTED_WITH_NOTES is signed and Registry-consumed (8064ff9f9193261e735c766feca2af7573527539d7be7b4102687c975ddbbb16; r8-acceptance-consumed-readback.json). C01 economic delta=0; prior two losses are not new. Full operational-closeout.json and STAGE_RETURN.md are in economic-loop-ascent-20260919/continuation-01. This is not whole-Mission success or global research exhaustion.",
        "next_receiver_and_action": "Existing observer_candidate_bridge consumes the bounded supply state; existing report/knowledge consumers publish it. No request003 or automatic budget refill. Existing Hermes governance must resolve the proposal-quality and next-allocation condition within proven authority before more research; automatic allocation authority is not established by this receipt. The next natural daily cycle remains 2026-09-21 06:00/06:05 BJT.",
        "economic_result": {
            "new_economic_results": 0, "new_independent_positive": 0,
            "new_negative_economic_results": 0, "new_zero_trade_economic_results": 0,
            "proposal_reservations_consumed": 6, "actual_research_model_calls": 5,
            "first_reservation_failed_before_model": True, "economic_slots_unused": 4,
            "proposal_defect_is_not_economic_falsification": True,
            "prior_batch_development_losses_not_recounted": [-55.38112419, -50.98814109],
            "codex_real_orders": 0, "real_account_profit": "UNKNOWN_NOT_QUERIED",
        },
        "acceptance_reference": {
            "signed_record": acceptance["signed_record"],
            "registry_event": acceptance["registry_event"],
            "native_exit": acceptance["native_exit"],
            "scope": "R8 impossible-entry proof, authenticated raw binding, pre/post-CAS recovery, bounded natural consumer and isolated functional restore; R7 accepted scope retained.",
            "excluded": ["economic acceptance", "whole Mission", "live trading", "new budget", "provider-served identity"],
            "builder_did_not_sign": True,
            "native_final_text_exit_pending_superseded_by": "Actual exit.json and native-output hash read back after termination; no independent checks rerun.",
        },
        "necessary_owner_decision": {
            "engineering_relay": "NONE: native scoped review signed and consumed; no duplicate launcher or approval needed.",
            "research": "No new allocation made. Current bounded reservations exhausted; lawful next-allocation authority is unresolved. This does not assert that every ordinary engineering decision requires Owner approval.",
            "real_money": "Before activation, Owner-controlled system needs explicit account/config alignment and capital/risk/loss limits. No real account change or order is performed in this batch.",
        },
        "runtime": {
            "source": ref(observation_name), "worker": observation["worker"],
            "hermes": observation["hermes"], "hermes_action": "KEEP_CURRENT_ACCEPTED_0.21.3",
            "root_pointer": observation["root_pointer"],
            "active_root_sha256": identity["active_root_sha256"],
            "supply_state": observation["supply_state"],
            "task": "economic-loop-supply-c01-20260919-repair4-idea-02",
            "claim_id": "2525cc2147b548b5ab2354a46f5a812d",
            "claim_at": "2026-09-20T02:45:59.050389+00:00",
            "raw_at": "2026-09-20T02:46:15.861393+00:00",
            "result_at": "2026-09-20T02:46:25.429609+00:00",
            "raw_sha256": "b2f0d38477af5a73579b10aeeb8b1ecc572ace5d99a8ac2005f2d8c40d2ec7bc",
            "worker_idle_reason": "No admissible published program; bounded proposal allocation consumed, not network outage.",
            "actual_automatic_replay": "03:35:18Z WAIT, exactly two retained requests, no publication or duplicate dispatch.",
        },
        "root_cause": {
            "kept": "Fixed catalog and summary-only material limited lawful proposal development; source-backed material transition now reached the real Worker.",
            "new_actual_finding": "Actual structured proposal had an impossible rolling_std<0 entry; prose and execution AST disagreed. Existing composed-lookback also rejects 362>240, so the new guard is not claimed as the sole safety barrier.",
            "remaining": "Proposal quality has not produced an admissible economic program; persistent automatic next-allocation authority is not established.",
            "not_supported": ["all market opportunities exhausted", "Worker transport is still the primary blocker", "more tasks equals more independent evidence"],
        },
        "tests_and_restore": {
            "builder": "Hub native primary34/predicate32/receiver3 plus recovery16; normal and optimized runs; 300 seeded primary renderer cases.",
            "independent": "review07 220 rendered cases with zero false rejects, 30 boundaries and preimage restore reused; review08 own23 checks including valid post-CAS recovery and actual natural decision.",
            "restore": "Original normalization executed in isolation; execution_key 9ef0d8a12c3e0e48765a75962ecc21375f5e6ed3fccb2b823fea5ea997372d58. Production rollback not exercised.",
            "procedure": "Existing observer/admission/supply locks; quiesce new normalization; CAS exact three hashes; restore preimages/new-helper absence; preserve requests, decisions, historical evidence and charges. Never restore whole old registry or refund.",
            "r8_service_or_worker_restart": False,
        },
        "execution_readiness": {
            "read_only_api": "Server/accountConfig succeeded; clock checked. No order sent.",
            "simulation": "19 AST and three SQLite fixtures; not actual exchange order coverage.",
            "blocking_alignment": "multiAssetsMargin=true, while three candidate configs are isolated; current adapter requires CROSS. No account mode changed.",
            "remaining": ["Owner-selected account/config binding", "capital and risk limits", "daily-loss limits", "real execution proof outside this no-orders scope"],
            "live_ready": False,
        },
        "daily": {
            "seal_sha256": "d04fa71cebb889289e016a4a0908b6af6da07289d8309e0857b07e221793d8f6",
            "failure": "06:05 returned4 before send intent; 4338>4000 guard reproduced; exact historical exception remains UNKNOWN.",
            "repair": "Existing renderer bounded to1874 chars for same report; late send occurred once, replay sent zero times; timing unchanged.",
            "delivery_receipt_sha256": "adabaab21e8e4327599bf05f5def8073e66de26ca8336504fee5f0376e213077",
            "next_natural_cycle": observation["next_daily_natural_cycle"],
            "recipient_read": "UNKNOWN",
        },
        "capacity": {
            **observation["capacity"], "physical_used_percent_basis": "f_blocks minus f_bfree; available uses f_bavail, so these are different scopes",
            "c01_deleted_bytes": 0, "prior_batch_deleted_bytes_not_recounted": 143908864,
            "recovery_reserve_bytes": 4294967296, "memory": observation["memory"],
            "no_unsupported_purge": True,
        },
        "remaining_gaps": [
            "Sustained independent economic production not demonstrated; C01 produced no economic result.",
            "Further allocation authority unresolved; no budget reset or new model request.",
            "Provider-served model identity unverified; client route/request and Worker identity verified separately.",
            "Windows raw session JSONL only has returned metadata, not independent full-file retrieval.",
            "Historic raw4061 custody cannot be reconstructed;4062 is not a replacement.",
            "Next natural daily send and live activation not demonstrated.",
        ],
        "knowledge": {"source_saved": True, "index_publication": "NEXT_EXISTING_CONSUMER", "cloud_and_mac_readback": "SEPARATE_RECEIPTS_REQUIRED"},
        "references": [ref(name) for name in records],
    }
    for name in ("state", "actual_changes", "next_receiver_and_action"):
        assert isinstance(receipt[name], str) and len(receipt[name]) <= 1000
    save("operational-closeout.json", receipt)
    save("stage-closeout-upload-receipt.json", stage_files(
        [B / name for name in records] + [B / "operational-closeout.json", B / "STAGE_RETURN.md"]))
    print(json.dumps({"receipt": ref("operational-closeout.json"), "cutoff": observation["at"], "whole_mission_complete": False}))


if __name__ == "__main__":
    main()
