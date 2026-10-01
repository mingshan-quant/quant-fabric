#!/usr/bin/env python3
"""Read-only, targeted native material bindings preflight. Stdout only.

No frozen adapter import, registration, inventory scan, policy/registry write,
model call or qualification fabrication. Builder supplies real qualification
references, stages the two returned exact byte payloads in the report directory,
then repeats with --verify-staged. Nothing here accepts those qualifications.
"""
import argparse
import ast
import base64
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import types
import zipfile

sys.dont_write_bytecode = True
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
F_SHA = "47222308437feb48c7692b60ed137a350c18db3b3d94f1f0b70fe41c7f57724c"
POLICY_ID = "economic-loop-c01-governed-successor-05"
POLICY_REF = {"path": "11_packages/research_supply/" + POLICY_ID + "/policy.json",
              "sha256": "fe8458b74d9b17f9786c306af91d3ba422d1007bfa2d3412e3d511218f835218"}
GOVERNANCE_REL = ("04_reports/" + MISSION + "/g1g2-ascent-20260926/"
                  "continuation-20260928-r71-r4/governance")
STAGE_REL = GOVERNANCE_REL + "/material-bindings-mark-close-48"
PINS = {
    "research_material_projection": "b310feb198db21aa0e190acae63f5590f6c12e7d5a884ef8604beb9d2ba6cdb1",
    "research_development_supply_contract": "1f2a2102b4278cf9caf7bde0364af9d9938872e6f8f745e410db0bc996d9e425",
}
FEATURE = {"kind": "informative", "component": "mark", "pair": "BTC/USDT:USDT",
           "timeframe": "1h", "candle_type": "mark", "fmt": "mark_{column}",
           "method_name": "populate_informative_0", "columns": ["close"]}
LIMIT = 16 * 1024 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2,
                       allow_nan=False) + "\n").encode()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=True,
                          separators=(",", ":"), allow_nan=False).encode())


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate_json_key")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "nonfinite_json"))


def relative(path):
    require(isinstance(path, str) and path and "\\" not in path
            and not any(ord(c) < 32 for c in path), "relative_path_required")
    rel = PurePosixPath(path)
    require(not rel.is_absolute() and ".." not in rel.parts
            and str(rel) == path and path != ".", "relative_path_required")
    return path


def read_bytes(path):
    require(path.is_absolute() and path.resolve() == path, "physical_path_required")
    require(path.is_file(), "missing_file")
    require(path.stat().st_size <= LIMIT, "file_size_limit")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "file_size_limit")
    return raw


def embedded(source, ref):
    row = source["files"][ref["path"]]
    raw = base64.b64decode(row["base64"], validate=True)
    require(len(raw) <= LIMIT and sha(raw) == row["sha256"] == ref["sha256"], "retained_member_hash")
    return raw


def readonly_guard():
    """CLI fail-closed guard; pinned native modules need only pure computation."""
    def audit(event, args):
        if event == "open":
            mode, flags = args[1:3]
            if ((isinstance(mode, str) and any(c in mode for c in "wax+")) or
                (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT |
                                                    os.O_TRUNC | os.O_APPEND))):
                raise PermissionError("bindings_helper_write_denied")
        if (event.startswith(("socket.", "subprocess.", "ctypes.", "sqlite3.")) or event in {
                "os.system", "os.fork", "os.forkpty", "os.posix_spawn", "os.exec", "os.spawn",
                "os.remove", "os.rename", "os.link", "os.symlink", "os.mkdir", "os.rmdir",
                "os.chmod", "os.chown", "os.utime", "os.truncate", "os.setxattr", "os.removexattr",
                "os.listdir", "os.scandir"}):
            raise PermissionError("bindings_helper_side_effect_or_inventory_denied:" + event)
    sys.addaudithook(audit)


