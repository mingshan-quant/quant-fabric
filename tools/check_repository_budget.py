#!/usr/bin/env python3
"""Bounded PR delta checks; no business imports, network, live state or writes.

An unchanged historical file is not certified by this check. Git and Drive have
separate contracts; this program cannot enforce a Drive writer or GitHub ruleset.
"""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
CURRENT_ID = "1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl"
SOP_ID = "1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m"
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,})\b"),
    re.compile(r"\bAKIA[A-Z0-9]{16}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_.~+/-]{24,}"),
    re.compile(r"(?im)\b[\"']?(?:api[_-]?key|worker[_-]?api[_-]?token|access[_-]?token|password)[\"']?\s*[:=]\s*(?:[\"'][A-Za-z0-9_./+=-]{24,}[\"']|[A-Za-z0-9_./+=-]{24,}(?=$|[\s,#;}]))"),
)
BULK_INLINE = re.compile(r"[A-Za-z0-9+/]{2048,}={0,2}")
DENIED_PARTS = {".git", ".env", "node_modules", "__pycache__", "14_ledgers", "ledgers", "outbox"}
DENIED_NAMES = {"active_task_state.json", "worker_node_credentials.json", "id_rsa", "id_ed25519"}
ALLOWED_ROOTS = {".github", "runtime", "tools", "tests", "docs",
                 "fixtures", "schemas", "deploy", "governance", "producer", "executor", "core", "adapters"}
ALLOWED_ROOT_FILES = {"README.md", "AGENTS.md", "CLAUDE.md", "ROLES_SCOREBOARD.md", "PIPELINE.md",
                      "SOP.md", ".gitignore", ".env.example"}
ALLOWED_EXTENSIONS = {".py", ".ps1", ".sh", ".js", ".mjs", ".ts", ".json", ".md",
                      ".yml", ".yaml", ".toml", ".lock", ".service", ".txt", ".diff", ".patch"}
FIXED_STARTUP_TYPES = {
    "adapters/windows/runner/loop_once.cmd": 1024,
    "adapters/windows/runner/run-loop-hidden.vbs": 1024,
}
# R55 fixed migration source, consumed by the controlled local-01 write freeze.
# Retire this exact-path exception with that migration; SQL is not a general type.
FIXED_MIGRATION_SOURCE_TYPES = {"deploy/r55_local01_new_writes_freeze.sql"}
HARD_ENTRY_CAPS = {"AGENTS.md": 2048, "CLAUDE.md": 2048,
                   "PIPELINE.md": 3000,
                   "docs/CURRENT_STATE.md": 1024,
                   "SOP.md": 16384}
# These are code boundaries, not policy exceptions. Expanding them needs reviewed
# code + contract + fixed negatives, with explicit source/consumer/expiry.


def policy_subset(policy, name, boundary):
    values = policy.get(name)
    if (type(values) is not list or not values
            or any(type(x) is not str for x in values)
            or len(set(values)) != len(values) or not set(values).issubset(boundary)):
        raise ValueError("policy_allowlist_boundary")


