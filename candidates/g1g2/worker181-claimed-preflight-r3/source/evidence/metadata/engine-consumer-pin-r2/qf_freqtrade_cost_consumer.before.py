"""Versioned original-source consumption and explicit native CLI producer hooks.

Authority is supplied by authenticated custody, NEVER decoded from a task or
from this capsule. Byte equality is not authentication or economic admission.
Import has no execution side effects. Explicit producer calls reuse the existing
bounded provider and uploader; pure Worker/Hub recovery never launches a child.
No scheduler, downloader or resource grant lives here.
"""
from dataclasses import asdict, dataclass
import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import threading
import time
from types import ModuleType
import zipfile

import qf_research_cashflow as legacy
import qf_native_execution_artifact as artifact

SCHEMA = "native_execution_source_capsule_v2"
OBSERVATION = "freqtrade_native_loaded_source_observation_v2"
LEGACY_SHA = "bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b"
PROVIDERS = {
    "qf_native_cashflow_v2.py": "bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603",
    "qf_native_execution_contract.py": "bb584ea7505a29cb6429768f7f41c285b841c94c9f97cc49beeee5d16cbd558b",
}
PROFILE = {
    "freqtrade_version": "2026.9", "source_commit": "1f394eaebc2f46a83d26971388628707802f8602",
    "trade_model_sha256": "0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6",
    "exchange_sha256": "d37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb",
    "backtesting_sha256": "1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1",
    "freqtradebot_sha256": "74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294",
}
SOURCE_FILES = {
    "trade_model_sha256": "freqtrade/persistence/trade_model.py",
    "exchange_sha256": "freqtrade/exchange/exchange.py",
    "backtesting_sha256": "freqtrade/optimize/backtesting.py",
    "freqtradebot_sha256": "freqtrade/freqtradebot.py",
}
EXECUTION = dict(PROFILE, schema="qf_native_execution_contract_v3", cashflow_schema="cashflow_evidence_v2")
CANDIDATE = PureWindowsPath(r"D:\quant-fabric\freqtrade-candidates\2026.9-e31076b6e307a26c14a7-onsite-001")
SOURCE_ROOT, PREFIX = CANDIDATE / "repo", CANDIDATE / ".venv"
LOCK = threading.RLock()
_LOADED_PROVIDERS = {}
MAX_CAPSULE = 40 * 1024 ** 2
PARTS = {"native.zip": artifact.ARCHIVE_LIMIT, "metadata.json": artifact.META_LIMIT,
         "runtime_audit.json": artifact.AUDIT_LIMIT, "observation.json": 65536,
         "request.json": 256 * 1024, "summary.json": 4 * 1024 ** 2, "binding.json": 16384,
         **{"source/" + path: 2 * 1024 ** 2 for path in SOURCE_FILES.values()}}


class CostSourceError(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise CostSourceError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return legacy.canonical_bytes(value, MAX_CAPSULE)


def decode(raw):
    value = json.loads(raw, object_pairs_hook=legacy._unique_object, parse_constant=legacy._invalid_constant)
    legacy._validate_tree(value)
    need(type(value) is dict, "object_required")
    return value


def requested(params):
    c = params.get("cashflow_evidence_contract") or {}
    native = params.get("native_execution_contract") or {}
    return (params.get("freqtrade_version") == "2026.9" or
            isinstance(c, dict) and (c.get("schema") == "cashflow_evidence_v2" or
                                     c.get("freqtrade_version") == "2026.9") or
            isinstance(native, dict) and native.get("schema") == "qf_native_execution_contract_v3")


def validate_request(params):
    need(requested(params) and params.get("require_trade_cashflows") is True and
         params.get("freqtrade_version") == "2026.9", "explicit_v2_request_required")
    need(params.get("native_execution_contract") == EXECUTION, "exact_native_v3_contract_required")
    cash, _ = providers()
    cash._contract(params)  # Original Cloud validator; no defaults or request mutation.


def unknown(code):
    return {"schema": "cashflow_evidence_v2", "status": "UNKNOWN", "valid": False,
            "complete": False, "totals": None, "trades": [], "transactions": [],
            "errors": [{"code": code}], "financial_status": "HELD",
            "formal_acceptance": False, "runtime_authorization": False}


def execution_held():
    return {"status_ok": False, "result_status": "failed", "preflight_blocked": True,
            "failure_reason": "native_cost_producer_preparation_unproven",
            "missing_inputs": ["same_task_loaded_source_observation", "original_cli_archive_metadata_strategy",
                               "original_summary_and_execution_window", "authenticated_original_source_receipt"],
            "engine_started": False, "economic_outcome": False, "external_fetch_allowed": False,
            "financial_status": "HELD", "structured_backtest_result": {
                "trade_cashflow_evidence": unknown("same_task_original_sources_required")},
            "promotion_decision": {"promote_candidate": False, "dry_run_candidate": False,
                                   "live_small_candidate": False}}


def plain_read(path, limit):
    path = Path(path)
    for p in (path, *path.parents):
        info = p.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400)
             and (not stat.S_ISREG(info.st_mode) or info.st_nlink == 1), "source_link_forbidden")
    return artifact.read_bounded(path, limit, "cost_source")


