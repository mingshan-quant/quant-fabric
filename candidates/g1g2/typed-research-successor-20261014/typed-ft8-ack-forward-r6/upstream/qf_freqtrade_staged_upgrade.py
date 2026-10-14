"""Opt-in, candidate-only Windows installation; never changes a live binding.

Task params contain ``versioned_upgrade`` and may include the ingestion envelope
guards live_forbidden/deploy_forbidden, each strictly boolean True when present.
No other top-level options are accepted. The versioned request requires:
repo, tag, commit, expected_version, patch_source, patch_sha256, candidate_root,
volume_id, attempt_id. Optional recovery_from names an earlier FAILED attempt.
An identical READY attempt is revalidated, never reinstalled. FAILED attempts
are immutable; recovery uses a new attempt_id and preserves the predecessor.

Worker-local config ``freqtrade_staged_upgrade`` (not task-supplied) contains
candidate_root (D:\\quant-fabric\\freqtrade-candidates or a child), volume_id
(Win32_Volume.DeviceID), absolute git_executable and python_executable, and
approved_patches: {source_id: {path, sha256, repo, tag, commit, expected_version}}.
Alternatively, deliver the reviewed policy and patch in the existing Worker ZIP
at the fixed POLICY_FILE and PATCH_FILE names below. No Owner config edit is
needed. Local config remains supported and is never overwritten or merged.
No missing policy, hash or volume identity is inferred. Optional peak_bytes and
reserve_bytes increase the 20 GiB peak / 10 GiB recovery-reserve floors.

Prepared archive alternative (no Git executable, same existing handler):
* Request AND package policy set source_mode="prepared_archive". Policy includes
  prepared_archive={archive_sha256, manifest_sha256}; omit git_executable.
  This mode requires the activated package policy (Worker config must not select
  a competing local policy). Git mode defaults remain unchanged; no fallback.
* Include SOURCE_ARCHIVE and SOURCE_MANIFEST under their fixed names in the
  Worker ZIP and manifest.files, alongside the original POLICY_FILE/PATCH_FILE.
  Never pass archive paths, URLs or hashes as extra task options. The package
  policy hashes enter candidate identity, so changed supply is not a READY retry.
* The exact r2 Hub manifest schema is SOURCE_SCHEMA. Required keys: schema,
  official_repo, tag, commit, patch_sha256, bot_sha256, archive (the original
  SOURCE_ARCHIVE_NAME, not an input path), archive_sha256, archive_bytes,
  unpacked_bytes, files [{path,size_bytes,sha256}], git_metadata_included=false,
  secrets_or_live_state_included=false, only_patched_file=BOT_FILE, and
  normalizations=[LICENSE_NORMALIZATION]. No directory entries or links in ZIP.
  The reviewed Hub builder archives COMMIT, replaces only BOT_FILE, materializes
  ft_client/LICENSE from COMMIT:LICENSE and attests that provenance through the
  authenticated package. Worker checks complete byte inventory, fixed bot/patch
  hashes and license equality; it does not claim to reconstruct Git history.
* Bounds: 128 MiB archive/unpacked, 8 MiB manifest, 10000 regular files. Source
  is checked before and after install and at retry. Only known setuptools
  egg-info files may be generated; their hashes are frozen with the READY state.
  Patch and manifest are preserved, with a durable extraction receipt and full
  existing subprocess/pip logs. No production routing or activation is added.
* r3 uses RUNTIME_SOURCE_SCHEMA and RUNTIME_ARCHIVE_NAME. All r2 fields remain;
  add source_scope="runtime_without_development_assets", parent_archive_sha256,
  and excluded_files entries {path,size_bytes,sha256,reason}. EXCLUDED_PREFIXES
  fixes each permitted prefix and its exact reason. Only these prefixes are
  omitted, all their files must be listed, and every other r2 file is retained
  byte-identically. The sorted combined inventory must hash to the fixed r2
  inventory digest (computed from the hash-verified original r2 manifest).
  No extra package files, policy or task fields are needed. r2/Git are unchanged.

Existing delivery route (not executed by this module):
1. The existing authenticated claim/lease task ``worker_self_update`` supplies
   package_hash, source_hash, manifest_identity_hash. Its default manifest is
   <hub_api_url>/api/package/local-worker-client_windows_v1_manifest.json;
   download_url comes from that manifest. Downloads use Worker pinned transport;
   task-bound hashes, not a claim of bearer auth on the package URL, bind bytes.
2. Package local_worker_client.py, this module, POLICY_FILE and PATCH_FILE in the
   ZIP and manifest.files with their exact SHA256s. The policy has schema_version
   freqtrade_staged_upgrade_policy_v1, node_id, candidate_root, volume_id,
   python_executable, git_executable (Git mode only), and approved_patches as above, except its
   sole patch path MUST be PATCH_FILE (relative) and source_commit CLOUD_COMMIT.
   Source bytes: ftdir/cloud-payload/third_party/freqtrade/project.patch at
   CLOUD_COMMIT; never package an arbitrary task-supplied path or URL.
3. _execute_worker_self_update verifies task pins, ZIP/source/files, preserves
   worker_config, writes worker_release_manifest.json and pending_worker_release;
   result ACK then existing WorkerHost activates active_worker_release.json.
   Use a new release version: the existing updater rejects same-version source
   collisions. This module verifies that active task-pinned identity again.
4. Submit the EXISTING install_freqtrade_native_windows task with versioned_upgrade.
   Before policy assembly, that same entry accepts {observe_only: true}: it only
   returns D volume identity, bounded physical-disk/RAM/GPU/path metadata and
   process TEMP plus local interpreter/Git discovery. It does not benchmark or
   repeat the full system doctor. Path observations cover only the fixed legacy
   venv and candidate namespace ancestors, not an arbitrary task-supplied path.
   If those
   facts are not yet available, deploy the code-only reviewed Worker package,
   observe, then ship the policy+patch in the next reviewed Worker package.
   No new scheduler, config-deploy workaround, manual Owner gate or auto trust.

Only requirements.txt + base repo + same-source ft_client are installed. Optional
FreqAI, Hyperopt, RL and plot are NOT requested or validated; their availability
is not implied by core pip-check. Backtest behavior still needs onsite testing.

The local policy and staging root must have operator-controlled ACLs. This is
not a sandbox for hostile build code. A retained lock after timeout/hard stop
requires onsite child-process reconciliation, not a task flag to force-unlock.
READY means installation checks only, not independent acceptance, migration,
deployment, trading readiness, or GPU capability. No service/UI/trading command
is run. Full pip logs, command outputs, freeze and source identity stay local;
the existing Worker evidence path transports their hashes and status.
"""

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import sys
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath


