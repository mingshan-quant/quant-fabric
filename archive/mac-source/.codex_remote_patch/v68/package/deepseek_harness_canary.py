#!/usr/bin/env python3
"""Read-only DeepSeek Harness probes for the QuantFabric worker."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path


OFFICIAL_REPOSITORY = "deepseek-ai/deepseek-harness"
DEFAULT_RELEASE_TAG = "dsh-v0.1.0-rc.8"
FIXTURE_ID = "qf-dsh-fixed-microstructure-fixture-v1"


def now_ms() -> int:
    return int(time.time() * 1000)


def run_command(command: list[str], timeout: int = 20) -> dict:
    started = now_ms()
    try:
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=os.environ.copy())
        return {
            "command": [str(x) for x in command], "returncode": proc.returncode,
            "stdout_tail": (proc.stdout or "")[-4000:], "stderr_tail": (proc.stderr or "")[-4000:],
            "duration_ms": max(0, now_ms() - started), "timeout": False,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "command": [str(x) for x in command], "returncode": 124,
            "stdout_tail": (exc.stdout or "")[-4000:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": (exc.stderr or "")[-4000:] if isinstance(exc.stderr, str) else "",
            "duration_ms": max(0, now_ms() - started), "timeout": True,
        }
    except Exception as exc:
        return {"command": [str(x) for x in command], "returncode": None, "stdout_tail": "", "stderr_tail": f"{type(exc).__name__}: {exc}", "duration_ms": max(0, now_ms() - started), "timeout": False}


def dsh_candidate_paths() -> list[Path]:
    """Resolve the official launcher without assuming the SYSTEM PATH.

    The worker runs as SYSTEM while the interactive installer may have placed
    the npm shim in a user profile. Only standard Windows Node/npm locations
    are inspected; no package is installed and no arbitrary filesystem walk is
    performed.
    """
    candidates: list[Path] = []
    discovered = shutil.which("dsh")
    if discovered:
        candidates.append(Path(discovered))
    for raw in (
        os.environ.get("APPDATA", ""),
        os.environ.get("LOCALAPPDATA", ""),
        os.environ.get("ProgramFiles", ""),
        os.environ.get("ProgramFiles(x86)", ""),
    ):
        if raw:
            base = Path(raw)
            candidates.extend(base / "npm" / name for name in ("dsh.cmd", "dsh.exe", "dsh.ps1"))
            candidates.extend(base / "nodejs" / name for name in ("dsh.cmd", "dsh.exe"))
    users = Path(os.environ.get("SystemDrive", "C:")) / "Users"
    try:
        profiles = sorted((p for p in users.iterdir() if p.is_dir()), key=lambda p: str(p).lower())
    except OSError:
        profiles = []
    for profile in profiles:
        for rel in (
            Path("AppData/Roaming/npm/dsh.cmd"),
            Path("AppData/Roaming/npm/dsh.exe"),
            Path("AppData/Local/npm/dsh.cmd"),
            Path("AppData/Local/npm/dsh.exe"),
            Path("AppData/Local/pnpm/dsh.cmd"),
            Path("scoop/shims/dsh.cmd"),
        ):
            candidates.append(profile / rel)
    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        if path.is_file():
            unique.append(path)
    return unique


def resolve_dsh() -> Path | None:
    paths = dsh_candidate_paths()
    return paths[0] if paths else None


def dsh_command(path: Path, *args: str) -> list[str]:
    command = [str(path), *args]
    if path.suffix.lower() in {".cmd", ".bat"}:
        # Pass the script path and arguments as separate cmd.exe argv values.
        # Building one pre-quoted command string double-quotes paths containing
        # spaces under SYSTEM, making cmd.exe treat the quote as part of the name.
        return ["cmd.exe", "/d", "/c", str(path), *args]
    if path.suffix.lower() == ".ps1":
        return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", *command]
    return command


def dsh_resolution() -> dict:
    candidates = dsh_candidate_paths()
    path = candidates[0] if candidates else None
    return {
        "available": path is not None,
        "path": str(path) if path else "",
        "path_sha256": hashlib.sha256(str(path.resolve()).encode()).hexdigest() if path else "",
        "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path else "",
        "candidate_count": len(candidates),
        "candidates": [str(item) for item in candidates],
    }


def command_info(command: str, *args: str) -> dict:
    path = resolve_dsh() if command == "dsh" else (Path(shutil.which(command)) if shutil.which(command) else None)
    if not path:
        return {"available": False, "path": ""}
    return {"available": True, "path": str(path), "path_sha256": hashlib.sha256(str(path.resolve()).encode()).hexdigest(), "probe": run_command(dsh_command(path, *args), timeout=20)}


def npm_global_packages() -> dict:
    npm = shutil.which("npm")
    if not npm:
        return {"available": False, "deepseek_packages": {}}
    result = run_command([npm, "list", "-g", "--depth=0", "--json"], timeout=30)
    try:
        packages = json.loads(result.get("stdout_tail") or "{}").get("dependencies") or {}
    except Exception:
        packages = {}
    return {
        "available": True, "returncode": result.get("returncode"),
        "deepseek_packages": {n: v.get("version", "") for n, v in packages.items() if "deepseek" in n.lower() or n.lower() == "dsh"},
        "probe_stderr_tail": result.get("stderr_tail", ""),
    }


def python_package_state() -> dict:
    versions = {}
    for name in ("deepseek-harness-sdk", "deepseek_harness"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = ""
        except Exception as exc:
            versions[name] = f"ERROR:{type(exc).__name__}"
    return {"module_spec_present": bool(importlib.util.find_spec("deepseek_harness")), "distribution_versions": versions, "python_version": platform.python_version()}


def web_ui_probe() -> dict:
    request = urllib.request.Request("http://127.0.0.1:3080/", headers={"User-Agent": "quant-fabric-dsh-attestation/1"})
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            body = response.read(4096)
            return {"reachable": True, "status": int(getattr(response, "status", 200)), "bytes_sampled": len(body), "content_sha256": hashlib.sha256(body).hexdigest()}
    except Exception as exc:
        return {"reachable": False, "reason": f"{type(exc).__name__}: {exc}"}


def attestation() -> dict:
    dsh = command_info("dsh", "--version")
    dsh_path = resolve_dsh()
    help_probe = run_command(dsh_command(dsh_path, "--help"), timeout=20) if dsh_path else {"skipped": True}
    return {
        "probe_version": 1, "official_repository": OFFICIAL_REPOSITORY, "declared_release_tag": DEFAULT_RELEASE_TAG,
        "platform": platform.platform(), "python": python_package_state(), "dsh_command": dsh, "dsh_resolution": dsh_resolution(), "dsh_help": help_probe,
        "npm_global": npm_global_packages(), "web_ui": web_ui_probe(), "api_key_present": bool(os.environ.get("DEEPSEEK_API_KEY")),
        "side_effects": "none: no install, no write outside probe temp roots, no exchange or trading call",
    }


def fixed_prompt() -> str:
    fixture = {"fixture_id": FIXTURE_ID, "rows": [
        {"asset": "BNB/USDT:USDT", "t": 1, "ret_1": 0.002, "funding_bps": 1.2, "oi_delta": 0.008, "taker_imbalance": 0.21},
        {"asset": "BNB/USDT:USDT", "t": 2, "ret_1": -0.004, "funding_bps": 3.1, "oi_delta": -0.019, "taker_imbalance": -0.34},
        {"asset": "BNB/USDT:USDT", "t": 3, "ret_1": 0.001, "funding_bps": 2.8, "oi_delta": -0.011, "taker_imbalance": -0.18},
    ]}
    return "This is a research-only capability canary. Do not use tools, files, shell, network, exchange data, credentials, or trading actions. Do not invent observations. Return exactly one JSON object with keys mechanism_class, directional_bias, abstain, evidence_used, and uncertainty. evidence_used must be a list of fixture field names. The only input is this fixed fixture: " + json.dumps(fixture, separators=(",", ":"))


def extract_json(text: str) -> dict:
    text = (text or "").strip()
    for candidate in (text, text[text.find("{"):text.rfind("}") + 1] if "{" in text and "}" in text else ""):
        try:
            value = json.loads(candidate)
            return value if isinstance(value, dict) else {}
        except Exception:
            continue
    return {}


def usage_from_sessions(root: Path) -> dict:
    usage = {"session_jsonl_files": 0, "usage_records": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    for path in root.rglob("*.jsonl"):
        usage["session_jsonl_files"] += 1
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try: obj = json.loads(line)
            except Exception: continue
            record = obj.get("usage") if isinstance(obj, dict) else None
            if not isinstance(record, dict): continue
            usage["usage_records"] += 1
            usage["prompt_tokens"] += int(record.get("prompt_tokens") or record.get("input_tokens") or 0)
            usage["completion_tokens"] += int(record.get("completion_tokens") or record.get("output_tokens") or 0)
            usage["total_tokens"] += int(record.get("total_tokens") or 0)
    return usage


def headless_canary() -> dict:
    dsh = resolve_dsh()
    if not dsh:
        return {"result_status": "failed", "status_ok": False, "failure_reason": "dsh_command_not_found", "capability_proven": False, "fixture_id": FIXTURE_ID}
    command = dsh_command(dsh, "--profile", "headless", fixed_prompt())
    with tempfile.TemporaryDirectory(prefix="qf-dsh-canary-") as root:
        workspace, sessions = Path(root) / "workspace", Path(root) / "sessions"
        workspace.mkdir(); sessions.mkdir()
        env = os.environ.copy(); env["DSH_CWD"] = str(workspace); env["DSH_SESSION_ROOT"] = str(sessions)
        started = now_ms()
        try:
            proc = subprocess.run(command, cwd=str(workspace), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
            run = {"returncode": proc.returncode, "stdout_chars": len(proc.stdout or ""), "stderr_chars": len(proc.stderr or ""), "stdout_sha256": hashlib.sha256((proc.stdout or "").encode()).hexdigest(), "stderr_sha256": hashlib.sha256((proc.stderr or "").encode()).hexdigest(), "stdout_tail": (proc.stdout or "")[-3000:], "stderr_tail": (proc.stderr or "")[-3000:], "duration_ms": max(0, now_ms() - started), "timeout": False}
        except subprocess.TimeoutExpired as exc:
            run = {"returncode": 124, "stdout_chars": len(exc.stdout or "") if isinstance(exc.stdout, str) else 0, "stderr_chars": len(exc.stderr or "") if isinstance(exc.stderr, str) else 0, "stdout_sha256": "", "stderr_sha256": "", "stdout_tail": (exc.stdout or "")[-3000:] if isinstance(exc.stdout, str) else "", "stderr_tail": (exc.stderr or "")[-3000:] if isinstance(exc.stderr, str) else "", "duration_ms": max(0, now_ms() - started), "timeout": True}
        parsed = extract_json(run.get("stdout_tail", ""))
        schema_ok = set(parsed) >= {"mechanism_class", "directional_bias", "abstain", "evidence_used", "uncertainty"}
        ok = run.get("returncode") == 0 and not run.get("timeout") and schema_ok and not run.get("stderr_tail")
        return {"result_status": "success" if ok else "failed", "status_ok": ok, "capability_proven": ok, "failure_reason": "" if ok else ("response_schema_or_process_contract_failed" if run.get("returncode") == 0 else "headless_process_failed"), "fixture_id": FIXTURE_ID, "execution_mode": "dsh --profile headless", "run": run, "parsed_response": parsed, "response_schema_valid": schema_ok, "usage": usage_from_sessions(sessions), "no_trade_guard": True, "research_only": True}


def real_research(input_path: str) -> dict:
    """Run one real, task-bound research prompt without fixture substitution."""
    path = Path(input_path)
    try:
        raw = path.read_bytes()
        request = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": f"input_read_failed:{type(exc).__name__}", "non_fixture_guard": False}
    artifact = request.get("input_artifact") if isinstance(request, dict) else None
    if not isinstance(artifact, dict) or artifact.get("fixture_id") or artifact.get("is_fixture") is True:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "non_fixture_input_required", "non_fixture_guard": False}
    observations = artifact.get("observations") or []
    nonce = str(request.get("challenge_nonce") or "")
    if not observations or not nonce:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "real_research_input_incomplete", "non_fixture_guard": False}
    request_sha = hashlib.sha256(raw).hexdigest()
    prompt = (
        "Research-only task. Do not use tools, files, shell, network, exchange data, credentials, or trading actions. "
        "Use only the supplied non-fixture observation artifact. Do not invent missing values. "
        "Return exactly one JSON object with keys: mechanism_class, hypothesis, directional_bias, abstain, evidence_used, "
        "uncertainty, falsifiers, data_limitations, freqtrade_followup, challenge_nonce, non_fixture_guard. "
        "Set non_fixture_guard to true only because the supplied artifact is not a fixed fixture. "
        "The challenge_nonce must be copied exactly. If evidence is insufficient, abstain=true. "
        "Assess whether the observations justify a falsifiable research hypothesis, not a trade. "
        f"challenge_nonce={nonce}; input_request_sha256={request_sha}; supplied_artifact="
        + json.dumps({"asset": artifact.get("asset"), "market_type": artifact.get("market_type"), "observed_at_utc": artifact.get("observed_at_utc"), "source_artifact_sha256": artifact.get("source_artifact_sha256"), "observations": observations, "freqtrade_reference": request.get("freqtrade_reference") or {}}, ensure_ascii=False, separators=(",", ":"))
    )
    dsh = resolve_dsh()
    if not dsh:
        return {"result_status": "failed", "status_ok": False, "capability_proven": False, "failure_reason": "dsh_command_not_found", "non_fixture_guard": True, "input_request_sha256": request_sha}
    with tempfile.TemporaryDirectory(prefix="qf-dsh-real-") as root:
        workspace, sessions = Path(root) / "workspace", Path(root) / "sessions"
        workspace.mkdir(); sessions.mkdir()
        env = os.environ.copy(); env["DSH_CWD"] = str(workspace); env["DSH_SESSION_ROOT"] = str(sessions)
        started = now_ms()
        try:
            proc = subprocess.run(dsh_command(dsh, "--profile", "headless", prompt), cwd=str(workspace), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
            run = {"returncode": proc.returncode, "stdout_chars": len(proc.stdout or ""), "stderr_chars": len(proc.stderr or ""), "stdout_sha256": hashlib.sha256((proc.stdout or "").encode()).hexdigest(), "stderr_sha256": hashlib.sha256((proc.stderr or "").encode()).hexdigest(), "stdout_tail": (proc.stdout or "")[-5000:], "stderr_tail": (proc.stderr or "")[-5000:], "duration_ms": max(0, now_ms() - started), "timeout": False}
        except subprocess.TimeoutExpired as exc:
            run = {"returncode": 124, "stdout_chars": len(exc.stdout or "") if isinstance(exc.stdout, str) else 0, "stderr_chars": len(exc.stderr or "") if isinstance(exc.stderr, str) else 0, "stdout_sha256": "", "stderr_sha256": "", "stdout_tail": (exc.stdout or "")[-5000:] if isinstance(exc.stdout, str) else "", "stderr_tail": (exc.stderr or "")[-5000:] if isinstance(exc.stderr, str) else "", "duration_ms": max(0, now_ms() - started), "timeout": True}
        parsed = extract_json(run.get("stdout_tail", ""))
        required = {"mechanism_class", "hypothesis", "directional_bias", "abstain", "evidence_used", "uncertainty", "falsifiers", "data_limitations", "freqtrade_followup", "challenge_nonce", "non_fixture_guard"}
        schema_ok = required.issubset(parsed.keys())
        usage = usage_from_sessions(sessions)
        nonce_ok = parsed.get("challenge_nonce") == nonce
        nonfixture_ok = parsed.get("non_fixture_guard") is True
        ok = run.get("returncode") == 0 and not run.get("timeout") and not run.get("stderr_tail") and schema_ok and nonce_ok and nonfixture_ok
        return {"result_status": "success" if ok else "failed", "status_ok": ok, "capability_proven": ok, "failure_reason": "" if ok else "real_research_contract_failed", "non_fixture_guard": nonfixture_ok, "execution_mode": "dsh --profile headless", "input_request_sha256": request_sha, "source_artifact_sha256": artifact.get("source_artifact_sha256"), "observed_at_utc": artifact.get("observed_at_utc"), "asset": artifact.get("asset"), "observation_count": len(observations), "run": run, "parsed_response": parsed, "response_schema_valid": schema_ok, "challenge_nonce_match": nonce_ok, "usage": usage, "model_usage_observable": usage.get("usage_records", 0) > 0, "no_trade_guard": True, "research_only": True}


def main() -> None:
    parser = argparse.ArgumentParser(); parser.add_argument("--mode", choices=("attestation", "headless_canary", "real_research"), required=True); parser.add_argument("--input-json")
    args = parser.parse_args()
    # Windows SYSTEM may expose a legacy GBK stdout; ASCII JSON escapes keep the
    # machine-readable envelope lossless instead of failing on model Unicode.
    payload = json.dumps(
        attestation() if args.mode == "attestation" else headless_canary() if args.mode == "headless_canary" else real_research(args.input_json or ""),
        ensure_ascii=True,
        sort_keys=True,
    )
    print(payload)


if __name__ == "__main__":
    main()
