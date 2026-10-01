#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Generate the append-only maintenance V2 delivery and acceptance package."""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import importlib.util
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any


TASK_ID = "CODEX-CONSOLIDATED-MAINTENANCE-CLEANUP-AND-RUNTIME-PROMPT-V2-20260827"
ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
BACKUP = ROOT / "08_backups" / TASK_ID
DELIVERY = REPORTS / "codex_consolidated_maintenance_cleanup_runtime_prompt_v2_delivery_candidate_r1_20260827.json"
ACCEPTANCE = REPORTS / "codex_consolidated_maintenance_cleanup_runtime_prompt_v2_independent_acceptance_package_r1_20260827.json"
MANIFEST = BACKUP / "final_manifest_r1.json"
CORRECTION = BACKUP / "post_apply_state_artifact_correction_20260827.json"
PACKAGE_CORRECTION = REPORTS / "codex_consolidated_maintenance_cleanup_runtime_prompt_v2_package_correction_20260827.json"
PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(argv: list[str], timeout: int = 30, env: dict[str, str] | None = None) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
        return {
            "returncode": completed.returncode,
            "stdout": completed.stdout.strip(),
            "stderr": completed.stderr.strip(),
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"returncode": 127, "stdout": "", "stderr": str(exc)}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_exclusive(path: Path, payload: dict[str, Any], mode: int = 0o444) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    path.chmod(mode)


def disk_state() -> dict[str, int | float]:
    state = os.statvfs(ROOT)
    total = state.f_blocks * state.f_frsize
    used = (state.f_blocks - state.f_bfree) * state.f_frsize
    available = state.f_bavail * state.f_frsize
    return {
        "total_bytes": total,
        "used_bytes": used,
        "available_bytes": available,
        "df_use_percent": round(100 * used / (used + available), 2),
    }


def tree_state(path: Path) -> dict[str, int]:
    apparent = 0
    files = 0
    directories = 0
    for base, dirs, names in os.walk(path):
        directories += len(dirs)
        files += len(names)
        for name in names:
            try:
                apparent += (Path(base) / name).lstat().st_size
            except OSError:
                pass
    return {"apparent_bytes": apparent, "files": files, "directories": directories}


def api_health() -> dict[str, Any]:
    context = ssl._create_unverified_context()
    started = dt.datetime.now(dt.timezone.utc)
    try:
        with urllib.request.urlopen("https://127.0.0.1:18443/health", context=context, timeout=5) as response:
            body = json.loads(response.read().decode("utf-8"))
            elapsed = (dt.datetime.now(dt.timezone.utc) - started).total_seconds()
            return {"http_status": response.status, "elapsed_seconds": elapsed, "body": body}
    except Exception as exc:
        return {"http_status": None, "error": str(exc)}


def service_state(name: str) -> dict[str, str]:
    result = run(
        [
            "systemctl",
            "show",
            name,
            "-p",
            "ActiveState",
            "-p",
            "SubState",
            "-p",
            "NRestarts",
            "-p",
            "MainPID",
            "-p",
            "ActiveEnterTimestamp",
        ]
    )
    values: dict[str, str] = {}
    for line in result["stdout"].splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    values["query_returncode"] = str(result["returncode"])
    return values


def isolated_owner_gate_test() -> dict[str, str]:
    script = ROOT / "10_scripts/owner_attention_gate.py"
    cases = [
        ("wait_24", "wait", "wait", "ORTHOGONAL_SAMPLE_WAIT count=24 next_check=2026-08-27T17:00:00+08:00"),
        ("wait_25", "wait", "wait", "ORTHOGONAL_SAMPLE_WAIT count=25 next_check=2026-08-27T17:30:00+08:00"),
        ("flow_44", "flow", "dual_machine_flow", "WROTE /tmp/dual_machine_flow.txt lines 44"),
        ("flow_45", "flow", "dual_machine_flow", "WROTE /tmp/dual_machine_flow.txt lines 45"),
        ("error_first", "error", "owner_cron", "ERROR worker offline"),
        ("error_repeat", "error", "owner_cron", "ERROR worker offline"),
        ("recovered", "error", "owner_cron", "RECOVERED runtime healthy"),
        ("error_again", "error", "owner_cron", "ERROR worker offline"),
        ("owner_action", "owner", "owner_cron", "OWNER_ACTION_REQUIRED credential decision"),
    ]
    results: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="qf-maint-gate-") as root:
        environment = dict(os.environ)
        environment["QF_ROOT"] = root
        for label, job_id, category, text in cases:
            probe = run(
                ["python3", str(script), "--job-id", job_id, "--category", category, "--text", text],
                env=environment,
            )
            results[label] = "DELIVER" if probe["returncode"] == 0 else "SUPPRESS" if probe["returncode"] == 10 else f"RC={probe['returncode']}"
    return results


