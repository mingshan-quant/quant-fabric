"""Emit a bounded candidate page from one frozen research grammar.

Example (run from the repository root)::

    python tools/generate_research_candidates.py --example-spec > campaign.json
    python tools/generate_research_candidates.py --spec campaign.json \
        --universe pit-history.json --history original-trials.jsonl \
        --limit 1000 --output candidates-0001.json
    python tools/generate_research_candidates.py --spec campaign.json \
        --universe pit-history.json --history original-trials.jsonl \
        --cursor candidates-0001.json --limit 1000 --output candidates-0002.json

The example spec is illustrative, not an approved experiment. Freeze real data,
cost, selection and evaluator identities before use. ``--universe`` consumes a
``pit_universe/v1`` projection with ``source_kind: historical_events``, declared
``coverage: complete|incomplete``, and ``events`` containing symbol, exchange,
market, quote, known_at, effective_at and eligible. It is not the acquisition
manifest produced by ``producer.pit_history``; Main must project and verify the
original listing/delisting evidence. A current exchange snapshot is refused.
JSONL history is streamed, including failures. ``--history`` can read the original
``records/qfthin_research.jsonl`` (use a consistent readonly snapshot) directly:
generated trials must use the full ``rg1_`` trial identity as ``experiment_id``.
Native record digests are checked; this page's READY/RUNNING/RESULT/DECIDED/FAILED
origin and correction links are checked before suppressing repeat proposals.
An invalid native row with a different, explicit generated identity is isolated
with its original row count, declared state and up to three locating examples.
Coverage stays UNKNOWN; independent page candidates can still be proposed. The
same bad row is rejected when its identity becomes a target on a later page.
Repeated original exports reuse the same identities. Native lifecycle counts are
only journal declarations: READY does not prove admission, RESULT does not prove
a verified durable conclusion, and interrupted RUNNING is not completion.
Flat exports with ``generator_trial_id`` or ``trial_id`` remain supported.
Flat rows carrying native-looking metadata are counted separately as
``flat_rows_with_native_fields``; this count does not assert native verification.
Unmapped legacy identities remain UNKNOWN. An empty provided export does not
establish that the complete production ledger is empty. This reader neither
registers a candidate nor changes the original ledger or its execution rules.

Optionally use --allocation-pool frozen-pool.json instead of --spec/--universe.
Each pool arm embeds those same spec/universe objects and an optional cursor or
previous page. The selected arm still goes through generate_page; its manifest
only gains an allocation receipt, not a changed candidate identity. A ranked arm
with exhausted space or only DATA_PENDING candidates is skipped without moving
its cursor. Readable original history is replayed for each attempted page.
When a scan budget is exhausted, pass the previous immutable manifest via
--allocation-previous: previously unattempted arms go first next call, subject
to current rank eligibility. This is a bounded scheduling hint, not evidence,
not a cursor advance, and not a permanent exclusion of a waiting arm. The
original pool/cursors remain caller-owned; a diagnostic page is not selected.
Cost, criterion and mature result requirements are in research_allocation.py.
This selects one page; it neither launches workers nor continuously adjusts CPU.

Output is a candidate manifest, not the existing Freqtrade queue, a screening
result or a new trial ledger. Main consumes its typed expressions in the coarse
screener and sends survivors to the existing fine tests; only actual attempts
are recorded in the original trial ledger. No execution or network call occurs.
"""

import argparse
import itertools
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core/producer"))
from research_generator import example_spec, generate_page
if __package__:
    from .research_allocation import rank_pool
else:
    from research_allocation import rank_pool


