"""Narrow native contract correction. No native call, packing, signature or registration."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import re
import socket
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
HELPER_SHA = "c4bce2b00bb51e1b237882a42987a77b4b08bad4554b55e93081bcba3803d01a"
RELEASE_SHA = "f0fbe70567c8aa2806a577a6d6c0a4cd3e09cd47f9a3a558bbeebd46f8f70dfa"
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
ID_RULES = {
    "policy_id": r"economic-loop-c01-finite-[A-Za-z0-9][A-Za-z0-9_.-]{0,40}",
    "decision_id": r"[A-Za-z0-9][A-Za-z0-9_.-]{1,80}",
    "resource_id": r"[A-Za-z0-9][A-Za-z0-9_.-]{1,80}",
}
# Existing f0fb release limits, not chosen resource amounts.
BOUNDS = {"max_proposals": (1, 12), "max_economic_executions": (0, 8),
          "max_model_seconds": (60, 300), "max_task_seconds": (60, 1800),
          "max_concurrent_executions": (1, 1)}


def helper():
    path = HERE.parent / "prepare_native_intake.py"
    import hashlib
    if path.resolve() != path or hashlib.sha256(path.read_bytes()).hexdigest() != HELPER_SHA:
        raise ValueError("identity_repair:frozen_helper_changed")
    spec = importlib.util.spec_from_file_location("frozen_native_intake", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


N = helper()


def pinned(path, expected):
    data = N.raw(path)
    N.require(N.sha(data) == expected, "repair_input_hash:" + str(path))
    return data


def inspect_choices(F, intake, choices, now=None):
    """Collect all choice-format blockers without changing any native value."""
    errors = []
    def check(ok, field, rule, kind="non_identity"):
        if not ok:
            errors.append(dict(field=field, rule=rule, kind=kind))
    check(isinstance(choices, dict) and set(choices) == set(N.CHOICES) | {"caps"},
          "choices", "exact original choice fields, no additions")
    if not isinstance(choices, dict):
        return errors
    for name, rule in ID_RULES.items():
        check(isinstance(choices.get(name), str) and re.fullmatch(rule, choices[name]),
              name, rule, "identity")
    for name in ("allocate", "exclusive_new_reservation"):
        check(choices.get(name) is True, name, "literal true; WITHHOLD is not packable")
    caps = choices.get("caps")
    check(isinstance(caps, dict) and set(caps) == set(N.CAPS), "caps", "exact six cap fields")
    if isinstance(caps, dict):
        for name, (lo, hi) in BOUNDS.items():
            check(type(caps.get(name)) is int and lo <= caps[name] <= hi,
                  "caps." + name, "integer in [%d,%d]; seconds are PER CALL/TASK" % (lo, hi))
        check(type(caps.get("max_output_tokens_per_call")) is int
              and caps["max_output_tokens_per_call"] >= 0,
              "caps.max_output_tokens_per_call", "nonnegative integer, covering pinned profile")
        profile = intake["skeletons"]["policy"]["research_profile"]["policy"]
        check(type(profile["max_requests"]) is int and profile["max_requests"] == 1
              and type(profile["retries"]) is int and profile["retries"] == 0
              and profile["tools"] == [], "research_profile", "one request, zero retries, no tools")
        for field, cap in (("max_tokens", "max_output_tokens_per_call"), ("timeout_seconds", "max_model_seconds")):
            check(type(profile[field]) is int and type(caps.get(cap)) is int
                  and 0 < profile[field] <= caps[cap], "research_profile." + field, "covered by exact native cap")
    try:
        at, start, end = (F.timestamp(choices[k]) for k in ("at_utc", "not_before", "expires_at"))
        check(at <= start < end, "dates", "timezone-aware at_utc <= not_before < expires_at")
        check(start <= (now or datetime.now(timezone.utc)) < end, "dates", "original window must be live; no TTL reset")
    except (KeyError, ValueError, TypeError):
        check(False, "dates", "all three dates must be valid timezone-aware timestamps")
    selected = choices.get("resource_source_ids")
    available = {r["id"]: r["reference"] for r in intake["evidence"] if r["role"] == "governance_candidates"}
    valid_sources = (isinstance(selected, list) and bool(selected)
        and all(isinstance(k, str) and k in available for k in selected)
        and len(set(selected)) == len(selected))
    check(valid_sources, "resource_source_ids", "nonempty unique governance_candidates IDs only")
    if valid_sources:
        check(len({available[k]["path"] for k in selected}) == len(selected),
              "resource_source_ids", "distinct source paths; aliases are not distinct evidence")
    # Reuse the frozen builder/policy validator as the final choice-contract gate.
    if not errors:
        try:
            N.fill(F, intake, choices)
        except (ValueError, KeyError, TypeError) as exc:
            check(False, "production_contract", str(exc))
    return errors


def validate_revision(F, intake, old, new):
    N.require(isinstance(new, dict) and set(new) == set(old), "repair_choice_fields")
    for field in old:
        if field not in {"policy_id", "caps"}:
            N.require(N.encoded(new[field]) == N.encoded(old[field]), "repair_changed_immutable:" + field)
    N.require(isinstance(new["policy_id"], str) and new["policy_id"] != old["policy_id"]
              and re.fullmatch(ID_RULES["policy_id"], new["policy_id"]), "repair_identity_grammar")
    N.require(isinstance(new["caps"], dict) and set(new["caps"]) == set(old["caps"]), "repair_cap_fields")
    for field in old["caps"]:
        if field != "max_model_seconds":
            N.require(N.encoded(new["caps"][field]) == N.encoded(old["caps"][field]), "repair_changed_immutable:caps." + field)
    value = new["caps"]["max_model_seconds"]
    N.require(type(value) is int and 0 < value <= old["caps"]["max_model_seconds"], "repair_resource_increase")
    errors = inspect_choices(F, intake, new)
    N.require(not errors, "repair_preflight:" + json.dumps(errors, sort_keys=True))


def correction_scope(F, intake, original):
    errors = inspect_choices(F, intake, original)
    lo = max(BOUNDS["max_model_seconds"][0], intake["skeletons"]["policy"]["research_profile"]["policy"]["timeout_seconds"])
    hi = min(BOUNDS["max_model_seconds"][1], original["caps"]["max_model_seconds"])
    ready = lo <= hi and {e["field"] for e in errors} == {"policy_id", "caps.max_model_seconds"}
    return dict(status="READY_FOR_NATIVE_CORRECTION" if ready else "BLOCKED_OUTSIDE_CORRECTION_SCOPE",
        all_preflight_errors=errors, permitted_changes=["policy_id", "caps.max_model_seconds"],
        max_model_seconds_choice_range={"minimum": lo, "maximum": hi, "unit": "seconds_per_call"},
        no_additional_reservation=True, no_ttl_reset=True, no_resource_increase=True), ready


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake", required=True, type=Path)
    parser.add_argument("--original-choices", required=True, type=Path)
    parser.add_argument("--revised-choices", type=Path)
    parser.add_argument("--revised-sha256")
    parser.add_argument("--capture-receipt", type=Path)
    parser.add_argument("--capture-sha256")
    parser.add_argument("--receipt-out", type=Path)
    args = parser.parse_args()
    N.require(socket.gethostname() == "cloud-hub-01", "repair_hub_identity")
    intake_sha = "42ff9ad158c4192062b8465645a03df1947d22ccb33932635324af0134d718a6"
    original_sha = "59050a9c7474309aa86bd27bd4933f7916c75481a9d4770dfbe178b55d26e65b"
    intake = N.decode(pinned(args.intake, intake_sha))
    original_raw = pinned(args.original_choices, original_sha)
    original = N.decode(original_raw)
    N.require(intake["helper_sha256"] == HELPER_SHA and intake["release"]["sha256"] == RELEASE_SHA
              and intake["source_identity_status"] == "INSTALLED_BYTES_VERIFIED", "repair_frozen_intake")
    root = Path(intake["root"])
    F, pins = N.installed(root, Path(intake["release"]["path"]), RELEASE_SHA)
    N.require(pins == intake["source_pins"], "repair_source_pins")
    scope, ready = correction_scope(F, intake, original)
    original_receipt = args.intake.parent / "capture/a849bc038bc8f738644c5396a2c987c538a1f3df923ddd67d3ce8f395a7b1564/fbfd19a6437536dea6f10c0c8d606ca02ba6c258ccab707029e6a8cf62cbddf9/receipt.json"
    old_capture = N.native_capture(root, original_receipt,
        "16d5f057675faf275f99d46e020aebb18c185f6ba00f8a62c77925081d5c5fc6", intake_sha, original_raw, MISSION)
    N.require(old_capture["session_id"] == "20260929_081449_2a8c7c", "repair_original_session")
    report = dict(**scope, original_intake=N.ref(root, args.intake),
        supersedes=dict(choices=N.ref(root, args.original_choices), native_capture=old_capture),
        pack_called=False, not_authority=True)
    if args.revised_choices is not None:
        N.require(ready and all((args.revised_sha256, args.capture_receipt, args.capture_sha256, args.receipt_out)),
                  "repair_revision_inputs")
        raw = pinned(args.revised_choices, args.revised_sha256)
        validate_revision(F, intake, original, N.decode(raw))
        capture = N.native_capture(root, args.capture_receipt, args.capture_sha256, intake_sha, raw, MISSION)
        N.require(capture["session_id"] != old_capture["session_id"], "repair_new_native_session")
        N.require(args.revised_choices.parent == args.intake.parent, "repair_original_packer_scope")
        N.require(args.receipt_out.resolve() == args.receipt_out and args.receipt_out.is_relative_to(HERE), "repair_owned_receipt")
        report.update(status="CORRECTED_NATIVE_CHOICES_VALIDATED_NOT_PACKED",
            corrected_choices=N.ref(root, args.revised_choices), corrected_native_capture=capture,
            changed_fields=["policy_id", "caps.max_model_seconds"])
        N.save(root, args.receipt_out, report)
    print(json.dumps(report, sort_keys=True))
    return 0 if ready else 2


if __name__ == "__main__":
    sys.exit(main())
