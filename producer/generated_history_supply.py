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
    sources = history.pinned_sources(Path(history.__file__).resolve().parents[1], plan["source_files"])
    if Path(research_funding_clock.__file__).resolve() != sources["producer/research_funding_clock.py"]:
        raise ValueError("historical_raw_funding_source")
    data = Path(plan["datadir"])
    if not data.is_absolute() or paths._safe(root, data) != data:
        raise ValueError("generated_history_datadir")
    stem = pair.replace("/", "_").replace(":", "_")
    expected_files = {f"{stem}-{suffix}.json.gz" for suffix in
                      ("1h-futures", "1h-mark", "1h-funding_rate")}
    if (set(plan["data_files"]) != expected_files
            or identity["data_sha256"] != {name: pin["sha256"] for name, pin in plan["data_files"].items()}):
        raise ValueError("generated_history_template_data")
    for name, pin in plan["data_files"].items():
        path = paths._safe(data, f"futures/{name}")
        _pin(dict(pin, path=str(path)), limit=2_000_000_000)
    if plan["raw_funding_manifest"]["path"] != str(paths._safe(data, "MANIFEST.json")):
        raise ValueError("generated_history_funding_path")
    manifest = _read(data, plan["raw_funding_manifest"])
    try:
        research_funding_clock.make_binding(data, manifest, [pair])
    except ValueError as error:
        if str(error) == "research_funding_source_changed":
            receipt = manifest["download_receipt"]["funding_completion"][f"{stem}-1h-funding_rate.json"]
            for page in receipt["pages"]:
                paths._safe(data, page["path"]).stat()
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
    """Offer one original READY item, without a new queue or process."""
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


def _refill_locked(root, raw, request_sha):
    scope = core.digest([request_sha, os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")])
    current = core.load(root / SCAN_STATE, {})
    if current.get("scope") != scope:
        current = {}
    _require_unpaused(root)
    if previous_trial := current.get("last_trial"):
        previous, _ = research._offline_records(root, [previous_trial])
        last_state = previous[previous_trial]["latest"]["result"]["state"]
        if last_state not in {"DECIDED", "FAILED"}:
            return None
        if last_state == "FAILED" or current.get("stop"):
            with core.snapshot_writes(root, wait=False):
                _require_unpaused(root)
                state = dict(current, last_trial=None)
                if last_state == "FAILED":
                    state.update(stop="GENERATED_TRIAL_FAILED", failed_trial=previous_trial)
                core.atomic(root / SCAN_STATE, state)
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

    cursor = current.get("cursor")
    rows = core.journal_rows(journal) if journal.is_file() else ()
    page = generator.generate_page(campaign, universe, rows, cursor=cursor, limit=1)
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
        state = dict(scope=scope, cursor=page["next_cursor"], stop=stop,
                     scanned=page["scanned_total"], emitted=page["emitted_total"],
                     rejected_count=rejected_count, unmatched_count=unmatched_count,
                     last_trial=result["experiment_id"] if result is not None else None)
        if rejected is not None:
            state["last_rejected"] = rejected
        if len(core.canonical(state)) + 1 > core.MAX_STATE:
            state.update(stop="FROZEN_CURSOR_BOUND", cursor=None)
        core.atomic(root / SCAN_STATE, state)
    return result
