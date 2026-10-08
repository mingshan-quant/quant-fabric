"""Versioned original-source consumption, shared by Worker and Hub.

Authority is supplied by authenticated custody, NEVER decoded from a task or
from this capsule. Byte equality is not authentication or economic admission.
No launcher, downloader, uploader, scheduler or resource grant lives here.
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
            "failure_reason": "same_task_native_cli_observation_v2_not_connected",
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
