"""Fixed synthetic maintenance adapter; no scheduler, uploader or financial gate.

Cloud runs only in the fixed outer child. Unknown tree exit never becomes PASS.
"""
from dataclasses import asdict, dataclass, field
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import platform
import re
import stat
import time
import zipfile

import qf_freqtrade_candidate_observation as observation
import qf_freqtrade_runtime_binding as binding
import qf_freqtrade_staged_upgrade as staged
from qf_freqtrade_candidate_health import bounded_process

CONTRACT = "freqtrade-core-maintenance-20261008-r1"
INPUT_ID = "synthetic-core-futures-hourly-v1"
SCHEMA = "qf_freqtrade_offline_core_comparison_v1"
PAYLOAD = "3a75b529242cd0bddc65d16e3c60cf2be719d21b"
MANIFEST_SHA = "cffb1ae0c8e3394e9d8055ac0a8b7e602c3c062fc8ea8e56cd7b677ce0d06d00"
INDEX_SHA = "224feaa9dac14e4eda8721ee7498b611654517d099a6e9aacfcb4d9b816641af"
PREFIX = "evidence/freqtrade-backtesting-core-finalization-r2-20261008/"
BRIDGE_PREFIX = "evidence/freqtrade-core-child-bridge-r1-20261008/"
BRIDGE_PAYLOAD = "8d7de2e3882a9d99d2dfcf4a9fd59325dbab2fa4"
BRIDGE_MANIFEST_SHA = "7a01b1a56ef79d971341372e4c755d0eeb7b94bca31ea4320f4d1140fbd49d32"
BRIDGE_INDEX_SHA = "dbd163890ca8adf86d70c0df5f0160bd960503326a2d2ed41b6205b827827140"
BRIDGE_OUTER_SHA = "673d1cf395d028b3453d95756742c059eba69bcccb0f8eccbc826d259b0a07a9"
BRIDGE_CORE_SHA = "05e028eb5807569f81aec0862ad701c314da7d2b755f43f05bcd28d9fc51300f"
R4_PREFIX = "evidence/freqtrade-core-child-bridge-r4-20261008/"
R4_PAYLOAD = "2c3c897caf69ab82fc80f3a51110c4c53410c8fb"
R4_MANIFEST_SHA = "93b8428e1aae451bd10f6e9dc8104b64e50b75934597897b761b11851a1f0bc0"
R4_INDEX_SHA = "b751125e8464c41b0d911021fb0ecb6b4f48ea00107b72f4e5877d2d247f6a43"
R4_CORE_SHA = "a4db4306e0fa1c26375f96e20ad876fe7ee878fe023a177088ef1448551def7b"
R4_OUTER_SHA = "bdfd6cb4021c74c859d06d52f9234dada51b4c3667e892a57b5598a912806332"
R4_PARENT_PREFIX = "evidence/freqtrade-core-child-bridge-r3-20261008/"
R4_PARENT_PAYLOAD = "b6a56e7c1bf2519392eccd54b0deb692d549a651"
R4_PARENT_CORE_SHA = "1e77a57daa60fb58bf0439bd9ae1d98c608c95688413bfa42208a91dd29e7ade"
R4_PARENT_OUTER_SHA = "39b4ff48b53cc3acdac8432977df09d7da2c06d5f8fc0c22488b5a15e32d2860"
OLD_REPO = PureWindowsPath(r"C:\quant-fabric\freqtrade\freqtrade")
OLD_PROJECT = OLD_REPO.parent
OLD_PROBE_TIMEOUT = 12  # Plus the pinned provider's shared two-second cleanup.
OLD_LOAD_PROBE = r'''
import hashlib, importlib.machinery, importlib.util, json, os, stat, sys
from pathlib import Path

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def plain(path):
    for item in list(reversed(path.parents)) + [path]:
        info = item.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400)
                and (not stat.S_ISREG(info.st_mode) or info.st_nlink == 1), "unsafe_source")

def source_bytes(path):
    plain(path)
    require(path.is_file() and path.stat().st_size <= 4 * 1024 ** 2, "unsafe_source")
    with path.open("rb") as stream:
        raw = stream.read(4 * 1024 ** 2 + 1)
    require(len(raw) <= 4 * 1024 ** 2, "unsafe_source")
    return raw

def audit(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn")) or event in (
            "os.system", "os.startfile", "os.fork", "os.posix_spawn", "ctypes.dlopen",
            "os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.link", "os.symlink"):
        raise ValueError("forbidden_operation")
    if event == "open":
        mode, flags = args[1:3]
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
            raise ValueError("forbidden_operation")
    if event == "import" and args[0].startswith("freqtrade."):
        raise ValueError("forbidden_operation")

sys.addaudithook(audit)
raw_input = sys.argv[1].encode("utf-8")
input_hash = hashlib.sha256(raw_input).hexdigest()
result = {"schema": "qf_old_source_probe_v1", "input_sha256": input_hash, "status": "UNAVAILABLE"}
try:
    request = json.loads(raw_input)
    require(sys.flags.isolated == 1 and sys.flags.dont_write_bytecode == 1, "identity_mismatch")
    require(Path(sys.prefix) == Path(request["prefix"]) and
            Path(sys.executable) == Path(request["python"]), "identity_mismatch")
    require("freqtrade" not in sys.modules, "unexpected_preload")
    spec = importlib.util.find_spec("freqtrade")
    require(spec is not None, "package_not_installed")
    require(spec.origin is not None and spec.submodule_search_locations is not None and
            type(spec.loader) is importlib.machinery.SourceFileLoader, "unsafe_source")
    origin = Path(spec.origin)
    require(origin.is_absolute() and origin.name == "__init__.py" and origin.parent.name == "freqtrade"
            and ".." not in origin.parts and Path(request["project"]) in origin.parents, "unsafe_source")
    root = origin.parent.parent
    pins = request["pins"]
    require(len(pins) == 12 and "freqtrade/__init__.py" in pins, "identity_mismatch")
    for name, pin in pins.items():
        result["checked_input"] = name
        require(hashlib.sha256(source_bytes(root / name)).hexdigest() == pin, "source_pin_mismatch")
    # Execute the exact pinned initializer, not a timestamp-valid stale .pyc.
    module = importlib.util.module_from_spec(spec)
    sys.modules["freqtrade"] = module
    result["checked_input"] = "freqtrade/__init__.py"
    init_raw = source_bytes(origin)
    require(hashlib.sha256(init_raw).hexdigest() == pins["freqtrade/__init__.py"], "source_pin_mismatch")
    exec(compile(init_raw, str(origin), "exec"), module.__dict__)
    require(Path(module.__file__) == origin and module.__spec__.origin == str(origin)
            and list(module.__path__) == [str(origin.parent)] and module.__version__ == "2026.8",
            "identity_mismatch")
    require(not any(name.startswith("freqtrade.") for name in sys.modules), "forbidden_operation")
    result.pop("checked_input", None)
    result.update(status="LOADED", version=module.__version__, module_file=str(origin),
                  source_root=str(root), prefix=sys.prefix, python=sys.executable,
                  source_pins={name: hashlib.sha256(source_bytes(root / name)).hexdigest() for name in pins},
                  load_method="ISOLATED_SPEC_PINNED_INIT_BYTES")
except BaseException as exc:
    allowed = {"package_not_installed", "unsafe_source", "source_pin_mismatch", "identity_mismatch",
               "unexpected_preload", "forbidden_operation"}
    reason = str(exc) if type(exc) is ValueError and str(exc) in allowed else (
        "source_file_missing" if isinstance(exc, FileNotFoundError) else "load_failed")
    result["reason"] = reason
print(json.dumps(result, sort_keys=True, separators=(",", ":")))
'''
GROUPS = tuple((rows, repeat) for rows in (96, 384, 1536) for repeat in range(2))
EQUAL_KEYS = ("native_trade_list", "native_result_dataframe", "native_counters",
              "native_final_balance", "diagnostics", "funding_calls")
