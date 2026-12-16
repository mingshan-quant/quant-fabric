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
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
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
ALLOWED_EXTENSIONS = {".py", ".ps1", ".sh", ".js", ".mjs", ".ts", ".json", ".md",
                      ".yml", ".yaml", ".toml", ".lock", ".service", ".txt", ".diff", ".patch"}
# Observe shared duties and pipeline bytes; the existing review judges necessity.
RESPONSIBILITY_FILES = frozenset({
    "AGENTS.md", "ROLES_SCOREBOARD.md", "SOP.md", "CLAUDE.md", "PIPELINE.md",
    "GOALS.md", "agents/OPERATIONS.md", "docs/operations/SEAT_HANDOFF.md",
    "docs/operations/GOALS.md", "docs/operations/PIPELINE.md",
    "docs/operations/ROLES_SCOREBOARD.md", "docs/operations/SOP.md",
    "docs/GPT_REVIEW.md", "docs/CLAUDE_AUDIT.md", "docs/CLAUDE_FIELD_CHECK.md",
})
# R55 fixed migration source, consumed by the controlled local-01 write freeze.
# Retire this exact-path exception with that migration; SQL is not a general type.
FIXED_MIGRATION_SOURCE_TYPES = {
    "deploy/r55_local01_new_writes_freeze.sql",
    "deploy/hub/migrations/r55_local01_new_writes_freeze.sql",
}
# README overview image: phone Git clients do not render mermaid. Source docs/diagrams/overview.md,
# consumer README.md; only this exact path, static text SVG. Retire with that image.
FIXED_DOC_IMAGE_TYPES = {"docs/overview.svg"}
# Static subset that image needs: parsed XML, SVG root, SVG-namespace elements and
# plain attributes from these exact sets, CSS only in-document url(#..) and @keyframes.
SVG_NS = "{http://www.w3.org/2000/svg}"
SVG_ELEMENTS = {"svg", "style", "g", "defs", "marker", "path", "polygon", "circle", "rect",
                "text", "tspan", "filter", "feDropShadow"}
SVG_ATTRIBUTES = {"id", "class", "style", "width", "height", "viewBox", "role", "aria-roledescription",
                  "transform", "d", "points", "marker-end", "markerHeight", "markerUnits", "markerWidth",
                  "orient", "refX", "refY", "cx", "cy", "r", "x", "y", "dx", "dy", "text-anchor",
                  "font-style", "font-weight", "flood-color", "flood-opacity", "stdDeviation",
                  "data-id", "data-look", "data-edge", "data-et", "data-points"}
SVG_LOCAL_URL = re.compile(r'''url\(\s*(?:#[\w:.-]+|"#[\w:.-]+"|'#[\w:.-]+')\s*\)''', re.I)
SVG_BAD_VALUE = re.compile(r"javascript:|expression\(|\\|/\*|\*/|@(?!keyframes\b)", re.I)
SVG_FUNCTION = re.compile(r"([\w-]+)\s*\(")
SVG_FUNCTIONS = {"rgba", "hsl", "drop-shadow", "translate"}


def static_svg(raw):
    if b"<!" in raw or re.search(rb"<\?(?!xml\s)", raw) or raw.count(b"<?") > 1:
        return False  # No DOCTYPE/ENTITY/CDATA/comments or processing instructions.
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        return False
    if root.tag != SVG_NS + "svg":
        return False
    for node in root.iter():
        if not isinstance(node.tag, str) or not node.tag.startswith(SVG_NS):
            return False
        if node.tag[len(SVG_NS):] not in SVG_ELEMENTS or not set(node.attrib) <= SVG_ATTRIBUTES:
            return False
        is_style = node.tag == SVG_NS + "style"
        if is_style and len(node):
            return False  # The image's CSS is plain text, never nested XML.
        values = list(node.attrib.values()) + ([node.text or ""] if is_style else [])
        for value in values:
            # image-set("external.png") can fetch without url(); allow only
            # the image's actual functions after consuming complete local URLs.
            value = SVG_LOCAL_URL.sub("", value)
            if SVG_BAD_VALUE.search(value) or any(
                    name.lower() not in SVG_FUNCTIONS for name in SVG_FUNCTION.findall(value)):
                return False
    return True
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
    ceilings = {"max_file_bytes": 262144,
                "max_changed_files": 80, "max_changed_bytes": 2097152,
                "max_root_navigation": 12}
    for key, ceiling in ceilings.items():
        value = policy.get(key)
        if type(value) is not int or not 0 < value <= ceiling:
            raise ValueError("policy_ceiling")
    if policy.get("layout") != "layout.toml" or {"allowed_roots", "allowed_root_files"} & policy.keys():
        raise ValueError("policy_allowlist_boundary")
    policy_subset(policy, "extensions", ALLOWED_EXTENSIONS)
    if policy.get("new_root_doc_name_pattern") != "^(?:WORKER[0-9]|ROOT[0-9]|K_|M_)":
        raise ValueError("status_name_policy")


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