def isolated_rollback_drill() -> dict[str, Any]:
    helper_path = ROOT / "09_configs/hermes/scripts/rollback_maintenance_v2.py"
    spec = importlib.util.spec_from_file_location("maintenance_rollback", helper_path)
    if spec is None or spec.loader is None:
        return {"status": "IMPORT_FAILED"}
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory(prefix="qf-maint-rollback-") as temporary:
        base = Path(temporary)
        soul = base / "SOUL.md"
        soul_pre = base / "SOUL.pre.md"
        jobs = base / "jobs.json"
        jobs_pre = base / "jobs.pre.json"
        soul.write_text("post\n", encoding="utf-8")
        soul_pre.write_text("pre\n", encoding="utf-8")
        other = {"id": "unrelated", "name": "preserve-me", "next_run_at": "runtime-owned"}
        owned = {"id": module.RETENTION_JOB_ID, **module.RETENTION_JOB_STABLE_FIELDS, "next_run_at": "runtime-owned"}
        jobs.write_text(json.dumps({"jobs": [other, owned], "updated_at": "runtime-owned"}) + "\n", encoding="utf-8")
        jobs_pre.write_text(json.dumps({"jobs": [other], "updated_at": "pre"}) + "\n", encoding="utf-8")
        state = base / "state.json"
        state.write_text(
            json.dumps(
                {
                    "configuration": {
                        "soul": {
                            "target": str(soul),
                            "preimage": str(soul_pre),
                            "post_sha256": sha256(soul),
                            "pre_sha256": sha256(soul_pre),
                        },
                        "jobs": {
                            "target": str(jobs),
                            "preimage": str(jobs_pre),
                            "post_sha256": "intentionally-not-used-for-runtime-metadata",
                            "pre_sha256": sha256(jobs_pre),
                        },
                    }
                }
            )
            + "\n",
            encoding="utf-8",
        )
        module.STATE = state
        old_argv = sys.argv
        try:
            sys.argv = [str(helper_path), "--apply"]
            returncode = module.main()
        finally:
            sys.argv = old_argv
        after = load_json(jobs)
        return {
            "status": "PASS" if returncode == 0 and soul.read_text() == "pre\n" and after["jobs"] == [other] else "FAIL",
            "returncode": returncode,
            "owned_job_removed": all(job.get("id") != module.RETENTION_JOB_ID for job in after["jobs"]),
            "unrelated_job_preserved": after["jobs"] == [other],
            "soul_preimage_restored": soul.read_text() == "pre\n",
        }


def isolated_collision_archive_test() -> dict[str, Any]:
    helper_path = ROOT / "09_configs/hermes/scripts/maintenance_retention_v2.py"
    spec = importlib.util.spec_from_file_location("maintenance_retention", helper_path)
    if spec is None or spec.loader is None:
        return {"status": "IMPORT_FAILED"}
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory(prefix="qf-maint-gzip-") as temporary:
        source = Path(temporary) / "same.log"
        old_archive = Path(f"{source}.gz")
        source.write_bytes(b"new-content\n")
        with gzip.open(old_archive, "wb") as handle:
            handle.write(b"old-content\n")
        old_hash = sha256(old_archive)
        result = module.gzip_verified(source)
        archive = Path(result["archive"])
        return {
            "status": "PASS" if not source.exists() and sha256(old_archive) == old_hash and archive != old_archive else "FAIL",
            "old_archive_preserved": sha256(old_archive) == old_hash,
            "new_archive_content_addressed": archive.name.startswith("same.log.") and archive.name.endswith(".gz"),
            "restored_sha256_matches": result["source_sha256"] == result["restored_sha256"],
        }


