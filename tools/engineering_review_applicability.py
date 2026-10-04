"""Classify observed legacy review constraints; never grant or start work."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

UPPER_SHA = "a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e"


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def stamp(value):
    if not isinstance(value, str):
        raise ValueError("timestamp_required")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone_required")
    return result


def classify(snapshot):
    if not isinstance(snapshot, dict) or snapshot.get("read_only") is not True:
        raise ValueError("read_only_snapshot_required")
    observed = stamp(snapshot.get("observed_at_utc"))
    upper = snapshot.get("original_upper")
    if not isinstance(upper, dict) or upper.get("exists") is not True:
        raise ValueError("original_upper_missing")
    if upper.get("sha256") != UPPER_SHA:
        raise ValueError("legacy_upper_identity_changed")
    selected = upper.get("selected")
    if not isinstance(selected, dict):
        raise ValueError("selected_upper_fields_missing")
    authorization = selected.get("authorization")
    if not isinstance(authorization, dict):
        raise ValueError("authorization_object_required")
    reasons = []
    if "native_review_cost_bound" not in authorization:
        reasons.append("ORIGINAL_UPPER_HAS_NO_CANDIDATE_REQUIRED_COST_PERMISSION")
    elif not isinstance(authorization["native_review_cost_bound"], dict):
        reasons.append("ORIGINAL_UPPER_COST_PERMISSION_NOT_OBJECT")
    if stamp(selected.get("expires_at")) <= observed:
        reasons.append("ORIGINAL_UPPER_ABSOLUTE_WINDOW_EXPIRED")
    receiver = snapshot.get("receiver", {}).get("selected", {})
    if isinstance(receiver, dict) and receiver.get("enabled") is False:
        reasons.append("LEGACY_RECEIVER_DISABLED")
    policy = snapshot.get("successor12", {}).get("selected", {})
    child_in_date = None
    if isinstance(policy, dict) and policy.get("expires_at"):
        child_in_date = stamp(policy["expires_at"]) > observed
    return {
        "schema": "quant-fabric/engineering-review-applicability/1",
        "observed_at_utc": observed.astimezone(timezone.utc).isoformat(),
        "status": "INCOMPATIBLE_FROZEN_RESOURCE_CONTRACT" if reasons else
                  "OBSERVED_FIELDS_PRESENT_QUALIFICATION_STILL_UNPROVEN",
        "reasons": reasons,
        "current_candidate_can_use_this_legacy_upper": False,
        "research_child_in_date": child_in_date,
        "research_child_budget_is_engineering_review_budget": False,
        "resource_inventory_and_cost_quote": "NOT_CHECKED_BY_THIS_CLASSIFIER",
        "ordinary_owner_delegation_missing": "NOT_INFERRED",
        "next_receiver": "original Dot / Cloud / Hermes governance chain",
        "next_action": "versioned original-governance compatibility decision; preserve old upper and debits",
        "effects": {"grant": False, "claim": False, "native_call": False,
                    "signature": False, "deployment": False, "economic_execution": False},
        "scope": "SSH-observed selected fields, not full source authentication or full guard qualification",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    try:
        if args.snapshot.stat().st_size > 262144:
            raise ValueError("snapshot_size_bound")
        snapshot = json.loads(args.snapshot.read_bytes(), object_pairs_hook=object_pairs)
        result = classify(snapshot)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(json.dumps({"status": "UNKNOWN_FAIL_CLOSED", "reason": str(error),
                          "grant": False, "native_call": False}))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
