#!/usr/bin/env python3
"""Fail-closed proof that a filesystem mutation has no live consumer.

This is a small library, not a cleanup scheduler or a second ledger.  Callers
must hold ``mutation_lock`` from proof through the final mutation and must
revalidate the proof immediately before changing the target.
"""

import ast
import contextlib
import copy
import datetime as _dt
import errno
import fcntl
import hashlib
import json
import os
import re
import stat as statmod
import subprocess
import sys
from pathlib import Path


SCHEMA = "pre_mutation_consumer_proof.v1"
MAX_CONTROL_TEXT_BYTES = 8 * 1024 * 1024
MAX_TREE_ENTRIES = 200000
ROOT = Path("/opt/quant-fabric")
PROC_ROOT = Path("/proc")
LSOF_PATH = Path("/usr/bin/lsof")
EXTRA_SYMLINK_ROOTS = (Path("/usr/local/bin"),)
ABSOLUTE_ROOT_RE = re.compile(r"/opt/quant-fabric/[A-Za-z0-9_./+:-]+")
SHELL_ROOT_ASSIGNMENT_RE = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+)?(?P<name>ROOT|QF_ROOT)[ \t]*="
    r"[ \t]*(?P<quote>['\"]?)(?P<value>/opt/quant-fabric)(?P=quote)[ \t]*$"
)
IMPORT_MODULE_RE = re.compile(r"(?:import|from)\s+([A-Za-z_][A-Za-z0-9_.]*)")


class ProofError(RuntimeError):
    pass


