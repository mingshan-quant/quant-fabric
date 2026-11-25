"""Turn frozen generated rule candidates into the existing native READY journal."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import math
import os
import re

import continuing_plan as paths
import research_generator as generator
import supply_core as core
from producer import freqai_historical_run as history, freqai_research as research
from producer import node_runtime_v1, public_market_proxy_v1, research_funding_clock
from producer.historical_return_strategy import from_candidate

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
    return json.loads(_pin(pin, limit=core.MAX_STATE).read_bytes())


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
    rows = _campaign_rows(root, journal, request_sha, latest) if journal.is_file() else ()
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