MAX_TOTAL = 16 * 1024 ** 2
MAX_FILE = 4 * 1024 ** 2
RUNTIME_PINS = {
    "qf_freqtrade_backtesting_compare.py": "d97a928eafae8d1faedd63819cca455715b2d652cb555a752a334980230edbab",
    "qf_freqtrade_backtesting_profiles.json": "199b9a17a74bcfe7d3997a58ec5e91a0b5d504754250f7206b26b9140d75e9ad",
    "qf_freqtrade_engineering_compare.py": "a4f250e4edc0fc14e245177aa685b94f27882e98a2adb1f008be22fb0840ac7f",
    "qf_freqtrade_engineering_profiles.json": "8d35fad6de702418920e4c683d85816c92fbfca40c4170558d7f1497c93604ce",
    "qf_freqtrade_engineering_strategy.py": "2b83cedec8dc11442c5e3588485bca7cae2a6773c163d202b26258d78779a0e9",
    "qf_freqtrade_offline_exchange.py": "58bdeb5fb9ea0dd1255474e35e6be2e816573985b70bdf29163fec0e514aa98b",
}
QUALIFICATION_GAPS = (
    "OWNED_TREE_EXIT_PROOF_NOT_VALIDATED",
    "ORIGINAL_UPLOADER_RECEIPT_NOT_YET_SUPPLIED",
)
DELIVERY_FILE = "freqtrade-core-maintenance-delivery.json"
OUTER_FILE = "freqtrade-core-r2/runtime/worker/qf_freqtrade_core_outer.py"
OUTER_SECONDS = 150
TOTAL_SECONDS = 300
MAX_CAPSULE = 24 * 1024 ** 2
TREE_PROVIDER_PINS = {
    "qf_process_scope.py": "25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326",
    "qf_freqtrade_candidate_health.py": "3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f",
}


@dataclass(frozen=True)
class Delivery:
    payload: str = PAYLOAD
    namespace: str = PREFIX
    manifest_sha256: str = MANIFEST_SHA
    index_sha256: str = INDEX_SHA
    runtime_pins: tuple = tuple(RUNTIME_PINS.items())
    outer_sha256: str = ""

    @classmethod
    def published_bridge(cls):
        pins = {**RUNTIME_PINS, "qf_freqtrade_backtesting_compare.py": BRIDGE_CORE_SHA}
        return cls(BRIDGE_PAYLOAD, BRIDGE_PREFIX, BRIDGE_MANIFEST_SHA, BRIDGE_INDEX_SHA,
                   tuple(sorted(pins.items())), BRIDGE_OUTER_SHA)

    @classmethod
    def published_r4(cls):
        pins = {**RUNTIME_PINS, "qf_freqtrade_backtesting_compare.py": R4_CORE_SHA}
        return cls(R4_PAYLOAD, R4_PREFIX, R4_MANIFEST_SHA, R4_INDEX_SHA,
                   tuple(sorted(pins.items())), R4_OUTER_SHA)

    @classmethod
    def parse(cls, value):
        need(type(value) is dict and set(value) ==
             {"schema", "payload", "namespace", "manifest_sha256", "index_sha256", "runtime_pins",
              "outer_file", "outer_sha256"}
             and value["schema"] == "qf_core_maintenance_delivery_v1", "delivery_policy_schema")
        need(value["outer_file"] == OUTER_FILE, "fixed_outer_required")
        need(value["namespace"] in (PREFIX, BRIDGE_PREFIX, R4_PREFIX), "delivery_policy_namespace")
        fixed = (cls() if value["namespace"] == PREFIX else
                 cls.published_r4() if value["namespace"] == R4_PREFIX else cls.published_bridge())
        need(all(value[k] == getattr(fixed, k) for k in
                 ("payload", "manifest_sha256", "index_sha256", "outer_sha256")),
             "delivery_policy_identity")
        pins = value["runtime_pins"]
        need(type(pins) is dict and set(pins) == set(RUNTIME_PINS), "delivery_runtime_names")
        need(pins == dict(fixed.runtime_pins), "delivery_runtime_pins")
        need(all(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin)
                 for pin in [value["manifest_sha256"], value["index_sha256"], *pins.values()]),
             "delivery_policy_pin")
        return cls(value["payload"], value["namespace"], value["manifest_sha256"],
                   value["index_sha256"], tuple(sorted(pins.items())), value["outer_sha256"])

    def policy(self):
        return {"schema": "qf_core_maintenance_delivery_v1", "payload": self.payload,
                "namespace": self.namespace, "manifest_sha256": self.manifest_sha256,
                "index_sha256": self.index_sha256, "runtime_pins": dict(self.runtime_pins),
                "outer_file": OUTER_FILE, "outer_sha256": self.outer_sha256}


class CoreMaintenanceError(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise CoreMaintenanceError(code)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def document(raw):
    def invalid_constant(_):
        raise CoreMaintenanceError("nonfinite_json")
    return json.loads(raw, object_pairs_hook=staged._unique_json, parse_constant=invalid_constant)


@dataclass(frozen=True)
class RuntimeRecord:
    version: str
    python: str
    python_sha256: str
    source_root: str
    sys_prefix: str


@dataclass(frozen=True)
class MaintenancePlan:
    task_id: str
    claim_id: str
    generation: str
    package_hash: str
    source_hash: str
    manifest_identity: str
    ready_sha256: str
    workspace_root: str
    run_name: str
    runtimes: tuple[RuntimeRecord, RuntimeRecord]
    delivery: Delivery = field(default_factory=Delivery)

    def core_request(self):
        return {"schema": "qf_freqtrade_offline_core_request_v1", "input_id": INPUT_ID,
                "run_name": self.run_name, "timeout_seconds": 120}


def validate_params(params):
    need(type(params) is dict and set(params) <=
         {"core_maintenance", "input_id", "live_forbidden", "deploy_forbidden"}
         and params.get("core_maintenance") == CONTRACT and params.get("input_id") == INPUT_ID,
         "fixed_core_contract_required")
    need(all(params[k] is True for k in ("live_forbidden", "deploy_forbidden") if k in params),
         "literal_true_guards_required")


def current_context(task_id, worker, identity):
    need(type(task_id) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}", task_id),
         "invalid_task_id")
    claim = worker._current_claim_context
    need(worker.node_id == "local-01" and worker.config.get("current_task") == task_id
         and claim.get("task_id") == task_id, "current_task_required")
    need(all(type(claim.get(k)) is str and 0 < len(claim[k]) <= 256
             for k in ("claim_id", "lease_token", "worker_generation"))
         and claim["worker_generation"] == worker._runtime_instance_id, "current_claim_required")
    need(identity.get("identity_proven") is True and
         identity.get("runtime_source_hash") == identity.get("disk_source_hash") ==
         identity.get("manifest_source_hash") == worker._runtime_source_hash, "active_source_mismatch")
    need(all(type(identity.get(k)) is str and re.fullmatch("[0-9a-f]{64}", identity[k])
             for k in ("runtime_source_hash", "package_hash", "manifest_identity_hash")),
         "current_package_pins_required")
    # Check the lease token in memory, never include it in a plan or receipt.
    return (claim["claim_id"], claim["worker_generation"], identity["package_hash"],
            identity["runtime_source_hash"], identity["manifest_identity_hash"])