def providers():
    """Fixed additive namespace; never replace the deployed legacy contract module."""
    root = Path(__file__).resolve().parent / "freqtrade-cost-v2"
    need(sha(plain_read(Path(legacy.__file__), 256 * 1024)) == LEGACY_SHA, "legacy_arithmetic_drift")
    result = []
    with LOCK:
        for filename, name in (("qf_native_cashflow_v2.py", "qf_native_cashflow_v2"),
                               ("qf_native_execution_contract.py", "qf_main_native_cost_v3")):
            path = root / filename
            raw = plain_read(path, 256 * 1024)
            need(sha(raw) == PROVIDERS[filename], "cost_provider_drift")
            module = sys.modules.get(name)
            if module is None:
                module = ModuleType(name)
                module.__file__ = str(path)
                exec(compile(raw, str(path), "exec"), module.__dict__)
                sys.modules[name] = module
                _LOADED_PROVIDERS[name] = module
            need(_LOADED_PROVIDERS.get(name) is module and
                 getattr(module, "__file__", None) == str(path), "cost_provider_namespace_conflict")
            result.append(module)
    return tuple(result)


@dataclass(frozen=True)
class CaptureContext:
    """Authenticated same-command context, available BEFORE artifacts exist."""
    task_id: str
    claim_id: str
    worker_generation: str
    worker_source_sha256: str
    package_sha256: str
    workspace: str
    window: tuple


@dataclass(frozen=True)
class SourceAuthority(CaptureContext):
    archive_basename: str
    archive_sha256: str
    request_sha256: str
    summary_sha256: str
    observation_sha256: str


