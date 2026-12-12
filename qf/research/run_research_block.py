"""Resident, resumable coarse-research block runner: each call runs the next unseen blocks within a budget.

Research only, coarse tier; no qualification, never touches live or the native ledger. A scheduler calls it
every hour; each call leaves hash-bound receipts and machine counts in --state and prints one summary.

Block = (generator, window, pool). Generators: "xs_grid" (research_batch.batch on vec_panel_screen.default_grid)
and "alpha:<family>" (one template family), or an explicitly requested "grammar:<family>:<shard>"
(one frozen slice of up to 100 expressions in the same alpha factory). A finite inclusive range such as
"grammar:volume_price:0..2999" opens one page per declaration at a time through the same block journal.
The six original grammar series retain their five-field vocabulary. order_flow and activity use
the nine-field vocabulary. hl_volatility, hl_funding and hl_liquidity contain only expressions of
those original economic families that read hl_range. These five optional series are disjoint from
every original page and use the pinned kline archives for their additional fields.
The optional, bounded grammar_pages.json checkpoint can be discarded. Its checked ledger prefix,
research settings, grammar source and PIT fingerprints protect resume. Range summaries count observed
scientific identities across recorded coordinate versions, while remaining counts materialized work.
Shared input prerequisites park a range until evidence changes. Windows are the whole calendar
quarters of research_batch.quarters inside the hour-floored [--start, --end); pools are declared lists. A
clipped quarter is left out unless --partial-quarters: its id moves with --end, so a resident caller with a
sliding end would screen the same quarter again every hour and count it as new. block_id = sha256 of the
canonical spec (generator, window, sorted pool, fee, capital, min_n, warmup, draws policy, execution model,
sha256 of the generator's coordinate list, tool schemas): a changed grid, template list, warmup, draw count
or vec_panel_screen.EXECUTION_MODEL is a different block.

--exact-settlements freezes the existing exact funding-mark index for a call. Its digest is kept with
the evaluated results and used when retrying WAIT blocks. A state keeps one funding-price basis so
the same scientific question under approximate and exact marks cannot both enter its BY denominator.

State (receipts by temp file + fsync + rename, appends under an exclusive flock; one runner at a time through
.lock, a second invocation prints status BUSY and exits 75):
* blocks.jsonl       one line per finished attempt, never rewritten; a block's last line is its state.
* receipts/<id>.json the tool output of the latest attempt, written before the line that binds its sha256.
* ids.txt            every effective id ever recorded (research_batch.commit_new), written before the receipt.
                     Credit is not "new to ids.txt" but "not in the net_new_ids of any DONE block's receipt": a
                     crash after ids.txt and before the line leaves those ids uncredited (verify reports
                     NET_NEW_UNCREDITED_IDS), and the rerun of the same block credits them once (Main 7270139360 #2).
* handoff.json       the CURRENT hand-off for fine screening: the blocks inside the BY set over every screened
                     block, bound to the sha256 of blocks.jsonl it was computed from and rewritten after every
                     line. Read it only through current_handoff(), which recomputes and refuses a stale file, so a
                     block that a later, larger m pushed out is never handed on (Main 7270139360 #1).
* survivors.jsonl    history: every block that was ever inside the set, append-only; not the hand-off.
* pending_attempt.json binds the one started attempt to the locked log prefix before evaluation. Recovery
                     records an uncommitted attempt as ERROR/INTERRUPTED, with no p or effective IDs and
                     unknown CPU. An already committed attempt only needs cleanup; it is never counted twice.
DONE is never rerun. It includes a run whose observed statistic is complete and whose incomplete null
cannot pass even at its lower bound. These runs preserve UNKNOWN and contribute no effective IDs.
Other UNKNOWN verdicts wait as VERDICT_UNKNOWN. Both kinds stay in the FDR denominator with no p.
WAIT retries when its input fingerprint changes; ERROR retries at most --max-error-retries more times.

input_fingerprint = sha256 of (task key, state, selected sha256) of the manifest tasks the block reads (pool
symbols; klines, mark, funding; window plus warmup; funding padded two days as panel_from_pit.load does), the
pool symbols the manifest does not know and the reserved-interval names, from the manifest as read at the
start of the call. A task that is neither ACQUIRED nor MISSING makes the block wait as UNCOVERED without
loading; MISSING is final and left to the tools (those hours stay unknown).

Multiple testing: a family null uses the scientific spec without its Monte Carlo draw plan. The first
attempt that actually screens it binds the plan for that family; later sampling-only variants cannot add
a test or replace it. An incomplete result can resume under the same plan when its inputs change. Early NOT
is used only when no draw can be
UNKNOWN, and its lower bound is above alpha. Two stages: --draws decides cheaply; a BEATS is
drawn again with --confirm-draws and another seed, and that second p and verdict stand (first stage kept in
the receipt). The reported p stays a valid p-value: P(p <= t) is at most P(second p <= t) below alpha and
at most P(first p <= t) from alpha up. Without the second stage the smallest p, 1/(draws+1), cannot pass the
first rank once a handful of blocks exist (199 draws: five), and the hand-off list would stay empty whatever
the data say. Across blocks: Benjamini-Yekutieli
(research_batch.bh) over every screened block of the state, recomputed whenever a block finishes. A block
inside the set and not yet listed is appended to survivors.jsonl; a later, stricter level never deletes a
line there but drops the block from handoff.json, so the summary gives survivors_listed beside
survivors_current_level, and counts.survivors_fdr on a
line is the block's standing when it finished. rolling_24h.survivors sums those flags. For verified
first listings use --verify's rolling_24h.first_by_listings, timed at the terminal log prefix that first
admitted the block. Its window is open at the start and closed at the end, within this state only.
Actual fine-worker claims require the consumer ledger. fdr.power tells whether the smallest confirmed p,
1/(confirm draws+1), can still pass rank 1 at the current m (9,999 draws: up to 97 screened blocks); without
that power zero survivors is no negative result, and min_draws_for_one is the count that restores it.

independent_clusters: xs_grid takes research_batch's batch_window_clusters (realized weekly PnL); an alpha
block counts the accepted expressions (alpha_factory's rank-correlation filter) among its effective
coordinates. Both describe redundancy inside one block, not additive scientific independence.

Ordering (results steer supply) is core/producer/research_allocation.rank_pool; no second rule lives here.
Arms are generators; grammar pages share the arm and time budget of their family. CPU seconds measure the single-process block, including its library threads and
failed attempts. The denominator is completed family tests with CPU measurements. Old wall-only receipts are
preserved; they supply wall budgets but no CPU estimate. Observations use the selected result per family
test, with incomplete outcomes pending. The seed uses the number of selected observations. cost_thompson
ranks measured arms; arms it blocks for an unknown cost go first, in
rank_pool's pilot order; both decision receipts are printed. The default success for ordering is the block's
own family null (--steer-on family_beats: BEATS, uncorrected across blocks), for ordering alone, never for
the hand-off list: the BY set is nearly always empty, so by_survivor would leave the order to cost alone.
The one addition to rank_pool is the
exploration floor: across calls, a runnable family owed its share of actual attempts (default 0.15 /
families) is served before the ranking continues. Counts are rebuilt from blocks.jsonl for currently
runnable scientific settings, ignoring page/coordinate versions and draw-only variants. WAIT and ERROR
consume an attempt, never successful-research credit; planned, budget-skipped and dry-run blocks do not.
The greatest deficit is served first, tied by the original ranking. Inside a family, newest window first.
An interrupted attempt has no recoverable process clock. Its arm remains on pilot while that cost gap is
unresolved; a later successful retry cannot turn the missing cost into zero. The retry uses the existing
error budget and preserves the original scientific family and its first screened plan.
"""

import argparse
import base64
from decimal import Decimal, InvalidOperation
from functools import partial
import fcntl
import hashlib
import io
import json
import os
import re
import stat
import statistics
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "core" / "producer")]
import alpha_factory as A  # noqa: E402
import research_allocation as RA  # noqa: E402
import research_batch as B  # noqa: E402

L, V = B.L, B.V
P = L.P
HOUR, DAY = B.HOUR, 24 * B.HOUR
SCHEMA = "QF_RESEARCH_BLOCK_RUN_V1"
TOOL_SCHEMA = {"xs_grid": "QF_RESEARCH_BATCH_V2", "alpha": "QF_ALPHA_FACTORY_V1"}
ALPHA, SEED, BUSY = 0.05, 1, 75
GRAMMAR_SHARD_SIZE = 100
HL_SERIES = {"hl_" + family: family for family in ("volatility", "funding", "liquidity")}
EXTRA_SERIES = (*A.EXTRA_FAMILIES, *HL_SERIES)
FACTORY = dict(rebalances=[24, 168], quantile=0.2, rho_max=0.7)
CRITERION = dict(by_survivor="block_inside_global_by_set_alpha_0.05",
                 family_beats="block_family_null_beats_alpha_0.05")
WORK_UNIT = "block=(generator,window,pool)"
CLUSTERS = dict(xs_grid="WEEKLY_PNL_CLUSTERS", alpha="ACCEPTED_EXPRESSIONS", additive_across_blocks=False)
WAITS = {"WAIT_SYMBOLS": "SYMBOLS", "WAIT_WARMUP": "WARMUP", "WAIT_POOL_BELOW_MIN_N": "POOL_BELOW_MIN_N"}
COUNTS = ("coordinates", "effective_tests", "net_new_effective", "independent_clusters", "survivors_fdr")
EXACT_FUNDING_MARKS = "EXACT_SETTLEMENT_INDEX"
PENDING_ATTEMPT = "pending_attempt.json"
_clock = time.perf_counter


def _sha(value):
    return P.digest(P.canonical(value))


def _null_result_fingerprint(inputs):
    return _sha(dict(inputs=inputs, method="incomplete_null_bounds_v1"))


def _utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def all_generators():
    return ["xs_grid"] + ["alpha:" + f for f in A.FAMILIES]


def allocation_arm(generator):
    """A new page adds a block, not a new family with an unmeasured budget."""
    if not generator.startswith("grammar:"):
        return generator
    series = generator.split(":")[1]
    return "grammar:" + HL_SERIES.get(series, series)


def grammar_options(series):
    # Import only for grammar generators: old template-only bundles omit this module.
    import alpha_grammar as grammar
    if series in A.FAMILIES:
        return series, {}
    if series in A.EXTRA_FAMILIES:
        return series, dict(fields=grammar.EXTENDED_FIELDS)
    return HL_SERIES[series], dict(fields=grammar.EXTENDED_FIELDS, required_field="hl_range")


def kline_extra_options(generator):
    parts = generator.split(":")
    if len(parts) == 3 and parts[0] == "grammar":
        if parts[1] == "order_flow":
            return {"extras": True}
        if parts[1] == "activity":
            return {"extra_columns": L.ACTIVITY_COLUMNS}
        if parts[1] in HL_SERIES:
            return {"extra_columns": L.RANGE_COLUMNS}
    return {}