OFFICIAL_REPO = "https://github.com/freqtrade/freqtrade.git"
TAG = "2026.9"
COMMIT = "1f394eaebc2f46a83d26971388628707802f8602"
CLOUD_COMMIT = "2b6bd680ccf95fe0c11c71e40047daedd654b7a7"
PATCH_SHA256 = "7d27f0340cd4dd74e98e25abaa5708a37c620b9cfa910ce5b6c9989989f6d499"
PATCH_SOURCE = "cloud-" + CLOUD_COMMIT
POLICY_FILE = "freqtrade_staged_upgrade_policy.json"
PATCH_FILE = "freqtrade-staged/project.patch"
SOURCE_ARCHIVE = "freqtrade-staged/source.zip"
SOURCE_MANIFEST = "freqtrade-staged/source-manifest.json"
SOURCE_SCHEMA = "qf_pinned_freqtrade_source_archive_v1"
SOURCE_ARCHIVE_NAME = "freqtrade-2026.9-qf-patched-source-r2.zip"
RUNTIME_SOURCE_SCHEMA = "qf_pinned_freqtrade_runtime_source_archive_v1"
RUNTIME_ARCHIVE_NAME = "freqtrade-2026.9-qf-runtime-source-r3.zip"
PARENT_ARCHIVE_SHA256 = "6c00847d491ffa648331878fd8badebde18308e0fa237764c3262583aff29ab2"
# sha256(_json_bytes(sorted(r2_manifest['files'], key=lambda row: row['path'])))
# Original r2 manifest SHA256: f0bfca4a3c2065698aebc2f02736179434cccfe9f530da6f7b5571a1a413ef1d
PARENT_INVENTORY_SHA256 = "9cd3c23516e714f6d5aabc3389463ad1cb916b15c8cd15992574fe20c40f8219"
EXCLUDED_PREFIXES = {
    "build_helpers/": "upstream_build_helpers_not_used_by_pinned_windows_pip_install",
    "tests/": "upstream_development_tests_not_runtime",
    "docs/": "upstream_documentation_not_runtime",
    ".github/": "upstream_ci_not_runtime",
}
BOT_SHA256 = "74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294"
MAX_SOURCE_BYTES = 128 * 1024 ** 2
MAX_SOURCE_FILES = 10000
MAX_MANIFEST_BYTES = 8 * 1024 ** 2
BOT_FILE = "freqtrade/freqtradebot.py"
LICENSE_FILE = "ft_client/LICENSE"
LICENSE_NORMALIZATION = {
    "path": LICENSE_FILE, "upstream_type": "symlink", "target": "../LICENSE",
    "action": "materialized_license_blob_from_same_pinned_commit_for_windows_no_links",
}
_BUILD_METADATA_ROOTS = {"freqtrade.egg-info", "ft_client/freqtrade_client.egg-info"}
_BUILD_METADATA_FILES = {"PKG-INFO", "SOURCES.txt", "dependency_links.txt", "entry_points.txt",
                         "requires.txt", "top_level.txt", "not-zip-safe", "zip-safe"}
ROOT_NAMESPACE = PureWindowsPath(r"D:\quant-fabric\freqtrade-candidates")
PEAK_BYTES = 20 * 1024 ** 3
RESERVE_BYTES = 10 * 1024 ** 3
REQUIREMENTS = ("requirements.txt",)
_IDENTITY_FIELDS = ("repo", "tag", "commit", "expected_version")
_REQUIRED = set(_IDENTITY_FIELDS) | {
    "patch_source", "patch_sha256", "candidate_root", "volume_id", "attempt_id",
}