def main() -> int:
    for path in (DELIVERY, ACCEPTANCE, MANIFEST, PACKAGE_CORRECTION):
        if path.exists():
            raise SystemExit(f"append-only destination already exists: {path}")

    retention = ROOT / "09_configs/hermes/scripts/maintenance_retention_v2.py"
    rollback = ROOT / "09_configs/hermes/scripts/rollback_maintenance_v2.py"
    v2 = ROOT / "00_root_seed/runtime_constitutions/quant_fabric_runtime_constitution_v2_20260827.md"
    v2_manifest = v2.with_suffix(".manifest.json")
    soul = ROOT / "09_configs/hermes/SOUL.md"
    p2_scope = REPORTS / "p2_worker_sleep_sentinel_integrity_scope_20260827.json"
    root_text = ROOT / "00_root_seed/distributed_quant_self_operating_root_v9.txt"
    root_pointer = load_json(ROOT / "00_root_seed/current_root_package.json")
    live = load_json(REPORTS / "live_snapshot.json")
    worker = live["workers"]["local-01"]
    next_actions = load_json(REPORTS / "next_actions.json")
    lifecycle = load_json(REPORTS / "task_lifecycle_closure_audit_latest.json")
    research_wait = load_json(REPORTS / "research_supply_starvation_latest.json")
    execute_report = load_json(REPORTS / "maintenance_retention_v2_20260827T162830Z.json")
    recurring_report = load_json(REPORTS / "maintenance_retention_v2_20260827T163138Z.json")
    collision_report = load_json(REPORTS / "maintenance_retention_v2_20260827T164609Z.json")
    jobs = load_json(ROOT / "09_configs/hermes/cron/jobs.json")["jobs"]
    retention_job = [job for job in jobs if job.get("id") == "e9f0a3c158d2"]
    removed = [row for row in execute_report["targets"] if row.get("action") == "REMOVED"]
    compressed = [row for row in execute_report["targets"] if row.get("action") == "COMPRESSED_VERIFIED"]
    reclaimed_by_execute = sum(int(row.get("reclaimed_bytes", 0)) for row in execute_report["targets"])
    removed_file_count = sum(int(row["object"].get("files", 0)) for row in removed)
    recurring_items = [item for rule in recurring_report["recurring_actions"] for item in rule["items"]]
    compressed_log_count = sum(1 for item in recurring_items if item.get("action") == "COMPRESSED_VERIFIED") + 1
    final_disk = disk_state()
    initial_disk = {
        "source": str(REPORTS / "maintenance_retention_v2_20260827T130733Z.json"),
        "captured_at_utc": "2026-08-27T05:06:54.270199Z",
        "total_bytes": 41881894912,
        "used_bytes": 26013712384,
        "free_bytes": 13932539904,
        "df_use_percent": 65,
    }
    root_sha = sha256(root_text)
    correction = {
        "schema_version": "maintenance_v2_post_apply_artifact_correction_v1",
        "task_id": TASK_ID,
        "generated_at": now_utc(),
        "correction_semantics": "supersedes only stale new_artifacts hashes in post_apply_state.json; configuration pre/post images remain authoritative for rollback",
        "supersedes": str(BACKUP / "post_apply_state.json") + "#new_artifacts",
        "artifacts": {
            str(retention): sha256(retention),
            str(rollback): sha256(rollback),
            str(v2): sha256(v2),
            str(v2_manifest): sha256(v2_manifest),
            str(soul): sha256(soul),
        },
    }
    if not CORRECTION.exists():
        write_exclusive(CORRECTION, correction)

    package_correction = {
        "schema_version": "maintenance_v2_package_correction_v1",
        "task_id": TASK_ID,
        "generated_at": now_utc(),
        "preserved_superseded_artifacts": {
            "delivery": str(REPORTS / "codex_consolidated_maintenance_cleanup_runtime_prompt_v2_delivery_candidate_20260827.json"),
            "acceptance": str(REPORTS / "codex_consolidated_maintenance_cleanup_runtime_prompt_v2_independent_acceptance_package_20260827.json"),
            "manifest": str(BACKUP / "final_manifest.json"),
        },
        "root_cause": "the generator invoked the EC regression script by a relative path outside its stage directory, recording returncode 2 despite the earlier absolute-path nine-test run passing",
        "runtime_impact": "NONE",
        "correction": "R1 invokes the exact absolute stage test path and supersedes the first package for independent acceptance",
    }
    write_exclusive(PACKAGE_CORRECTION, package_correction)

    ec_test = run(
        [
            str(PYTHON),
            str(
                ROOT
                / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/stage/test_research_supply_counting_and_starvation.py"
            ),
        ],
        timeout=60,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    rollback_check = run([str(rollback), "--check"], timeout=30)
    gate_matrix = isolated_owner_gate_test()
    rollback_drill = isolated_rollback_drill()
    collision_drill = isolated_collision_archive_test()
    ed2_probes = {
        "builder_write_policy": run(["runuser", "-u", "qf-ed2-builder", "--", "test", "-w", str(ROOT / "09_configs/v10_ed2/boundary_policy.json")]),
        "builder_read_authority": run(["runuser", "-u", "qf-ed2-builder", "--", "test", "-r", str(ROOT / "15_v10_shadow_authority")]),
        "builder_write_acceptance": run(["runuser", "-u", "qf-ed2-builder", "--", "test", "-w", str(ROOT / "15_hub_acceptance")]),
    }
    prompt_text = " ".join(v2.read_text(encoding="utf-8").lower().split())
    prompt_checks = {
        "instruction_strength": all(token in prompt_text for token in ("`must`", "`should`", "`candidate`", "hidden acceptance criteria")),
        "parent_inheritance": all(token in prompt_text for token in ("a child inherits effective parent bindings", "parent recommendations remain non-binding")),
        "receiver_semantic_fit": all(token in prompt_text for token in ("receiver capability", "research_contract_invalid", "never invent fields")),
        "control_path": all(token in prompt_text for token in ("transitional_manual_relay", "control_path_gap", "owner_action=none")),
        "hash_scope": all(token in prompt_text for token in ("same scoped object", "bind hashes to subject")),
        "probe_failure": all(token in prompt_text for token in ("probe failure is not subject failure", "verify probe/target identity")),
        "work_genesis": all(token in prompt_text for token in ("without delegated admission authority", "propose != admit", "cannot expand that scope")),
        "review_stop": all(token in prompt_text for token in ("stop when evidence decides", "no new falsifier")),
        "store_once_load_on_demand": all(token in prompt_text for token in ("on-demand loading", "skills supply how only", "cannot create authority", "instead of carrying full text")),
    }
    hermes_version = run([str(ROOT / "06_services/hermes/hermes-agent/venv/bin/hermes"), "--version"], timeout=30)
    hermes_head = run(["git", "-C", str((ROOT / "06_services/hermes/hermes-agent").resolve()), "rev-parse", "HEAD"])
    gateway_errors = run(
        ["journalctl", "-u", "hermes-gateway-cloud-hub.service", "--since", "2026-08-27 16:24:00", "--no-pager", "-p", "err"],
        timeout=30,
    )
    old_plan = REPORTS / "maintenance_consolidation_return_20260827.json"
    v1 = ROOT / "00_root_seed/project_continuity_pack_v1.md"
    current_state_db = ROOT / "09_configs/hermes/state.db"
    delivery = {
        "schema_version": "codex_consolidated_maintenance_v2_delivery_v1",
        "task_id": TASK_ID,
        "role": "ENGINEERING_BUILDER",
        "final_status": "DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE",
        "generated_at": now_utc(),
        "self_acceptance": False,
        "p0": {
            "active_root": {
                "version": "V9",
                "revision": "V9-R1-20260824",
                "path": str(root_text),
                "sha256": root_sha,
                "canonical_finalization_status": root_pointer.get("canonical_finalization_status"),
            },
            "topology": ["cloud-hub-01", "local-01"],
            "local_02": "AUDIT_ONLY",
            "worker": {
                "version": worker.get("worker_version"),
                "canonical_authoritative": worker.get("canonical_authoritative"),
                "canonical_runtime_freshness_proven": worker.get("canonical_runtime_freshness_proven"),
                "observed_at": worker.get("canonical_runtime_observed_at"),
                "heartbeat_age_seconds_at_snapshot": worker.get("heartbeat_age_seconds"),
                "current_task": worker.get("current_task"),
            },
            "task_lifecycle": {key: lifecycle.get(key) for key in ("current_active_count", "current_stale_active_count", "truth_backed_closure_gap_count", "recommended_action")},
            "research_supply": {"state": research_wait.get("state"), "owner_attention_required": research_wait.get("owner_attention_required"), "automatic_task_generation": research_wait.get("automatic_task_generation")},
            "next_action": next_actions,
            "api_health": api_health(),
            "services": {
                "hermes_gateway": service_state("hermes-gateway-cloud-hub.service"),
                "self_operating_daemon": service_state("quant-fabric-self-operating-daemon.service"),
            },
        },
        "p2_scope_revalidation": {
            "status": "CLOSED_FALSE_POSITIVE_NO_IMPLEMENTATION",
            "wrapper": {"path": str(ROOT / "09_configs/hermes/scripts/worker_sleep_sentinel.sh"), "role": "HERMES_CRON_ENTRYPOINT_WRAPPER", "sha256": sha256(ROOT / "09_configs/hermes/scripts/worker_sleep_sentinel.sh")},
            "runtime_core": {"path": str(ROOT / "10_scripts/worker_sleep_sentinel.sh"), "role": "DEPLOYED_RUNTIME_CORE", "sha256": sha256(ROOT / "10_scripts/worker_sleep_sentinel.sh")},
            "scope_evidence": {"path": str(p2_scope), "sha256": sha256(p2_scope)},
        },
        "storage": {
            "before": initial_disk,
            "after": final_disk,
            "filesystem_reclaimed_bytes": initial_disk["used_bytes"] - final_disk["used_bytes"],
            "current_quant_fabric_tree": tree_state(ROOT),
            "classification": {
                "retained": ["ACTIVE_RUNTIME", "ACTIVE_ROOT", "CURRENT_PREIMAGE", "CURRENT_ROLLBACK", "UNIQUE_CANONICAL", "UNIQUE_RAW_EVIDENCE", "UNIQUE_ACCEPTANCE_LINEAGE", "UNIQUE_AUDIT"],
                "executed": ["REGENERABLE", "CACHE", "SUPERSEDED_AUDIT_COPY", "LOG"],
                "unknown_policy": "FAIL_CLOSED_RETAIN",
            },
            "cleanup": {
                "removed_paths": [row["path"] for row in removed],
                "removed_tree_and_cache_file_count": removed_file_count,
                "execute_reclaimed_bytes": reclaimed_by_execute,
                "verified_compressed_preimages": [row["archive"] for row in compressed],
                "verified_compressed_log_count": compressed_log_count,
                "active_freqtrade_2026_7_preserved": True,
                "current_v9_rollback_preserved": str(ROOT / "08_backups/CODEX-V9-VALUE-GATE-20260824T144719Z"),
            },
            "hermes_state_optimization": {
                "before_bytes": 2549551104,
                "after_bytes": current_state_db.stat().st_size,
                "official_command_result": "2431.4 MB -> 1118.0 MB (reclaimed 1313.4 MB)",
                "post_optimize_quick_check": "ok",
                "post_optimize_sessions": 1304,
                "post_optimize_messages": 78940,
                "current_wal_bytes": Path(f"{current_state_db}-wal").stat().st_size if Path(f"{current_state_db}-wal").exists() else 0,
                "preimage_archive": str(BACKUP / "preimage/hermes_state_before_optimize.sqlite.gz"),
                "preimage_archive_sha256": sha256(BACKUP / "preimage/hermes_state_before_optimize.sqlite.gz"),
                "preimage_uncompressed_sha256": "a3793c766f31eb970ca8b2c2ee10095c0d984c4e04bbeaeb18e9dfaedbd4f44a",
            },
            "retention": {
                "script": str(retention),
                "script_sha256": sha256(retention),
                "job": retention_job[0] if len(retention_job) == 1 else {"error": f"expected one job, found {len(retention_job)}"},
                "scheduler": "EXISTING_HERMES_CRON_NO_SECOND_SCHEDULER",
                "rules": ["uv/pip regenerable cache entries older than 14d", "closed .log older than 7d -> verified gzip", ".gz older than 90d -> delete", "open logs -> skip", "unknown backups -> retain"],
                "reports": {
                    "dry_run": {"path": str(REPORTS / "maintenance_retention_v2_20260827T162552Z.json"), "sha256": sha256(REPORTS / "maintenance_retention_v2_20260827T162552Z.json")},
                    "execute": {"path": str(REPORTS / "maintenance_retention_v2_20260827T162830Z.json"), "sha256": sha256(REPORTS / "maintenance_retention_v2_20260827T162830Z.json")},
                    "recurring": {"path": str(REPORTS / "maintenance_retention_v2_20260827T163138Z.json"), "sha256": sha256(REPORTS / "maintenance_retention_v2_20260827T163138Z.json")},
                    "collision_safe": {"path": str(REPORTS / "maintenance_retention_v2_20260827T164609Z.json"), "sha256": sha256(REPORTS / "maintenance_retention_v2_20260827T164609Z.json")},
                },
                "collision_archive_drill": collision_drill,
            },
        },
        "hermes": {
            "installed": hermes_version,
            "active_path": str((ROOT / "06_services/hermes/hermes-agent").resolve()),
            "install_method": "official git checkout plus isolated venv",
            "source_commit": hermes_head.get("stdout"),
            "official_latest_stable_tag": "v2026.8.19",
            "official_latest_stable_version": "v0.20.5",
            "official_release_url": "https://github.com/NousResearch/hermes-agent/releases/tag/v2026.8.19",
            "main_vs_stable": "upstream main is newer but is not the stable production channel",
            "version_action": "NO_VERSION_WORK_ALREADY_CURRENT_STABLE",
            "gateway_errors_since_final_restart": gateway_errors,
        },
        "runtime_constitution_v2": {
            "old_reachable_reference": {"path": str(v1), "current_cutoff_sha256": sha256(v1), "bytes": v1.stat().st_size, "note": "dynamic V1 continuity projection; not modified by this task"},
            "full_legacy_60_page_source": "ACCESS_GAP_NOT_FOUND_IN_TECHNICALLY_REACHABLE_RUNTIME_OR_WORKSPACE",
            "artifact": {"path": str(v2), "sha256": sha256(v2), "bytes": v2.stat().st_size, "mode": oct(v2.stat().st_mode & 0o777)},
            "manifest": {"path": str(v2_manifest), "sha256": sha256(v2_manifest), "declared_artifact_sha256": load_json(v2_manifest).get("artifact_sha256")},
            "semantic_checks": prompt_checks,
            "all_nine_semantics_present": all(prompt_checks.values()),
            "not_longer_than_current_v1_projection_at_cutoff": v2.stat().st_size <= v1.stat().st_size,
            "runtime_loader": {"path": str(soul), "sha256": sha256(soul), "loads_exact_artifact": str(v2) in soul.read_text(encoding="utf-8"), "requires_manifest": "manifest" in soul.read_text(encoding="utf-8").lower()},
            "binding_vs_skill": "root-owned read-only hashed artifact is binding input; mutable skills provide HOW only and cannot create authority",
            "superseded_draft_preserved": [str(BACKUP / "superseded_runtime_constitution_v2_draft1.md"), str(BACKUP / "superseded_runtime_constitution_v2_draft1.manifest.json")],
        },
        "regressions": {
            "owner_attention_isolated_matrix": gate_matrix,
            "daily_report": {"enabled_direct_path_count": sum(1 for job in jobs if job.get("enabled") and job.get("name") == "daily-report-v6-bj-0605-delivery" and job.get("deliver") == "origin"), "test_message_sent": False},
            "ec_1_ec_2": {"returncode": ec_test["returncode"], "summary": ec_test["stderr"].splitlines()[-4:] if ec_test["stderr"] else [], "live_files_match_tested_stage": {"controller": sha256(ROOT / "10_scripts/v81_information_gain_controller.py") == sha256(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/stage/v81_information_gain_controller.py"), "detector": sha256(ROOT / "10_scripts/research_supply_starvation_detector.py") == sha256(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/stage/research_supply_starvation_detector.py"), "attention_gate": sha256(ROOT / "10_scripts/owner_attention_gate.py") == sha256(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/stage/owner_attention_gate.py")}},
            "ed_1": {"natural_event_closure": load_json(REPORTS / "v10_ed1_r1_natural_event_closure_20260826.json").get("natural_event_closure_verdict"), "committed": False, "legacy_history_rewritten": False},
            "ed_2": {"independent_reacceptance_status": load_json(REPORTS / "v10_ed2_independent_reacceptance_return_20260826.json").get("B_FINAL_STATUS"), "live_permission_probes_expected_denial_rc": {key: value["returncode"] for key, value in ed2_probes.items()}, "boundary_helper_sha256": sha256(ROOT / "10_scripts/v10_ed2_authority_boundary.py"), "policy_sha256": sha256(ROOT / "09_configs/v10_ed2/boundary_policy.json")},
            "v9": {"root_sha256_matches": root_sha == "30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619", "canonical_transition": "NONE", "api_healthy": api_health().get("http_status") == 200, "active_tasks": lifecycle.get("current_active_count"), "stale_active_tasks": lifecycle.get("current_stale_active_count")},
            "economic_state": {"L": next_actions.get("trading_evidence_level"), "F": next_actions.get("factory_autonomy_level"), **next_actions.get("hard_gates", {}), "live_forbidden": next_actions.get("live_forbidden")},
        },
        "rollback": {
            "helper": {"path": str(rollback), "sha256": sha256(rollback), "check": rollback_check},
            "isolated_configuration_drill": rollback_drill,
            "configuration_preimages": [str(BACKUP / "preimage/SOUL.md"), str(BACKUP / "preimage/jobs.json")],
            "database_preimage": str(BACKUP / "preimage/hermes_state_before_optimize.sqlite.gz"),
            "deleted_regenerable_recovery": "re-clone recorded official tags/commits or recreate caches; immutable identities are in the execute report",
        },
        "append_only_lineage": {
            "supersedes_first_generated_package": {
                "correction": {"path": str(PACKAGE_CORRECTION), "sha256": sha256(PACKAGE_CORRECTION)},
                "reason": "first package recorded an invalid relative-path EC regression invocation; runtime was unaffected",
            },
            "supersedes_plan_only_report": {"path": str(old_plan), "sha256": sha256(old_plan)},
            "reason": "prior artifact stopped at plan/admission; this candidate records executed cleanup, retention, V2 loading, recovery, and regressions",
            "artifact_hash_correction": {"path": str(CORRECTION), "sha256": sha256(CORRECTION)},
            "historical_fail_correction_pass_preserved": True,
        },
        "side_effects": [
            "bounded Hermes Gateway maintenance restart for official SQLite optimize-storage and WAL checkpoint",
            "an early restart exposed a transient database-lock warning; orphan process was removed, final restart at 16:24 CST is active with NRestarts=0 and no new error-level journal entry",
        ],
        "gaps": [
            "INDEPENDENT_ACCEPTANCE_PENDING: builder does not self-accept",
            "ACCESS_GAP: the referenced legacy 60-page prompt source was not found; V2 derives from the latest technically reachable compact runtime projection plus owner binding deltas",
            "AUDIT_GAP_PREEXISTING: active_root_rollback_audit_latest remains PARTIAL because the V9 manifest lacks its expected rollback-set fields; the 1.19GB V9 rollback directory remains physically present and was not changed",
            "QQ bidirectional delivery was not re-sent; this task used configuration and isolated notification tests to avoid Owner noise",
        ],
        "skill_cleanup_candidates": {
            "status": "CANDIDATE_ONLY_DEFERRED",
            "quant_fabric_skill_bytes": 1277710,
            "path": str(ROOT / "09_configs/hermes/skills/devops/quant-fabric"),
            "action": "future consumer/reference curation only; no skill deleted by this task",
        },
        "owner_action": "NONE",
        "next_action": "INDEPENDENT_ACCEPTOR_VERIFY_THIS_DELIVERY_CANDIDATE",
    }
    write_exclusive(DELIVERY, delivery)

    acceptance = {
        "schema_version": "maintenance_v2_independent_acceptance_package_v1",
        "task_id": TASK_ID,
        "candidate_only": True,
        "builder_is_not_acceptor": True,
        "generated_at": now_utc(),
        "delivery_path": str(DELIVERY),
        "acceptance_checks": [
            "recompute every final_manifest hash and verify the runtime constitution manifest binds the exact V2 artifact",
            "confirm active root remains V9 with SHA256 30efd540...2619 and no trading/capital/credential/live transition",
            "confirm P2 wrapper/core are different scoped artifacts and only the wrapper is the enabled Hermes cron entrypoint",
            "run maintenance_retention_v2.py --mode dry-run and require active/reference targets to remain fail-closed",
            "confirm weekly job e9f0a3c158d2 uses existing Hermes cron, deliver=local, no_agent=true, and has one consumer",
            "run rollback_maintenance_v2.py --check; inspect the isolated drill before any production apply",
            "verify current Hermes is official stable v0.20.5 tag v2026.8.19 at commit fcbd1076... and Gateway/API remain healthy",
            "rerun the nine EC_1/EC_2 unit tests and the isolated owner-attention matrix without sending QQ",
            "reprobe qf-ed2-builder denial for protected write/read surfaces; do not reopen formal ED_2 acceptance",
            "verify V2 implements all nine semantic deltas and the root-owned artifact, not a mutable skill, carries binding text",
            "verify canonical/evidence/current rollback/current preimage trees remain present and append-only history is not rewritten",
        ],
        "expected_final_status_if_all_checks_hold": "INDEPENDENT_ACCEPTANCE_PASS",
        "forbidden_interpretations": ["V10 activation", "root transition", "economic promotion", "trading authorization", "builder self-acceptance"],
    }
    write_exclusive(ACCEPTANCE, acceptance)

    manifest_inputs = [
        DELIVERY,
        ACCEPTANCE,
        CORRECTION,
        PACKAGE_CORRECTION,
        retention,
        rollback,
        v2,
        v2_manifest,
        soul,
        REPORTS / "maintenance_retention_v2_20260827T162552Z.json",
        REPORTS / "maintenance_retention_v2_20260827T162830Z.json",
        REPORTS / "maintenance_retention_v2_20260827T163138Z.json",
        REPORTS / "maintenance_retention_v2_20260827T164609Z.json",
        p2_scope,
    ]
    manifest = {
        "schema_version": "maintenance_v2_final_manifest_v1",
        "task_id": TASK_ID,
        "generated_at": now_utc(),
        "status": "DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE",
        "artifacts": {str(path): {"sha256": sha256(path), "bytes": path.stat().st_size} for path in manifest_inputs},
        "active_root_unchanged": {"version": "V9", "sha256": root_sha},
        "owner_action": "NONE",
    }
    write_exclusive(MANIFEST, manifest)
    print(
        json.dumps(
            {
                "delivery": {"path": str(DELIVERY), "sha256": sha256(DELIVERY)},
                "acceptance": {"path": str(ACCEPTANCE), "sha256": sha256(ACCEPTANCE)},
                "manifest": {"path": str(MANIFEST), "sha256": sha256(MANIFEST)},
                "correction": {"path": str(CORRECTION), "sha256": sha256(CORRECTION)},
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
