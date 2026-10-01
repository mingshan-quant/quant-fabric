#!/usr/bin/env python3
"""Fail-closed proof that a filesystem mutation has no live consumer.

This is a small library, not a cleanup scheduler or a second ledger.  Callers
must hold ``mutation_lock`` from proof through the final mutation and must
revalidate the proof immediately before changing the target.
"""

import ast
import contextlib
import datetime as _dt
import fcntl
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


SCHEMA = "pre_mutation_consumer_proof.v1"
MAX_CONTROL_TEXT_BYTES = 8 * 1024 * 1024
MAX_TREE_ENTRIES = 200000
ROOT = Path("/opt/quant-fabric")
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
    stat = path.lstat()
    if path.is_symlink():
        return {
            "kind": "symlink",
            "dev": stat.st_dev,
            "inode": stat.st_ino,
            "mode": stat.st_mode,
            "size": stat.st_size,
            "mtime_ns": getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000)),
            "link_target": os.readlink(str(path)),
        }
    if path.is_dir():
        return {
            "kind": "directory",
            "dev": stat.st_dev,
            "inode": stat.st_ino,
            "mode": stat.st_mode,
            "size": stat.st_size,
            "mtime_ns": getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000)),
        }
    if path.is_file():
        return {
            "kind": "file",
            "dev": stat.st_dev,
            "inode": stat.st_ino,
            "mode": stat.st_mode,
            "size": stat.st_size,
            "mtime_ns": getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000)),
            "content_sha256": _sha256_file(path),
        }
    return {
        "kind": "other",
        "dev": stat.st_dev,
        "inode": stat.st_ino,
        "mode": stat.st_mode,
        "size": stat.st_size,
        "mtime_ns": getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000)),
    }


def _tree_snapshot(path):
    entries = []
    total_bytes = 0
    for base, dirs, files in os.walk(str(path), topdown=True, followlinks=False):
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
            entries.append({"relative": relative, "identity": item})
            if len(entries) > MAX_TREE_ENTRIES:
                raise ProofError("tree exceeds proof entry limit")
    return {
        "kind": "directory",
        "root": _lstat_identity(path),
        "entries": len(entries),
        "bytes": total_bytes,
        "tree_sha256": _json_digest(entries),
    }


def snapshot(path):
    """Return a mutation identity; failure is explicit rather than permissive."""
    path = Path(path)
    if not (path.exists() or path.is_symlink()):
        return {"path": str(path), "exists": False}
    if path.is_dir() and not path.is_symlink():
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
        origins = records[key].setdefault("origins", [records[key]["origin"]])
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
    records[key] = {"path": path, "text": text, "sha256": digest, "origin": origin, "origins": [origin]}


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
        controls.append({"path": key, "sha256": record["sha256"], "origin": record["origin"], "origins": sorted(set(record.get("origins", []) + [record["origin"]])), "text": record["text"]})
    generation = _json_digest([{"path": x["path"], "sha256": x["sha256"], "origins": x["origins"]} for x in controls])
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
    roots = [root / "06_services", root / "09_configs", root / "10_scripts", Path("/usr/local/bin")]
    for base in roots:
        if not base.exists():
            continue
        try:
            for directory, dirs, files in os.walk(str(base), topdown=True, followlinks=False):
                dirs.sort()
                files.sort()
                for name in dirs + files:
                    candidate = Path(directory) / name
                    if not candidate.is_symlink():
                        continue
                    try:
                        resolved = _safe_resolve(candidate)
                    except OSError as exc:
                        unknowns.append({"path": str(candidate), "reason": str(exc)})
                        continue
                    # A link inside the target tree is part of the object
                    # being examined, not an external active alias.
                    if _within(candidate, target):
                        continue
                    if _within(resolved, target):
                        hits.append(str(candidate))
        except OSError as exc:
            unknowns.append({"path": str(base), "reason": str(exc)})
    return sorted(set(hits)), unknowns


