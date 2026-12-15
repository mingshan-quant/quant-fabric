"""Offline handoff experiment for #1408. No network, dispatch, writes or approvals.

project: read a JSON array of #949 REST comments (all pages) on stdin.
report: read that projection on stdin, optionally pin --sha256 to the source ledger.
match: read an independently verified routing snapshot, never comment text.
All timestamps are integer seconds. Proposal output must never drive a live writer.
"""
import argparse
from collections import deque
from datetime import datetime
import hashlib
import json
import re
import statistics
import sys


WEEK = 7 * 86400
END = int(datetime.fromisoformat("2026-12-15T14:45:00+00:00").timestamp())


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def epoch(text):
    instant = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("missing offset")
    return int(instant.timestamp())


def project(comments, end=END):
    """Source projection. Freeze the result, because remote posts may later change."""
    start = end - WEEK
    rows, revisions = {}, {}
    for post in comments:
        key = post["id"]
        rev = (post["created_at"], post["updated_at"], post["body"])
        if type(key) is not int or key < 1 or revisions.setdefault(key, rev) != rev:
            raise ValueError("inconsistent page overlap")
        created = epoch(post["created_at"])
        if not start <= created < end:
            continue
        updated = epoch(post["updated_at"])
        if not created <= updated < end:
            raise ValueError("post edited outside window; need frozen revision")
        body = post["body"].strip().removeprefix("**")
        kind = "-"
        refs = []
        if re.match(r"Main\b", body, re.I):
            kind = "m"
            refs = [int(i) for i in re.findall(r"issuecomment-(\d+)", body)]
        elif not re.match(r"(?:Dots|Duet)\b", body, re.I) and re.search(
            r"\bclaude/[\w-]+", body, re.I
        ):
            kind = "b" if re.search(r"\b[0-9a-f]{40}\b", body, re.I) else "u"
        rows[key] = (updated - start, kind, refs)
    result = []
    for key, (at, kind, refs) in rows.items():
        links = sorted({k for k in refs if k in rows and rows[k][1] in ("b", "u")
                        and rows[k][0] < at})
        result.append([key, at, kind, links])
    return sorted(result, key=lambda x: (x[1], x[0]))