def context_fields(authority):
    need(type(authority) in (CaptureContext, SourceAuthority), "external_source_authority_required")
    value = asdict(authority)
    for key in ("task_id", "claim_id", "worker_generation"):
        need(type(value[key]) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", value[key]), "source_claim_identity")
    for key in ("worker_source_sha256", "package_sha256"):
        need(type(value[key]) is str and re.fullmatch(r"[0-9a-f]{64}", value[key]), "source_hash_identity")
    workspace = PureWindowsPath(authority.workspace)
    need(workspace.is_absolute() and PureWindowsPath(r"D:\quant-fabric") in workspace.parents
         and ".." not in workspace.parts, "source_workspace_identity")
    need(type(authority.window) is tuple and len(authority.window) == 2 and
         all(type(v) is int and v > 0 for v in authority.window) and
         authority.window[0] <= authority.window[1], "source_execution_window")
    value["window"] = list(authority.window)
    return value


def authority_fields(authority):
    need(type(authority) is SourceAuthority, "external_source_authority_required")
    value = context_fields(authority)
    for key in ("archive_sha256", "request_sha256", "summary_sha256", "observation_sha256"):
        need(type(value[key]) is str and re.fullmatch(r"[0-9a-f]{64}", value[key]), "source_hash_identity")
    need(type(authority.archive_basename) is str and
         re.fullmatch(r"[A-Za-z0-9_.-]{1,200}\.zip", authority.archive_basename), "source_archive_name")
    return value


def capture_loaded_runtime(authority):
    """Same CLI process hook ONLY. Never imports/starts Freqtrade or reads task paths.

    A Worker process with no engine modules returns no fabricated observation.
    The trusted producer must persist returned bytes and bind their receipt/hash.
    """
    binding = context_fields(authority)
    need(PureWindowsPath(str(Path.cwd())) == PureWindowsPath(authority.workspace),
         "same_cli_workspace_mismatch")
    need(PureWindowsPath(sys.executable) == PREFIX / "Scripts/python.exe" and
         PureWindowsPath(sys.prefix) == PREFIX, "same_cli_runtime_not_loaded")
    module = sys.modules.get("freqtrade")
    need(module is not None and getattr(module, "__version__", None) == "2026.9" and
         PureWindowsPath(str(getattr(module, "__file__", ""))) == SOURCE_ROOT / "freqtrade/__init__.py",
         "same_cli_runtime_not_loaded")
    sources, loaded = {}, {}
    for key, relative in SOURCE_FILES.items():
        raw = plain_read(Path(str(SOURCE_ROOT / relative)), PARTS["source/" + relative])
        need(sha(raw) == PROFILE[key], "observed_source_drift")
        sources[relative] = raw
        name = relative[:-3].replace("/", ".")
        item = sys.modules.get(name)
        if key != "freqtradebot_sha256":
            need(item is not None and PureWindowsPath(str(getattr(item, "__file__", ""))) ==
                 SOURCE_ROOT / relative, "same_cli_module_not_loaded")
            loaded[name] = str(SOURCE_ROOT / relative)
    now = int(time.time())
    need(authority.window[0] <= now <= authority.window[1], "observation_outside_command_window")
    observed = {"schema": OBSERVATION, "producer": "same_cli_loaded_modules_and_source_bytes",
                "task_id": binding["task_id"], "claim_id": binding["claim_id"],
                "worker_generation": binding["worker_generation"], "workspace": binding["workspace"],
                "worker_source_sha256": binding["worker_source_sha256"],
                "package_sha256": binding["package_sha256"],
                "observed_at": now, "runtime_identity": dict(PROFILE), "loaded_modules": loaded,
                "python": str(PREFIX / "Scripts/python.exe"), "prefix": str(PREFIX),
                "source_root": str(SOURCE_ROOT), "source_commit_basis": "fixed_source_pins_not_task_value"}
    return canonical(observed), sources


@dataclass(frozen=True)
class BoundRuntime:
    authority: SourceAuthority
    observation_sha256: str
    identity: tuple


def bind_runtime(observation_raw, sources, authority):
    binding = authority_fields(authority)
    need(type(observation_raw) is bytes and 0 < len(observation_raw) <= 65536 and
         sha(observation_raw) == authority.observation_sha256, "observation_receipt_identity")
    obs = decode(observation_raw)
    need(obs.get("schema") == OBSERVATION and
         obs.get("producer") == "same_cli_loaded_modules_and_source_bytes" and
         obs.get("source_commit_basis") == "fixed_source_pins_not_task_value", "runtime_observation_schema")
    need(all(obs.get(k) == binding[k] for k in ("task_id", "claim_id", "worker_generation", "workspace",
                                               "worker_source_sha256", "package_sha256")),
         "runtime_observation_claim")
    need(type(obs.get("observed_at")) is int and authority.window[0] <= obs["observed_at"] <= authority.window[1],
         "runtime_observation_window")
    need(obs.get("runtime_identity") == PROFILE and obs.get("source_root") == str(SOURCE_ROOT) and
         obs.get("prefix") == str(PREFIX) and obs.get("python") == str(PREFIX / "Scripts/python.exe"),
         "runtime_observation_identity")
    need(set(sources) == set(SOURCE_FILES.values()) and all(type(v) is bytes for v in sources.values()),
         "observed_source_inventory")
    loaded = {}
    for key, name in SOURCE_FILES.items():
        need(0 < len(sources[name]) <= PARTS["source/" + name] and sha(sources[name]) == PROFILE[key],
             "observed_source_drift")
        if key != "freqtradebot_sha256":
            loaded[name[:-3].replace("/", ".")] = str(SOURCE_ROOT / name)
    need(obs.get("loaded_modules") == loaded, "runtime_loaded_origins")
    return BoundRuntime(authority, sha(observation_raw), tuple(sorted(obs["runtime_identity"].items())))


def dispatch_cashflow(export, strategy, params, *, runtime=None):
    if not requested(params):
        return legacy.build_cashflow_evidence(export, strategy, params)
    if type(runtime) is not BoundRuntime:
        return unknown("same_task_runtime_observation_missing")
    try:
        authority_fields(runtime.authority)
        need(runtime.identity == tuple(sorted(PROFILE.items())) and
             runtime.observation_sha256 == runtime.authority.observation_sha256 and
             sha(canonical(params)) == runtime.authority.request_sha256, "runtime_request_binding")
        validate_request(params)
        cash, _ = providers()
        return cash.build_cashflow_evidence_v2(export, strategy, params,
            runtime_version=dict(runtime.identity)["freqtrade_version"], runtime_identity=dict(runtime.identity))
    except (ValueError, KeyError, TypeError, OSError):
        return unknown("cost_contract_or_provider_unavailable")


def make_capsule_v2(snapshot, audit_raw, observation_raw, sources, request_raw, summary_raw, *, authority):
    binding = authority_fields(authority)
    need(sha(snapshot["archive"]) == authority.archive_sha256 and snapshot["basename"] == authority.archive_basename
         and sha(request_raw) == authority.request_sha256 and sha(summary_raw) == authority.summary_sha256,
         "original_source_binding")
    params = decode(request_raw)
    need(canonical(params) == request_raw, "versioned_request_canonical_bytes_required")
    validate_request(params)
    bind_runtime(observation_raw, sources, authority)
    # Preserve the strict legacy audit field scope; the new identity has its own member.
    artifact.make_capsule(snapshot, audit_raw, authority.window)
    parts = {"native.zip": snapshot["archive"], "metadata.json": snapshot["metadata"],
             "runtime_audit.json": audit_raw, "observation.json": observation_raw,
             "request.json": request_raw, "summary.json": summary_raw,
             **{"source/" + k: v for k, v in sources.items()}}
    parts["binding.json"] = canonical({"schema": SCHEMA, "authority": binding,
        "files": {k: {"sha256": sha(v), "size_bytes": len(v)} for k, v in parts.items()}})
    need(set(parts) == set(PARTS) and all(type(v) is bytes and 0 < len(v) <= PARTS[k] for k, v in parts.items())
         and sum(map(len, parts.values())) <= MAX_CAPSULE - 65536, "capsule_bound")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, raw in sorted(parts.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 10, 8, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, raw)
    return output.getvalue()


def recompute_v2(raw, *, authority, receipt):
    """Same pure entry for Worker/Hub/recovery; caller authenticates authority+ACK."""
    held = {"schema": "native_cost_source_consumption_v2", "status": "UNKNOWN", "conformant": False,
            "financial_status": "HELD", "formal_acceptance": False, "runtime_authorization": False,
            "engine_started": False, "economic_rerun": False}
    try:
        expected = authority_fields(authority)
        need(type(raw) is bytes and 0 < len(raw) <= MAX_CAPSULE, "capsule_bound")
        need(type(receipt) is dict and receipt.get("status") == "stored" and
             type(receipt.get("file_id")) is str and receipt["file_id"].strip() and
             receipt["file_id"] != "duplicate_local" and receipt.get("evidence_id") != "duplicate_local" and
             type(receipt.get("size_bytes")) is int and receipt["size_bytes"] == len(raw) and
             receipt.get("content_sha256") == sha(raw), "original_capsule_stored_receipt_required")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            need(len(infos) == len(PARTS) and {v.filename for v in infos} == set(PARTS), "capsule_inventory")
            need(sum(v.file_size for v in infos) <= MAX_CAPSULE - 65536, "capsule_expanded_bound")
            parts = {}
            for info in infos:
                need(not stat.S_ISLNK(info.external_attr >> 16) and 0 < info.file_size <= PARTS[info.filename],
                     "capsule_member_bound")
                with archive.open(info) as stream:
                    parts[info.filename] = stream.read(PARTS[info.filename] + 1)
                need(len(parts[info.filename]) == info.file_size, "capsule_member_size")
        binding = decode(parts.pop("binding.json"))
        need(binding == {"schema": SCHEMA, "authority": expected,
            "files": {k: {"sha256": sha(v), "size_bytes": len(v)} for k, v in parts.items()}}, "capsule_identity")
        need(sha(parts["native.zip"]) == authority.archive_sha256 and
             sha(parts["request.json"]) == authority.request_sha256 and
             sha(parts["summary.json"]) == authority.summary_sha256, "original_source_binding")
        params, summary = decode(parts["request.json"]), decode(parts["summary.json"])
        need(canonical(params) == parts["request.json"], "versioned_request_canonical_bytes_required")
        validate_request(params)
        runtime = bind_runtime(parts["observation.json"],
            {name: parts["source/" + name] for name in SOURCE_FILES.values()}, authority)
        stats, embedded = artifact.archive_parts(parts["native.zip"], authority.archive_basename, params["strategy_class"])
        audit = artifact.json_object(parts["runtime_audit.json"])
        need(set(audit) <= artifact.AUDIT_KEYS and audit.get("schema_version") ==
             "freqtrade_offline_metadata_runtime_audit_v1", "legacy_audit_scope")
        contract = params.get("deterministic_validator_metadata") or {}
        need(audit.get("status") == "installed" and audit.get("freqtrade_version") == "2026.9" and
             contract.get("freqtrade_version_expected") == "2026.9" and
             all(type(audit.get(k)) is str and re.fullmatch(r"[0-9a-f]{64}", audit[k])
                 for k in ("bundle_sha256", "contract_sha256")) and
             audit.get("bundle_sha256") == contract.get("bundle_sha256") and
             audit.get("contract_sha256") == contract.get("execution_contract_sha256") and
             audit.get("network_block") == "ccxt_sync_and_async_fetch_for_binanceusdm", "metadata_audit_binding")
        installed = artifact.datetime.fromisoformat(audit["installed_at"].replace("Z", "+00:00"))
        need(installed.tzinfo is not None and authority.window[0] <= installed.timestamp() <= authority.window[1],
             "metadata_audit_window")
        _, native = providers()
        report = native.check_execution_v3(legacy.load_export_bytes(stats), artifact.json_object(parts["metadata.json"]),
            params, params["strategy_class"], embedded, dict(runtime.identity)["freqtrade_version"],
            execution_contract=params["native_execution_contract"], runtime_identity=dict(runtime.identity),
            summary=summary, expected_run_seconds=authority.window)
        cash = report["cashflow"]
        good = (len(report["checks"]) == 8 and all(v.get("quality") == "MATCH" for v in report["checks"].values()) and
                cash.get("status") == "VALID" and cash.get("valid") is True and cash.get("complete") is True)
        return dict(held, status="MATCH" if good else "MISMATCH", conformant=good, report=report,
                    source_authority=expected, capsule_sha256=sha(raw), source_receipt=receipt)
    except CostSourceError as exc:
        return dict(held, failure_reason=str(exc))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, zipfile.BadZipFile, RuntimeError,
            OverflowError, NotImplementedError, RecursionError):
        return dict(held, failure_reason="original_source_or_contract_unproven")