def expressions(generator):
    if generator.startswith("grammar:"):
        match = re.fullmatch(r"grammar:([a-z_]+):(0|[1-9][0-9]*)", generator)
        if not match or match[1] not in (*A.FAMILIES, *EXTRA_SERIES):
            raise ValueError("block_generator_unknown:" + generator)
        # Old installed bundles can still run the template families without this optional module.
        import alpha_grammar as grammar
        series, page = match.groups()
        family, options = grammar_options(series)
        total = grammar.count(family, **options)
        last = str((total - 1) // GRAMMAR_SHARD_SIZE)
        if not total or (len(page), page) > (len(last), last):
            raise ValueError("block_grammar_shard_exhausted:" + generator)
        return grammar.shard(family, int(page), size=GRAMMAR_SHARD_SIZE, **options)
    if generator not in all_generators():
        raise ValueError("block_generator_unknown:" + generator)
    return [a for a in A.enumerate_expressions() if "alpha:" + a.family == generator]


def grammar_ranges(generators):
    """Keep finite range declarations compact; single pages retain their original identity."""
    explicit, ranges = [], {}
    number = r"(0|[1-9][0-9]*)"
    for g in dict.fromkeys(generators):
        if ".." not in g:
            explicit.append(g)
            continue
        match = re.fullmatch(r"grammar:([a-z_]+):" + number + r"\.\." + number, g)
        if not match or match[1] not in (*A.FAMILIES, *EXTRA_SERIES):
            raise ValueError("block_generator_unknown:" + g)
        import alpha_grammar as grammar
        series, first, last = match.groups()
        family, options = grammar_options(series)
        total = grammar.count(family, **options)
        limit = str((total - 1) // GRAMMAR_SHARD_SIZE)
        if not total or (len(first), first) > (len(last), last) or (len(last), last) > (len(limit), limit):
            raise ValueError("block_grammar_range_invalid:" + g)
        ranges[g] = (series, int(first), int(last))
    return explicit, ranges


def grammar_context(spec):
    """Match recorded scientific settings across page numbers and coordinate versions."""
    context = {k: v for k, v in spec.items() if k not in ("generator", "params", "draws")}
    context["params"] = {k: v for k, v in spec["params"].items() if k != "coordinates_sha256"}
    return _sha(context)


def range_pages(state, ranges, build, lines, index, reserved, retries):
    """The sidecar caches a checked prefix. Loss or changed evidence replays the original ledger."""
    import alpha_grammar as grammar
    path = state / "grammar_pages.json"
    try:
        saved = json.loads(path.read_bytes())
        old = saved["pages"]
        n = saved["rows"]
        anchor = _sha(lines[n - 1]) if type(n) is int and 0 < n <= len(lines) else None
        if (type(n) is not int or not 0 < n <= len(lines) or anchor != saved["anchor"]
                or _sha(old) != saved["pages_sha256"] or type(old) is not dict):
            old = {}
    except (FileNotFoundError, ValueError, TypeError, KeyError):
        old = {}
    # A page number may represent different expressions after a grammar release.
    source = [P.digest(Path(m.__file__).read_bytes()) for m in (grammar, A)]
    pages, materialized, observed = {}, {}, set()
    decoded = {}
    def build_page(name):
        if name not in decoded:
            decoded[name] = build([name])
        return decoded[name]

    history = {}
    for test_id, row in family_results(lines).items():
        name = row["spec"]["generator"]
        if name.startswith("grammar:"):
            arm, number = name.rsplit(":", 1)
            history.setdefault(arm, []).append((int(number), grammar_context(row["spec"]), test_id, row))
    for declaration, (family, first, last) in ranges.items():
        arm = "grammar:" + family
        seed = build_page(arm + ":" + str(first))
        checks = {grammar_context(b["spec"]): inputs_of(index, b["spec"], reserved) for b in seed}
        records = [(n, ctx, test_id, row) for n, ctx, test_id, row in history.get(arm, ())
                   if first <= n <= last and ctx in checks]
        observed.update(test_id for _, _, test_id, _ in records)
        key = _sha([declaration, source, retries, [b["block_id"] for b in seed]])
        inputs = _sha({ctx: check[0] for ctx, check in checks.items()})
        preblocked = all(reason in {"UNCOVERED", "SYMBOLS", "POOL_BELOW_MIN_N", "KLINE_EXTRAS"} for _, reason, _ in checks.values())
        cached = old.get(key, {})
        cursor = cached.get("next") if isinstance(cached, dict) else None
        if type(cursor) is not int or not first <= cursor <= last + 1:
            cursor = first
        elif cached.get("inputs") != inputs:
            # A changed PIT snapshot only reopens observed WAITs. A completed fixed
            # window does not restart its range for unrelated acquisition revisions.
            for n, ctx, _, row in records:
                if n < cursor and row["status"] == "WAIT":
                    fp = checks[ctx][0]
                    if row["wait_reason"] == "VERDICT_UNKNOWN":
                        fp = _null_result_fingerprint(fp)
                    if fp != row["input_fingerprint"]:
                        cursor = n
        group = [] if cursor > last else build_page(arm + ":" + str(cursor))
        pages[key] = dict(inputs=inputs, next=cursor, last=last, group=group, preblocked=preblocked)
        materialized.update((b["block_id"], b) for b in group)
    return pages, list(materialized.values()), observed, old


def finish_ranges(state, pages, old, remaining, lines, dry_run):
    untried = {family_test_id(b["spec"]) for b in remaining}
    latest = latest_of(lines)
    progress, more, available, parked = False, False, False, 0
    # Retain the active declarations and at most one inactive slot per known grammar
    # family. The look-aside cache is disposable; it never contributes an attempt.
    recent = sorted((k for k in old if k not in pages and isinstance(old[k], dict)
                     and type(old[k].get("used")) is int), key=lambda k: old[k]["used"], reverse=True)
    cache = {k: old[k] for k in recent[:len(A.FAMILIES)]}
    used = 1 + max((v["used"] for v in cache.values()), default=0)
    for key, page in pages.items():
        pos = page["next"]
        finished = page["group"] and all(family_test_id(b["spec"]) not in untried for b in page["group"])
        blocked = bool(finished and (page["preblocked"] or all(
            latest.get(b["block_id"], {}).get("wait_reason") == "KLINE_EXTRAS" for b in page["group"])))
        if blocked:
            # inputs_of is checked before any expression runs. Every later page has
            # the exact same prerequisite, so keep the witnessed block until it changes.
            parked += 1
        elif finished:
            pos += 1
            progress = True
        unopened = bool(page["group"]) and page["next"] < page["last"]
        more |= unopened
        available |= unopened and not blocked
        cache[key] = dict(next=pos, inputs=page["inputs"], used=used)
    if lines and not dry_run:
        P.atomic(state / "grammar_pages.json", dict(pages=cache, pages_sha256=_sha(cache),
                                                   rows=len(lines), anchor=_sha(lines[-1])))
    return dict(unopened_pages_remain=more, continuation_available=available, parked_ranges=parked,
                frontier_advanced=progress,
                materialized_pages=len({p["group"][0]["spec"]["generator"] for p in pages.values() if p["group"]}))


def whole_quarter(lo, hi):
    return len(B.quarters(lo - 1, hi + 1)) == 3


def block_windows(start_ms, end_ms, partial_quarters=False):
    """(windows to screen, clipped quarters left out) inside the hour-floored range."""
    lo, hi = int(start_ms) // HOUR * HOUR, int(end_ms) // HOUR * HOUR     # identity uses the hours the reader loads
    every = B.quarters(lo, hi)
    kept = [w for w in every if partial_quarters or whole_quarter(*w)]
    return kept, len(every) - len(kept)


def enumerate_blocks(generators, start_ms, end_ms, pools, *, fee_bps, capital, min_n, draws, warmup=None,
                     confirm=0, partial_quarters=False, require_exact_marks=False, alpha_rebalances=None):
    """Deterministic block list: generators as given, newest window first, pools sorted."""
    factory = FACTORY
    if alpha_rebalances is not None:
        periods = tuple(alpha_rebalances)
        if not periods or any(type(period) is not int or period < 1 for period in periods) or len(set(periods)) != len(periods):
            raise ValueError("block_alpha_rebalances")
        factory = dict(FACTORY, rebalances=sorted(periods))
    windows, left_out = block_windows(start_ms, end_ms, partial_quarters)
    if not windows:
        raise ValueError("block_no_whole_quarter_in_range" if left_out else "block_window_empty_after_hour_floor")
    windows, pools, _ = B.canonical_jobs(windows, pools, min_n)
    blocks = []
    for g in dict.fromkeys(generators):
        xs = g == "xs_grid"
        cells = [list(c) for c in V.default_grid()] if xs else [a.expr for a in expressions(g)]
        hours = warmup if warmup is not None else L.full_grid_geometry(V.default_grid(), 744)[0] if xs else 744
        for w in sorted(windows, reverse=True):
            for pool in sorted(pools):
                spec = dict(generator=g, window=[B._iso(w[0]), B._iso(w[1])], pool=list(pool), fee_bps=float(fee_bps),
                            capital=float(capital), min_n=int(min_n), warmup_hours=int(hours),
                            draws=dict(draws=int(draws), confirm=int(confirm or 0), seed=SEED, alpha=ALPHA,
                                       early_not="ONLY_WHEN_NO_DRAW_CAN_BE_UNKNOWN"),
                            execution_model=V.EXECUTION_MODEL,
                            params=dict({} if xs else factory, coordinates_sha256=_sha(cells)),
                            schemas=dict(runner=SCHEMA, tool=TOOL_SCHEMA["xs_grid" if xs else "alpha"]))
                if require_exact_marks:
                    spec["funding_mark_source"] = EXACT_FUNDING_MARKS
                blocks.append(dict(block_id=_sha(spec), spec=spec))
    return blocks



def rolling_closed_blocks(blocks, start, end):
    """One explicitly rolling scientific window per generator/cohort, across quarters."""
    selected = {}
    for block in blocks:
        spec = dict(block['spec'])
        key = (spec['generator'], tuple(spec['pool']))
        if key not in selected:
            spec['window'] = [B._iso(P.clock(start)), B._iso(P.clock(end))]
            selected[key] = dict(spec=spec, block_id=_sha(spec))
    return list(selected.values())


def read_log_bytes(path):
    try:
        with Path(path).open("rb") as fh:
            fcntl.flock(fh, fcntl.LOCK_SH)
            return fh.read()
    except FileNotFoundError:
        return b""


def decode_log(raw, path):
    if raw and not raw.endswith(b"\n"):
        raise ValueError("block_state_torn_line:" + Path(path).name)
    return [json.loads(line) for line in raw.splitlines()]


def read_jsonl(path):
    return decode_log(read_log_bytes(path), path)


def append(path, rows):
    """Whole lines under an exclusive lock; earlier lines are never rewritten."""
    with open(path, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write("".join(P.canonical(r).decode() + "\n" for r in rows))
        fh.flush()
        os.fsync(fh.fileno())


def fee_binding(state, pin, spec, *, at=None):
    """Validate the immutable Host quote binding without changing old attempts."""
    try:
        if type(pin) is not str or re.fullmatch('[a-f0-9]{64}',pin) is None:
            raise ValueError('pin')
        path=state/'fee-bindings'/(pin+'.json')
        if path.is_symlink() or path.resolve()!=path or not path.is_file() or not 0<path.stat().st_size<=100000:
            raise ValueError('source')
        raw=path.read_bytes()
        if P.digest(raw)!=pin:raise ValueError('digest')
        binding=json.loads(raw);quote=binding['quote']
        if binding['schema']!='QF_RESEARCH_FEE_BINDING_V1' or quote['state']!='QUOTE_BRIDGE':raise ValueError('schema')
        pool=spec['pool']
        if (type(pool) is not list or not pool or any(type(symbol) is not str or not symbol.endswith('USDT') for symbol in pool)
                or set(quote['pairs'])!={symbol[:-4]+'/USDT:USDT' for symbol in pool}
                or quote['actual_costs']!='UNKNOWN' or type(quote['transport_sha256']) is not str
                or re.fullmatch('[a-f0-9]{64}',quote['transport_sha256']) is None):
            raise ValueError('scope')
        source=base64.b64decode(quote['source_base64'],validate=True)
        if len(source)!=quote['source_bytes'] or P.digest(source)!=quote['source_sha256']:
            raise ValueError('source_digest')
        doc=json.loads(source);rates={}
        for row in doc['original_sources']:
            body=base64.b64decode(row['body_base64'],validate=True)
            if P.digest(body)!=row['sha256'] or len(body)!=row['bytes'] or row.get('http_status',200)!=200 or row['endpoint']!='/fapi/v1/commissionRate':
                raise ValueError('source_row')
            value=json.loads(body);symbol=value['symbol'];rate=Decimal(value['takerCommissionRate'])
            if symbol in rates or not rate.is_finite() or rate<0:raise ValueError('source_rate')
            rates[symbol]=rate
        selected=[rates[symbol] for symbol in pool]
        if (Decimal(quote['base_fee_bps'])!=max(selected)*Decimal(10000)
                or Decimal(str(spec['fee_bps']))!=Decimal(quote['base_fee_bps'])):raise ValueError('fee')
        if at is not None:
            start=datetime.fromisoformat(quote['as_of']);end=datetime.fromisoformat(doc['valid_until'].replace('Z','+00:00'))
            if (start.tzinfo is None or end.tzinfo is None or at.tzinfo is None or not start<=at<end):raise ValueError('expired')
        return binding
    except (ValueError,KeyError,TypeError,AttributeError,InvalidOperation,OSError) as error:
        raise ValueError('block_fee_binding_invalid:'+str(error)) from error


def fee_host_state(state, host_path, lane, child, pin, pid):
    """Preserve the original Host's durable RUNNING record before using a quote."""
    try:
        if lane not in ('coarse_blocks','coarse_closed_blocks') or re.fullmatch('qf-coarse-[a-f0-9]{32}',child) is None:
            raise ValueError('identity')
        path=Path(host_path)
        if not path.is_absolute() or path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=1000000:
            raise ValueError('source')
        raw=path.read_bytes();host=json.loads(raw);record=host['pit_archive'][lane]
        if (record['status']!='RUNNING' or record['pid']!=pid or record['child_identity']!=child
                or record['research_fee_binding_sha256']!=pin):raise ValueError('record')
        directory=state/'fee-host-states';directory.mkdir(mode=0o700,parents=True,exist_ok=True)
        if directory.is_symlink() or directory.resolve()!=directory:raise ValueError('directory')
        digest=P.digest(raw);destination=directory/(digest+'.json')
        try:
            with destination.open('xb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
        except FileExistsError:
            if destination.is_symlink() or destination.read_bytes()!=raw:raise ValueError('conflict')
        return digest
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as error:
        raise ValueError('block_fee_host_state_invalid:'+str(error)) from error


def validate_fee_host_state(state, digest, pin, pid):
    try:
        if type(digest)is not str or re.fullmatch('[a-f0-9]{64}',digest) is None:raise ValueError('digest')
        path=state/'fee-host-states'/(digest+'.json')
        if path.is_symlink() or path.resolve()!=path or not path.is_file():raise ValueError('source')
        raw=path.read_bytes()
        if P.digest(raw)!=digest:raise ValueError('digest')
        pit=json.loads(raw)['pit_archive']
        matches=[pit.get(lane,{}) for lane in ('coarse_blocks','coarse_closed_blocks')]
        if sum(record.get('status')=='RUNNING' and record.get('pid')==pid
               and record.get('research_fee_binding_sha256')==pin
               and type(record.get('child_identity')) is str
               and re.fullmatch('qf-coarse-[a-f0-9]{32}',record['child_identity']) is not None
               for record in matches)!=1:raise ValueError('record')
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as error:
        raise ValueError('block_fee_host_state_invalid:'+str(error)) from error


def start_attempt(state, block, index, reserved, fee_binding_sha256=None, fee_host_state_sha256=None):
    """The caller holds the existing state lock; a missing terminal is never silent."""
    path = state / PENDING_ATTEMPT
    if path.exists():
        raise ValueError("block_pending_requires_recovery")
    raw = read_log_bytes(state / "blocks.jsonl")
    decode_log(raw, state / "blocks.jsonl")
    value = dict(schema=SCHEMA + "_ATTEMPT", **block, input_fingerprint=inputs_of(index, block["spec"], reserved)[0],
                 started_utc=_utc(), pid=os.getpid(), log_prefix_bytes=len(raw), log_prefix_sha256=P.digest(raw))
    if fee_binding_sha256 is not None:
        verified_at=datetime.now(timezone.utc)
        fee_binding(state,fee_binding_sha256,block['spec'],at=verified_at)
        validate_fee_host_state(state,fee_host_state_sha256,fee_binding_sha256,value['pid'])
        value['fee_binding_sha256']=fee_binding_sha256
        value['fee_host_state_sha256']=fee_host_state_sha256
        value['fee_validated_at']=verified_at.isoformat()
    value["attempt_id"] = _sha(value)
    P.atomic(path, value)
    return value


def pending_attempt(state, raw):
    """Validate the original key and prefix, including commit-before-cleanup recovery."""
    path = state / PENDING_ATTEMPT
    if not path.exists():
        return None, []
    try:
        value = json.loads(path.read_bytes())
        fields = {"schema", "block_id", "spec", "input_fingerprint", "started_utc", "pid",
                  "log_prefix_bytes", "log_prefix_sha256", "attempt_id"}
        if (type(value) is not dict or set(value) not in (fields,fields|{'fee_binding_sha256','fee_host_state_sha256'},
                fields|{'fee_binding_sha256','fee_host_state_sha256','fee_validated_at'}) or value["schema"] != SCHEMA + "_ATTEMPT"
                or type(value["spec"]) is not dict or value["block_id"] != _sha(value["spec"])
                or value["attempt_id"] != _sha({k: v for k, v in value.items() if k != "attempt_id"})
                or type(value["pid"]) is not int or value["pid"] <= 0
                or type(value["log_prefix_bytes"]) is not int or not 0 <= value["log_prefix_bytes"] <= len(raw)):
            raise ValueError("identity")
        if 'fee_binding_sha256' in value:
            fee_binding(state,value['fee_binding_sha256'],value['spec'])
            validate_fee_host_state(state,value['fee_host_state_sha256'],value['fee_binding_sha256'],value['pid'])
        start = datetime.fromisoformat(value["started_utc"].replace("Z", "+00:00"))
        if start.tzinfo is None:
            raise ValueError("clock")
        if 'fee_validated_at' in value:
            verified=datetime.fromisoformat(value['fee_validated_at'].replace('Z','+00:00'))
            if verified.tzinfo is None or verified<start:raise ValueError('fee_clock')
            fee_binding(state,value['fee_binding_sha256'],value['spec'],at=verified)
        prefix, tail = raw[:value["log_prefix_bytes"]], raw[value["log_prefix_bytes"]:]
        if P.digest(prefix) != value["log_prefix_sha256"]:
            raise ValueError("prefix")
        prior = decode_log(prefix, path)
        selected = family_results(prior).get(family_test_id(value["spec"]))
        if selected is not None and selected["status"] == "DONE":
            raise ValueError("completed_family")
        rows = decode_log(tail, path)
        meta = {k: v for k, v in value.items() if k != "spec"}
        if rows and (len(rows) != 1 or rows[0].get("attempt_start") != meta
                     or rows[0].get("block_id") != value["block_id"] or rows[0].get("spec") != value["spec"]):
            raise ValueError("terminal")
        if rows:
            bound_receipt_bytes(state, rows[0])
        return value, rows
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("block_pending_invalid:" + str(error)) from error


def finish_attempt(state, value):
    pending, rows = pending_attempt(state, read_log_bytes(state / "blocks.jsonl"))
    if pending != value or len(rows) != 1:
        raise ValueError("block_pending_terminal_missing")
    (state / PENDING_ATTEMPT).unlink()


def recover_attempt(state, lines):
    value, rows = pending_attempt(state, read_log_bytes(state / "blocks.jsonl"))
    if value is None:
        return lines
    if not rows:
        # Process clocks cannot be subtracted across processes. Do not invent a p,
        # a scientific failure, elapsed CPU, or an end time for the interrupted work.
        attempt = (value["input_fingerprint"], "ERROR", None, "INTERRUPTED",
                   dict(tool=dict(status="INTERRUPTED", process_cpu_seconds="UNKNOWN")))
        staged_hash = preserve_uncommitted_receipt(state, value)
        line, _ = commit(state, {k: value[k] for k in ("block_id", "spec")}, attempt, None, lines,
                         attempt_start=value, uncommitted_receipt_sha256=staged_hash)
        lines = lines + [line]
    else:
        list_survivors(state)         # finish both append-only history and current handoff
    finish_attempt(state, value)
    return lines


def latest_of(lines):
    return {line["block_id"]: line for line in lines}


def family_test_id(spec):
    return _sha({name: value for name, value in spec.items() if name != "draws"})


def screened(line):
    return line["status"] == "DONE" or line["wait_reason"] == "VERDICT_UNKNOWN"


def select_family_result(selected, line):
    key = family_test_id(line["spec"])
    previous = selected.get(key)
    if previous is not None and screened(previous) and (
        previous["status"] == "DONE" or previous["block_id"] != line["block_id"] or not screened(line)
    ):
        return False
    selected[key] = line
    return True


def family_results(lines):
    """Keep the first screened plan, including its later evidence under the same attempt identity."""
    selected = {}
    for line in lines:
        select_family_result(selected, line)
    return selected


def manifest_index(root):
    state = P.load_manifest(root)
    tasks, kline_archives = {}, {}
    for key, t in state["tasks"].items():
        if t["kind"] in P.KINDS:
            tasks.setdefault(t["symbol"], []).append(
                (key, t["kind"], t["start_ms"], t["end_ms"], t["state"], (t.get("selected") or {}).get("sha256")))
            if t["kind"] == "klines" and t["state"] == "ACQUIRED":
                kline_archives[key] = ((t.get("originals") or {}).get("archive") or {}).get("sha256")
    return dict(symbols=set(state["symbols"]), tasks=tasks, kline_archives=kline_archives)


def inputs_of(index, spec, reserved):
    """(fingerprint, WAIT reason or None, detail) from the manifest snapshot; no archive is read."""
    if 'derived_closed_day' in spec:
        import closed_day_source as closed
        ref = spec['derived_closed_day']
        doc = closed.resolve(ref, index['derived_root'], index['derived_runtime'], index['derived_state'], source_path=index.get('derived_source_path'))
        if (index.get('exact_settlement_index_sha256') != P.digest(closed.exact_index(doc))
                or spec['pool'] != doc['symbols']):
            raise ValueError('closed_day_plan_binding')
        lo = P.clock(spec['window'][0]) - spec['warmup_hours'] * HOUR
        hi = P.clock(spec['window'][1])
        if lo != P.clock(doc['start'] + 'T00:00:00Z') or hi > P.clock(doc['end'] + 'T00:00:00Z'):
            raise ValueError('closed_day_plan_window')
        fingerprint = dict(source=ref, cutoff=hi, reserved=sorted(reserved or ()),
                           exact_settlement_index_sha256=index['exact_settlement_index_sha256'])
        return _sha(fingerprint), None, dict(missing=[], tasks_not_final=0)

    lo, hi = P.clock(spec["window"][0]) - spec["warmup_hours"] * HOUR, P.clock(spec["window"][1])
    rows, open_tasks = [], 0
    extra_options = kline_extra_options(spec["generator"])
    read_archive = extra_options.get("extras") or extra_options.get("extra_columns") == L.ACTIVITY_COLUMNS
    missing_archives = []
    for sym in spec["pool"]:
        for key, kind, a, b, state, sha in index["tasks"].get(sym, ()):
            pad = 2 * DAY if kind == "fundingRate" else 0
            if a < hi + pad and b > lo - pad:
                row = [key, state, sha]
                if read_archive and kind == "klines" and state == "ACQUIRED":
                    archive = index["kline_archives"].get(key)
                    row.append(archive)
                    if archive is None:
                        missing_archives.append(key)
                rows.append(row)
                open_tasks += state not in ("ACQUIRED", "MISSING") and a < hi and b > lo
    absent = sorted(set(spec["pool"]) - index["symbols"])
    reason = ("POOL_BELOW_MIN_N" if len(spec["pool"]) < max(spec["min_n"], 2) else
              "SYMBOLS" if absent else "UNCOVERED" if open_tasks else "KLINE_EXTRAS" if missing_archives else None)
    fingerprint = dict(tasks=sorted(rows), absent=absent, reserved=sorted(reserved or ()))
    if "exact_settlement_index_sha256" in index:
        fingerprint["exact_settlement_index_sha256"] = index["exact_settlement_index_sha256"]
    return (_sha(fingerprint), reason,
            dict(missing=absent, tasks_not_final=open_tasks,
                 **({"missing_kline_archives": sorted(missing_archives)} if missing_archives else {})))


def two_stage(spec, once, *, stage_evidence=None):
    """once(draws, seed) -> tool output. A first-stage BEATS is drawn again with the confirm count and a fresh
    seed; the second output stands. Returns (output, its family, the first stage or None)."""
    d = spec["draws"]
    out = once(d["draws"], SEED)
    fam = out["families"][0]
    if not (fam["status"] == "SCREENED" and fam.get("verdict") == "BEATS" and d["confirm"] > d["draws"]):
        return out, fam, None
    first = dict(draws=d["draws"], seed=SEED, verdict="BEATS", p=fam["p"])
    if stage_evidence is not None:
        stage_evidence["first_stage_coordinate_appearances"] = coordinate_appearances(out)
    out = once(d["confirm"], SEED + 1)
    return out, out["families"][0], first


def run_xs(root, spec, reserved, workers, *, exact_settlements=None, stage_evidence=None):
    out, fam, first = two_stage(spec, lambda draws, seed: B.batch(
        root, windows=[tuple(P.clock(x) for x in spec["window"])], pools=[spec["pool"]], reserved=reserved,
        warmup=spec["warmup_hours"], draws=draws, seed=seed, fee_bps=spec["fee_bps"], capital=spec["capital"],
        min_n=spec["min_n"], alpha=ALPHA, workers=workers, exact_settlements=exact_settlements),
        stage_evidence=stage_evidence)
    best = fam.get("best")
    return dict(tool=out, first_stage=first, tool_status=fam["status"], verdict=fam["verdict"], p=fam["p"],
                p_exact=fam.get("p_exact"), incomplete_null=fam.get("incomplete_null"),
                coordinates=out["counts"]["coordinates"], effective_ids=out["net_new_ids"],   # seen=(): all effective
                clusters=out["counts"]["batch_window_clusters"],
                best=best and dict(cell=[best[k] for k in ("kind", "lookback", "skip", "rebalance", "quantile")],
                                   question_id=best["question_id"], net_usdt=best["net_usdt"]))


def run_alpha(root, spec, reserved, *, exact_settlements=None, stage_evidence=None, derived_runtime=None, derived_state=None):
    """Load and evaluate one template family or one pinned grammar page using the same factory."""
    params = spec["params"]
    warmup, planned = spec["warmup_hours"], expressions(spec["generator"])
    if spec["generator"].startswith("grammar:") and _sha([a.expr for a in planned]) != params["coordinates_sha256"]:
        raise ValueError("block_grammar_shard_coordinates_changed")
    ready, waiting = A.warmup_split(planned, warmup)
    extra_options = kline_extra_options(spec["generator"])
    loader = L.load
    if 'derived_closed_day' in spec:
        import closed_day_source as closed
        doc = closed.resolve(spec['derived_closed_day'], root, derived_runtime, derived_state)
        loader = lambda _root, **kw: closed.load(doc, derived_runtime, **kw)
    ms, opn, close, qvol, funding, cost_known, report, *extra = loader(
        root, start=B._iso(P.clock(spec["window"][0]) - warmup * HOUR), end=spec["window"][1], symbols=spec["pool"],
        reserved=reserved, exact_settlements=exact_settlements, **extra_options)
    load = A._clean({k: v for k, v in report.items() if k != "uncovered"})    # the task list can be long
    load["uncovered_count"] = len(report["uncovered"])
    base = dict(load=load, window=spec["window"], expressions_planned=len(planned), wait_warmup=waiting)
    missing = sorted(set(spec["pool"]) - set(report["kept"]))
    if missing or opn.shape[0] < warmup + 2 or not ready:
        status = "WAIT_SYMBOLS" if missing else "WAIT_WARMUP"
        return dict(tool=dict(base, status=status, missing=missing), tool_status=status)
    out, fam, first = two_stage(spec, lambda draws, seed: A.factory(
        ms, opn, close, qvol, funding, ready, start=warmup, end=opn.shape[0] - 1, cost_known=cost_known,
        rebalances=tuple(params["rebalances"]), q=params["quantile"], rho_max=params["rho_max"],
        min_n=spec["min_n"], capital=spec["capital"], fee_bps=spec["fee_bps"], draws=draws, seed=seed, alpha=ALPHA,
        verified_settlement_marks=L.settlement_marks_verified(report), window=spec["window"], pool=report["kept"],
        extras=extra[0] if extra_options else None, attempt=dict(warmup_hours=warmup, load_sha256=_sha(load))),
        stage_evidence=stage_evidence)
    ids = out["effective_ids"]
    best = fam.get("best")
    return dict(tool=dict(base, **out), first_stage=first, tool_status=fam["status"], verdict=fam["verdict"],
                p=fam["p"] if fam["p"] is not None else fam.get("p_low"),
                p_exact=fam["p"] is not None and not fam.get("p_upper_bound"),
                incomplete_null=fam.get("incomplete_null"),
                coordinates=out["counts"]["coordinates"], effective_ids=ids,
                clusters=len({r["expr"] for r in out["rows"] if r["id"] in set(ids)}),
                best=best and dict(expr=best["expr"], rebalance=best["rebalance"], quantile=params["quantile"],
                                   question_id=best["id"], net_usdt=best["net_usdt"]))


def run_block(root, spec, index, reserved, workers=1):
    """One attempt, read-only: (fingerprint, status, wait_reason, error, result)."""
    fp, reason, detail = inputs_of(index, spec, reserved)
    if reason:
        return fp, "WAIT", reason, None, dict(tool=dict(detail, status="WAIT_" + reason))
    stage_evidence = {}
    try:
        xs = spec["generator"] == "xs_grid"
        exact = index.get("exact_settlements")
        if (exact is not None) != (spec.get("funding_mark_source") == EXACT_FUNDING_MARKS):
            raise ValueError("block_exact_funding_basis_mismatch")
        stage_options = dict(exact_settlements=exact, stage_evidence=stage_evidence)
        if 'derived_closed_day' in spec:
            stage_options['derived_runtime'] = index['derived_runtime']
            stage_options['derived_state'] = index['derived_state']
        res = (run_xs(root, spec, reserved, workers, **stage_options) if xs else
               run_alpha(root, spec, reserved, **stage_options))
        res.update(stage_evidence)
        if res["tool_status"] in WAITS:
            return fp, "WAIT", WAITS[res["tool_status"]], None, res
        if res["tool_status"] != "SCREENED" or res["tool"].get("schema") != spec["schemas"]["tool"]:
            raise ValueError("block_tool_contract:%s:%s" % (res["tool_status"], res["tool"].get("schema")))
        if res["verdict"] == "UNKNOWN":
            fp = _null_result_fingerprint(fp)
            bound = res.get("incomplete_null")
            if not bound or bound["alpha"] != ALPHA or not bound["excludes_promotion"]:
                return fp, "WAIT", "VERDICT_UNKNOWN", None, res
            if res["effective_ids"] or res["p"] is not None:
                raise ValueError("block_incomplete_null_conflicts_with_effective_test")
            res["decision_reason"] = "NULL_LOWER_BOUND_EXCLUDES_PROMOTION"
        return fp, "DONE", None, None, res
    except Exception as e:                                   # the attempt is recorded and the runner goes on
        text = (type(e).__name__ + ":" + str(e))[:2000]
        if kline_extra_options(spec["generator"]) and isinstance(e, ValueError) and str(e).startswith(
            ("panel_extras_values:", "panel_extras_contract:", "panel_extras_missing:")
        ):
            return fp, "WAIT", "KLINE_EXTRAS", None, dict(tool=dict(status="WAIT_KLINE_EXTRAS", detail=text), **stage_evidence)
        if isinstance(e, ValueError) and str(e).startswith("panel_reserved_window"):
            return fp, "WAIT", "RESERVED_WINDOW", None, dict(tool=dict(status="WAIT_RESERVED_WINDOW", detail=text), **stage_evidence)
        return fp, "ERROR", None, text, dict(tool=dict(status="ERROR", detail=text), **stage_evidence)


def by_survivors(results):
    """Return surviving attempt IDs and m. An incomplete family enters m with no p-value."""
    tested = [x for x in results.values() if screened(x)]
    return {tested[i]["block_id"] for i in B.bh([x["p"] for x in tested], ALPHA, "by")}, len(tested)


def survivor_row(latest, b, m):
    x = latest[b]
    return dict(x["best"], block_id=b, family=x["spec"]["generator"], p=x["p"], window=x["spec"]["window"],
                pool=x["spec"]["pool"], receipt_sha256=x["receipt_sha256"], by=dict(alpha=ALPHA, m=m))


def handoff_of(state, *, raw=None):
    """The current hand-off recomputed from blocks.jsonl as it is on disk."""
    path = state / "blocks.jsonl"
    if raw is None:
        raw = read_log_bytes(path)
    lines = decode_log(raw, path)
    results = family_results(lines)
    selected = {row["block_id"]: row for row in results.values()}
    inside, m = by_survivors(results)
    return dict(schema=SCHEMA + "_HANDOFF", **B.SCOPE, blocks_sha256=P.digest(raw), m=m, alpha=ALPHA,
                method="benjamini_yekutieli", current=[survivor_row(selected, b, m) for b in sorted(inside)])


def write_handoff(state):
    out = handoff_of(state)
    P.atomic(state / "handoff.json", out)
    return out


def current_handoff(state, *, raw=None):
    """Fine screening receives the same verified bytes and their bound receipts."""
    state = Path(state)
    try:
        snapshot = json.loads((state / "handoff.json").read_bytes())
    except FileNotFoundError as error:
        raise ValueError("block_handoff_missing") from error
    if snapshot != handoff_of(state, raw=raw):
        raise ValueError("block_handoff_stale")
    for row in snapshot["current"]:
        receipt = json.loads(bound_receipt_bytes(state, row))
        if (receipt["block_id"] != row["block_id"] or receipt["status"] != "DONE"
                or row["question_id"] not in receipt["effective_ids"]):
            raise ValueError("block_handoff_receipt_binding")
    return snapshot


def first_by_listings(raw, wanted=None):
    """Replay the earliest qualifying prefix for requested blocks, or all blocks during verification."""
    if wanted is not None and not wanted:
        return {}
    digest = hashlib.sha256()
    size = 0
    selected = {}
    first = {}
    eligible = {}
    for segment in io.BytesIO(raw):
        digest.update(segment)
        size += len(segment)
        line = json.loads(segment)
        if not select_family_result(selected, line) or not screened(line):
            continue
        # Adding a p above alpha (or None) cannot make an earlier p first enter BY:
        # ranks below alpha stay fixed, while the denominator can only increase.
        if line["p"] is None or line["p"] > ALPHA:
            continue
        block = line["block_id"]
        if wanted is None or block in wanted:
            eligible[block] = line
        if not eligible:
            continue
        inside, count = by_survivors(selected)
        accepted = inside.intersection(eligible)
        if not accepted:
            continue
        prefix = dict(bytes=size, sha256=digest.hexdigest())
        for block in accepted:
            first[block] = survivor_row(eligible, block, count), prefix, line.get("finished_utc")
            del eligible[block]
        if wanted is not None and first.keys() == wanted:
            break
    return first


def bound_first_listing(row, replayed):
    if "listed_prefix" not in row:      # older rows did not pin their prefix
        return None
    original = {k: v for k, v in row.items() if k not in {"listed_prefix", "listed_utc"}}
    listing = replayed.get(row["block_id"])
    if listing is None or P.canonical(listing[:2]) != P.canonical((original, row["listed_prefix"])):
        raise ValueError("prefix_or_first_membership")
    return dict(listing[1], m=listing[0]["by"]["m"])

def list_survivors(state):
    """History: append the blocks inside the current BY set not listed yet (never removed); then rewrite the
    current hand-off. Returns the number appended."""
    # Called inside the runner lease after the terminal line is durable. Reuse
    # exactly those bytes for the listing and the current projection. This is a
    # coarse BY observation; the fine worker has not claimed anything here.
    raw = read_log_bytes(state / "blocks.jsonl")
    snapshot = handoff_of(state, raw=raw)
    listed = {row["block_id"] for row in read_jsonl(state / "survivors.jsonl")}
    prefix = dict(bytes=len(raw), sha256=snapshot["blocks_sha256"])
    new = [dict(row, listed_utc=_utc(), listed_prefix=prefix)
           for row in snapshot["current"] if row["block_id"] not in listed]
    if new:
        append(state / "survivors.jsonl", new)
    P.atomic(state / "handoff.json", snapshot)
    return len(new)


def receipt_name(row):
    block_id = row["block_id"]
    if row.get("attempt_outcome") == "INTERRUPTED":
        return block_id + "." + row["attempt_start"]["attempt_id"] + ".interrupted.json"
    return block_id + ".json"


def uncommitted_receipt_path(state, block_id, attempt):
    attempt_id = attempt["attempt_id"]
    if not all(re.fullmatch(r"[0-9a-f]{64}", value) for value in (block_id, attempt_id)):
        raise ValueError("RECEIPT_UNCOMMITTED_IDENTITY:" + block_id)
    return state / "receipts" / f"{block_id}.{attempt_id}.uncommitted.json"


def read_staged_receipt(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("RECEIPT_UNCOMMITTED_FILE_TYPE:" + path.name)
    raw = path.read_bytes()
    value = json.loads(raw)
    if type(value) is not dict:
        raise ValueError("RECEIPT_UNCOMMITTED_SCHEMA:" + path.name)
    return raw, value


def check_staged_identity(value, block_id, spec, attempt):
    if (value.get("schema") != SCHEMA + "_RECEIPT" or value.get("block_id") != block_id
            or value.get("spec") != spec or value.get("attempt_start") != attempt
            or value.get("error") == "INTERRUPTED"):
        raise ValueError("RECEIPT_UNCOMMITTED_IDENTITY:" + block_id)


def preserve_uncommitted_receipt(state, pending):
    """Preserve a staged result before retry can replace the rolling receipt."""
    block_id, spec = pending["block_id"], pending["spec"]
    attempt = {k: v for k, v in pending.items() if k != "spec"}
    saved = uncommitted_receipt_path(state, block_id, attempt)
    rolling = state / "receipts" / f"{block_id}.json"
    try:
        raw, value = read_staged_receipt(rolling)
    except FileNotFoundError:
        raw, value = None, {}
    staged_attempt = value.get("attempt_start")
    if staged_attempt != attempt:
        if isinstance(staged_attempt, dict) and staged_attempt.get("attempt_id") == attempt["attempt_id"]:
            raise ValueError("RECEIPT_UNCOMMITTED_IDENTITY:" + block_id)
        raw = None
    try:
        saved_raw, saved_value = read_staged_receipt(saved)
    except FileNotFoundError:
        if raw is None:
            return None
        check_staged_identity(value, block_id, spec, attempt)
        if P.canonical(value) + b"\n" != raw:
            raise ValueError("RECEIPT_UNCOMMITTED_NONCANONICAL:" + block_id)
        P.atomic(saved, value)
        return P.digest(raw)
    check_staged_identity(saved_value, block_id, spec, attempt)
    if raw != saved_raw:
        raise ValueError("RECEIPT_UNCOMMITTED_CHANGED:" + block_id)
    P.sync_directory(saved.parent)
    return P.digest(saved_raw)


def bound_receipt_bytes(state, row):
    block_id = row["block_id"]
    try:
        raw = (state / "receipts" / receipt_name(row)).read_bytes()
    except FileNotFoundError as error:
        raise ValueError("RECEIPT_MISSING:" + block_id) from error
    if P.digest(raw) != row["receipt_sha256"]:
        raise ValueError("RECEIPT_SHA256_MISMATCH:" + block_id)
    if "attempt_start" in row:
        value = json.loads(raw)
        attempt = row["attempt_start"]
        if value.get("attempt_start") != attempt:
            raise ValueError("RECEIPT_ATTEMPT_MISMATCH:" + block_id)
        staged_hash = row.get("uncommitted_receipt_sha256")
        if value.get("uncommitted_receipt_sha256") != staged_hash:
            raise ValueError("RECEIPT_UNCOMMITTED_BINDING:" + block_id)
        if staged_hash is not None:
            if row.get("attempt_outcome") != "INTERRUPTED":
                raise ValueError("RECEIPT_UNCOMMITTED_BINDING:" + block_id)
            path = uncommitted_receipt_path(state, block_id, attempt)
            try:
                staged_raw, staged = read_staged_receipt(path)
            except FileNotFoundError as error:
                raise ValueError("RECEIPT_UNCOMMITTED_MISSING:" + block_id) from error
            except json.JSONDecodeError as error:
                raise ValueError("RECEIPT_UNCOMMITTED_BINDING:" + block_id) from error
            if P.digest(staged_raw) != staged_hash:
                raise ValueError("RECEIPT_UNCOMMITTED_BINDING:" + block_id)
            check_staged_identity(staged, block_id, row["spec"], attempt)
    return raw


def credited_ids(state, lines):
    """Read net-new owners from bound DONE receipts before allowing another credit."""
    out = {}
    for b, x in latest_of(lines).items():
        if x["status"] == "DONE":
            for q in json.loads(bound_receipt_bytes(state, x))["net_new_ids"]:
                out.setdefault(q, b)
    return out


def coordinate_appearances(out):
    """Count terminal tool rows, including repeated questions. Never distribute an unobserved attempt."""
    by_family, unscored, negative, redundant = {}, Counter(), Counter(), Counter()
    summary = dict(coverage="UNKNOWN", by_family=by_family, unscored_by_family=unscored,
                   scored_negative_by_family=negative, redundant_by_family=redundant)
    if out.get("schema") == TOOL_SCHEMA["alpha"]:       # templates and grammar pages share factory rows
        groups, key = [out], "family"
    elif out.get("schema") == TOOL_SCHEMA["xs_grid"]:
        groups, key = out.get("families"), "kind"
    else:
        return summary
    if not isinstance(groups, list) or not groups:
        return summary
    observed, complete, listed = 0, True, False
    for group in groups:
        rows = group.get("rows") if isinstance(group, dict) else None
        if not isinstance(rows, list):
            complete = False
            continue
        listed = True
        for row in rows:
            family = row.get(key) if isinstance(row, dict) else None
            if not isinstance(family, str) or not family:
                complete = False
                continue
            status = row.get("status")
            if not isinstance(status, str) or not status:
                status, complete = "UNKNOWN", False
            observed += 1
            by_family.setdefault(family, Counter())[status] += 1
            net = A._clean(row.get("net_usdt"))
            if type(net) not in (int, float):
                unscored[family] += 1
            elif net < 0:
                negative[family] += 1
            if row.get("redundancy") == "REDUNDANT":
                redundant[family] += 1
    counts = out.get("counts")
    declared = counts.get("coordinates") if isinstance(counts, dict) else None
    if listed:
        summary["coverage"] = "COMPLETE" if complete and type(declared) is int and declared == observed else "PARTIAL"
    return summary


def commit(state, block, attempt, wall, lines, credited=None, *, cpu_seconds=None, attempt_start=None,
           uncommitted_receipt_sha256=None):
    """ids -> receipt -> line -> survivors -> handoff, in that order; returns (line, survivors appended).
    credited ({id: block_id}, see credited_ids) is updated in place when given."""
    fp, status, reason, error, res = attempt
    counts = dict.fromkeys(COUNTS, 0)
    line = dict(block, status=status, wait_reason=reason, error=error, input_fingerprint=fp, p=None, p_exact=None,
                best=None, verdict="UNKNOWN" if reason == "VERDICT_UNKNOWN" else None)
    receipt = dict(schema=SCHEMA + "_RECEIPT", **B.SCOPE, block_id=block["block_id"], spec=block["spec"],
                   status=status, wait_reason=reason, error=error, input_fingerprint=fp,
                   first_stage=A._clean(res.get("first_stage")), output=A._clean(res["tool"]))
    summary = line["coordinate_appearances"] = coordinate_appearances(receipt["output"])
    if "first_stage_coordinate_appearances" in res:
        first = line["first_stage_coordinate_appearances"] = res["first_stage_coordinate_appearances"]
        summary["first_stage_coverage"] = first["coverage"]
    elif receipt["first_stage"] is not None:
        summary["first_stage_coverage"] = "UNKNOWN"
    if attempt_start is not None:
        line["attempt_start"] = receipt["attempt_start"] = {k: v for k, v in attempt_start.items() if k != "spec"}
    if "decision_reason" in res:
        line["decision_reason"] = receipt["decision_reason"] = res["decision_reason"]
    if status == "DONE":
        ids = receipt["effective_ids"] = list(res["effective_ids"])
        credited = credited_ids(state, lines) if credited is None else credited
        B.commit_new(str(state / "ids.txt"), ids)                 # the record; credit is decided below
        fresh = receipt["net_new_ids"] = [q for q in dict.fromkeys(ids) if q not in credited]
        counts.update(coordinates=res["coordinates"], effective_tests=len(ids), net_new_effective=len(fresh),
                      independent_clusters=res["clusters"])
        line.update(A._clean({k: res[k] for k in ("verdict", "p", "p_exact", "best")}),
                    confirmed=res.get("first_stage") is not None)
    name = block["block_id"] + ".json"
    if error == "INTERRUPTED":
        # Keep the interruption receipt after the same block is retried, and
        # preserve any result receipt written just before the original crash.
        name = block["block_id"] + "." + attempt_start["attempt_id"] + ".interrupted.json"
        line.update(cpu_seconds=None, attempt_outcome="INTERRUPTED", process_clock_coverage="UNKNOWN")
        if uncommitted_receipt_sha256 is not None:
            line["uncommitted_receipt_sha256"] = receipt["uncommitted_receipt_sha256"] = uncommitted_receipt_sha256
    path = state / "receipts" / name
    P.atomic(path, receipt)
    line.update(counts=counts, receipt_sha256=P.digest(path.read_bytes()), wall_seconds=None if wall is None else round(wall, 3),
                finished_utc=_utc())
    if cpu_seconds is not None:
        line["cpu_seconds"] = cpu_seconds
    history = lines + [line]
    counts["survivors_fdr"] = int(block["block_id"] in by_survivors(family_results(history))[0])
    append(state / "blocks.jsonl", [line])
    if status == "DONE":
        credited.update(dict.fromkeys(fresh, block["block_id"]))
    return line, list_survivors(state)


def runnable(blocks, lines, index, reserved, max_error_retries):
    latest, errors = latest_of(lines), Counter(x["block_id"] for x in lines if x["status"] == "ERROR")
    selected = family_results(lines)
    out = []
    for b in blocks:
        original = selected.get(family_test_id(b["spec"]))
        if original is not None and screened(original):
            if original["status"] == "DONE":
                continue
            b = {name: original[name] for name in ("block_id", "spec")}
        last = latest.get(b["block_id"])
        if last is None or (last["status"] == "ERROR" and errors[b["block_id"]] <= max_error_retries):
            out.append(b)
        elif last["status"] == "WAIT":
            fp = inputs_of(index, b["spec"], reserved)[0]
            if last["wait_reason"] == "VERDICT_UNKNOWN":
                fp = _null_result_fingerprint(fp)
            if last["input_fingerprint"] != fp:
                out.append(b)
    return out


def allocation_pool(lines, generators, seed=None, steer="by_survivor"):
    """The frozen research_allocation_pool/v1 projection of blocks.jsonl (see the module docstring)."""
    results = family_results(lines)
    won = by_survivors(results)[0] if steer == "by_survivor" else {
        x["block_id"] for x in results.values() if x["verdict"] == "BEATS"}
    arms = []
    for g in sorted(generators):
        measured = [x for x in lines if allocation_arm(x["spec"]["generator"]) == g and x.get("cpu_seconds") is not None]
        interrupted = sum(allocation_arm(x["spec"]["generator"]) == g and x.get("attempt_outcome") == "INTERRUPTED" for x in lines)
        spent = sum(x["cpu_seconds"] for x in measured)
        done = sum(x["status"] == "DONE" and x["p"] is not None and allocation_arm(x["spec"]["generator"]) == g
                   and x.get("cpu_seconds") is not None for x in results.values())
        cost = spent / done if done and spent > 0 and not interrupted else None
        arms.append(dict(arm_id=g, source_refs=[], cpu_seconds_per_unit=cost,
                         cost_evidence_ref=f"blocks.jsonl:cpu_seconds_measured_attempts={len(measured)}"
                                           f"/completed_family_tests={done}" if cost is not None else None))
        if interrupted:
            arms[-1].update(cost_status="UNKNOWN_INTERRUPTED", cpu_unknown_attempts=interrupted)
    state = {"DONE": "COMPLETE", "WAIT": "PENDING", "ERROR": "INFRA_FAILED"}
    obs = [dict(unit_id=key, arm_id=allocation_arm(x["spec"]["generator"]), criterion_id=CRITERION[steer],
                state="PENDING" if x["verdict"] == "UNKNOWN" else state[x["status"]],
                survived=x["block_id"] in won, completed_at=x["finished_utc"],
                opportunity_count=x["counts"]["independent_clusters"],
                evidence_ref="receipts/%s#sha256=%s" % (receipt_name(x), x["receipt_sha256"]))
           for key, x in results.items() if allocation_arm(x["spec"]["generator"]) in generators]
    return dict(schema="research_allocation_pool/v1", criterion_id=CRITERION[steer], work_unit=WORK_UNIT,
                policy="cost_thompson", seed=len(obs) if seed is None else seed, arms=arms, observations=obs,
                as_of=max((x["finished_utc"] for x in lines), default="1970-01-01T00:00:00Z"))


def rank_families(lines, generators, seed=None, steer="by_survivor"):
    """(family order, posterior per family, rank_pool decision receipts)."""
    pool = allocation_pool(lines, generators, seed, steer)
    measured = RA.rank_pool(pool)
    cold = {row["arm_id"] for row in measured["blocked_arms"]}
    decisions, order = [measured], []
    if cold:                                                 # never completed: no cost yet, so pilot them first
        pilot = RA.rank_pool(dict(pool, policy="pilot", pilot_budget=dict(max_candidates=len(cold),
                                                                          max_scanned=len(cold))))
        decisions.insert(0, pilot)
        order = [row["arm_id"] for row in pilot["rankings"] if row["arm_id"] in cold]
    order += [row["arm_id"] for row in measured["rankings"]]
    rows = {row["arm_id"]: row for d in decisions for row in d["rankings"]}
    posterior = {g: dict(successes=rows[g]["successes"], failures=rows[g]["failures"],
                         mean=(1 + rows[g]["successes"]) / (2 + rows[g]["successes"] + rows[g]["failures"]),
                         cpu_seconds_per_unit=None if g in cold else rows[g]["cpu_seconds_per_unit"]) for g in order}
    return order, posterior, decisions


def interleave(queues, ranking, share, given=None, defer=None):
    """Project an order from actual prior attempts; unexecuted queue entries never persist as grants."""
    queues = {f: list(q) for f, q in queues.items() if q}
    given = Counter({f: (given or {}).get(f, 0) for f in queues})
    total, out = sum(given.values()), []
    while queues:
        live = [f for f in ranking if f in queues]
        if not out and defer in live and len(live) > 1:
            live = [f for f in live if f != defer]
        owed = [f for f in live if given[f] < share * (total + 1)]
        f = max(owed, key=lambda f: share * (total + 1) - given[f]) if owed else live[0]
        out.append(queues[f].pop(0))
        given[f] += 1
        total += 1
        if not queues[f]:
            del queues[f]
    return out


def attempted_families(lines, blocks):
    """Exploration opportunities, not wins; recover solely from actual original journal attempts."""
    contexts = {(allocation_arm(b["spec"]["generator"]), grammar_context(b["spec"])) for b in blocks}
    return Counter(arm for row in lines
                   if (arm := allocation_arm(row["spec"]["generator"]), grammar_context(row["spec"])) in contexts)


def plan(blocks, lines, index, reserved, a, *, generators=None, defer_wait=False):
    """(blocks to attempt, in order; the steering record for the summary), as of the start of the call."""
    if generators is None:
        generators = list(dict.fromkeys(allocation_arm(b["spec"]["generator"]) for b in blocks))
    order, posterior, decisions = rank_families(lines, generators, steer=a.steer_on)
    share = a.explore_floor if a.explore_floor is not None else 0.15 / len(generators)
    todo = runnable(blocks, lines, index, reserved, a.max_error_retries)
    deferred = None
    if defer_wait and lines and lines[-1]["status"] == "WAIT":
        held = allocation_arm(lines[-1]["spec"]["generator"])
        same_scope = any(allocation_arm(b["spec"]["generator"]) == held
                         and grammar_context(b["spec"]) == grammar_context(lines[-1]["spec"]) for b in todo)
        if same_scope and held in order and any(allocation_arm(b["spec"]["generator"]) != held for b in todo):
            order = [g for g in order if g != held] + [held]
            deferred = held
    given = attempted_families(lines, todo)
    queue = interleave({g: [b for b in todo if allocation_arm(b["spec"]["generator"]) == g] for g in generators},
                       order, share, given, deferred)
    return queue, dict(family_order=order, family_posteriors=posterior, explore_floor_share_per_family=share,
                       exploration_actual_attempts=dict(given),
                       exploration_basis="ORIGINAL_ATTEMPTS_FOR_CURRENT_RUNNABLE_SCIENTIFIC_SETTINGS",
                       **({"one_turn_wait_deferral": deferred} if deferred else {}),
                       steer_on=a.steer_on,
                       allocation=dict(module="core/producer/research_allocation.py", decisions=decisions))


def summary(a, state, blocks, lines, ran, listed, queue, steer, left, t0, stop, *, observed=None):
    results = family_results(lines)
    requested = {family_test_id(b["spec"]) for b in blocks}
    requested.update(observed or ())
    mine = [row for key, row in results.items() if key in requested]
    inside, m = by_survivors(results)
    total = lambda rows, key: sum(x["counts"][key] for x in rows)
    recent = [x for x in lines if P.clock(x["finished_utc"]) >= time.time() * 1000 - DAY]
    windows = {tuple(b["spec"]["window"]) for b in blocks}
    if observed is not None:
        windows.update(tuple(b["spec"]["window"]) for b in mine)
    ids = state / "ids.txt"
    listed_rows = read_jsonl(state / "survivors.jsonl")
    out = dict(
        schema=SCHEMA, **B.SCOPE, status="DRY_RUN" if a.dry_run else "RAN", stop=stop,
        blocks_total=len(requested) if observed is not None else len(blocks),
        # a window that is not a whole calendar quarter moves with --end: a sliding --end mints new blocks
        windows=dict(total=len(windows), whole_quarters=sum(whole_quarter(P.clock(lo), P.clock(hi))
                                                            for lo, hi in windows),
                     clipped_left_out=block_windows(P.clock(a.start), P.clock(a.end), a.partial_quarters)[1]),
        done=sum(x["status"] == "DONE" for x in mine), error=sum(x["status"] == "ERROR" for x in mine),
        wait=dict(Counter(x["wait_reason"] for x in mine if x["status"] == "WAIT")),
        run_this_call=len(ran), net_new_effective_this_call=total(ran, "net_new_effective"),
        independent_clusters_this_call=total(ran, "independent_clusters"), survivors_this_call=listed,
        confirmed_this_call=sum(bool(x.get("confirmed")) for x in ran), independent_clusters_basis=CLUSTERS,
        totals=dict({k: total(lines, k) for k in COUNTS[:4]}, attempts=len(lines), blocks_screened=m,
                    survivors_listed=len(listed_rows), survivors_current_level=len(inside),
                    ids_recorded=len(ids.read_text().split()) if ids.exists() else 0),
        remaining=left, exhausted=left == 0,
        supply_exhausted_at_utc=lines[-1]["finished_utc"] if left == 0 and lines else None,
        fdr=dict(method="benjamini_yekutieli", alpha=ALPHA, m=m,
                 power=B.fdr_power(m, max(a.draws, a.confirm_draws), ALPHA, "by")),
        rolling_24h_survivors_basis="OWN_BLOCK_BY_FLAG_AT_COMPLETION",
        rolling_24h=dict(attempts=len(recent), net_new_effective=total(recent, "net_new_effective"),
                         independent_clusters=total(recent, "independent_clusters"),
                         survivors=total(recent, "survivors_fdr")),
        order=[dict(block_id=b["block_id"], generator=b["spec"]["generator"], window=b["spec"]["window"],
                    pool=b["spec"]["pool"]) for b in (queue if a.dry_run else ran)],
        order_planned=len(queue), wall_seconds=round(_clock() - t0, 3), **steer)

    if not a.dry_run:
        # The writer lease is held through summary. Keep stdout bounded and
        # retain the whole original BY set and its block receipts on disk.
        raw = (state / "handoff.json").read_bytes()
        snapshot = json.loads(raw)
        current = snapshot["current"]
        first = None
        if current:
            first = {k: current[0][k] for k in ("question_id", "block_id", "receipt_sha256")}
            history = next((row for row in listed_rows if all(row.get(k) == v for k, v in first.items())), None)
            # Old listing rows never named the exact prefix. Do not backfill it
            # from current membership or the old ever-listed block counter.
            first["first_listed"] = None
            if history is not None and "listed_prefix" in history:
                try:
                    replayed = first_by_listings(read_log_bytes(state / "blocks.jsonl"), {history["block_id"]})
                    first["first_listed"] = bound_first_listing(history, replayed)
                except ValueError:
                    pass     # coarse work remains valid; verify reports the bad historical row
        out["fine_screen_source"] = dict(blocks_sha256=snapshot["blocks_sha256"], handoff_sha256=P.digest(raw),
                                         m=snapshot["m"], survivors=len(current), first=first)
    return out


def run_call(a, state, blocks, reserved, *, exact_settlements=None, started_at=None, ranges=None, build=None):
    t0 = _clock() if started_at is None else started_at
    lines = read_jsonl(state / "blocks.jsonl")
    if a.dry_run:
        if pending_attempt(state, read_log_bytes(state / "blocks.jsonl"))[0] is not None:
            raise ValueError("block_pending_requires_recovery")
    else:
        lines = recover_attempt(state, lines)
    index = (dict(derived_root=str(Path(a.root).resolve()), derived_runtime=str(Path(a.runtime).resolve()), derived_state=str(state.resolve()), **({'derived_source_path':a.closed_day_source} if a.dry_run else {})) if getattr(a, 'closed_day_source', None) else manifest_index(a.root))
    basis = EXACT_FUNDING_MARKS if exact_settlements is not None else None
    if any(line["spec"].get("funding_mark_source") != basis for line in lines):
        raise ValueError("block_state_funding_basis_changed")
    if exact_settlements is not None:
        index.update(exact_settlements=exact_settlements, exact_settlement_index_sha256=P.digest(exact_settlements))
    observed = None
    if ranges:
        pages, frontier, observed, old = range_pages(state, ranges, build, lines, index, reserved, a.max_error_retries)
        blocks = list({b["block_id"]: b for b in blocks + frontier}.values())
    arms = list(dict.fromkeys(allocation_arm(g) for g in a.generators)) if ranges else None
    queue, steer = plan(blocks, lines, index, reserved, a, generators=arms, defer_wait=bool(ranges))
    ran, listed, stop = [], 0, "DRY_RUN" if a.dry_run else "QUEUE_EMPTY"
    credited = credited_ids(state, lines)
    if not a.dry_run:
        write_handoff(state)                                 # a crash after the last line left it stale
    deferred_generators = set()
    for block in () if a.dry_run else queue:
        if a.max_blocks is not None and len(ran) >= a.max_blocks:
            stop = "MAX_BLOCKS"
            break
        generator = allocation_arm(block["spec"]["generator"])
        if generator in deferred_generators:
            continue
        past = [x["wall_seconds"] for x in lines if x["status"] == "DONE" and allocation_arm(x["spec"]["generator"]) == generator]
        estimate = statistics.median(past) if past else None
        spent = _clock() - t0
        if spent >= a.budget_seconds:
            stop = "BUDGET"
            break
        if estimate is not None and spent + estimate > a.budget_seconds:
            # All remaining blocks from this generator share its estimate. Other generators can still fit.
            deferred_generators.add(generator)
            stop = "BUDGET"
            continue
        started = _clock()
        try:
            pending = start_attempt(state, block, index, reserved, getattr(a,'fee_binding_sha256',None),
                                    getattr(a,'fee_host_state_sha256',None))
        except ValueError as error:
            if getattr(a,'fee_binding_sha256',None) and str(error)=='block_fee_binding_invalid:expired':
                a.fee_quote_state='UNKNOWN_FIXED_FEE_RETRY';stop='QUOTE_EXPIRED_RETRY_FIXED';break
            raise
        # run_xs submits one batch job; it and run_alpha execute in this process.
        cpu_started = time.process_time()
        attempt = run_block(a.root, block["spec"], index, reserved, a.workers)
        cpu_seconds = time.process_time() - cpu_started
        line, new = commit(state, block, attempt, _clock() - started, lines, credited,
                           cpu_seconds=cpu_seconds, attempt_start=pending)
        finish_attempt(state, pending)
        lines.append(line)
        ran.append(line)
        listed += new
    remaining = runnable(blocks, lines, index, reserved, a.max_error_retries)
    out = summary(a, state, blocks, lines, ran, listed, queue, steer, len(remaining), t0, stop, observed=observed)
    if getattr(a,'fee_quote_state',None):
        out['fee_quote_state']=a.fee_quote_state
    if ranges:
        supply = out["grammar_supply"] = finish_ranges(state, pages, old, remaining, lines, a.dry_run)
        supply["observed_scope"] = "REQUESTED_WINDOWS_POOLS_AND_SCIENTIFIC_SETTINGS_ALL_RECORDED_COORDINATE_VERSIONS"
        if supply["continuation_available"]:
            out.update(exhausted=False, supply_exhausted_at_utc=None)
    return out


def terminal_in_day(stamp, end_ms):
    try:
        return end_ms - DAY < P.clock(stamp) <= end_ms
    except (TypeError, ValueError, AttributeError):
        return None


def verify(state):
    """Every block's last line must bind the receipt on disk; the counter and the survivor list must agree."""
    log = state / "blocks.jsonl"
    log_raw = read_log_bytes(log)
    lines = decode_log(log_raw, log)
    latest, problems = latest_of(lines), []
    try:
        pending, committed = pending_attempt(state, log_raw)
        if pending is not None and not committed:
            problems.append(dict(problem="PENDING_ATTEMPT_UNRECOVERED", attempt_id=pending["attempt_id"]))
    except ValueError as error:
        problems.append(dict(problem="PENDING_ATTEMPT_INVALID", detail=str(error)))
    owner = set()
    cutoff = P.clock(_utc())
    credited = recent_credits = 0
    counts_known = True
    unknown_credit_time = False
    for line in lines:
        block_id = line["block_id"]
        counts = line.get("counts")
        n = counts.get("net_new_effective") if type(counts) is dict else None
        if type(n) is int and n >= 0:
            credited += n
        else:
            counts_known = False
            problems.append(dict(block_id=block_id, problem="NET_NEW_BLOCK_COUNTER_INVALID"))
        if line["status"] != "DONE" and n != 0:
            problems.append(dict(block_id=block_id, problem="NET_NEW_BLOCK_COUNTER_MISMATCH"))
        if line is not latest[block_id]:
            if line["status"] == "DONE":
                problems.append(dict(block_id=block_id, problem="ATTEMPT_AFTER_DONE"))
            if line.get("attempt_outcome") != "INTERRUPTED":
                continue
        try:
            raw = bound_receipt_bytes(state, line)
        except ValueError as error:
            problems.append(dict(block_id=block_id, problem=str(error).split(":", 1)[0]))
            continue
        receipt = json.loads(raw)
        # Before attempt_start existed these three fields already bound a receipt
        # to its scientific block. A valid SHA alone also fits a different receipt.
        if (type(receipt) is not dict or receipt.get("block_id") != block_id
                or receipt.get("status") != line["status"] or block_id != _sha(line["spec"])
                or P.canonical(receipt.get("spec")) != P.canonical(line["spec"])):
            problems.append(dict(block_id=block_id, problem="RECEIPT_TERMINAL_IDENTITY_MISMATCH"))
            continue
        if line["status"] != "DONE":
            continue
        effective, reported = receipt.get("effective_ids"), receipt.get("net_new_ids")
        if any(type(group) is not list or any(type(q) is not str for q in group) for group in (effective, reported)):
            problems.append(dict(block_id=block_id, problem="NET_NEW_BLOCK_EVIDENCE_MISSING"))
            continue
        fresh = set(effective) - owner
        if type(n) is not int or n != len(fresh) or len(reported) != len(fresh) or set(reported) != fresh:
            problems.append(dict(block_id=block_id, problem="NET_NEW_BLOCK_COUNTER_MISMATCH"))
        owner.update(reported)
        if fresh:
            observed = terminal_in_day(line.get("finished_utc"), cutoff)
            if observed is None:
                unknown_credit_time = True
            elif observed:
                recent_credits += len(fresh)
    ids = (state / "ids.txt").read_text().split() if (state / "ids.txt").exists() else []
    if credited > len(ids) or len(set(ids)) != len(ids) or not owner <= set(ids):
        problems.append(dict(problem="NET_NEW_COUNTER_MISMATCH", credited=credited, ids_recorded=len(ids)))
    elif not any(p["problem"].startswith("RECEIPT_") for p in problems) and set(ids) - owner:
        # A pending attempt does not hide IDs written before its failed commit.
        problems.append(dict(problem="NET_NEW_UNCREDITED_IDS", count=len(set(ids) - owner)))
    listed_rows = read_jsonl(state / "survivors.jsonl")
    replayed = first_by_listings(log_raw)
    listed = set()
    first_in_day = 0
    unresolved = 0
    for row in listed_rows:
        block = row["block_id"]
        if latest.get(block, {}).get("status") != "DONE":
            problems.append(dict(block_id=block, problem="SURVIVOR_WITHOUT_DONE_BLOCK"))
        if block in listed:
            problems.append(dict(block_id=block, problem="SURVIVOR_DUPLICATE_LISTING"))
            continue
        listed.add(block)
        try:
            first = bound_first_listing(row, replayed)
        except ValueError as error:
            problems.append(dict(block_id=block, problem="SURVIVOR_LISTED_PREFIX_MISMATCH", detail=str(error)))
            first = None
        observed = terminal_in_day(replayed[block][2], cutoff) if first is not None else None
        if observed is None:
            unresolved += 1
        elif observed:
            first_in_day += 1
    for block in sorted(replayed.keys() - listed):
        problems.append(dict(block_id=block, problem="SURVIVOR_FIRST_LISTING_MISSING"))
    log_sha = P.digest(log_raw)
    current_count = None
    if lines and not any(problem["problem"].startswith("RECEIPT_") for problem in problems):
        try:
            current = current_handoff(state)
            if current["blocks_sha256"] != log_sha:
                raise ValueError("block_handoff_prefix_changed")
            current_count = len(current["current"])
        except ValueError as error:
            problems.append(dict(problem="HANDOFF_" + str(error).rsplit("_", 1)[-1].upper()))
    valid = bool(lines) and not problems
    window = dict(start_exclusive_utc=B._iso(cutoff - DAY), end_inclusive_utc=B._iso(cutoff),
                  blocks_sha256=log_sha,
                  net_new_effective=recent_credits if valid and not unknown_credit_time else None,
                  first_by_listings=first_in_day if valid and not unresolved else None,
                  first_by_listings_observed=first_in_day if valid else None,
                  listings_without_bound_time=unresolved, current_by_survivors=current_count,
                  fine_worker_claims=None, fine_worker_claims_source="CONSUMER_LEDGER_REQUIRED")
    return dict(schema=SCHEMA, **B.SCOPE, status="VERIFY_FAILED" if problems else "VERIFIED", blocks=len(latest),
                attempts=len(lines), net_new_credited=credited if counts_known else None, ids_recorded=len(ids),
                rolling_24h=window, problems=problems)


def fine_development_candidates(state):
    from core.producer.development_funnel import select_for_fine

    journal = state/'blocks.jsonl'
    raw = read_log_bytes(journal)
    rows = family_results(decode_log(raw, journal))
    original_by = {item['question_id'] for item in handoff_of(state, raw=raw)['current']}
    unavailable = set(original_by)
    now = time.time()
    for marker in (state/'fine-books').glob('*.json'):
        question = marker.name.split('.', 1)[0]
        if marker.is_symlink() or not re.fullmatch('[a-f0-9]{64}', question):
            continue
        if marker.stat().st_size > 8192:
            raise ValueError('fine_development_marker_bound')
        value = json.loads(marker.read_bytes())
        if value.get('question') != question:
            raise ValueError('fine_development_marker_identity')
        if value.get('state') == 'FINE_COARSE_BOOK_DELIVERED' or value.get('retry_at', 0) > now:
            unavailable.add(question)

    unavailable_receipts = 0

    def sources():
        nonlocal unavailable_receipts
        for row in rows.values():
            if screened(row) and row['spec'].get('funding_mark_source') == EXACT_FUNDING_MARKS:
                try:
                    original = bound_receipt_bytes(state, row)
                except (OSError, ValueError):
                    unavailable_receipts += 1
                    continue
                yield row, original

    selected = select_for_fine(sources(), per_family_k=1, delivered=unavailable)
    return {'state': 'FINE_DEVELOPMENT_PLANNED', 'blocks_sha256': P.digest(raw),
            'unavailable_receipts': unavailable_receipts + len(selected['receipt_errors']),
            'current': [{key: row[key] for key in ('question_id', 'receipt_sha256', 'fine_priority')}
                        for row in selected['current'][:16]]}


def fine_book_source(state, question, development_receipt=None):
    journal = state/'blocks.jsonl'
    raw = read_log_bytes(journal)
    rows = family_results(decode_log(raw, journal))
    if development_receipt is None:
        handoff = current_handoff(state, raw=raw)
        candidates = [row for row in handoff['current'] if row['question_id'] == question]
        if len(candidates) != 1:
            raise ValueError('fine_question_outside_current_handoff')
        candidate = candidates[0]
        row, = [row for row in rows.values() if row['block_id'] == candidate['block_id']]
        receipt_bytes = bound_receipt_bytes(state, row)
    else:
        from core.producer.development_funnel import select_for_fine

        if not re.fullmatch('[a-f0-9]{64}', development_receipt):
            raise ValueError('fine_development_receipt_identity')
        if any(row['question_id'] == question for row in handoff_of(state, raw=raw)['current']):
            raise ValueError('fine_development_question_promoted_to_by')
        matching = [row for row in rows.values() if row.get('receipt_sha256') == development_receipt and screened(row)]
        if len(matching) != 1:
            raise ValueError('fine_development_receipt_not_selected')
        row, = matching
        receipt_bytes = bound_receipt_bytes(state, row)
        # Assignment is already frozen by its receipt and scientific question.
        # A later dispatch ranking does not revoke this original coordinate.
        original = json.loads(receipt_bytes)
        coordinate_count = len(original.get('output', {}).get('rows', []))
        allocation = select_for_fine([(row, receipt_bytes)], per_family_k=max(1, coordinate_count))
        candidates = [row for row in allocation['current'] if row['question_id'] == question]
        if len(candidates) != 1:
            raise ValueError('fine_development_question_outside_receipt')
        candidate = candidates[0]
    receipt = json.loads(receipt_bytes)
    if (row['receipt_sha256'] != candidate['receipt_sha256'] or receipt['spec'] != row['spec']
            or candidate.get('expr') is None or row['spec'].get('funding_mark_source') != EXACT_FUNDING_MARKS
            or (development_receipt is None and row['status'] != 'DONE')):
        raise ValueError('fine_exact_alpha_receipt_required')
    selected, = [entry for entry in receipt['output']['rows'] if entry['id'] == question]
    if (selected['expr'] != candidate['expr'] or selected['rebalance'] != candidate['rebalance']
            or selected['status'] != 'COMPLETE' or selected['quantile'] != candidate['quantile']):
        raise ValueError('fine_coarse_coordinate_changed')
    return row, receipt_bytes, receipt, selected


def export_fine_book(root, state, runtime, question, destination, exact, *, development_receipt=None):
    """Freeze one currently eligible coarse book and its original public inputs."""
    import numpy as np
    from continuing_plan import research_reserved_windows

    if not re.fullmatch('[a-f0-9]{64}', question):
        raise ValueError('fine_question_identity')
    state, destination = Path(state).resolve(), Path(destination).absolute()
    if not destination.parent.is_dir() or destination.parent.resolve() != destination.parent:
        raise ValueError('fine_destination_parent')
    # Recompute membership from one verified prefix without blocking the
    # running coarse writer. A stale atomic handoff or changed receipt fails.
    row, receipt_bytes, receipt, selected = fine_book_source(state, question, development_receipt)
    block_id = row['block_id']
    spec = row['spec']
    reserved = research_reserved_windows(runtime)
    exact_pin = P.digest(exact)

    def check_original_inputs():
        index = (dict(derived_root=str(Path(root).resolve()), derived_runtime=str(Path(runtime).resolve()), derived_state=str(state.resolve())) if 'derived_closed_day' in spec
                 else manifest_index(root))
        index['exact_settlement_index_sha256'] = exact_pin
        fingerprint, reason, _ = inputs_of(index, spec, reserved)
        if row['status'] == 'WAIT' and row['wait_reason'] == 'VERDICT_UNKNOWN':
            fingerprint = _null_result_fingerprint(fingerprint)
        if reason or fingerprint != row['input_fingerprint']:
            raise ValueError('fine_coarse_input_changed')

    check_original_inputs()
    start, end = (P.clock(value) for value in spec['window'])
    warm, period, pool = spec['warmup_hours'], selected['rebalance'], spec['pool']
    lo = start - warm*HOUR
    loader = L.load
    derived = None
    if 'derived_closed_day' in spec:
        import closed_day_source as closed
        derived = closed.resolve(spec['derived_closed_day'], root, runtime, state)
        loader = lambda _root, **kw: closed.load(derived, runtime, **kw)
    ms, opn, close, qvol, funding, known, report, *extra = loader(
        root, start=B._iso(lo), end=spec['window'][1], symbols=pool,
        reserved=reserved, exact_settlements=exact, **kline_extra_options(spec['generator']))
    loaded = A._clean({key:value for key,value in report.items() if key != 'uncovered'})
    loaded['uncovered_count'] = len(report['uncovered'])
    load_pin = _sha(loaded)
    if (report['kept'] != pool or not L.settlement_marks_verified(report)
            or load_pin != receipt['output']['attempt']['load_sha256']):
        raise ValueError('fine_coarse_loaded_panel_changed')
    expression = selected['expr']
    extras = extra[0] if extra else {}
    signal = A.Panel(ms, opn, close, qvol, funding, cost_known=known, extras=extras).eval(expression)
    available = V.eligible(opn, qvol)
    prior_activity = V.eligible(np.ones_like(opn), qvol)

    def before_open(values, index):
        prior = values[:index+1].copy()
        prior[index] = np.nan
        return prior

    positions = []
    for index in range(warm, len(ms)-period, period):
        at = int(ms[index])
        past_funding = [tuple(values[stamps<at] for values in (stamps,rates,marks))
                        for stamps,rates,marks in funding]
        past_known = known[:index+1].copy()
        past_known[index] = False
        prior = A.Panel(ms[:index+1], *(before_open(values,index) for values in (opn,close,qvol)),
                        past_funding, cost_known=past_known,
                        extras={key:before_open(values,index) for key,values in extras.items()}).eval(expression)[-1]
        original = V.book(signal[index], available[index], selected['quantile'], spec['min_n'])
        before = V.book(prior, prior_activity[index], selected['quantile'], spec['min_n'])
        if (not np.array_equal(prior,signal[index],equal_nan=True) or original is None or before is None
                or any(not np.array_equal(a,b) for a,b in zip(before,original))):
            raise ValueError('fine_closed_bar_proof_failed')
        positions.append(dict(executable_open_ms=at,decision_candle_open_ms=at-HOUR,
                              long=[pool[j] for j in before[0]],short=[pool[j] for j in before[1]]))
    if not positions or len(positions) != selected['periods']:
        raise ValueError('fine_coarse_period_count_changed')
    maximum = max(len(p['long'])+len(p['short']) for p in positions)
    flat = positions[-1]['executable_open_ms']+period*HOUR
    positions.append(dict(executable_open_ms=flat,decision_candle_open_ms=flat-HOUR,long=[],short=[]))

    # Keep this finite export outside the acquisition tree. The READY bundle is
    # published once, so an interrupted export cannot leave a partial task.
    manifest = P.load_manifest(root) if derived is None else derived
    with tempfile.TemporaryDirectory(prefix='.fine-',dir=destination.parent) as temporary:
        stage = Path(temporary)/'book'
        futures = stage/'futures'
        futures.mkdir(parents=True)
        members = {}

        def write_file(path, raw):
            with path.open('xb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())

        def write(name, value):
            raw = P.canonical(value)+b'\n'
            write_file(futures/name, raw)
            members[name] = dict(bytes=len(raw),sha256=P.digest(raw))
        for column, (symbol, (stamps,rates,_)) in enumerate(zip(pool,funding)):
            symbol_path = symbol[:-4]+'_USDT_USDT'
            if not re.fullmatch('[A-Z0-9]{1,24}USDT',symbol) or len(stamps)==0:
                raise ValueError('fine_native_symbol_or_funding')
            for kind,suffix in (('klines','futures'),('markPriceKlines','mark')):
                candles = {}
                candles_source = (P._native_archive_window(manifest,symbol,kind,end,start=lo) if derived is None
                    else closed.candles(derived, runtime, symbol, kind, start=lo, end=end))
                for candle in candles_source:
                    at = int(candle[0])
                    value = [at,*map(float,candle[1:6])]
                    if at in candles and candles[at] != value:
                        raise ValueError('fine_candle_conflict')
                    candles[at] = value
                values = [candles[int(at)] for at in ms]
                if kind=='klines' and (not np.array_equal([a[1] for a in values],opn[:,column])
                                       or not np.array_equal([a[4] for a in values],close[:,column])):
                    raise ValueError('fine_exported_price_changed')
                write(symbol_path+'-1h-'+suffix+'.json',values)
            rates = [[int(at),*[float(rate)]*4,0.] for at,rate in zip(stamps,rates)]
            for codec in ('1h','8h'):
                write(symbol_path+'-'+codec+'-funding_rate.json',rates)
        packet = dict(scope='NEW_CANDIDATE_DEVELOPMENT_SDK_REPLAY',
                      input_source=row['input_fingerprint'], original_completed_at=row['finished_utc'],
                      question_id=question, expression=expression, coarse_original_block=block_id,
                      coarse_original_receipt=row['receipt_sha256'], original_p=row['p'], pool=pool,
                      cold_load_sha256=load_pin, exact_funding_index_sha256=exact_pin, period_hours=period,
                      capital=spec['capital'], source_fee_per_side=spec['fee_bps']/10000,
                      path_members={name:pin for name,pin in members.items() if '-8h-' not in name},
                      rebalance_points=positions,data_start_ms=lo,data_end_ms=end,maximum_open_symbols=maximum)
        if development_receipt is not None:
            packet['selection_scope'] = 'DEVELOPMENT_FINE_ONLY'
        check_original_inputs()
        fee_members=[]
        attempt=receipt.get('attempt_start') or {}
        fee_pin=attempt.get('fee_binding_sha256');host_pin=attempt.get('fee_host_state_sha256')
        if fee_pin is not None or host_pin is not None:
            fee_binding(state,fee_pin,spec)
            validate_fee_host_state(state,host_pin,fee_pin,attempt['pid'])
            for filename,path in (('FEE_BINDING.json',state/'fee-bindings'/(fee_pin+'.json')),
                                  ('FEE_HOST_STATE.json',state/'fee-host-states'/(host_pin+'.json'))):
                write_file(stage/filename,path.read_bytes());fee_members.append(filename)
        write_file(stage/'PACKET.json', P.canonical(packet)+b'\n')
        write_file(stage/'RECEIPT.json', receipt_bytes)
        P.sync_directory(futures)
        P.sync_directory(stage)
        if os.path.lexists(destination):
            if destination.is_symlink() or not destination.is_dir():
                raise ValueError('fine_destination_conflict')
            for name in ('PACKET.json','RECEIPT.json'):
                existing = destination/name
                if existing.is_symlink() or existing.read_bytes() != (stage/name).read_bytes():
                    raise ValueError('fine_destination_conflict')
            for name in fee_members:
                existing=destination/name
                if existing.is_symlink() or not existing.is_file() or existing.read_bytes()!=(stage/name).read_bytes():
                    raise ValueError('fine_destination_conflict')
            for name,pin in members.items():
                existing = destination/'futures'/name
                if existing.resolve()!=existing or P.digest(existing.read_bytes()) != pin['sha256']:
                    raise ValueError('fine_destination_conflict')
        else:
            stage.rename(destination)
            P.sync_directory(destination.parent)
    result = dict(state='FINE_BOOK_EXPORTED',question=question,block_id=block_id,files=len(members),
                  boundaries=len(positions),packet_sha256=P.digest((destination/'PACKET.json').read_bytes()),
                  receipt_sha256=row['receipt_sha256'],qualification='NOT_GRANTED')
    if fee_members:result['fee_evidence_files']=len(fee_members)
    if development_receipt is not None:
        result['selection_scope'] = 'DEVELOPMENT_FINE_ONLY'
    return result

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--state", required=True, help="state directory, created if missing")
    p.add_argument("--fee-binding-sha256", help="Host-pinned immutable original quote for a new attempt")
    p.add_argument("--fee-fallback-bps",type=float,help="original fixed fee if quote is no longer valid")
    p.add_argument("--fee-host-state",help="original Host RUNNING state path")
    p.add_argument("--fee-host-lane",help="original Host coarse lane")
    p.add_argument("--fee-host-child",help="original Host child identity")
    p.add_argument("--fine-export", help="export one currently eligible coarse question by ID")
    p.add_argument("--fine-destination", help="new isolated directory for the original SDK book")
    p.add_argument("--fine-development-receipt", help="original receipt digest for a development-only question")
    p.add_argument("--fine-development-list", action="store_true", help="select work from the original coarse journal")
    p.add_argument("--verify", action="store_true", help="check receipts and rolling 24h new IDs / first BY listings; exit 1 on any mismatch")
    for name in ("--root", "--runtime", "--start", "--end"):
        p.add_argument(name)
    p.add_argument("--pool", action="append", nargs="+", default=[], help="a declared coin pool; repeat for several")
    p.add_argument("--pools-file", help="JSON list of pools (lists of symbols)")
    p.add_argument("--closed-day-auto-policy", help="pinned rolling closed-day policy")
    p.add_argument("--closed-day-auto-policy-sha256", help="expected rolling policy hash")
    p.add_argument("--closed-day-as-of", help="UTC date for closed-day selection")
    p.add_argument("--closed-day-source", help="explicit validated derived closed-day source")
    p.add_argument("--closed-day-source-sha256", help="expected immutable source hash")
    p.add_argument("--exact-settlements", help="pinned exact funding mark index, as in panel_from_pit")
    p.add_argument("--generators", nargs="+", help="also accepts grammar:<family>:<page> or <first>..<last> (inclusive); default: " + " ".join(all_generators()))
    p.add_argument("--alpha-rebalances", nargs="+", type=int,
                   help="hourly rebalance periods for alpha and grammar blocks; default: 24 168")
    for name, kind, default in (("--fee-bps", float, 5.0), ("--capital", float, 600.0), ("--min-n", int, 30),
                                ("--draws", int, 199), ("--confirm-draws", int, 9999),
                                ("--budget-seconds", float, 3000.0), ("--max-blocks", int, None),
                                ("--max-error-retries", int, 1)):
        p.add_argument(name, type=kind, default=default)
    p.add_argument("--warmup-hours", type=int, help="default: the full grid lookback (xs_grid), 744 (alpha)")
    p.add_argument("--workers", type=int, default=1, help="passed to research_batch.batch (one family per block)")
    p.add_argument("--explore-floor", type=float, help="cumulative actual-attempt share owed to each runnable family (default 0.15 / families)")
    p.add_argument("--steer-on", choices=sorted(CRITERION), default="family_beats",
                   help="success when ranking families (ordering only; the hand-off list always uses BY)")
    p.add_argument("--partial-quarters", action="store_true",
                   help="also run clipped quarters (their ids move with --end; off for resident use)")
    p.add_argument("--dry-run", action="store_true", help="print the order without running or writing")
    a = p.parse_args(argv)
    state = Path(a.state)
    if a.verify:
        out = verify(state)
        print(json.dumps(out))
        return int(out["status"] != "VERIFIED")
    if a.fine_development_list:
        print(json.dumps(fine_development_candidates(state)))
        return 0
    if a.fine_export or a.fine_destination or a.fine_development_receipt:
        if not (a.fine_export and a.fine_destination and a.root and a.runtime and (a.exact_settlements or a.closed_day_auto_policy)):
            p.error("fine export requires question, destination, root, runtime and exact settlements")
        if a.closed_day_auto_policy:
            import closed_day_source as closed
            row = fine_book_source(state, a.fine_export, a.fine_development_receipt)[0]
            doc = closed.resolve(row['spec']['derived_closed_day'], a.root, a.runtime, state)
            exact_fine = closed.exact_index(doc)
        else:
            exact_fine = Path(a.exact_settlements).read_bytes()
        result = export_fine_book(a.root,state,a.runtime,a.fine_export,a.fine_destination,
                                  exact_fine, development_receipt=a.fine_development_receipt)
        print(json.dumps(result))
        return 0
    pools = a.pool + (json.loads(Path(a.pools_file).read_text()) if a.pools_file else [])
    if not (a.root and a.runtime and a.start and a.end and pools):
        p.error("--root, --runtime, --start, --end and --pool/--pools-file are required unless --verify")
    if a.fee_binding_sha256 is not None:
        if a.fee_fallback_bps is None or not 0<a.fee_fallback_bps<float('inf'):
            p.error('fee binding requires the original positive fallback fee')
        try:
            if len(pools)!=1:raise ValueError('pool')
            fee_binding(state,a.fee_binding_sha256,{'fee_bps':a.fee_bps,'pool':pools[0]},at=datetime.now(timezone.utc))
            a.fee_host_state_sha256=fee_host_state(state,a.fee_host_state,a.fee_host_lane,a.fee_host_child,
                                                   a.fee_binding_sha256,os.getpid())
            a.fee_quote_state='VALIDATED_FOR_NEW_ATTEMPT'
        except ValueError:
            a.fee_bps=a.fee_fallback_bps;a.fee_binding_sha256=None;a.fee_quote_state='UNKNOWN_FIXED_FEE_CONTINUES'
    from continuing_plan import node_research, research_reserved_windows
    if not Path(a.runtime).is_dir() or node_research(a.runtime) is None:     # the panel_from_pit runtime check
        raise SystemExit("panel_runtime_without_research_configuration")
    reserved = research_reserved_windows(a.runtime)
    exact = Path(a.exact_settlements).read_bytes() if a.exact_settlements else None
    if a.closed_day_auto_policy:
        import closed_day_source as closed
        from datetime import date
        policy_raw = Path(a.closed_day_auto_policy).read_bytes()
        if P.digest(policy_raw) != a.closed_day_auto_policy_sha256:
            raise ValueError('closed_day_auto_policy_changed')
        policy = json.loads(policy_raw)
        if Path(policy['source_root']).resolve() != Path(a.root).resolve():
            raise ValueError('closed_day_auto_source_root')
        if a.dry_run:
            raise ValueError('closed_day_auto_dry_run_unsupported')
        as_of = date.fromisoformat(a.closed_day_as_of)
        try:
            selected = closed.prepare_auto(policy, a.runtime, state, as_of)
        except ValueError as error:
            if str(error).startswith('closed_day_reserved:'):
                wait_reason = 'RESERVED_WINDOW'
            elif str(error) in ('closed_day_auto_no_complete_window', 'closed_day_auto_clock'):
                wait_reason = 'CLOSED_DAY'
            else:
                raise
            print(json.dumps(dict(schema=SCHEMA, scope='COARSE_RESEARCH_ONLY', qualification='NOT_GRANTED',
                                  status='RAN', stop='WAIT_' + wait_reason, wait={wait_reason: 1},
                                  run_this_call=0, net_new_effective_this_call=0, remaining=0,
                                  exhausted=False)))
            return 0
        if len(pools) != 1 or pools[0] != selected['symbols'] or a.warmup_hours != policy['warmup_hours']:
            raise ValueError('closed_day_auto_frozen_settings')
        a.start, a.end = selected['start'], selected['end']
        a.closed_day_source = selected['path']
        a.closed_day_source_sha256 = selected['sha256']
        exact = selected['exact']
    started_at = _clock()  # Coordinate enumeration, including building the grammar table, spends this call's budget.
    try:
        explicit, ranges = grammar_ranges(a.generators or all_generators())
        build = partial(enumerate_blocks, start_ms=P.clock(a.start), end_ms=P.clock(a.end), pools=pools,
                                  fee_bps=a.fee_bps, capital=a.capital, min_n=a.min_n, draws=a.draws,
                                  confirm=a.confirm_draws, warmup=a.warmup_hours,
                                  partial_quarters=(a.partial_quarters or bool(a.closed_day_auto_policy)), require_exact_marks=exact is not None,
                                  alpha_rebalances=a.alpha_rebalances)
        if a.closed_day_source:
            import closed_day_source as closed
            if exact is None:
                raise ValueError('closed_day_requires_exact_settlements')
            source = Path(a.closed_day_source).absolute()
            source_raw = source.read_bytes()
            ref = dict(sha256=P.digest(source_raw))
            if a.closed_day_source_sha256 and a.closed_day_source_sha256 != ref['sha256']:
                raise ValueError('closed_day_source_pin_changed')
            if not a.dry_run:
                closed.store(state, source_raw)
            doc = closed.resolve(ref, a.root, a.runtime, state,
                                 source_path=source if a.dry_run else None)
            if exact != closed.exact_index(doc):
                raise ValueError('closed_day_exact_index_changed')
            original_build = build
            def build(generators):
                result = original_build(generators)
                if a.closed_day_auto_policy:
                    result = rolling_closed_blocks(result, a.start, a.end)
                for block in result:
                    if block['spec']['generator'] == 'xs_grid':
                        raise ValueError('closed_day_alpha_only')
                    block['spec']['derived_closed_day'] = ref
                    block['block_id'] = _sha(block['spec'])
                return result
        blocks = build(explicit)
    except ValueError as e:                                  # a declared input the runner cannot enumerate
        raise SystemExit(str(e))
    if a.dry_run:
        print(json.dumps(run_call(a, state, blocks, reserved, exact_settlements=exact, started_at=started_at,
                                  ranges=ranges, build=build)))
        return 0
    (state / "receipts").mkdir(parents=True, exist_ok=True)
    with open(state / ".lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps(dict(schema=SCHEMA, **B.SCOPE, status="BUSY", run_this_call=0)))
            return BUSY
        print(json.dumps(run_call(a, state, blocks, reserved, exact_settlements=exact, started_at=started_at,
                                  ranges=ranges, build=build)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
