#!/usr/bin/env python3
"""Offline import integrity and conservative publication-hygiene checks.

This is not economic or independent acceptance. Findings require quarantine
and human review; this module never edits, moves, or deletes scanned files.
"""

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat


DEFAULT_MANIFEST = "evidence/source-manifest.json"
DEFAULT_WAIVERS = "evidence/publication-waivers.json"
WAIVABLE_RULES = {"private_key_material", "github_pat", "jev_api_key", "sk_api_key"}
CHUNK_SIZE = 128 * 1024
MAX_LINE_BYTES = 1024 * 1024
TEMPLATE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".placeholder")
INSTALLED_DIRS = {".venv", "venv", "virtualenv", "env", "node_modules",
                  "site-packages", "dist-packages", "__pypackages__"}
CREDENTIAL_DIRS = {".ssh", ".aws", ".azure", ".gnupg"}
CREDENTIAL_NAMES = {"credentials", "credentials.json", "secrets.json",
                    "service-account.json", "service_account.json",
                    ".netrc", "_netrc", ".npmrc", ".pypirc",
                    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"}
PRIVATE_KEY = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|PuTTY-User-Key-File-[23]:"
)
LITERAL_PATTERNS = (
    ("github_pat", re.compile(
        r"(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9_]{20,}|"
        r"github_pat_[A-Za-z0-9_]{20,})(?![A-Za-z0-9_])")),
    ("jev_api_key", re.compile(
        r"(?<![A-Za-z0-9_])(?:(?:Jevapikey|jevapikey)[A-Za-z0-9_-]{12,}|"
        r"apikey_[0-9a-fA-F]{32,64}_[0-9a-fA-F]{64})"
        r"(?![A-Za-z0-9_])")),
    ("sk_api_key", re.compile(
        r"(?<![A-Za-z0-9_])sk-[A-Za-z0-9_-]{16,}(?![A-Za-z0-9_])")),
)
ASSIGNMENT = re.compile(
    r'''(?ix)(?<![\w]) ["']?
    (?P<name>[a-z_][a-z0-9_.-]*(?:token|password|passwd|secret|api[_-]?key)|
    token|password|passwd|secret|api[_-]?key) ["']? \s* [=:] \s*
    (?:"(?P<double>[^"\r\n]*)"|'(?P<single>[^'\r\n]*)'|
    (?P<bare>[^\s,;\#}\]\)]+))'''
)
PLACEHOLDER = re.compile(
    r"(?i)(?:placeholder|changeme|change_me|replace_me|replace[-_]?(?:this|with)|"
    r"your[-_]|example|sample|dummy|not[-_]?real|redacted|<[^>]*>|\$\{|\{\{)"
)


def _issue(rule, path=None, line=None, entry=None, quarantine=False):
    result = {"rule": rule}
    if path is not None:
        result["path"] = path
    if line is not None:
        result["line"] = line
    if entry is not None:
        result["entry"] = entry
    if quarantine:
        result["action"] = "quarantine_required"
    return result


def _relative_path(value):
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        return None
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in value.split("/")):
        return None
    if re.match(r"^[A-Za-z]:", value):
        return None
    return path


def _safe_path(root, relative):
    """Reject symlinks, even in-root ones, instead of trusting mutable targets."""
    candidate = root.joinpath(*relative.parts)
    for length in range(1, len(relative.parts) + 1):
        part = root.joinpath(*relative.parts[:length])
        if part.is_symlink():
            try:
                part.resolve().relative_to(root)
            except (ValueError, OSError, RuntimeError):
                return None, "symlink_escape"
            return None, "symlink_not_allowed"
    return candidate, None