class Probe:
    def __init__(self, root):
        self.root = root
        self.checks = []
        self.blockers = []
        self.verified = []

    def check(self, name, operation, **detail):
        row = {"id": name, **detail}
        try:
            value = operation(row)
            row["status"] = "VERIFIED"
            self.checks.append(row)
            return value
        except (ValueError, OSError, KeyError, TypeError, RuntimeError) as exc:
            row.update(status="BLOCKED", reason=str(exc))
            self.checks.append(row)
            self.blockers.append(copy.deepcopy(row))
            return None

    def ref(self, name, ref):
        def read(row):
            require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}, "reference_fields")
            relative(ref["path"])
            require(isinstance(ref["sha256"], str) and re.fullmatch("[0-9a-f]{64}", ref["sha256"]), "sha256_format")
            raw = read_bytes(self.root / ref["path"])
            row.update(actual_sha256=sha(raw), bytes=len(raw))
            require(sha(raw) == ref["sha256"], "reference_hash_mismatch")
            self.verified.append((self.root / ref["path"], sha(raw)))
            return raw
        return self.check(name, read, reference=copy.deepcopy(ref))

    def observed(self, name, path):
        def read(row):
            raw = read_bytes(self.root / relative(path))
            row["reference"] = {"path": path, "sha256": sha(raw)}
            self.verified.append((self.root / path, sha(raw)))
            return decode(raw)
        return self.check(name, read, path=path)

    def absent(self, name, path):
        return self.check(name, lambda row: require(not (self.root / relative(path)).exists()
                           and not (self.root / path).is_symlink(), "unexpected_publication_or_extra_round"), path=path)