def _manifest_members(manifest, prefix):
    need((prefix == PREFIX and "namespace" not in manifest) or
         manifest.get("namespace") == prefix.rstrip("/"), "manifest_namespace")
    rows, count = manifest.get("files"), manifest.get("total_files")
    need(type(rows) is list and type(count) is int and 0 < count == len(rows) <= 32,
         "delivery_count")
    members, aliases, total = {}, set(), 0
    for row in rows:
        need(type(row) is dict and type(row.get("path")) is str and row["path"].startswith(prefix),
             "delivery_path")
        name = row["path"][len(prefix):]
        need(re.fullmatch(r"[A-Za-z0-9_./-]{1,180}", name) is not None and
             all(p not in ("", ".", "..") for p in name.split("/")) and
             name.casefold() not in aliases, "delivery_path_or_duplicate")
        need(type(row.get("size_bytes")) is int and 0 <= row["size_bytes"] <= MAX_FILE and
             type(row.get("sha256")) is str and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
             "delivery_row_identity")
        members[name] = row
        aliases.add(name.casefold())
        total += row["size_bytes"]
    need(type(manifest.get("total_bytes")) is int and manifest["total_bytes"] == total <= MAX_TOTAL,
         "delivery_total_bytes")
    return members


def validate_delivery(manifest_raw, files, delivery=None):
    """Exact published custody; only six core files plus the separately pinned outer execute."""
    delivery = delivery or Delivery()
    Delivery.parse(delivery.policy())
    pins, prefix = dict(delivery.runtime_pins), delivery.namespace
    need(digest(manifest_raw) == delivery.manifest_sha256, "delivery_manifest_drift")
    manifest = document(manifest_raw)
    need(manifest["commit"] == delivery.payload, "payload_identity")
    members = _manifest_members(manifest, prefix)
    need(len(members) == {PREFIX: 11, BRIDGE_PREFIX: 13, R4_PREFIX: 17}[prefix], "fixed_delivery_count")
    need(type(files) is dict and set(files) == set(members), "delivery_inventory")
    for name, row in members.items():
        raw = files[name]
        need(type(raw) is bytes and len(raw) == row["size_bytes"] and
             digest(raw) == row["sha256"], "delivery_file_drift")
    index = document(files["SOURCE_INDEX.json"])
    need(digest(files["SOURCE_INDEX.json"]) == delivery.index_sha256, "source_index_drift")
    r4 = prefix == R4_PREFIX
    bridge = prefix in (BRIDGE_PREFIX, R4_PREFIX)
    need(index["schema"] == ("quant-fabric/core-outer-source-index/1" if bridge else
         "quant-fabric/core-finalization-source-index/1"), "source_index_schema")
    need(type(index["runtime_closure"]) is list and len(index["runtime_closure"]) == 6,
         "runtime_closure_count")
    seen = set()
    for row in index["runtime_closure"]:
        name = PurePosixPath(row["new_path"]).name
        relative = "runtime/worker/" + name
        need(name in pins and name not in seen and row["new_path"] == prefix + relative,
             "runtime_closure_identity")
        seen.add(name)
        need(type(row["size_bytes"]) is int and row["size_bytes"] == members[relative]["size_bytes"],
             "runtime_index_size")
        need(row["sha256"] == pins[name] and
             digest(files[relative]) == pins[name], "runtime_dependency_drift")
        if name != "qf_freqtrade_backtesting_compare.py":
            need(row["byte_changed"] is False and row["original_sha256"] == row["sha256"] == RUNTIME_PINS[name]
                 and row["original_payload_commit"] == (R4_PARENT_PAYLOAD if r4 else
                     "fac54399f882e4d82c1861a392fb6e6f64684960")
                 and row["original_path"] == (R4_PARENT_PREFIX if r4 else
                     "evidence/freqtrade-backtesting-core-r1-20261007/") + relative,
                 "runtime_dependency_provenance")
        if bridge:
            need(row["name"] == name and row["relative_path"] == relative, "runtime_index_name")
            if name == "qf_freqtrade_backtesting_compare.py":
                need(row["byte_changed"] is True and
                     row["original_payload_commit"] == (R4_PARENT_PAYLOAD if r4 else PAYLOAD) and
                     row["original_path"] == (R4_PARENT_PREFIX if r4 else PREFIX) + relative and
                     row["original_sha256"] == (R4_PARENT_CORE_SHA if r4 else RUNTIME_PINS[name]),
                     "bridge_core_provenance")
    need(seen == set(RUNTIME_PINS), "runtime_closure_names")
    executable = {"runtime/worker/" + name for name in RUNTIME_PINS}
    if bridge:
        relative = "runtime/worker/qf_freqtrade_core_outer.py"
        executable.add(relative)
        outer = index["outer"]
        need(index["namespace"] == prefix.rstrip("/") and
             index["base_core_payload"] == (R4_PARENT_PAYLOAD if r4 else PAYLOAD) and
             (index.get("five_dependencies_byte_identical") is True if r4 else
              index.get("unchanged_dependency_copies") == 5) and
             index["sole_outer_filename"] == "qf_freqtrade_core_outer.py", "bridge_index_identity")
        need(outer == manifest["outer"] and outer["relative_path"] == relative and
             outer["new_path"] == prefix + relative and outer["name"] == "qf_freqtrade_core_outer.py" and
             outer["size_bytes"] == members[relative]["size_bytes"] and
             outer["sha256"] == members[relative]["sha256"] == delivery.outer_sha256,
             "outer_delivery_mismatch")
        if r4:
            need(outer["byte_changed"] is True and outer["original_sha256"] == R4_PARENT_OUTER_SHA and
                 outer["original_payload_commit"] == R4_PARENT_PAYLOAD and
                 outer["original_path"] == R4_PARENT_PREFIX + relative and
                 outer["only_changed_constant"] == "RUNTIME_PINS.qf_freqtrade_backtesting_compare.py" and
                 manifest["runtime_closure"] == index["runtime_closure"], "r4_parent_provenance")
        else:
            need(outer["new_outer"] is True, "outer_delivery_mismatch")
    need({name for name in members if name.startswith("runtime/")} == executable, "extra_runtime_member")
    return document(files["runtime/worker/qf_freqtrade_backtesting_profiles.json"])


def build_delivery_descriptor(manifest_raw, files):
    """Pure descriptor builder for exact published bridge manifests; no task inputs or writes."""
    delivery = Delivery.published_r4() if digest(manifest_raw) == R4_MANIFEST_SHA else Delivery.published_bridge()
    validate_delivery(manifest_raw, files, delivery)
    return delivery.policy()


class _PreparationTrace:
    """Diagnostic-only observations, never an admission or path selection authority."""
    def __init__(self, worker):
        self.value = {"stage": "validate_contract", "identity_validated": False}
        self.roots = [("package", Path(__file__).resolve().parent),
                      ("old_source", staged._local_path(str(OLD_REPO)))]
        self.pointer = staged._local_path(str(observation.WORKER_ROOT)) / "active_worker_release.json"
        claim = getattr(worker, "_current_claim_context", None)
        claim = claim if type(claim) is dict else {}
        for key, value, pattern in (
            ("claim_id", claim.get("claim_id"), r"[0-9a-f]{32}"),
            ("claim_generation", claim.get("worker_generation"), r"[0-9a-f]{32}"),
            ("worker_generation", getattr(worker, "_runtime_instance_id", None), r"[0-9a-f]{32}"),
            ("source_hash", getattr(worker, "_runtime_source_hash", None), r"[0-9a-f]{64}"),
        ):
            self.value[key] = value if type(value) is str and re.fullmatch(pattern, value) else None

    def stage(self, name):
        self.value["stage"] = name
        self.value.pop("input", None)

    def relative(self, path):
        if path == self.pointer:
            return "worker/active_worker_release.json"
        for label, root in self.roots:
            try:
                if PureWindowsPath(str(root)).is_absolute():
                    relative = PureWindowsPath(str(path)).relative_to(PureWindowsPath(str(root))).as_posix()
                else:
                    relative = path.relative_to(root).as_posix()
            except ValueError:
                continue
            if (re.fullmatch(r"[A-Za-z0-9_./-]{1,240}", relative) and
                    all(p not in ("", ".", "..") for p in relative.split("/"))):
                return label + "/" + relative
        return None

    def call(self, path, operation, function, *args, expected=None, **kwargs):
        record = {"project_relative_path": self.relative(path), "operation": operation,
                  "status": "ATTEMPTED"}
        if type(expected) is str and re.fullmatch(r"[0-9a-f]{64}", expected):
            record["expected_sha256"] = expected
        self.value["input"] = record
        try:
            value = function(path, *args, **kwargs)
        except BaseException:
            record["status"] = "FAILED"
            self.value["input"] = record
            raise
        record["status"] = "COMPLETED"
        self.value["input"] = record
        return value