def _open_regular(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("not a regular file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def verify_manifest(root, manifest_path=DEFAULT_MANIFEST):
    """Verify list / {entries: [...]} / {files: [...]} manifest formats."""
    root = Path(root).resolve()
    issues = []
    checked = 0
    skipped_self = 0
    manifest_relative = _relative_path(os.fspath(manifest_path))
    if manifest_relative is None:
        return {"ok": False, "checked_files": 0, "skipped_self": 0,
                "issues": [_issue("unsafe_manifest_path")]}
    try:
        path, problem = _safe_path(root, manifest_relative)
        if problem:
            raise ValueError("unsafe manifest")
        with _open_regular(path) as stream:
            document = json.load(stream)
    except (OSError, ValueError, RuntimeError, UnicodeError):
        return {"ok": False, "checked_files": 0, "skipped_self": 0,
                "issues": [_issue("manifest_unreadable_or_invalid",
                                  manifest_relative.as_posix())]}
    if isinstance(document, list):
        entries = document
    elif isinstance(document, dict):
        entries = document.get("entries", document.get("files"))
    else:
        entries = None
    if not isinstance(entries, list):
        return {"ok": False, "checked_files": 0, "skipped_self": 0,
                "issues": [_issue("invalid_manifest_entries")]}
    if not entries:
        issues.append(_issue("empty_manifest"))
    seen = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            issues.append(_issue("invalid_entry", entry=index))
            continue
        relative = _relative_path(entry.get("path"))
        if relative is None:
            issues.append(_issue("unsafe_entry_path", entry=index))
            continue
        name = relative.as_posix()
        if name in seen:
            issues.append(_issue("duplicate_entry", name, entry=index))
            continue
        seen.add(name)
        if relative == manifest_relative:
            skipped_self += 1
            continue
        digest, size = entry.get("sha256"), entry.get("size_bytes")
        if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)
                or type(size) is not int or size < 0):
            issues.append(_issue("invalid_entry_metadata", name, entry=index))
            continue
        try:
            path, problem = _safe_path(root, relative)
            if problem:
                issues.append(_issue(problem, name))
                continue
            hasher = hashlib.sha256()
            actual_size = 0
            with _open_regular(path) as stream:
                before = os.fstat(stream.fileno())
                for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
                    actual_size += len(chunk)
                    hasher.update(chunk)
                after = os.fstat(stream.fileno())
            checked += 1
            if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                issues.append(_issue("file_changed_during_check", name))
            if actual_size != size:
                issues.append(_issue("size_mismatch", name))
            if hasher.hexdigest() != digest.lower():
                issues.append(_issue("hash_mismatch", name))
        except FileNotFoundError:
            issues.append(_issue("missing_file", name))
        except (OSError, ValueError, RuntimeError):
            issues.append(_issue("unreadable_or_nonregular_file", name))
    if not checked and not issues:
        issues.append(_issue("no_source_files_verified"))
    alias_count = 0
    if isinstance(document, dict):
        declared = {e.get("path"): e for e in entries if isinstance(e, dict)}
        aliases = document.get("aliases", [])
        if not isinstance(aliases, list):
            issues.append(_issue("invalid_aliases"))
            aliases = []
        sources = {e.get("source") for e in entries
                   if isinstance(e, dict) and isinstance(e.get("source"), str)}
        for index, alias in enumerate(aliases):
            if not isinstance(alias, dict):
                issues.append(_issue("invalid_alias", entry=index)); continue
            source = alias.get("source")
            relative = _relative_path(alias.get("repository_path"))
            if (not isinstance(source, str) or not source or "\0" in source
                    or ".." in source.replace("\\", "/").split("/")
                    or relative is None):
                issues.append(_issue("unsafe_alias_mapping", entry=index)); continue
            name = relative.as_posix()
            if source in sources:
                issues.append(_issue("duplicate_alias_source", name, entry=index))
            sources.add(source)
            target = declared.get(name)
            if (target is None or alias.get("sha256") != target.get("sha256")
                    or not isinstance(alias.get("sha256"), str)):
                issues.append(_issue("alias_target_identity_mismatch", name, entry=index))
            else:
                alias_count += 1
        # Secondary provenance indexes must not silently contradict the manifest.
        support_relative = _relative_path("evidence/support-artifacts.json")
        if support_relative.as_posix() in declared:
            try:
                support_path, problem = _safe_path(root, support_relative)
                if problem: raise ValueError(problem)
                with _open_regular(support_path) as stream: support = json.load(stream)
                if not isinstance(support, list): raise ValueError("support list")
                for ref in support:
                    if not isinstance(ref, dict): raise ValueError("support record")
                    item = declared.get(ref.get("path"))
                    if item is None or any(ref.get(k) != item.get(k)
                                           for k in ("sha256", "size_bytes")):
                        issues.append(_issue("support_identity_mismatch", ref.get("path")))
            except (OSError, ValueError, RuntimeError, UnicodeError):
                issues.append(_issue("support_index_invalid"))
    return {"ok": not issues, "checked_files": checked,
            "checked_aliases": alias_count, "skipped_self": skipped_self, "issues": issues}