def validate_policy(policy):
    # Owner ceilings cannot be raised by editing only the declarative policy.
    if policy.get("schema") != "qf.git-file-policy.v1":
        raise ValueError("policy_schema")
    ceilings = {"max_file_bytes": 262144, "max_document_bytes": 32768,
                "max_changed_files": 80, "max_changed_bytes": 2097152,
                "max_root_navigation": 12, "max_runtime_views": 4}
    for key, ceiling in ceilings.items():
        value = policy.get(key)
        if type(value) is not int or not 0 < value <= ceiling:
            raise ValueError("policy_ceiling")
    for name, boundary in (("allowed_roots", ALLOWED_ROOTS),
                           ("allowed_root_files", ALLOWED_ROOT_FILES),
                           ("extensions", ALLOWED_EXTENSIONS)):
        policy_subset(policy, name, boundary)
    entries = policy.get("entry_caps")
    if type(entries) is not dict or not set(HARD_ENTRY_CAPS).issubset(entries):
        raise ValueError("required_entry_policy")
    normalized = set()
    hard = {k.casefold(): v for k, v in HARD_ENTRY_CAPS.items()}
    for name, value in entries.items():
        if type(name) is not str or not safe_path(name) or name.casefold() in normalized:
            raise ValueError("entry_policy_path")
        normalized.add(name.casefold())
        parts = name.split("/")
        if ((len(parts) == 1 and name not in ALLOWED_ROOT_FILES)
                or (len(parts) > 1 and parts[0] not in ALLOWED_ROOTS)):
            raise ValueError("entry_policy_allowlist")
        ceiling = min(policy["max_file_bytes"],
                      policy["max_document_bytes"] if PurePosixPath(name).suffix.casefold() == ".md"
                      else policy["max_file_bytes"], hard.get(name.casefold(), policy["max_file_bytes"]))
        if type(value) is not int or not 0 < value <= ceiling:
            raise ValueError("entry_policy_ceiling")
    if policy.get("runtime_view_paths") != ["docs/CURRENT_STATE.md"]:
        raise ValueError("runtime_view_registry_requires_reviewed_code_change")
    if policy.get("new_root_doc_name_pattern") != "^(?:WORKER[0-9]|ROOT[0-9]|K_|M_)":
        raise ValueError("status_name_policy")
    startup = policy.get("fixed_startup_types", {})
    if startup and (startup.get("files") != FIXED_STARTUP_TYPES
            or startup.get("source") != "R40 original producer startup takeover"
            or startup.get("consumer") != "qfthin-research-loop"
            or startup.get("expires_at") != "2026-11-07T00:00:00Z"):
        raise ValueError("fixed_startup_type_boundary")