def evaluate(base, head, changes, read_bytes, policy, *, retired_paths=(), relocated_paths=(), layout=None):
    """Trees map path to {mode, bytes}; reader is called only after byte bounds."""
    validate_policy(policy)
    issues, changed_bytes, checked = [], 0, []
    scope = {name.casefold() for name in RESPONSIBILITY_FILES}
    responsibility_before = sum(row["bytes"] for name, row in base.items() if name.casefold() in scope)
    responsibility_after = sum(row["bytes"] for name, row in head.items() if name.casefold() in scope)
    responsibility_delta = responsibility_after - responsibility_before
    names = sorted(set(changes))
    retired = set(retired_paths)
    relocated = set(relocated_paths)
    if any(n not in base or n in head or n.split("/")[0] not in {"archive", "candidates", "evidence"}
           for n in retired):
        raise ValueError("retirement_delta_scope")
    # Pure deletions do not add storage or active review surface; protected
    # execution/security removals still use the existing review gate.
    if not relocated.issubset(set(names) & (head.keys() - base.keys())):
        raise ValueError("relocation_delta_scope")
    budgeted_names = {name for name in names if name in head} - retired - relocated
    if len(budgeted_names) > policy["max_changed_files"]:
        issues.append({"code": "changed_file_count", "path": "<PR>"})
    if layout is None:
        # Standalone fixture callers resolve the same versioned layout as the checker.
        import tomllib
        root = next(p for p in Path(__file__).resolve().parents if (p / "layout.toml").is_file())
        layout = tomllib.loads((root / "layout.toml").read_text())
    roots = set(layout["lanes"]) | set(layout["retiring"])
    root_files = {x.casefold() for x in layout["root"] + layout["retiring_root"]}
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
        if (canonical not in (".gitignore", ".env.example")
                and suffix not in policy["extensions"]
                and name not in FIXED_MIGRATION_SOURCE_TYPES and name not in FIXED_DOC_IMAGE_TYPES):
            issues.append({"code": "type_not_allowed", "path": name})
        cap = policy["max_file_bytes"]  # Actual per-blob scan bound, shared by source and documents.
        if name not in relocated:
            changed_bytes += row["bytes"]
        if row["bytes"] > cap:
            if name not in relocated:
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
        if name in FIXED_DOC_IMAGE_TYPES and not static_svg(raw):
            issues.append({"code": "svg_not_static_subset", "path": name})
        if canonical == "agents.md":
            required = ("quant-fabric-labs/quant-fabric", "1400728485", "Hub 原账",
                        "docs/RESHAPE_DONE.md", "## 硬护栏", "实盘开关", "资金上限", "密钥",
                        "20% 回撤熔断", "新策略最小额", "逐仓单向", "单写者", "签名制品")
            if len(raw) > 8192:
                issues.append({"code": "manual_byte_cap", "path": name})
            if not all(x in text for x in required) or "## 硬护栏" not in text.splitlines():
                issues.append({"code": "shared_entry_authority", "path": name})
        elif canonical == "claude.md":
            # Claude Code loads CLAUDE.md, not AGENTS.md, and a plain link loads nothing:
            # without this import every Claude seat misses the entry and the rules in it.
            if text.rstrip("\r\n") != "@AGENTS.md":
                issues.append({"code": "shared_entry_authority", "path": name})
        checked.append({"path": name, "bytes": len(raw)})
    if changed_bytes > policy["max_changed_bytes"]:
        issues.append({"code": "changed_byte_cap", "path": "<PR>"})
    before, after = root_navigation(base), root_navigation(head)
    if len(after) > policy["max_root_navigation"] and (set(after) - set(before)):
        issues.append({"code": "new_root_navigation_over_budget", "path": "docs/"})
    return {"schema": "qf.pr-budget-result.v1", "ok": not issues, "issues": issues,
            "changed_files": len(names), "budgeted_changed_files": len(budgeted_names),
            "exact_archived_deletions": len(retired),
            "exact_layout_relocations": len(relocated),
            "relocated_bytes": sum(head[name]["bytes"] for name in relocated),
            "changed_bytes": changed_bytes, "checked": checked,
            "docs_root_navigation_before": len(before), "docs_root_navigation_after": len(after),
            "docs_root_navigation_cap": policy["max_root_navigation"],
            "legacy_root_navigation_debt": max(0, len(after) - policy["max_root_navigation"]),
            "responsibility_budget": {
                "paths": sorted(RESPONSIBILITY_FILES),
                "before_bytes": responsibility_before, "after_bytes": responsibility_after,
                "delta_bytes": responsibility_delta, "enforced": False,
            },
            "untouched_history_secret_scanned": False,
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
        rows[name.decode("utf-8")] = {
            "mode": mode, "type": kind, "oid": sha, "bytes": int(size) if size != "-" else 0,
        }
    return rows


def exact_layout_relocations(root, base_ref, base, head):
    """Separate unchanged reviewed moves from newly authored content."""
    name = "deploy/layout_map.json"
    if name not in base or base[name] != head.get(name):
        return set()
    raw = git(root, "show", f"{base_ref}:{name}")
    if len(raw) > 262144:
        return set()
    try:
        plan = json.loads(raw)
    except (ValueError, UnicodeError):
        return set()
    if type(plan) is not dict or plan.get("schema") != 1 or type(plan.get("rules")) is not list:
        return set()
    sources, targets, relocated = set(), set(), set()
    for rule in plan["rules"]:
        if type(rule) is not dict or set(rule) != {"from", "to"}:
            return set()
        source, target = rule["from"], rule["to"]
        if not all(type(path) is str and safe_path(path) for path in (source, target)):
            return set()
        if source == target or source in sources or target in targets:
            return set()
        sources.add(source)
        targets.add(target)
        if (source in base and source not in head and target in head and target not in base
                and base[source]["type"] == "blob" and base[source]["mode"] in ("100644", "100755")
                and base[source] == head[target]):
            relocated.add(target)
    return set() if sources & targets else relocated


ARCHIVE_RETIREMENT_COMMIT = "953039b6d9741f0029e42eed7b3328ba97aabf25"
ARCHIVE_RETIREMENT_ROOTS = ("archive", "candidates", "evidence")


def exact_archived_deletions(root, base_ref, head_ref, changes):
    """Only the complete, original three-tree withdrawal has a file-count exemption.

    Every mode/blob/byte value is compared with the immutable archive commit.
    Ordinary edits, partial removals, extra paths and a moved tag get no exemption.
    This verifies custody; it does not authorize production or physical deletion.
    """
    changes = tuple(changes)
    if not any(name.split('/', 1)[0] in ARCHIVE_RETIREMENT_ROOTS for name in changes):
        return set()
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
        paths = ("ops/repository_budget/git-file-policy.json", "tools/repository_budget/git-file-policy.json")
        policy_path = next((path for path in paths if path in head), "governance/git-file-policy.json")
        policy_raw = git(args.root, "show", args.head + ":" + policy_path)
        if len(policy_raw) > 8192:
            raise ValueError("policy_byte_bound")
        policy = json.loads(policy_raw)
        layout = None
        if "layout.toml" in head:
            import tomllib
            layout = tomllib.loads(git(args.root, "show", args.head + ":layout.toml").decode())
        elif "layout.toml" in base or "AGENTS.md" in head:
            raise ValueError("layout_required")
        changes = git(args.root, "diff", "--no-renames", "--name-only", "-z", args.base, args.head).decode("utf-8").split("\0")
        changed = [x for x in changes if x]
        retired = exact_archived_deletions(args.root, args.base, args.head, changed)
        relocated = exact_layout_relocations(args.root, args.base, base, head)
        result = evaluate(base, head, changed,
                          lambda n: git(args.root, "show", args.head + ":" + n), policy,
                          retired_paths=retired, relocated_paths=relocated, layout=layout)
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