def _placeholder(value):
    if PLACEHOLDER.search(value):
        return True
    # Repeated x/0 fixtures and repeated alphabets are unmistakably synthetic.
    payload = re.sub(r"^(?:github_pat_|gh[pousr]_|sk-(?:proj-|svcacct-)?|jevapikey|apikey_)",
                     "", value, flags=re.IGNORECASE)
    return (not payload or len(set(payload.lower())) <= 2
            or payload.lower() in {"abcdefghijklmnopqrstuvwxyz", "0123456789"})


def _high_entropy(value):
    if len(value) < 20 or _placeholder(value):
        return False
    if not re.fullmatch(r"[A-Za-z0-9_+/=.!@%:-]+", value):
        return False
    if value.startswith(("http:", "https:", "file:")):
        return False
    if not any(c.isalpha() for c in value):
        return False
    if not (any(c.isdigit() for c in value)
            or (any(c.islower() for c in value) and any(c.isupper() for c in value))):
        return False
    counts = Counter(value)
    entropy = -sum((count / len(value)) * math.log2(count / len(value))
                   for count in counts.values())
    return entropy >= 3.5 and len(counts) >= 10


def _path_rule(relative, is_directory=False):
    name = relative.name.lower()
    if is_directory:
        if name in INSTALLED_DIRS:
            return "installed_environment"
        if name in CREDENTIAL_DIRS or relative.as_posix().lower().endswith(".config/gcloud"):
            return "credential_directory"
        return None
    if name.endswith(TEMPLATE_SUFFIXES):
        return None
    if name == ".env" or name.startswith(".env.") or name.endswith(".env"):
        return "real_env_file"
    if name in CREDENTIAL_NAMES or name.endswith((".pem", ".key", ".p12", ".pfx")):
        return "credential_file"
    if name.endswith((".db", ".sqlite", ".sqlite3", ".duckdb", ".mdb",
                      ".db-wal", ".db-shm", ".db-journal")):
        return "database_file"
    if name.endswith((".zip", ".tgz", ".tar.gz", ".tar", ".tar.bz2", ".tar.xz")):
        return "archive_file"
    if name == "pyvenv.cfg":
        return "installed_environment"
    return None


