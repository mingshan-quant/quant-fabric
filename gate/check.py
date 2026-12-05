"""Evaluate frozen base and head comparisons, then publish via the isolated App."""
import argparse
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tarfile
import urllib.parse


INSTALLED = Path("/private/var/db/quant-fabric-ci/formal")
SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(SELF))

from github import APP, CHECK_NAME, REPOSITORY, REPOSITORY_ID, SHA, service_client
from policy import choose_tests, compare_results, is_test_source, parse_results, read_policy, review_reasons


RUNTIME = ("check.py", "github.py", "policy.py", "policy.json", "sandbox.py", "docker-bridge.sh")
MAIN_ACTOR = 365105923
CLAUDE_APP = 1236702
CLAUDE_ACTOR = 265014452
ARCHIVE_BYTES = 56 * 1024 * 1024
ARCHIVE_FILES = 14_000


@dataclass(frozen=True)
class Snapshot:
    files: dict
    modes: dict


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def unpack(data):
    files, modes, prefix, size = {}, {}, None, 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for entry in archive:
            split = PurePosixPath(entry.name)
            if split.is_absolute() or ".." in split.parts or len(entry.name) > 600 or not entry.name.isprintable():
                raise ValueError("unsafe immutable archive path")
            if not split.parts:
                raise ValueError("missing immutable archive prefix")
            root, *parts = split.parts
            if prefix is None:
                prefix = root
            if root != prefix or (not parts and not entry.isdir()):
                raise ValueError("unexpected immutable archive structure")
            if entry.isdir():
                continue
            if not entry.isfile():
                raise ValueError("gate accepts only regular archived files")
            path = "/".join(parts)
            if any(part in {".git", ".ssh", ".gnupg", ".aws", ".netrc", ".npmrc"} for part in parts):
                raise ValueError("archive unexpectedly contains a credential-bearing path")
            leaf = parts[-1].lower()
            if (leaf.startswith(".env") and leaf not in {".env.example", ".env.sample"}
                    or leaf.endswith((".pem", ".p12", ".pfx", ".key"))
                    or leaf in {"id_ed25519", "id_rsa", "credentials.json"}):
                raise ValueError("archive unexpectedly contains a candidate credential file")
            size += entry.size
            if path in files or size > ARCHIVE_BYTES or len(files) >= ARCHIVE_FILES:
                raise ValueError("archive exceeds the bounded gate or has duplicate paths")
            raw = archive.extractfile(entry).read()
            if len(raw) != entry.size:
                raise ValueError("immutable archive truncated")
            files[path] = raw
            modes[path] = 0o444 | (entry.mode & 0o111)
    if not files:
        raise ValueError("empty GitHub archive")
    return Snapshot(files, modes)


def overlay_tests(policy, base, head):
    keep = {path for path in head.files if not is_test_source(policy, path)}
    frozen = {path for path in base.files if is_test_source(policy, path)}
    files = {path: head.files[path] for path in keep}
    modes = {path: head.modes[path] for path in keep}
    files.update({path: base.files[path] for path in frozen})
    modes.update({path: base.modes[path] for path in frozen})
    return Snapshot(files, modes)


def changes(base, head):
    paths = base.files.keys() | head.files.keys()
    return {path for path in paths if (base.files.get(path), base.modes.get(path))
            != (head.files.get(path), head.modes.get(path))}


def write_member(archive, name, data, mode=0o444):
    entry = tarfile.TarInfo(name)
    entry.mode = mode
    entry.size = len(data)
    archive.addfile(entry, io.BytesIO(data))


def bundle(tree, suites):
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w") as archive:
        write_member(archive, "trusted/sandbox.py", (SELF / "sandbox.py").read_bytes())
        write_member(archive, "trusted/request.json", canonical({"suites": suites}))
        for path, raw in sorted(tree.files.items()):
            write_member(archive, f"tree/{path}", raw, tree.modes[path])
    return result.getvalue()


def execute(tree, suites):
    process = subprocess.run(
        ["/usr/bin/sudo", "-n", str(INSTALLED / "docker-bridge.sh")],
        input=bundle(tree, suites), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=100,
        env={"PATH": "/usr/bin:/bin", "HOME": "/var/empty"},
    )
    if process.returncode or len(process.stdout) > 3_000_000:
        raise ValueError(f"network-isolated evaluator failed with exit {process.returncode}")
    report = json.loads(process.stdout)
    resources = report.pop("resources")
    return parse_results(report, suites), resources


def deployed_digest(client, base):
    if SELF != INSTALLED:
        raise ValueError("signing gate is outside the installed service directory")
    running = {}
    for path in [INSTALLED, *(INSTALLED / filename for filename in RUNTIME)]:
        info = path.lstat()
        if path.is_symlink() or info.st_uid != 0 or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise ValueError(f"gate runtime is not protected: {path.name}")
        if path == INSTALLED:
            continue
        raw = path.read_bytes()
        if client.blob(f"gate/{path.name}", base) != raw:
            raise ValueError(f"installed {path.name} differs from protected main")
        running[path.name] = digest(raw)
    return digest(canonical(running)), running


