"""Turn frozen generated rule candidates into the existing native READY journal."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from heapq import nsmallest
from pathlib import Path
import json
import math
import os
import re
from tempfile import TemporaryDirectory
import threading
import time

import continuing_plan as paths
import research_generator as generator
import supply_core as core
from producer import freqai_historical_run as history, freqai_research as research
from producer import node_runtime_v1, public_market_proxy_v1, research_funding_clock
from producer.backtest_observation import _terminal_open_only
from producer.historical_return_strategy import cost_breakdown, from_candidate

REQUEST = "freeze/native_generated_campaign.json"
SCAN_STATE = "state/native_generated_supply.json"
SCAN_ADVANCED = "SCAN_ADVANCED"
MEMBERS_PER_CHUNK = 4096
DIGEST_BYTES = 32
GENERATOR_CURSOR = "research_generator_cursor/v1"
NATIVE_CURSOR = "native_generated_cursor/v2"


class _Paused(Exception):
    """A pause observed at either publication boundary keeps the candidate next."""


def _pin(pin, *, limit):
    path = Path(pin["path"])
    path.stat()
    try:
        return history.pinned(pin, limit=limit)
    except ValueError:
        # The existing pin reader also reports a vanished file as changed.
        path.stat()
        raise


def _require_unpaused(root):
    if core.control(root)["pause_new"]:
        raise _Paused()


def _read(root, pin):
    path = Path(pin["path"])
    if not path.is_absolute() or paths._safe(root, path) != path:
        raise ValueError("generated_history_input_path")
    with _pin(pin, limit=core.MAX_STATE).open("rb") as stream:
        raw = stream.read(core.MAX_STATE + 1)
    if len(raw) != pin["bytes"] or sha256(raw).hexdigest() != pin["sha256"]:
        raise ValueError("historical_input_changed")
    return json.loads(raw)


def _prepare(root, candidate, template, as_of, campaign_sha):
    trial = candidate["trial_id"]
    if candidate["status"] != "PROPOSED":
        return None
    try:
        settings = from_candidate(candidate)
    except (ValueError, KeyError, TypeError):
        return None
    plan = _read(root, template)
    identity = plan["recipe_identity"]
    pair = identity["pair"]
    stake = identity["stake_amount"]
    if (identity.get("strategy") != history.RETURN_STRATEGY or identity.get("timeframe") != "1h"
            or "prediction_cache" in plan or identity.get("capital") != 2500
            or type(stake) not in (int, float) or not math.isfinite(stake) or not 0 < stake <= 2500):
        raise ValueError("generated_history_template_recipe")
    if not re.fullmatch(r"[A-Z0-9]{1,24}/USDT:USDT", pair) or pair.split("/")[0] + "USDT" != candidate["symbol"]:
        raise ValueError("generated_history_template_pair")
    if plan["warmup_bars"] != settings["lookback_hours"] + 2:
        return None
    unused_sources = {"producer/freqai_historical_strategy.py",
                      "producer/freqai_multi_target_strategy.py", "producer/freqai/QFMultiTargetRegressor.py"}
    expected_sources = set(history.SOURCES) - unused_sources | {
        "producer/historical_return_strategy.py", "producer/research_funding_clock.py"}
    if set(plan["source_files"]) != expected_sources:
        raise ValueError("generated_history_template_sources")
    data = Path(plan["datadir"])
    if not data.is_absolute() or paths._safe(root, data) != data:
        raise ValueError("generated_history_datadir")
    stem = pair.replace("/", "_").replace(":", "_")
    funding_name = f"{stem}-1h-funding_rate.json"
    expected_files = {f"{stem}-1h-futures.json.gz", f"{stem}-1h-mark.json.gz", f"{funding_name}.gz"}
    if (set(plan["data_files"]) != expected_files
            or identity["data_sha256"] != {name: pin["sha256"] for name, pin in plan["data_files"].items()}):
        raise ValueError("generated_history_template_data")
    data_files = {name: paths._safe(data, f"futures/{name}") for name in expected_files}
    cache_path = Path(plan["public_cache_dir"])
    for path in (*data_files.values(), cache_path/"ledger.json", cache_path/"exchangeInfo.json",
                 Path(plan["public_freeze"])):
        path.stat()
    if plan["raw_funding_manifest"]["path"] != str(paths._safe(data, "MANIFEST.json")):
        raise ValueError("generated_history_funding_path")
    manifest = _read(data, plan["raw_funding_manifest"])
    funding = manifest["download_receipt"]["funding_completion"].get(funding_name, {})
    funding_pages = [paths._safe(data, page["path"]) for page in funding.get("pages", [])]
    for path in funding_pages:
        path.stat()

    sources = history.pinned_sources(Path(history.__file__).resolve().parents[1], plan["source_files"])
    if Path(research_funding_clock.__file__).resolve() != sources["producer/research_funding_clock.py"]:
        raise ValueError("historical_raw_funding_source")
    for name, pin in plan["data_files"].items():
        _pin(dict(pin, path=str(data_files[name])), limit=2_000_000_000)
    try:
        research_funding_clock.make_binding(data, manifest, [pair])
    except ValueError as error:
        if str(error) == "research_funding_source_changed":
            for path in funding_pages:
                path.stat()
        raise
    history._trend_history_coverage(data, plan, as_of,
                                    required_warmup=settings["lookback_hours"] + 2)
    cache = public_market_proxy_v1.FrozenPublicCache(plan["public_cache_dir"], plan["public_freeze"],
        ledger_sha256=plan["public_ledger_sha256"], freeze_sha256=plan["public_freeze_sha256"])
    if cache.sha256 != identity["public_metadata_sha256"]:
        raise ValueError("historical_public_source")
    node_runtime_v1.local_backtest_config(dict(config=plan["base_config"]))

    directory = f"records/{trial}/generated/{campaign_sha}"

    def freeze(name, item):
        raw = core.canonical(item) + b"\n"
        path = paths._safe(root, f"{directory}/{name}")
        core.exclusive(path, raw)
        return {"path": str(path), "bytes": len(raw), "sha256": sha256(raw).hexdigest()}

    # History counts and delivery flags can change when retrying the same page.
    # Preserve only the immutable fields consumed by the existing evaluator.
    keys = ("grammar_version", "expression", "observation_clock_seconds",
            "holding_rule", "baseline", "universe_rule", "symbol",
            "decision_delay_seconds", "data_visibility_policy", "candidate_id",
            "trial_id", "frozen_context", "cross_sectional", "status", "data_pending_reasons")
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        plan["generated_candidate"] = freeze("candidate.json", {k: candidate[k] for k in keys})
        plan["recipe_identity"] = dict(identity, generator_mechanism=candidate["candidate_id"],
                                       return_settings=settings)
        plan["counts_as_new_hypothesis"] = True
        history._generated_return(plan, trial)
        return dict(backend="NATIVE_RULE_BACKTEST", hypothesis=candidate["family_id"],
                    data_use="SEEN_DEVELOPMENT", source_sha256=core.file_hash(research.__file__),
                    as_of=as_of, ready_at=as_of, inputs={"plan": freeze("plan.json", plan)})


def _register(root, trial, spec):
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        try:
            return research.append_trial(root, trial, dict(kind=research.OFFLINE_BATCH_KIND,
                                                            state="READY", spec=spec))
        except ValueError as exc:
            if str(exc) != "offline_recipe_already_registered":
                raise
            return None


def refill(root):
    """Offer one READY item or report that a nonterminal scan page was saved."""
    if not (os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1"
            and os.environ.get("QF_NATIVE_TEST_OFFLINE_ONCE") == "1"):
        return None
    pointer = paths._safe(root, REQUEST)
    if not pointer.is_file():
        return None
    research._joint_once_loopback()
    with pointer.open("rb") as stream:
        raw = stream.read(core.MAX_STATE + 1)
    if not 0 < len(raw) <= core.MAX_STATE:
        raise ValueError("generated_history_campaign_bound")
    request_sha = sha256(raw).hexdigest()
    try:
        with core.lock(root / "state/.core-research.lock", wait=False):
            request = json.loads(raw)
            if "coarse" in request:
                return _coarse_locked(root, request, request_sha)
            return _refill_locked(root, raw, request_sha)
    except (core.LockBusy, _Paused):
        return None


def _campaign_rows(root, journal, request_sha, latest):
    """Recover the last durable origin in the same stream used by the generator."""
    for row in core.journal_rows(journal):
        name = row.get("experiment_id")
        result = row.get("result")
        if isinstance(name, str) and re.fullmatch(r"rg1_[a-f0-9]{64}", name) and isinstance(result, dict):
            state = result.get("state")
            if state == "READY" and result.get("kind") == research.OFFLINE_BATCH_KIND:
                spec = result.get("spec")
                if isinstance(spec, dict):
                    inputs = spec.get("inputs")
                    pin = inputs.get("plan") if isinstance(inputs, dict) else None
                    expected = root/"records"/name/"generated"/request_sha/"plan.json"
                    if isinstance(pin, dict) and pin.get("path") == str(expected):
                        latest.update(trial=name, registration=row["record_id"], state=state)
            elif name == latest.get("trial") and result.get("registration_record_id") == latest["registration"]:
                latest["state"] = state
        yield row


def _persist_stop(root, current, scope, failed_trial):
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        state = dict(current, scope=scope, last_trial=None)
        if failed_trial is not None:
            state.update(stop="GENERATED_TRIAL_FAILED", failed_trial=failed_trial)
        core.atomic(root / SCAN_STATE, state)


def _membership_path(root, scope, digest):
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("generated_history_membership_pin")
    return paths._safe(root, f"state/native_generated_members/{scope}/{digest}.bin")


def _restore_cursor(root, scope, cursor):
    if cursor is None or cursor.get("schema") == GENERATOR_CURSOR:
        return cursor
    if cursor.get("schema") != NATIVE_CURSOR:
        raise ValueError("generated_history_cursor_schema")
    tail, chunks = cursor["seen_trial_ids"], cursor["membership_chunks"]
    if (type(tail) is not list or type(chunks) is not list or len(tail) >= MEMBERS_PER_CHUNK
            or len(chunks) * MEMBERS_PER_CHUNK + len(tail) != cursor["emitted_total"]):
        raise ValueError("generated_history_membership_size")
    seen = []
    size = MEMBERS_PER_CHUNK * DIGEST_BYTES
    for digest in chunks:
        path = _membership_path(root, scope, digest)
        if path.stat().st_size != size or not path.is_file():
            raise ValueError("generated_history_membership_changed")
        with path.open("rb") as stream:
            raw = stream.read(size + 1)
        if len(raw) != size or sha256(raw).hexdigest() != digest:
            raise ValueError("generated_history_membership_changed")
        seen.extend("rg1_" + raw[i:i + DIGEST_BYTES].hex() for i in range(0, size, DIGEST_BYTES))
    restored = {k: v for k, v in cursor.items() if k != "membership_chunks"}
    return dict(restored, schema=GENERATOR_CURSOR, seen_trial_ids=seen + tail)


def _store_cursor(root, scope, prior, page):
    result = page["next_cursor"]
    if result is None:
        return None
    prior = prior or {}
    chunks = list(prior.get("membership_chunks", ()))
    tail = prior.get("seen_trial_ids", []) + [row["trial_id"] for row in page["candidates"]]
    if len(chunks) * MEMBERS_PER_CHUNK + len(tail) != result["emitted_total"]:
        raise ValueError("generated_history_membership_count")
    for offset in range(0, len(tail) - MEMBERS_PER_CHUNK + 1, MEMBERS_PER_CHUNK):
        raw = b"".join(bytes.fromhex(key[4:]) for key in tail[offset:offset + MEMBERS_PER_CHUNK])
        digest = sha256(raw).hexdigest()
        # Publish the immutable block before advancing the original cursor.
        core.exclusive(_membership_path(root, scope, digest), raw)
        chunks.append(digest)
    if not chunks:
        return result
    remaining = len(tail) % MEMBERS_PER_CHUNK
    return dict(result, schema=NATIVE_CURSOR, membership_chunks=chunks,
                seen_trial_ids=tail[-remaining:] if remaining else [])


def _refill_locked(root, raw, request_sha):
    scope = core.digest([request_sha, os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")])
    with core.snapshot_writes(root, wait=False):
        current = core.load(root / SCAN_STATE, {})
        _require_unpaused(root)
    if current.get("scope") != scope:
        current = {}
    if previous_trial := current.get("last_trial"):
        previous, _ = research._offline_records(root, [previous_trial])
        last_state = previous[previous_trial]["latest"]["result"]["state"]
        if last_state not in {"DECIDED", "FAILED"}:
            return None
        if last_state == "FAILED" or current.get("stop"):
            _persist_stop(root, current, scope, previous_trial if last_state == "FAILED" else None)
            return None
    if current.get("stop"):
        return None
    journal = root / "records/qfthin_research.jsonl"
    if journal.is_file() and history.other_running(root, None):
        return None
    request = json.loads(raw)
    if set(request) != {"campaign", "universe", "templates"}:
        raise ValueError("generated_history_campaign_fields")
    campaign = _read(root, request["campaign"])
    universe = _read(root, request["universe"])
    as_of = campaign["source_cutoff"]
    if datetime.fromisoformat(as_of.replace("Z", "+00:00")) > datetime.now(timezone.utc):
        return None

    prior_cursor = current.get("cursor")
    cursor = _restore_cursor(root, scope, prior_cursor)
    latest = {}
    rows = _coarse_rows(_campaign_rows(root, journal, request_sha, latest), {}) if journal.is_file() else ()
    page = generator.generate_page(campaign, universe, rows, cursor=cursor, limit=1)
    if latest and latest["state"] != "DECIDED":
        trial = latest["trial"]
        chain, _ = research._offline_records(root, [trial])
        if chain[trial]["latest"]["result"]["state"] == "FAILED":
            _persist_stop(root, current, scope, trial)
        return None
    result = None
    rejected = current.get("last_rejected")
    rejected_count = current.get("rejected_count", 0)
    unmatched_count = current.get("unmatched_count", 0)
    for candidate in page["candidates"]:
        template = request["templates"].get(candidate["symbol"])
        if template is not None:
            try:
                prepared = _prepare(root, candidate, template, as_of, request_sha)
            except (ValueError, KeyError, TypeError) as exc:
                rejected_count += 1
                rejected = dict(trial_id=candidate["trial_id"], symbol=candidate["symbol"],
                                error_type=type(exc).__name__, reason=str(exc)[:180])
            else:
                if prepared is not None:
                    result = _register(root, candidate["trial_id"], prepared)
                else:
                    unmatched_count += 1
        else:
            unmatched_count += 1

    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        stop = ("SOURCE_SPACE_SCANNED" if page["exhausted"] else
                "FROZEN_BUDGET_SCANNED" if page["budget_exhausted"] else None)
        state = dict(scope=scope, cursor=_store_cursor(root, scope, prior_cursor, page), stop=stop,
                     scanned=page["scanned_total"], emitted=page["emitted_total"],
                     rejected_count=rejected_count, unmatched_count=unmatched_count,
                     last_trial=result["experiment_id"] if result is not None else None)
        if rejected is not None:
            state["last_rejected"] = rejected
        if len(core.canonical(state)) + 1 > core.MAX_STATE:
            state.update(stop="FROZEN_CURSOR_BOUND", cursor=None)
        core.atomic(root / SCAN_STATE, state)
    next_cursor = state["cursor"]
    last_index = cursor["next_index"] if cursor else 0
    if (result is None and state["stop"] is None and next_cursor is not None
            and next_cursor["next_index"] > last_index):
        return SCAN_ADVANCED
    return result


class _CoarseFrozenFailure(ValueError):
    """Known invalid input or replay under the original immutable block."""


def _configured_member(request):
    """Read a native prepared invocation, retaining every economic difference."""
    argv = request["argv"]
    binding = request["binding"]
    trial = binding["experiment_id"]
    if (argv[:3] != ["-m", "freqtrade", "backtesting"]
            or argv.count("--config") != 1
            or not re.fullmatch(r"rg1_[0-9a-f]{64}", trial)):
        raise _CoarseFrozenFailure("coarse_native_request")
    config_path = Path(argv[argv.index("--config") + 1])
    if (not config_path.is_absolute() or config_path.resolve() != config_path
            or not config_path.is_file() or config_path.stat().st_size > 65536):
        raise _CoarseFrozenFailure("coarse_config_path")
    raw = config_path.read_bytes()
    if sha256(raw).hexdigest() != binding["execution_config_sha256"]:
        raise _CoarseFrozenFailure("coarse_config_pin")
    config = json.loads(raw)
    exchange = config["exchange"]
    if (config["dry_run"] is not True or config["strategy"] != "QFHistoricalReturn"
            or config["trading_mode"] != "futures" or config["margin_mode"] != "isolated"
            or config["timeframe"] != "1h" or len(exchange["pair_whitelist"]) != 1
            or config["max_open_trades"] != 1 or any(exchange.get(k) for k in ("key", "secret", "password"))):
        raise _CoarseFrozenFailure("coarse_supported_recipe")
    settings = config["qf_return_history"]
    if (set(settings) != {"lookback_hours", "hold_hours", "threshold", "end"}
            or any(type(settings[k]) is not int or settings[k] < 1 for k in ("lookback_hours", "hold_hours"))
            or type(settings["threshold"]) not in (int, float) or not math.isfinite(settings["threshold"])):
        raise _CoarseFrozenFailure("coarse_member_coordinates")
    common = deepcopy(config)
    for key in ("db_url", "user_data_dir"):
        common.pop(key)
    for key in ("hold_hours", "threshold"):
        common["qf_return_history"].pop(key)
    for path_flag in ("--config", "--userdir", "--backtest-directory"):
        if argv.count(path_flag) != 1:
            raise _CoarseFrozenFailure("coarse_native_request")
    flags = zip(argv[3::2], argv[4::2], strict=True)
    common_args = [(k, v) for k, v in flags if k not in ("--config", "--userdir", "--backtest-directory")]
    common_binding = {k: binding[k] for k in ("data_sha256", "strategy_sha256",
        "research_funding_clock", "generated_return_costs", "backtest_valuation_grid")}
    return trial, settings, (common, common_args, common_binding, request["engine"])


def _evaluate_block(requests, *, minimum_trades, has_result, emit):
    """Evaluate one compatible block in an existing isolated native worker.

    The caller owns the frozen-data cache and the durable member destinations.
    Check every member before SDK startup. Keep successful member results as
    soon as they finish, so a later failure cannot replace them with guesses.
    """
    import freqtrade
    from freqtrade.commands import Arguments
    from freqtrade.commands.optimize_commands import setup_optimize_configuration
    from freqtrade.data import history
    from freqtrade.data.converter import trim_dataframes
    from freqtrade.enums import RunMode
    from freqtrade.optimize.backtesting import Backtesting

    if (freqtrade.__version__ != "2026.10" or os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1"
            or sorted(p.name for p in Path("/sys/class/net").iterdir()) != ["lo"]):
        raise _CoarseFrozenFailure("coarse_official_keyless_sdk_required")
    if not requests or type(minimum_trades) is not int or minimum_trades < 1:
        raise _CoarseFrozenFailure("coarse_block_contract")
    members = [_configured_member(req) for req in requests]
    ids = {item[0] for item in members}
    if len(ids) != len(members) or any(item[2] != members[0][2] for item in members):
        raise _CoarseFrozenFailure("coarse_mixed_or_duplicate_block")
    todo = [(trial, settings) for trial, settings, _ in members if not has_result(trial)]
    if not todo:
        return

    first = requests[0]
    binding = first["binding"]
    raw_funding = binding["research_funding_clock"]["contract"]
    state = research_funding_clock.install(raw_funding)
    try:
        args = Arguments(first["argv"][2:]).get_parsed_arg()
        engine = Backtesting(setup_optimize_configuration(args, RunMode.BACKTEST))
        data, timerange = engine.load_bt_data()
        strategy, = engine.strategylist
        engine._set_strategy(strategy)
        processed = strategy.advise_all_indicators(data)
        start, end = history.get_timerange(trim_dataframes(processed, timerange, engine.required_startup))
        _terminal_open_only(processed, start, end, binding)
        for trial, settings in todo:
            strategy.hold_hours = settings["hold_hours"]
            strategy.threshold = settings["threshold"]
            isolated = {pair: frame.copy(deep=True) for pair, frame in processed.items()}
            original = engine.backtest(isolated, start_date=start, end_date=end)
            native_rows = original["results"]
            rows = native_rows.to_dict("records")
            trades = []
            for row in rows:
                trade = {k: row[k] for k in ("pair", "amount", "open_rate", "close_rate",
                    "profit_abs", "funding_fees", "fee_open", "fee_close", "exit_reason",
                    "is_open", "is_short", "leverage", "orders")}
                for label in ("open", "close"):
                    trade[label + "_timestamp"] = int(row[label + "_date"].timestamp() * 1000)
                trades.append(trade)
            exact_net = sum((Decimal(str(t["profit_abs"])) for t in trades), Decimal(0))
            # The original ZIP reports pandas' sum. A binary rounding tail
            # from that reporting sum must not turn an exact zero into a survivor.
            reported_net = float(native_rows["profit_abs"].sum()) if trades else 0.0
            try:
                costs = cost_breakdown(trades, reported_net, binding["generated_return_costs"], settings)
            except ValueError as error:
                if str(error) not in ("historical_return_unmodelled_trade", "historical_return_net_reconciliation"):
                    raise
                raise _CoarseFrozenFailure(str(error)) from error
            verdict = "INSUFFICIENT" if len(trades) < minimum_trades else "ADVANCE" if exact_net > 0 else "REJECT"
            emit(trial, dict(state=verdict, candidate=trial, settings=settings,
                trades=trades, costs=costs, engine=freqtrade.__version__, ranking_eligible=False))
    finally:
        state["restore"]()


_COARSE_MEMBER_BYTES = 64_000_000
_COARSE_THREAD_LIMITS = dict(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                             MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
_COARSE_CHILD_BOOTSTRAP = """
import ctypes, os, signal, sys
owner = int(sys.argv[2])
if (os.getppid() != owner or ctypes.CDLL(None).prctl(
        1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != owner):
    raise SystemExit("coarse_worker_owner_changed")
from producer.generated_history_supply import _coarse_child
_coarse_child(int(sys.argv[1]))
"""


def _coarse_child(descriptor):
    """A finite SDK process returns members to the original writer."""
    from multiprocessing.connection import Connection

    with Connection(descriptor) as connection:
        batches, minimum_trades = json.loads(connection.recv_bytes(_COARSE_MEMBER_BYTES))

        def deliver(trial, payload):
            raw = core.canonical(dict(trial=trial, result=payload))
            if len(raw) > _COARSE_MEMBER_BYTES:
                raise _CoarseFrozenFailure("coarse_worker_member_bound")
            connection.send_bytes(raw)
            if connection.recv_bytes(64) != core.digest(payload).encode():
                raise OSError("coarse_worker_ack_changed")

        try:
            for requests in batches:
                _evaluate_block(requests, minimum_trades=minimum_trades,
                                has_result=lambda trial: False, emit=deliver)
        except _CoarseFrozenFailure as error:
            terminal = dict(frozen_failure=str(error))
        except Exception as error:
            terminal = dict(error=type(error).__name__)
        else:
            terminal = dict(done=True)
        connection.send_bytes(core.canonical(dict(terminal, cpu=time.process_time())))


def _open_coarse_worker(batches, minimum_trades):
    import subprocess
    import sys
    from multiprocessing import Pipe

    payload = core.canonical((batches, minimum_trades))
    if len(payload) > _COARSE_MEMBER_BYTES:
        raise ValueError("coarse_worker_request_bound")
    parent, child = Pipe()
    with child:
        descriptor = child.fileno()
        try:
            process = subprocess.Popen(
                [sys.executable, "-B", "-c", _COARSE_CHILD_BOOTSTRAP, str(descriptor), str(os.getpid())],
                pass_fds=(descriptor,), env=dict(os.environ, **_COARSE_THREAD_LIMITS))
        except BaseException:
            parent.close()
            raise
    return parent, process, payload


def _evaluate_parallel(batches, *, minimum_trades, emit, workers):
    """Only the original parent writes, using one verified loopback per cache."""
    import subprocess
    from multiprocessing.connection import wait

    children = {}
    failures = []
    interrupted = []
    child_cpu = 0.0
    if len(batches) == 1:
        requests, = batches
        width = min(workers, len(requests))
        batches = [requests[index::width] for index in range(width)]
    width = min(workers, len(batches))
    try:
        for index in range(width):
            subset = batches[index::width]
            pipe, process, payload = _open_coarse_worker(subset, minimum_trades)
            trials = {request["binding"]["experiment_id"] for batch in subset for request in batch}
            children[pipe] = (process, trials)
            pipe.send_bytes(payload)
        pending = dict(children)
        while pending:
            for pipe in wait(pending):
                process, trials = pending[pipe]
                try:
                    message = json.loads(pipe.recv_bytes(_COARSE_MEMBER_BYTES))
                except (EOFError, OSError):
                    interrupted.append("terminal_missing")
                    del pending[pipe]
                    continue
                terminal = set(message)
                if terminal in ({"done", "cpu"}, {"frozen_failure", "cpu"}, {"error", "cpu"}):
                    cpu = message["cpu"]
                    try:
                        exit_code = process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        exit_code = None
                    if (exit_code != 0 or ("done" in message and (message["done"] is not True or trials))
                            or type(cpu) not in (int, float) or not math.isfinite(cpu) or cpu < 0):
                        interrupted.append("terminal_incomplete")
                    else:
                        child_cpu += cpu
                        if "error" in message:
                            interrupted.append(message["error"])
                        elif "frozen_failure" in message:
                            failures.append(message["frozen_failure"])
                    del pending[pipe]
                    continue
                if terminal != {"trial", "result"} or message["trial"] not in trials:
                    raise OSError("coarse_worker_member_identity")
                trial, result = message["trial"], message["result"]
                if result["candidate"] != trial:
                    raise OSError("coarse_worker_result_identity")
                emit(trial, result)
                trials.remove(trial)
                pipe.send_bytes(core.digest(result).encode())
        if interrupted:
            raise OSError("coarse_worker_interrupted:" + ",".join(sorted(set(interrupted))))
        if failures:
            raise _CoarseFrozenFailure(sorted(failures)[0])
        return child_cpu
    finally:
        for pipe, (process, _) in children.items():
            pipe.close()
            if process.poll() is None:
                process.kill()
            process.wait()


def _coarse_worker_limit(root, request):
    coarse = request["coarse"]
    if "workers" not in coarse:
        return 1
    try:
        import throughput
    except ImportError:
        return 1
    current = throughput.guard(root)
    level = current.get("effective_level")
    if current["ok"] is not True or level not in ("中", "满"):
        return 1
    sources = current["resource_sources"]
    container = sources["container"]
    if not isinstance(container, dict) or container.get("state") != "OBSERVED":
        return 1
    room, maximum = (container.get(k) for k in ("memory_headroom_bytes", "memory_max_bytes"))
    vm_room, vm_total = (sources.get(k) for k in ("system_memory_available_bytes", "system_memory_total_bytes"))
    if any(type(value) is not int or value <= 0 for value in (room, maximum, vm_room, vm_total)):
        return 1
    budget = math.floor(current["cpu_capacity"] * throughput.LEVELS[level]["cpu_target_pct"] / 100)
    vm_cpus, vm_cpu = sources.get("cpu", {}).get("visible_cores"), sources.get("system_cpu_pct")
    if not all(type(value) in (int, float) and math.isfinite(value) for value in (vm_cpus, vm_cpu)):
        return 1
    spare = math.floor(vm_cpus * (1 - vm_cpu / 100))
    per_worker = coarse["worker_memory_bytes"]
    limit = min(coarse["workers"], budget, spare, min(room, vm_room) // per_worker)
    for workers in range(limit, 1, -1):
        cost = workers * per_worker
        fraction = min((room - cost) / maximum, (vm_room - cost) / vm_total)
        projected = dict(current, memory_available_fraction=fraction)
        if throughput.decide(projected, level=level)["ok"]:
            return workers
    return 1


COARSE_KIND = "NATIVE_GENERATED_COARSE_V1"
COARSE_WAIT = "WAIT_COARSE_PREPARATION"


def _coarse_rows(rows, pending):
    """Expand verified block membership for the same generator's dedup reader."""
    for row in rows:
        body = row.get("result", {})
        if isinstance(body, dict) and body.get("kind") == COARSE_KIND:
            block = row["experiment_id"]
            state = body["state"]
            if not research._offline_record_digest_valid(row):
                raise ValueError("coarse_block_record_digest")
            if state == "READY":
                if block in pending:
                    raise ValueError("coarse_block_duplicate_ready")
                pending[block] = row
                for trial in body["members"]:
                    yield {"trial_id": trial, "status": "READY"}
            elif state in ("DECIDED", "FAILED"):
                pending.pop(block, None)
        yield row


def _coarse_scan(root):
    """Capture a complete append-only prefix without holding the writer lock to parse it."""
    journal = root / "records/qfthin_research.jsonl"
    with core.lock(root / "state/.core-write.lock"):
        try:
            stream = journal.open("rb")
        except FileNotFoundError:
            return
        limit = os.fstat(stream.fileno()).st_size
    with stream:
        remaining = limit
        while remaining:
            raw = stream.readline(min(remaining, core.MAX_STATE + 1))
            if not raw.endswith(b"\n") or len(raw) > core.MAX_STATE:
                raise ValueError("coarse_journal_prefix_incomplete")
            row = json.loads(raw)
            if type(row) is not dict:
                raise ValueError("journal_record_object")
            remaining -= len(raw)
            yield row


def _coarse_wait(root, state, **details):
    with core.snapshot_writes(root, wait=False):
        core.observe_changed(root, nr_evaluation=dict(state=state, **details))


def _coarse_seal(root, path, value):
    raw = core.canonical(value) + b"\n"
    with core.snapshot_writes(root):
        core.exclusive(path, raw)
    return dict(path=str(path), bytes=len(raw), sha256=sha256(raw).hexdigest())


def _coarse_next(root, request, scope, request_sha, current, campaign, universe):
    """Reserve one finite page. A committed READY also retains its continuation."""
    if current.get("stop"):
        return None
    prior = current.get("cursor")
    cursor = _restore_cursor(root, scope, prior)
    rows = _coarse_rows(_coarse_scan(root), {})
    page = generator.generate_page(campaign, universe, rows, cursor=cursor, limit=request["coarse"]["block_size"])
    specs = {}
    rejected = []
    for candidate in page["candidates"]:
        trial = candidate["trial_id"]
        if candidate["status"] == "DATA_PENDING":
            # These gaps are properties of this frozen campaign. A later
            # evidenced campaign can still offer this ID, since only members
            # admitted below enter the trial dedup reader.
            rejected.append(dict(trial=trial, reason="FROZEN_DATA_GAP",
                                 reasons=candidate["data_pending_reasons"]))
            continue
        if candidate["status"] != "PROPOSED":
            _coarse_wait(root, "WAIT_GENERATED_INPUT", trial=trial, reasons=candidate["data_pending_reasons"])
            return COARSE_WAIT
        template = request["templates"].get(candidate["symbol"])
        if template is None:
            rejected.append(dict(trial=trial, reason="NO_TEMPLATE_IN_FROZEN_SCOPE"))
            continue
        try:
            from_candidate(candidate)
        except ValueError:
            rejected.append(dict(trial=trial, reason="UNSUPPORTED_FROZEN_RECIPE"))
            continue
        spec = _prepare(root, candidate, template, campaign["source_cutoff"], request_sha)
        if spec is None:
            _coarse_wait(root, "WAIT_GENERATED_INPUT", trial=trial, reasons=["PREPARATION_UNREADY"])
            return COARSE_WAIT
        specs[trial] = spec
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        scanned = page["scanned_total"]
        updated = dict(scope=scope, cursor=_store_cursor(root, scope, prior, page),
                       scanned=scanned, emitted=page["emitted_total"],
                       stop="FROZEN_CAMPAIGN_SCANNED" if page["next_cursor"] is None else None)
        origin = None
        if specs or rejected:
            block = "cb1_" + core.digest([scope, scanned, list(specs), rejected])
            ready = dict(cursor=updated, members=specs, rejected=rejected,
                         minimum_trades=campaign["selection"]["minimum_trades"])
            raw = core.canonical(ready) + b"\n"
            if len(raw) > core.MAX_STATE:
                raise ValueError("coarse_ready_bound")
            pin = _coarse_seal(root, root / "records" / block / "READY.json", ready)
            origin = research.append_trial(root, block, dict(kind=COARSE_KIND, state="READY",
                scope=scope, scanned=scanned, ready=pin, members=list(specs), registered_at=core.now()))
        core.atomic(root / SCAN_STATE, updated)
    return origin


def _coarse_plan(root, origin):
    ref = origin["result"]["ready"]
    base = paths._safe(root, "records/" + origin["experiment_id"])
    if ref["path"] != str(base / "READY.json"):
        raise ValueError("coarse_ready_path")
    value = _read(root, ref)
    if (list(sorted(value["members"])) != list(sorted(origin["result"]["members"]))
            or value["cursor"]["scope"] != origin["result"]["scope"]
            or value["cursor"]["scanned"] != origin["result"]["scanned"]):
        raise ValueError("coarse_ready_membership")
    return base, value


def _coarse_link(origin, previous, row):
    body = row["result"]
    transitions = {"READY": ("RUNNING",), "RUNNING": ("RESULT", "FAILED"),
                   "RESULT": ("DECIDED",)}
    if (row.get("correction_of") != previous["record_id"]
            or not research._offline_record_digest_valid(row)
            or body["kind"] != COARSE_KIND
            or body["registration_record_id"] != origin["record_id"]
            or body["state"] not in transitions.get(previous["result"]["state"], ())
            or (body["state"] == "DECIDED" and body["result"] != previous["record_id"])):
        raise ValueError("coarse_lifecycle_changed")


def _coarse_latest(root, origin):
    state = origin
    for row in _coarse_scan(root):
        if row.get("experiment_id") != origin["experiment_id"] or row == origin:
            continue
        _coarse_link(origin, state, row)
        state = row
    return state


def _coarse_result(root, origin, base, plan, *, workers=1):
    """Resume only the missing members of the same READY, using the original SDK."""
    state = _coarse_latest(root, origin)
    if state["result"]["state"] in ("DECIDED", "FAILED"):
        return state
    binding = dict(kind=COARSE_KIND, registration_record_id=origin["record_id"])
    name = origin["experiment_id"]
    if state["result"]["state"] == "READY":
        state = research.append_trial(root, name, dict(binding, state="RUNNING", started_at=core.now()),
                                     correction_of=state["record_id"])
    by_trial = {}

    def known(trial):
        path = base / "members" / (trial + ".json")
        if not path.is_file():
            return False
        doc = json.loads(history._regular(path, 64_000_000))
        result = doc["value"]
        if (doc["sha256"] != core.digest(result) or result["candidate"] != trial
                or doc["registration_record_id"] != origin["record_id"]):
            raise _CoarseFrozenFailure("coarse_member_result_changed")
        by_trial[trial] = dict(trial=trial, state=result["state"], trades=len(result["trades"]),
            costs=result["costs"], path=str(path), sha256=core.file_hash(path))
        return True

    def emit(trial, result):
        path = base / "members" / (trial + ".json")
        document = dict(registration_record_id=origin["record_id"], value=result, sha256=core.digest(result))
        if len(core.canonical(document)) + 1 > 64_000_000:
            raise ValueError("coarse_member_result_bound")
        _coarse_seal(root, path, document)
        known(trial)

    def decide(row):
        return research.append_trial(root, name, dict(binding, state="DECIDED", result=row["record_id"],
            decision="COARSE_DEVELOPMENT_ONLY"), correction_of=row["record_id"], stamp_decided_at=True)

    if state["result"]["state"] == "RESULT":
        summary = _read(root, state["result"]["output"])
        if (not all(known(trial) for trial in plan["members"])
                or summary["members"] != [by_trial[key] for key in sorted(by_trial)]):
            raise ValueError("coarse_result_members_changed")
        return decide(state)

    wall, cpu = time.monotonic(), time.process_time()
    worker_cpu = 0.0
    try:
        with TemporaryDirectory(prefix="qf-native-coarse-") as stage:
            scratch = Path(stage)
            local_journal = scratch / "records/qfthin_research.jsonl"
            local_journal.parent.mkdir()
            local_journal.touch()
            (scratch / "state").mkdir()
            groups = {}
            for trial, spec in plan["members"].items():
                if known(trial):
                    continue
                # The ordinary immutable stage is temporary here. Frozen sources
                # and data are the original pins, and a coarse run never creates
                # a single-candidate child or claims its fine-evaluation namespace.
                context = history._build(scratch, trial, spec, admit=False)
                native_request = context["request"]
                cache = context["cache"]
                port = context["cache_port"]
                cache_key = (port, cache.sha256, cache.freeze_sha256, cache.ledger_sha256)
                _, batches = groups.setdefault(cache_key, (cache, {}))
                key = core.digest(_configured_member(native_request)[2])
                batches.setdefault(key, []).append(native_request)
            for (port, *_), (cache, batches) in groups.items():
                server = public_market_proxy_v1.Server(("127.0.0.1", port), cache)
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    requests = list(batches.values())
                    if workers > 1 and sum(map(len, requests)) > 1:
                        worker_cpu += _evaluate_parallel(requests, minimum_trades=plan["minimum_trades"],
                                                         emit=emit, workers=workers)
                    else:
                        for batch in requests:
                            _evaluate_block(batch, minimum_trades=plan["minimum_trades"],
                                            has_result=by_trial.__contains__, emit=emit)
                finally:
                    server.shutdown()
                    server.server_close()
                    worker.join()
    except _CoarseFrozenFailure as error:
        # Only fixed-input or fixed-result contract failures use this terminal
        # path. Uncertain I/O and interrupted execution keep the original claim.
        completed = [by_trial[key] for key in sorted(by_trial)]
        unobserved = sorted(set(plan["members"]) - by_trial.keys())
        pin = _coarse_seal(root, base / "FAILURE.json", dict(reason=str(error),
            completed=completed, unobserved=unobserved, economic_result="NOT_OBSERVED_FOR_UNFINISHED_MEMBERS"))
        return research.append_trial(root, name, dict(binding, state="FAILED", failure=pin,
            completed_at=core.now()), correction_of=state["record_id"])
    if set(by_trial) != set(plan["members"]):
        raise ValueError("coarse_block_incomplete")
    # If RESULT publication was interrupted after all member writes, recompute
    # only the summary from the bytes already present. Timings belong to the
    # execution attempt, separate from the reproducible member evidence.
    summary = dict(members=[by_trial[key] for key in sorted(by_trial)], rejected=plan["rejected"],
                   advance=sorted(key for key, value in by_trial.items() if value["state"] == "ADVANCE"),
                   ranking_eligible=False)
    pin = _coarse_seal(root, base / "RESULT.json", summary)
    state = research.append_trial(root, name, dict(binding, state="RESULT", output=pin, completed_at=core.now(),
        wall_seconds=time.monotonic()-wall, process_cpu_seconds=time.process_time()-cpu+worker_cpu),
        correction_of=state["record_id"])
    return decide(state)


def _coarse_survivors(root, scope, block_counts):
    """Read only positive outcomes from intact, terminal blocks of this scope."""
    open_blocks = {}
    for row in _coarse_scan(root):
        body = row.get("result")
        if not isinstance(body, dict) or body.get("kind") != COARSE_KIND:
            continue
        block, state = row["experiment_id"], body["state"]
        if state == "READY" and body["scope"] == scope:
            if block in open_blocks or not research._offline_record_digest_valid(row):
                raise ValueError("coarse_fine_origin")
            open_blocks[block] = row, row
        elif block in open_blocks:
            origin, previous = open_blocks[block]
            _coarse_link(origin, previous, row)
            if state == "DECIDED":
                summary = _read(root, previous["result"]["output"])
                members = {item["trial"]: item for item in summary["members"]}
                for trial in summary["advance"]:
                    member = members[trial]
                    net = Decimal(str(member["costs"]["net_usdt"]))
                    if member["state"] != "ADVANCE" or not net.is_finite() or net <= 0:
                        raise ValueError("coarse_fine_survivor")
                    yield -net, trial, origin, row, member
            if state in ("DECIDED", "FAILED"):
                block_counts[state] += 1
                del open_blocks[block]
            else:
                open_blocks[block] = origin, row
    if open_blocks:
        raise ValueError("coarse_fine_scope_unsettled")


def _coarse_fine_plan(root, trial, origin, decided, member):
    base, ready = _coarse_plan(root, origin)
    member_path = base / "members" / (trial + ".json")
    if member["path"] != str(member_path) or member["trades"] < ready["minimum_trades"]:
        raise ValueError("coarse_fine_member_binding")
    evidence = history.pinned(dict(path=str(member_path), bytes=member_path.stat().st_size,
                                   sha256=member["sha256"]), limit=64_000_000)
    with evidence.open("rb") as stream:
        raw = stream.read(64_000_001)
    if len(raw) > 64_000_000 or core.digest(raw) != member["sha256"]:
        raise ValueError("historical_input_changed")
    finished = json.loads(raw)
    value = finished["value"]
    if (finished["registration_record_id"] != origin["record_id"]
            or finished["sha256"] != core.digest(value) or value["candidate"] != trial
            or value["state"] != "ADVANCE" or len(value["trades"]) != member["trades"]
            or value["costs"] != member["costs"]):
        raise ValueError("coarse_fine_member_result")
    spec = ready["members"][trial]
    plan = _read(root, spec["inputs"]["plan"])
    plan["counts_as_new_hypothesis"] = False
    return trial, spec, plan, decided["record_id"], member


def _coarse_register_fine(root, trial, spec, plan, parent, member):
    recipe = history.recipe_key(spec)
    for row in _coarse_scan(root):
        if row.get("experiment_id") == trial:
            if (row["result"].get("state") != "READY" or not research._offline_record_digest_valid(row)
                    or history.recipe_key(row["result"]["spec"]) != recipe):
                raise ValueError("coarse_fine_existing_registration")
            return "EXISTING"
    directory = paths._safe(root, f"records/{trial}/fine_from_coarse/{parent}")
    pin = _coarse_seal(root, directory / "PLAN.json", plan)
    new = dict(spec, inputs={"plan": pin}, hypothesis=f"Fine repeat of coarse decision {parent}")
    if history.recipe_key(new) != recipe:
        raise ValueError("coarse_fine_recipe_changed")
    _coarse_seal(root, directory / "FINE_SOURCE.json",
                 dict(block_decision=parent, member=member, plan=pin))
    return "REGISTERED" if _register(root, trial, new) is not None else "RECIPE_EXISTS"


def _coarse_fine_handoff(root, scope, current, campaign):
    # Rank only within the frozen development scope, and use its existing
    # survivor budget. Fine repetitions do not create new hypotheses.
    limit = campaign["selection"]["maximum_survivors"]
    if type(limit) is not int or limit < 1:
        raise ValueError("coarse_fine_selection_limit")
    block_counts = {"DECIDED": 0, "FAILED": 0}
    winners = nsmallest(limit, _coarse_survivors(root, scope, block_counts), key=lambda item: item[:2])
    plans = [_coarse_fine_plan(root, trial, origin, decided, member)
             for _, trial, origin, decided, member in winners]
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        count = sum(_coarse_register_fine(root, *plan) == "REGISTERED" for plan in plans)
        core.atomic(root / SCAN_STATE, dict(current, fine_handoff_complete=True))
        core.observe(root, nr_evaluation=dict(state="COARSE_FINE_HANDOFF",
            selected=len(winners), registered=count, settled_blocks=block_counts, ranking_eligible=False))
    return SCAN_ADVANCED


def _validate_coarse_request(request):
    # The request digest belongs to the original coarse scope. Set worker
    # options only on a new frozen scope or a successor, after old claims settle.
    if (type(request) is not dict
            or set(request) - {"successor_request"} != {"campaign", "universe", "templates", "coarse"}
            or type(request["coarse"]) is not dict
            or set(request["coarse"]) not in ({"block_size"}, {"block_size", "workers", "worker_memory_bytes"})
            or type(request["templates"]) is not dict
            or type(request["coarse"]["block_size"]) is not int or request["coarse"]["block_size"] < 2):
        raise ValueError("coarse_campaign_fields")
    if "workers" in request["coarse"] and any(
            type(request["coarse"][name]) is not int or request["coarse"][name] < 1
            for name in ("workers", "worker_memory_bytes")):
        raise ValueError("coarse_worker_budget")


def _coarse_advance_scope(root, request, request_sha, scope):
    if research.next_registered_evaluation(root) is not None:
        return None  # Finish the original fine work before using the next frozen scope.
    following = _read(root, request["successor_request"])
    _validate_coarse_request(following)
    if following["campaign"]["sha256"] == request["campaign"]["sha256"]:
        raise ValueError("coarse_successor_unchanged_campaign")
    campaign = _read(root, following["campaign"])
    if datetime.fromisoformat(campaign["source_cutoff"].replace("Z", "+00:00")) > datetime.now(timezone.utc):
        _coarse_wait(root, "WAIT_COARSE_SUCCESSOR_INPUT", scope=scope, source_cutoff=campaign["source_cutoff"])
        return COARSE_WAIT
    _read(root, following["universe"])
    for template in following["templates"].values():
        _read(root, template)
    pointer = paths._safe(root, REQUEST)
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        if core.file_hash(pointer) != request_sha:
            raise ValueError("coarse_successor_request_changed")
        core.atomic(pointer, following)
        core.observe(root, nr_evaluation=dict(state="COARSE_SUCCESSOR_ACTIVATED", previous_scope=scope,
            request_sha256=core.file_hash(pointer)))
    return SCAN_ADVANCED


def _coarse_locked(root, request, request_sha):
    """Keep at most one prepared successor while the current block runs."""
    from producer import runtime_context_v1

    _validate_coarse_request(request)
    scope = core.digest([request_sha, os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")])
    current = core.load(root / SCAN_STATE, {})
    pending = {}
    for _ in _coarse_rows(_coarse_scan(root), pending):
        pass
    if any(row["result"]["scope"] != scope for row in pending.values()):
        _coarse_wait(root, "WAIT_COARSE_ORIGINAL_SCOPE", blocks=list(pending), requested_scope=scope)
        return COARSE_WAIT
    if current.get("scope") != scope:
        current = {}
    if pending:
        newest = next(reversed(pending.values()))
        _, ready = _coarse_plan(root, newest)
        if ready["cursor"]["scanned"] > current.get("scanned", 0):
            current = ready["cursor"]
    if (root / "records/qfthin_research.jsonl").is_file() and history.other_running(root, None):
        return None
    settled = not pending and current.get("stop") == "FROZEN_CAMPAIGN_SCANNED"
    completed = settled and current.get("fine_handoff_complete") is True
    if completed and "successor_request" not in request:
        return None
    if not runtime_context_v1.execution_guard(root)["ok"]:
        return None
    if completed:
        return _coarse_advance_scope(root, request, request_sha, scope)
    campaign = _read(root, request["campaign"])
    if datetime.fromisoformat(campaign["source_cutoff"].replace("Z", "+00:00")) > datetime.now(timezone.utc):
        return None
    if settled:
        return _coarse_fine_handoff(root, scope, current, campaign)
    universe = _read(root, request["universe"])
    next_block = None
    if not pending:
        origin = _coarse_next(root, request, scope, request_sha, current, campaign, universe)
        if origin == COARSE_WAIT:
            return COARSE_WAIT
        if origin is None:
            return SCAN_ADVANCED
        base, ready = _coarse_plan(root, origin)
        current = ready["cursor"]
    else:
        origin = next(iter(pending.values()))
        base, ready = _coarse_plan(root, origin)
    with ThreadPoolExecutor(max_workers=1) as preparation:
        if len(pending) < 2 and not current.get("stop"):
            next_block = preparation.submit(_coarse_next, root, request, scope, request_sha, current, campaign, universe)
        final = _coarse_result(root, origin, base, ready, workers=_coarse_worker_limit(root, request))
        following = next_block.result() if next_block is not None else None
    observation = dict(state="COARSE_BLOCK_"+final["result"]["state"], result_record_id=final["record_id"],
        block=origin["experiment_id"], ready_members=len(ready["members"]),
        prepared_successor=following["experiment_id"] if isinstance(following, dict) else None,
        successor_state=following if following == COARSE_WAIT else None)
    with core.snapshot_writes(root):
        core.observe(root, nr_evaluation=observation)
    return SCAN_ADVANCED