def _scan_file(path, relative, findings):
    try:
        with _open_regular(path) as stream:
            before = os.fstat(stream.fileno())
            hasher = hashlib.sha256()
            line_number = 0
            while True:
                raw = stream.readline(MAX_LINE_BYTES + 1)
                if not raw:
                    break
                line_number += 1
                if len(raw) > MAX_LINE_BYTES:
                    findings.append(_issue("oversized_line_unscanned", relative,
                                           line_number, quarantine=True))
                    return None
                hasher.update(raw)
                line = raw.decode("utf-8", errors="replace")
                rules = set()
                if PRIVATE_KEY.search(line):
                    rules.add("private_key_material")
                for rule, pattern in LITERAL_PATTERNS:
                    if any(not _placeholder(match.group()) for match in pattern.finditer(line)):
                        rules.add(rule)
                for match in ASSIGNMENT.finditer(line):
                    value = next(value for value in (match.group("double"),
                                 match.group("single"), match.group("bare")) if value is not None)
                    if _high_entropy(value):
                        rules.add("high_entropy_secret_assignment")
                for rule in sorted(rules):
                    findings.append(_issue(rule, relative, line_number, quarantine=True))
            after = os.fstat(stream.fileno())
            if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                findings.append(_issue("file_changed_during_check", relative, quarantine=True))
                return None
            return hasher.hexdigest()
    except (OSError, ValueError, RuntimeError):
        findings.append(_issue("unreadable_or_nonregular_file", relative, quarantine=True))
    return None


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _load_waivers(root, waiver_path):
    """Accept a list or {waivers: [...]} of exact records; never echo reasons."""
    if waiver_path is None:
        return [], []
    relative = _relative_path(os.fspath(waiver_path))
    if relative is None:
        return [], [_issue("unsafe_waiver_path", quarantine=True)]
    label = relative.as_posix()
    try:
        path, problem = _safe_path(root, relative)
        if problem:
            raise ValueError("unsafe waiver file")
        with _open_regular(path) as stream:
            document = json.load(stream, object_pairs_hook=_unique_json_object)
    except FileNotFoundError:
        if label == DEFAULT_WAIVERS:
            return [], []
        return [], [_issue("waiver_file_missing", label, quarantine=True)]
    except (OSError, ValueError, RuntimeError, UnicodeError):
        return [], [_issue("waiver_file_invalid", label, quarantine=True)]
    records = document.get("waivers") if isinstance(document, dict) else document
    if not isinstance(records, list):
        return [], [_issue("waiver_records_invalid", label, quarantine=True)]
    valid = []
    errors = []
    seen = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict) or set(record) != {"path", "sha256", "rule", "line", "reason"}:
            errors.append(_issue("waiver_record_invalid", label, entry=index, quarantine=True))
            continue
        target = _relative_path(record["path"])
        digest, line, rule, reason = (record["sha256"], record["line"],
                                     record["rule"], record["reason"])
        if (target is None or target == relative or ".git" in target.parts
                or any(char in record["path"] for char in "*?[]")
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)
                or type(line) is not int or line <= 0
                or not isinstance(rule, str) or rule not in WAIVABLE_RULES
                or not isinstance(reason, str) or not reason.strip()):
            errors.append(_issue("waiver_record_invalid", label, entry=index, quarantine=True))
            continue
        name = target.as_posix()
        key = (name, rule, line)
        if key in seen:
            errors.append(_issue("waiver_record_duplicate", label, entry=index, quarantine=True))
            continue
        seen.add(key)
        try:
            path, problem = _safe_path(root, target)
            if problem or not path.is_file():
                raise ValueError("unsafe or missing target")
        except (OSError, ValueError, RuntimeError):
            errors.append(_issue("waiver_target_unsafe_or_missing", label,
                                 entry=index, quarantine=True))
            continue
        valid.append({"path": name, "sha256": digest.lower(), "rule": rule, "line": line})
    # An invalid record disables the complete waiver set, not just that record.
    return ([] if errors else valid), errors


def _apply_waivers(findings, records, digests, waiver_errors):
    matching = {(item.get("path"), item["rule"], item.get("line")) for item in findings}
    errors = list(waiver_errors)
    for index, record in enumerate(records):
        key = (record["path"], record["rule"], record["line"])
        if digests.get(record["path"]) != record["sha256"]:
            errors.append(_issue("waiver_hash_mismatch_or_unscanned", record["path"],
                                 entry=index, quarantine=True))
        elif key not in matching:
            errors.append(_issue("waiver_finding_unmatched", record["path"],
                                 entry=index, quarantine=True))
    if errors:
        return findings + errors, []
    keys = {(record["path"], record["rule"], record["line"]) for record in records}
    active, waived = [], []
    for item in findings:
        if (item.get("path"), item["rule"], item.get("line")) in keys:
            waived.append(dict(item, action="waived_exact_review"))
        else:
            active.append(item)
    return active, waived