def independent(client, pull, base, head):
    number = pull["number"]
    if pull["user"]["id"] != MAIN_ACTOR:
        return None
    commits = list(client.listing(f"/pulls/{number}/commits"))
    if not commits or len(commits) != pull["commits"] or commits[-1]["sha"] != head:
        return None
    for commit in commits:
        author = (commit.get("author") or {}).get("id")
        if author != MAIN_ACTOR or not commit["commit"]["verification"]["verified"]:
            return None
    expression = re.compile(
        rf"Fabric Gate Review v1\nPR: {re.escape(REPOSITORY)}#{number}\n"
        rf"Base: {base}\nHead: {head}\nDecision: (GO|NO_GO)"
        r"\nIndependent: yes\nSession: https://claude\.ai/code/session_[A-Za-z0-9]+"
    )
    footer = "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"
    valid = []
    expected = f"https://api.github.com/repos/{REPOSITORY}/issues/{number}"
    for record in client.listing(f"/issues/{number}/comments"):
        app = record.get("performed_via_github_app") or {}
        actor = (record.get("user") or {}).get("id")
        if (actor != CLAUDE_ACTOR or record["created_at"] != record["updated_at"]
                or record["issue_url"] != expected or app.get("id") != CLAUDE_APP or app.get("slug") != "claude"):
            continue
        match = expression.fullmatch(record["body"].strip().removesuffix(footer).strip())
        if match:
            valid.append((record["id"], match[1]))
    if valid:
        latest = max(valid)
        if latest[1] == "GO":
            return latest[0]
    return None


def strict_pr(client, pull, base, head):
    if not SHA.fullmatch(base) or not SHA.fullmatch(head):
        raise ValueError("GitHub returned a non-full base or head SHA")
    if pull["state"] != "open" or pull["base"]["ref"] != "main":
        raise ValueError("expected an open PR to main")
    for source in (pull["base"], pull["head"]):
        target = source.get("repo") or {}
        if target.get("id") != REPOSITORY_ID or target.get("full_name") != REPOSITORY:
            raise ValueError("pull request outside the official repository")
    compare = client.repo("GET", f"/compare/{base}...{head}?per_page=1")
    if compare["merge_base_commit"]["sha"] != base:
        raise ValueError("candidate does not contain current main")


def platform_changes(client, pull):
    records = list(client.listing(f"/pulls/{pull['number']}/files"))
    if len(records) != pull["changed_files"]:
        raise ValueError("GitHub did not return the complete PR file list")
    paths = {record["filename"] for record in records}
    paths.update(record["previous_filename"] for record in records if record["status"] == "renamed")
    return paths


def assess(client, pull, base, head, baseline, head_tree, run=execute, *, expected_paths=None):
    policy = read_policy(baseline.files["gate/policy.json"])
    changed = changes(baseline, head_tree)
    if not changed:
        raise ValueError("candidate has no effective change")
    if expected_paths is not None and changed != expected_paths:
        raise ValueError("GitHub PR files and isolated archive changes disagree")
    old_jobs, new_jobs = choose_tests(policy, baseline.files, head_tree.files, changed)
    reasons = review_reasons(policy, baseline.files, head_tree.files, changed,
                             base_modes=baseline.modes, head_modes=head_tree.modes)
    approval = independent(client, pull, base, head) if reasons else None
    old, old_res = run(baseline, old_jobs)
    primary, primary_res = run(overlay_tests(policy, baseline, head_tree), old_jobs)
    if new_jobs != old_jobs or any(is_test_source(policy, path) for path in changed):
        candidate, candidate_res = run(head_tree, new_jobs) if new_jobs else ({}, None)
    else:
        candidate, candidate_res = primary, None
    failures, removed = compare_results(old, primary, candidate, changed, bool(approval))
    if reasons and not approval:
        failures.append("exact base/head independent Claude App approval is missing")
    return {
        "failure_reasons": failures, "review_reasons": reasons, "claude_receipt": approval,
        "suites": {"base": old_jobs, "candidate": new_jobs},
        "cases": {"base": old, "candidate_with_base_tests": primary, "candidate": candidate},
        "case_counts": {"base": len(old), "candidate_with_base_tests": len(primary), "candidate": len(candidate)},
        "removed_cases": removed, "resources": {"base": old_res, "candidate_with_base_tests": primary_res,
                                                 "candidate": candidate_res},
    }


def current_base(client):
    branch = client.repo("GET", "/branches/main")
    if not branch.get("protected"):
        raise ValueError("main is not protected")
    return branch["commit"]["sha"]


