"""Read-only reconciliation of bounded governance outputs; never grants resources."""
import argparse
import copy
import hashlib
import json
import os
import stat
from pathlib import Path

MAX_BYTES = 16 * 1024 * 1024
ROLE = "OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR"
SCHEMAS = {
    "decision": "qf_operational_governance_decision_v1",
    "receiving": "qf_operational_governance_receiving_v1",
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def read_json(root, relative, expected_hash=None):
    rel = Path(relative)
    if rel.is_absolute() or not rel.parts or any(p in (".", "..") for p in rel.parts):
        raise ValueError("unsafe_reference")
    root = Path(root).resolve(strict=True)
    # Open each component without following symlinks, including parent directories.
    fd = os.open(str(root), os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in rel.parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        file_fd = os.open(rel.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(file_fd, "rb") as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_BYTES:
                raise ValueError("reference_not_bounded_regular_file")
            raw = source.read(MAX_BYTES + 1)
            after = os.fstat(source.fileno())
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (
                after.st_size, after.st_mtime_ns, after.st_ino
            ) or len(raw) > MAX_BYTES:
                raise ValueError("reference_changed_during_read")
    finally:
        os.close(fd)
    if expected_hash is not None and hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError("reference_hash_mismatch")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("reference_not_object")
    return value


def read_bound(root, ref):
    return read_json(root, ref["path"], ref["sha256"])


def read_input(path):
    path = Path(os.path.abspath(path))
    return read_json(path.anchor, path.relative_to(path.anchor))


def reconcile(root, binding, native):
    binding, native = copy.deepcopy(binding), copy.deepcopy(native)
    if set(binding["artifacts"]) != set(SCHEMAS):
        raise ValueError("incomplete_artifact_pair")
    docs = {}
    for name, schema in SCHEMAS.items():
        value = read_bound(root, binding["artifacts"][name])
        if value.get("schema_version") != schema or value.get("role") != ROLE:
            raise ValueError("artifact_role_or_schema_mismatch")
        if any(value.get(key) != binding[key] for key in ("mission", "batch")):
            raise ValueError("artifact_scope_mismatch")
        docs[name] = value
    if docs["receiving"].get("state") != "RECEIVED_AND_INTAKEN__NOT_ACCEPTED":
        raise ValueError("receiving_state_not_supported")
    if docs["decision"].get("state") != "PENDING_REGISTRATION__MATERIAL_PRECONDITION_UNMET":
        raise ValueError("decision_state_not_supported")
    if not isinstance(native, dict) or type(native.get("exit_code")) is not int:
        raise ValueError("native_outcome_required")
    # Exit status is evidence about execution, never evidence of registration.
    return {
        "schema_version": "governance_completion_projection_v1",
        "identity": hashlib.sha256(canonical({
            "mission": binding["mission"], "batch": binding["batch"],
            "artifacts": {name: {key: binding["artifacts"][name][key]
                                  for key in ("path", "sha256")} for name in SCHEMAS},
        })).hexdigest(),
        "mission": binding["mission"], "batch": binding["batch"],
        "artifacts": binding["artifacts"],
        "native_execution": native,
        "artifact_integrity": "VERIFIED_PAIR",
        "receiving_state": docs["receiving"]["state"],
        "allocation_state": docs["decision"]["state"],
        "action": "REUSE_EXISTING_DECISION_NO_MODEL_RETRY",
        "registration_performed": False, "model_calls": 0,
        "counter_scope": "THIS_READ_ONLY_RECONCILIATION_ONLY",
        "worker_dispatches": 0, "independent_acceptance": False,
        "expiry_started": False,
    }


def validate_launch(limits):
    """Validate a proposed launch; this does not enforce runtime timeouts."""
    if set(limits["toolsets"]) != {"file"}:
        raise ValueError("completion_tools_must_be_bounded_file_only")
    if limits["output_format"] != "stream-json":
        raise ValueError("native_structured_result_required")
    numbers = [limits[k] for k in ("run_seconds", "max_tool_seconds", "finalize_seconds", "unit_seconds")]
    if any(type(n) is not int or n <= 0 for n in numbers):
        raise ValueError("invalid_time_bounds")
    if sum(numbers[:3]) > numbers[3]:
        raise ValueError("insufficient_unit_headroom")
    return limits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--binding", required=True)
    parser.add_argument("--native-outcome", required=True)
    args = parser.parse_args()
    binding = read_input(args.binding)
    native = read_input(args.native_outcome)
    print(json.dumps(reconcile(args.root, binding, native), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