def recover_v2(raw, *, original_authority, original_receipt):
    """Original schema/claim/runtime/workspace retained; no current identity substitution."""
    return recompute_v2(raw, authority=original_authority, receipt=original_receipt)


# Producer wiring is additive to the frozen r1 pure consumer.
PRODUCER = "native_cost_cli_producer_v2"
SETTLEMENT = "native_cost_cli_settlement_v2"
TREE_PINS = {
    "qf_process_scope.py": "25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326",
    "qf_freqtrade_candidate_health.py": "3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f",
}


def persist_original(path, raw):
    """Exclusive creation: never rewrite a previous attempt or its originals."""
    import os
    path = Path(path)
    for ancestor in (path.parent, *path.parent.parents):
        info = ancestor.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not
             (getattr(info, "st_file_attributes", 0) & 0x400), "producer_path_link")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    need(plain_read(path, MAX_CAPSULE) == raw, "producer_persistence_readback")


def live_context(worker, task_id, manifest):
    from qf_freqtrade_core_maintenance import current_context
    package = Path(__file__).resolve().parent
    identity = worker._identity_from_manifest(manifest, status="cost_producer", package_dir=package)
    return current_context(task_id, worker, identity)


def prepare_producer(worker, task_id, params):
    """Packaged original receipt + current READY/source checks, never task paths."""
    import platform
    import qf_freqtrade_candidate_observation as observation
    import qf_freqtrade_runtime_binding as binding
    import qf_freqtrade_staged_upgrade as staged
    validate_request(params)
    need(platform.system() == "Windows", "native_windows_required")
    need(binding.task_profile(params) == binding.PROFILE, "explicit_runtime_profile_required")
    need(params.get("research_only") is True and params.get("candidate_stage") == "discovery"
         and params.get("live_forbidden") is True and params.get("dry_run_forbidden") is True
         and not params.get("oos_timerange") and "initial_balance" in params,
         "native_cost_development_scope")
    need(not any(params.get(k) for k in ("freqai_model", "freqai_model_path", "freqai_enabled",
         "freqai", "auto_download_missing_data")) and
         params.get("auto_download_missing_data") is False and
         params.get("backtest_cache_policy", "none") == "none" and
         not any(k in params for k in ("cache", "cache_policy", "runtime_records", "argv")),
         "native_cost_fixed_execution_scope")
    timeout = params.get("timeout_seconds")
    need(type(timeout) is int and 1 <= timeout <= 1800, "explicit_bounded_timeout_required")
    package = Path(__file__).resolve().parent
    reads = observation._Reads()
    manifest, _ = reads.document(package / "worker_release_manifest.json", 4 * 1024**2)
    current = live_context(worker, task_id, manifest)
    policy, request, receipt, contract, candidate, files = observation._package_inputs(worker, reads)
    observed = observation._candidate_observation(policy, request, receipt, contract, candidate, files, reads)
    state, ready = reads.document(staged._local_path(str(candidate)) / "state.json", 1024**2,
                                  expected=observed["ready_sha256"])
    route = binding.resolve_runtime_binding(binding.PROFILE, policy=policy, request=request,
                                            receipt=receipt, ready_state=state, task_id=task_id)
    need(PureWindowsPath(route["candidate_path"]) == CANDIDATE, "fixed_candidate_mismatch")
    # Fresh hashes here are TOCTOU guards, not newly invented accepted READY pins.
    checks = {str(staged._local_path(str(candidate)) / "state.json"): ready["sha256"]}
    for relative in ("freqtrade/__init__.py", "freqtrade/__main__.py",
                     "ft_client/freqtrade_client/__init__.py", *SOURCE_FILES.values()):
        checks[str(candidate / "repo" / relative)] = files[relative]["sha256"]
    checks[str(candidate / ".venv/pyvenv.cfg")] = observed["venv_config"]["sha256"]
    checks[str(candidate / ".venv/Scripts/python.exe")] = observed["executables"]["candidate_python"]["sha256"]
    required = ("qf_freqtrade_cost_consumer.py", "qf_native_execution_artifact.py",
                "qf_freqtrade_core_maintenance.py",
                "qf_research_cashflow.py", "qf_native_execution_contract.py",
                "qf_freqtrade_offline_metadata.py", *TREE_PINS,
                *("freqtrade-cost-v2/" + n for n in PROVIDERS))
    for name in required:
        rows = [r for r in manifest["files"] if r.get("path") == name]
        need(len(rows) == 1, "producer_package_member_missing")
        pin = TREE_PINS.get(name, rows[0]["sha256"])
        need(rows[0]["sha256"] == pin, "producer_provider_pin")
        reads.file(package / name, 1024**2, expected=pin)
        checks[str(package / name)] = pin
    volume = staged._volume_probe(worker._run_process)
    need(volume.get("volume_id") == policy["volume_id"] and volume.get("drive_type") == 3
         and volume.get("boot_volume") is False and volume.get("system_volume") is False,
         "producer_volume_identity")
    need(live_context(worker, task_id, manifest) == current, "producer_claim_changed")
    route.update(launch_checks=checks, expected_loaded=state["loaded"])
    workspace = Path(route["workspace"])
    staged._assert_plain(workspace, tree=True)
    workspace.mkdir(parents=True, exist_ok=True)
    for suffix in ("temp", "home", "home/roaming", "home/local"):
        (workspace / suffix).mkdir(parents=True, exist_ok=True)
    root = workspace / ("native-cost-" + sha(current[0].encode())[:24])
    root.mkdir()  # Existing claim attempt is preserved and never auto-replayed.
    original = canonical(params)
    persist_original(root / "request.json", original)
    return {"task_id": task_id, "context": current, "manifest": manifest, "route": route,
            "root": root, "params": decode(original), "request_raw": original, "timeout": timeout}