def previous_check(client, number, base, head):
    check_id = f"{REPOSITORY}#{number}@{head}:{base}"
    query = urllib.parse.urlencode({"check_name": CHECK_NAME, "filter": "latest", "per_page": 50})
    records = client.repo("GET", f"/commits/{head}/check-runs?{query}")["check_runs"]
    return next((check for check in records if check["app"]["id"] == APP
                 and check["name"] == CHECK_NAME and check["external_id"] == check_id), None)


def check_summary(check):
    if not check:
        return {}
    try:
        return json.loads(check["output"]["summary"])
    except (KeyError, TypeError, ValueError):
        return {}


def status_record(client, pull, base, head, runtime, evidence):
    if current_base(client) != base:
        return None
    latest = client.repo("GET", f"/pulls/{pull['number']}")
    if latest["state"] != "open" or latest["head"]["sha"] != head:
        return None
    failures = evidence["failure_reasons"]
    if evidence.get("claude_receipt") and independent(client, latest, base, head) != evidence["claude_receipt"]:
        failures.append("Claude exact-head approval changed before signature")
    data = {"repo": REPOSITORY, "repo_id": REPOSITORY_ID, "pr": pull["number"],
            "base": base, "head": head, "deployment_sha256": runtime[0],
            "deployment_files": runtime[1], "outcome_sha256": digest(canonical(evidence)),
            "case_counts": evidence.get("case_counts", {}), "claude_receipt": evidence.get("claude_receipt"),
            "failure_reasons": [item[:380] for item in failures[:24]],
            "review_reasons": [item[:380] for item in evidence.get("review_reasons", [])[:8]]}
    result = "failure" if failures else "success"
    check_id = f"{REPOSITORY}#{pull['number']}@{head}:{base}"
    latest_check = previous_check(client, pull["number"], base, head)
    if latest_check and latest_check["conclusion"] == result and check_summary(latest_check) == data:
        return latest_check
    if current_base(client) != base or client.repo("GET", f"/pulls/{pull['number']}")["head"]["sha"] != head:
        return None
    body = {"name": CHECK_NAME, "head_sha": head, "external_id": check_id, "status": "completed",
            "conclusion": result,
            "output": {"title": "Protected-base test comparison", "summary": canonical(data).decode()}}
    reported = client.repo("POST", "/check-runs", body)
    if reported["app"]["id"] != APP or reported["head_sha"] != head or reported["conclusion"] != result:
        raise ValueError("GitHub did not confirm the bound App check")
    return reported


def evaluate_pr(client, pull, base, parent, runtime, run, force):
    head = pull["head"]["sha"]
    failure = None
    evidence = {"failure_reasons": []}
    if not SHA.fullmatch(head):
        return
    try:
        strict_pr(client, pull, base, head)
        if not force:
            prior = previous_check(client, pull["number"], base, head)
            summary = check_summary(prior)
            exact = summary.get("deployment_sha256") == runtime[0] and summary.get("repo_id") == REPOSITORY_ID
            if exact and prior["conclusion"] == "success":
                approval = summary.get("claude_receipt")
                if not summary["review_reasons"] or (approval and independent(client, pull, base, head) == approval):
                    return
            pending = summary.get("failure_reasons") == ["exact base/head independent Claude App approval is missing"]
            if exact and pending and independent(client, pull, base, head) is None:
                return
        head_tree = unpack(client.archive(head))
        evidence = assess(client, pull, base, head, parent, head_tree, run,
                          expected_paths=platform_changes(client, pull))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        failure = type(error).__name__
        if isinstance(error, ValueError):
            # Only local gate validation errors have a known clean vocabulary.
            detail = str(error)
            if detail and "https://" not in detail and len(detail) < 380:
                failure += ": " + detail
    if failure:
        evidence["failure_reasons"].append(failure)
    report = status_record(client, pull, base, head, runtime, evidence)
    print(json.dumps({"pr": pull["number"], "base": base, "head": head,
                      "check_id": report["id"] if report else None, "comparison": evidence},
                     ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pr", type=int)
    parser.add_argument("--force", action="store_true", help="rerun an unchanged exact-head check")
    args = parser.parse_args()
    client = service_client()
    target = client.repo("GET", "")
    if target["id"] != REPOSITORY_ID or target["full_name"] != REPOSITORY:
        raise SystemExit("formal repository identity did not match")
    base = current_base(client)
    runtime = deployed_digest(client, base)
    baseline = unpack(client.archive(base))
    base_runs = {}

    def run(tree, suites):
        if tree is not baseline:
            return execute(tree, suites)
        key = tuple(suites)
        if key not in base_runs:
            base_runs[key] = execute(tree, suites)
        return base_runs[key]

    if args.pr:
        pulls = [client.repo("GET", f"/pulls/{args.pr}")]
    else:
        pulls = (client.repo("GET", f"/pulls/{pull['number']}")
                 for pull in client.listing("/pulls?state=open&base=main&sort=updated&direction=desc")
                 if not pull["draft"])
    for pull in pulls:
        if current_base(client) != base:
            break
        evaluate_pr(client, pull, base, baseline, runtime, run, args.force)


if __name__ == "__main__":
    main()
