"""Count every FreqAI trial attempt and failure from a frozen experiment journal (#1315 W7).

Read-only. The input is a byte copy of records/qfthin_research.jsonl and the
SHA-256 recorded when it was taken. Each experiment is a correction chain:
READY -> RUNNING -> RESULT | FAILED -> DECIDED, and a FAILED step may itself be
followed by DECIDED (freqai_research.run_registered_joint_once). Counting only
the last state therefore misses failures; this walks the whole chain.

A chain that breaks (bad record id, wrong parent, unknown state or order) stops
counting for that experiment and is reported UNKNOWN with the reason; nothing
after the break is counted and nothing is filled with zero. Rows of other
classifications in the same journal are only tallied by classification.
Events are put in the UTC day of their own timestamp; a row without one goes to
`undated`, never dropped. This does not prove the journal is complete: other
channels (coarse blocks, fine analysis, feedback rounds) keep their own ledgers.
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone

SCHEMA = "QF_FREQAI_TRIAL_LEDGER_SHADOW_V1"
CLASSES = ("FREQAI_EXPERIMENT", "FREQAI_EXPERIMENT_CORRECTION")
NEXT = {None: {"READY"}, "READY": {"RUNNING"}, "RUNNING": {"RESULT", "FAILED"},
        "RESULT": {"DECIDED"}, "FAILED": {"DECIDED"}, "DECIDED": set()}
# A recheck is a new registration (spec recheck_of), not a step on the old chain.
STAMPS = {"READY": ("registeredUTC", "registered_at"),
          "RUNNING": ("started_at", "startedUTC"),
          "RESULT": ("completed_at", "completedUTC"),
          "FAILED": ("failure_observed_at", "completedUTC", "completed_at"),
          "DECIDED": ("decided_at", "atUTC")}
STATES = tuple(STAMPS)


def _digest(value):
    # freqai_research.digest: sorted keys, default separators.
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _reject_constant(name):
    raise ValueError("non_finite_number:" + name)


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate_key:" + key)
        out[key] = value
    return out


def _parse(raw):
    value = json.loads(raw, object_pairs_hook=_unique, parse_constant=_reject_constant)
    if type(value) is not dict:
        raise ValueError("row_not_object")
    return value


def _day(stamp):
    if type(stamp) is not str or not stamp:
        return None
    try:
        when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return when.astimezone(timezone.utc).date().isoformat()


def _stamp(state, result):
    for key in STAMPS[state]:
        if result.get(key) is not None:
            return _day(result[key])
    return None


def ledger(raw, expected_sha256, day):
    """Replay one frozen journal; `day` is a UTC date, counted as [day, day+1)."""
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected_sha256:
        raise ValueError("journal_sha256_mismatch")
    datetime.strptime(day, "%Y-%m-%d")
    if raw and not raw.endswith(b"\n"):
        raise ValueError("journal_partial_tail")
    chains, other, bad_rows = {}, {}, []
    for number, line in enumerate(raw.splitlines(), 1):
        try:
            row = _parse(line)
        except ValueError as error:
            bad_rows.append(dict(line=number, reason=str(error)[:80]))
            continue
        cls = row.get("classification")
        if cls not in CLASSES:
            key = cls if type(cls) is str else "UNCLASSIFIED"
            other[key] = other.get(key, 0) + 1
            continue
        name = row.get("experiment_id")
        if type(name) is not str or not name:
            bad_rows.append(dict(line=number, reason="experiment_id"))
            continue
        chain = chains.setdefault(name, dict(state=None, last_id=None, broken=None, events=[],
                                             backend=None, first_line=number))
        if chain["broken"]:
            chain["after_break"] = chain.get("after_break", 0) + 1
            continue
        result = row.get("result")
        state = result.get("state") if type(result) is dict else None
        reason = None
        if _digest({k: v for k, v in row.items() if k != "record_id"}) != row.get("record_id"):
            reason = "record_id"
        elif row.get("correction_of") != chain["last_id"]:
            reason = "parent"
        elif cls != ("FREQAI_EXPERIMENT_CORRECTION" if chain["last_id"] else "FREQAI_EXPERIMENT"):
            reason = "classification"
        elif state not in NEXT[chain["state"]]:
            reason = "transition:%s->%s" % (chain["state"], state if type(state) is str else "?")
        if reason:
            chain["broken"] = dict(line=number, reason=reason)
            continue
        if chain["state"] is None:
            spec = result.get("spec")
            chain["backend"] = (spec.get("backend") if type(spec) is dict and type(spec.get("backend")) is str
                                else ("JOINT_ONCE" if "question_key" in result else "UNSTATED"))
        chain["state"], chain["last_id"] = state, row["record_id"]
        chain["events"].append((state, _stamp(state, result)))
    return _summary(chains, other, bad_rows, day, actual)


def _summary(chains, other, bad_rows, day, actual):
    zero = lambda: dict.fromkeys(STATES, 0)
    window, undated, ever = zero(), zero(), zero()
    by_backend = {}
    last_failed = chain_failed = failed_then_decided = 0
    unknown = []
    for name, chain in sorted(chains.items()):
        if chain["broken"]:
            unknown.append(dict(experiment_id=name, line=chain["broken"]["line"],
                                reason=chain["broken"]["reason"],
                                counted_before_break=len(chain["events"]),
                                rows_after_break=chain.get("after_break", 0)))
        states = [s for s, _ in chain["events"]]
        if states and states[-1] == "FAILED":
            last_failed += 1
        if "FAILED" in states:
            chain_failed += 1
            if states[-1] == "DECIDED" and states.index("FAILED") < len(states) - 1:
                failed_then_decided += 1
        backend = by_backend.setdefault(chain["backend"] or "UNSTATED", zero())
        for state, when in chain["events"]:
            ever[state] += 1
            if when is None:
                undated[state] += 1
            elif when == day:
                window[state] += 1
                backend[state] += 1
    return dict(
        schema=SCHEMA, journal_sha256=actual, day_utc=day,
        window=dict(registrations=window["READY"], attempts=window["RUNNING"], failures=window["FAILED"],
                    results=window["RESULT"], decisions=window["DECIDED"]),
        window_by_backend={k: v for k, v in sorted(by_backend.items()) if any(v.values())},
        undated=undated, all_time=ever,
        experiments=len(chains),
        failure_view=dict(last_state_failed=last_failed, any_attempt_failed=chain_failed,
                          failed_then_decided=failed_then_decided),
        unknown_chains=unknown, unparsed_rows=bad_rows,
        other_classifications=dict(sorted(other.items())),
        scope="FREQAI_JOURNAL_ONLY_NOT_ALL_CHANNELS",
        status="UNKNOWN" if unknown or bad_rows else "COUNTED")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("journal")
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--day", required=True, help="UTC date YYYY-MM-DD")
    args = parser.parse_args(argv)
    with open(args.journal, "rb") as stream:
        raw = stream.read()
    json.dump(ledger(raw, args.sha256, args.day), sys.stdout, ensure_ascii=False, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