def producer_command(plan, metadata_prepare, arguments):
    import qf_freqtrade_runtime_binding as binding
    need(metadata_prepare.get("required") is True and metadata_prepare.get("all_ready") is True,
         "mandatory_offline_metadata")
    need(arguments and arguments[0] == "backtesting", "native_cost_backtest_only")
    context = plan["context"]
    now = int(time.time())
    capture = CaptureContext(task_id=plan["task_id"], claim_id=context[0], worker_generation=context[1],
        package_sha256=context[2], worker_source_sha256=context[3], workspace=plan["route"]["workspace"],
        window=(now, now + plan["timeout"] + 5))
    package = Path(__file__).resolve().parent
    # Reuse original isolated import/venv/check bootstrap in the SAME process.
    argv = binding.runtime_command(plan["route"], probe=True)
    argv[4] += "\n" + (
        "sys.path.insert(0, p['cost_package'])\n"
        "import qf_freqtrade_cost_consumer as cost\n"
        "cost.child_main(p['cost_context'], p['cost_root'], p['cost_metadata'], sys.argv[3:])\n")
    payload = json.loads(argv[5])
    payload.update(cost_package=str(package), cost_context=asdict(capture),
                   cost_root=str(plan["root"]), cost_metadata=str(package / "qf_freqtrade_offline_metadata.py"))
    argv[5] = canonical(payload).decode()
    return argv + list(map(str, arguments))