def _json(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _history(path):
    """Read all original records; status is deliberately not filtered here."""
    if path.suffix.lower() in {".jsonl", ".ndjson"}:
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ValueError(f"{path}:{line_number}: invalid trial JSON") from error
                if not isinstance(record, dict):
                    raise ValueError(f"{path}:{line_number}: trial record must be an object")
                yield record
        return
    value = _json(path)
    records = value.get("records", [value]) if isinstance(value, dict) else value
    if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
        raise ValueError(f"{path}: expected a trial object, array or records array")
    yield from records


def _cursor(path):
    value = _json(path)
    if isinstance(value, dict) and "next_cursor" in value:
        value = value["next_cursor"]
        if value is None:
            raise ValueError(f"{path}: candidate space already exhausted; do not restart it")
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a cursor object or a previous manifest")
    return value


def _write(path, value, inputs):
    """Publish complete JSON atomically; never overwrite an input or old result."""
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2,
                      allow_nan=False) + "\n").encode("utf-8")
    if path is None:
        sys.stdout.buffer.write(raw)
        return
    target = path.resolve()
    if any(target == source.resolve() or
           (target.exists() and source.exists() and os.path.samefile(target, source))
           for source in inputs):
        raise ValueError("output must not replace a spec, universe, history or cursor input")
    if target.exists():
        if target.read_bytes() == raw:
            return  # A replay may confirm the same immutable page without rewriting it.
        raise ValueError(f"{path}: existing output differs; use a new output path")
    descriptor, temporary = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp",
                                             dir=target.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, target)  # Atomic publication and exclusive creation.
        except FileExistsError:
            if target.read_bytes() != raw:
                raise ValueError(f"{path}: concurrent output differs")
    finally:
        os.unlink(temporary)


def _allocation_order(receipt, previous):
    ranked = receipt["rankings"]
    if previous is None:
        return ranked, []
    prior = previous.get("allocation", {})
    if (prior.get("schema") != receipt["schema"] or
            prior.get("criterion_id") != receipt["criterion_id"] or
            prior.get("work_unit") != receipt["work_unit"]):
        raise ValueError("previous allocation manifest must share the frozen criterion and work unit")
    by_id = {row["arm_id"]: row for row in ranked}
    debt = []
    for row in prior.get("unattempted_arms", []):
        arm_id = row["arm_id"]
        if arm_id in by_id and arm_id not in debt:
            debt.append(arm_id)
    return [by_id[arm_id] for arm_id in debt] + [row for row in ranked if row["arm_id"] not in debt], debt