def _process_references(target):
    hits = []
    unknowns = []
    excluded = set()
    cursor = os.getpid()
    while cursor:
        excluded.add(str(cursor))
        try:
            fields = (Path("/proc") / str(cursor) / "stat").read_text().split()
            cursor = int(fields[3])
        except (OSError, ValueError, IndexError):
            break
    proc_root = Path("/proc")
    try:
        proc_entries = sorted(proc_root.glob("[0-9]*"))
    except OSError as exc:
        return [], [{"origin": "proc", "reason": str(exc)}]
    for proc in proc_entries:
        pid = proc.name
        if pid in excluded:
            continue
        try:
            exe = _safe_resolve(proc / "exe")
            cmdline = (proc / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "ignore")
        except OSError:
            continue
        if str(target) in cmdline or _within(exe, target):
            hits.append({"pid": pid, "exe": str(exe), "cmdline": cmdline[:1000]})
    return hits, unknowns


def _open_references(target):
    lsof = "/usr/bin/lsof" if Path("/usr/bin/lsof").exists() else None
    if lsof:
        try:
            proc = subprocess.run([lsof, "-Fn", "--", str(target)], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=False)
            if proc.returncode in (0, 1):
                return [line[1:] for line in proc.stdout.splitlines() if line.startswith("n")], []
        except (OSError, subprocess.TimeoutExpired) as exc:
            return [], [{"origin": "lsof", "reason": str(exc)}]
    hits = []
    unknowns = []
    expected = _safe_resolve(target)
    try:
        proc_entries = sorted(Path("/proc").glob("[0-9]*"))
    except OSError as exc:
        return [], [{"origin": "proc_fd", "reason": str(exc)}]
    for proc in proc_entries:
        try:
            fds = list((proc / "fd").iterdir())
        except OSError:
            continue
        for fd in fds:
            try:
                actual = _safe_resolve(fd)
            except OSError:
                continue
            if actual == expected or _within(actual, expected):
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