def child_main(context, root, metadata_path, arguments):
    """Called inside the actual native CLI, after isolated import verification."""
    import runpy
    capture = CaptureContext(**dict(context, window=tuple(context["window"])))
    root = Path(root)
    need(PureWindowsPath(str(root.parent)) == PureWindowsPath(capture.workspace), "producer_root_binding")
    need(root.name == "native-cost-" + sha(capture.claim_id.encode())[:24], "producer_claim_root")
    outcome = {"schema": PRODUCER, "context": context_fields(capture),
               "normal_return": False, "exit_code": None, "exception_type": None,
               "capture_complete": False, "observation_sha256": None}
    first_error = None
    normal_exit = None
    secondary_errors = []
    try:
        runpy.run_path(metadata_path)["install_from_env"]()
        sys.argv = ["freqtrade", *arguments]
        try:
            runpy.run_module("freqtrade", run_name="__main__")
            outcome.update(normal_return=True, exit_code=0)
        except SystemExit as exc:
            code = 0 if exc.code is None else exc.code
            outcome.update(normal_return=type(code) is int and code == 0,
                           exit_code=code if type(code) is int else 1,
                           exception_type=None if type(code) is int and code == 0 else "SystemExit")
            raise
    except BaseException as exc:
        if not isinstance(exc, SystemExit) or not outcome["normal_return"]:
            outcome["exception_type"] = type(exc).__name__
            first_error = exc
        else:
            normal_exit = exc
    finally:
        stage = "capture_loaded_runtime"
        try:
            raw, sources = capture_loaded_runtime(capture)
            stage = "persist_capture"
            for name, data in sources.items():
                # Fixed filenames, no writable path comes from the task.
                target = root / ("source-" + Path(name).name)
                persist_original(target, data)
            persist_original(root / "observation.json", raw)
            outcome.update(capture_complete=True, observation_sha256=sha(raw))
        except BaseException as exc:
            outcome["capture_error"] = type(exc).__name__
            outcome["normal_return"] = False
            if first_error is None:
                first_error = exc
                outcome["exception_type"] = type(exc).__name__
            else:
                secondary_errors.append({"stage": stage, "exception_type": type(exc).__name__})
        outcome["secondary_errors"] = secondary_errors
        try:
            persist_original(root / "outcome.json", canonical(outcome))
        except BaseException as exc:
            outcome["persistence_error"] = type(exc).__name__
            outcome["normal_return"] = False
            if first_error is None:
                first_error = exc
                outcome["exception_type"] = type(exc).__name__
            else:
                secondary_errors.append({"stage": "persist_outcome", "exception_type": type(exc).__name__})
    if first_error is not None:
        # Preserve the actual first object even when its receipt cannot be written.
        first_error.child_outcome = outcome
        first_error.secondary_errors = secondary_errors
        raise first_error from None
    if normal_exit is not None:
        raise normal_exit