def scan_root(root, waiver_path=DEFAULT_WAIVERS):
    """Recursively scan without following links, executing code, or unpacking archives.

    .git is excluded. Sensitive/installed directories are flagged and pruned;
    archives/DBs are flagged, not opened. This is a heuristic, not a secrecy proof.
    Optional waivers bind exact scanned bytes, rule and line. High-entropy
    assignments and path hazards are never waived; stale waivers fail closed.
    """
    root = Path(root).resolve()
    findings = []
    scanned = 0
    excluded_git = 0
    if not root.is_dir():
        return {"ok": False, "scanned_files": 0, "excluded_git": 0,
                "waived_findings_count": 0, "waived_findings": [],
                "findings": [_issue("scan_root_not_directory", quarantine=True)]}
    records, waiver_errors = _load_waivers(root, waiver_path)
    digests = {}

    def walk_error(_error):
        findings.append(_issue("directory_unreadable", quarantine=True))

    for current, directories, files in os.walk(root, followlinks=False, onerror=walk_error):
        current = Path(current)
        for name in sorted(directories[:]):
            path = current / name
            relative = path.relative_to(root)
            if name == ".git":
                excluded_git += 1
                directories.remove(name)
                continue
            rule = "symlink_not_allowed" if path.is_symlink() else _path_rule(relative, True)
            if rule:
                findings.append(_issue(rule, relative.as_posix(), quarantine=True))
                directories.remove(name)
        directories.sort()
        for name in sorted(files):
            if name == ".git":
                excluded_git += 1
                continue
            path = current / name
            relative = path.relative_to(root)
            label = relative.as_posix()
            if path.is_symlink():
                findings.append(_issue("symlink_not_allowed", label, quarantine=True))
                continue
            rule = _path_rule(relative)
            if rule:
                findings.append(_issue(rule, label, quarantine=True))
            if rule in {"database_file", "archive_file", "installed_environment"}:
                continue
            scanned += 1
            digest = _scan_file(path, label, findings)
            if digest is not None:
                digests[label] = digest
    findings, waived = _apply_waivers(findings, records, digests, waiver_errors)
    findings.sort(key=lambda item: (item.get("path", ""), item.get("line", 0), item["rule"]))
    waived.sort(key=lambda item: (item["path"], item["line"], item["rule"]))
    return {"ok": not findings, "scanned_files": scanned,
            "waived_findings_count": len(waived), "waived_findings": waived,
            "excluded_git": excluded_git, "findings": findings}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST,
                        help="Root-relative manifest path (default: %(default)s)")
    parser.add_argument("--scan", nargs="?", const="", metavar="ROOT",
                        help="Also scan recursively; omitted ROOT uses --root")
    parser.add_argument("--scan-only", action="store_true",
                        help="Run independent hygiene scan without manifest verification")
    commands = parser.add_subparsers(dest="command")
    verify_command = commands.add_parser("verify", help="Verify exactly the manifest entries")
    verify_command.add_argument("command_root", type=Path, metavar="ROOT")
    verify_command.add_argument("--manifest", dest="command_manifest",
                                default=DEFAULT_MANIFEST)
    scan_command = commands.add_parser("scan", help="Independent recursive hygiene scan")
    scan_command.add_argument("command_root", type=Path, metavar="ROOT")
    args = parser.parse_args(argv)
    root = args.command_root if args.command else args.root
    manifest = args.command_manifest if args.command == "verify" else args.manifest
    scan_only = args.scan_only or args.command == "scan"
    integrity = None if scan_only else verify_manifest(root, manifest)
    scan = None
    if args.scan is not None or scan_only:
        scan = scan_root(args.scan or root)
    summary = {"ok": all(part["ok"] for part in (integrity, scan) if part is not None),
               "scope": "import_integrity_and_publication_hygiene_only",
               "integrity": integrity, "scan": scan}
    print(json.dumps(summary, sort_keys=True, ensure_ascii=True))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