def startup_type_allowed(name, policy, as_of=None):
    row = policy.get("fixed_startup_types", {})
    return (name in FIXED_STARTUP_TYPES and row.get("files") == FIXED_STARTUP_TYPES
            and (as_of or datetime.now(timezone.utc)) <
            datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")))


def safe_path(name):
    p = PurePosixPath(name)
    return (not p.is_absolute() and all(x not in ("", ".", "..") for x in name.split("/"))
            and not any(x.endswith(".") for x in name.split("/"))
            and re.fullmatch(r"[A-Za-z0-9_.+/-]+", name) is not None)


def root_navigation(tree):
    # Count every physical docs-root Markdown file, including old status names.
    # Moving a label or calling a file an archive does not remove its count.
    return sorted(p for p in tree if re.fullmatch(r"docs/[^/]+\.md", p.replace("\\", "/").casefold()))


def path_aliases(tree):
    # POSIX/ASCII spellings only; reject ambiguous case at files or directories.
    # Unicode/backslash/trailing-dot spellings are rejected, never transliterated.
    aliases = {}
    for name in tree:
        if not safe_path(name):
            continue
        parts = name.split("/")
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            aliases.setdefault(prefix.casefold(), set()).add(prefix)
    return aliases


def evaluate(base, head, changes, read_bytes, policy, *, retired_paths=()):
    """Trees map path to {mode, bytes}; reader is called only after byte bounds."""
    validate_policy(policy)
    issues, changed_bytes, checked = [], 0, []
    names = sorted(set(changes))
    retired = set(retired_paths)
    if any(n not in base or n in head or n.split("/")[0] not in {"archive", "candidates", "evidence"}
           for n in retired):
        raise ValueError("retirement_delta_scope")
    budgeted_names = set(names) - retired
    if len(budgeted_names) > policy["max_changed_files"]:
        issues.append({"code": "changed_file_count", "path": "<PR>"})
    roots = set(policy["allowed_roots"])
    root_files = {x.casefold() for x in policy["allowed_root_files"]}
    entry_caps = {k.casefold(): v for k, v in policy["entry_caps"].items()}
    hard_caps = {k.casefold(): v for k, v in HARD_ENTRY_CAPS.items()}
    aliases = path_aliases(head)
    for name in names:
        if name not in head:  # Deletion never reads deleted historical bytes.
            continue
        row, parts = head[name], PurePosixPath(name).parts
        if not safe_path(name):
            issues.append({"code": "unsafe_path", "path": name})
            continue
        canonical = name.casefold()
        normalized_parts = canonical.split("/")
        if (len(parts) == 1 and canonical not in root_files) or (len(parts) > 1 and normalized_parts[0] not in roots):
            issues.append({"code": "path_not_allowed", "path": name})
        if any(len(aliases.get("/".join(parts[:i]).casefold(), ())) > 1 for i in range(1, len(parts) + 1)):
            issues.append({"code": "case_alias_collision", "path": name})
        if (any(x in DENIED_PARTS for x in normalized_parts) or normalized_parts[-1] in DENIED_NAMES
                or normalized_parts[-1].startswith(".env.") and canonical != ".env.example"):
            issues.append({"code": "sensitive_or_live_state_path", "path": name})
        if row["mode"] not in ("100644", "100755"):
            issues.append({"code": "non_regular_git_entry", "path": name})
            continue
        suffix = PurePosixPath(name).suffix.lower()
        startup = startup_type_allowed(name, policy)
        if (canonical not in (".gitignore", ".env.example")
                and suffix not in policy["extensions"] and not startup
                and name not in FIXED_MIGRATION_SOURCE_TYPES):
            issues.append({"code": "type_not_allowed", "path": name})
        cap = min(policy["max_file_bytes"],
                  policy["max_document_bytes"] if suffix == ".md" else policy["max_file_bytes"],
                  hard_caps.get(canonical, policy["max_file_bytes"]),
                  FIXED_STARTUP_TYPES.get(name, policy["max_file_bytes"]),
                  entry_caps.get(canonical, policy["max_file_bytes"]))
        changed_bytes += row["bytes"]
        if row["bytes"] > cap:
            issues.append({"code": "file_byte_cap", "path": name})
            continue
        if (name not in base and len(parts) == 2 and normalized_parts[0] == "docs"
                and re.match(policy["new_root_doc_name_pattern"], parts[-1], re.I)):
            issues.append({"code": "new_root_status_name", "path": name})
        raw = read_bytes(name)
        if len(raw) != row["bytes"]:
            issues.append({"code": "blob_length_mismatch", "path": name})
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeError:
            issues.append({"code": "non_utf8_artifact", "path": name})
            continue
        if raw.startswith(b"\xef\xbb\xbf") or b"\0" in raw:
            issues.append({"code": "bom_or_binary", "path": name})
        if any(pattern.search(text) for pattern in SECRET_PATTERNS):
            # No matching value, content, line or command is printed.
            issues.append({"code": "possible_secret", "path": name})
        if BULK_INLINE.search(text):
            issues.append({"code": "bulk_inline_payload", "path": name})
        if canonical == "agents.md":
            if not all(x in text for x in ("按AGENTS.md续接quant-fabric", "/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json", "SOP.md", "ROLES_SCOREBOARD.md", "PIPELINE.md")):
                issues.append({"code": "shared_entry_authority", "path": name})
        elif canonical == "claude.md":
            if not all(x in text for x in ("AGENTS.md", "ROLES_SCOREBOARD.md")):
                issues.append({"code": "shared_entry_authority", "path": name})
        checked.append({"path": name, "bytes": len(raw)})
    if changed_bytes > policy["max_changed_bytes"]:
        issues.append({"code": "changed_byte_cap", "path": "<PR>"})
    before, after = root_navigation(base), root_navigation(head)
    if len(after) > policy["max_root_navigation"] and (set(after) - set(before)):
        issues.append({"code": "new_root_navigation_over_budget", "path": "docs/"})
    views = [x for x in policy["runtime_view_paths"] if x in head]
    if len(views) > policy["max_runtime_views"]:
        issues.append({"code": "declared_runtime_views_over_budget", "path": "<views>"})
    return {"schema": "qf.pr-budget-result.v1", "ok": not issues, "issues": issues,
            "changed_files": len(names), "budgeted_changed_files": len(budgeted_names),
            "exact_archived_deletions": len(retired),
            "changed_bytes": changed_bytes, "checked": checked,
            "docs_root_navigation_before": len(before), "docs_root_navigation_after": len(after),
            "docs_root_navigation_cap": policy["max_root_navigation"],
            "legacy_root_navigation_debt": max(0, len(after) - policy["max_root_navigation"]),
            "declared_repo_02_views": views, "drive_02_view_count": "UNKNOWN",
            "current_sop_counted_separately": True, "untouched_history_secret_scanned": False,
            "path_contract": "ASCII_POSIX; casefold comparison; no backslash/Unicode/trailing-dot aliases",
            "drive_gate_enforced": False, "github_required_check_setting_verified": False,
            "semantic_review_or_deployment_accepted": False}


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def git_tree(root, ref):
    if not re.fullmatch(r"[0-9a-f]{40}", ref):
        raise ValueError("full_commit_sha_required")
    rows = {}
    for raw in git(root, "ls-tree", "-r", "-l", "-z", ref).split(b"\0"):
        if not raw:
            continue
        info, name = raw.split(b"\t", 1)
        mode, kind, sha, size = info.decode("ascii").split()
        rows[name.decode("utf-8")] = {"mode": mode, "bytes": int(size) if size != "-" else 0}
    return rows


ARCHIVE_RETIREMENT_COMMIT = "953039b6d9741f0029e42eed7b3328ba97aabf25"
ARCHIVE_RETIREMENT_ROOTS = ("archive", "candidates", "evidence")


def exact_archived_deletions(root, base_ref, head_ref, changes):
    """Only the complete, original three-tree withdrawal has a file-count exemption.

    Every mode/blob/byte value is compared with the immutable archive commit.
    Ordinary edits, partial removals, extra paths and a moved tag get no exemption.
    This verifies custody; it does not authorize production or physical deletion.
    """
    def objects(ref):
        result = {}
        for row in git(root, "ls-tree", "-r", "-l", "-z", ref, "--", *ARCHIVE_RETIREMENT_ROOTS).split(b"\0"):
            if not row:
                continue
            header, name = row.split(b"\t", 1)
            mode, kind, oid, size = header.decode("ascii").split()
            result[name.decode("utf-8")] = (mode, kind, oid, int(size))
        return result
    before, after = objects(base_ref), objects(head_ref)
    deleted = {n for n in changes if n in before and n not in after}
    if not deleted:
        return set()
    tag = git(root, "rev-parse", "archive-20261025^{}").decode("ascii").strip()
    if tag != ARCHIVE_RETIREMENT_COMMIT:
        raise ValueError("retirement_archive_tag_identity")
    archived = objects(ARCHIVE_RETIREMENT_COMMIT)
    if (after or not archived or before != archived or deleted != set(archived)
            or len(archived) != 5077 or sum(row[3] for row in archived.values()) != 155865829):
        raise ValueError("retirement_exact_three_tree_custody")
    return deleted


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--base", required=True)
    p.add_argument("--head", required=True)
    args = p.parse_args()
    try:
        base, head = git_tree(args.root, args.base), git_tree(args.root, args.head)
        policy_raw = git(args.root, "show", args.head + ":governance/git-file-policy.json")
        if len(policy_raw) > 8192:
            raise ValueError("policy_byte_bound")
        policy = json.loads(policy_raw)
        changes = git(args.root, "diff", "--no-renames", "--name-only", "-z", args.base, args.head).decode("utf-8").split("\0")
        changed = [x for x in changes if x]
        retired = exact_archived_deletions(args.root, args.base, args.head, changed)
        result = evaluate(base, head, changed,
                          lambda n: git(args.root, "show", args.head + ":" + n), policy,
                          retired_paths=retired)
        result.update(base_commit=args.base, head_commit=args.head,
                      checkout_logical_bytes=sum(x["bytes"] for x in head.values()),
                      weekly_growth="UNKNOWN_REQUIRES_WEEK_BASELINE",
                      routine_01_per_day="UNKNOWN_REQUIRES_ORIGINAL_DAILY_INDEX")
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, subprocess.CalledProcessError) as exc:
        result = {"ok": False, "issues": [{"code": "budget_input_error", "path": "<input>"}],
                  "error_type": type(exc).__name__}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