def _old_uv_reference_evidence(target, record, root):
    """Type observed literals without inferring what an application reads.

    This function never changes the consumer sets, unknowns, or safe decision.
    A historical manifest can still be consumed by a live restore operation.
    """
    mission = root / "04_reports" / "CODEX-QUANT-ROOT-ASCENT-20260909"
    targets = {mission / "hermes-upgrade" / "cache",
               mission / "integrated-20260912" / "hermes-upgrade" / "cache"}
    if target not in targets:
        return None
    pins = {
        "7748ec0880e34428f7371fc0d1d7db3aa8723db88c79c66eb67e3221d88e5951": (
            "INVENTORY_LITERAL", ("/selected_paths/*/*/path",)),
        "860e0bb4d0932ef54125c81a5c5d9178602f7dfa885f82a8568d280afef22967": (
            "HARDLINK_OBSERVATION_LITERAL", ("/resource_graph/cross_bucket_hardlink_edges/*/a",)),
        "48a07a8c83e2bd6f1aa3502e8bc4761bd82c41c8995a7898431fb3dba4748628": (
            "COMPLETED_PURGE_RECEIPT_LITERAL", ("/items/*/original_cache",)),
        "2374fb6bd0a93ff75f107efaa3785ccb1ab70a7b09639393232ef19076d405a6": (
            "COMPLETED_OPERATION_LITERAL", ("/groups/*/targets/*",)),
        "fe4f1fd17c6de31153d051ffdbca0345129bd3057ab1f10471d1d36ffd863644": (
            "RECOVERY_MANIFEST_LITERAL", ("/group/targets/*", "/items/*/path")),
        "1a4c24ce6b66b724b112307e825a2cafb30cff5806e01ab2572c03bbfacc7307": (
            "EMBEDDED_PURGE_RECEIPT_LITERAL", (
                "/registry-charges-readback.json/value/capacity~1cache-archive-purge-receipt.json/items/*/original_cache",)),
        "c90213b9754918465e28f9e202c5540a9ee298bf081efbf495046d953754150c": (
            "INVENTORY_LITERAL", ("/largest/*/1", "/symlinks/*/path", "/symlinks/*/target", "/buckets/*")),
    }
    result = {
        "path": record["path"], "sha256": record["sha256"],
        "origins": sorted(set(record.get("origins", []) + [record["origin"]])),
        "kind": "UNCLASSIFIED_TEXT_REFERENCE",
        "dependency_status": "UNKNOWN_READER_BEHAVIOR",
        "retirement_qualified": False, "blocks_mutation": True,
    }
    pin = record["sha256"]
    if pin not in pins or hashlib.sha256(record["text"].encode("utf-8")).hexdigest() != pin:
        return result
    kind, patterns = pins[pin]
    patterns = [tuple(pattern.split("/")[1:]) for pattern in patterns]
    matches = []
    counts = {}
    member_names = 0

    def add_match(parts):
        pattern = next((p for p in patterns if len(p) == len(parts)
                        and all(a == "*" or a == b for a, b in zip(p, parts))), None)
        if pattern is None:
            return False
        matches.append("/" + "/".join(parts))
        key = "/" + "/".join(pattern)
        counts[key] = counts.get(key, 0) + 1
        return True

    try:
        data = json.loads(record["text"])
        stack = [((), data)]
        nodes = 0
        while stack:
            parts, value = stack.pop()
            nodes += 1
            if nodes > 200000 or len(parts) > 128:
                return result
            if isinstance(value, dict):
                for key, child in value.items():
                    child_parts = parts + (key.replace("~", "~0").replace("/", "~1"),)
                    if str(target) in key:
                        if not add_match(child_parts):
                            return result
                        member_names += 1
                    stack.append((child_parts, child))
            elif isinstance(value, list):
                stack.extend((parts + (str(i),), child) for i, child in enumerate(value))
            elif isinstance(value, str) and _path_mentions(target, value):
                if not add_match(parts):
                    return result
    except (ValueError, TypeError, RecursionError):
        return result
    if not matches:
        return result
    result.update({
        "kind": kind, "literal_count": len(matches),
        "member_name_count": member_names,
        "field_counts": dict(sorted(counts.items())),
        "pointers_sha256": _json_digest(sorted(matches)),
        "pointer_samples": sorted(matches)[:2],
    })
    if kind == "RECOVERY_MANIFEST_LITERAL":
        result["dependency_status"] = "UNKNOWN_READER_AND_RESTORE_OBLIGATION"
    return result


def prove_before_mutate(path, operation, root=ROOT, classification="UNKNOWN", declared_role="cleanup_target"):
    root = Path(root)
    path = Path(path)
    unknowns = []
    try:
        target_snapshot = snapshot(path)
    except (OSError, ProofError) as exc:
        target_snapshot = {"path": str(path), "exists": False}
        unknowns.append({"origin": "target_snapshot", "reason": str(exc)})
    surface = _control_surface(root)
    unknowns.extend(surface["unknowns"])
    text_refs = []
    reference_evidence = []
    import_refs = []
    target_abs = str(path)
    for record in surface["files"]:
        if record["path"] == target_abs:
            continue
        if _path_mentions(path, record["text"]):
            text_refs.append(record["path"])
            evidence = _old_uv_reference_evidence(path, record, root)
            if evidence is not None:
                reference_evidence.append(evidence)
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
        "control_files": [{"path": x["path"], "sha256": x["sha256"], "origin": x["origin"], "origins": sorted(set(x.get("origins", []) + [x["origin"]]))} for x in surface["files"]],
        "consumers": consumers,
        "reference_evidence": reference_evidence,
        "protected_reasons": protected,
        "unknowns": unknowns,
        "reasons": sorted(set(reasons)),
        "safe": safe,
        "status": status,
    }
    proof["proof_id"] = _json_digest({k: v for k, v in proof.items() if k not in {"proof_id", "generated_at"}})
    return proof


def revalidate_before_mutate(proof, root=ROOT):
    current = prove_before_mutate(
        proof["target"],
        proof["operation"],
        root=root,
        classification=proof.get("classification", "UNKNOWN"),
        declared_role=proof.get("declared_role", "cleanup_target"),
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
