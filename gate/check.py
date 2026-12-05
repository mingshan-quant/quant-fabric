"""Evaluate frozen base and head comparisons, then publish via the isolated App."""
import argparse
from dataclasses import dataclass
import hashlib
import io
import json
import math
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

from github import APP, CHECK_NAME, GitHubError, REPOSITORY, REPOSITORY_ID, SHA, service_client
from policy import choose_tests, compare_results, is_test_source, parse_results, read_policy, review_reasons


RUNTIME = ("check.py", "github.py", "policy.py", "policy.json", "sandbox.py", "docker-bridge.sh")
MAIN_ACTOR = 365105923
CLAUDE_APP = 1236702
SHARED_REVIEW_ACTOR = 265014452
CODEX_APP = 1144995
CLAUDE_BOT = 209825114
CODEX_BOT = 199175422
PUBLISHERS = {
    MAIN_ACTOR: ("codex", "qf-main[bot]"),
    CODEX_BOT: ("codex", "chatgpt-codex-connector[bot]"),
    CLAUDE_BOT: ("claude", "claude[bot]"),
}
REVIEW_APPS = {
    "claude": (CLAUDE_APP, "claude", {SHARED_REVIEW_ACTOR, CLAUDE_BOT}),
    "codex": (CODEX_APP, "chatgpt-codex-connector", {SHARED_REVIEW_ACTOR, CODEX_BOT}),
}
MAX_SESSION_LENGTH = 240
APPROVAL_MISSING = "exact base/head independent opposite-family App approval is missing"
CONSTRUCTION_UNKNOWN = "construction provenance UNKNOWN"
MAX_BATCH_SUITES = 40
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


def unique_report_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate isolated runner report key")
    return result


def execute_batch(tree, suites):
    process = subprocess.run(
        ["/usr/bin/sudo", "-n", str(INSTALLED / "docker-bridge.sh")],
        input=bundle(tree, suites), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=100,
        env={"PATH": "/usr/bin:/bin", "HOME": "/var/empty"},
    )
    if process.returncode or len(process.stdout) > 3_000_000:
        raise ValueError(f"network-isolated evaluator failed with exit {process.returncode}")
    report = json.loads(process.stdout, object_pairs_hook=unique_report_object)
    resources = report.pop("resources")
    cases = parse_results(report, suites)
    if len(cases) != sum(len(suite) for suite in report["cases"].values()):
        raise ValueError("duplicate isolated case inside batch")
    return cases, resources


def execute(tree, suites):
    if not suites or len(suites) != len(set(suites)):
        raise ValueError("empty or duplicate isolated suite selection")
    results = {}
    resources = {"elapsed_seconds": 0.0, "cpu_seconds": 0.0, "max_rss_kib": 0}
    for start in range(0, len(suites), MAX_BATCH_SUITES):
        cases, usage = execute_batch(tree, suites[start:start + MAX_BATCH_SUITES])
        if results.keys() & cases.keys():
            raise ValueError("duplicate isolated case across batches")
        if (not isinstance(usage, dict) or set(usage) != set(resources)
                or type(usage["max_rss_kib"]) is not int or usage["max_rss_kib"] < 0
                or any(type(usage[key]) not in (int, float) or not math.isfinite(usage[key])
                       or usage[key] < 0 for key in ("elapsed_seconds", "cpu_seconds"))):
            raise ValueError("invalid isolated batch resources")
        results.update(cases)
        resources["elapsed_seconds"] += usage["elapsed_seconds"]
        resources["cpu_seconds"] += usage["cpu_seconds"]
        resources["max_rss_kib"] = max(resources["max_rss_kib"], usage["max_rss_kib"])
    resources["elapsed_seconds"] = round(resources["elapsed_seconds"], 3)
    resources["cpu_seconds"] = round(resources["cpu_seconds"], 3)
    return results, resources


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


def publisher(actor, id_field):
    if not isinstance(actor, dict):
        return None
    role = PUBLISHERS.get(actor.get(id_field))
    return role[0] if role and role[1] == actor.get("login") else None


def signed_commits(client, shas):
    """Read platform-verified signatures and all GitHub-reported authors."""
    for start in range(0, len(shas), 40):
        batch = shas[start:start + 40]
        declarations = ", ".join(f"$oid{i}: GitObjectID!" for i in range(len(batch)))
        fields = " ".join(
            f"""c{i}: object(oid: $oid{i}) {{
              ... on Commit {{
                oid
                author {{ user {{ databaseId login }} }}
                signature {{ isValid state wasSignedByGitHub signer {{ databaseId login }} }}
                authors(first: 50) {{
                  totalCount pageInfo {{ hasNextPage }} nodes {{ user {{ databaseId login }} }}
                }}
              }}
            }}"""
            for i in range(len(batch))
        )
        owner, name = REPOSITORY.split("/", 1)
        response = client.api("POST", "/graphql", {
            "query": f"""query($owner: String!, $name: String!, {declarations}) {{
              repository(owner: $owner, name: $name) {{ databaseId nameWithOwner {fields} }}
            }}""",
            "variables": {"owner": owner, "name": name, **{f"oid{i}": sha for i, sha in enumerate(batch)}},
        })
        repository = response["data"]["repository"]
        if (response.get("errors") or repository["databaseId"] != REPOSITORY_ID
                or repository["nameWithOwner"] != REPOSITORY):
            raise ValueError("incomplete platform commit provenance")
        for i, sha in enumerate(batch):
            commit = repository[f"c{i}"]
            if commit["oid"] != sha:
                raise ValueError("platform commit provenance mismatch")
            yield commit