def _need(condition, reason):
    if not condition:
        raise ValueError(reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _file_sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_bytes(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2).encode("utf-8")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _write_json(path, value):
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(_json_bytes(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(str(temporary), str(path))


def _windows_path(value):
    _need(isinstance(value, str) and bool(value), "absolute_windows_path_required")
    path = PureWindowsPath(value)
    _need(path.is_absolute() and not value.startswith(("\\\\", "//")), "unc_or_relative_path")
    _need(not any(p in ("..", ".") or p.endswith((" ", ".")) or
                  any(c in p for c in ':<>"|?*') or
                  re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", p)
                  for p in path.parts[1:]), "unsafe_windows_path")
    _need(not any(ord(c) < 32 for c in value), "unsafe_windows_path")
    return path


def _assert_plain(path, tree=False):
    """Reject junctions/symlinks in existing ancestors and candidate contents."""
    def check(item):
        try:
            info = item.lstat()
        except FileNotFoundError:
            return
        _need(not stat.S_ISLNK(info.st_mode) and
              not (getattr(info, "st_file_attributes", 0) & 0x400), "reparse_path_rejected")
        _need(not stat.S_ISREG(info.st_mode) or info.st_nlink == 1, "hardlink_rejected")
    for item in list(reversed(path.parents)) + [path]:
        check(item)
    if tree and path.is_dir():
        for base, dirs, files in os.walk(path, followlinks=False):
            # Inspect each child before os.walk may descend into a junction.
            for name in dirs + files:
                check(Path(base) / name)


def _local_path(value):
    return Path(str(_windows_path(value)))


def load_packaged_policy(worker):
    """Read only the active, task-pinned Worker release; never fetch a policy."""
    _assert_plain(Path(__file__))
    package = Path(__file__).resolve().parent
    manifest_path = package / "worker_release_manifest.json"
    pointer_path = worker.work_dir / "active_worker_release.json"
    for path in (manifest_path, pointer_path):
        _assert_plain(path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    manifest_id = worker._manifest_identity_hash(manifest)
    _need(pointer.get("node_id") == worker.node_id and
          Path(pointer.get("release_dir", "")).resolve() == package and
          pointer.get("task_pinned_manifest_identity_hash") == manifest_id and
          pointer.get("manifest_identity_hash") == manifest_id and
          pointer.get("package_hash") == manifest.get("package_hash") and
          pointer.get("source_hash") == manifest.get("source_hash"), "package_activation_binding_mismatch")
    identity = worker._identity_from_manifest(manifest, status="staged_policy_package", package_dir=package)
    _need(identity.get("identity_proven") is True and
          identity.get("runtime_source_hash") == identity.get("disk_source_hash"), "active_worker_identity_unproven")
    required = ("local_worker_client.py", Path(__file__).name, POLICY_FILE, PATCH_FILE)
    for name in required:
        entries = [item for item in manifest.get("files", []) if isinstance(item, dict) and item.get("path") == name]
        path = package / name
        _assert_plain(path)
        _need(len(entries) == 1 and path.is_file() and _file_sha(path) == entries[0].get("sha256"),
              "required_package_file_unbound:" + name)
    _need((package / POLICY_FILE).stat().st_size <= 65536, "policy_too_large")
    policy = json.loads((package / POLICY_FILE).read_text(encoding="utf-8"))
    _need(policy.get("schema_version") == "freqtrade_staged_upgrade_policy_v1" and
          policy.get("node_id") == worker.node_id, "package_policy_node_mismatch")
    patches = policy.get("approved_patches", {})
    _need(set(patches) == {PATCH_SOURCE}, "package_patch_source_mismatch")
    patch = patches[PATCH_SOURCE]
    _need(patch.get("path") == PATCH_FILE and patch.get("sha256") == PATCH_SHA256 and
          patch.get("source_commit") == CLOUD_COMMIT and
          _file_sha(package / PATCH_FILE) == PATCH_SHA256, "package_patch_binding_mismatch")
    patch["path"] = str(package / PATCH_FILE)
    if policy.get("source_mode") == "prepared_archive":
        pins = policy.get("prepared_archive", {})
        for name, key, limit in ((SOURCE_ARCHIVE, "archive_sha256", MAX_SOURCE_BYTES),
                                 (SOURCE_MANIFEST, "manifest_sha256", MAX_MANIFEST_BYTES)):
            path = package / name
            _assert_plain(path)
            entries = [item for item in manifest.get("files", [])
                       if isinstance(item, dict) and item.get("path") == name]
            _need(len(entries) == 1 and path.is_file() and path.stat().st_size <= limit and
                  _file_sha(path) == entries[0].get("sha256") == pins.get(key),
                  "required_package_file_unbound:" + name)
    policy["package_manifest_identity"] = manifest_id
    return policy


def _versioned_payload(params):
    guards = {"live_forbidden", "deploy_forbidden"}
    _need(isinstance(params, dict) and "versioned_upgrade" in params and
          set(params) <= {"versioned_upgrade"} | guards,
          "versioned_request_must_not_mix_legacy_options")
    _need(all(params[key] is True for key in guards if key in params),
          "envelope_guards_must_be_boolean_true")
    return params["versioned_upgrade"]


def validate_request(params, policy):
    request = _versioned_payload(params)
    _need(isinstance(request, dict), "versioned_upgrade_must_be_object")
    _need(_REQUIRED <= set(request) <= _REQUIRED | {"recovery_from", "source_mode"}, "request_fields_mismatch")
    _need(isinstance(policy, dict), "local_policy_required")
    mode = request.get("source_mode", "git")
    _need(mode in ("git", "prepared_archive") and mode == policy.get("source_mode", "git"),
          "source_mode_mismatch")
    if mode == "prepared_archive":
        pins = policy.get("prepared_archive")
        _need("git_executable" not in policy and isinstance(pins, dict) and
              set(pins) == {"archive_sha256", "manifest_sha256"} and
              all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                  for value in pins.values()), "mixed_or_invalid_archive_policy")
    else:
        _need("prepared_archive" not in policy, "mixed_or_invalid_git_policy")
    for key, expected in (("repo", OFFICIAL_REPO), ("tag", TAG), ("commit", COMMIT),
                          ("expected_version", TAG)):
        _need(request.get(key) == expected, "pinned_" + key + "_mismatch")
    for key in ("attempt_id", "patch_source", "recovery_from"):
        if key in request:
            _need(isinstance(request[key], str) and
                  re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", request[key]),
                  "invalid_" + key)
    _need(re.fullmatch(r"[0-9a-f]{64}", str(request["patch_sha256"])), "invalid_patch_sha256")
    _need(request["patch_source"] == PATCH_SOURCE and request["patch_sha256"] == PATCH_SHA256,
          "unapproved_patch_source_or_hash_binding")
    root = _windows_path(request["candidate_root"])
    _need(root == ROOT_NAMESPACE or ROOT_NAMESPACE in root.parents, "candidate_outside_d_namespace")
    _need(root == _windows_path(policy.get("candidate_root")), "unapproved_candidate_root")
    _need(isinstance(request["volume_id"], str) and bool(request["volume_id"]) and
          request["volume_id"] == policy.get("volume_id"), "unapproved_volume_id")
    sources = policy.get("approved_patches", {})
    _need(isinstance(sources, dict), "approved_patches_required")
    patch = sources.get(request["patch_source"])
    _need(isinstance(patch, dict), "unapproved_patch_source")
    _need(patch.get("sha256") == request["patch_sha256"] and
          all(patch.get(key) == request[key] for key in _IDENTITY_FIELDS),
          "patch_source_binding_mismatch")
    patch_path = _windows_path(patch.get("path"))
    _need(root != patch_path and root not in patch_path.parents, "patch_inside_candidate_root")
    for key in (("python_executable", "git_executable") if mode == "git" else ("python_executable",)):
        executable = _windows_path(policy.get(key))
        _need(executable.suffix.lower() == ".exe", "explicit_executable_required")
    for key, floor in (("peak_bytes", PEAK_BYTES), ("reserve_bytes", RESERVE_BYTES)):
        _need(type(policy.get(key, floor)) is int and policy.get(key, floor) >= floor,
              "invalid_" + key)
    _need(request.get("recovery_from") != request["attempt_id"], "recovery_must_use_new_attempt")
    return dict(request), dict(patch)


def _source_name(name):
    _need(isinstance(name, str) and 0 < len(name) <= 240 and name.isascii() and
          "\\" not in name and not name.startswith("/"), "unsafe_source_path")
    parts = name.split("/")
    _need(all(part not in ("", ".", "..") and part.lower() != ".git" and
              not part.endswith((" ", ".")) and not any(c in part for c in ':<>"|?*') and
              not any(ord(c) < 32 for c in part) and
              not re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", part)
              for part in parts), "unsafe_source_path")
    return name


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        _need(key not in result, "duplicate_manifest_key")
        result[key] = value
    return result


def _archive_inputs(policy):
    """Package admission authenticates provenance; these checks bind every byte."""
    package = Path(__file__).resolve().parent
    archive, path = package / SOURCE_ARCHIVE, package / SOURCE_MANIFEST
    pins = policy["prepared_archive"]
    for item, key, limit in ((archive, "archive_sha256", MAX_SOURCE_BYTES),
                              (path, "manifest_sha256", MAX_MANIFEST_BYTES)):
        _assert_plain(item)
        _need(item.is_file() and item.stat().st_size <= limit and _file_sha(item) == pins[key],
              "prepared_source_hash_mismatch:" + key)
    raw = path.read_bytes()
    _need(_sha(raw) == pins["manifest_sha256"], "prepared_source_manifest_changed")
    manifest = json.loads(raw, object_pairs_hook=_unique_json)
    subset = isinstance(manifest, dict) and manifest.get("schema") == RUNTIME_SOURCE_SCHEMA
    expected = {"schema": RUNTIME_SOURCE_SCHEMA if subset else SOURCE_SCHEMA,
                "official_repo": OFFICIAL_REPO, "tag": TAG,
                "commit": COMMIT, "patch_sha256": PATCH_SHA256, "bot_sha256": BOT_SHA256,
                "only_patched_file": BOT_FILE, "archive": RUNTIME_ARCHIVE_NAME if subset else SOURCE_ARCHIVE_NAME,
                "archive_sha256": pins["archive_sha256"]}
    if subset:
        expected.update(source_scope="runtime_without_development_assets",
                        parent_archive_sha256=PARENT_ARCHIVE_SHA256)
    _need(isinstance(manifest, dict) and set(manifest) == set(expected) |
          {"files", "normalizations", "archive_bytes", "unpacked_bytes",
           "git_metadata_included", "secrets_or_live_state_included"} | ({"excluded_files"} if subset else set())
          and all(manifest.get(key) == value for key, value in expected.items()),
          "prepared_source_identity_mismatch")
    _need(manifest["git_metadata_included"] is False and manifest["secrets_or_live_state_included"] is False
          and type(manifest["archive_bytes"]) is int and manifest["archive_bytes"] == archive.stat().st_size
          and type(manifest["unpacked_bytes"]) is int, "prepared_source_envelope_mismatch")
    _need(manifest["normalizations"] == [LICENSE_NORMALIZATION], "source_normalization_mismatch")
    rows = manifest["files"]
    _need(isinstance(rows, list) and 0 < len(rows) <= MAX_SOURCE_FILES, "source_file_count_limit")
    files, seen, directories, total = {}, set(), {}, 0
    for row in rows:
        _need(isinstance(row, dict) and set(row) == {"path", "size_bytes", "sha256"}, "source_file_fields")
        name = _source_name(row["path"])
        _need(name.casefold() not in seen, "duplicate_source_path")
        seen.add(name.casefold())
        _need(type(row["size_bytes"]) is int and 0 <= row["size_bytes"] <= MAX_SOURCE_BYTES and
              isinstance(row["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]),
              "invalid_source_file_identity")
        _need(not any(name.casefold() == root.casefold() or name.casefold().startswith(root.casefold() + "/")
                      for root in _BUILD_METADATA_ROOTS), "source_uses_build_metadata_path")
        for end in range(1, len(name.split("/"))):
            parent = "/".join(name.split("/")[:end])
            _need(directories.setdefault(parent.casefold(), parent) == parent, "source_directory_case_collision")
        total += row["size_bytes"]
        _need(total <= MAX_SOURCE_BYTES, "source_uncompressed_limit")
        files[name] = row
    _need(not seen.intersection(directories), "source_file_directory_collision")
    required = set(REQUIREMENTS) | {"pyproject.toml", "ft_client/pyproject.toml", BOT_FILE,
                                   "LICENSE", LICENSE_FILE, "freqtrade/__init__.py",
                                   "ft_client/freqtrade_client/__init__.py"}
    _need(required <= set(files), "required_source_file_missing")
    _need(total == manifest["unpacked_bytes"] and files[BOT_FILE]["sha256"] == BOT_SHA256,
          "source_totals_or_bot_mismatch")
    _need(all(files[LICENSE_FILE][key] == files["LICENSE"][key] for key in ("size_bytes", "sha256")),
          "materialized_license_mismatch")
    if subset:
        _check_runtime_subset(manifest, files)
    return archive, raw, files


def _check_runtime_subset(manifest, files):
    """Prove an exact partition of the pinned r2 inventory, not a new source tree."""
    _need(not any(name.startswith(tuple(EXCLUDED_PREFIXES)) for name in files),
          "runtime_subset_contains_development_asset")
    excluded = manifest.get("excluded_files")
    _need(isinstance(excluded, list) and 0 < len(excluded) <= MAX_SOURCE_FILES - len(files),
          "excluded_inventory_mismatch")
    seen = {name.casefold() for name in files}
    combined = list(files.values())
    for row in excluded:
        _need(isinstance(row, dict) and set(row) == {"path", "size_bytes", "sha256", "reason"},
              "excluded_file_fields")
        name = _source_name(row["path"])
        reason = next((reason for prefix, reason in EXCLUDED_PREFIXES.items() if name.startswith(prefix)), None)
        _need(name.casefold() not in seen and reason is not None and row["reason"] == reason and
              type(row["size_bytes"]) is int and 0 <= row["size_bytes"] <= MAX_SOURCE_BYTES and
              isinstance(row["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]),
              "excluded_inventory_mismatch")
        seen.add(name.casefold())
        combined.append({key: row[key] for key in ("path", "size_bytes", "sha256")})
    _need(_sha(_json_bytes(sorted(combined, key=lambda row: row["path"]))) == PARENT_INVENTORY_SHA256,
          "runtime_subset_parent_inventory_mismatch")


def _extract_source(archive, repo, files):
    """Preflight the complete ZIP, then stream regular files into a new directory."""
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        _need(len(entries) == len(files), "archive_file_set_mismatch")
        seen = set()
        for entry in entries:
            _need(entry.orig_filename == entry.filename, "unsafe_source_path")
            name = _source_name(entry.filename)
            _need(name not in seen and name in files, "archive_file_set_mismatch")
            seen.add(name)
            mode = entry.external_attr >> 16
            _need(not entry.is_dir() and not (entry.flag_bits & 1) and
                  entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
                  stat.S_IFMT(mode) in (0, stat.S_IFREG) and
                  not (entry.external_attr & (0x10 | 0x400)), "archive_nonregular_entry")
            _need(entry.file_size == files[name]["size_bytes"], "archive_file_size_mismatch")
        _assert_plain(repo)
        repo.mkdir()
        for entry in entries:
            target = repo.joinpath(*entry.filename.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            _assert_plain(target)
            digest, count = hashlib.sha256(), 0
            with bundle.open(entry) as source, target.open("xb") as output:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    count += len(chunk)
                    _need(count <= files[entry.filename]["size_bytes"], "archive_file_size_mismatch")
                    digest.update(chunk)
                    output.write(chunk)
            _need(count == files[entry.filename]["size_bytes"] and digest.hexdigest() ==
                  files[entry.filename]["sha256"], "archive_file_hash_mismatch")


def _archive_source_check(repo, files, *, installed=False):
    _assert_plain(repo, tree=True)
    _need(repo.is_dir(), "prepared_source_missing")
    seen, generated = set(), {}
    allowed_dirs = {str(Path(name).parent).replace("\\", "/") for name in files}
    allowed_dirs |= {str(parent).replace("\\", "/") for name in files for parent in Path(name).parents}
    if installed:
        allowed_dirs |= _BUILD_METADATA_ROOTS
    for base, dirs, names in os.walk(repo):
        for name in dirs:
            relative = (Path(base) / name).relative_to(repo).as_posix()
            _need(relative in allowed_dirs, "unexpected_source_directory:" + relative)
        for name in names:
            path = Path(base) / name
            relative = path.relative_to(repo).as_posix()
            _need(stat.S_ISREG(path.lstat().st_mode), "source_nonregular_file")
            if relative in files:
                row = files[relative]
                _need(path.stat().st_size == row["size_bytes"] and _file_sha(path) == row["sha256"],
                      "installed_source_changed:" + relative)
                seen.add(relative)
            else:
                _need(installed and path.parent.relative_to(repo).as_posix() in _BUILD_METADATA_ROOTS and
                      name in _BUILD_METADATA_FILES and path.stat().st_size <= MAX_MANIFEST_BYTES,
                      "unexpected_source_file:" + relative)
                generated[relative] = _file_sha(path)
    _need(seen == set(files), "installed_source_file_missing")
    return generated


_CAPACITY_SCRIPT = r'''
$capacity = [ordered]@{}
try {
  $partitions = @(Get-Partition -DriveLetter D -ErrorAction Stop)
  if ($partitions.Count -ne 1) { throw 'ambiguous D partition' }
  $p = $partitions[0]
  $disks = @(Get-Disk -Number $p.DiskNumber -ErrorAction Stop)
  if ($disks.Count -ne 1) { throw 'ambiguous D disk' }
  $d = $disks[0]
  $capacity.d_partition_disk = [ordered]@{
    status='OBSERVED'; source='Get-Partition D / Get-Disk DiskNumber'
    partition_number=$p.PartitionNumber; disk_number=$p.DiskNumber
    partition_is_boot=$p.IsBoot; partition_is_system=$p.IsSystem
    disk_unique_id=$d.UniqueId; bus_type=[string]$d.BusType
    disk_is_boot=$d.IsBoot; disk_is_system=$d.IsSystem
  }
} catch {
  $capacity.d_partition_disk = @{status='UNAVAILABLE'; error_type=$_.Exception.GetType().FullName}
}
try {
  $m = Get-CimInstance Win32_OperatingSystem -Property TotalVisibleMemorySize,FreePhysicalMemory -OperationTimeoutSec 5 -ErrorAction Stop
  if ($null -eq $m.TotalVisibleMemorySize -or $null -eq $m.FreePhysicalMemory) { throw 'memory fields missing' }
  $capacity.memory = [ordered]@{
    status='OBSERVED'; source='Win32_OperatingSystem'
    total_visible_bytes=([uint64]$m.TotalVisibleMemorySize * 1024)
    available_physical_bytes=([uint64]$m.FreePhysicalMemory * 1024)
    available_semantics='FreePhysicalMemory in KiB converted to bytes; not a workload allocation guarantee'
  }
} catch {
  $capacity.memory = @{status='UNAVAILABLE'; error_type=$_.Exception.GetType().FullName}
}
try {
  $gpu = @(Get-CimInstance Win32_VideoController -Property Name,AdapterRAM -OperationTimeoutSec 5 -ErrorAction Stop)
  $capacity.gpu = [ordered]@{
    status='OBSERVED'; source='Win32_VideoController'; truncated=($gpu.Count -gt 8)
    adapters=@($gpu | Select-Object -First 8 | ForEach-Object {
      [ordered]@{name=$_.Name; adapter_ram_reported_bytes=$_.AdapterRAM}
    })
    adapter_ram_caveat='WMI AdapterRAM is uint32; values above 4 GiB are unreliable/truncated. This is reported metadata, not verified VRAM or CUDA capability.'
  }
} catch {
  $capacity.gpu = @{status='UNAVAILABLE'; error_type=$_.Exception.GetType().FullName}
}
$capacity.install_paths = @(
  foreach ($target in @('C:\quant-fabric\freqtrade\freqtrade\.venv', 'D:\quant-fabric\freqtrade-candidates')) {
    $rows = @(); $status = 'PLAIN_EXISTING'; $chain = @()
    $cursor = [System.IO.DirectoryInfo]::new($target)
    while ($null -ne $cursor -and $chain.Count -lt 8) {
      $chain = @($cursor.FullName) + $chain
      $cursor = $cursor.Parent
    }
    foreach ($part in $chain) {
      try {
        $item = Get-Item -LiteralPath $part -Force -ErrorAction Stop
        $reparse = (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)
        $rows += [ordered]@{path=$part; exists=$true; reparse_point=$reparse; attributes=[string]$item.Attributes}
        if ($reparse) { $status='REPARSE_DETECTED_NOT_FOLLOWED'; break }
      } catch [System.Management.Automation.ItemNotFoundException] {
        $rows += [ordered]@{path=$part; exists=$false}
        $status='MISSING_ANCESTOR_OR_TARGET'; break
      } catch {
        $rows += [ordered]@{path=$part; exists=$null; error_type=$_.Exception.GetType().FullName}
        $status='UNAVAILABLE'; break
      }
    }
    [ordered]@{target=$target; status=$status; ancestors=$rows; scope='fixed_default_ancestors_only_no_recursion'}
  }
)
$result.capacity = $capacity
'''


def _volume_probe(run_process, *, capacity=False):
    script = (
        "$ErrorActionPreference='Stop'; "
        "$v=Get-CimInstance Win32_Volume -Filter \"DriveLetter='D:'\" -OperationTimeoutSec 5; "
        "if (@($v).Count -ne 1) { throw 'D volume ambiguous' }; "
        "$result=[ordered]@{volume_id=$v.DeviceID;drive_type=$v.DriveType;"
        "boot_volume=$v.BootVolume;system_volume=$v.SystemVolume;"
        "free_bytes=$v.FreeSpace;capacity_bytes=$v.Capacity;filesystem=$v.FileSystem;"
        "system_drive=$env:SystemDrive;observed_temp=$env:TEMP}; "
    )
    if capacity:
        script += _CAPACITY_SCRIPT
    script += "\n$result | ConvertTo-Json -Depth 8 -Compress"
    result = run_process([str(Path(os.environ["SystemRoot"]) / "System32" /
                              "WindowsPowerShell" / "v1.0" / "powershell.exe"),
                          "-NoProfile", "-NonInteractive", "-Command", script],
                         timeout=30, capture_full=True)
    _need(result.get("returncode") == 0 and not result.get("timeout"), "volume_probe_failed")
    return json.loads(result.get("_stdout_full", result.get("stdout", "")))


def _check_volume(observed, request, policy, installing=True):
    _need(observed.get("volume_id") == request["volume_id"], "live_volume_identity_mismatch")
    _need(observed.get("drive_type") == 3 and observed.get("boot_volume") is False and
          observed.get("system_volume") is False and
          re.fullmatch(r"[A-CE-Z]:", str(observed.get("system_drive", "")).upper()),
          "d_volume_not_proven_non_system_fixed_disk")
    _need(observed.get("filesystem") in ("NTFS", "ReFS"), "unsupported_filesystem")
    required = policy.get("reserve_bytes", RESERVE_BYTES)
    if installing:
        required += policy.get("peak_bytes", PEAK_BYTES)
    _need(type(observed.get("free_bytes")) is int and observed["free_bytes"] >= required,
          "insufficient_candidate_disk_space")


def _environment(candidate):
    # Do not forward Worker/exchange credentials, Python paths or pip/Git config.
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "COMSPEC", "PATHEXT")
           if key in os.environ}
    env.update({
        "PATH": str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"),
        "TEMP": str(candidate / "temp"), "TMP": str(candidate / "temp"),
        "USERPROFILE": str(candidate / "home"), "HOME": str(candidate / "home"),
        "APPDATA": str(candidate / "home"), "LOCALAPPDATA": str(candidate / "home"),
        "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1",
        "PIP_CONFIG_FILE": os.devnull, "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_NO_INPUT": "1", "PIP_REQUIRE_VIRTUALENV": "1",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "0",
    })
    return env


class _Commands:
    def __init__(self, runner, candidate, logs):
        self.runner, self.candidate, self.logs = runner, candidate, logs
        self.env = _environment(candidate)
        self.steps = []
        self.uncertain = False

    def run(self, name, command, cwd=None, timeout=300):
        record = {"step": name, "argv": [str(x) for x in command],
                  "cwd": str(cwd or self.candidate), "started_at": _now(), "status": "STARTED"}
        stem = self.logs / ("%02d-%s" % (len(self.steps), name))
        self.steps.append(record)
        _write_json(stem.with_suffix(".json"), record)
        # STARTED is durable before invoking a child; exceptions retain the lock.
        self.uncertain = True
        result = self.runner(command, cwd=cwd or self.candidate, timeout=timeout,
                             env=self.env, capture_full=True)
        self.uncertain = bool(result.get("timeout")) or result.get("returncode") == 124
        stdout = result.get("_stdout_full", result.get("stdout", ""))
        stderr = result.get("_stderr_full", result.get("stderr", ""))
        for channel, output in (("stdout", stdout), ("stderr", stderr)):
            raw = output.encode("utf-8")
            path = stem.with_suffix("." + channel + ".log")
            path.write_bytes(raw)
            record[channel + "_path"] = str(path)
            record[channel + "_sha256"] = _sha(raw)
        if "--log" in command:
            native_log = Path(command[command.index("--log") + 1])
            if native_log.is_file():
                record["pip_log_path"] = str(native_log)
                record["pip_log_sha256"] = _file_sha(native_log)
        record.update(returncode=result.get("returncode"), timeout=self.uncertain,
                      finished_at=_now(), status="FINISHED")
        _write_json(stem.with_suffix(".json"), record)
        _need(not self.uncertain and result.get("returncode") == 0, "step_failed:" + name)
        return stdout.strip()


def _git(policy, candidate):
    return [policy["git_executable"], "-c", "core.autocrlf=false", "-c",
            "core.hooksPath=" + str(candidate / "empty-hooks"), "-c", "protocol.file.allow=never"]


def _source_check(commands, git, repo, expected_tree=None):
    _need(commands.run("head", git + ["rev-parse", "HEAD"], repo) == COMMIT, "head_mismatch")
    _need(commands.run("tag", git + ["rev-parse", "refs/tags/" + TAG + "^{commit}"], repo)
          == COMMIT, "tag_commit_mismatch")
    _need(commands.run("origin", git + ["remote", "get-url", "origin"], repo) == OFFICIAL_REPO,
          "origin_mismatch")
    commands.run("tracked-clean", git + ["diff", "--exit-code"], repo)
    tree = commands.run("tree", git + ["write-tree"], repo)
    _need(re.fullmatch(r"[0-9a-f]{40}", tree), "invalid_tree_identity")
    if expected_tree:
        _need(tree == expected_tree, "patched_tree_changed")
    listing = commands.run("file-modes", git + ["ls-files", "--stage"], repo)
    _need(not any(line.startswith(("120000 ", "160000 ")) for line in listing.splitlines()),
          "source_links_or_submodules_rejected")
    return tree


_LOAD_PROBE = """import importlib.metadata as m, json, pathlib, sys
import freqtrade, freqtrade_client
print(json.dumps({'version':m.version('freqtrade'),
 'client_version':m.version('freqtrade-client'),
 'module_version':freqtrade.__version__,
 'module_path':str(pathlib.Path(freqtrade.__file__).resolve()),
 'client_path':str(pathlib.Path(freqtrade_client.__file__).resolve()),
 'executable':str(pathlib.Path(sys.executable).resolve()),
 'prefix':str(pathlib.Path(sys.prefix).resolve()),
 'base_prefix':str(pathlib.Path(sys.base_prefix).resolve()),
 'python':list(sys.version_info[:3])}))
"""


def _verify(commands, policy, candidate, request, tree, source_files=None):
    repo, venv = candidate / "repo", candidate / ".venv"
    python = str(venv / "Scripts" / "python.exe")
    _assert_plain(candidate, tree=True)
    generated = None
    if source_files is None:
        _source_check(commands, _git(policy, candidate), repo, tree)
    else:
        generated = _archive_source_check(repo, source_files, installed=True)
    _need((venv / "pyvenv.cfg").is_file() and Path(python).is_file(), "candidate_venv_missing")
    commands.run("pip-check", [python, "-I", "-B", "-m", "pip", "check"])
    version = commands.run("version", [python, "-I", "-B", "-m", "freqtrade", "--version"])
    _need(re.search(r"(?im)^Freqtrade Version:\s*freqtrade\s+" +
                    re.escape(request["expected_version"]) + r"\s*$", version), "cli_version_mismatch")
    client_version = commands.run("client-version", [str(venv / "Scripts" / "freqtrade-client.exe"), "--version"])
    _need(client_version == "freqtrade-client " + request["expected_version"], "client_cli_version_mismatch")
    loaded = json.loads(commands.run("load-location", [python, "-I", "-B", "-c", _LOAD_PROBE]))
    _need(all(loaded.get(key) == request["expected_version"] for key in
              ("version", "client_version", "module_version")), "loaded_version_mismatch")
    expected = {"module_path": repo / "freqtrade" / "__init__.py",
                "client_path": repo / "ft_client" / "freqtrade_client" / "__init__.py",
                "executable": Path(python), "prefix": venv}
    _need(all(Path(loaded.get(key, "")).resolve() == path.resolve() for key, path in expected.items()),
          "loaded_outside_candidate")
    _need(loaded.get("base_prefix") != loaded.get("prefix") and
          tuple(loaded.get("python", [])[:2]) >= (3, 11), "candidate_python_invalid")
    frozen = commands.run("pip-freeze", [python, "-I", "-B", "-m", "pip", "freeze", "--all"])
    _need(bool(frozen), "empty_dependency_freeze")
    freeze_path = commands.logs / "dependencies.freeze.txt"
    freeze_path.write_text(frozen + "\n", encoding="utf-8")
    verified = {"loaded": loaded, "pip_freeze_path": str(freeze_path),
                "pip_freeze_sha256": _sha(freeze_path.read_bytes())}
    if generated is not None:
        _need(_archive_source_check(repo, source_files, installed=True) == generated,
              "generated_metadata_changed_during_verification")
        verified["generated_metadata_sha256"] = _sha(_json_bytes(generated))
    return verified


def execute_staged_upgrade(task_id, params, policy, *, run_process, worker=None):
    """Return evidence only; the existing Worker finalizes/uploads the result."""
    evidence = {
        "status_ok": False, "install_success": False, "install_already_satisfied": False,
        "install_method": "fixed_commit_isolated_candidate", "phase": "VALIDATING",
        "production_switched": False, "state_migrated": False, "old_venv_modified": False,
        "no_trading_started": True, "dry_run_started": False, "live_started": False,
        "next_action": "inspect_failure_evidence_no_automatic_retry",
        "dependency_scope": "core_requirements_base_repo_and_same_source_client",
        "optional_capabilities": {name: "NOT_REQUESTED_NOT_VALIDATED" for name in
                                  ("freqai", "hyperopt", "freqai_rl", "plot")},
        "backtest_validation": "NOT_RUN",
    }
    lock = None
    commands = None
    state_path = None
    state = None
    building = False
    try:
        request = _versioned_payload(params)
        if isinstance(request, dict) and set(request) == {"observe_only"} and request["observe_only"] is True:
            _need(platform.system() == "Windows", "native_windows_required")
            observed = _volume_probe(run_process, capacity=True)
            evidence.update(status_ok=True, phase="READ_ONLY_OBSERVED", volume_observation=observed,
                            process_temp={"source": "worker_process_environment", "pid": os.getpid(),
                                          "TEMP": os.environ.get("TEMP"), "TMP": os.environ.get("TMP")},
                            base_python_executable=getattr(sys, "_base_executable", sys.executable),
                            git_executable=shutil.which("git"),
                            next_action="assemble_reviewed_policy_in_existing_worker_package")
            return evidence
        archive_mode = isinstance(request, dict) and request.get("source_mode") == "prepared_archive"
        if archive_mode:
            _need(policy == {} and worker is not None, "prepared_archive_requires_packaged_policy")
            policy = load_packaged_policy(worker)
        elif policy == {} and worker is not None:
            policy = load_packaged_policy(worker)
        request, patch = validate_request(params, policy)
        _need(platform.system() == "Windows", "native_windows_required")
        root = _local_path(request["candidate_root"])
        patch_path = _local_path(patch["path"])
        _assert_plain(root)
        _assert_plain(patch_path)
        _need(patch_path.is_file() and patch_path.stat().st_size <= 16 * 1024 ** 2,
              "patch_missing_or_too_large")
        patch_bytes = patch_path.read_bytes()
        _need(bool(patch_bytes) and _sha(patch_bytes) == request["patch_sha256"], "patch_hash_mismatch")
        source_files = None
        if archive_mode:
            archive, source_manifest, source_files = _archive_inputs(policy)
            archive_manifest = json.loads(source_manifest)
        for key in (("python_executable",) if archive_mode else ("python_executable", "git_executable")):
            _assert_plain(_local_path(policy[key]))
            _need(_local_path(policy[key]).is_file(), "configured_executable_missing")
        contract = {key: value for key, value in request.items() if key not in ("attempt_id", "recovery_from")}
        if archive_mode:
            contract["prepared_archive"] = dict(policy["prepared_archive"])
        identity = _sha(_json_bytes(contract))
        prefix = TAG + "-" + identity[:20] + "-"
        candidate = root / (prefix + request["attempt_id"])
        evidence.update(candidate_path=str(candidate), request_identity=identity,
                        source=contract, patch_local_path=str(patch_path),
                        local_policy_sha256=_sha(_json_bytes(policy)))
        if archive_mode:
            evidence.update(source_mode="prepared_archive", prepared_archive=policy["prepared_archive"],
                            source_manifest_path=str(candidate / "source-manifest.json"),
                            source_file_count=len(source_files), source_provenance="authenticated_reviewed_hub_package",
                            source_scope=archive_manifest.get("source_scope", "full_pinned_source"),
                            excluded_file_count=len(archive_manifest.get("excluded_files", [])))
            if archive_manifest["schema"] == RUNTIME_SOURCE_SCHEMA:
                evidence.update(parent_archive_sha256=PARENT_ARCHIVE_SHA256,
                                parent_inventory_sha256=PARENT_INVENTORY_SHA256)
        observed = _volume_probe(run_process)
        evidence["volume_before"] = observed
        _check_volume(observed, request, policy, installing=not candidate.exists())
        root.mkdir(parents=True, exist_ok=True)
        _assert_plain(root)
        lock_path = root / ".staged-upgrade.lock"
        # Never infer stale ownership from age or steal a lock after a timeout.
        with lock_path.open("x", encoding="utf-8") as stream:
            lock = lock_path
            stream.write(json.dumps({"task_id": task_id, "candidate": str(candidate),
                                     "pid": os.getpid(), "created_at": _now()}))
            stream.flush()
            os.fsync(stream.fileno())
        if request.get("recovery_from"):
            previous = root / (prefix + request["recovery_from"])
            _assert_plain(previous, tree=True)
            previous_state = json.loads((previous / "state.json").read_text(encoding="utf-8"))
            _need(previous_state.get("identity") == identity and previous_state.get("status") == "FAILED",
                  "recovery_requires_matching_failed_attempt")
            evidence["preserved_failed_candidate"] = str(previous)
        state_path = candidate / "state.json"
        if candidate.exists():
            _assert_plain(candidate, tree=True)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            _need(state.get("identity") == identity and state.get("status") == "READY",
                  "existing_candidate_requires_explicit_recovery_new_attempt")
            _need(_sha((candidate / "source.patch").read_bytes()) == request["patch_sha256"],
                  "preserved_patch_changed")
            if archive_mode:
                _need(_file_sha(candidate / "source-manifest.json") == policy["prepared_archive"]["manifest_sha256"],
                      "preserved_source_manifest_changed")
        else:
            candidate.mkdir()
            building = True
            state = {"identity": identity, "contract": contract, "status": "BUILDING", "created_at": _now()}
            _write_json(state_path, state)
            for name in ("temp", "home", "empty-hooks", "logs"):
                (candidate / name).mkdir()
            (candidate / "source.patch").write_bytes(patch_bytes)
            if archive_mode:
                (candidate / "source-manifest.json").write_bytes(source_manifest)
        logs = candidate / "logs" / uuid.uuid4().hex
        logs.mkdir()
        evidence["logs_path"] = str(logs)
        commands = _Commands(run_process, candidate, logs)
        repo = candidate / "repo"
        python = str(candidate / ".venv" / "Scripts" / "python.exe")
        if building:
            evidence["phase"] = "INSTALLING"
            if archive_mode:
                receipt = {"status": "STARTED", "started_at": _now(), **policy["prepared_archive"],
                           "files": len(source_files), "unpacked_bytes": sum(row["size_bytes"] for row in source_files.values())}
                _write_json(logs / "source-archive.json", receipt)
                try:
                    _extract_source(archive, repo, source_files)
                    _archive_source_check(repo, source_files)
                    # No Git tree is fabricated for a Git-free source receipt.
                    state["patched_tree"] = None
                    receipt["status"] = "VERIFIED"
                except Exception as exc:
                    receipt.update(status="FAILED", failure_reason=str(exc))
                    raise
                finally:
                    receipt["finished_at"] = _now()
                    _write_json(logs / "source-archive.json", receipt)
            else:
                git = _git(policy, candidate)
                commands.run("init", git + ["init", "--template=" + str(candidate / "empty-hooks"), str(repo)])
                commands.run("remote", git + ["remote", "add", "origin", OFFICIAL_REPO], repo)
                commands.run("fetch-tag", git + ["fetch", "--depth", "1", "--no-tags", "origin",
                              "refs/tags/" + TAG + ":refs/tags/" + TAG], repo, 1200)
                _need(commands.run("resolve-tag", git + ["rev-parse", "refs/tags/" + TAG + "^{commit}"], repo)
                      == COMMIT, "tag_commit_mismatch")
                commands.run("checkout", git + ["checkout", "--detach", COMMIT], repo)
                _source_check(commands, git, repo)
                commands.run("patch-check", git + ["apply", "--check", "--index", str(candidate / "source.patch")], repo)
                commands.run("patch-apply", git + ["apply", "--index", str(candidate / "source.patch")], repo)
                state["patched_tree"] = _source_check(commands, git, repo)
            _write_json(state_path, state)
            for name in REQUIREMENTS + ("pyproject.toml", "ft_client/pyproject.toml"):
                _need((repo / name).is_file(), "required_dependency_manifest_missing:" + name)
            _assert_plain(candidate, tree=True)
            state["dependency_manifests"] = {
                name: _file_sha(repo / name)
                for name in REQUIREMENTS + ("pyproject.toml", "ft_client/pyproject.toml")
            }
            _write_json(state_path, state)
            commands.run("create-venv", [policy["python_executable"], "-I", "-B", "-m", "venv",
                                         str(candidate / ".venv")], timeout=600)
            pip = [python, "-I", "-B", "-m", "pip"]
            commands.run("build-tools", pip + ["--log", str(logs / "build-tools.pip.log"),
                         "install", "--no-cache-dir", "--index-url", "https://pypi.org/simple",
                         "--upgrade", "pip", "setuptools", "wheel"], timeout=1200)
            observed = _volume_probe(run_process)
            evidence["volume_before_dependencies"] = observed
            _check_volume(observed, request, policy)
            requirements = [part for name in REQUIREMENTS for part in ("-r", str(repo / name))]
            commands.run("dependencies", pip + ["--log", str(logs / "dependencies.pip.log"),
                         "install", "--no-cache-dir", "--index-url", "https://pypi.org/simple"] +
                         requirements + ["-e", str(repo / "ft_client"), "-e", str(repo)],
                         repo, 3600)
        evidence["phase"] = "VERIFYING"
        verified = _verify(commands, policy, candidate, request, state["patched_tree"], source_files)
        if not building:
            _need(verified["pip_freeze_sha256"] == state["pip_freeze_sha256"], "dependency_freeze_changed")
            if archive_mode:
                _need(verified["generated_metadata_sha256"] == state.get("generated_metadata_sha256"),
                      "generated_metadata_changed")
        observed = _volume_probe(run_process)
        evidence["volume_after"] = observed
        _check_volume(observed, request, policy, installing=False)
        evidence.update(verified)
        if building:
            state.update(status="READY", finished_at=_now(), **verified)
            _write_json(state_path, state)
        evidence.update(status_ok=True, install_success=True, phase="CANDIDATE_READY_NOT_ACTIVATED",
                        install_already_satisfied=not building,
                        next_action="independent_candidate_review_before_any_separate_migration",
                        patched_tree=state["patched_tree"], dependency_manifests=state["dependency_manifests"],
                        failure_reason="")
    except Exception as exc:
        evidence.update(failure_reason=str(exc), phase="FAILED_CLOSED")
        if lock and building and state_path and state:
            if commands and not commands.uncertain:
                try:
                    python = candidate / ".venv" / "Scripts" / "python.exe"
                    _assert_plain(python)
                    if python.is_file():
                        frozen = commands.run("failed-pip-freeze", [str(python), "-I", "-B", "-m", "pip", "freeze", "--all"])
                        freeze_path = commands.logs / "failed-dependencies.freeze.txt"
                        freeze_path.write_text(frozen + "\n", encoding="utf-8")
                        evidence.update(failed_pip_freeze_path=str(freeze_path),
                                        failed_pip_freeze_sha256=_file_sha(freeze_path))
                except Exception as freeze_error:
                    evidence["failed_pip_freeze_error"] = str(freeze_error)
            state.update(status="RECOVERY_REQUIRED" if commands and commands.uncertain else "FAILED",
                         failure_reason=str(exc), finished_at=_now())
            try:
                _write_json(state_path, state)
            except OSError:
                evidence["state_write_failed"] = True
                # An unrecorded failure is not permission to try the build again.
                if commands:
                    commands.uncertain = True
    finally:
        if commands:
            evidence["log_steps"] = commands.steps
        # BaseException deliberately retains the lock as well as BUILDING state.
        completed = evidence["phase"] in ("FAILED_CLOSED", "CANDIDATE_READY_NOT_ACTIVATED")
        if lock and completed and not evidence.get("state_write_failed") and not (commands and commands.uncertain):
            try:
                lock.unlink()
            except OSError as exc:
                evidence.update(status_ok=False, install_success=False, phase="FAILED_CLOSED",
                                recovery_lock_retained=str(lock), failure_reason="lock_release_failed:" + str(exc))
        elif lock:
            evidence["recovery_lock_retained"] = str(lock)
    return evidence