def utc_now():
    return _dt.datetime.now(_dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _json_digest(value):
    body = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_resolve(path):
    try:
        return path.resolve()
    except OSError:
        return Path(os.path.abspath(os.path.normpath(str(path))))


def _within(path, parent):
    try:
        _safe_resolve(path).relative_to(_safe_resolve(parent))
        return True
    except ValueError:
        return False


def _lstat_identity(path):
    observed = path.lstat()
    item = {
        "kind": "other", "dev": observed.st_dev, "inode": observed.st_ino,
        "mode": observed.st_mode, "size": observed.st_size,
        "mtime_ns": observed.st_mtime_ns, "ctime_ns": observed.st_ctime_ns,
        "nlink": observed.st_nlink, "allocated_blocks": observed.st_blocks,
    }
    if statmod.S_ISLNK(observed.st_mode):
        item.update(kind="symlink", link_target=os.readlink(str(path)))
    elif statmod.S_ISDIR(observed.st_mode):
        item["kind"] = "directory"
    elif statmod.S_ISREG(observed.st_mode):
        item.update(kind="file", content_sha256=_sha256_file(path))
    return item


def _walk_error(error):
    raise ProofError("incomplete_tree_walk: %s" % error)


def _tree_snapshot(path):
    entries = []
    total_bytes = 0
    unique_allocations = {}
    for base, dirs, files in os.walk(str(path), topdown=True, followlinks=False, onerror=_walk_error):
        dirs.sort()
        files.sort()
        names = list(dirs) + list(files)
        for name in names:
            child = Path(base) / name
            relative = str(child.relative_to(path))
            try:
                item = _lstat_identity(child)
            except OSError as exc:
                raise ProofError("tree entry unreadable: %s: %s" % (child, exc))
            if item.get("kind") == "file":
                total_bytes += int(item.get("size") or 0)
                unique_allocations[(item["dev"], item["inode"])] = item["allocated_blocks"] * 512
            entries.append({"relative": relative, "identity": item})
            if len(entries) > MAX_TREE_ENTRIES:
                raise ProofError("tree exceeds proof entry limit")
    return {
        "kind": "directory",
        "root": _lstat_identity(path),
        "entries": len(entries),
        "bytes": total_bytes,
        "bytes_semantics": "LOGICAL_PATH_SUM_NOT_RELEASED",
        "unique_file_allocated_bytes_estimate": sum(unique_allocations.values()),
        "allocation_scope": "ONE_TARGET_TREE_NOT_ACTUAL_RELEASE_OR_CROSS_TARGET_SUM",
        "tree_sha256": _json_digest(entries),
    }


def snapshot(path):
    """Return a mutation identity; failure is explicit rather than permissive."""
    path = Path(path)
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return {"path": str(path), "exists": False}
    if statmod.S_ISDIR(mode):
        value = _tree_snapshot(path)
    else:
        value = _lstat_identity(path)
    value["path"] = str(path)
    value["exists"] = True
    return value


def _read_text(path):
    try:
        size = path.stat().st_size
        if size > MAX_CONTROL_TEXT_BYTES:
            return None, "control file exceeds text proof limit: %s" % path
        return path.read_text(encoding="utf-8", errors="strict"), None
    except (OSError, UnicodeError) as exc:
        return None, "control file unreadable: %s: %s" % (path, exc)


def _expand_shell_root_paths(text):
    """Resolve literal Hub-root variables before checking shell consumers.

    The consumer proof is deliberately not a shell interpreter.  It only
    recognizes a literal assignment to the one project root it audits, then
    expands the corresponding ``$ROOT`` / ``${ROOT}`` references.  Any other
    variable remains unresolved and therefore cannot create a permissive
    mutation proof.
    """
    values = {
        match.group("name"): match.group("value")
        for match in SHELL_ROOT_ASSIGNMENT_RE.finditer(text)
    }
    expanded = text
    for name, value in values.items():
        expanded = expanded.replace("${%s}" % name, value)
        expanded = expanded.replace("$%s" % name, value)
    return expanded


def _add_file(records, path, unknowns, origin):
    path = Path(path)
    if path.is_symlink():
        path = _safe_resolve(path)
    if not path.is_file():
        unknowns.append({"origin": origin, "path": str(path), "reason": "missing_or_not_regular_file"})
        return
    key = str(path)
    if key in records:
        record = records[key]
        origins = record.setdefault("origins", [record["origin"]])
        if origin not in origins:
            origins.append(origin)
        return
    text, error = _read_text(path)
    if error:
        unknowns.append({"origin": origin, "path": str(path), "reason": error})
        return
    try:
        digest = _sha256_file(path)
    except OSError as exc:
        unknowns.append({"origin": origin, "path": str(path), "reason": str(exc)})
        return
    records[key] = {"path": path, "text": text, "sha256": digest, "origin": origin}


def _add_optional_file(records, path, unknowns, origin):
    path = Path(path)
    if path.exists() or path.is_symlink():
        _add_file(records, path, unknowns, origin)


def _system_control_files(records, unknowns):
    system_root = Path("/etc/systemd/system")
    if system_root.exists():
        try:
            for path in sorted(system_root.rglob("*")):
                if path.is_file() and not path.is_symlink():
                    _add_file(records, path, unknowns, "systemd_unit_or_dropin")
        except OSError as exc:
            unknowns.append({"origin": "systemd", "reason": str(exc)})
    _add_optional_file(records, Path("/etc/crontab"), unknowns, "system_crontab")
    for directory in (Path("/etc/cron.d"), Path("/var/spool/cron"), Path("/var/spool/cron/crontabs")):
        if not directory.exists():
            continue
        try:
            for path in sorted(directory.glob("*")):
                if path.is_file() and not path.is_symlink():
                    _add_file(records, path, unknowns, "cron_file")
        except OSError as exc:
            unknowns.append({"origin": "cron", "path": str(directory), "reason": str(exc)})
    try:
        proc = subprocess.run(
            ["crontab", "-l"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            records["<root-crontab>"] = {
                "path": Path("<root-crontab>"),
                "text": proc.stdout,
                "sha256": hashlib.sha256(proc.stdout.encode("utf-8")).hexdigest(),
                "origin": "root_crontab",
            }
        elif proc.returncode not in (1,):
            unknowns.append({"origin": "root_crontab", "reason": proc.stderr.strip() or "crontab read failed"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        unknowns.append({"origin": "root_crontab", "reason": str(exc)})


def _resolve_job_script(root, script):
    path = Path(str(script))
    if not path.is_absolute():
        path = root / "09_configs" / "hermes" / "scripts" / path
    return path


def _hermes_job_files(root, records, unknowns):
    jobs_path = root / "09_configs" / "hermes" / "cron" / "jobs.json"
    _add_file(records, jobs_path, unknowns, "hermes_jobs_registry")
    if str(jobs_path) not in records:
        return
    try:
        jobs = json.loads(records[str(jobs_path)]["text"])
    except (TypeError, ValueError) as exc:
        unknowns.append({"origin": "hermes_jobs_registry", "path": str(jobs_path), "reason": str(exc)})
        return
    if not isinstance(jobs, dict) or not isinstance(jobs.get("jobs"), list):
        unknowns.append({"origin": "hermes_jobs_registry", "path": str(jobs_path), "reason": "invalid jobs shape"})
        return
    for job in jobs["jobs"]:
        if not isinstance(job, dict) or not job.get("script"):
            continue
        _add_file(records, _resolve_job_script(root, job["script"]), unknowns, "hermes_job:%s" % job.get("name", "unnamed"))


def _python_imports(text):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules


def _resolve_import(root, source_path, module):
    parts = module.split(".")
    roots = [source_path.parent, root / "10_scripts", root / "09_configs" / "hermes" / "scripts"]
    for base in roots:
        module_file = base.joinpath(*parts).with_suffix(".py")
        package_init = base.joinpath(*parts) / "__init__.py"
        if module_file.is_file():
            return module_file
        if package_init.is_file():
            return package_init
    return None


def _is_control_candidate(path):
    return path.suffix.lower() in {
        ".py", ".sh", ".json", ".service", ".timer", ".conf", ".toml", ".yaml", ".yml",
    }


def _expand_control_graph(root, records, unknowns):
    queue = list(records.values())
    seen = set()
    while queue:
        record = queue.pop(0)
        key = str(record["path"])
        if key in seen:
            continue
        seen.add(key)
        text = _expand_shell_root_paths(record["text"])
        for match in ABSOLUTE_ROOT_RE.findall(text):
            candidate = Path(match.rstrip(".,;)'\""))
            # A directory mentioned as a working/log path is itself checked
            # by _path_mentions; only expand regular control files.
            if (candidate.is_file() or candidate.is_symlink()) and _is_control_candidate(candidate):
                before = len(records)
                _add_file(records, candidate, unknowns, "referenced_by:%s" % key)
                if len(records) != before:
                    queue.append(records[str(candidate.resolve())] if str(candidate.resolve()) in records else records.get(str(candidate)))
        if key.endswith(".py"):
            for module in _python_imports(text):
                candidate = _resolve_import(root, Path(key), module)
                if candidate is None:
                    continue
                before = len(records)
                _add_file(records, candidate, unknowns, "imported_by:%s" % key)
                if len(records) != before:
                    queue.append(records.get(str(candidate)))
        for match in re.findall(r"(?:^|[;\n])\s*(?:source|\.)\s+([^\s;]+)", text):
            candidate = (Path(key).parent / match).resolve()
            if candidate.exists():
                before = len(records)
                _add_file(records, candidate, unknowns, "sourced_by:%s" % key)
                if len(records) != before:
                    queue.append(records.get(str(candidate)))


def _control_surface(root):
    records = {}
    unknowns = []
    _system_control_files(records, unknowns)
    _hermes_job_files(root, records, unknowns)
    _expand_control_graph(root, records, unknowns)
    controls = []
    for key in sorted(records):
        record = records[key]
        controls.append({"path": key, "sha256": record["sha256"], "origin": record["origin"], "text": record["text"]})
    generation = _json_digest([{"path": x["path"], "sha256": x["sha256"]} for x in controls])
    return {"files": controls, "unknowns": unknowns, "generation": generation}


def _path_mentions(target, text):
    target = str(target)
    expanded = _expand_shell_root_paths(text)
    normalized = expanded.replace("\\", "/")
    return target in expanded or target in normalized


def _module_mentions(target, text):
    if target.suffix != ".py":
        return False
    stem = target.stem
    return stem in _python_imports(text)


def _symlink_references(target, root):
    hits = []
    unknowns = []
    roots = [root / "06_services", root / "09_configs", root / "10_scripts", *EXTRA_SYMLINK_ROOTS]
    try:
        target_resolved = Path(target).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        return [], [{"origin": "symlink_target", "reason": str(exc)}]
    for base in roots:
        try:
            base_mode = base.stat().st_mode
        except FileNotFoundError:
            continue
        except OSError as exc:
            unknowns.append({"path": str(base), "reason": str(exc)})
            continue
        if not statmod.S_ISDIR(base_mode):
            unknowns.append({"path": str(base), "reason": "symlink_scan_root_not_directory"})
            continue
        try:
            for directory, dirs, files in os.walk(str(base), topdown=True, followlinks=False, onerror=_walk_error):
                dirs.sort()
                files.sort()
                for name in dirs + files:
                    candidate = Path(directory) / name
                    if not statmod.S_ISLNK(candidate.lstat().st_mode):
                        continue
                    try:
                        # Resolve parent aliases, but never dereference the link itself
                        # when deciding whether its directory entry is inside target.
                        location = candidate.parent.resolve(strict=True) / candidate.name
                        internal = _lexical_within(location, target_resolved)
                        if internal:
                            continue
                        resolved = candidate.resolve(strict=True)
                    except (OSError, RuntimeError) as exc:
                        unknowns.append({"path": str(candidate), "reason": str(exc)})
                        continue
                    if _lexical_within(resolved, target_resolved):
                        hits.append(str(candidate))
        except (OSError, ProofError, RuntimeError) as exc:
            unknowns.append({"path": str(base), "reason": str(exc)})
    return sorted(set(hits)), unknowns


def _lexical_within(path, parent):
    try:
        Path(os.path.abspath(path)).relative_to(Path(os.path.abspath(parent)))
        return True
    except ValueError:
        return False


def _verified_disappearance(path, error):
    if not isinstance(error, OSError) or error.errno not in (errno.ENOENT, errno.ESRCH):
        return False
    try:
        path.lstat()
    except OSError as check:
        return check.errno in (errno.ENOENT, errno.ESRCH)
    return False


def _proc_entries(origin):
    try:
        if not statmod.S_ISDIR(PROC_ROOT.stat().st_mode):
            raise ProofError("proc_surface_not_directory")
        entries = sorted(p for p in PROC_ROOT.iterdir() if p.name.isdigit())
        if not entries or str(os.getpid()) not in {p.name for p in entries}:
            raise ProofError("proc_surface_incomplete_or_current_process_missing")
        return entries, []
    except (OSError, ProofError) as exc:
        return [], [{"origin": origin, "path": str(PROC_ROOT), "reason": str(exc)}]


def _proc_link_path(path):
    value = os.readlink(path)
    if value.startswith(("socket:[", "pipe:[", "anon_inode:")):
        return None
    if not os.path.isabs(value):
        raise ProofError("unclassified_proc_link: %s" % path)
    deleted = value.endswith(" (deleted)")
    if deleted:
        value = value[:-10]
    path = Path(value)
    try:
        return path.resolve(strict=True)
    except FileNotFoundError:
        if not deleted:
            raise
        # Only a kernel-marked deleted leaf can be absent. Its parent still has
        # to resolve strictly; strict=False would also suppress access failures.
        return path.parent.resolve(strict=True) / path.name


def _process_references(target):
    hits = []
    unknowns = []
    excluded = set()
    cursor = os.getpid()
    while cursor:
        if str(cursor) in excluded or len(excluded) >= 64:
            unknowns.append({"origin": "proc_ancestry", "reason": "ancestry_cycle_or_limit"})
            break
        excluded.add(str(cursor))
        try:
            # comm in /proc/PID/stat may itself contain spaces and parentheses.
            fields = (PROC_ROOT / str(cursor) / "stat").read_text().rsplit(")", 1)[1].split()
            cursor = int(fields[1])
        except (OSError, ValueError, IndexError) as exc:
            unknowns.append({"origin": "proc_ancestry", "pid": str(cursor), "reason": str(exc)})
            break
    proc_entries, errors = _proc_entries("proc")
    unknowns.extend(errors)
    try:
        expected = Path(target).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        return [], unknowns + [{"origin": "proc_target", "reason": str(exc)}]
    for proc in proc_entries:
        pid = proc.name
        if pid in excluded:
            continue
        try:
            cmdline = (proc / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "surrogateescape")
            exe = _proc_link_path(proc / "exe")
            if exe is None:
                raise ProofError("process_exe_not_filesystem_reference")
        except (OSError, ProofError, RuntimeError) as exc:
            if not _verified_disappearance(proc, exc):
                unknowns.append({"origin": "proc", "pid": pid, "reason": str(exc)})
            continue
        if str(target) in cmdline or _lexical_within(exe, expected):
            hits.append({"pid": pid, "exe": str(exe), "cmdline": cmdline[:1000]})
    return hits, unknowns


def _open_references(target):
    hits, unknowns = [], []
    lsof = str(LSOF_PATH) if LSOF_PATH is not None and LSOF_PATH.is_file() else None
    if lsof:
        try:
            proc = subprocess.run([lsof, "-Fn", "--", str(target)], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=False)
            hits.extend(line[1:] for line in proc.stdout.splitlines() if line.startswith("n"))
            if proc.returncode not in (0, 1) or proc.stderr.strip():
                unknowns.append({"origin": "lsof", "reason": "incomplete_lsof", "exit": proc.returncode,
                                 "stderr": proc.stderr[:1000]})
        except (OSError, subprocess.TimeoutExpired) as exc:
            unknowns.append({"origin": "lsof", "reason": str(exc)})
    try:
        expected = Path(target).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        return hits, unknowns + [{"origin": "proc_fd_target", "reason": str(exc)}]
    # lsof on a directory is not a complete recursive FD inventory.
    proc_entries, errors = _proc_entries("proc_fd")
    unknowns.extend(errors)
    for proc in proc_entries:
        try:
            fds = list((proc / "fd").iterdir())
        except OSError as exc:
            if not _verified_disappearance(proc, exc):
                unknowns.append({"origin": "proc_fd", "path": str(proc / "fd"), "reason": str(exc)})
            continue
        for fd in fds:
            try:
                actual = _proc_link_path(fd)
            except (OSError, ProofError, RuntimeError) as exc:
                if not (_verified_disappearance(proc, exc) or _verified_disappearance(fd, exc)):
                    unknowns.append({"origin": "proc_fd", "path": str(fd), "reason": str(exc)})
                continue
            if actual is not None and _lexical_within(actual, expected):
                hits.append("pid:%s:%s" % (proc.name, actual))
    return sorted(set(hits)), unknowns


def _protected_reasons(target, root, classification):
    reasons = []
    critical_roots = [
        root / "00_root_seed",
        root / "14_ledgers",
        root / "06_services" / "cloud-hub-api",
    ]
    active_hermes = root / "06_services" / "hermes" / "hermes-agent"
    if active_hermes.exists() and _within(target, active_hermes.resolve()):
        reasons.append("active_hermes_runtime")
    for critical in critical_roots:
        if _within(target, critical):
            reasons.append("critical_surface:%s" % critical)
    critical_names = {
        "tasks.jsonl", "results.jsonl", "evidence_index.jsonl", "current_root_package.json",
        "authorization_scope.json", "trading_gate.json", "credential_root.json",
    }
    if target.name in critical_names:
        reasons.append("critical_object_name")
    if _within(target, root / "03_evidence") and classification not in {
        "DUPLICATE_REGENERABLE", "CACHE", "TEMP", "LOG", "SUPERSEDED_AUDIT_COPY",
    }:
        reasons.append("evidence_requires_explicit_safe_classification")
    return sorted(set(reasons))


class ControlSnapshot:
    """In-process planning snapshot; never a substitute for mutation revalidation."""

    def __init__(self, root, surface):
        self.root = str(Path(root))
        self._surface = surface

    def index(self):
        surface = self._surface
        return copy.deepcopy({
            "scope": "PREFLIGHT_ONLY_NOT_MUTATION_AUTHORIZATION",
            "root": self.root,
            "generation": surface["generation"],
            "files": [{k: v for k, v in item.items() if k != "text"} for item in surface["files"]],
            "edges": surface.get("edges", []),
            "semantic_binding": surface.get("semantic_binding"),
            "read_required": surface.get("read_required", []),
            "unknowns": surface["unknowns"],
        })


def capture_control_snapshot(root=ROOT, *, semantic_trust=None):
    """Capture the control graph once. Live process/open/alias checks stay per target."""
    root = Path(root)
    if semantic_trust is None:
        surface = _control_surface(root)
    else:
        from semantic_edges import build_surface
        surface = build_surface(root, sys.modules[__name__], semantic_trust)
    return ControlSnapshot(root, surface)


def prove_before_mutate(path, operation, root=ROOT, classification="UNKNOWN", declared_role="cleanup_target", *, semantic_trust=None):
    if semantic_trust is None:
        return _prove_with_surface(path, operation, root, classification, declared_role, None, False)
    control = capture_control_snapshot(root, semantic_trust=semantic_trust)
    return prove_from_snapshot(control, path, operation, classification, declared_role, compact=False)


def prove_from_snapshot(control, path, operation, classification="UNKNOWN", declared_role="cleanup_target", *, compact=True):
    if not isinstance(control, ControlSnapshot):
        raise TypeError("in_process_control_snapshot_required")
    return _prove_with_surface(path, operation, Path(control.root), classification,
                               declared_role, control._surface, compact)


def prove_many(requests, root=ROOT, *, semantic_trust=None):
    """One shared index, compact target proofs, no mutation or durable consumption."""
    requests = list(requests)
    if not 1 <= len(requests) <= 16:
        raise ValueError("batch_requires_one_to_sixteen_targets")
    control = capture_control_snapshot(root, semantic_trust=semantic_trust)
    proofs = [prove_from_snapshot(control, item["path"], item["operation"],
                                 item.get("classification", "UNKNOWN"),
                                 item.get("declared_role", "cleanup_target")) for item in requests]
    return {"scope": "PREFLIGHT_ONLY_NOT_MUTATION_AUTHORIZATION",
            "control_snapshot": control.index(), "proofs": proofs}


def _prove_with_surface(path, operation, root, classification, declared_role, surface, compact):
    root = Path(root)
    path = Path(path)
    unknowns = []
    try:
        target_snapshot = snapshot(path)
    except (OSError, ProofError) as exc:
        target_snapshot = {"path": str(path), "exists": False}
        unknowns.append({"origin": "target_snapshot", "reason": str(exc)})
    if surface is None:
        surface = _control_surface(root)
    unknowns.extend(surface["unknowns"])
    binding = surface.get("semantic_binding")
    if binding is not None:
        request = {"target": str(path), "operation": operation, "classification": classification}
        if request not in binding.get("allowed_mutations", []):
            unknowns.append({"origin": "semantic_policy", "reason": "outside_exact_cache_scope"})
    text_refs = []
    import_refs = []
    target_abs = str(path)
    for record in surface["files"]:
        if record.get("strength") == "READ_AUDIT_TERMINAL":
            continue
        if record["path"] == target_abs:
            continue
        if _path_mentions(path, record["text"]):
            text_refs.append(record["path"])
        if _module_mentions(path, record["text"]):
            import_refs.append(record["path"])
        if path.is_file() and path.name and re.search(r"(?<![A-Za-z0-9_.-])%s(?![A-Za-z0-9_.-])" % re.escape(path.name), record["text"]):
            if record["path"] not in text_refs and record["path"] != target_abs:
                text_refs.append(record["path"])
    symlinks, symlink_unknowns = _symlink_references(path, root)
    process_refs, process_unknowns = _process_references(path)
    open_refs, open_unknowns = _open_references(path)
    unknowns.extend(symlink_unknowns)
    unknowns.extend(process_unknowns)
    unknowns.extend(open_unknowns)
    protected = _protected_reasons(path, root, classification)
    consumers = {
        "text": sorted(set(text_refs)),
        "imports": sorted(set(import_refs)),
        "symlinks": symlinks,
        "processes": process_refs,
        "open_files": sorted(set(open_refs)),
    }
    if binding is not None:
        required = []
        try:
            target_mode = path.stat().st_mode
            target_resolved = path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            target_mode = None
            target_resolved = None
            unknowns.append({"origin": "read_required_target_identity", "path": str(path), "reason": str(exc)})
        for name in surface.get("read_required", []):
            candidate = Path(name)
            same_inode = False
            try:
                if target_mode is None:
                    continue
                candidate.stat()
                resolved = candidate.resolve(strict=True)
                if statmod.S_ISREG(target_mode):
                    same_inode = candidate.samefile(path)
                elif not statmod.S_ISDIR(target_mode):
                    raise ProofError("unclassified_read_required_target_type")
            except (OSError, ProofError, RuntimeError) as exc:
                unknowns.append({"origin": "read_required_identity", "path": name, "reason": str(exc)})
                continue
            if _lexical_within(resolved, target_resolved) or same_inode:
                required.append(name)
        consumers["read_required"] = sorted(set(required))
    reasons = []
    if not target_snapshot.get("exists"):
        reasons.append("target_absent")
    if any(consumers.values()):
        reasons.append("live_or_declared_consumer")
    if protected:
        reasons.append("protected_surface")
    if unknowns:
        reasons.append("unknown_consumer_or_identity")
    safe = bool(target_snapshot.get("exists")) and not any(consumers.values()) and not protected and not unknowns
    status = "SAFE_TO_MUTATE" if safe else ("ABSTAIN_UNKNOWN" if unknowns else "BLOCK_MUTATION")
    proof = {
        "schema": SCHEMA,
        "proof_id": None,
        "generated_at": utc_now(),
        "operation": operation,
        "declared_role": declared_role,
        "classification": classification,
        "target": str(path),
        "target_snapshot": target_snapshot,
        "control_generation": surface["generation"],
        "consumers": consumers,
        "protected_reasons": protected,
        "unknowns": unknowns,
        "reasons": sorted(set(reasons)),
        "safe": safe,
        "status": status,
    }
    if compact:
        proof["control_files_ref"] = surface["generation"]
        proof["control_file_count"] = len(surface["files"])
        proof["scope"] = "PREFLIGHT_ONLY_NOT_MUTATION_AUTHORIZATION"
    else:
        proof["control_files"] = [{"path": x["path"], "sha256": x["sha256"], "origin": x["origin"]} for x in surface["files"]]
    if binding is not None:
        proof["semantic_policy_binding"] = _json_digest(binding)
    proof["proof_id"] = _json_digest({k: v for k, v in proof.items() if k not in {"proof_id", "generated_at"}})
    return proof


def revalidate_before_mutate(proof, root=ROOT, *, semantic_trust=None):
    options = {"semantic_trust": semantic_trust} if semantic_trust is not None else {}
    # Always recapture the graph and live consumers; never trust the shared index.
    current = prove_before_mutate(
        proof["target"],
        proof["operation"],
        root=root,
        classification=proof.get("classification", "UNKNOWN"),
        declared_role=proof.get("declared_role", "cleanup_target"),
        **options,
    )
    target_unchanged = current.get("target_snapshot") == proof.get("target_snapshot")
    control_unchanged = current.get("control_generation") == proof.get("control_generation")
    safe = bool(current.get("safe")) and target_unchanged and control_unchanged
    reasons = list(current.get("reasons") or [])
    if not target_unchanged:
        reasons.append("target_changed_after_proof")
    if not control_unchanged:
        reasons.append("control_surface_changed_after_proof")
    return {
        "schema": SCHEMA,
        "checked_at": utc_now(),
        "original_proof_id": proof.get("proof_id"),
        "current_proof_id": current.get("proof_id"),
        "target_unchanged": target_unchanged,
        "control_unchanged": control_unchanged,
        "current_status": current.get("status"),
        "current_consumers": current.get("consumers"),
        "safe": safe,
        "status": "REVALIDATED_SAFE" if safe else "REVALIDATION_BLOCKED",
        "reasons": sorted(set(reasons)),
    }


@contextlib.contextmanager
def mutation_lock(root=ROOT):
    preferred = Path(os.environ.get("QF_PRE_MUTATION_LOCK", "/run/lock/quant-fabric-pre-mutation-consumer-proof.lock"))
    try:
        preferred.parent.mkdir(parents=True, exist_ok=True)
        lock_path = preferred
        handle = lock_path.open("a+")
    except OSError:
        lock_path = Path(root) / "08_backups" / ".pre-mutation-consumer-proof.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = lock_path.open("a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield str(lock_path)
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()
