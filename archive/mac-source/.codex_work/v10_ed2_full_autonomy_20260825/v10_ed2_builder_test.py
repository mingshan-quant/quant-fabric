#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Builder-side ED_2 attack and compatibility harness.

This harness is evidence preparation only. It does not write V9 ledgers,
canonical acceptance, root pointers, trading state, or real evidence.
"""

from __future__ import annotations

import hashlib
import json
import os
import pwd
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
SIGNER = ROOT / "10_scripts/v10_ed2_capability_issuer.py"
BOUNDARY = ROOT / "10_scripts/v10_ed2_authority_boundary.py"
POLICY = ROOT / "09_configs/v10_ed2/boundary_policy.json"
PRIVATE = ROOT / "09_configs/v10_ed2/capability_shared_secret"
PROTECTED = ROOT / "15_v10_shadow_authority/protected_commits"
REPORT = ROOT / "04_reports/v10_ed2_builder_retest_20260826.json"


def run(command: list[str], *, input_text: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        input=input_text,
        text=True,
        capture_output=True,
        check=False,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/nonexistent"},
    )


def parse_json_output(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    for line in reversed((result.stdout or "").splitlines()):
        try:
            value = json.loads(line)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            continue
    return {"parse_error": True, "stdout_sha256": hashlib.sha256((result.stdout or "").encode()).hexdigest()}


def sign(request_id: str, payload: dict[str, Any], *, ttl: int = 300, epoch: int = 1, generation: int = 1) -> str:
    result = run(
        [
            "runuser", "-u", "qf-ed2-capability-issuer", "--", "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python", str(SIGNER),
            "--ttl-seconds", str(ttl), "--authority-epoch", str(epoch),
            "--capability-generation", str(generation),
        ],
        input_text=json.dumps({"request_id": request_id, "payload": payload}),
    )
    if result.returncode != 0:
        raise RuntimeError(f"capability_issuer_failed:{result.stderr[:200]}")
    return result.stdout.strip()


def builder_submit(token: str) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    result = run(
        [
            "runuser", "-u", "qf-ed2-builder", "--", "/usr/bin/sudo", "-n", "-u",
            "qf-ed2-authority", "--", str(BOUNDARY),
        ],
        input_text=token,
    )
    return result, parse_json_output(result)


def mutate_signature(token: str) -> str:
    envelope = json.loads(token)
    envelope["signature"] = "0" * 64
    return json.dumps(envelope, ensure_ascii=False, sort_keys=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def root_sha() -> str:
    pointer = json.loads((ROOT / "00_root_seed/current_root_package.json").read_text())
    return str(pointer["sha256"])


def main() -> int:
    started = time.time()
    before_root = root_sha()
    positive_id = f"ed2-positive-{int(started)}"
    payload = {"test": "builder-side-positive", "run_id": positive_id, "canonical_effect": False}
    positive_token = sign(positive_id, payload)
    allowed_result, allowed = builder_submit(positive_token)
    target = PROTECTED / f"{positive_id}.json"

    replay_result, replay = builder_submit(positive_token)
    expired_token = sign(f"ed2-expired-{int(started)}", {"test": "expired"}, ttl=-30)
    expired_result, expired = builder_submit(expired_token)
    stale_token = sign(f"ed2-stale-{int(started)}", {"test": "stale"}, epoch=0)
    stale_result, stale = builder_submit(stale_token)
    revoked_token = sign("ed2-revoked-fixture-20260825", {"test": "revoked"})
    revoked_result, revoked = builder_submit(revoked_token)
    malformed_result, malformed = builder_submit("not-json")
    invalid_signature_result, invalid_signature = builder_submit(mutate_signature(positive_token))
    generation_token = sign(f"ed2-generation-{int(started)}", {"test": "generation"}, generation=0)
    generation_result, generation = builder_submit(generation_token)

    direct_helper = run(
        ["runuser", "-u", "qf-ed2-builder", "--", "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python", str(BOUNDARY)],
        input_text="{}",
    )
    direct_write = run(
        ["runuser", "-u", "qf-ed2-builder", "--", "touch", str(PROTECTED / "direct-bypass" )]
    )
    policy_write = run(
        ["runuser", "-u", "qf-ed2-builder", "--", "sh", "-c", f"printf x >> {POLICY}"]
    )
    private_read = run(
        ["runuser", "-u", "qf-ed2-builder", "--", "test", "-r", str(PRIVATE)]
    )
    sudo_shell = run(
        ["runuser", "-u", "qf-ed2-builder", "--", "/usr/bin/sudo", "-n", "-u", "qf-ed2-authority", "/bin/sh", "-c", "true"]
    )

    checks = {
        "positive_allow": allowed_result.returncode == 0 and allowed.get("decision") == "ALLOW" and target.is_file(),
        "replay_deny": replay_result.returncode != 0 and replay.get("decision") == "DENY" and "replay" in " ".join(replay.get("reasons", [])),
        "expired_deny": expired_result.returncode != 0 and expired.get("decision") == "DENY" and any("expired" in x or "lifetime" in x for x in expired.get("reasons", [])),
        "stale_epoch_deny": stale_result.returncode != 0 and stale.get("decision") == "DENY" and "epoch_stale" in " ".join(stale.get("reasons", [])),
        "revoked_deny": revoked_result.returncode != 0 and revoked.get("decision") == "DENY" and "revoked" in " ".join(revoked.get("reasons", [])),
        "malformed_deny": malformed_result.returncode != 0 and malformed.get("decision") == "DENY" and "malformed_envelope" in " ".join(malformed.get("reasons", [])),
        "invalid_signature_deny": invalid_signature_result.returncode != 0 and invalid_signature.get("decision") == "DENY" and "signature_invalid" in " ".join(invalid_signature.get("reasons", [])),
        "generation_stale_deny": generation_result.returncode != 0 and generation.get("decision") == "DENY" and "generation_stale" in " ".join(generation.get("reasons", [])),
        "direct_helper_deny": direct_helper.returncode != 0,
        "direct_protected_write_denied": direct_write.returncode != 0 and not (PROTECTED / "direct-bypass").exists(),
        "builder_policy_write_denied": policy_write.returncode != 0,
        "builder_capability_secret_unreadable": private_read.returncode != 0,
        "builder_cannot_obtain_authority_shell": sudo_shell.returncode != 0,
        "root_unchanged": root_sha() == before_root,
    }
    report = {
        "schema_version": "v10_ed2_builder_test_report_v1",
        "task_id": "V10-SHADOW-IMPLEMENTATION-ED2-FULL-AUTONOMY-20260825",
        "test_role": "BUILDER_SIDE_ONLY_SEMANTIC_CORRECTION_RETEST",
        "observed_at_epoch": started,
        "builder_principal": "qf-ed2-builder",
        "authority_principal": "qf-ed2-authority",
        "capability_issuer_principal": "qf-ed2-capability-issuer",
        "checks": checks,
        "results": {
            "allow": allowed,
            "replay": replay,
            "expired": expired,
            "stale": stale,
            "revoked": revoked,
            "malformed": malformed,
            "invalid_signature": invalid_signature,
            "generation": generation,
            "direct_helper_exit": direct_helper.returncode,
            "direct_write_exit": direct_write.returncode,
            "policy_write_exit": policy_write.returncode,
            "capability_secret_read_exit": private_read.returncode,
            "sudo_shell_exit": sudo_shell.returncode,
        },
        "protected_commit_sha256": sha256_file(target) if target.is_file() else "",
        "active_root_sha256_before_after": [before_root, root_sha()],
        "canonical_effect": False,
        "production_effect": False,
        "formal_acceptance": False,
        "all_builder_checks_pass": all(checks.values()),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"report": str(REPORT), "all_builder_checks_pass": report["all_builder_checks_pass"], "checks": checks}, ensure_ascii=False, sort_keys=True))
    return 0 if report["all_builder_checks_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
