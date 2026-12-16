"""Offline JSON snapshots. All intervals are [start, end) with explicit offsets.

coverage attests continuous observation of both feeds. tasks_complete must
confirm the full intake roster. Each receipt describes status at window end
and human intervention at any point. Replay only identical snapshots.
"""

import json
import re
import sys
from datetime import datetime, timedelta, timezone

UNKNOWN = "UNKNOWN"


def instant(value):
    pattern = r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d{1,6})?)?(Z|[+-]\d\d:[0-5]\d)"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc)


def interval(pair):
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError
    start, end = map(instant, pair)
    if start >= end:
        raise ValueError
    return start, end


def completion(data, start, end):
    rows = data.get("receipts")
    if data.get("tasks_complete") is not True or not isinstance(rows, list):
        return UNKNOWN
    seen = {}
    cohort = {}
    for row in rows:
        if not isinstance(row, dict):
            return UNKNOWN
        key = row["task_id"]
        if not isinstance(key, str) or not key.strip() or key != key.strip():
            return UNKNOWN
        entered = instant(row["entered_at"])
        state = row.get("status")
        human = row.get("human_intervention")
        if start <= entered < end:
            if state not in ("completed", "failed", "unfinished") or not isinstance(human, bool):
                return UNKNOWN
            cohort[key] = state == "completed" and not human
        snapshot = entered, state, human
        if seen.setdefault(key, snapshot) != snapshot:
            return UNKNOWN
    return sum(cohort.values()) / len(cohort) if cohort else UNKNOWN


def downtime(rows, start, end):
    if not isinstance(rows, list):
        return UNKNOWN
    total = timedelta()
    cursor = start
    for left, right in sorted(map(interval, rows)):
        left, right = max(cursor, left), min(end, right)
        if left < right:
            total += right - left
            cursor = right
    return total / timedelta(hours=1)


def report(data):
    result = {"unattended_rate": UNKNOWN, "downtime_hours": UNKNOWN}
    if not isinstance(data, dict):
        return result
    try:
        start, end = interval(data["window"])
        first, last = interval(data["coverage"])
        if not first <= start < end <= last:
            return result
    except (KeyError, ValueError, OverflowError):
        return result
    try:
        result["unattended_rate"] = completion(data, start, end)
    except (KeyError, ValueError, OverflowError):
        pass
    try:
        result["downtime_hours"] = downtime(data.get("downtime"), start, end)
    except (ValueError, OverflowError):
        pass
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(report(json.load(sys.stdin))))
    except ValueError:
        sys.exit("Invalid JSON")