def run_producer(worker, plan, command, environment, *, before_launch=None):
    from datetime import datetime, timezone
    from qf_freqtrade_candidate_health import bounded_process
    import qf_freqtrade_runtime_binding as binding
    import os
    need(live_context(worker, plan["task_id"], plan["manifest"]) == plan["context"], "producer_claim_changed")
    env = binding.runtime_environment(plan["route"], os.environ, {
        k: v for k, v in (environment or {}).items() if k.startswith("QF_")})
    started = datetime.now(timezone.utc).isoformat()
    result = {"provider_returned": False}
    first_error = None
    try:
        launch_options = {} if before_launch is None else {"before_launch": before_launch}
        result.update(bounded_process(command, cwd=plan["route"]["cwd"], env=env,
                                      timeout=plan["timeout"], require_tree_exit=True, **launch_options))
        if before_launch is not None and result.get("timeout") is True:
            error = RuntimeError("deterministic_engine_timeout")
            error.process_result = dict(result)
            raise error
        result["provider_returned"] = True
    except BaseException as exc:
        first_error = exc
        result.update(getattr(exc, "process_result", {}) or {})
        result["provider_returned"] = False
        result["provider_error_type"] = type(exc).__name__
    result.update(started_at=started, finished_at=datetime.now(timezone.utc).isoformat(),
                  command="fixed_isolated_native_cost_cli", cwd=plan["route"]["cwd"])
    for channel in ("stdout", "stderr"):
        result[channel] = result.pop("_" + channel + "_full", result.get(channel, ""))
    persistence_failed = False
    try:
        persist_original(plan["root"] / "process.json", canonical(result))
    except BaseException as exc:
        persistence_failed = True
        result["provider_returned"] = False
        result["persistence_error"] = type(exc).__name__
        result["secondary_errors"] = [] if first_error is None else [
            {"stage": "persist_process", "exception_type": type(exc).__name__}]
        if first_error is None:
            first_error = exc
    if first_error is not None:
        first_error.process_result = result
        first_error.secondary_errors = result.get("secondary_errors", [])
        if before_launch is not None or persistence_failed or not isinstance(first_error, Exception):
            raise first_error from None
    return result


def produced_runtime(plan, snapshot, backtest):
    root = plan["root"]
    observation = plain_read(root / "observation.json", 65536)
    sources = {name: plain_read(root / ("source-" + Path(name).name), PARTS["source/" + name])
               for name in SOURCE_FILES.values()}
    current = plan["context"]
    authority = SourceAuthority(task_id=plan["task_id"], claim_id=current[0], worker_generation=current[1],
        package_sha256=current[2], worker_source_sha256=current[3], workspace=plan["route"]["workspace"],
        window=tuple(artifact.execution_window(backtest)), archive_basename=snapshot["basename"],
        archive_sha256=sha(snapshot["archive"]), request_sha256=sha(plan["request_raw"]),
        observation_sha256=sha(observation), summary_sha256=sha(b"{}"))
    # Empty summary is ONLY provisional for calculation, never a settlement authority.
    return bind_runtime(observation, sources, authority), observation, sources


def stored_ack(raw, receipt):
    need(type(receipt) is dict and receipt.get("status") == "stored" and
         type(receipt.get("file_id")) is str and receipt["file_id"].strip() and
         receipt["file_id"] != "duplicate_local" and receipt.get("evidence_id") != "duplicate_local" and
         type(receipt.get("size_bytes")) is int and receipt["size_bytes"] == len(raw) and
         receipt.get("content_sha256") == sha(raw), "strict_stored_ack_required")
    return {k: receipt[k] for k in ("status", "file_id", "size_bytes", "content_sha256")}


def validate_process_outcome(process, outcome_raw, authority):
    from qf_freqtrade_core_maintenance import _validated_tree_receipt
    need(process.get("provider_returned") is True and process.get("returncode") == 0
         and type(process.get("returncode")) is int and process.get("timeout") is False
         and not process.get("provider_error_type"), "native_process_not_successful")
    _validated_tree_receipt(process)
    need(tuple(artifact.execution_window(process)) == authority.window, "actual_command_window_mismatch")
    outcome = decode(outcome_raw)
    context = outcome.get("context") or {}
    fields = authority_fields(authority)
    need(outcome.get("schema") == PRODUCER and all(context.get(k) == fields[k]
         for k in ("task_id", "claim_id", "worker_generation", "package_sha256", "worker_source_sha256", "workspace")),
         "child_outcome_identity")
    need(outcome.get("normal_return") is True and type(outcome.get("exit_code")) is int
         and outcome["exit_code"] == 0 and outcome.get("exception_type") is None
         and "capture_error" not in outcome and outcome.get("capture_complete") is True
         and outcome.get("observation_sha256") == authority.observation_sha256,
         "child_return_or_capture_unconfirmed")