def run(root, retained_source, qualifications, *, verify_staged=False):
    probe = Probe(root)
    report = {"schema_version": "successor06_material_bindings_preflight_v1",
              "mode": "verify-staged" if verify_staged else "preflight",
              "status": "BLOCKED", "checks": probe.checks, "blockers": probe.blockers,
              "canonical_writes": 0, "registration": False, "acceptance": False,
              "new_resource_decision": False, "global_inventory": False,
              "not_checked": ["full settlement consumption", "allocation dedup inventory",
                              "daemon-cached consumer reload", "qualification authenticity/acceptance"]}
    if probe.check("root", lambda row: (require(root.is_absolute() and root.resolve() == root
                   and root.is_dir(), "physical_root_required"), True)[1]) is None:
        return report

    def retained(row):
        raw = read_bytes(retained_source)
        row.update(actual_sha256=sha(raw), expected_sha256=F_SHA)
        require(sha(raw) == F_SHA, "retained_source_pin_mismatch")
        probe.verified.append((retained_source, sha(raw)))
        return decode(raw)
    source = probe.check("retained_material_source", retained, path=str(retained_source))
    policy_raw = probe.ref("predecessor_policy", POLICY_REF)
    policy = probe.check("policy_json", lambda row: decode(policy_raw)) if policy_raw is not None else None
    if policy is None or source is None:
        return report
    report["policy_authority"] = copy.deepcopy(policy["mission_source"])
    probe.ref("policy_authority_unchanged", policy["mission_source"])
    template_raw = probe.ref("policy_template", policy["template"])
    template = probe.check("template_json", lambda row: decode(template_raw)) if template_raw is not None else None
    raw = {}
    inputs = copy.deepcopy(source["descriptor"]["source_inputs"])
    for name in ("bundle", "manifest", "task"):
        archived = probe.check("retained_" + name, lambda row, n=name: embedded(source, inputs[n]), reference=inputs[name])
        raw[name] = probe.ref("native_" + name, inputs[name])
        if archived is not None and raw[name] is not None:
            probe.check("retained_native_parity_" + name, lambda row, n=name, old=archived: require(raw[n] == old, "source_bytes_changed"))
    if template is not None:
        probe.check("original_bundle_scope", lambda row: require(template["market_input"] == inputs["bundle"], "policy_bundle_changed"))
    probe.check("builder_qualification_arguments", lambda row: require(bool(qualifications)
                and len(qualifications) <= 16, "real_builder_qualification_references_required"))
    for index, ref in enumerate(qualifications):
        probe.ref("builder_qualification_" + str(index + 1), ref)

    registry = probe.observed("current_supply_pointer", "09_configs/research_programs_v1.json")
    if registry is not None:
        probe.check("predecessor_still_selected", lambda row: require(
            {k: registry.get("development_supply", {}).get(k) for k in ("path", "sha256")} == POLICY_REF,
            "current_supply_pointer_changed"))
    for sequence, status in ((1, "PROPOSAL_REJECTED"), (2, "HONEST_ABSTAIN")):
        directory = str(PurePosixPath(POLICY_REF["path"]).parent / "requests" / str(sequence).zfill(3))
        request = probe.observed("prior_request_" + str(sequence), directory + "/request.json")
        decision = probe.observed("prior_decision_" + str(sequence), directory + "/decision.json")
        if request is not None:
            probe.check("prior_request_binding_" + str(sequence), lambda row, v=request, n=sequence: require(
                type(v.get("sequence")) is int and v["sequence"] == n and v.get("policy_sha256") == digest(policy),
                "prior_request_binding_changed"))
        if decision is not None:
            probe.check("prior_terminal_status_" + str(sequence), lambda row, v=decision, expected=status:
                (row.update(observed_status=v.get("status")), require(v.get("status") == expected,
                 "prior_round_state_changed")))
        for name in ("publication.json", "allocation.json", "registry-before.json", "registry-after.json"):
            probe.absent("no_publication_" + str(sequence) + "_" + name, directory + "/" + name)
    probe.absent("no_third_round", str(PurePosixPath(POLICY_REF["path"]).parent / "requests/003"))

    native = {}
    saved_modules = {name: sys.modules.get(name) for name in PINS}
    try:
        for name, pin in PINS.items():
            ref = {"path": "10_scripts/" + name + ".py", "sha256": pin}
            code = probe.ref("native_module_" + name, ref)
            if code is not None:
                def load(row, name=name, code=code, ref=ref):
                    mod = types.ModuleType(name)
                    mod.__file__ = str(root / ref["path"])
                    sys.modules[name] = mod
                    exec(compile(code, mod.__file__, "exec"), mod.__dict__)
                    return mod
                native[name] = probe.check("load_" + name, load)
        if all(raw.values()) and all(native.get(name) is not None for name in PINS):
            def derive(row):
                p, c = (native[name] for name in PINS)
                spec = decode(embedded(source, source["descriptor"]["specification_reference"]))
                require(spec["selector"] == {"bars": 241, "end_exclusive_ms": 1783814400000,
                                             "mode": "fixed_end_contiguous"}, "retained_selector_changed")
                spec.update(contract=p.FEATURE_CONTRACT, authority_reference=copy.deepcopy(policy["mission_source"]),
                            feature_bindings=[copy.deepcopy(FEATURE)])
                spec["selector"]["bars"] = 48
                projection = p.build_material_projection(*(raw[k] for k in ("bundle", "manifest", "task")), spec)
                p.verify_material_projection(projection, *(raw[k] for k in ("bundle", "manifest", "task")), spec)
                feature = projection["feature_materials"][0]
                require(len(projection["ohlcv"]["rows"]) == len(feature["rows"]) == 48
                        and projection["feature_scope"]["informative"] == ["mark_close"]
                        and projection["feature_scope"]["sidecars"] == []
                        and feature["time_semantics"]["signal_lag_min_bars"] == 1
                        and feature["time_semantics"]["availability"] == "after_candle_close"
                        and feature["time_semantics"]["fill"] == "forbidden", "reviewed_closed_bar_scope")
                require("mark_close" in c.typed_dsl_guidance_v2(projection["feature_scope"]), "native_guidance_missing")
                artifacts = []
                for name, value in (("specification.json", spec), ("projection.json", projection)):
                    body = encoded(value)
                    artifacts.append({"path": STAGE_REL + "/" + name, "sha256": sha(body),
                                      "content_base64": base64.b64encode(body).decode()})
                material = {"source_inputs": inputs, "qualification_references": copy.deepcopy(qualifications),
                            "specification_reference": {k: artifacts[0][k] for k in ("path", "sha256")},
                            "projection_reference": {k: artifacts[1][k] for k in ("path", "sha256")}}
                row.update(bars=48, end_exclusive_ms=1783814400000, feature="mark_close", minimum_signal_lag_bars=1)
                return artifacts, material
            result = probe.check("native_material_recomputation", derive)
            if result is not None:
                artifacts, material = result
                if verify_staged:
                    for artifact in artifacts:
                        probe.ref("staged_" + PurePosixPath(artifact["path"]).name,
                                  {k: artifact[k] for k in ("path", "sha256")})
                if not probe.blockers:
                    report.update(build_artifacts=artifacts, material_bindings=material)
    finally:
        for name, previous in saved_modules.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous
    for path, pin in dict(probe.verified).items():
        probe.check("unchanged_during_preflight", lambda row, p=path, h=pin:
                    require(sha(read_bytes(p)) == h, "input_changed_during_preflight"), path=str(path))
    if probe.blockers:
        report.pop("material_bindings", None)
        report.pop("build_artifacts", None)
    else:
        report["status"] = "VERIFIED_STAGED_NOT_REGISTERED" if verify_staged else "READY_TO_STAGE_NOT_REGISTERED"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--retained-source", required=True, type=Path)
    parser.add_argument("--qualification", nargs=2, action="append", default=[], metavar=("ROOT_RELATIVE_PATH", "SHA256"))
    parser.add_argument("--verify-staged", action="store_true")
    args = parser.parse_args()
    readonly_guard()
    report = run(args.root, args.retained_source,
                 [{"path": path, "sha256": pin} for path, pin in args.qualification],
                 verify_staged=args.verify_staged)
    print(encoded(report).decode(), end="")
    return 2 if report["blockers"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