def construction_evidence(client, pull, base, head):
    """Dedicated publishing principals are evidence; shared authors and trailers are not."""
    try:
        actor = pull["user"]
        family = publisher(actor, "id")
        if (not family or actor["type"] != "Bot" or not SHA.fullmatch(base)
                or not SHA.fullmatch(head) or pull["head"]["sha"] != head):
            return None
        commits = list(client.listing(f"/pulls/{pull['number']}/commits"))
        shas = [commit["sha"] for commit in commits]
        if (not commits or len(commits) != pull["commits"] or shas[-1] != head
                or len(set(shas)) != len(shas) or not all(SHA.fullmatch(sha) for sha in shas)):
            return None
        for commit in commits:
            author = commit["author"]
            verification = commit["commit"]["verification"]
            if (publisher(author, "id") != family or author["type"] != "Bot"
                    or verification["verified"] is not True or verification["reason"] != "valid"):
                return None
        actors = {actor["id"]}
        for commit, signed in zip(commits, signed_commits(client, shas)):
            signature = signed["signature"]
            authors = signed["authors"]
            nodes = authors["nodes"]
            author = commit["author"]
            if (signed["author"]["user"] != {"databaseId": author["id"], "login": author["login"]}
                    or signature["isValid"] is not True or signature["state"] != "VALID"
                    or signature["wasSignedByGitHub"] is not True
                    or signature["signer"] != {"databaseId": 19864447, "login": "web-flow"}
                    or authors["pageInfo"]["hasNextPage"] is not False
                    or not nodes or len(nodes) != authors["totalCount"]):
                return None
            for item in nodes:
                user = item["user"]
                if publisher(user, "databaseId") != family:
                    return None
                actors.add(user["databaseId"])
    except (AttributeError, GitHubError, KeyError, OSError, TypeError, ValueError):
        return None
    return {"family": family, "actors": sorted(actors), "commits": shas}


def app_receipt(client, number, base, head, family, construction_actors):
    app_id, app_slug, reviewer_ids = REVIEW_APPS[family]
    expression = re.compile(
        rf"Fabric Gate Review v1\nPR: {re.escape(REPOSITORY)}#{number}\n"
        rf"Base: {base}\nHead: {head}\nDecision: (GO|NO_GO)"
        rf"\nIndependent: yes\nSession: ([^\r\n]{{1,{MAX_SESSION_LENGTH}}})"
    )
    footer = "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"
    receipt = None
    expected = f"https://api.github.com/repos/{REPOSITORY}/issues/{number}"
    for record in client.listing(f"/issues/{number}/comments"):
        app = record.get("performed_via_github_app") or {}
        actor = (record.get("user") or {}).get("id")
        if (actor not in reviewer_ids or actor in construction_actors
                or not isinstance(record.get("created_at"), str)
                or record["created_at"] != record.get("updated_at") or record.get("issue_url") != expected
                or app.get("id") != app_id or app.get("slug") != app_slug
                or type(record.get("id")) is not int or record["id"] < 1 or not isinstance(record.get("body"), str)):
            continue
        body = record["body"].strip()
        if family == "claude":
            body = body.removesuffix(footer).strip()
        match = expression.fullmatch(body)
        if (match and match[2].strip() and match[2].isprintable()
                and (receipt is None or record["id"] > receipt["id"])):
            receipt = {"id": record["id"], "node_id": record.get("node_id"),
                       "family": family, "actor": actor, "app_id": app_id, "decision": match[1],
                       "body_sha256": digest(record["body"].encode())}
    return receipt


def confirmed_receipt(client, number, receipt):
    """Confirm immutable source and edit history beyond REST's timestamp precision."""
    if not receipt or not receipt["node_id"]:
        return None
    try:
        response = client.api("POST", "/graphql", {
            "query": """query($id: ID!) {
              node(id: $id) { ... on IssueComment {
                id fullDatabaseId body lastEditedAt includesCreatedEdit isMinimized
                userContentEdits(first: 1) { totalCount }
                issue { number repository { databaseId } }
              } }
            }""",
            "variables": {"id": receipt["node_id"]},
        })
        comment = response["data"]["node"]
        if (response.get("errors") or comment["id"] != receipt["node_id"]
                or str(comment["fullDatabaseId"]) != str(receipt["id"])
                or comment["issue"] != {"number": number, "repository": {"databaseId": REPOSITORY_ID}}
                or comment["lastEditedAt"] is not None or comment["includesCreatedEdit"] is not False
                or comment["userContentEdits"]["totalCount"] != 0 or comment["isMinimized"] is not False
                or digest(comment["body"].encode()) != receipt["body_sha256"]):
            return None
    except (AttributeError, GitHubError, KeyError, OSError, TypeError, ValueError):
        return None
    return receipt


