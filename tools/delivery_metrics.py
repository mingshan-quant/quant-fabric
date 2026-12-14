"""Delivery metrics of the main branch, read from Git alone (#1240 scoreboard, DORA row).

Read-only and deterministic: the same repository, ref and window give the same
numbers. What Git shows and what it does not:

- deployments: first-parent commits on the ref in the window. A merge to main
  is a proxy; when the Hub actually deployed is not in Git.
- lead time: for a true merge commit, from the oldest commit it brought in to
  the merge. A squash commit hides its first commit, so its lead time comes only
  from an exported pull-request list (created_at, merged_at, matched by the
  "(#N)" at the end of the subject); otherwise it is counted as unknown.
- change failures: commits on the ref that a later "This reverts commit <sha>"
  undid. Hotfixes that do not say what they fix are invisible, so the rate is a
  lower bound and labelled so.
- time to restore: from the failed commit to its revert.

Medians are reported with their sample counts. Nothing here grades a person.
"""
import argparse
import json
import re
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone

SCHEMA = "QF_DELIVERY_METRICS_V1"
_REVERT = re.compile(r"This reverts commit ([0-9a-f]{7,40})")
_PR = re.compile(r"\(#(\d+)\)\s*$")
_SEP = "\x1e"


def _time(text):
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("naive_time")
    return value.astimezone(timezone.utc)


def read_git(repo, ref):
    """First-parent commits of ref, oldest first, with the oldest brought-in commit of each merge."""
    fmt = _SEP.join(["%H", "%P", "%cI", "%s", "%b"]) + "\x1f"
    raw = subprocess.run(["git", "-C", repo, "log", "--first-parent", "--reverse", "--format=" + fmt, ref],
                         check=True, capture_output=True, text=True).stdout
    commits = []
    for chunk in raw.split("\x1f"):
        chunk = chunk.lstrip("\n")
        if not chunk:
            continue
        sha, parents, committed, subject, body = chunk.split(_SEP, 4)
        parents = parents.split()
        first = None
        if len(parents) > 1:
            side = subprocess.run(["git", "-C", repo, "log", "--format=%aI", f"{parents[0]}..{parents[1]}"],
                                  check=True, capture_output=True, text=True).stdout.split()
            first = min(side, key=_time) if side else None
        commits.append(dict(sha=sha, merge=len(parents) > 1, committed=committed, subject=subject,
                            body=body, first_brought_in=first))
    return commits


def _median(values):
    return dict(median_hours=statistics.median(values) if values else None, samples=len(values))


def metrics(commits, start, end, pulls=None):
    start, end = _time(start), _time(end)
    if not start < end:
        raise ValueError("window")
    by_pr = {}
    for pull in pulls or ():
        if type(pull) is dict and type(pull.get("number")) is int and pull.get("merged_at") and pull.get("created_at"):
            by_pr[pull["number"]] = pull
    sha_time = {c["sha"]: _time(c["committed"]) for c in commits}
    reverted = {}
    for c in commits:
        for target in _REVERT.findall(c["body"]):
            match = [s for s in sha_time if s.startswith(target)]
            if len(match) == 1 and match[0] not in reverted:
                reverted[match[0]] = _time(c["committed"])
    deployed, lead, unknown_lead, failed, restore = 0, [], 0, 0, []
    for c in commits:
        at = sha_time[c["sha"]]
        if not start <= at < end:
            continue
        deployed += 1
        hours = None
        if c["merge"] and c["first_brought_in"]:
            hours = (at - _time(c["first_brought_in"])).total_seconds() / 3600
        elif not c["merge"]:
            pr = _PR.search(c["subject"])
            pull = by_pr.get(int(pr.group(1))) if pr else None
            if pull:
                hours = (_time(pull["merged_at"]) - _time(pull["created_at"])).total_seconds() / 3600
        if hours is None or hours < 0:
            unknown_lead += 1
        else:
            lead.append(hours)
        if c["sha"] in reverted:
            failed += 1
            restore.append((reverted[c["sha"]] - at).total_seconds() / 3600)
    days = (end - start) / timedelta(days=1)
    return dict(
        schema=SCHEMA, window_utc=[start.isoformat(), end.isoformat()],
        deployments=dict(count=deployed, per_day=deployed / days, meaning="first_parent_commits_on_ref"),
        lead_time=dict(**_median(lead), unknown=unknown_lead),
        change_failure=dict(reverted=failed, rate=failed / deployed if deployed else None,
                            status="LOWER_BOUND_REVERTS_ONLY"),
        time_to_restore=_median(restore),
        pulls_supplied=len(by_pr))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--repo", default=".")
    parser.add_argument("--ref", default="origin/main")
    parser.add_argument("--start", required=True, help="ISO time with offset")
    parser.add_argument("--end", required=True, help="ISO time with offset")
    parser.add_argument("--pulls", help="JSON list exported from the pulls API (number, created_at, merged_at)")
    args = parser.parse_args(argv)
    pulls = None
    if args.pulls:
        with open(args.pulls, encoding="utf-8") as stream:
            pulls = json.load(stream)
        if type(pulls) is not list:
            raise ValueError("pulls_not_a_list")
    json.dump(metrics(read_git(args.repo, args.ref), args.start, args.end, pulls), sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
