"""Read-only custody observation of the one original Windows candidate.

Integration: collect_candidate_observation(params, worker=worker,
run_process=worker._run_process) returns a secret-safe evidence dict. The caller
uses its existing result/evidence finalizer. There is no installer, task bus,
engine invocation, outbox flush, or filesystem write here.

Task params: {"candidate_observation": CONTRACT}, plus only the ingestion
guards live_forbidden/deploy_forbidden (strict boolean True). Paths, receipt,
claim, generation, READY hash and policies cannot come from task params.

The authenticated Worker package must contain this module, staged and runtime
binding modules, plus the two ORIGINAL byte-for-byte files REQUEST_FILE and
RECEIPT_FILE, in worker_release_manifest.json. Existing packaged policy/source
files remain unchanged. The request is original worker136-install-request.json;
the receipt is original b2709...json. Do not reserialize either file.

runtime_binding has independent QUALIFIED_PURE_MODULE_FOR_CONTROLLED_INTEGRATION_ONLY
review status, not native qualification; only its pure identity/receipt
validation is reused. A freshly measured READY hash is an observation, NOT a
previously accepted pin. No claim of current import/pip-check or independent
acceptance is made. Never call read_runtime_binding with this fresh hash as
though it were accepted custody. Concurrent installers must be excluded by
the existing governance; lock/state rechecks detect, not prevent, mutation.
"""

import hashlib
import json
import os
import platform
import re
import stat
import sys
import time
from pathlib import Path, PurePosixPath, PureWindowsPath

import qf_freqtrade_staged_upgrade as staged
import qf_freqtrade_runtime_binding as binding


CONTRACT = "freqtrade-2026.9-onsite-001-readiness-v1"
REQUEST_FILE = "freqtrade-staged/original-install-request.json"
RECEIPT_FILE = "freqtrade-staged/original-install-receipt.json"
REQUEST_SHA256 = "555609614883f3d7a7f1e5a3a28b554dbc93e3f7394f677331ece64a310022fb"
RECEIPT_SHA256 = "b2709dee837e2d27b453bab502f8a8c999c8fe04e9c47853d0c3cd9bcd09178f"
IDENTITY = "e31076b6e307a26c14a7cf6df12bdfb4992a5f3aea2f8199a6219513cd0a1506"
TASK_ID = "qf-ft-upgrade-capacity-20261007-candidate-install-001"
CLAIM_ID = "0150b13b5ec8466ca88818d378a857b5"
GENERATION = "34ea8f618e4147a49be6b87aca1d1e1d"
NODE_ID = "local-01"
WORKER_ROOT = PureWindowsPath(r"C:\quant-fabric\workers\local-01")
SOURCE_COUNT = 417
MAX_BYTES = 96 * 1024 ** 2
MAX_SECONDS = 90
MAX_SOURCE_ENTRIES = 2048
MAX_OUTBOX_ENTRIES = 512
MAX_OUTBOX_MATCHES = 16