def _preparation_reads(trace):
    # Instance-local instrumentation retains the existing bounded reader and all checks.
    class Reads(observation._Reads):
        def inspect(self, path, limit, category):
            return trace.call(path, "inspect", super().inspect, limit, category)

        def file(self, path, limit, *, capture=False, expected=None, category="bounded_file"):
            return trace.call(path, "file", lambda p: super(Reads, self).file(
                p, limit, capture=capture, expected=expected, category=category), expected=expected)

        def document(self, path, limit, expected=None):
            return trace.call(path, "document", lambda p: super(Reads, self).document(
                p, limit, expected=expected), expected=expected)
    return Reads()


def _probe_old_runtime(task_id, context, pins, python_info, candidate, reads, trace):
    """One no-engine load, no discovery loop, persistent grant, install or retry."""
    prefix = OLD_REPO / ".venv"
    python = prefix / "Scripts/python.exe"
    need(type(pins) is dict and len(pins) == 12 and "freqtrade/__init__.py" in pins and
         all(re.fullmatch(r"freqtrade/[A-Za-z0-9_/]+\.py", name) and
             re.fullmatch(r"[0-9a-f]{64}", pin) for name, pin in pins.items()), "old_probe_pins")
    request = {"schema": "qf_old_source_probe_input_v1", "task_id": task_id,
               "claim_id": context[0], "worker_generation": context[1],
               "package_hash": context[2], "source_hash": context[3], "manifest_identity": context[4],
               "project": str(OLD_PROJECT), "prefix": str(prefix), "python": str(python), "pins": pins}
    raw = canonical(request)
    receipt = {"status": "UNKNOWN", "input_sha256": digest(raw),
               "probe_source_sha256": digest(OLD_LOAD_PROBE.encode()), "launch_attempted": False,
               "engine_run": False, "economic_evidence": False, "automatic_retry": False,
               "authorization": "CURRENT_PREPARATION_ONLY_NOT_A_CACHED_GRANT"}
    trace.value["old_source_probe"] = receipt
    trace.stage("old_source_load_probe")
    cwd = staged._local_path(str(candidate / "repo"))
    staged._assert_plain(cwd)
    # Trusted environment only: no inherited credentials, PYTHONPATH or user home.
    home = str(candidate / "home")
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    env.update({k: home for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP")})
    env["PATH"] = str(PureWindowsPath(env.get("SystemRoot", r"C:\Windows")) / "System32")
    started = time.monotonic()
    try:
        receipt["launch_attempted"] = True
        process = bounded_process([str(python), "-I", "-B", "-c", OLD_LOAD_PROBE, raw.decode()],
                                  cwd=cwd, env=env, timeout=OLD_PROBE_TIMEOUT,
                                  capture_full=True, require_tree_exit=True)
        receipt["tree_exit_receipt"] = _validated_tree_receipt(process)
        receipt["pipe_exit_confirmed"] = True  # Only a normal return from the pinned provider.
        need(type(process.get("returncode")) is int and process["returncode"] == 0 and
             process.get("timeout") is False, "old_probe_process_failed")
        need(time.monotonic() - started <= 15, "old_probe_wall_budget")
        stdout, stderr = process.get("_stdout_full"), process.get("_stderr_full")
        need(type(stdout) is str and type(stderr) is str, "old_probe_capture_missing")
        receipt.update(stdout_sha256=digest(stdout.encode()), stderr_sha256=digest(stderr.encode()))
        need(len(stdout.encode()) <= 16384 and stderr == "", "old_probe_output_bound_or_stderr")
        loaded = document(stdout.encode())
        need(type(loaded) is dict and loaded.get("schema") == "qf_old_source_probe_v1" and
             loaded.get("input_sha256") == receipt["input_sha256"], "old_probe_input_mismatch")
        if loaded.get("status") == "UNAVAILABLE":
            reason = loaded.get("reason")
            need(reason in {"package_not_installed", "source_file_missing", "unsafe_source",
                 "source_pin_mismatch", "identity_mismatch", "unexpected_preload", "forbidden_operation",
                 "load_failed"}, "old_probe_reason")
            if loaded.get("checked_input") in pins:
                receipt["failed_source_input"] = "old_probe_source/" + loaded["checked_input"]
            raise CoreMaintenanceError("old_probe_" + reason)
        need(set(loaded) == {"schema", "input_sha256", "status", "version", "module_file",
             "source_root", "prefix", "python", "source_pins", "load_method"} and
             loaded["status"] == "LOADED" and loaded["version"] == "2026.8" and
             loaded["load_method"] == "ISOLATED_SPEC_PINNED_INIT_BYTES", "old_probe_identity")
        source = staged._windows_path(loaded["source_root"])
        need(OLD_PROJECT == source or OLD_PROJECT in source.parents, "old_probe_source_outside_project")
        need(staged._windows_path(loaded["module_file"]) == source / "freqtrade/__init__.py" and
             staged._windows_path(loaded["prefix"]) == prefix and
             staged._windows_path(loaded["python"]) == python and loaded["source_pins"] == pins,
             "old_probe_identity_or_pins")
        trace.roots.insert(0, ("old_loaded_source", staged._local_path(str(source))))
        trace.stage("old_loaded_source_recheck")
        for name, pin in pins.items():
            need(time.monotonic() - started <= 15, "old_probe_wall_budget")
            reads.file(staged._local_path(str(source / name)), MAX_FILE, expected=pin)
        reads.file(staged._local_path(str(python)), 32 * 1024 ** 2, expected=python_info["sha256"])
        need(time.monotonic() - started <= 15, "old_probe_wall_budget")
        receipt.update(status="VALIDATED_THIS_PREPARATION", loaded=loaded)
        return source
    except BaseException as exc:
        if type(getattr(exc, "process_result", None)) is dict:
            # Provider exception metadata contains no stdout or environment; never infer pipe success.
            metadata = {k: exc.process_result.get(k) for k in
                        ("returncode", "timeout", "tree_exit_confirmed", "tree_exit_receipt")}
            if len(canonical(metadata)) <= 8192:
                receipt["exception_process_result"] = document(canonical(metadata))
        receipt["failure_reason"] = str(exc) if type(exc) is CoreMaintenanceError else type(exc).__name__
        raise
    finally:
        receipt["elapsed_seconds"] = round(time.monotonic() - started, 6)


def prepare_maintenance(task_id, params, *, worker, diagnostic=None):
    """Read only plus one fixed old-C load probe; no mkdir or Cloud/engine invocation.

Physical package: freqtrade-core-r2/{delivery-manifest.json,<complete actual
namespace-relative custody>}, all included in worker_release_manifest.json.
"""
    trace = diagnostic if diagnostic is not None else _PreparationTrace(worker)
    trace.stage("validate_contract")
    validate_params(params)
    trace.stage("platform")
    need(platform.system() == "Windows", "native_windows_preparation_only")
    package = Path(__file__).resolve().parent
    need(package == Path(observation.__file__).resolve().parent, "module_package_mismatch")
    reads = _preparation_reads(trace)
    trace.stage("package_manifest")
    manifest, manifest_info = reads.document(package / "worker_release_manifest.json", MAX_FILE)
    trace.stage("package_identity")
    identity = worker._identity_from_manifest(manifest, status="core_maintenance", package_dir=package)
    context = current_context(task_id, worker, identity)
    trace.value.update(identity_validated=True, package_hash=context[2], manifest_identity=context[4])
    trace.stage("package_delivery")
    def packaged(name, pin=None):
        rows = [r for r in manifest["files"] if r.get("path") == name]
        need(len(rows) == 1 and (pin is None or rows[0]["sha256"] == pin), "core_package_file_unbound")
        return reads.file(package / name, MAX_FILE, capture=True, expected=rows[0]["sha256"])[1]
    packaged(Path(__file__).name)
    for name, pin in TREE_PROVIDER_PINS.items():
        packaged(name, pin)
    delivery = Delivery.parse(document(packaged(DELIVERY_FILE)))
    need(delivery.namespace in (BRIDGE_PREFIX, R4_PREFIX), "historical_delivery_has_no_outer")
    packaged(OUTER_FILE, delivery.outer_sha256)
    raw = packaged("freqtrade-core-r2/delivery-manifest.json", delivery.manifest_sha256)
    files = {}
    manifest_members = _manifest_members(document(raw), delivery.namespace)
    for name, row in manifest_members.items():
        need(row["path"].startswith(delivery.namespace), "delivery_path")
        need(re.fullmatch(r"[A-Za-z0-9_./-]+", name) is not None and
             not PurePosixPath(name).is_absolute() and
             all(p not in ("", ".", "..") for p in name.split("/")),
             "delivery_path")
        files[name] = packaged("freqtrade-core-r2/" + name, row["sha256"])
    profiles = validate_delivery(raw, files, delivery)
    trace.stage("observation_package_inputs")
    policy, request, receipt, contract, candidate, sources = observation._package_inputs(worker, reads)
    trace.roots.insert(0, ("candidate", staged._local_path(str(candidate))))
    trace.stage("candidate_observation")
    observed = observation._candidate_observation(policy, request, receipt, contract, candidate, sources, reads)
    trace.stage("candidate_ready")
    state, ready = reads.document(staged._local_path(str(candidate)) / "state.json", 1024 ** 2,
                                  expected=observed["ready_sha256"])
    trace.stage("runtime_binding")
    route = binding.resolve_runtime_binding(binding.PROFILE, policy=policy, request=request,
                                            receipt=receipt, ready_state=state, task_id=task_id)
    records = []
    for version, source, prefix in (("2026.8", OLD_REPO, OLD_REPO / ".venv"),
                                    ("2026.9", candidate / "repo", candidate / ".venv")):
        python = prefix / "Scripts/python.exe"
        trace.stage("runtime_interpreter_" + version)
        info, _ = reads.file(staged._local_path(str(python)), 32 * 1024 ** 2)
        if version == "2026.8":
            trace.stage("old_probe_claim_recheck")
            fresh = worker._identity_from_manifest(manifest, status="core_maintenance", package_dir=package)
            need(current_context(task_id, worker, fresh) == context, "claim_or_package_changed")
            source = _probe_old_runtime(task_id, context, profiles[version]["pins"], info,
                                        candidate, reads, trace)
            trace.stage("old_probe_claim_postcheck")
            fresh = worker._identity_from_manifest(manifest, status="core_maintenance", package_dir=package)
            need(current_context(task_id, worker, fresh) == context, "claim_or_package_changed")
        trace.stage("runtime_source_" + version)
        for rel, pin in profiles[version]["pins"].items():
            reads.file(staged._local_path(str(source / rel)), MAX_FILE, expected=pin)
        records.append(RuntimeRecord(version, str(python), info["sha256"], str(source), str(prefix)))
    trace.stage("final_package_recheck")
    reads.file(package / "worker_release_manifest.json", MAX_FILE, expected=manifest_info["sha256"])
    fresh = worker._identity_from_manifest(manifest, status="core_maintenance", package_dir=package)
    need(current_context(task_id, worker, fresh) == context, "claim_or_package_changed")
    trace.stage("final_ready_recheck")
    reads.file(staged._local_path(str(candidate)) / "state.json", 1024 ** 2, expected=ready["sha256"])
    trace.stage("candidate_lock_recheck")
    observation._no_lock(staged._local_path(str(candidate)))
    trace.stage("prepared")
    return MaintenancePlan(task_id, *context, ready["sha256"], route["workspace"],
                           "qf-ft-core-" + digest(canonical([task_id, *context]))[:32], tuple(records), delivery)


def _archive(files):
    need(type(files) is dict and len(files) <= 64, "artifact_count")
    total, result = 0, []
    for name, raw in sorted(files.items()):
        need(type(name) is str and re.fullmatch(r"[A-Za-z0-9_./-]{1,180}", name) and
             not name.startswith("/") and all(p not in ("", ".", "..") for p in name.split("/")),
             "artifact_path")
        need(type(raw) is bytes and len(raw) <= MAX_FILE, "artifact_file_bound")
        total += len(raw)
        need(total <= MAX_TOTAL, "artifact_total_bound")
        result.append({"path": name, "size_bytes": len(raw), "sha256": digest(raw),
                       "content_base64": base64.b64encode(raw).decode("ascii")})
    return result


def consume_outcome(plan, *, final_return, final_exception, artifacts, include_bytes=True):
    """Consume adapter-captured originals, never task-supplied records.

The caller inventories originals and rejects symlinks/reparse points/hardlinks.
A dict alone cannot prove filesystem completeness or tree exit.
All supplied originals are preserved on validation failure, within stated bounds.
"""
    result = {"contract": CONTRACT, "status_ok": False, "phase": "HELD",
              "financial_status": "HELD", "financial_gate_passed": False,
              "economic_evidence": False, "daily_capacity": "NOT_MEASURED_DO_NOT_EXTRAPOLATE",
              "runtime_qualified": False, "qualification_gaps": list(QUALIFICATION_GAPS)}
    try:
        result["artifacts"] = _archive(artifacts)
        if not include_bytes:
            for record in result["artifacts"]:
                record.pop("content_base64")
        result["final_exception_type"] = type(final_exception).__name__ if final_exception is not None else None
        need(len(canonical(final_return)) <= MAX_FILE, "final_return_bound")
        result["final_return"] = document(canonical(final_return))
        need(final_exception is None, "parent_raised")
        need(type(plan) is MaintenancePlan and len(plan.runtimes) == 2 and
             tuple(r.version for r in plan.runtimes) == ("2026.8", "2026.9"), "plan_runtime_order")
        need(type(final_return) is dict and final_return.get("schema") == SCHEMA and
             final_return.get("status") == "COMPLETE_SYNTHETIC_CORE_ENGINEERING" and
             final_return.get("economic_evidence") is False and
             final_return.get("production_execution") is False, "parent_not_complete")
        need(document(artifacts["receipt.json"]) == final_return, "final_return_disk_mismatch")
        groups = final_return.get("comparisons")
        need(type(groups) is list and len(groups) == 6, "comparison_group_count")
        for group, key in zip(groups, GROUPS):
            need(type(group.get("rows")) is int and type(group.get("repeat")) is int
                 and (group["rows"], group["repeat"]) == key, "comparison_group_identity")
            equal = group.get("exact_native_equal")
            need(type(equal) is dict and set(equal) == set(EQUAL_KEYS) and
                 all(equal[k] is True for k in EQUAL_KEYS), "exact_native_equality_required")
        slots = final_return.get("slots")
        need(type(slots) is list and len(slots) == 2, "slot_count")
        runs, required = [], {"receipt.json"}
        for slot, runtime in zip(slots, plan.runtimes):
            version = runtime.version
            need(slot.get("version") == version and slot.get("status") == "COLLECTED"
                 and slot.get("exit_confirmed") is True and type(slot.get("exit_code")) is int
                 and slot["exit_code"] == 0, "child_exit_unconfirmed")
            base = version + "/"
            required.update(base + name for name in ("capsule.json", "result.json", "stdout.txt", "stderr.txt",
                                                      "strategy/qf_freqtrade_engineering_strategy.py"))
            child_raw = artifacts[base + "result.json"]
            need(digest(child_raw) == slot.get("result_sha256"), "child_result_pin")
            child = document(child_raw)
            need(child.get("schema") == SCHEMA and child.get("complete") is True and
                 child.get("status") == "COMPLETE_SYNTHETIC_CORE_ENGINEERING" and
                 child.get("runtime") == asdict(runtime) and child.get("recipe_id") == INPUT_ID,
                 "child_terminal_or_identity")
            need(child.get("economic_evidence") is False and child.get("production_execution") is False
                 and child.get("full_core_backtest") is True and child.get("cache") == "none"
                 and child.get("audit_events") == [], "child_scope_or_audit")
            need(document(artifacts[base + "capsule.json"]) ==
                 {"runtime": asdict(runtime), "module_sha256": dict(plan.delivery.runtime_pins)["qf_freqtrade_backtesting_compare.py"]},
                 "capsule_identity")
            need(digest(artifacts[base + "strategy/qf_freqtrade_engineering_strategy.py"]) ==
                 dict(plan.delivery.runtime_pins)["qf_freqtrade_engineering_strategy.py"], "strategy_identity")
            exports = child.get("runs")
            need(type(exports) is list and len(exports) == 6, "child_run_count")
            decoded = []
            for entry, (rows, repeat) in zip(exports, GROUPS):
                path = f"exports/rows-{rows}-repeat-{repeat}.json"
                required.add(base + path)
                raw = artifacts[base + path]
                need(entry.get("path") == path and entry.get("sha256") == digest(raw) and
                     type(entry.get("size_bytes")) is int and entry["size_bytes"] == len(raw), "native_export_pin")
                run = document(raw)
                need(type(run.get("rows")) is int and type(run.get("repeat")) is int and
                     (run["rows"], run["repeat"]) == (rows, repeat), "native_export_identity")
                need(run.get("complete_engine_path") is True and run.get("database_use") is False
                     and run.get("economic_evidence") is False and run.get("cache") == "none",
                     "native_export_scope")
                trades, frame, diagnostics = (run.get(k) for k in
                    ("native_trade_list", "native_result_dataframe", "diagnostics"))
                need(all(type(value) is list for value in (trades, frame, diagnostics))
                     and 0 < len(trades) == len(frame) == len(diagnostics) <= rows
                     and all(d.get("consistent") is True for d in diagnostics), "native_export_contract")
                decoded.append(run)
            runs.append(decoded)
        need(set(artifacts) == required, "artifact_inventory_mismatch")
        for old, new in zip(*runs):
            need(all(k in old and k in new and canonical(old[k]) == canonical(new[k]) for k in EQUAL_KEYS),
                 "native_exports_disagree")
        result.update(status_ok=True, phase="SYNTHETIC_COMPARISON_ONLY_NOT_RUNTIME_ACCEPTANCE")
    except (CoreMaintenanceError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        result["failure_reason"] = str(exc) if isinstance(exc, CoreMaintenanceError) else "OUTCOME_INVALID"
    return result


def _read(path, limit=MAX_FILE):
    staged._assert_plain(path)
    before = path.stat()
    need(stat.S_ISREG(before.st_mode) and before.st_size <= limit, "file_bound")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        need((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), "open_race")
        raw = stream.read(limit + 1)
    staged._assert_plain(path)
    after = path.stat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(identity(before) == identity(after) and len(raw) == before.st_size <= limit, "read_race")
    return raw


def _write_once(path, raw, limit=MAX_FILE + 65536):
    """Exclusive file; a failed write remains evidence, never an automatic retry."""
    need(type(raw) is bytes and len(raw) <= limit, "write_bound")
    staged._assert_plain(path)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _capsule(plan):
    binding_record = {"contract": CONTRACT, "task_id": plan.task_id, "claim_id": plan.claim_id,
        "worker_generation": plan.generation, "package_hash": plan.package_hash,
        "source_hash": plan.source_hash, "manifest_identity": plan.manifest_identity,
        "ready_sha256": plan.ready_sha256}
    return {"schema": "qf_core_outer_capsule_v1", "binding": binding_record,
            "request": plan.core_request(), "runtime_records": [asdict(r) for r in plan.runtimes],
            "workspace_root": plan.workspace_root,
            "delivery": {"runtime_pins": dict(plan.delivery.runtime_pins)}}


def _recheck(plan, worker, diagnostic=None):
    def read(path, limit=MAX_FILE):
        if diagnostic is None:
            return _read(path, limit)
        return diagnostic.call(path, "recheck_read", _read, limit)
    package = Path(__file__).resolve().parent
    manifest_raw = read(package / "worker_release_manifest.json")
    manifest = document(manifest_raw)
    identity = worker._identity_from_manifest(manifest, status="core_maintenance", package_dir=package)
    need(current_context(plan.task_id, worker, identity) ==
         (plan.claim_id, plan.generation, plan.package_hash, plan.source_hash, plan.manifest_identity),
         "claim_or_package_changed")
    for name in (Path(__file__).name, OUTER_FILE, DELIVERY_FILE,
                 "qf_freqtrade_candidate_health.py", "qf_process_scope.py"):
        rows = [r for r in manifest["files"] if r.get("path") == name]
        need(len(rows) == 1, "package_pin_missing")
        raw = read(package / name)
        need(digest(raw) == rows[0]["sha256"], "package_file_drift")
        if name in TREE_PROVIDER_PINS:
            need(digest(raw) == TREE_PROVIDER_PINS[name], "tree_provider_changed")
        if name == OUTER_FILE:
            need(digest(raw) == plan.delivery.outer_sha256, "outer_changed")
        if name == DELIVERY_FILE:
            need(Delivery.parse(document(raw)).policy() == plan.delivery.policy(), "delivery_changed")
    closure = package / "freqtrade-core-r2/runtime/worker"
    for name, pin in plan.delivery.runtime_pins:
        need(digest(read(closure / name)) == pin, "closure_changed")
    profiles = document(read(closure / "qf_freqtrade_backtesting_profiles.json"))
    for runtime in plan.runtimes:
        need(digest(read(staged._local_path(runtime.python), 32 * 1024 ** 2)) ==
             runtime.python_sha256, "interpreter_changed")
        for name, pin in profiles[runtime.version]["pins"].items():
            need(digest(read(staged._local_path(str(PureWindowsPath(runtime.source_root) / name)))) ==
                 pin, "source_changed")
    candidate = staged._local_path(str(PureWindowsPath(plan.runtimes[1].sys_prefix).parent))
    need(digest(read(candidate / "state.json", 1024 ** 2)) == plan.ready_sha256, "ready_changed")
    observation._no_lock(candidate)
    need(read(package / "worker_release_manifest.json") == manifest_raw, "manifest_changed")


def upload_receipt_matches(receipt, *, sha256, size_bytes):
    """Main calls only on original uploader responses, never task-supplied receipts."""
    return (type(receipt) is dict and receipt.get("status") == "stored" and
            type(receipt.get("file_id")) is str and bool(receipt["file_id"].strip()) and
            receipt["file_id"] != "duplicate_local" and receipt.get("evidence_id") != "duplicate_local" and
            type(receipt.get("size_bytes")) is int and receipt["size_bytes"] == size_bytes and
            type(size_bytes) is int and size_bytes >= 0 and
            type(sha256) is str and re.fullmatch("[0-9a-f]{64}", sha256) is not None and
            receipt.get("content_sha256") == sha256)


def _validated_tree_receipt(process):
    """Only the pinned bounded_process invocation supplies this parent-owned proof."""
    need(type(process) is dict and process.get("tree_exit_confirmed") is True, "tree_flag_missing")
    receipt = process.get("tree_exit_receipt")
    need(type(receipt) is dict and set(receipt) == {
        "schema", "platform", "status", "tree_exit_confirmed", "containment_established",
        "root_returncode", "root_exit_confirmed", "active_processes", "query_method", "query_count",
        "query_error", "termination_requested", "termination_succeeded", "termination_error",
        "close_succeeded", "close_error", "cleanup_timeout_seconds", "cleanup_elapsed_seconds",
        "cleanup_timed_out"}, "tree_receipt_schema")
    need(receipt["schema"] == "qf_process_scope_exit_v1" and
         receipt["platform"] == "windows_job" and receipt["status"] == "CONFIRMED" and
         receipt["query_method"] ==
         "QueryInformationJobObject:JobObjectBasicAccountingInformation.ActiveProcesses", "tree_query_identity")
    need(all(receipt[k] is True for k in ("tree_exit_confirmed", "containment_established",
         "root_exit_confirmed", "termination_requested", "termination_succeeded", "close_succeeded"))
         and receipt["cleanup_timed_out"] is False, "tree_cleanup_unconfirmed")
    need(type(receipt["active_processes"]) is int and receipt["active_processes"] == 0 and
         type(receipt["query_count"]) is int and 1 <= receipt["query_count"] <= 151,
         "tree_active_not_observed_zero")
    need(type(process.get("returncode")) is int and type(process.get("timeout")) is bool and
         type(receipt["root_returncode"]) is int and
         receipt["root_returncode"] == process["returncode"], "tree_root_mismatch")
    need(all(receipt[k] is None for k in ("query_error", "termination_error", "close_error")),
         "tree_provider_error")
    for key in ("cleanup_timeout_seconds", "cleanup_elapsed_seconds"):
        value = receipt[key]
        need(type(value) in (int, float) and math.isfinite(value) and value >= 0, "tree_cleanup_duration")
    need(receipt["cleanup_timeout_seconds"] <= 2, "tree_cleanup_budget")
    return document(canonical(receipt))


def _record_process_proof(result, process):
    """Keep bounded exception metadata too; tree cleanup never clears a runner error."""
    try:
        need(type(process) is dict, "process_metadata_missing")
        raw = canonical({k: process.get(k) for k in
            ("returncode", "timeout", "tree_exit_confirmed", "tree_exit_receipt")})
        need(len(raw) <= 8192, "process_metadata_bound")
        result["process_result"] = document(raw)
        result["tree_exit_receipt"] = _validated_tree_receipt(process)
        result["tree_exit_confirmed"] = True
        result["qualification_gaps"] = [g for g in result["qualification_gaps"]
                                        if g != "OWNED_TREE_EXIT_PROOF_NOT_VALIDATED"]
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        result["tree_exit_confirmed"] = None
        result["tree_exit_receipt"] = None
        if "OWNED_TREE_EXIT_PROOF_NOT_VALIDATED" not in result["qualification_gaps"]:
            result["qualification_gaps"].append("OWNED_TREE_EXIT_PROOF_NOT_VALIDATED")


def maintenance_settlement_matches(result, archive_receipt, summary_receipt, *, summary_sha256,
                                   summary_size_bytes):
    """Main-only settlement check, not a task input or a financial/runtime acceptance grant."""
    try:
        need(result["phase"] == "HELD_ORIGINAL_TRANSFER" and "failure_reason" not in result and
             result["local_result_persisted"] is True and
             result["qualification_gaps"] == ["ORIGINAL_UPLOADER_RECEIPT_NOT_YET_SUPPLIED"],
             "settlement_state_inconsistent")
        need(result["contract"] == CONTRACT and result["execution_checks_passed"] is True and
             result["comparison_compatible"] is True and result["tree_exit_confirmed"] is True and
             result["pipe_exit_confirmed"] is True and result["inventory_complete"] is True and
             result["outcome_kind"] == "RETURN" and result["errors"] == [] and
             type(result["returncode"]) is int and result["returncode"] == 0 and
             result["timeout"] is False, "execution_not_confirmed")
        _validated_tree_receipt(result["process_result"])
        capsule = result["artifact_capsule"]
        return (capsule["inventory_complete"] is True and capsule["snapshot_only"] is False and
                upload_receipt_matches(archive_receipt, sha256=capsule["sha256"], size_bytes=capsule["size_bytes"]) and
                upload_receipt_matches(summary_receipt, sha256=summary_sha256, size_bytes=summary_size_bytes))
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return False


def _snapshot(root, deadline, *, max_files=64, max_bytes=MAX_TOTAL, file_limit=MAX_FILE):
    """Bounded, stable-file snapshot. Not a claim of process-tree quiescence."""
    files, errors, count, total = {}, [], 0, 0
    pending = [root]
    try:
        staged._assert_plain(root)
        need(root.is_dir(), "artifact_root_missing")
        while pending:
            need(time.monotonic() < deadline, "collection_deadline")
            directory = pending.pop()
            staged._assert_plain(directory)
            with os.scandir(directory) as entries:
                for entry in entries:
                    count += 1
                    need(count <= 256, "artifact_entry_bound")
                    need(time.monotonic() < deadline, "collection_deadline")
                    path = Path(entry.path)
                    name = path.relative_to(root).as_posix()
                    need(re.fullmatch(r"[A-Za-z0-9_./-]{1,180}", name) is not None and
                         len(path.relative_to(root).parts) <= 8, "artifact_path")
                    staged._assert_plain(path)
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(path)
                    else:
                        need(len(files) < max_files, "artifact_count")
                        raw = _read(path, min(file_limit, max_bytes - total))
                        total += len(raw)
                        files[name] = raw
    except (OSError, ValueError) as exc:
        errors.append(str(exc) if type(exc) is CoreMaintenanceError else type(exc).__name__)
    return files, errors


def _outcome(raw, capsule_sha):
    need(len(raw) <= MAX_FILE + 65536, "outcome_bound")
    value = document(raw)
    need(type(value) is dict and set(value) == {"schema", "capsule_sha256", "kind",
         "final_return", "exception_type", "call_seconds"}, "outcome_schema")
    need(value["schema"] == "qf_core_outer_outcome_v1" and
         value["capsule_sha256"] == capsule_sha, "outcome_identity")
    seconds = value["call_seconds"]
    need(type(seconds) in (int, float) and math.isfinite(seconds) and seconds >= 0, "outcome_duration")
    if value["kind"] == "RETURN":
        need(type(value["final_return"]) is dict and value["exception_type"] is None, "return_shape")
    elif value["kind"] == "EXCEPTION":
        need(value["final_return"] is None and type(value["exception_type"]) is str and
             re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", value["exception_type"]), "exception_shape")
    else:
        need(value["kind"] == "UNKNOWN" and value["final_return"] is None and
             value["exception_type"] is None, "unknown_shape")
    return value


def _bundle(attempt, core, outer, result):
    files = {"core/" + k: v for k, v in core.items()}
    files.update({"outer/" + k: v for k, v in outer.items()})
    inventory = {"schema": "qf_core_artifact_inventory_v1", "result": result,
        "files": [{"path": k, "size_bytes": len(v), "sha256": digest(v)} for k, v in sorted(files.items())]}
    files["inventory.json"] = canonical(inventory)
    need(sum(map(len, files.values())) <= MAX_CAPSULE - 65536, "capsule_total_bound")
    with io.BytesIO() as buffer:
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
            for name, raw in sorted(files.items()):
                archive.writestr(name, raw)
        raw = buffer.getvalue()
    path = attempt / "artifacts.zip"
    _write_once(path, raw, MAX_CAPSULE)
    need(digest(_read(path, MAX_CAPSULE)) == digest(raw), "capsule_readback")
    return {"path": str(path), "sha256": digest(raw), "size_bytes": len(raw),
            "inventory_complete": result["inventory_complete"],
            "snapshot_only": result["tree_exit_confirmed"] is not True}


def _execute(plan, worker, result, deadline, diagnostic=None):
    trace = diagnostic if diagnostic is not None else _PreparationTrace(worker)
    trace.stage("execution_budget")
    need(time.monotonic() + OUTER_SECONDS + 15 < deadline, "insufficient_remaining_budget")
    need(re.fullmatch("[0-9a-f]{64}", plan.delivery.outer_sha256), "outer_delivery_unpublished")
    trace.stage("pre_workspace_recheck")
    _recheck(plan, worker, diagnostic=trace)
    root = staged._local_path(plan.workspace_root)
    trace.roots.insert(0, ("task_workspace", root))
    trace.stage("workspace_create")
    staged._assert_plain(root)
    trace.call(root, "mkdir", lambda p: p.mkdir(parents=True, exist_ok=True))
    attempt, run_dir = root / (plan.run_name + "-outer"), root / plan.run_name
    staged._assert_plain(attempt)
    staged._assert_plain(run_dir)
    need(not run_dir.exists(), "existing_run_no_retry")
    trace.call(attempt, "mkdir_exclusive", lambda p: p.mkdir())
    result["workspace_attempt"] = str(attempt)
    home = attempt / "home"
    trace.call(home, "mkdir", lambda p: p.mkdir())
    capsule = canonical(_capsule(plan))
    trace.stage("workspace_capsule")
    trace.call(attempt / "capsule.json", "write_once", _write_once, capsule, 65536)
    trace.stage("workspace_intent")
    trace.call(attempt / "intent.json", "write_once", _write_once, canonical({"schema": "qf_core_intent_v1",
        "binding": _capsule(plan)["binding"], "capsule_sha256": digest(capsule),
        "outer_sha256": plan.delivery.outer_sha256, "automatic_retry": False}))
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    env.update({k: str(home) for k in ("TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")})
    env["PATH"] = str(PureWindowsPath(env.get("SystemRoot", r"C:\Windows")) / "System32")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    argv = [plan.runtimes[0].python, "-I", "-B", str(Path(__file__).resolve().parent / OUTER_FILE),
            "--fixed-core-child", str(attempt / "capsule.json"), digest(capsule)]
    process, errors = {}, []
    try:
        trace.stage("pre_launch_recheck")
        _recheck(plan, worker, diagnostic=trace)
        need(time.monotonic() + OUTER_SECONDS + 10 < deadline, "insufficient_remaining_budget")
        trace.stage("bounded_process")
        result["launch_attempted"] = True
        result["engine_run"] = None
        process = bounded_process(argv, cwd=attempt, env=env, timeout=OUTER_SECONDS,
                                  capture_full=True, require_tree_exit=True)
        need(type(process) is dict, "runner_shape")
        _record_process_proof(result, process)
        for name in ("stdout", "stderr"):
            value = process.get("_" + name + "_full")
            need(type(value) is str, "runner_capture_missing")
            # The existing provider decodes pipes with replacement; these are NOT raw pipe bytes.
            _write_once(attempt / (name + ".txt"), value.encode("utf-8"), 3 * 256 * 1024)
        result["pipe_capture"] = "PROVIDER_UTF8_DECODED_NOT_RAW"
        result["pipe_exit_confirmed"] = True  # Pinned provider returns only after its pipe guards pass.
        need(type(process.get("returncode")) is int and type(process.get("timeout")) is bool,
             "runner_terminal_shape")
        result["returncode"], result["timeout"] = process["returncode"], process["timeout"]
        need(process["returncode"] == 0 and process["timeout"] is False, "runner_failed_or_timeout")
    except BaseException as exc:
        if hasattr(exc, "process_result"):
            process = exc.process_result
            _record_process_proof(result, process)
        errors.append("RUNNER:" + type(exc).__name__)
    try:
        _recheck(plan, worker)
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        errors.append("POSTCHECK:" + type(exc).__name__)
    core, capture_errors = _snapshot(run_dir, deadline)
    outer, outer_errors = _snapshot(attempt, deadline, max_files=16,
                                    max_bytes=7 * 1024 ** 2, file_limit=MAX_FILE + 65536)
    errors.extend("CORE:" + e for e in capture_errors)
    errors.extend("OUTER:" + e for e in outer_errors)
    result["inventory_complete"] = not capture_errors and not outer_errors
    try:
        need(outer["capsule.json"] == capsule, "input_capsule_changed")
        outcome = _outcome(outer["call-outcome.json"], digest(capsule))
        result["outcome_kind"] = outcome["kind"]
        result["final_exception_type"] = outcome["exception_type"]
        returned = outcome["final_return"]
        comparison = consume_outcome(plan, final_return=returned,
            final_exception=None if outcome["kind"] == "RETURN" else RuntimeError(),
            artifacts=core, include_bytes=False)
        result["comparison_compatible"] = (comparison["status_ok"] is True and
            process.get("returncode") == 0 and type(process.get("returncode")) is int and
            process.get("timeout") is False and not errors)
        if not comparison["status_ok"]:
            errors.append("COMPARISON:" + comparison.get("failure_reason", "NOT_VALIDATED"))
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        errors.append("OUTCOME:" + type(exc).__name__)
    result["execution_checks_passed"] = (not errors and result["comparison_compatible"] is True and
        result["inventory_complete"] is True and result["tree_exit_confirmed"] is True and
        result["pipe_exit_confirmed"] is True)
    result["phase"] = ("UNKNOWN_EXECUTION" if errors else
                       "HELD_ORIGINAL_TRANSFER" if result["execution_checks_passed"] else
                       "HELD_TREE_EXIT_AND_TRANSFER")
    result["errors"] = errors
    if errors:
        result["failure_reason"] = "EXECUTION_CHECKS_FAILED"
        result["qualification_gaps"].append("EXECUTION_CHECKS_FAILED")
    result["artifact_capsule"] = _bundle(attempt, core, outer, result)
    try:
        # Disk snapshot cannot attest its own fsync; only the successful return may do so.
        _write_once(attempt / "result.json", canonical(result))
    except BaseException:
        result["qualification_gaps"].append("LOCAL_RESULT_PERSISTENCE_FAILED")
        raise
    result["local_result_persisted"] = True


def run_maintenance(task_id, params, *, worker):
    """Fixed bounded route. Returns an archive path; original uploader remains Main-owned."""
    deadline = time.monotonic() + TOTAL_SECONDS
    result = {"contract": CONTRACT, "status_ok": False, "phase": "HELD_PREPARATION",
        "engine_run": False, "launch_attempted": False, "comparison_compatible": False,
        "tree_exit_confirmed": None, "tree_exit_receipt": None, "pipe_exit_confirmed": None,
        "execution_checks_passed": False, "local_result_persisted": False,
        "original_transfer_confirmed": None,
        "inventory_complete": False, "financial_status": "HELD", "financial_gate_passed": False,
        "economic_evidence": False, "runtime_qualified": False, "automatic_retry": False,
        "daily_capacity": "NOT_MEASURED_DO_NOT_EXTRAPOLATE",
        "qualification_gaps": list(QUALIFICATION_GAPS), "os_sandbox_claimed": False}
    try:
        trace = _PreparationTrace(worker)
        result["preparation_diagnostic"] = trace.value
        plan = prepare_maintenance(task_id, params, worker=worker, diagnostic=trace)
        result["binding"] = _capsule(plan)["binding"]
        _execute(plan, worker, result, deadline, diagnostic=trace)
    except BaseException as exc:
        # Cancellation and persistence errors preserve originals, never a stale settlement grant.
        result["execution_checks_passed"] = False
        result["local_result_persisted"] = False
        result["status_ok"] = result["runtime_qualified"] = False
        result["phase"] = "UNKNOWN_EXECUTION" if result["launch_attempted"] else "HELD_PREPARATION"
        result["failure_reason"] = str(exc) if type(exc) is CoreMaintenanceError else type(exc).__name__
        result.setdefault("errors", []).append("ADAPTER:" + result["failure_reason"])
        result["qualification_gaps"].append("ADAPTER_EXECUTION_FAILED")
        result["originals_retained"] = True if result.get("workspace_attempt") else None
    if result["launch_attempted"]:
        result["engine_run"] = None  # Launch alone does not prove engine execution.
    return result