def settle_produced(capsule, report_raw, *, authority, capsule_receipt, report_receipt):
    """Worker/Hub/recovery use identical two-original settlement. No reexecution."""
    held = dict(status="UNKNOWN", conformant=False, financial_status="HELD", formal_acceptance=False,
                runtime_authorization=False, status_ok=False, result_status="partial")
    try:
        need(type(report_raw) is bytes and 0 < len(report_raw) <= 8 * 1024**2, "settlement_json_bound")
        archive_ack = stored_ack(capsule, capsule_receipt)
        final_ack = stored_ack(report_raw, report_receipt)
        need(archive_ack["file_id"] != final_ack["file_id"], "two_distinct_originals_required")
        report = decode(report_raw)
        need(report.get("schema") == SETTLEMENT and report.get("authority") == authority_fields(authority)
             and report.get("capsule") == {"content_sha256": sha(capsule), "size_bytes": len(capsule)}
             and report.get("parent_checks_passed") is True,
             "producer_report_binding")
        validate_process_outcome(report["process"], report["child_outcome_raw"].encode(), authority)
        computed = recompute_v2(capsule, authority=authority, receipt=archive_ack)
        need(computed.get("conformant") is True, "producer_paired_recompute")
        return dict(held, status="MATCH", conformant=True, status_ok=True, result_status="success",
                    capsule_receipt=archive_ack, report_receipt=final_ack, source_authority=authority_fields(authority),
                    recomputed_sha256=sha(canonical(computed)))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError, OverflowError):
        return dict(held, failure_reason="producer_original_settlement_unproven")


def finalize_producer(worker, plan, snapshot, audit_raw, summary, process, parent_ok, failure_reason):
    """Persist originals once, upload through existing transport, never fake ACK."""
    from dataclasses import replace
    result = dict(status_ok=False, result_status="partial", financial_status="HELD", formal_acceptance=False,
                  runtime_authorization=False, engine_started=process.get("preflight_blocked") is not True,
                  failure_reason=failure_reason or "", structured_backtest_result=summary,
                  promotion_decision={"promote_candidate": False, "dry_run_candidate": False,
                                      "live_small_candidate": False})
    root = plan["root"]
    stage = "capture_originals"
    try:
        runtime, observation, sources = produced_runtime(plan, snapshot, process)
        summary_raw = canonical(summary)
        authority = replace(runtime.authority, summary_sha256=sha(summary_raw))
        persist_original(root / "summary.json", summary_raw)
        capsule = make_capsule_v2(snapshot, audit_raw, observation, sources, plan["request_raw"],
                                  summary_raw, authority=authority)
        stage = "persist_capsule"
        persist_original(root / "originals.zip", capsule)
        result.update(source_authority=authority_fields(authority), originals_path=str(root / "originals.zip"))
        need(live_context(worker, plan["task_id"], plan["manifest"]) == plan["context"], "producer_claim_changed")
        stage = "upload_capsule"
        capsule_receipt = worker.upload_evidence(plan["task_id"], str(root / "originals.zip"),
                                                 "freqtrade_native_cost_sources_v2")
        result["capsule_upload"] = capsule_receipt
        # Persist even an unconfirmed ACK for recovery, but never use it to qualify.
        report = {"schema": SETTLEMENT, "authority": authority_fields(authority),
                  "capsule": {"content_sha256": sha(capsule), "size_bytes": len(capsule)},
                  "initial_capsule_upload": capsule_receipt,
                  "parent_checks_passed": parent_ok is True and not failure_reason,
                  "process": process, "child_outcome_raw": plain_read(root / "outcome.json", 65536).decode()}
        report_raw = canonical(report)
        stage = "persist_settlement"
        persist_original(root / "settlement.json", report_raw)
        need(live_context(worker, plan["task_id"], plan["manifest"]) == plan["context"], "producer_claim_changed")
        stage = "upload_settlement"
        report_receipt = worker.upload_evidence(plan["task_id"], str(root / "settlement.json"),
                                                "freqtrade_native_cost_settlement_v2")
        result.update(report_upload=report_receipt, settlement_path=str(root / "settlement.json"))
        result.update(settle_produced(capsule, report_raw, authority=authority,
                                    capsule_receipt=capsule_receipt, report_receipt=report_receipt))
        return result
    except Exception as exc:
        result.update(status_ok=False, conformant=False, result_status="partial", failure_stage=stage,
                      failure_reason=str(exc) if isinstance(exc, CostSourceError) else type(exc).__name__,
                      originals_directory=str(root))
        try:
            persist_original(root / "failure.json", canonical(result))
        except Exception:
            result["failure_receipt_persisted"] = False
        # Original partial files remain. No cleanup, rerun, fake ACK or exception text.
        return result
