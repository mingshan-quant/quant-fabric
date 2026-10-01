"""Bind one observed revision across destinations; no publishing or acceptance."""
import argparse
import datetime
import hashlib
import json

from context import B, REMOTE, save, stage_files


def ref(name):
    raw = (B / name).read_bytes()
    return {"path": REMOTE + "/" + name,
            "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("destination_receipt")
    args = parser.parse_args()
    p = (B / args.destination_receipt).resolve()
    assert p.is_relative_to(B)
    observation = json.loads(p.read_bytes())
    connector_name = "knowledge-closeout/connector-readback-revision606.json"
    connector = json.loads((B / connector_name).read_bytes())
    body = connector["content"].encode()
    bound = observation["hub"]["bound"]
    assert bound["revision"] == 606
    assert bound["sha256"] == hashlib.sha256(body).hexdigest()
    assert bound["bytes"] == len(body)
    assert observation["source_scope"] == "STABLE_BOUND_OBSERVATION"
    assert observation["hub"]["cloud_native_readback"]["status"] == "RECORDED_NATIVE_READBACK_MATCHES_BOUND_REVISION"
    assert observation["mac"]["payload_parity"] == "BOUND_PAYLOAD_MATCHES_ONCE"
    assert observation["recorded_cloud_and_current_mirror_match_bound_revision"] is True
    assert "knowledge-closure-20260919-continuation01/source-reference.json" in connector["content"]
    assert "8064ff9f9193261e735c766feca2af7573527539d7be7b4102687c975ddbbb16" in connector["content"]
    assert "C01 economic delta=0" in connector["content"]
    assert "whole-Mission success" in connector["content"]
    receipt = {
        "schema": "qf_destination_receipt_v1",
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "continuation": "CONTINUATION-01",
        "binding_scope": "One revision606; later revisions require their own receipts, no perpetual freshness claim.",
        "source_saved": ref("operational-closeout.json"),
        "source_index_receipt": ref("knowledge-closeout-index-receipt.json"),
        "bound_payload": bound,
        "connector": {"file_id": connector["file_id"], "url": connector["source_url"],
                      "modified_time": connector["modified_time"], "readback": ref(connector_name),
                      "payload_bytes_equal_hub": True, "connector_upload": False},
        "native_unattended_publication": observation["hub"]["cloud_native_readback"],
        "native_trigger": "Existing observer natural 03:45 cycle; Builder did not invoke the Hub publisher or create a scheduler.",
        "mac": observation["mac"],
        "mac_trigger": {"kind": "BUILDER_ONCE_KICK_EXISTING_LAUNCHAGENT", "recorded_at": "2026-09-20T03:46:31Z",
                        "label": "com.dengmingshan.quant-root-ascent-20260909.knowledge-pull",
                        "exit_code": 0, "new_agent": False, "native_period_seconds": 900,
                        "does_not_prove_this_revision_was_pulled_by_natural_timer": True},
        "raw_destination_observation": ref(args.destination_receipt),
        "no_secret_or_credentials_copied": True,
        "canonical_or_economic_acceptance": False,
        "owner_manual_relay_needed_for_this_publication": False,
        "does_not_prove_future_auth_or_mac_offline_mirror": True,
    }
    save("publication-closeout-receipt.json", receipt)
    names = ["operational-closeout.json", "STAGE_RETURN.md", "publication-closeout-receipt.json",
             "knowledge-closeout-index-receipt.json", connector_name, args.destination_receipt,
             "stage-closeout-upload-receipt.json", "assemble_operational_closeout.py",
             "finalize_publication_receipt.py", "intake-receipt.json"]
    manifest = {"schema": "qf_operational_stage_index_v1", "at": receipt["at"],
                "classification": "POST_ACCEPTANCE_CUSTODY_AND_OPERATIONAL_READBACK_NOT_NEW_ACCEPTANCE",
                "mission": receipt["mission"], "continuation": "CONTINUATION-01",
                "whole_mission_complete": False,
                "frozen_accepted_manifest_sha256": "aaec1d0766327f4bf969deebe9290743dfae8a031a4c32526ada88b4e3f210cf",
                "files": [ref(name) for name in names]}
    save("stage-delivery-index.json", manifest)
    save("final-stage-custody-receipt.json", stage_files([B / name for name in names] + [B / "stage-delivery-index.json"]))
    print(json.dumps({"index": ref("stage-delivery-index.json"),
                      "publication": ref("publication-closeout-receipt.json"),
                      "bound_revision": bound, "whole_mission_complete": False}))


if __name__ == "__main__":
    main()