def review_evidence(client, pull, base, head):
    construction = construction_evidence(client, pull, base, head)
    if construction is None:
        return {"construction": None, "receipt": None}
    family = "claude" if construction["family"] == "codex" else "codex"
    number = pull["number"]
    try:
        receipt = app_receipt(client, number, base, head, family, construction["actors"])
    except (AttributeError, GitHubError, KeyError, OSError, TypeError, ValueError):
        receipt = None
    receipt = confirmed_receipt(client, number, receipt)
    return {"construction": construction, "receipt": receipt}


def approval_id(review):
    receipt = review and review["receipt"]
    return receipt["id"] if receipt and receipt["decision"] == "GO" else None


def independent(client, pull, base, head):
    """Legacy Claude comment lookup; never used to authorize or reuse a gate verdict."""
    if pull["user"]["id"] != MAIN_ACTOR:
        return None
    commits = list(client.listing(f"/pulls/{pull['number']}/commits"))
    if not commits or len(commits) != pull["commits"] or commits[-1]["sha"] != head:
        return None
    if any((row.get("author") or {}).get("id") != MAIN_ACTOR
           or row["commit"]["verification"]["verified"] is not True for row in commits):
        return None
    receipt = app_receipt(client, pull["number"], base, head, "claude", {MAIN_ACTOR})
    return approval_id({"receipt": receipt})


def review_summary(review):
    if review is None:
        return None
    construction = review["construction"]
    if construction is not None:
        construction = {"family": construction["family"], "actors": construction["actors"],
                        "commit_count": len(construction["commits"]),
                        "commit_shas_sha256": digest(canonical(construction["commits"]))}
    return {"construction": construction, "receipt": review["receipt"]}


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
    review = review_evidence(client, pull, base, head) if reasons else None
    approval = approval_id(review)
    old, old_res = run(baseline, old_jobs)
    primary, primary_res = run(overlay_tests(policy, baseline, head_tree), old_jobs)
    if new_jobs != old_jobs or any(is_test_source(policy, path) for path in changed):
        candidate, candidate_res = run(head_tree, new_jobs) if new_jobs else ({}, None)
    else:
        candidate, candidate_res = primary, None
    failures, removed = compare_results(old, primary, candidate, changed, bool(approval))
    if reasons and not approval:
        failures.append(APPROVAL_MISSING if review["construction"] else CONSTRUCTION_UNKNOWN)
    claude_receipt = approval if approval and review["receipt"]["family"] == "claude" else None
    return {
        "failure_reasons": failures, "review_reasons": reasons, "claude_receipt": claude_receipt,
        "independent_review": review,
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
        summary = json.loads(check["output"]["summary"])
        return summary if isinstance(summary, dict) else {}
    except (KeyError, TypeError, ValueError):
        return {}


def status_record(client, pull, base, head, runtime, evidence):
    if current_base(client) != base:
        return None
    latest = client.repo("GET", f"/pulls/{pull['number']}")
    if latest["state"] != "open" or latest["head"]["sha"] != head:
        return None
    failures = evidence["failure_reasons"]
    review = evidence.get("independent_review")
    if (evidence.get("review_reasons") or evidence.get("claude_receipt")) and not approval_id(review):
        missing = APPROVAL_MISSING if review and review["construction"] else CONSTRUCTION_UNKNOWN
        if missing not in failures:
            failures.append(missing)
    elif approval_id(review) and review_evidence(client, latest, base, head) != review:
        failures.append("exact-head construction provenance or independent App receipt changed before signature")
    data = {"repo": REPOSITORY, "repo_id": REPOSITORY_ID, "pr": pull["number"],
            "base": base, "head": head, "deployment_sha256": runtime[0],
            "deployment_files": runtime[1], "outcome_sha256": digest(canonical(evidence)),
            "case_counts": evidence.get("case_counts", {}), "claude_receipt": evidence.get("claude_receipt"),
            "independent_review": review_summary(review),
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
                if (summary.get("review_reasons") == [] and "independent_review" in summary
                        and summary["independent_review"] is None and summary.get("claude_receipt") is None):
                    return
                review = review_evidence(client, pull, base, head)
                if approval_id(review) and review_summary(review) == summary.get("independent_review"):
                    return
            pending = summary.get("failure_reasons") in ([APPROVAL_MISSING], [CONSTRUCTION_UNKNOWN])
            if exact and pending and prior["conclusion"] == "failure":
                review = review_evidence(client, pull, base, head)
                if approval_id(review) is None and review_summary(review) == summary.get("independent_review"):
                    return
        head_tree = unpack(client.archive(head))
        evidence = assess(client, pull, base, head, parent, head_tree, run,
                          expected_paths=platform_changes(client, pull))
    except (ValueError, KeyError, TypeError, OSError, GitHubError, subprocess.SubprocessError) as error:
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