class ObservationError(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise ObservationError(reason)


def validate_params(params):
    allowed = {"candidate_observation", "live_forbidden", "deploy_forbidden"}
    _need(isinstance(params, dict) and set(params) <= allowed and
          params.get("candidate_observation") == CONTRACT, "fixed_observation_contract_required")
    _need(all(params[key] is True for key in ("live_forbidden", "deploy_forbidden") if key in params),
          "boolean_true_envelope_guards_required")


class _Reads:
    def __init__(self):
        self.started = time.monotonic()
        self.bytes = 0
        self.policy_pointer_bytes = 0
        self.pending_read = None

    def tick(self):
        _need(time.monotonic() - self.started <= MAX_SECONDS, "observation_time_limit")

    def inspect(self, path, limit, category):
        self.tick()
        self.pending_read = {"category": category, "limit_bytes": limit}
        staged._assert_plain(path)
        before = path.lstat()
        self.pending_read.update(size_bytes=before.st_size,
                                 regular_file=stat.S_ISREG(before.st_mode))
        _need(stat.S_ISREG(before.st_mode) and before.st_size <= limit, "nonregular_or_oversized_file")
        return before

    def file(self, path, limit, *, capture=False, expected=None, category="bounded_file"):
        before = self.inspect(path, limit, category)
        digest, chunks, count = hashlib.sha256(), [], 0
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            _need((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), "file_changed_during_open")
            for chunk in iter(lambda: stream.read(min(1024 * 1024, limit + 1)), b""):
                self.tick()
                count += len(chunk)
                self.bytes += len(chunk)
                _need(count <= limit and self.bytes + self.policy_pointer_bytes <= MAX_BYTES,
                      "observation_byte_limit")
                digest.update(chunk)
                if capture:
                    chunks.append(chunk)
        staged._assert_plain(path)
        after = path.lstat()
        key = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
        _need(key(before) == key(after) and count == before.st_size, "file_changed_during_read")
        sha = digest.hexdigest()
        _need(expected is None or sha == expected, "file_hash_mismatch")
        self.pending_read = None
        return {"size_bytes": count, "sha256": sha}, b"".join(chunks)

    def document(self, path, limit, expected=None):
        info, raw = self.file(path, limit, capture=True, expected=expected)
        return json.loads(raw, object_pairs_hook=staged._unique_json), info


def _package_inputs(worker, reads):
    package = Path(staged.__file__).resolve().parent
    _need(Path(__file__).resolve().parent == package and Path(binding.__file__).resolve().parent == package,
          "collector_module_package_mismatch")
    manifest_path = package / "worker_release_manifest.json"
    manifest, manifest_info = reads.document(manifest_path, 4 * 1024 ** 2)
    entries = manifest.get("files")
    _need(isinstance(entries, list) and len(entries) <= 512, "package_inventory_limit")
    # Activation retains previous_release recursively. Do not hash that history
    # a second time: the existing loader validates the CURRENT pointer bindings.
    # Its read is reserved against the shared budget, not a small pointer cap.
    pointer = worker.work_dir / "active_worker_release.json"
    before = reads.inspect(pointer, MAX_BYTES - reads.bytes, "active_worker_release_pointer")
    reads.policy_pointer_bytes = before.st_size
    policy = staged.load_packaged_policy(worker)
    reads.tick()
    staged._assert_plain(pointer)
    after = pointer.lstat()
    key = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    _need(key(before) == key(after), "file_changed_during_read")
    reads.pending_read = None
    _need(worker.node_id == NODE_ID and policy.get("source_mode") == "prepared_archive", "wrong_worker_or_mode")
    required = (Path(__file__).name, Path(binding.__file__).name, Path(staged.__file__).name,
                REQUEST_FILE, RECEIPT_FILE)
    documents = {}
    for name in required:
        rows = [row for row in entries if isinstance(row, dict) and row.get("path") == name]
        _need(len(rows) == 1 and isinstance(rows[0].get("sha256"), str), "observation_package_file_unbound")
        info, raw = reads.file(package / name, 1024 * 1024, capture=name in (REQUEST_FILE, RECEIPT_FILE),
                               expected=rows[0]["sha256"])
        if name in (REQUEST_FILE, RECEIPT_FILE):
            _need(info["sha256"] == (REQUEST_SHA256 if name == REQUEST_FILE else RECEIPT_SHA256),
                  "original_contract_bytes_mismatch")
            documents[name] = json.loads(raw, object_pairs_hook=staged._unique_json)
    # Re-read the manifest identity, not an arbitrary path from a task.
    reads.file(manifest_path, 4 * 1024 ** 2, expected=manifest_info["sha256"])
    request_document = documents[REQUEST_FILE]
    _need(request_document.get("task_id") == TASK_ID and request_document.get("target_node") == NODE_ID
          and request_document.get("task_type") == "install_freqtrade_native_windows", "original_request_mismatch")
    request, _ = staged.validate_request(request_document["params"], policy)
    contract, identity, candidate = binding._identity(policy, request)
    _need(identity == IDENTITY and request["attempt_id"] == "onsite-001", "original_candidate_identity_mismatch")
    # Fixed r3 archive only. No extracted Git/source discovery, no installation.
    reads.file(package / staged.SOURCE_ARCHIVE, 2 * 1024 ** 2,
               expected=policy["prepared_archive"]["archive_sha256"])
    reads.file(package / staged.SOURCE_MANIFEST, 1024 * 1024,
               expected=policy["prepared_archive"]["manifest_sha256"])
    _, _, files = staged._archive_inputs(policy)
    _need(len(files) == SOURCE_COUNT, "original_source_inventory_count_mismatch")
    return policy, request, documents[RECEIPT_FILE], contract, candidate, files


def _no_lock(candidate):
    lock = candidate.parent / ".staged-upgrade.lock"
    staged._assert_plain(lock)
    try:
        lock.lstat()
    except FileNotFoundError:
        return
    raise ObservationError("candidate_lock_present")


def _source_inventory(repo, files, reads):
    allowed_dirs = {parent.as_posix() for name in files for parent in PurePosixPath(name).parents}
    allowed_dirs |= staged._BUILD_METADATA_ROOTS
    todo, seen, generated, count = [repo], set(), {}, 0
    while todo:
        directory = todo.pop()
        reads.tick()
        staged._assert_plain(directory)
        _need(directory.is_dir(), "source_directory_missing")
        with os.scandir(directory) as entries:
            for entry in entries:
                reads.tick()
                count += 1
                _need(count <= MAX_SOURCE_ENTRIES, "source_entry_limit")
                path = directory / entry.name
                staged._assert_plain(path)
                relative = path.relative_to(repo).as_posix()
                mode = path.lstat().st_mode
                if stat.S_ISDIR(mode):
                    _need(relative in allowed_dirs, "unexpected_source_directory")
                    todo.append(path)
                else:
                    _need(stat.S_ISREG(mode), "source_nonregular_file")
                    if relative in files:
                        row = files[relative]
                        info, _ = reads.file(path, row["size_bytes"], expected=row["sha256"])
                        _need(info["size_bytes"] == row["size_bytes"], "source_size_mismatch")
                        seen.add(relative)
                    else:
                        _need(path.parent.relative_to(repo).as_posix() in staged._BUILD_METADATA_ROOTS
                              and path.name in staged._BUILD_METADATA_FILES, "unexpected_generated_metadata")
                        info, _ = reads.file(path, staged.MAX_MANIFEST_BYTES)
                        generated[relative] = info["sha256"]
    _need(seen == set(files), "source_inventory_incomplete")
    return generated


def _candidate_observation(policy, request, receipt, contract, candidate_path, files, reads):
    candidate = staged._local_path(str(candidate_path))
    staged._assert_plain(candidate)
    _no_lock(candidate)
    state, ready_info = reads.document(candidate / "state.json", 1024 * 1024)
    binding.resolve_runtime_binding(binding.PROFILE, policy=policy, request=request, receipt=receipt,
                                    ready_state=state, task_id=TASK_ID)
    _need(receipt.get("source_file_count") == SOURCE_COUNT and
          staged._windows_path(receipt.get("source_manifest_path")) == candidate_path / "source-manifest.json",
          "receipt_source_inventory_mismatch")
    reads.file(candidate / "source-manifest.json", 1024 * 1024,
               expected=policy["prepared_archive"]["manifest_sha256"])
    reads.file(candidate / "source.patch", 16 * 1024 ** 2, expected=staged.PATCH_SHA256)
    generated = _source_inventory(candidate / "repo", files, reads)
    _need(binding._digest(generated) == state["generated_metadata_sha256"], "generated_metadata_changed")
    dependencies = {name: files[name]["sha256"] for name in
                    staged.REQUIREMENTS + ("pyproject.toml", "ft_client/pyproject.toml")}
    _need(state["dependency_manifests"] == dependencies, "dependency_manifest_mismatch")
    freeze = staged._windows_path(state.get("pip_freeze_path"))
    _need(freeze == staged._windows_path(receipt.get("pip_freeze_path")) and
          freeze.parent == staged._windows_path(receipt.get("logs_path")) and
          freeze.parent.parent == candidate_path / "logs" and
          re.fullmatch(r"[0-9a-f]{32}", freeze.parent.name) is not None and
          freeze.name == "dependencies.freeze.txt", "freeze_path_mismatch")
    freeze_info, _ = reads.file(candidate / "logs" / freeze.parent.name / freeze.name,
                                staged.MAX_MANIFEST_BYTES, expected=state["pip_freeze_sha256"])
    cfg_info, raw = reads.file(candidate / ".venv/pyvenv.cfg", 65536, capture=True)
    settings = {}
    for line in raw.decode("utf-8").splitlines():
        if "=" in line:
            key, value = (item.strip().lower() for item in line.split("=", 1))
            _need(key not in settings, "duplicate_venv_setting")
            settings[key] = value
    _need(settings.get("include-system-site-packages") == "false", "system_site_packages_forbidden")
    base_python = staged._windows_path(policy["python_executable"])
    _need(base_python == staged._windows_path(receipt["loaded"]["base_prefix"]) / "python.exe",
          "base_python_receipt_mismatch")
    paths = {"candidate_python": candidate_path / ".venv/Scripts/python.exe",
             "freqtrade_executable": candidate_path / ".venv/Scripts/freqtrade.exe",
             "client_executable": candidate_path / ".venv/Scripts/freqtrade-client.exe",
             "base_python": base_python,
             "worker_python": staged._windows_path(sys.executable)}
    executables = {}
    for label, path in paths.items():
        info, _ = reads.file(staged._local_path(str(path)), 32 * 1024 ** 2)
        executables[label] = dict(info, path=str(path), hash_status="CURRENT_OBSERVATION_NOT_ACCEPTED_PIN")
    # No current Freqtrade imports or executable invocation: loaded facts are
    # explicitly historical receipt facts, not a fresh runtime qualification.
    reads.file(candidate / "state.json", 1024 * 1024, expected=ready_info["sha256"])
    _no_lock(candidate)
    return {"candidate_path": str(candidate_path), "request_identity": IDENTITY,
            "ready_sha256": ready_info["sha256"], "ready_size_bytes": ready_info["size_bytes"],
            "ready_hash_basis": "FIRST_FRESH_OBSERVATION_NOT_INDEPENDENT_ACCEPTANCE",
            "verified_source_files": len(files), "generated_metadata_sha256": binding._digest(generated),
            "generated_metadata_files": len(generated), "freeze": freeze_info,
            "venv_config": cfg_info, "executables": executables,
            "receipt_version": receipt["loaded"]["version"], "worker_python_version": list(sys.version_info[:3]),
            "loaded_facts_basis": "ORIGINAL_INSTALL_RECEIPT_NOT_FRESH_IMPORT",
            "lock_absent": True, "current_engine_probe": "NOT_RUN", "current_pip_check": "NOT_RUN"}


def _error_class(meta):
    error = meta.get("last_error", meta.get("error", ""))
    if not isinstance(error, str):
        return "UNCLASSIFIED"
    error = error[:4096].lower()
    if not error:
        return "NONE_RECORDED"
    for terms, category in ((('401', 'unauthorized'), 'AUTHENTICATION'),
                            (('403', 'forbidden'), 'AUTHORIZATION'),
                            (('409', 'claim', 'lease', 'generation', 'fence'), 'CLAIM_OR_FENCE'),
                            (('timeout', 'timed out'), 'TIMEOUT'),
                            (('ssl', 'tls', 'certificate'), 'TLS'),
                            (('incompleteread', 'connection', 'disconnect', 'eof'), 'TRANSPORT')):
        if any(term in error for term in terms):
            return category
    return "UNCLASSIFIED"


def _outbox_inventory(worker, reads):
    # Existing Worker defaults are relative to its process cwd. Resolve that
    # trusted configuration without resolving away symlinks/junctions first.
    def configured_path(value):
        value = str(value)
        if not PureWindowsPath(value).is_absolute():
            value = os.path.abspath(value)
        return staged._windows_path(value)
    root = configured_path(worker.result_outbox_dir)
    configured = configured_path(worker.outbox_dir)
    _need(root == configured / "results" and WORKER_ROOT in root.parents, "outbox_outside_worker_namespace")
    directory = staged._local_path(str(root))
    staged._assert_plain(directory)
    if not directory.exists():
        return {"status": "DIRECTORY_NOT_PRESENT_NOT_SETTLEMENT_PROOF", "files": []}
    _need(directory.is_dir(), "outbox_not_directory")
    pattern = re.compile(r"pending_result_" + re.escape(TASK_ID) + r"_[0-9]{1,12}\.json\Z")
    result, scanned, matched_names = [], 0, 0
    with os.scandir(directory) as entries:
        for entry in entries:
            reads.tick()
            scanned += 1
            _need(scanned <= MAX_OUTBOX_ENTRIES, "outbox_entry_limit")
            if not pattern.fullmatch(entry.name):
                continue
            matched_names += 1
            _need(matched_names <= MAX_OUTBOX_MATCHES, "outbox_match_limit")
            meta, info = reads.document(directory / entry.name, 2 * 1024 ** 2)
            payload = meta.get("payload")
            _need(isinstance(payload, dict) and meta.get("kind") == "result", "invalid_result_metadata")
            if not all(payload.get(key) == value for key, value in {
                    "task_id": TASK_ID, "node_id": NODE_ID, "claim_id": CLAIM_ID,
                    "worker_generation": GENERATION}.items()):
                continue
            attempts = meta.get("attempts", 0)
            _need(type(attempts) is int and 0 <= attempts <= 1000000, "invalid_outbox_attempts")
            result.append(dict(info, filename=entry.name, attempts=attempts, error_class=_error_class(meta),
                               credential_status="SET" if payload.get("lease_token") else "MISSING"))
    return {"status": "MATCHING_PENDING" if result else "NO_MATCHING_PENDING_NOT_SETTLEMENT_PROOF",
            "files": sorted(result, key=lambda row: row["filename"]),
            "worker_credential_status": "SET" if getattr(worker, "token", None) else "MISSING",
            "selection": "EXACT_ORIGINAL_TASK_CLAIM_GENERATION", "bounded_directory_entries": scanned}


def collect_candidate_observation(params, *, worker, run_process):
    evidence = {"status_ok": False, "phase": "VALIDATING_FIXED_OBSERVATION", "contract": CONTRACT,
                "read_only": True, "independent_acceptance": False, "production_switched": False,
                "runtime_binding_review": "QUALIFIED_PURE_MODULE_FOR_CONTROLLED_INTEGRATION_ONLY",
                "installer_run": False, "engine_run": False,
                "outbox_modified": False, "candidate_modified": False,
                "snapshot_consistency": "BOUNDED_READS_NOT_ATOMIC"}
    reads = _Reads()
    try:
        validate_params(params)
        _need(platform.system() == "Windows", "native_windows_required")
        policy, request, receipt, contract, candidate, files = _package_inputs(worker, reads)
        evidence.update(package_manifest_identity=policy["package_manifest_identity"],
                        original_request_sha256=REQUEST_SHA256, original_receipt_sha256=RECEIPT_SHA256)
        evidence["phase"] = "OBSERVING_FIXED_VOLUME"
        volume = staged._volume_probe(run_process)
        reads.tick()
        _need(volume.get("volume_id") == request["volume_id"] and volume.get("drive_type") == 3 and
              volume.get("boot_volume") is False and volume.get("system_volume") is False and
              re.fullmatch(r"[A-CE-Z]:", str(volume.get("system_drive", "")).upper()) is not None and
              volume.get("filesystem") in ("NTFS", "ReFS"), "candidate_volume_identity_mismatch")
        _need(type(volume.get("free_bytes")) is int and type(volume.get("capacity_bytes")) is int and
              0 <= volume["free_bytes"] <= volume["capacity_bytes"], "invalid_volume_capacity")
        evidence["volume"] = {key: volume.get(key) for key in
                              ("volume_id", "drive_type", "boot_volume", "system_volume",
                               "free_bytes", "capacity_bytes", "filesystem", "system_drive")}
        # Measuring existing bytes requires no installation-space admission.
        evidence["volume"]["reserve_satisfied"] = volume["free_bytes"] >= policy.get("reserve_bytes", staged.RESERVE_BYTES)
        evidence["phase"] = "CHECKING_CANDIDATE_BYTES"
        evidence["candidate"] = _candidate_observation(policy, request, receipt, contract, candidate, files, reads)
        evidence["phase"] = "OBSERVING_ORIGINAL_RESULT_CUSTODY"
        evidence["result_outbox"] = _outbox_inventory(worker, reads)
        local = staged._local_path(str(candidate))
        reads.file(local / "state.json", 1024 * 1024, expected=evidence["candidate"]["ready_sha256"])
        _no_lock(local)
        evidence.update(status_ok=True, phase="READ_ONLY_OBSERVED_NOT_ACCEPTED")
    except ObservationError as exc:
        evidence["failure_reason"] = str(exc)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        # Never echo exception text, paths embedded in untrusted JSON, payload,
        # last_error, credentials, or subprocess stdout into the result.
        evidence["failure_reason"] = "READ_OR_VALIDATION_FAILED"
    evidence["bytes_read_by_collector"] = reads.bytes
    # Reserved from stat for the existing policy loader; not a measured byte
    # count from its stream and never a hash/acceptance of historical releases.
    evidence["policy_pointer_bytes_reserved"] = reads.policy_pointer_bytes
    if not evidence["status_ok"] and reads.pending_read is not None:
        evidence["failed_read"] = reads.pending_read
    return evidence