def _allocate_page(pool, history, *, limit, scan_limit, previous=None):
    receipt = rank_pool(pool)
    order, debt = _allocation_order(receipt, previous)
    receipt["attempt_order"] = [row["arm_id"] for row in order]
    receipt["carried_unattempted_arms"] = debt
    if pool["policy"] == "pilot":
        limit = min(limit, pool["pilot_budget"]["max_candidates"])
        bound = pool["pilot_budget"]["max_scanned"]
        scan_limit = min(scan_limit, bound) if scan_limit is not None else bound
    # The CLI scan limit bounds this whole call, including fallback pages.
    scan_limit = max(limit, limit * 10) if scan_limit is None else scan_limit
    remaining_scan = scan_limit
    receipt["scan_budget"] = {"limit": scan_limit, "scanned": 0, "remaining": remaining_scan}
    receipt["unattempted_arms"] = []
    by_id = {arm["arm_id"]: arm for arm in pool["arms"]}
    receipt["skipped_pages"] = []
    diagnostic_page = None
    for index, rank in enumerate(order):
        if remaining_scan <= 0:
            receipt["unattempted_arms"] = [{"arm_id": row["arm_id"], "reason": "SCAN_BUDGET_EXHAUSTED"}
                                           for row in order[index:]]
            break
        arm = by_id[rank["arm_id"]]
        cursor = arm.get("cursor")
        if isinstance(cursor, dict) and "next_cursor" in cursor:
            cursor = cursor["next_cursor"]
            if cursor is None:
                receipt["skipped_pages"].append({"arm_id": arm["arm_id"], "reason": "SPACE_EXHAUSTED"})
                continue
        try:
            page = generate_page(arm["spec"], arm["universe"],
                                 itertools.chain.from_iterable(_history(path) for path in history),
                                 cursor=cursor, limit=limit, scan_limit=remaining_scan)
        except (OSError, ValueError, TypeError, KeyError) as error:
            receipt["skipped_pages"].append({"arm_id": arm["arm_id"],
                                             "reason": "ARM_INPUT_ERROR", "detail": str(error)})
            continue
        # Generator's historical name "proposed" counts all raw coordinates
        # scanned this page, including invalid and reused combinations.
        scanned = page["counts"]["proposed"]
        remaining_scan -= scanned
        receipt["scan_budget"]["scanned"] += scanned
        receipt["scan_budget"]["remaining"] = remaining_scan
        if not any(row["status"] == "PROPOSED" for row in page["candidates"]):
            reason = "DATA_PENDING" if page["candidates"] else "NO_NEW_PROPOSALS"
            skipped = {"arm_id": arm["arm_id"], "reason": reason}
            if not page["candidates"]:
                skipped["next_cursor"] = page["next_cursor"]
            receipt["skipped_pages"].append(skipped)
            if diagnostic_page is None:
                diagnostic_page = (arm["arm_id"], page)
            continue
        receipt["selected_arm_id"] = arm["arm_id"]
        # Preserve only prior scan debt not yet tried; successful ranking does
        # not force an equal-share round robin across all arms.
        receipt["unattempted_arms"] = [{"arm_id": row["arm_id"], "reason": "PRIOR_SCAN_DEBT"}
                                       for row in order[index + 1:] if row["arm_id"] in debt]
        page["allocation"] = receipt
        return page
    if diagnostic_page is not None:
        # Keep a normal generator manifest so bounded scans can advance even
        # when all scanned proposals were already in the original ledger.
        arm_id, page = diagnostic_page
        receipt.update(selected_arm_id=None, diagnostic_arm_id=arm_id, status="NO_CONSUMABLE_PAGE")
        page["allocation"] = receipt
        return page
    reasons = receipt["blocked_arms"] + receipt["skipped_pages"]
    raise ValueError("allocation has no consumable page: " + json.dumps(reasons, ensure_ascii=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--example-spec", action="store_true", help="print the grammar example, then exit")
    parser.add_argument("--spec", type=Path, help="frozen campaign grammar JSON")
    parser.add_argument("--allocation-pool", type=Path, help="frozen comparable arms/outcomes JSON; optional page ranking")
    parser.add_argument("--allocation-previous", type=Path, help="prior immutable allocation manifest; carry unattempted scan debt")
    parser.add_argument("--universe", type=Path, help="historical point-in-time symbol catalogue JSON")
    parser.add_argument("--history", type=Path, action="append", default=[],
                        help="native qfthin_research.jsonl or flat trial export; repeat to combine originals")
    parser.add_argument("--cursor", type=Path, help="previous page manifest or its next_cursor object")
    parser.add_argument("--limit", type=int, default=100, help="maximum records in this page")
    parser.add_argument("--scan-limit", type=int, help="maximum raw combinations inspected this call")
    parser.add_argument("--output", type=Path, help="immutable output page; omitted means stdout")
    args = parser.parse_args(argv)
    try:
        inputs = [p for p in (args.spec, args.universe, args.cursor, args.allocation_pool, args.allocation_previous) if p] + args.history
        if args.example_spec:
            if inputs:
                parser.error("--example-spec cannot be combined with generation inputs")
            _write(args.output, example_spec(), ())
            return 0
        if args.allocation_pool is not None:
            if any(p is not None for p in (args.spec, args.universe, args.cursor)):
                parser.error("--allocation-pool cannot be combined with --spec, --universe or --cursor")
        elif args.allocation_previous is not None:
            parser.error("--allocation-previous requires --allocation-pool")
        elif args.spec is None or args.universe is None:
            parser.error("--spec and --universe are required")
        if args.limit < 1 or (args.scan_limit is not None and args.scan_limit < 1):
            parser.error("--limit and --scan-limit must be positive")
        if args.allocation_pool is not None:
            result = _allocate_page(_json(args.allocation_pool), args.history,
                                    limit=args.limit, scan_limit=args.scan_limit,
                                    previous=_json(args.allocation_previous) if args.allocation_previous else None)
        else:
            result = generate_page(_json(args.spec), _json(args.universe),
                                   itertools.chain.from_iterable(_history(path) for path in args.history),
                                   cursor=_cursor(args.cursor) if args.cursor else None,
                                   limit=args.limit, scan_limit=args.scan_limit)
        _write(args.output, result, inputs)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(2, f"candidate generation failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