def distribution(seconds):
    ordered = sorted(seconds)
    return {"n": len(ordered),
            "median_s": statistics.median(ordered) if ordered else None,
            "p95_s": ordered[(95 * len(ordered) - 1) // 100] if ordered else None,
            "max_s": max(ordered, default=None)}


def measure(rows, include_short=False):
    """Measure direct links only. Missing links are censored, not lost deliveries."""
    offers, linked = {}, {}
    for key, at, kind, links in rows:
        if kind == "b" or (include_short and kind == "u"):
            offers[key] = at
        if kind == "m":
            for ref in links:
                if ref in offers:
                    linked.setdefault(ref, (key, at - offers[ref]))
    lag = [t for _, t in linked.values()]
    return {"signals": len(offers), "links": linked, "lag": distribution(lag),
            "within_300": sum(t <= 300 for t in lag),
            "unlinked_age": distribution(WEEK - at for k, at in offers.items()
                                         if k not in linked)}


def replay(rows, capacity, include_short=False):
    """Same FIFO service opportunities for every arm. Count control messages only.

    One nonempty delivery per slot in all batching arms. Assume a durable ready
    marker for the edge arm. An optimized level-triggered pull may implement the
    identical policy. The network and lifetime of a worker are NOT measured here.
    """
    if type(capacity) is not int or capacity < 1:
        raise ValueError("invalid batch size")
    queue = deque()
    served, delays = [], []
    slots = offers = edges = batches = peak = 0
    for key, at, kind, _ in rows:
        if kind == "b" or (kind == "u" and include_short):
            offers += 1
            edges += int(not queue)
            queue.append((key, at))
            peak = max(peak, len(queue))
        if kind != "m":
            continue
        slots += 1
        batches += int(bool(queue))
        for _ in range(min(capacity, len(queue))):
            source, ready = queue.popleft()
            served.append((source, key))
            delays.append(at - ready)
    return {"served": served, "wait": distribution(delays),
            "pending": [k for k, _ in queue], "peak": peak,
            "oldest_s": WEEK - queue[0][1] if queue else None,
            "batches": batches, "item_push": offers, "pull_probes": slots,
            "key_push": offers, "durable_edge": edges}


def report(rows, pin=None):
    digest = hashlib.sha256(canonical(rows).encode()).hexdigest()
    if pin is not None and pin != digest:
        raise ValueError("source manifest mismatch")
    seen = {}
    previous = (-1, -1)
    for key, at, kind, refs in rows:
        if (type(key) is not int or key < 1 or key in seen or type(at) is not int
                or not 0 <= at < WEEK or (at, key) <= previous
                or kind not in ("b", "u", "m", "-") or not isinstance(refs, list)
                or (refs and kind != "m") or len(refs) != len(set(refs))
                or any(type(r) is not int or r not in seen or seen[r] >= at for r in refs)):
            raise ValueError("invalid, missing, duplicate or unordered record")
        seen[key] = at if kind in ("b", "u") else WEEK
        previous = (at, key)
    result = {"sha256": digest, "rows": len(rows), "mode": "projection_only",
              "actual_start": None, "actual_first_use": None, "promote": False}
    for label, broad in (("strict", False), ("broad", True)):
        result[label] = {
            "observed": measure(rows, broad),
            "model": {k: replay(rows, cap, broad) for k, cap in
                      (("one", 1), ("four", 4), ("all", max(1, len(rows))))}}
    return result


def _index(records):
    result = {}
    for record in records:
        key = record["id"]
        if not isinstance(key, str) or not key or key in result:
            raise ValueError("missing or ambiguous identity")
        result[key] = record
    return result


def _eligibility(task, seats, now):
    """One advisory request per immutable input and phase. No writes or retries."""
    if task["phase"] not in ("review", "verify"):
        return "not_advisory", []
    if task["status"] != "ready" or task["prior_effect"] != "absent":
        return "check_original_receipt", []
    if task["owner"] is not None:
        return "keep_owner", []
    if type(task["ready_at"]) is not int or not 0 <= task["ready_at"] <= now:
        return "not_ready", []
    if task["binding"] != task["current"]:
        return "stale", []
    # Compare the whole input, including base, head, measurement rule and epoch.
    for field in ("base", "head", "consumer", "object", "input", "rule", "epoch"):
        if not isinstance(task["binding"].get(field), str) or not task["binding"][field]:
            return "missing_binding", []
    opposite = {"openai": "anthropic", "anthropic": "openai"}
    required = opposite.get(task["author_family"])
    if not required or not task["author"] or not task["skill"]:
        return "unknown_scope", []
    choices = []
    for name in sorted(seats):
        seat = seats[name]
        if (name in task["allowed"] and name != task["author"]
                and seat["family"] == required and seat["idle"] is True
                and seat["independent"] is True and task["skill"] in seat["skills"]
                and type(seat["valid_until"]) is int and now < seat["valid_until"]
                and task["id"] in seat["blind_for"]):
            choices.append(name)
    return ("eligible" if choices else "no_qualified_slot"), choices


def _assign(order, choices, rearrange):
    """Bounded by distinct seats. Reassign only uncommitted proposals in this call."""
    used = {}

    def place(key, visited):
        # Prefer free seats. Only search for a path if the direct pull failed.
        for seat in choices[key]:
            if seat not in used:
                used[seat] = key
                return True
        if not rearrange:
            return False
        if visited is None:
            visited = set()
        for seat in choices[key]:
            if seat not in visited:
                visited.add(seat)
                if place(used[seat], visited):
                    used[seat] = key
                    return True
        return False

    for task in order:
        place(task, None)
    return {key: name for name, key in used.items()}


def match(snapshot):
    """Compare fixed seat, greedy pull and pool matching. Never emits an action."""
    tasks, seats = _index(snapshot["tasks"]), _index(snapshot["seats"])
    expected = snapshot["expected"]
    now = snapshot["now"]
    if (type(now) is not int or now < 0 or snapshot["complete"] is not True
            or not isinstance(expected, list)
            or len(expected) != len(set(expected)) or set(expected) != set(tasks)):
        raise ValueError("incomplete or inconsistent independent demand manifest")
    reasons, choices = {}, {}
    for item in list(tasks.values()) + list(seats.values()):
        for field in ("allowed", "blind_for", "skills"):
            names = item.get(field, [])
            if not isinstance(names, list) or not all(isinstance(x, str) for x in names):
                raise ValueError("explicit lists required")
    # Even a held or unresolved predecessor blocks a fresh proposal for this
    # object/consumer/phase. Neither a new event ID nor a new epoch clears it.
    domains = set()
    for key, task in tasks.items():
        if any(not isinstance(task[f], str) or not task[f].strip()
               for f in ("phase", "author", "author_family", "skill")):
            raise ValueError("incomplete role or request")
        binding = task["binding"]
        if not isinstance(binding, dict) or not all(
                isinstance(binding.get(f), str) and binding[f].strip()
                for f in ("object", "consumer")):
            raise ValueError("incomplete task identity")
        domain = (task["phase"], binding["object"], binding["consumer"])
        if domain in domains:
            raise ValueError("resolve competing generations before matching")
        domains.add(domain)
        if type(task["urgent"]) is not bool:
            raise ValueError("unknown priority")
        reasons[key], choices[key] = _eligibility(task, seats, now)
    order = sorted((k for k in tasks if choices[k]), key=lambda k: (
        not tasks[k]["urgent"], tasks[k]["ready_at"], k))
    fixed = {k: [s for s in choices[k] if s == tasks[k]["preferred"]] for k in order}
    pooled = _assign(order, choices, True)
    return {"mode": "offline_only", "promote": False, "eligibility": reasons,
            "fixed": _assign(order, fixed, False), "greedy": _assign(order, choices, False),
            "pool": pooled, "unmatched": [k for k in order if k not in pooled]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("project", "report", "match"))
    parser.add_argument("--sha256", help="pin independent input to report")
    parser.add_argument("--end", type=int, default=END, help="exclusive project cutoff")
    args = parser.parse_args()
    if args.sha256 is not None and args.action != "report":
        parser.error("--sha256 is only for report")
    source = json.load(sys.stdin)
    if args.action == "project":
        print(canonical(project(source, args.end)))
    elif args.action == "report":
        print(canonical(report(source, args.sha256)))
    else:
        print(canonical(match(source)))


if __name__ == "__main__":
    main()
