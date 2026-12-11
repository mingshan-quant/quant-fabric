"""Turn frozen generated rule candidates into the existing native READY journal."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from heapq import nsmallest
from itertools import chain
from pathlib import Path
import gzip
from io import BytesIO
import json
import math
import os
import re
import tarfile
from tempfile import TemporaryDirectory
import threading
import time

import numpy as np

import continuing_plan as paths
import research_allocation as allocation_rules
import research_generator as generator
import supply_core as core
from producer import freqai_historical_run as history, freqai_research as research
from producer import historical_return_strategy, node_runtime_v1, public_market_proxy_v1, research_funding_clock
from producer.backtest_observation import _terminal_open_only, precise_sdk_json_candles
from producer.historical_return_strategy import (
    QFHistoricalReturn, cost_breakdown, from_candidate,
)

REQUEST = "freeze/native_generated_campaign.json"
SCAN_STATE = "state/native_generated_supply.json"
SCAN_ADVANCED = "SCAN_ADVANCED"
MEMBERS_PER_CHUNK = 4096
DIGEST_BYTES = 32
GENERATOR_CURSOR = "research_generator_cursor/v1"
NATIVE_CURSOR = "native_generated_cursor/v2"
CURSOR_REFERENCE = "native_generated_cursor_ref/v1"
AUTOMATIC_SPACE = "native_generated_space/v2"
STREAM_SELECTION = "PROFILE_CAPPED_STREAM_NET_RANK"


class _Paused(Exception):
    """A pause observed at either publication boundary keeps the candidate next."""


class _ArchiveUnavailable(Exception):
    """A pinned source cannot supply this market, even after another read."""


class _ArchiveReserved(Exception):
    """Keep this slot pending while another independent archive can proceed."""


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


def _reserved_window_wait(root, reserved, spans, scope):
    interval = paths.research_reserved_overlap(reserved, spans)
    if interval is None:
        return False
    _coarse_wait(root, "WAIT_GENERATED_RESERVED_WINDOW", scope=scope, reserved_interval=interval)
    return True


def _campaign_spans(campaign):
    return [tuple(datetime.fromisoformat(window[key].replace("Z", "+00:00")) for key in ("start", "end"))
            for window in campaign["split"]["windows"]]


def _prepare(root, candidate, template, as_of, campaign_sha, *, reserved, scope, covered_inputs=None):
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
    warmup = plan["warmup_bars"]
    if not history._generated_warmup_valid(warmup, settings, candidate["frozen_context"]):
        return None
    if reserved and _reserved_window_wait(root, reserved, [history.generated_input_span(plan)], scope):
        return COARSE_WAIT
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
    # Every member still verifies the current source/data hashes above. A
    # block may reuse coverage only for the same frozen template and cutoff;
    # parameters keep their own warmup, funding and candidate checks.
    coverage_key = core.digest([template, as_of])
    if covered_inputs is None or coverage_key not in covered_inputs:
        history._trend_history_coverage(data, plan, as_of, required_warmup=warmup)
        if covered_inputs is not None:
            covered_inputs.add(coverage_key)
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
    # Preserve immutable evaluator inputs and the original source attribution.
    keys = ("grammar_version", "expression", "observation_clock_seconds",
            "holding_rule", "baseline", "universe_rule", "symbol",
            "decision_delay_seconds", "data_visibility_policy", "candidate_id",
            "trial_id", "frozen_context", "cross_sectional", "status", "data_pending_reasons")
    legacy_candidate = {k: candidate[k] for k in keys}
    if "dependency_membership_intervals" in candidate:
        legacy_candidate["dependency_membership_intervals"] = candidate["dependency_membership_intervals"]
    candidate_original = dict(legacy_candidate, family_id=candidate["family_id"],
                              source_ref=candidate["source_ref"])
    if "family_provenance" in candidate:
        candidate_original["family_provenance"] = candidate["family_provenance"]
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        try:
            plan["generated_candidate"] = freeze("candidate.json", candidate_original)
        except ValueError as error:
            if str(error) != "exclusive_output_conflict:candidate.json":
                raise
            # An interrupted legacy writer may already have sealed this exact
            # candidate and plan. Reuse their original bytes and digest.
            plan["generated_candidate"] = freeze("candidate.json", legacy_candidate)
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



def _coarse_panel_recipes(coarse):
    from producer import runtime_context_v1

    image = runtime_context_v1.configured_engine()[1]
    base = dict(coarse["recipe"], engine_manifest_digest=image["manifest_digest"],
        public_metadata_sha256=os.environ["QF_PUBLIC_METADATA_SHA256"],
        data_sha256={name: pin["sha256"] for name, pin in coarse["data_files"].items()})
    recipes = {}
    for multiplier in (1, 2):
        identity = dict(base, fee_per_side=float(Decimal(str(base["fee_per_side"])) * multiplier))
        name = "coarse-panel-" + research.digest(dict(backend="NATIVE_RULE_BACKTEST", recipe=identity))
        recipes[name] = (multiplier, identity)
    return recipes

def _terminal_replay_records(root, names):
    try:
        rows, _ = research._offline_records(root, names, selection_only=True)
    except ValueError as error:
        if str(error) == "offline_experiment_not_registered":
            return None
        raise
    if set(rows) != set(names) or any(
            row["latest"]["result"]["state"] not in ("DECIDED", "FAILED") for row in rows.values()):
        return None
    return {name: row["latest"]["record_id"] for name, row in rows.items()}


def _coarse_panel_settled(root, originals):
    """Allow another book only after the original fee pair is terminal."""
    origin = dict(originals, fee_multiplier=1)
    prior = history.coarse_panel_inputs(origin)
    bundle = Path(originals["packet"]["path"]).parent
    journal = root / "records/qfthin_research.jsonl"
    if not journal.is_file():
        return False
    by_fee = {}
    for row in core.journal_rows(journal):
        body = row.get("result", {})
        if body.get("kind") != research.OFFLINE_BATCH_KIND or body.get("state") != "READY":
            continue
        spec = body["spec"]
        pin = spec.get("inputs", {}).get("plan")
        if not isinstance(pin, dict) or Path(pin["path"]).parent != bundle:
            continue
        plan = _read(root, pin)
        source = plan["coarse_replay"]
        if any(source[key] != pin for key, pin in originals.items()):
            raise ValueError("coarse_panel_previous_source")
        factor = source["fee_multiplier"]
        if factor in by_fee:
            raise ValueError("coarse_panel_previous_duplicate")
        by_fee[factor] = row["experiment_id"]
    expected = {1, 2} if prior["recipe"]["fee_per_side"] else {2}
    names = set(by_fee.values()) if set(by_fee) == expected else set(_coarse_panel_recipes(prior))
    return _terminal_replay_records(root, names) is not None


def receive_coarse_panel(root, stream, packet_sha256, receipt_sha256, *, selection_scope=None):
    """Publish public replay inputs to the existing frozen campaign pointer."""
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1" or not history._host_mode():
        raise ValueError("coarse_panel_resident_required")
    pin_values = {"PACKET.json": packet_sha256, "RECEIPT.json": receipt_sha256}
    if any(not re.fullmatch("[a-f0-9]{64}", value) for value in pin_values.values()):
        raise ValueError("coarse_panel_delivery_identity")
    limit = 64 * 1024 * 1024
    raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError("coarse_panel_delivery_bound")
    members = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:") as archive:
        for member in archive:
            name = member.name
            if (not member.isfile() or not 0 < member.size <= limit or name in members
                    or len(members) >= 512 or name not in pin_values and name not in ('FEE_BINDING.json','FEE_HOST_STATE.json') and not re.fullmatch(
                        r"futures/[A-Z0-9]{1,24}_USDT_USDT-(?:1h|8h)-(?:futures|mark|funding_rate)\.json", name)):
                raise ValueError("coarse_panel_delivery_members")
            data = archive.extractfile(member).read()
            if len(data) != member.size:
                raise ValueError("coarse_panel_delivery_member_length")
            members[name] = data
    if (not set(pin_values) <= members.keys()
            or any(sha256(members[name]).hexdigest() != pin for name, pin in pin_values.items())):
        raise ValueError("coarse_panel_delivery_input_changed")
    packet = json.loads(members["PACKET.json"])
    receipt=json.loads(members['RECEIPT.json']);attempt=receipt.get('attempt_start') or {}
    fee_pins={'FEE_BINDING.json':attempt.get('fee_binding_sha256'),
              'FEE_HOST_STATE.json':attempt.get('fee_host_state_sha256')}
    if any(value is not None for value in fee_pins.values()):
        if any(type(pin)is not str or not re.fullmatch('[a-f0-9]{64}',pin)
               or name not in members or sha256(members[name]).hexdigest()!=pin for name,pin in fee_pins.items()):
            raise ValueError('coarse_panel_fee_evidence_changed')
        pin_values.update(fee_pins)
    elif any(name in members for name in fee_pins):
        raise ValueError('coarse_panel_fee_evidence_unexpected')
    if (type(packet) is not dict or selection_scope not in (None, "DEVELOPMENT_FINE_ONLY")
            or packet.get("selection_scope") != selection_scope):
        raise ValueError("coarse_panel_delivery_selection_scope")
    root = Path(root).resolve()
    parent = paths._safe(root, "freeze/coarse-books")
    bundle = parent / packet_sha256
    originals = {key: dict(path=str(bundle / name), bytes=len(members[name]), sha256=pin_values[name])
                 for key, name in (("packet", "PACKET.json"), ("receipt", "RECEIPT.json"))}
    request = dict(coarse_panel=originals)
    reused = None
    try:
        with core.lock(root / "state/.core-research.lock", wait=False), core.snapshot_writes(root, wait=False):
            _require_unpaused(root)
            pointer = paths._safe(root, REQUEST)
            has_current = pointer.exists()
            current = json.loads(history._regular(pointer, core.MAX_STATE)) if has_current else None
            replacing = has_current and current != request
            if replacing and (type(current) is not dict or set(current) != {"coarse_panel"}
                    or selection_scope is None and not _coarse_panel_settled(root, current["coarse_panel"])):
                return dict(state="WAIT_EXISTING_FINE_CAMPAIGN", packet_sha256=packet_sha256)
            parent.mkdir(exist_ok=True)
            with TemporaryDirectory(prefix=".incoming-book-", dir=parent) as location:
                partial = Path(location) / "book"
                for name, value in members.items():
                    core.exclusive(partial / name, value, single_link=True)
                checks = {key: dict(pin, path=str(partial / Path(pin["path"]).name))
                          for key, pin in originals.items()}
                coarse = history.coarse_panel_inputs(dict(checks, fee_multiplier=1))
                expected = {"futures/" + name: pin for name, pin in coarse["data_files"].items()}
                if set(members) != set(expected) | set(pin_values):
                    raise ValueError("coarse_panel_delivery_data_set")
                for name, pin in expected.items():
                    value = members[name]
                    if len(value) != pin["bytes"] or sha256(value).hexdigest() != pin["sha256"]:
                        raise ValueError("coarse_panel_delivery_data_pin")
                if (selection_scope is not None and current != request
                        and (root / "records/qfthin_research.jsonl").is_file()):
                    reused = _terminal_replay_records(root, set(_coarse_panel_recipes(coarse)))
                if replacing and selection_scope is not None and reused is None and not _coarse_panel_settled(
                        root, current["coarse_panel"]):
                    return dict(state="WAIT_EXISTING_FINE_CAMPAIGN", packet_sha256=packet_sha256)
                if bundle.exists():
                    for name, value in members.items():
                        if history._regular(paths._safe(root, bundle / name), len(value)) != value:
                            raise ValueError("coarse_panel_delivery_original_changed")
                else:
                    core._rename_noreplace(partial, bundle)
                    core.sync_directory(parent)
            if current != request and reused is None:
                core.atomic(pointer, request)
    except core.LockBusy:
        return dict(state="WAIT_FINE_PUBLICATION_CONTROL", packet_sha256=packet_sha256, retry_cause="LOCK_BUSY")
    except _Paused:
        return dict(state="WAIT_FINE_PUBLICATION_CONTROL", packet_sha256=packet_sha256)
    reply = dict(state="FINE_COARSE_BOOK_DELIVERED", packet_sha256=packet_sha256,
                 receipt_sha256=receipt_sha256, members=len(members))
    if selection_scope is not None:
        reply["selection_scope"] = selection_scope
    if reused is not None:
        reply["reused_terminal_records"] = reused
    return reply


def _coarse_panel_refill(root, originals):
    """Read an explicitly pinned coarse book into the ordinary offline READY journal."""
    from producer import runtime_context_v1

    if type(originals) is not dict or set(originals) != {"packet", "receipt"}:
        raise ValueError("coarse_panel_originals")
    packet = _read(root, originals["packet"])
    data = Path(originals["packet"]["path"]).parent
    if (not data.is_relative_to(root / "freeze")
            or Path(originals["packet"]["path"]) != data / "PACKET.json"
            or Path(originals["receipt"]["path"]) != data / "RECEIPT.json"):
        raise ValueError("coarse_panel_original_scope")
    _read(root, originals["receipt"])
    packet_id = originals["packet"]["sha256"]
    origin = dict(originals, fee_multiplier=1)
    coarse = history.coarse_panel_inputs(origin)
    completed = coarse["original_completed_at"]
    cutoff = datetime.fromisoformat(completed.replace("Z", "+00:00")) if isinstance(completed, str) else None
    if cutoff is None or cutoff.tzinfo is None or not coarse["span"][1] <= cutoff <= datetime.now(timezone.utc):
        raise ValueError("coarse_panel_original_clock")
    if _reserved_window_wait(root, paths.research_reserved_windows(root), [coarse["span"]], packet_id):
        return COARSE_WAIT
    cache = root / "public-cache"
    freeze = root / "freeze/public_egress.json"
    ledger_pin, freeze_pin = os.environ["QF_PUBLIC_CACHE_LEDGER_SHA256"], os.environ["QF_PUBLIC_FREEZE_SHA256"]
    public = public_market_proxy_v1.FrozenPublicCache(cache, freeze,
        ledger_sha256=ledger_pin, freeze_sha256=freeze_pin)
    if public.sha256 != os.environ["QF_PUBLIC_METADATA_SHA256"]:
        raise ValueError("coarse_panel_public_source")
    cfg = json.loads(history._regular(paths._safe(root, "config/qfthin_bt.json"), 50_000))
    config = runtime_context_v1.execution_config(cfg)
    config["datadir"] = str(data)
    if config["trading_mode"] != "futures" or config["margin_mode"] != "isolated":
        raise ValueError("historical_coarse_trading_mode")

    source = Path(history.__file__).resolve().parents[1]
    names = set(history.SOURCES) - {"producer/freqai_historical_strategy.py",
        "producer/freqai_multi_target_strategy.py", "producer/freqai/QFMultiTargetRegressor.py"}
    names.add("producer/historical_panel_strategy.py")
    manifest_path = source / "NODE_SOURCE_MANIFEST.json"
    if manifest_path.exists() or os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256"):
        installed = node_runtime_v1._local_source_contract(source)["files"]
        source_pins = {name: {key: installed[name.removeprefix("core/")][key]
                       for key in ("bytes", "sha256")} for name in sorted(names)}
    else:
        source_pins = {}
        for name in sorted(names):
            raw = history._regular(source / name, 2_000_000)
            source_pins[name] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())

    data_files = coarse["data_files"]
    base = dict(schema="QF_NATIVE_RULE_HISTORY_V1", counts_as_new_hypothesis=False,
                datadir=str(data), data_files=data_files, base_config=config, source_files=source_pins,
                public_cache_dir=str(cache), public_freeze=str(freeze),
                public_ledger_sha256=ledger_pin, public_freeze_sha256=freeze_pin)
    backend = "NATIVE_RULE_BACKTEST"
    plans = {name: dict(base, recipe_identity=identity,
                       coarse_replay=dict(origin, fee_multiplier=multiplier))
             for name, (multiplier, identity) in _coarse_panel_recipes(coarse).items()}

    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        journal = root / "records/qfthin_research.jsonl"
        if journal.is_file():
            for row in core.journal_rows(journal):
                name = row.get("experiment_id")
                result = row.get("result", {})
                if name not in plans or result.get("state") != "READY":
                    continue
                recipe = history.recipe_key(result["spec"])
                if name != "coarse-panel-" + recipe:
                    raise ValueError("coarse_panel_registration_identity")
                del plans[name]
        if not plans:
            return None
        for filename, pin in data_files.items():
            history.pinned(dict(pin, path=str(data / "futures" / filename)), limit=2_000_000_000)
        registered = 0
        for name, plan in plans.items():
            history.coarse_panel_replay(plan)
            pin = _coarse_seal(root, data / ("plan-" + research.digest(plan) + ".json"), plan)
            spec = dict(backend=backend, hypothesis="Fine replay of coarse question " + packet["question_id"],
                        data_use="SEEN_DEVELOPMENT", as_of=completed, ready_at=completed,
                        source_sha256=source_pins["producer/freqai_research.py"]["sha256"], inputs={"plan": pin})
            if name != "coarse-panel-" + history.recipe_key(spec):
                raise ValueError("coarse_panel_registration_identity")
            registered += _register(root, name, spec) is not None
    return SCAN_ADVANCED if registered else None


def refill(root):
    """Offer one READY item or report that a nonterminal scan page was saved."""
    offline = os.environ.get("QF_NATIVE_TEST_OFFLINE_ONCE") == "1"
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1" or not (offline or history._host_mode()):
        return None
    pointer = paths._safe(root, REQUEST)
    if not pointer.is_file():
        return None
    if offline:
        research._joint_once_loopback()
    with pointer.open("rb") as stream:
        raw = stream.read(core.MAX_STATE + 1)
    if not 0 < len(raw) <= core.MAX_STATE:
        raise ValueError("generated_history_campaign_bound")
    request_sha = sha256(raw).hexdigest()
    try:
        with core.lock(root / "state/.core-research.lock", wait=False):
            request = json.loads(raw)
            if type(request) is dict and set(request) == {"coarse_panel"}:
                return _coarse_panel_refill(root, request["coarse_panel"])
            if not offline:
                return None
            if set(request) in ({"allocation_source"}, {"allocation_source", "allocation_progress"}):
                return _publish_next_allocation(root, request, request_sha, previous_scope=None)
            if set(request) == {"automatic_space"}:
                following = _automatic_request(root, request["automatic_space"], 0)
                return _activate_request(root, request_sha, following, previous_scope=None)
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


def _cursor_payload(root, scope, cursor):
    """Read a compact cursor reference; old inline cursors remain readable."""
    if cursor is None or cursor.get("schema") != CURSOR_REFERENCE:
        return cursor
    pin = cursor.get("payload")
    if (set(cursor) != {"schema", "payload"} or type(pin) is not dict
            or set(pin) != {"path", "bytes", "sha256"}
            or not isinstance(pin["sha256"], str)
            or re.fullmatch(r"[a-f0-9]{64}", pin["sha256"]) is None
            or pin["path"] != str(paths._safe(root,
                f"state/native_generated_cursors/{scope}/{pin['sha256']}.json"))):
        raise ValueError("generated_history_cursor_pin")
    value = _read(root, pin)
    if type(value) is not dict or value.get("schema") not in {GENERATOR_CURSOR, NATIVE_CURSOR}:
        raise ValueError("generated_history_cursor_schema")
    return value


def _seal_cursor(root, scope, cursor):
    """Keep ID tails once, before any READY or mutable cursor can reference them."""
    if cursor is None or cursor.get("schema") == CURSOR_REFERENCE:
        return cursor
    raw = core.canonical(cursor) + b"\n"
    if len(raw) > core.MAX_STATE:
        raise ValueError("generated_history_cursor_bound")
    digest = sha256(raw).hexdigest()
    path = paths._safe(root, f"state/native_generated_cursors/{scope}/{digest}.json")
    core.exclusive(path, raw)
    return dict(schema=CURSOR_REFERENCE,
                payload=dict(path=str(path), bytes=len(raw), sha256=digest))


def _restore_cursor(root, scope, cursor):
    cursor = _cursor_payload(root, scope, cursor)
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
    prior = _cursor_payload(root, scope, prior) or {}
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
    reserved = paths.research_reserved_windows(root)
    if reserved and _reserved_window_wait(root, reserved, _campaign_spans(campaign), scope):
        return COARSE_WAIT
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
                prepared = _prepare(root, candidate, template, as_of, request_sha, reserved=reserved, scope=scope)
            except (ValueError, KeyError, TypeError) as exc:
                rejected_count += 1
                rejected = dict(trial_id=candidate["trial_id"], symbol=candidate["symbol"],
                                error_type=type(exc).__name__, reason=str(exc)[:180])
            else:
                if prepared == COARSE_WAIT:
                    return COARSE_WAIT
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
    fields = {"lookback_hours", "hold_hours", "threshold", "end"}
    if settings.get("signal_kind") in {"near_high_ratio", "volume_mean_ratio"}:
        fields.add("signal_kind")
    if "entry_windows_ms" in settings:
        fields.add("entry_windows_ms")
    if (set(settings) != fields
            or any(type(settings[k]) is not int or settings[k] < 1 for k in ("lookback_hours", "hold_hours"))
            or type(settings["threshold"]) not in (int, float) or not math.isfinite(settings["threshold"])):
        raise _CoarseFrozenFailure("coarse_member_coordinates")
    common = deepcopy(config)
    for key in ("db_url", "user_data_dir"):
        common.pop(key)
    for key in ("hold_hours", "threshold"):
        common["qf_return_history"].pop(key)
    # signal_kind stays in the shared-indicator identity; only holding and
    # threshold may vary within a prepared block.
    for path_flag in ("--config", "--userdir", "--backtest-directory"):
        if argv.count(path_flag) != 1:
            raise _CoarseFrozenFailure("coarse_native_request")
    flags = zip(argv[3::2], argv[4::2], strict=True)
    common_args = [(k, v) for k, v in flags if k not in ("--config", "--userdir", "--backtest-directory")]
    common_binding = {k: binding[k] for k in ("data_sha256", "strategy_sha256",
        "research_funding_clock", "generated_return_costs", "backtest_valuation_grid")}
    return trial, settings, (common, common_args, common_binding, request["engine"])


_SCREEN_HOUR_MS = 3_600_000


def _screen_funding_between(prefix, entry, exit_):
    """Prefix has leading zero; include settlements strictly after entry to exit."""
    return prefix[np.asarray(exit_) + 1] - prefix[np.asarray(entry) + 1]


def _screen_funding_prefix(stamps, event_stamps, event_values):
    """Keep exact event milliseconds; +1ms after entry belongs to this holding."""
    positions = np.searchsorted(stamps, event_stamps, side="left")
    if np.any(positions >= len(stamps)) or np.any(np.asarray(event_stamps) < stamps[0]):
        raise ValueError("funding event outside supplied price support")
    events = np.zeros(len(stamps))
    np.add.at(events, positions, event_values)
    return np.r_[0.0, events.cumsum()]


# Only this byte-for-byte strategy has been compared against the native SDK.
_SCREEN_STRATEGY_SHA256 = "62bee25370615c976c48417d014d897dfabf84394487e5918c2fa40aebb94642"
_SCREEN_REJECT_MARGIN = Decimal("0.005")
_SCREEN_ENGINE = {"system": "Linux", "machine": "aarch64", "python": "3.14.10", "freqtrade": "2026.10",
          "numpy": "2.5.4", "pandas": "3.0.6", "psutil": "7.2.2", "executable": "/usr/local/bin/python3.14"}


class _ScreenUnsupported(ValueError):
    """A prepared SDK run is outside this comparator's supported scope."""


def _screen_milliseconds(timestamp):
    return int(datetime.fromisoformat(timestamp.replace('Z', '+00:00')).timestamp() * 1000)


def _screen_signal(stamps, candles, settings, start, end):
    if not np.all(np.diff(stamps) == _SCREEN_HOUR_MS):
        raise _ScreenUnsupported('non_contiguous_hourly_candles')
    if not len(stamps) or stamps[0] > start or stamps[-1] < end - _SCREEN_HOUR_MS:
        raise _ScreenUnsupported('incomplete_price_window')
    result = np.zeros(len(stamps), dtype=bool)
    openings = (stamps >= start + _SCREEN_HOUR_MS) & (stamps + settings['hold_hours'] * _SCREEN_HOUR_MS < end)
    if "entry_windows_ms" in settings:
        allowed = np.zeros(len(stamps), dtype=bool)
        for left, right in settings["entry_windows_ms"]:
            allowed |= (stamps >= left) & (stamps < right)
        openings &= allowed
    eligible = np.flatnonzero(openings)
    if not len(eligible):
        return result
    # The strategy shifts to the prior closed bar and Freqtrade consumes the
    # resulting entry flag on the next bar after that signal.
    observed = eligible - 2
    lookback = settings['lookback_hours']
    if observed[0] < lookback:
        raise _ScreenUnsupported('missing_signal_warmup')
    close = candles[:, 3]
    from numpy.lib.stride_tricks import sliding_window_view

    if settings.get('signal_kind') == 'near_high_ratio':
        peaks = sliding_window_view(candles[:, 1], lookback).max(axis=1)
        result[eligible] = close[observed] / peaks[observed - lookback + 1] >= settings['threshold']
    else:
        result[eligible] = close[observed] / close[observed - lookback] - 1 > settings['threshold']
    return result


def _screen_entries(signal, hold):
    possible = np.flatnonzero(signal)
    cursor = 0
    entries = []
    while cursor < len(possible):
        entry = int(possible[cursor])
        entries.append(entry)
        # Native backtesting checks an entry before closing the existing trade
        # on this candle. It can next enter strictly after its exit candle.
        cursor = int(np.searchsorted(possible, entry + hold, side='right'))
    return np.asarray(entries, dtype=np.int64)


def _screen_read_market(context, config, pair):
    import ccxt
    import pandas as pd
    from freqtrade.configuration import TimeRange
    from freqtrade.data.btanalysis.historic_precision import get_tick_size_over_time
    from freqtrade.data.history import load_data
    from freqtrade.enums import CandleType

    data = Path(config['datadir'])
    request = context['request']
    binding = request['binding']
    stem = pair.replace('/', '_').replace(':', '_')
    filename = f'{stem}-1h-futures.json.gz'
    pin = context['plan']['data_files'][filename]
    path = history.pinned(dict(pin, path=str(data / 'futures' / filename)), limit=16_000_000)
    with gzip.open(path, 'rb') as source:
        rows = json.load(source)
    raw_stamps = np.asarray([row[0] for row in rows], dtype=np.int64)
    if not len(raw_stamps) or not np.all(np.diff(raw_stamps) == _SCREEN_HOUR_MS):
        raise _ScreenUnsupported('non_contiguous_hourly_candles')
    argv = request['argv']
    timerange = TimeRange.parse_timerange(argv[argv.index('--timerange') + 1])
    bounds = binding['backtest_valuation_grid']
    if (timerange.startts * 1000 != _screen_milliseconds(bounds['start'])
            or timerange.stopts * 1000 != _screen_milliseconds(bounds['end'])):
        raise _ScreenUnsupported('native_price_timerange')
    startup = config['qf_return_history']['lookback_hours'] + 2
    # Use the same selected candles and monthly tick calculation as
    # Backtesting.load_bt_data, including the original startup range.
    with precise_sdk_json_candles():
        frame = load_data(datadir=data, pairs=[pair], timeframe='1h', timerange=timerange,
                          startup_candles=startup, fail_without_data=True,
                          data_format=config['dataformat_ohlcv'], candle_type=CandleType.FUTURES)[pair]
    dates = pd.DatetimeIndex(frame['date'])
    stamps = np.asarray(dates.as_unit('ms').asi8, dtype=np.int64)
    candles = frame[['open', 'high', 'low', 'close', 'volume']].to_numpy(dtype=float)
    if not len(stamps) or not np.isfinite(candles).all() or (candles[:, :4] <= 0).any():
        raise _ScreenUnsupported('missing_or_invalid_price')
    ticks = get_tick_size_over_time(frame).asof(dates).to_numpy(dtype=float)
    settled = research_funding_clock.load_events(binding['research_funding_clock']['contract']).get(pair)
    if settled is None:
        raise _ScreenUnsupported('missing_market_settlements')
    bounded = [(at, rate * mark) for at, rate, mark in settled if stamps[0] <= at <= stamps[-1]]
    if not bounded:
        raise _ScreenUnsupported('missing_settlements_on_price_grid')
    prefix = _screen_funding_prefix(stamps, *zip(*bounded))
    symbol = pair.split('/')[0] + 'USDT'
    metadata = [row for row in json.loads(context['cache'].raw)['symbols'] if row['symbol'] == symbol]
    if len(metadata) != 1:
        raise _ScreenUnsupported('market_metadata_cardinality')
    market = ccxt.binance({'options': {'defaultType': 'future'}}).parse_market(metadata[0])
    if market['symbol'] != pair:
        raise _ScreenUnsupported('different_market_metadata')
    return stamps, candles, prefix, market, ticks


def _screen_stake(prices, market, desired, reserve):
    limits = market['limits']
    contract = market['contractSize']
    # This models the SDK's 1x isolated long branch, including the -5% minimum
    # stake calculation and wallet's 30% upward adjustment limit.
    min_cost = (limits['cost']['min'] or 0) * contract * min(1.5, reserve / .95)
    min_amount = (limits['amount']['min'] or 0) * contract * prices * reserve
    maximum = np.minimum((limits['cost']['max'] or np.inf) * contract,
                         (limits['amount']['max'] or np.inf) * contract * prices)
    minimum = np.maximum(min_cost, min_amount)
    allowed = (minimum <= 1.3 * desired) & (minimum <= maximum)
    return allowed, np.minimum(np.maximum(desired, minimum), maximum)


def _screen_calculate(config, settings, binding, market_data, minimum_trades):
    from ccxt import ROUND_UP, TICK_SIZE
    from freqtrade.exchange import amount_to_contract_precision, price_to_precision

    kind = settings.get('signal_kind', 'past_return')
    if kind not in {'near_high_ratio', 'past_return'} or config.get('timeframe_detail'):
        raise _ScreenUnsupported('signal_or_detail_timeframe')
    if config.get('protections') or config.get('position_adjustment_enable'):
        raise _ScreenUnsupported('protections_or_position_adjustment')
    stamps, candles, funding, market, historical_ticks = market_data
    if not market['contractSize'] or not market['precision']['amount']:
        raise _ScreenUnsupported('missing_amount_precision')
    start = _screen_milliseconds(binding['backtest_valuation_grid']['start'])
    end = _screen_milliseconds(settings['end'])
    prices = candles[:, 0]
    signal = _screen_signal(stamps, candles, settings, start, end)
    ticks = np.where(np.isnan(historical_ticks), market['precision'].get('price') or np.nan, historical_ticks)
    # Entry rounding precedes stake eligibility in the SDK. Check every
    # signal before applying the unrounded stake limits below.
    for i in np.flatnonzero(signal):
        tick = float(ticks[i])
        price = float(prices[i])
        if not math.isfinite(tick) or tick <= 0 or price_to_precision(price, tick, TICK_SIZE) != price:
            raise _ScreenUnsupported('native_entry_price_precision')
    eligible, amounts = _screen_stake(prices, market, config['stake_amount'],
                               1 + config.get('amount_reserve_percent', .05))
    hold = settings['hold_hours']
    entries = _screen_entries(signal & eligible, hold)
    exits = entries + hold
    # _exit_trade rounds with the tick stored on the opened trade. A tick
    # change between the two bars must not create a false rejection here.
    if any(price_to_precision(float(prices[j]), float(ticks[i]), TICK_SIZE) != float(prices[j])
           for i, j in zip(entries, exits, strict=True)):
        raise _ScreenUnsupported('native_exit_price_precision')
    low = candles[:, 2]
    stoploss = config.get('stoploss', QFHistoricalReturn.stoploss)
    stop_ratio = 1 - abs(stoploss / 1.0)  # The frozen strategy is a 1x long.
    for i, j in zip(entries, exits, strict=True):
        # LocalTrade.adjust_stop_loss rounds a long's stop up at the entry tick.
        stop = price_to_precision(float(prices[i]) * stop_ratio, float(ticks[i]),
                                  TICK_SIZE, rounding_mode=ROUND_UP)
        if low[i:j + 1].min() <= stop:
            raise _ScreenUnsupported('intrabar_stop_scope')
    quantity = np.asarray([amount_to_contract_precision(float(amounts[i] / prices[i]),
                          market['precision']['amount'], TICK_SIZE, market['contractSize']) for i in entries])
    if (quantity <= 0).any():
        raise _ScreenUnsupported('amount_rounds_to_zero')
    opening, closing = prices[entries], prices[exits]
    settlement = -quantity * _screen_funding_between(funding, entries, exits)
    net = quantity * (closing - opening - config['fee'] * (opening + closing)) + settlement
    # With one slot, the sum of all losing fills bounds the free wallet from
    # below. If the largest modeled stake might hit it, retain SDK semantics.
    balance_floor = min(config['dry_run_wallet'], config['available_capital']) + np.minimum(net, 0).sum()
    if balance_floor * config.get('tradable_balance_ratio', .99) <= float(amounts[entries].max(initial=0)):
        raise _ScreenUnsupported('possible_wallet_cap')
    pnl = sum((Decimal(str(round(float(n), 8))) for n in net), Decimal(0))
    verdict = 'INSUFFICIENT' if len(entries) < minimum_trades else 'ADVANCE' if pnl > 0 else 'REJECT'
    return pnl, verdict, list(zip(stamps[entries].tolist(), stamps[exits].tolist(), quantity.tolist()))


def _screen_evaluator_sha256():
    return core.digest([core.file_hash(path) for path in (
        __file__, history.__file__, historical_return_strategy.__file__, research_funding_clock.__file__,
    )])


def _screen_negative(context, config, settings, binding, minimum_trades):
    import ccxt

    if (context["request"]["engine"] != _SCREEN_ENGINE or ccxt.__version__ != "4.5.90"
            or binding["strategy_sha256"] != _SCREEN_STRATEGY_SHA256):
        return None
    if config.get("startup_candle_count", settings["lookback_hours"] + 2) != settings["lookback_hours"] + 2:
        return None
    if settings.get("signal_kind") not in (None, "near_high_ratio"):
        return None
    try:
        market = _screen_read_market(context, config, config["exchange"]["pair_whitelist"][0])
        net, verdict, trades = _screen_calculate(config, settings, binding, market, minimum_trades)
    except _ScreenUnsupported:
        return None
    if verdict == "ADVANCE" or (verdict == "REJECT" and net >= -_SCREEN_REJECT_MARGIN):
        return None
    return dict(state=verdict, net_usdt=str(net), trades=len(trades),
                clocks_sha256=core.digest(trades))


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

    if (freqtrade.__version__ not in ("2026.10", "2026.11") or os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1"
            or sorted(p.name for p in Path("/sys/class/net").iterdir()) != ["lo"]):
        raise _CoarseFrozenFailure("coarse_official_keyless_sdk_required")
    if not requests or type(minimum_trades) is not int or minimum_trades < 1:
        raise _CoarseFrozenFailure("coarse_block_contract")
    if freqtrade.__version__ == "2026.11":
        from producer.runtime_context_v1 import engine_metadata
        measured = engine_metadata()
        if any(request["engine"] != measured or request["binding"]["backtest_observation"].get("engine") != "2026.11"
               for request in requests):
            raise _CoarseFrozenFailure("coarse_official_keyless_sdk_required")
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
        with precise_sdk_json_candles():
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


COARSE_KIND = "NATIVE_GENERATED_COARSE_V1"
COARSE_WAIT = "WAIT_COARSE_PREPARATION"
COARSE_RESERVED_FAILURE = "RESERVED_FAILURE.json"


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
        core.exclusive(path, raw, single_link=True)
    return dict(path=str(path), bytes=len(raw), sha256=sha256(raw).hexdigest())


def _allocated_coarse_page(root, allocation, campaign, universe, rows, block_size):
    """Consume one pinned pilot page within the bounds selected by the allocator."""
    page = _read(root, allocation["page"])
    receipt = page.get("allocation", {})
    arm = receipt.get("selected_arm_id")
    if (page.get("schema") != "research_candidate_page/v1"
            or page.get("registration_status") != "NOT_REGISTERED"
            or page.get("evaluation_status") != "NOT_EVALUATED"
            or receipt.get("schema") != "research_allocation_decision/v1"
            or receipt.get("policy") != "pilot" or type(arm) is not str or not arm):
        raise ValueError("coarse_allocation_page")
    candidates = page["candidates"]
    scanned = page["counts"]["proposed"]
    budget = receipt["scan_budget"]
    ceiling = receipt["pilot_budget"]
    limits = receipt["selected_page_limits"]
    if (any(type(n) is not int for n in (scanned, budget["scanned"], budget["limit"], budget["remaining"],
                                       ceiling["max_scanned"], ceiling["max_candidates"],
                                       limits["candidates"], limits["scan"]))
            or not 0 < len(candidates) <= limits["candidates"] <= min(ceiling["max_candidates"], block_size)
            or not any(candidate["status"] == "PROPOSED" for candidate in candidates)
            or not 0 < scanned <= budget["scanned"] <= budget["limit"] <= ceiling["max_scanned"]
            or budget["remaining"] != budget["limit"] - budget["scanned"]
            or limits["scan"] != budget["remaining"] + scanned):
        raise ValueError("coarse_allocation_budget")

    def earlier(pin):
        previous = _read(root, pin)
        decision = previous.get("allocation", {})
        if (previous.get("schema") != page["schema"]
                or any(decision.get(key) != receipt[key] for key in ("schema", "criterion_id", "work_unit"))):
            raise ValueError("coarse_allocation_previous")
        return previous, decision

    pending = []
    if allocation["previous"] is not None:
        _, prior_decision = earlier(allocation["previous"])
        ranked = {row["arm_id"] for row in receipt["rankings"]}
        pending = list(dict.fromkeys(row["arm_id"] for row in prior_decision["unattempted_arms"]
                                    if row["arm_id"] in ranked))
    if receipt.get("carried_unattempted_arms") != pending:
        raise ValueError("coarse_allocation_previous")

    cursor = None
    if allocation["arm_previous"] is not None:
        earlier_page, _ = earlier(allocation["arm_previous"])
        cursor = _allocation_cursor(earlier_page, arm)
        if cursor is None:
            raise ValueError("coarse_allocation_cursor")
    # Check the selected coordinates and original dedup history before READY.
    # Revalidation is bounded to this page; it may never draw a larger successor.
    checked = generator.generate_page(campaign, universe, rows, cursor=cursor,
                                      limit=limits["candidates"], scan_limit=limits["scan"])
    binding = ("counts", "invalids", "scanned_total", "emitted_total",
               "next_cursor", "space_size", "exhausted", "budget_exhausted")
    # Unrelated rows may change the coverage diagnostic between allocation
    # and admission. Matching candidates must still survive the live dedup.
    def identities(entries):
        return [{key: value for key, value in row.items() if key != "dedup_status"} for row in entries]
    if (any(page.get(key) != checked[key] for key in binding)
            or identities(candidates) != identities(checked["candidates"])):
        raise ValueError("coarse_allocation_page_changed")
    return page, cursor


def _coarse_next(root, request, scope, request_sha, current, campaign, universe):
    """Reserve one finite page. A committed READY also retains its continuation."""
    started = time.monotonic()
    if current.get("stop"):
        return None
    reserved = paths.research_reserved_windows(root)
    if reserved and _reserved_window_wait(root, reserved, _campaign_spans(campaign), scope):
        return COARSE_WAIT
    prior = current.get("cursor")
    rows = _coarse_rows(_coarse_scan(root), {})
    allocation = request.get("allocation")
    block_size = request["coarse"]["block_size"]
    if allocation is None:
        page = generator.generate_page(campaign, universe, rows, cursor=_restore_cursor(root, scope, prior), limit=block_size)
    else:
        try:
            page, prior = _allocated_coarse_page(root, allocation, campaign, universe, rows, block_size)
        except (AttributeError, KeyError, TypeError) as error:
            raise ValueError("coarse_allocation_page") from error
    specs = {}
    rejected = []
    covered_inputs = set()  # At most this page's templates; never retained across blocks.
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
        try:
            spec = _prepare(root, candidate, template, campaign["source_cutoff"], request_sha,
                            reserved=reserved, scope=scope, covered_inputs=covered_inputs)
        except ValueError as error:
            # These are incompatibilities of already frozen inputs, not a market
            # loss. Damaged pins, unknown I/O and resource errors still propagate.
            permanent = {"generated_history_template_recipe", "generated_history_template_pair",
                         "generated_history_template_data", "historical_return_trial_binding",
                         "historical_return_development_window", "historical_return_clock_binding",
                         "historical_return_cost_and_source_binding", "historical_trend_window",
                         "historical_trend_candle_coverage", "historical_trend_funding_events"}
            if "automatic_space" not in request or str(error) not in permanent:
                raise
            rejected.append(dict(trial=trial, reason="FROZEN_PREPARATION_REJECTED", detail=str(error),
                                 economic_result="NOT_EVALUATED", reopen="CORRECTED_FROZEN_INPUTS"))
            continue
        if spec == COARSE_WAIT:
            return COARSE_WAIT
        if spec is None:
            if "automatic_space" in request:
                rejected.append(dict(trial=trial, reason="FROZEN_PREPARATION_UNREADY",
                                     economic_result="NOT_EVALUATED", reopen="CORRECTED_FROZEN_INPUTS"))
                continue
            _coarse_wait(root, "WAIT_GENERATED_INPUT", trial=trial, reasons=["PREPARATION_UNREADY"])
            return COARSE_WAIT
        specs[trial] = spec
    space = request.get("automatic_space")
    if specs and space and "archive_slot" in _read(root, space):
        reused = _reuse_coarse_rejections(root, specs, campaign["selection"]["minimum_trades"], reserved)
        rejected.extend(reused.values())
        for trial in reused:
            del specs[trial]
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        scanned = page["scanned_total"]
        updated = dict(scope=scope, cursor=_store_cursor(root, scope, prior, page),
                       scanned=scanned, emitted=page["emitted_total"],
                       stop="FROZEN_CAMPAIGN_SCANNED" if page["next_cursor"] is None else None,
                       space_size=page["space_size"], space_exhausted=page["exhausted"],
                       budget_exhausted=page["budget_exhausted"],
                       unscanned_coordinates=page["space_size"] - scanned)
        if allocation is not None:
            if core.file_hash(paths._safe(root, REQUEST)) != request_sha:
                raise ValueError("coarse_allocation_request_changed")
            updated.update(stop="FROZEN_CAMPAIGN_SCANNED", allocation_page=allocation["page"])
        if "automatic_space" in request:
            updated["cursor"] = _seal_cursor(root, scope, updated["cursor"])
            updated.update(automatic_space=request["automatic_space"], range_index=request["range_index"])
            prior_state = core.load(root / SCAN_STATE, {})
            updated["preparation_sequence"] = (prior_state.get("preparation_sequence", 0) + 1
                if prior_state.get("automatic_space") == request["automatic_space"] else 1)
            ranges = (dict(prior_state.get("range_summaries", {}))
                      if prior_state.get("automatic_space") == request["automatic_space"] else {})
            summary = {key: updated[key] for key in ("scanned", "emitted", "space_size", "space_exhausted",
                                                     "budget_exhausted", "unscanned_coordinates")}
            summary.update(range_index=request["range_index"],
                prepared_candidates=current.get("prepared_candidates", 0) + len(specs),
                rejected_candidates=current.get("rejected_candidates", 0) + len(rejected))
            ranges[str(request["range_index"])] = summary
            updated.update(range_summaries=ranges, prepared_candidates=summary["prepared_candidates"],
                           rejected_candidates=summary["rejected_candidates"])
            # Keep each profile's own cursor when a waiting profile is passed.
            # The profile set and its budgets remain the original frozen ones.
            if prior_state.get("automatic_space") == request["automatic_space"]:
                updated.update({key: prior_state[key] for key in
                                ("range_cursors", "range_waits", "handoff_after") if key in prior_state})
            cursors = dict(updated.get("range_cursors", {}))
            # Convert any still-inline legacy profiles as well. A paused
            # profile's ID tail must not be copied into every later READY.
            cursors = {key: dict(value, cursor=_seal_cursor(root, value["scope"], value.get("cursor")))
                       for key, value in cursors.items()}
            cursors[str(request["range_index"])] = {key: value for key, value in updated.items()
                if key not in {"range_cursors", "range_waits", "range_summaries", "handoff_after"}}
            updated["range_cursors"] = cursors
            updated["range_waits"] = {key: value for key, value in updated.get("range_waits", {}).items()
                                      if key != str(request["range_index"])}
        origin = None
        if specs or rejected:
            block = "cb1_" + core.digest([scope, scanned, list(specs), rejected])
            ready = dict(cursor=updated, members=specs, rejected=rejected,
                         minimum_trades=campaign["selection"]["minimum_trades"])
            if specs and request["coarse"].get("screen_rejections"):
                ready["screen_evaluator_sha256"] = _screen_evaluator_sha256()
            raw = core.canonical(ready) + b"\n"
            if len(raw) > core.MAX_STATE:
                raise ValueError("coarse_ready_bound")
            pin = _coarse_seal(root, root / "records" / block / "READY.json", ready)
            binding = ({"automatic_space": request["automatic_space"], "range_index": request["range_index"],
                        "node_source_manifest_sha256": os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")}
                       if "automatic_space" in request else {})
            origin = research.append_trial(root, block, dict(kind=COARSE_KIND, state="READY",
                scope=scope, scanned=scanned, ready=pin, members=list(specs), registered_at=core.now(),
                coarse_evaluator_sha256=core.file_hash(__file__), **binding))
        updated.update(last_refill_wall_seconds=time.monotonic() - started, last_refill_members=len(specs))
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
    allocation = value["cursor"].get("allocation_page")
    if allocation is not None:
        page = _read(root, allocation)
        candidate_ids = {candidate["trial_id"] for candidate in page["candidates"]}
        if (page["scanned_total"] != origin["result"]["scanned"]
                or not set(origin["result"]["members"]) <= candidate_ids):
            raise ValueError("coarse_allocation_ready")
    return base, value


def _coarse_link(origin, previous, row):
    body = row["result"]
    transitions = {"READY": ("RUNNING",), "RUNNING": ("RESULT", "FAILED"),
                   "RESULT": ("DECIDED",)}
    state = previous["result"]["state"]
    reserved_before_start = (state == "READY" and body["state"] == "FAILED"
                             and body.get("failure_kind") == "RESERVED_WINDOW")
    if (row.get("correction_of") != previous["record_id"]
            or not research._offline_record_digest_valid(row)
            or body["kind"] != COARSE_KIND
            or body["registration_record_id"] != origin["record_id"]
            or (not reserved_before_start and body["state"] not in transitions.get(state, ()))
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


def _coarse_evaluation_key(root, trial, spec, reserved):
    """Ignore custody changes only when the selected replay inputs are identical."""
    plan = _read(root, spec["inputs"]["plan"])
    if (spec["backend"] != "NATIVE_RULE_BACKTEST" or "generated_candidate" not in plan
            or paths.research_reserved_overlap(reserved, [history.generated_input_span(plan)])):
        return None
    candidate = _read(root, plan["generated_candidate"])
    # Revalidate the evaluator digest before replacing the envelope digest.
    history._generated_return(plan, trial)
    del plan["generated_candidate"]
    data = paths._safe(root, plan.pop("datadir"))
    manifest_pin = plan.pop("raw_funding_manifest")
    identity = plan["recipe_identity"]
    if (manifest_pin["path"] != str(data / "MANIFEST.json")
            or identity.get("raw_funding_manifest_sha256") != manifest_pin["sha256"]):
        return None
    del identity["raw_funding_manifest_sha256"]
    manifest = _read(data, manifest_pin)
    name = identity["pair"].replace("/", "_").replace(":", "_") + "-1h-funding_rate.json"
    funding = manifest["download_receipt"]["funding_completion"][name]
    if funding["verified_original_events"] is not True or not funding["pages"]:
        return None
    candidate.pop("trial_id")
    candidate["frozen_context"]["evaluator"].pop("sha256")
    spec_without_plan = {**spec, "inputs": {k: v for k, v in spec["inputs"].items() if k != "plan"}}
    return core.digest([spec_without_plan, plan, candidate, funding])


def _reuse_coarse_rejections(root, specs, minimum_trades, reserved):
    """Link equivalent negative outcomes without transferring any survivor allocation."""
    source = os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", source):
        return {}
    evaluator = core.file_hash(__file__)
    wanted = {}
    for trial, spec in specs.items():
        key = _coarse_evaluation_key(root, trial, spec, reserved)
        if key is not None:
            wanted.setdefault(key, []).append(trial)
    reused = {}
    cutoffs = {spec["as_of"] for spec in specs.values()}
    open_blocks = {}
    for row in _coarse_scan(root):
        if not wanted:
            break
        body = row.get("result", {})
        if not isinstance(body, dict) or body.get("kind") != COARSE_KIND:
            continue
        block, state = row["experiment_id"], body["state"]
        # The plan's evaluation key already retains all pinned source files,
        # data, costs and execution settings. The batch evaluator itself is
        # outside that plan, so new registrations bind its bytes here. With
        # that original proof, an unrelated installed-file change need not
        # rerun an identical rejected evaluation. Legacy rows lacking this
        # proof retain the original whole-release restriction.
        same_evaluator = (body["coarse_evaluator_sha256"] == evaluator
                          if "coarse_evaluator_sha256" in body else
                          body.get("node_source_manifest_sha256") == source)
        if (state == "READY" and body["members"] and same_evaluator
                and research._offline_record_digest_valid(row)):
            open_blocks[block] = row, row
            continue
        if block not in open_blocks:
            continue
        origin, previous = open_blocks.pop(block)
        _coarse_link(origin, previous, row)
        if state in ("RUNNING", "RESULT"):
            open_blocks[block] = origin, row
        if state != "DECIDED":
            continue
        try:
            base, ready = _coarse_plan(root, origin)
            if ready["minimum_trades"] != minimum_trades:
                continue
            prior_specs = ready["members"]
            if not any(spec["as_of"] in cutoffs for spec in prior_specs.values()):
                continue
            output = previous["result"]["output"]
            if output["path"] != str(base / "RESULT.json"):
                raise ValueError("coarse_result_path")
            members = _read(root, output)["members"]
        except FileNotFoundError:
            # Old evidence may no longer be retained. The new work remains eligible.
            continue
        for member in members:
            if member["state"] != "REJECT":
                continue
            trial = member["trial"]
            try:
                prior_spec = prior_specs[trial]
                if prior_spec["as_of"] not in cutoffs:
                    continue
                key = _coarse_evaluation_key(root, trial, prior_spec, reserved)
                if key not in wanted:
                    continue
                _coarse_member_evidence(base, origin, member)
            except FileNotFoundError:
                continue
            for target in wanted.pop(key):
                reused[target] = dict(trial=target, reason="EQUIVALENT_EVALUATION_REUSED",
                    economic_result="NOT_EVALUATED", prior_trial=trial,
                    prior_decided_record=row["record_id"], prior_result_sha256=member["sha256"])
    return reused


def _coarse_attempt_resources(root, origin, base):
    """Read closed process-clock intervals; missing endpoints remain unknown.

    The original research lock serializes these attempts. Process CPU includes
    every thread, including concurrent preparation of another block, and omits
    child processes. It is never a complete per-arm or pipeline cost.
    """
    folder = paths._safe(root, base / "resource_attempts")
    files = {path.name: path for path in folder.glob("*.json")}
    starts = sorted(name for name in files if name.endswith(".start.json"))
    attempts, gaps, expected = [], set(), set()
    observed_cpu = observed_wall = 0.0
    previous = None

    def read(path):
        raw = history._regular(path, 100_000)
        pin = dict(path=str(path), bytes=len(raw), sha256=sha256(raw).hexdigest())
        return pin, json.loads(raw)

    def finite(value):
        return type(value) in (int, float) and math.isfinite(value) and value >= 0

    for index, name in enumerate(starts, 1):
        if name != f"{index:06d}.start.json":
            raise ValueError("coarse_resource_attempt_sequence")
        expected.add(name)
        pin, start = read(files[name])
        if (start.get("schema") != "coarse_process_attempt/v1"
                or start.get("registration_record_id") != origin["record_id"]
                or start.get("experiment_id") != origin["experiment_id"]
                or start.get("sequence") != index or start.get("previous_start") != previous
                or type(start.get("prior_work_unknown")) is not bool
                or not finite(start.get("process_cpu_started"))
                or not finite(start.get("monotonic_started"))):
            raise ValueError("coarse_resource_attempt_binding")
        if start["prior_work_unknown"]:
            gaps.add("PRIOR_WORK_UNOBSERVED")
        end_name = name.replace(".start.json", ".end.json")
        end_pin = None
        if end_name in files:
            expected.add(end_name)
            end_pin, end = read(files[end_name])
            if (end.get("schema") != "coarse_process_attempt_end/v1" or end.get("start") != pin
                    or end.get("outcome") not in {"COMPLETE", "FIXED_FAILURE", "INTERRUPTED"}
                    or end.get("pid") != start.get("pid")
                    or not finite(end.get("process_cpu_seconds")) or not finite(end.get("wall_seconds"))):
                raise ValueError("coarse_resource_endpoint_binding")
            observed_cpu += end["process_cpu_seconds"]
            observed_wall += end["wall_seconds"]
        else:
            gaps.add("UNFINISHED_ATTEMPT")
        attempts.append(dict(start=pin, end=end_pin))
        previous = pin
    if expected != set(files):
        raise ValueError("coarse_resource_orphan_endpoint")
    if not attempts:
        gaps.add("NO_RECORDED_ATTEMPTS")
    closed = sum(item["end"] is not None for item in attempts)
    return dict(schema="coarse_attempt_resources/v1",
        scope="CURRENT_PROCESS_ALL_THREADS_COARSE_ATTEMPT", includes_concurrent_preparation=True,
        exclusions=["outside_attempt_samples", "child_processes", "terminal_journal_and_decision"],
        coverage="GAPS" if gaps else "RECORDED_ATTEMPTS_CLOSED", gaps=sorted(gaps),
        attempts=attempts, closed_attempts=closed, unclosed_attempts=len(attempts) - closed,
        observed_process_cpu_seconds=observed_cpu, observed_wall_seconds=observed_wall,
        work_unit_cost_status="UNKNOWN", work_unit_cpu_seconds=None, ranking_eligible=False)


def _coarse_attempt_start(root, origin, base, *, fresh, existing_members, wall, cpu):
    prior = _coarse_attempt_resources(root, origin, base)["attempts"]
    sequence = len(prior) + 1
    value = dict(schema="coarse_process_attempt/v1", sequence=sequence,
        experiment_id=origin["experiment_id"], registration_record_id=origin["record_id"],
        previous_start=prior[-1]["start"] if prior else None,
        prior_work_unknown=not prior and (not fresh or bool(existing_members)),
        existing_members=sorted(existing_members), pid=os.getpid(), started_at=core.now(),
        monotonic_started=wall, process_cpu_started=cpu,
        coarse_evaluator_sha256=core.file_hash(__file__),
        node_source_manifest_sha256=os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256"))
    path = paths._safe(root, base / "resource_attempts" / f"{sequence:06d}.start.json")
    return _coarse_seal(root, path, value)


def _coarse_attempt_end(root, origin, base, start_pin, outcome):
    wall, cpu = time.monotonic(), time.process_time()
    start = _read(root, start_pin)
    if (start["pid"] != os.getpid() or cpu < start["process_cpu_started"]
            or wall < start["monotonic_started"]):
        raise ValueError("coarse_resource_clock_changed")
    value = dict(schema="coarse_process_attempt_end/v1", start=start_pin, outcome=outcome,
        pid=os.getpid(), ended_at=core.now(), wall_seconds=wall - start["monotonic_started"],
        process_cpu_seconds=cpu - start["process_cpu_started"])
    path = Path(start_pin["path"]).with_name(f"{start['sequence']:06d}.end.json")
    _coarse_seal(root, path, value)
    return _coarse_attempt_resources(root, origin, base)


def _coarse_result(root, origin, base, plan, *, reserved_interval=None):
    """Resume the original READY; only SDK results can advance to fine evaluation."""
    state = _coarse_latest(root, origin)
    if state["result"]["state"] in ("DECIDED", "FAILED"):
        return state
    binding = dict(kind=COARSE_KIND, registration_record_id=origin["record_id"])
    name = origin["experiment_id"]
    evaluator = plan.get("screen_evaluator_sha256")
    if evaluator is not None and (type(evaluator) is not str or not re.fullmatch(r"[0-9a-f]{64}", evaluator)):
        raise ValueError("coarse_screen_identity")
    fresh = state["result"]["state"] == "READY"
    by_trial = {}
    screened = {}

    def screen_path(trial):
        return base / "screened" / (trial + ".json")

    def screen_document(trial, verdict):
        return dict(schema="coarse_screen_receipt/v1", registration_record_id=origin["record_id"],
                    trial=trial, plan_sha256=core.digest(plan["members"][trial]),
                    evaluator_sha256=evaluator, verdict=verdict)

    def read_screen(trial):
        path = screen_path(trial)
        if not path.exists() and not path.is_symlink():
            return False
        try:
            raw = history._regular(path, 65536)
            doc = json.loads(raw)
            verdict = doc["verdict"]
            count, outcome = verdict["trades"], verdict["state"]
            net = Decimal(verdict["net_usdt"])
            valid = evaluator is not None and (
                set(verdict) == {"state", "net_usdt", "trades", "clocks_sha256"}
                and type(count) is int and count >= 0 and net.is_finite()
                and re.fullmatch(r"[0-9a-f]{64}", verdict["clocks_sha256"])
                and (outcome == "INSUFFICIENT" and count < plan["minimum_trades"]
                     or outcome == "REJECT" and count >= plan["minimum_trades"] and net < -_SCREEN_REJECT_MARGIN)
                and doc == screen_document(trial, verdict)
                and core.canonical(doc) + b"\n" == raw)
        except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as error:
            raise ValueError("coarse_screen_receipt_changed") from error
        if not valid:
            raise ValueError("coarse_screen_receipt_changed")
        screened[trial] = dict(trial=trial, state=outcome, trades=count, path=str(path),
                               sha256=sha256(raw).hexdigest(), source="FAST_SCREEN_NOT_SDK")
        return True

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

    def read_member(trial):
        native = known(trial)
        fast = read_screen(trial) if evaluator is not None else False
        if native and fast:
            raise ValueError("coarse_member_multiple_receipts")
        return native or fast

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

    def fail(reason, *, resource_usage=None, **details):
        completed = [by_trial[key] for key in sorted(by_trial)]
        unobserved = sorted(set(plan["members"]) - by_trial.keys() - screened.keys())
        if screened:
            details["screened"] = [screened[key] for key in sorted(screened)]
        filename = COARSE_RESERVED_FAILURE if reserved_interval is not None else "FAILURE.json"
        pin = _coarse_seal(root, base / filename, dict(reason=reason, completed=completed,
            unobserved=unobserved, economic_result="NOT_OBSERVED_FOR_UNFINISHED_MEMBERS", **details))
        usage = resource_usage if resource_usage is not None else _coarse_attempt_resources(root, origin, base)
        return research.append_trial(root, name, dict(binding, state="FAILED", failure=pin,
            completed_at=core.now(), resource_usage=usage, **details), correction_of=state["record_id"])

    if state["result"]["state"] == "RESULT":
        summary = _read(root, state["result"]["output"])
        if (not all(read_member(trial) for trial in plan["members"])
                or summary["members"] != [by_trial[key] for key in sorted(by_trial)]
                or summary.get("screened", []) != [screened[key] for key in sorted(screened)]):
            raise ValueError("coarse_result_members_changed")
        return decide(state)

    if reserved_interval is not None:
        for trial in plan["members"]:
            read_member(trial)
        return fail("coarse_pending_input_reserved", failure_kind="RESERVED_WINDOW",
                    reserved_interval=reserved_interval)

    # Fully written receipts can finish under a different reader. Incomplete
    # work must reconnect the original evaluator before recording an attempt.
    evaluator_changed = evaluator is not None and _screen_evaluator_sha256() != evaluator
    if evaluator_changed and not all(read_member(trial) for trial in plan["members"]):
        raise ValueError("coarse_screen_evaluator_changed")
    if fresh:
        state = research.append_trial(root, name, dict(binding, state="RUNNING", started_at=core.now()),
                                     correction_of=state["record_id"])

    wall, cpu = time.monotonic(), time.process_time()
    existing = [trial for trial in plan["members"] if (base / "members" / (trial + ".json")).is_file()]
    attempt = _coarse_attempt_start(root, origin, base, fresh=fresh,
                                   existing_members=existing, wall=wall, cpu=cpu)
    try:
        with TemporaryDirectory(prefix="qf-native-coarse-") as stage:
            scratch = Path(stage)
            local_journal = scratch / "records/qfthin_research.jsonl"
            local_journal.parent.mkdir()
            local_journal.touch()
            (scratch / "state").mkdir()
            groups = {}
            pending = {} if evaluator_changed else {
                trial: spec for trial, spec in plan["members"].items() if not read_member(trial)
            }
            for trial, spec in pending.items():
                # The ordinary immutable stage is temporary here. Frozen sources
                # and data are the original pins, and a coarse run never creates
                # a single-candidate child or claims its fine-evaluation namespace.
                context = history._build(scratch, trial, spec, admit=False)
                native_request = context["request"]
                _, settings, common = _configured_member(native_request)
                if evaluator is not None:
                    config, _, historical_binding, _ = common
                    verdict = _screen_negative(context, config, settings, historical_binding, plan["minimum_trades"])
                    if verdict is not None:
                        _coarse_seal(root, screen_path(trial), screen_document(trial, verdict))
                        read_screen(trial)
                        continue
                key = core.digest(common)
                group = groups.setdefault(key, (context["cache"], context["cache_port"], []))
                group[2].append(native_request)
            for cache, port, requests in groups.values():
                server = public_market_proxy_v1.Server(("127.0.0.1", port), cache)
                # Short-lived offline servers only get requests inside this block.
                worker = threading.Thread(target=server.serve_forever,
                                          kwargs={"poll_interval": 0.05}, daemon=True)
                worker.start()
                try:
                    _evaluate_block(requests, minimum_trades=plan["minimum_trades"], has_result=by_trial.__contains__, emit=emit)
                finally:
                    server.shutdown()
                    server.server_close()
                    worker.join()
        if by_trial.keys() | screened.keys() != plan["members"].keys():
            raise ValueError("coarse_block_incomplete")
        # Keep the reproducible result independent of attempts, so publishing
        # it before a crash does not conflict with a later recovery summary.
        summary = dict(members=[by_trial[key] for key in sorted(by_trial)], rejected=plan["rejected"],
                       advance=sorted(key for key, value in by_trial.items() if value["state"] == "ADVANCE"),
                       ranking_eligible=False)
        if screened:
            summary["screened"] = [screened[key] for key in sorted(screened)]
        pin = _coarse_seal(root, base / "RESULT.json", summary)
    except _CoarseFrozenFailure as error:
        # Only fixed-input or fixed-result contract failures use this terminal
        # path. Uncertain I/O and interrupted execution keep the original claim.
        usage = _coarse_attempt_end(root, origin, base, attempt, "FIXED_FAILURE")
        return fail(str(error), resource_usage=usage)
    except BaseException:
        _coarse_attempt_end(root, origin, base, attempt, "INTERRUPTED")
        raise
    # If RESULT publication was interrupted after all member writes, recompute
    # only the summary from the bytes already present. Timings belong to the
    # execution attempt, separate from the reproducible member evidence.
    usage = _coarse_attempt_end(root, origin, base, attempt, "COMPLETE")
    state = research.append_trial(root, name, dict(binding, state="RESULT", output=pin, completed_at=core.now(),
        wall_seconds=time.monotonic()-wall, process_cpu_seconds=time.process_time()-cpu, resource_usage=usage),
        correction_of=state["record_id"])
    return decide(state)


def _coarse_survivors(root, scope, block_counts, *, automatic=False, after=None, progress=None):
    """Read only positive outcomes from intact, terminal blocks of this scope."""
    open_blocks = {}
    reached = after is None
    for row in _coarse_scan(root):
        body = row.get("result")
        if not isinstance(body, dict) or body.get("kind") != COARSE_KIND:
            continue
        block, state = row["experiment_id"], body["state"]
        selected_scope = body.get("automatic_space", {}).get("sha256") if automatic else body.get("scope")
        if state == "READY" and selected_scope == scope:
            if block in open_blocks or not research._offline_record_digest_valid(row):
                raise ValueError("coarse_fine_origin")
            open_blocks[block] = row, row
        elif block in open_blocks:
            origin, previous = open_blocks[block]
            _coarse_link(origin, previous, row)
            if state == "DECIDED" and reached:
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
                if row["record_id"] == after:
                    reached = True
                if reached and progress is not None:
                    progress["after"] = row["record_id"]
            else:
                open_blocks[block] = origin, row
    if open_blocks and not automatic:
        raise ValueError("coarse_fine_scope_unsettled")
    if not reached:
        raise ValueError("coarse_handoff_cursor_missing")


def _coarse_member_evidence(base, origin, member):
    trial = member["trial"]
    member_path = base / "members" / (trial + ".json")
    if not re.fullmatch(r"rg1_[0-9a-f]{64}", trial) or member["path"] != str(member_path):
        raise ValueError("coarse_member_binding")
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
            or value["state"] != member["state"] or len(value["trades"]) != member["trades"]
            or value["costs"] != member["costs"]):
        raise ValueError("coarse_member_result")


def _coarse_fine_plan(root, trial, origin, decided, member):
    base, ready = _coarse_plan(root, origin)
    if member["trial"] != trial or member["state"] != "ADVANCE" or member["trades"] < ready["minimum_trades"]:
        raise ValueError("coarse_fine_member_binding")
    _coarse_member_evidence(base, origin, member)
    spec = ready["members"][trial]
    plan = _read(root, spec["inputs"]["plan"])
    plan["counts_as_new_hypothesis"] = False
    return trial, spec, plan, decided["record_id"], member


def _coarse_register_fine(root, trial, spec, plan, parent, member, *, allocation=None):
    recipe = history.recipe_key(spec)
    for row in _coarse_scan(root):
        if row.get("experiment_id") == trial:
            if (row["result"].get("state") != "READY" or not research._offline_record_digest_valid(row)
                    or history.recipe_key(row["result"]["spec"]) != recipe):
                raise ValueError("coarse_fine_existing_registration")
            return "EXISTING"
    directory = paths._safe(root, f"records/{trial}/fine_from_coarse/{parent}")
    if allocation is not None:
        plan = dict(plan, coarse_allocation=allocation)
        directory = directory / allocation["space_sha256"]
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
    reserved = paths.research_reserved_windows(root)
    if reserved and _reserved_window_wait(root, reserved, _campaign_spans(campaign), scope):
        return COARSE_WAIT
    limit = campaign["selection"]["maximum_survivors"]
    if type(limit) is not int or limit < 1:
        raise ValueError("coarse_fine_selection_limit")
    block_counts = {"DECIDED": 0, "FAILED": 0}
    winners = nsmallest(limit, _coarse_survivors(root, scope, block_counts), key=lambda item: item[:2])
    plans = [_coarse_fine_plan(root, trial, origin, decided, member)
             for _, trial, origin, decided, member in winners]
    if reserved and _reserved_window_wait(root, reserved, [history.generated_input_span(item[2]) for item in plans], scope):
        return COARSE_WAIT
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        count = sum(_coarse_register_fine(root, *plan) == "REGISTERED" for plan in plans)
        core.atomic(root / SCAN_STATE, dict(current, fine_handoff_complete=True))
        core.observe(root, nr_evaluation=dict(state="COARSE_FINE_HANDOFF",
            selected=len(winners), registered=count, settled_blocks=block_counts, ranking_eligible=False))
    return SCAN_ADVANCED


def _valid_coarse_block(coarse):
    return (type(coarse) is dict and set(coarse) - {"screen_rejections"} == {"block_size"}
            and type(coarse.get("screen_rejections", False)) is bool
            and type(coarse["block_size"]) is int and coarse["block_size"] >= 2)


def _validate_coarse_request(request):
    if (type(request) is not dict
            or set(request) - {"successor_request", "automatic_space", "range_index", "allocation",
                               "allocation_source", "allocation_progress"}
                != {"campaign", "universe", "templates", "coarse"}
            or not _valid_coarse_block(request["coarse"])
            or type(request["templates"]) is not dict):
        raise ValueError("coarse_campaign_fields")
    if ("automatic_space" in request) != ("range_index" in request):
        raise ValueError("coarse_automatic_range_binding")
    if "automatic_space" in request and ("successor_request" in request or "allocation" in request
            or type(request["range_index"]) is not int or request["range_index"] < 0):
        raise ValueError("coarse_automatic_range_binding")
    source_fields = {"allocation_source", "allocation_progress"} & set(request)
    if source_fields and (len(source_fields) != 2 or "allocation" not in request or "successor_request" in request):
        raise ValueError("coarse_allocation_source_binding")
    if "allocation" in request:
        allocation = request["allocation"]
        if (type(allocation) is not dict or set(allocation) != {"page", "previous", "arm_previous"}
                or type(allocation["page"]) is not dict
                or any(allocation[key] is not None and type(allocation[key]) is not dict
                       for key in ("previous", "arm_previous"))):
            raise ValueError("coarse_allocation_request")


def _automatic_space(root, pin):
    """A finite declaration, not permission to invent dates or PIT membership.

    The shared campaign supplies mechanisms, clocks, grids and one selection U.
    Each data profile supplies its own already frozen input/evaluator/window,
    historical universe and existing FT templates. No outcome selects a profile.
    """
    return _validate_automatic_space(root, _read(root, pin))


def _validate_automatic_space(root, value):
    if (type(value) is not dict or set(value) - {"archive_slot"} != {
            "schema", "campaign", "profiles", "profile_limits", "coarse", "selection_order"}
            or value["schema"] != AUTOMATIC_SPACE or value["selection_order"] != STREAM_SELECTION
            or type(value["profiles"]) is not list or not value["profiles"]):
        raise ValueError("coarse_automatic_space")
    if not _valid_coarse_block(value["coarse"]):
        raise ValueError("coarse_campaign_fields")
    fields = {"data_snapshot", "evaluator", "split", "source_cutoff", "universe", "templates"}
    if any(type(profile) is not dict or set(profile) != fields for profile in value["profiles"]):
        raise ValueError("coarse_automatic_profile")
    limits = value["profile_limits"]
    total = _read(root, value["campaign"])["selection"]["maximum_survivors"]
    if (type(limits) is not list or len(limits) != len(value["profiles"])
            or any(type(limit) is not int or limit < 0 for limit in limits) or sum(limits) > total):
        raise ValueError("coarse_automatic_profile_limits")
    if "archive_slot" in value:
        slot = value["archive_slot"]
        if (type(slot) is not dict or set(slot) - {"next_index", "reserved_waits", "published_inputs"} != {"policy_sha256", "index"}
                or ("published_inputs" in slot and slot["published_inputs"] is not True)
                or not re.fullmatch(r"[a-f0-9]{64}", str(slot["policy_sha256"]))
                or type(slot["index"]) is not int or slot["index"] < 0):
            raise ValueError("coarse_archive_slot")
        if "next_index" in slot or "reserved_waits" in slot:
            next_index, waits = slot.get("next_index"), slot.get("reserved_waits")
            if (type(next_index) is not int or next_index <= slot["index"] or type(waits) is not dict
                    or any(type(index) is not str or not re.fullmatch(r"0|[1-9][0-9]*", index) or int(index) >= next_index
                           or int(index) == slot["index"] or type(interval) is not str or not interval
                           for index, interval in waits.items())):
                raise ValueError("coarse_archive_slot")
    return value


def _validate_automatic_ownership(root, pin):
    """Reject equivalent new profiles before any trial is reserved.

    The canonical evaluated data, evaluator and windows plus identical known
    PIT facts guarantee identical candidate IDs for this shared mechanism
    space. Cutoff labels, template paths and readiness do not choose an owner.
    Distinct PIT facts remain distinct inputs; partial overlap is still covered
    by the existing trial ledger, not relabelled as new science.
    """
    space = _automatic_space(root, pin)
    common = _read(root, space["campaign"])
    seen = {}
    for index, profile in enumerate(space["profiles"]):
        campaign = dict(common, **{key: profile[key] for key in
                        ("data_snapshot", "evaluator", "split", "source_cutoff")})
        prepared = generator._prepare(campaign, _read(root, profile["universe"]))
        frozen, coverage = prepared[4], prepared[6]
        key = core.digest([ {name: value for name, value in frozen.items()
                            if name not in {"source_cutoff", "selection"}},
                           coverage["source_facts_sha256"] ])
        if key in seen:
            raise ValueError(f"coarse_duplicate_scientific_profiles:{seen[key]}:{index}")
        seen[key] = index


def _automatic_request(root, pin, index):
    space = _automatic_space(root, pin)
    if type(index) is not int or not 0 <= index < len(space["profiles"]):
        raise ValueError("coarse_automatic_range_index")
    profile = space["profiles"][index]
    campaign = _read(root, space["campaign"])
    campaign.update({key: profile[key] for key in ("data_snapshot", "evaluator", "split", "source_cutoff")})
    # Validate the same generator inputs before publishing a derived campaign.
    # Unsupported or unavailable members still take the existing per-ID path.
    generator._prepare(campaign, _read(root, profile["universe"]))
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        campaign_pin = _coarse_seal(root,
            paths._safe(root, f"freeze/generated_spaces/{pin['sha256']}/{index}/CAMPAIGN.json"), campaign)
    request = dict(campaign=campaign_pin, universe=profile["universe"], templates=profile["templates"],
                   coarse=space["coarse"], automatic_space=pin, range_index=index)
    _validate_coarse_request(request)
    return request


def _request_scope(request, request_sha):
    # Preserve the existing loaded-source boundary. Campaign evaluator pins do
    # not yet cover every coarse implementation file; do not silently mix it.
    return core.digest([request_sha, os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")])


def _activate_request(root, request_sha, following, *, previous_scope):
    pointer = paths._safe(root, REQUEST)
    raw = history._regular(pointer, core.MAX_STATE)
    if sha256(raw).hexdigest() != request_sha:
        raise ValueError("coarse_successor_request_changed")
    previous = json.loads(raw)
    if "automatic_space" in following and (set(previous) == {"automatic_space"}
            or previous.get("automatic_space") != following["automatic_space"]):
        # All producers enter here, including automatic successors. Validate
        # new declarations outside the write lock; preserve activated legacy
        # declarations and same-declaration profile rotation unchanged.
        _validate_automatic_ownership(root, following["automatic_space"])
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        if core.file_hash(pointer) != request_sha:
            raise ValueError("coarse_successor_request_changed")
        core.atomic(pointer, following)
        core.observe(root, nr_evaluation=dict(state="COARSE_SUCCESSOR_ACTIVATED", previous_scope=previous_scope,
            request_sha256=core.file_hash(pointer)))
    return SCAN_ADVANCED


def _automatic_cursor(state, pin, index):
    if state.get("automatic_space") != pin:
        return {}
    if state.get("range_index") == index:
        return state
    return state.get("range_cursors", {}).get(str(index), {})


def _automatic_wait(root, request):
    """Retain the exact wait without terminating or spending a profile's budget."""
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        state = core.load(root / SCAN_STATE, {})
        if state.get("automatic_space") != request["automatic_space"]:
            state = dict(automatic_space=request["automatic_space"], range_index=request["range_index"])
        waits = dict(state.get("range_waits", {}))
        waits[str(request["range_index"])] = core.state_locked(root).get("nr_evaluation", {})
        core.atomic(root / SCAN_STATE, dict(state, range_waits=waits))


def _automatic_next(root, request, request_sha, scope):
    """Try other frozen profiles; an explicit wait never consumes their turn.

    Round-robin search can return to an earlier, newly available profile. It
    cannot create a new declaration or silently extend any frozen budget.
    """
    pin = request["automatic_space"]
    space = _automatic_space(root, pin)
    waiting = False
    for offset in range(1, len(space["profiles"])):
        index = (request["range_index"] + offset) % len(space["profiles"])
        state = core.load(root / SCAN_STATE, {})
        current = _automatic_cursor(state, pin, index)
        if current.get("stop") == "FROZEN_CAMPAIGN_SCANNED":
            continue
        # Old sequential cursors predate range_cursors. Their completed range
        # summaries are sufficient to avoid rescanning those settled profiles.
        summary = state.get("range_summaries", {}).get(str(index), {})
        if state.get("automatic_space") == pin and (summary.get("space_exhausted") or summary.get("budget_exhausted")):
            continue
        following = _automatic_request(root, pin, index)
        raw = core.canonical(following) + b"\n"
        following_sha = sha256(raw).hexdigest()
        following_scope = _request_scope(following, following_sha)
        campaign = _read(root, following["campaign"])
        reserved = paths.research_reserved_windows(root)
        if reserved and _reserved_window_wait(root, reserved, _campaign_spans(campaign), following_scope):
            _automatic_wait(root, following)
            waiting = True
            continue
        if datetime.fromisoformat(campaign["source_cutoff"].replace("Z", "+00:00")) > datetime.now(timezone.utc):
            _coarse_wait(root, "WAIT_COARSE_SUCCESSOR_INPUT", scope=following_scope, source_cutoff=campaign["source_cutoff"])
            _automatic_wait(root, following)
            waiting = True
            continue
        if current.get("scope") != following_scope:
            current = {}
        origin = _coarse_next(root, following, following_scope, following_sha, current,
                              campaign, _read(root, following["universe"]))
        if origin == COARSE_WAIT:
            _automatic_wait(root, following)
            waiting = True
            continue
        # READY/cursor precede the pointer CAS. Recovery uses the newest
        # durable preparation, not the greatest index (indices can wrap).
        _activate_request(root, request_sha, following, previous_scope=scope)
        return origin if origin is not None else SCAN_ADVANCED
    return COARSE_WAIT if waiting else None


def _automatic_handoff(root, request):
    """Spend a declaration's U once, streaming in frozen completed-block order.

    Recover admissions from original fine READY plans, including an append
    that survived a crash before its caller returned. No second quota ledger.
    """
    pin = request["automatic_space"]
    space = _automatic_space(root, pin)
    campaign = _read(root, space["campaign"])
    limit = campaign["selection"]["maximum_survivors"]
    state = core.load(root / SCAN_STATE, {})
    checkpoint = state.get("handoff_after", {}) if state.get("automatic_space") == pin else {}
    if (not isinstance(checkpoint, dict) or checkpoint.get("sha256") !=
            core.digest({key: value for key, value in checkpoint.items() if key != "sha256"})):
        checkpoint = {}
    prefix, prefix_rows, prefix_matches = sha256(), 0, False
    allocated = set()
    profile_counts = [0] * len(space["profiles"])
    for row in _coarse_scan(root):
        prefix.update(core.canonical(row) + b"\n")
        prefix_rows += 1
        if prefix_rows == checkpoint.get("prefix_rows"):
            prefix_matches = prefix.hexdigest() == checkpoint.get("prefix_sha256")
        if row.get("classification") not in {"FREQAI_EXPERIMENT", "FREQAI_EXPERIMENT_CORRECTION"}:
            continue
        body = row.get("result", {})
        if not research._offline_record_digest_valid(row):
            legacy = row.get("record_id") == core.digest({k: v for k, v in row.items() if k != "record_id"})
            if not legacy or not isinstance(body, dict) or body.get("kind") in {research.OFFLINE_BATCH_KIND, COARSE_KIND}:
                raise ValueError("coarse_automatic_allocation_digest")
            continue  # Original Core paper rows are not allocation records.
        if body.get("kind") == research.OFFLINE_BATCH_KIND and body.get("state") == "READY":
            spec = body.get("spec", {})
            if spec.get("backend") != "NATIVE_RULE_BACKTEST":
                continue
            # Unrelated historical plans may already have been reclaimed. The
            # scope-specific path only selects which immutable pins to read;
            # the plan's hashed allocation below still proves membership.
            location = Path(spec["inputs"]["plan"]["path"])
            if location.parent.name != pin["sha256"]:
                continue
            plan = _read(root, spec["inputs"]["plan"])
            allocation = plan.get("coarse_allocation", {})
            if allocation.get("space_sha256") == pin["sha256"]:
                if allocation.get("selection_order") != STREAM_SELECTION or allocation.get("maximum_survivors") != limit:
                    raise ValueError("coarse_automatic_allocation_changed")
                index = allocation.get("range_index")
                if (type(index) is not int or not 0 <= index < len(profile_counts)
                        or allocation.get("profile_maximum_survivors") != space["profile_limits"][index]
                        or allocation.get("symbol") not in space["profiles"][index]["templates"]
                        or type(allocation.get("block_rank")) is not int or allocation["block_rank"] < 1):
                    raise ValueError("coarse_automatic_profile_allocation_changed")
                if row["experiment_id"] not in allocated:
                    profile_counts[index] += 1
                allocated.add(row["experiment_id"])
    if len(allocated) > limit or any(n > cap for n, cap in zip(profile_counts, space["profile_limits"])):
        raise ValueError("coarse_automatic_allocation_exceeded")
    counts = {"DECIDED": 0, "FAILED": 0}
    remaining = limit - len(allocated)
    if remaining == 0:
        return dict(registered=0, allocated=len(allocated), maximum_survivors=limit)
    # _coarse_survivors preserves terminal block order; net ranking is only
    # within one completed block. Pending later blocks do not block handoff.
    block = []
    registered = 0

    def admit(items):
        nonlocal remaining, registered
        for rank, (_, trial, origin, decided, member) in enumerate(sorted(items, key=lambda item: item[:2]), 1):
            if remaining == 0:
                break
            if trial in allocated:
                continue  # Rank is frozen over the whole block, including prior admissions.
            index = origin["result"]["range_index"]
            if profile_counts[index] >= space["profile_limits"][index]:
                continue
            plan_args = _coarse_fine_plan(root, trial, origin, decided, member)
            reserved = paths.research_reserved_windows(root)
            if reserved and _reserved_window_wait(root, reserved,
                    [history.generated_input_span(plan_args[2])], origin["result"]["scope"]):
                return COARSE_WAIT
            allocation = dict(space_sha256=pin["sha256"], selection_order=STREAM_SELECTION,
                              maximum_survivors=limit, block_decision=decided["record_id"], range_index=index,
                              profile_maximum_survivors=space["profile_limits"][index], block_rank=rank,
                              symbol=plan_args[2]["recipe_identity"]["pair"].split("/")[0] + "USDT")
            outcome = _coarse_register_fine(root, *plan_args, allocation=allocation)
            # Existing scientific recipes do not consume another fine slot.
            if outcome == "REGISTERED":
                allocated.add(trial)
                profile_counts[index] += 1
                remaining -= 1
                registered += 1
        return None

    # A restore/rewrite of the observed prefix or lost fine admissions makes
    # the derived cursor unusable. The existing scan verifies the prefix; no
    # extra full-file scan is introduced. Replaying retains original quotas.
    after = (checkpoint.get("record_id") if prefix_matches and
             checkpoint.get("allocated_sha256") == core.digest(sorted(allocated)) else None)
    progress = {}
    for item in _coarse_survivors(root, pin["sha256"], counts, automatic=True, after=after, progress=progress):
        if block and block[0][2]["record_id"] != item[2]["record_id"]:
            if admit(block) == COARSE_WAIT:
                return COARSE_WAIT
            block = []
        block.append(item)
    if block and admit(block) == COARSE_WAIT:
        return COARSE_WAIT
    if progress.get("after") != after:
        # This is a replay cursor, not an allocation ledger. Fine READY rows
        # above remain the source of truth. Crash before this write replays
        # intact blocks without granting another slot; deleting it is safe.
        with core.snapshot_writes(root, wait=False):
            _require_unpaused(root)
            state = core.load(root / SCAN_STATE, {})
            if state.get("automatic_space") == pin:
                checkpoint = dict(record_id=progress["after"], allocated_sha256=core.digest(sorted(allocated)),
                                  prefix_rows=prefix_rows, prefix_sha256=prefix.hexdigest())
                core.atomic(root / SCAN_STATE, dict(state, handoff_after=dict(
                    checkpoint, sha256=core.digest(checkpoint))))
    return dict(registered=registered, allocated=len(allocated), maximum_survivors=limit)


def _archive_payload(root, source_pin, manifest, pair, warmup, start, end, coverage_end, archive_span, fee_source, unavailable):
    """Derive one closed market view from the existing native archive."""
    manifest_path = Path(source_pin["path"])
    source = manifest["identity"]
    directory = manifest_path.parent
    stem = pair.replace("/", "_").replace(":", "_")
    payload = {"MANIFEST.json": history._regular(manifest_path, core.MAX_STATE)}
    if sha256(payload["MANIFEST.json"]).hexdigest() != source_pin["sha256"]:
        raise ValueError("coarse_archive_manifest_changed")

    # A valid-but-incomplete slot can be skipped only after verifying every
    # declared input for that market, even when a different file has a gap.
    names = {kind: f"{stem}-1h-{kind}.json" for kind in ("futures", "mark", "funding_rate")}
    originals = {}
    for kind, name in names.items():
        if name not in source["files"]:
            continue
        pin = source["files"][name]
        raw = history._regular(paths._safe(directory, f"futures/{name}"), 16 * 1024 * 1024)
        if len(raw) != pin["bytes"] or sha256(raw).hexdigest() != pin["sha256"]:
            raise ValueError("coarse_archive_candle_changed")
        originals[kind] = json.loads(raw)

    def millis(value):
        return (value - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(milliseconds=1)

    left, right = map(millis, archive_span)
    for page in (fee_source or {}).get("pages", []):
        raw = history._regular(paths._safe(directory, page["path"]), core.MAX_STATE)
        if len(raw) != page["bytes"] or sha256(raw).hexdigest() != page["sha256"]:
            raise ValueError("coarse_archive_funding_changed")
        if any(not left <= event["fundingTime"] < right for event in json.loads(raw)):
            raise ValueError("coarse_archive_funding_time_outside_pin")
        payload[page["path"]] = raw
    if unavailable:
        raise _ArchiveUnavailable(unavailable)
    if len(originals) != len(names):
        raise _ArchiveUnavailable("MISSING_PINNED_MARKET_FILES")
    if not fee_source or fee_source.get("verified_original_events") is not True or not fee_source.get("pages"):
        raise _ArchiveUnavailable("MISSING_PINNED_FUNDING_ORIGINALS")
    try:
        funding = research_funding_clock.make_binding(directory, manifest, [pair])["pairs"][pair]
    except ValueError as error:
        if str(error) == "research_funding_settlement_mark":
            raise _ArchiveUnavailable("MISSING_OR_INVALID_PINNED_SETTLEMENT_MARK") from error
        raise

    files = {}
    # Preserve the established data identity for same-window deduplication.
    # Extend price warmup independently of the SDK's pre-window events.
    # The full original funding pages above remain in the frozen payload.
    for kind, hours in (("futures", warmup), ("mark", 24), ("funding_rate", 24)):
        name = names[kind]
        left = millis(start - timedelta(hours=hours))
        right = millis(end)
        original = originals[kind]
        if kind != "funding_rate":
            measured = [row[0] for row in original if left <= row[0] <= millis(coverage_end)]
            if measured != list(range(left, millis(coverage_end) + 1, 3_600_000)):
                raise _ArchiveUnavailable(f"INCOMPLETE_HOURLY_{kind.upper()}_COVERAGE")
        rows = [row for row in original if left <= row[0] <= right]
        if kind != "funding_rate":
            opened = rows[-1][1]
            rows[-1] = [right, opened, opened, opened, opened, 0]
        packed = gzip.compress(core.canonical(rows), mtime=0)
        files[name + ".gz"] = dict(bytes=len(packed), sha256=sha256(packed).hexdigest())
        payload[f"futures/{name}.gz"] = packed
    return funding, payload, files


def _archive_policy_prefixes(policy):
    """Hash shorter source lists with every other policy field unchanged."""
    sources = policy["sources"]
    for length in range(len(sources) - 1, 0, -1):
        yield length, core.digest(dict(policy, sources=sources[:length]))


def _archive_slot(policy, old):
    """Select the next slot in this frozen input order, independently of returns."""
    fields = {"campaign", "sources", "markets", "exit_buffer_days", "block_size"}
    if (type(policy) is not dict or set(policy) - {"start_buffer_days"} != fields
            or type(policy["sources"]) is not list
            or not policy["sources"] or type(policy["markets"]) is not dict or not policy["markets"]
            or type(policy.get("start_buffer_days", 0)) is not int or policy.get("start_buffer_days", 0) < 0
            or type(policy["exit_buffer_days"]) is not int or not 2 <= policy["exit_buffer_days"] <= 31
            or type(policy["block_size"]) is not int or not 2 <= policy["block_size"] <= 64):
        raise ValueError("coarse_archive_policy")
    markets = sorted(policy["markets"])
    if any(not re.fullmatch(r"[A-Z0-9]{1,24}USDT", name) for name in markets):
        raise ValueError("coarse_archive_market")
    policy_sha = core.digest(policy)
    count = len(policy["sources"]) * len(markets)
    prior = old.get("archive_slot")
    previous_count = 0
    if prior:
        previous_sha = prior["policy_sha256"]
        if previous_sha == policy_sha:
            previous_count = count
        else:
            previous_sources = next((length for length, digest in _archive_policy_prefixes(policy)
                                     if digest == previous_sha), 0)
            previous_count = previous_sources * len(markets)
    if previous_count:
        index = prior.get("next_index", prior["index"] + 1)
        if index > previous_count:
            raise ValueError("coarse_archive_slot")
        waits = dict(prior.get("reserved_waits", {}))
    elif prior and prior.get("published_inputs"):
        raise ValueError("coarse_archive_publication_prefix")
    else:
        index, waits = 0, {}
    return (policy_sha, index, markets, waits) if index < count or waits else None


def _published_archive_sources(root, archive, old_space, *, publications=None):
    """Derive an append-only suffix from the native publisher's commit chain."""
    if publications is None:
        from input_versions import committed_native_inputs

        publications = committed_native_inputs(root)
    if not publications:
        return archive, {}
    start_buffer = timedelta(days=archive.get("start_buffer_days", 0))
    exit_buffer = timedelta(days=archive["exit_buffer_days"])
    now = datetime.now(timezone.utc)

    def bounds(window):
        return tuple(datetime.strptime(day, "%Y%m%d").replace(tzinfo=timezone.utc)
                     for day in window.split("-"))

    windows = {_read(root, pin)["identity"]["timerange"] for pin in archive["sources"]}
    occupied = [(left + start_buffer, right - exit_buffer)
                for left, right in map(bounds, windows)]
    pins, published_starts = [], {}
    for pin, window in publications:
        left, right = bounds(window)
        if right > now:
            raise ValueError("coarse_published_archive_not_closed")
        start, end = left + start_buffer, right - exit_buffer
        # An expanding publisher can repeat the old history in its raw file.
        # Offer only its unexamined suffix, independent of all outcomes.
        start = max([start] + [until for since, until in occupied if since < end and start < until])
        if window in windows or start >= end:
            continue
        windows.add(window)
        occupied.append((start, end))
        pins.append(pin)
        published_starts[pin["sha256"]] = start
    if not pins:
        return archive, {}
    derived = dict(archive, sources=[*archive["sources"], *pins])
    old = old_space.get("archive_slot")
    if old is not None:
        identities = chain([core.digest(derived)], (digest for _, digest in _archive_policy_prefixes(derived)))
        if old["policy_sha256"] not in identities:
            raise ValueError("coarse_archive_publication_prefix")
    return derived, published_starts


def _bind_archive_evaluator_sources(template):
    """Bind a new archive plan to the verified evaluator loaded in this node."""
    source = Path(history.__file__).resolve().parents[1]
    if not (source / "NODE_SOURCE_MANIFEST.json").is_file():
        return
    files = node_runtime_v1._local_source_contract(source)["files"]
    rebound = {}
    for name in template["source_files"]:
        installed = files.get(name.removeprefix("core/"))
        if installed is None or installed["git_path"] != name:
            raise ValueError("coarse_archive_evaluator_source")
        rebound[name] = {key: installed[key] for key in ("bytes", "sha256")}
    template["source_files"] = rebound


def _archive_input_span(original, fee_source, earliest, archive_start, cutoff):
    days = original.get("preheat_days", 0)
    if type(days) is not int or days < 0:
        raise ValueError("coarse_archive_preheat")
    archived_start = min(earliest, archive_start - timedelta(days=days))
    archived_end = cutoff
    if fee_source and "start_ms" in fee_source:
        archived_start = min(archived_start, datetime.fromtimestamp(fee_source["start_ms"] / 1000, timezone.utc))
        archived_end = max(archived_end, datetime.fromtimestamp(fee_source["end_ms"] / 1000, timezone.utc))
    elif fee_source and fee_source.get("pages"):
        first_page = Path(fee_source["pages"][0]["path"]).stem
        archived_start = min(archived_start, datetime.fromtimestamp(int(first_page) / 1000, timezone.utc))
        archived_end = cutoff + timedelta(milliseconds=1)
    return archived_start, archived_end


def _archive_space(root, policy, slot, scope, *, published_start=None, replacement=None):
    """Build one immutable SPACE from reviewed originals, without evaluating returns."""
    policy_sha, index, markets = slot
    windows = [_read(root, pin)["identity"]["timerange"] for pin in policy["sources"]]
    if len(set(windows)) != len(windows):
        raise ValueError("coarse_archive_duplicate_window")
    source_index, market_index = divmod(index, len(markets))
    symbol = markets[market_index]
    market = policy["markets"][symbol]
    if type(market) is not dict or set(market) != {"template", "universe"}:
        raise ValueError("coarse_archive_market_source")
    source_pin, original_gap = (policy["sources"][source_index], None) if replacement is None else replacement
    manifest = _read(root, source_pin)
    original = manifest["identity"]
    version = core.digest(original)
    directory = paths._safe(root, f"state/native_input_versions/{version}")
    if Path(source_pin["path"]) != directory / "MANIFEST.json" or manifest.get("version") != version:
        raise ValueError("coarse_archive_identity")
    archive_start, cutoff = (datetime.strptime(value, "%Y%m%d").replace(tzinfo=timezone.utc)
                             for value in original["timerange"].split("-"))
    end = cutoff - timedelta(days=policy["exit_buffer_days"])
    coverage_end = cutoff - timedelta(days=1)
    start_buffer = policy.get("start_buffer_days", 0)
    if start_buffer >= (end - archive_start).days or not end < cutoff <= datetime.now(timezone.utc):
        raise ValueError("coarse_archive_window")
    start = archive_start + timedelta(days=start_buffer)
    template = _read(root, market["template"])
    if published_start is not None:
        if not start <= published_start < end:
            raise ValueError("coarse_published_archive_window")
        start = published_start
    _bind_archive_evaluator_sources(template)
    pair = symbol[:-4] + "/USDT:USDT"
    identity = template["recipe_identity"]
    if identity["pair"] != pair or identity["timeframe"] != "1h":
        raise ValueError("coarse_archive_template_pair")
    warmup = template["warmup_bars"]
    if type(warmup) is not int or not 0 < warmup <= 1500:
        raise ValueError("coarse_archive_warmup")
    earliest = start - timedelta(hours=max(warmup, 24))
    campaign = _read(root, policy["campaign"])
    iso = lambda value: value.strftime("%Y-%m-%dT%H:%M:%SZ")
    start_iso, end_iso = iso(start), iso(end)
    old_windows = campaign["split"]["windows"]
    if len(old_windows) != 1 or old_windows[0]["role"] != "development":
        raise ValueError("coarse_archive_campaign_window")
    campaign["split"]["windows"] = [dict(role="development", start=start_iso, end=end_iso)]
    universe = _read(root, market["universe"])
    matching = [event for event in universe["events"] if event["symbol"] == symbol]
    if not matching:
        raise ValueError("coarse_archive_market_pit")
    # Partial warmup coverage is checked against each candidate's true
    # expression lookback, not the broader downloaded or engine warmup.
    universe["events"] = matching
    rule = campaign["universe_rule"]
    intervals, _ = generator._universe(universe, rule, [(start, end)], cutoff)
    available = bool(intervals and intervals[0]["start"] == start_iso)
    unavailable = None if available else "MARKET_UNAVAILABLE_AT_WINDOW_START"
    observed, observed_source = min(
        ((generator._time(event["known_at"]), event["known_at"])
         for event in matching if event["eligible"] and all(event.get(key) == rule[key]
                                                            for key in ("exchange", "market", "quote"))),
        default=(start, start_iso),
    )
    # Account for the complete archived funding pages and original warmup
    # before reading them, even though the SDK trades inside a shorter window.
    name = pair.replace("/", "_").replace(":", "_") + "-1h-funding_rate.json"
    receipt = manifest["download_receipt"]
    clocks = receipt.get("funding_completion", {}) if published_start is not None else receipt["funding_completion"]
    fee_source = clocks.get(name)
    archived_start, archived_end = _archive_input_span(original, fee_source, earliest, archive_start, cutoff)
    reserved = paths.research_reserved_overlap(paths.research_reserved_windows(root), [(archived_start, archived_end)])
    if reserved is not None:
        _coarse_wait(root, "WAIT_GENERATED_RESERVED_WINDOW", scope=scope, reserved_interval=reserved,
                     archive_slot=dict(policy_sha256=policy_sha, index=index))
        raise _ArchiveReserved(reserved)
    funding, payload, files = _archive_payload(
        root, source_pin, manifest, pair, warmup, start, end, coverage_end,
        (archived_start, archived_end), fee_source, unavailable)
    context = paths._safe(root, f"records/native-generated-archive/{policy_sha}/{index}")
    data = context / "data"
    raw_funding = dict(path=str(data / "MANIFEST.json"), bytes=len(payload["MANIFEST.json"]),
                       sha256=source_pin["sha256"])
    template.update(datadir=str(data), data_files=files, raw_funding_manifest=raw_funding,
                    backtest_valuation_grid=dict(start=start_iso, end=end_iso, step_seconds=86400))
    identity.update(timerange=f"{start:%Y%m%d}-{end:%Y%m%d}",
                    data_sha256={name: pin["sha256"] for name, pin in files.items()},
                    raw_funding_manifest_sha256=source_pin["sha256"])
    evaluation = dict(sources=template["source_files"], capital=identity["capital"],
                      stake_amount=identity["stake_amount"], public_metadata_sha256=identity["public_metadata_sha256"],
                      raw_funding_manifest=source_pin["sha256"],
                      fill_assumption="FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST")
    data_sha = history._generated_digest(identity["data_sha256"])
    campaign.update(source_cutoff=iso(cutoff),
                    data_snapshot=dict(sha256=data_sha, bar_duration="1h", available_start=iso(earliest),
                                       available_end=iso(coverage_end), source_ref=str(context / "ARCHIVE.json")))
    campaign["evaluator"]["sha256"] = history._generated_digest(evaluation)
    universe["symbol_coverage"] = [dict(symbol=symbol, start=iso(max(earliest, observed)), end=iso(coverage_end),
        known_at=observed_source, data_sha256=data_sha, receipt_sha256=source_pin["sha256"])]
    generator._prepare(campaign, universe)
    history.pinned_sources(Path(history.__file__).resolve().parents[1], template["source_files"])
    with TemporaryDirectory() as folder:
        scratch = Path(folder)
        for name, raw in payload.items():
            file = scratch / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(raw)
        history._trend_history_coverage(scratch, template, iso(cutoff), required_warmup=template["warmup_bars"])
        if research_funding_clock.make_binding(scratch, _read(root, source_pin), [pair])["pairs"][pair] != funding:
            raise ValueError("coarse_archive_funding_binding")
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        description = dict(source=source_pin, market=symbol,
            archive_read_span=[value.isoformat().replace('+00:00', 'Z') for value in (archived_start, archived_end)],
            checked_hourly_coverage=[iso(earliest), iso(coverage_end)],
            execution_window=[start_iso, end_iso], funding_charge_interval="OPEN_EXCLUSIVE_CLOSE_INCLUSIVE")
        if original_gap is not None:
            description["original_gap"] = original_gap
        _coarse_seal(root, context / "ARCHIVE.json", description)
        for name, raw in payload.items():
            core.exclusive(paths._safe(root, data / name), raw)
        template_pin = _coarse_seal(root, context / "TEMPLATE.json", template)
        universe_pin = _coarse_seal(root, context / "UNIVERSE.json", universe)
        campaign_pin = _coarse_seal(root, context / "CAMPAIGN.json", campaign)
    profile = {key: campaign[key] for key in ("data_snapshot", "evaluator", "split", "source_cutoff")}
    profile.update(universe=universe_pin, templates={symbol: template_pin})
    return dict(schema=AUTOMATIC_SPACE, campaign=campaign_pin, profiles=[profile],
                profile_limits=[campaign["selection"]["maximum_survivors"]],
                coarse={"block_size": policy["block_size"]}, selection_order=STREAM_SELECTION,
                archive_slot=dict(policy_sha256=policy_sha, index=index))


def _archive_gap(root, policy_sha, index, market, source_sha):
    path = paths._safe(root, f"records/native-generated-archive/{policy_sha}/{index}/UNAVAILABLE.json")
    identity = dict(policy_sha256=policy_sha, index=index, market=market, source_sha256=source_sha)
    skipped = core.load(path, None)
    if skipped is not None and (
            type(skipped) is not dict or set(skipped) != set(identity) | {"reason"}
            or any(skipped[key] != value for key, value in identity.items())
            or type(skipped["reason"]) is not str or not skipped["reason"]):
        raise ValueError("coarse_archive_unavailable_receipt")
    return path, identity, skipped


def _seal_archive_gap(root, path, identity, error):
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        _coarse_seal(root, path, dict(identity, reason=str(error)))


def _next_archive_space(root, policy, old_space, scope, *, published=None, publications=()):
    position = _archive_slot(policy, old_space)
    if position is None:
        if not publications:
            return None
        markets = sorted(policy["markets"])
        position = core.digest(policy), len(policy["sources"]) * len(markets), markets, {}
    policy_sha, next_index, markets, waits = position
    count = len(policy["sources"]) * len(markets)
    previous_sha = (old_space.get("archive_slot") or {}).get("policy_sha256")
    previous_policies = []
    if previous_sha and previous_sha != policy_sha:
        for length, digest in _archive_policy_prefixes(policy):
            previous_policies.append((length * len(markets), digest))
            if digest == previous_sha:
                break
        else:
            previous_policies.clear()
    # Retry earlier reservations without rewinding the never-attempted suffix.
    # Both are frozen input order; availability cannot select by returns.
    for index in chain(sorted(map(int, waits)), range(next_index, count)):
        next_index = max(next_index, index + 1)
        slot = policy_sha, index, markets
        source_index, market_index = divmod(index, len(markets))
        market = markets[market_index]
        source_sha = policy["sources"][source_index]["sha256"]
        receipt, identity, skipped = _archive_gap(root, policy_sha, index, market, source_sha)
        # A prefix can record immutable gaps without publishing another SPACE.
        # Check each matching prefix since the last runnable slot.
        for previous_count, digest in previous_policies:
            if skipped is not None:
                break
            if index < previous_count:
                _, _, skipped = _archive_gap(root, digest, index, market, source_sha)
        if skipped is None:
            try:
                if published and source_sha in published:
                    following = _archive_space(root, policy, slot, scope, published_start=published[source_sha])
                else:
                    following = _archive_space(root, policy, slot, scope)
            except _ArchiveReserved as error:
                waits[str(index)] = str(error)
                continue
            except _ArchiveUnavailable as error:
                _seal_archive_gap(root, receipt, identity, error)
            else:
                waits.pop(str(index), None)
                if published:
                    following["archive_slot"]["published_inputs"] = True
                if waits or next_index > index + 1:
                    following["archive_slot"].update(next_index=next_index, reserved_waits=waits)
                return following
        waits.pop(str(index), None)
    repair = _next_archive_repair(root, policy, scope, publications, published or {}) if publications else None
    if repair not in (None, COARSE_WAIT):
        # The active repair records its original coordinate as index. The
        # separate ordinary cursor and reservations remain monotonic.
        repair["archive_slot"].update(policy_sha256=policy_sha, next_index=next_index,
                                      reserved_waits=waits, published_inputs=True)
        return repair
    expanded = _next_committed_archive_market(
        root, policy, old_space, scope, publications, next_index=next_index, waits=waits)
    if expanded is not None:
        return expanded
    return COARSE_WAIT if waits or repair == COARSE_WAIT else None


def _archive_repair_identity(gap, pin, start):
    return "repair-" + core.digest(dict(archive_gap=gap, alternate=pin, start=start.isoformat()))


def _archive_repair_receipt(root, gap):
    path, _, original = _archive_gap(root, gap["policy_sha256"], gap["index"], gap["market"], gap["source_sha256"])
    if original != gap or gap["reason"] != "MISSING_PINNED_MARKET_FILES":
        raise ValueError("coarse_archive_repair_original_gap")
    path = path.with_name("REPAIRED.json")
    receipt = core.load(path, None)
    if receipt is not None and (type(receipt) is not dict or set(receipt) != {"gap_sha256", "space_sha256"}
            or receipt["gap_sha256"] != core.digest(gap)
            or not re.fullmatch(r"[a-f0-9]{64}", str(receipt["space_sha256"]))):
        raise ValueError("coarse_archive_repair_receipt")
    return path, receipt


def _record_closed_archive_repair(root, pin, space):
    """Keep SPACE and cursor compatible with the previous resident reader."""
    if "archive_slot" not in space or len(space["profiles"]) != 1:
        return
    profile = space["profiles"][0]
    reference = profile["data_snapshot"].get("source_ref")
    if not isinstance(reference, str):
        return
    source = Path(reference)
    if (source.name != "ARCHIVE.json" or source.parent.parent.parent != root / "records/native-generated-archive"
            or not re.fullmatch(r"repair-[a-f0-9]{64}", source.parent.parent.name)):
        return
    current = core.load(paths._safe(root, source))
    gap = current["original_gap"]
    start = datetime.fromisoformat(current["execution_window"][0].replace("Z", "+00:00"))
    alternate = current["source"]
    if (source.parent.name != str(gap["index"]) or current["market"] != gap["market"]
            or source.parent.parent.name != _archive_repair_identity(gap, alternate, start)
            or alternate["sha256"] != _read(root, profile["templates"][gap["market"]])["raw_funding_manifest"]["sha256"]):
        raise ValueError("coarse_archive_repair_identity")
    path, previous = _archive_repair_receipt(root, gap)
    receipt = dict(gap_sha256=core.digest(gap), space_sha256=pin["sha256"])
    if previous is None:
        with core.snapshot_writes(root, wait=False):
            _require_unpaused(root)
            _coarse_seal(root, path, receipt)
    elif previous != receipt:
        raise ValueError("coarse_archive_repair_receipt")


def _next_archive_repair(root, policy, scope, publications, starts):
    """Use a complete committed same-window source only for a recorded missing market."""
    markets = sorted(policy["markets"])
    prefixes = [*_archive_policy_prefixes(policy)][::-1]
    prefixes.append((len(policy["sources"]), core.digest(policy)))
    committed = {}
    for pin, window in publications:
        committed.setdefault(window, []).append(pin)
    waiting = False
    for source_index, incumbent in enumerate(policy["sources"]):
        original = _read(root, incumbent)["identity"]
        window = original["timerange"]
        alternatives = [pin for pin in committed.get(window, ()) if pin != incumbent]
        if not alternatives:
            continue
        start = starts.get(incumbent["sha256"]) or (
            datetime.strptime(window.split("-")[0], "%Y%m%d").replace(tzinfo=timezone.utc)
            + timedelta(days=policy.get("start_buffer_days", 0)))
        for market_index, market in enumerate(markets):
            index = source_index * len(markets) + market_index
            names = {f"{market[:-4]}_USDT_USDT-1h-{kind}.json" for kind in ("futures", "mark", "funding_rate")}
            if names <= original["files"].keys():
                continue
            gap = None
            for length, digest in prefixes:
                if source_index < length:
                    _, _, gap = _archive_gap(root, digest, index, market, incumbent["sha256"])
                    if gap is not None:
                        break
            if gap is None or gap["reason"] != "MISSING_PINNED_MARKET_FILES":
                continue
            _, completed = _archive_repair_receipt(root, gap)
            if completed is not None:
                continue
            for pin in alternatives:
                if not names <= _read(root, pin)["identity"]["files"].keys():
                    continue
                repair_sha = _archive_repair_identity(gap, pin, start)
                receipt, identity, skipped = _archive_gap(root, repair_sha, index, market, pin["sha256"])
                if skipped is not None:
                    continue
                try:
                    return _archive_space(root, policy, (repair_sha, index, markets), scope,
                                          published_start=start, replacement=(pin, gap))
                except _ArchiveReserved:
                    waiting = True
                except _ArchiveUnavailable as error:
                    _seal_archive_gap(root, receipt, identity, error)
    return COARSE_WAIT if waiting else None


def _automatic_continuation(root, request, request_sha, current):
    _, policy = paths._read_research_slot(root)
    if not isinstance(policy, dict):
        return None
    edges = policy.get("generated_space_continuations", {})
    archive = policy.get("generated_archive_supply")
    old = request["automatic_space"]
    digest = old["sha256"]
    if digest not in edges and archive is None:
        return None
    if paths._profile_queue(policy) is None:
        raise ValueError("coarse_continuation_policy_scope")
    terminal = current["terminal"]
    old_space = _automatic_space(root, old)
    if (terminal.get("space_sha256") != old["sha256"]
            or terminal.get("ranges") != len(old_space["profiles"])
            or {row["range_index"] for row in terminal.get("range_summaries", [])} != set(range(len(old_space["profiles"])))
            or current.get("range_waits")):
        raise ValueError("coarse_continuation_terminal_scope")
    _record_closed_archive_repair(root, old, old_space)
    _record_closed_archive_market(root, old, old_space)
    publications = None
    publication_error = None
    if digest not in edges and old_space.get("archive_slot") is not None:
        try:
            archive_exhausted = _archive_slot(archive, old_space) is None
        except ValueError:
            # Keep fine work ahead of diagnosing a malformed successor policy.
            archive_exhausted = False
        if archive_exhausted and core.state_locked(root).get("native_input_publication_base") is None:
            from input_versions import committed_native_inputs

            try:
                publications = committed_native_inputs(root)
            except (ValueError, OSError, KeyError, TypeError) as error:
                # Other registered work still takes precedence over this archive.
                publication_error = error
            if publications == []:
                return None
    if research.next_registered_evaluation(root) is not None:
        return None
    if publication_error is not None:
        raise publication_error
    if digest in edges:
        return _activate_configured_successor(root, digest, edges, request_sha, previous_scope=current["scope"])
    if publications is None:
        from input_versions import committed_native_inputs

        publications = committed_native_inputs(root)
    archive, published = _published_archive_sources(root, archive, old_space, publications=publications)
    next_space = _next_archive_space(root, archive, old_space, current["scope"],
                                     published=published, publications=publications)
    if next_space in (None, COARSE_WAIT):
        return next_space
    return _activate_automatic_successor(root, next_space, request_sha, previous_scope=current["scope"])


def _record_closed_archive_market(root, pin, space):
    if len(space["profiles"]) != 1:
        return
    profile = space["profiles"][0]
    ref = profile["data_snapshot"].get("source_ref")
    if not isinstance(ref, str):
        return
    source = Path(ref)
    if (source.name != "ARCHIVE.json" or source.parent.name != "0"
            or source.parent.parent.parent != root / "records/native-generated-archive"
            or not re.fullmatch(r"market-[a-f0-9]{64}", source.parent.parent.name)):
        return
    archive = core.load(paths._safe(root, source))
    template = _read(root, profile["templates"][archive["market"]])
    if template["raw_funding_manifest"]["sha256"] != archive["source"]["sha256"]:
        raise ValueError("coarse_archive_market_completion_source")
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        _coarse_seal(root, source.with_name("MARKET_COMPLETED.json"),
                     dict(space_sha256=pin["sha256"], source=archive["source"], market=archive["market"]))


def _committed_market_readiness(root, pin, manifest, symbol, *, cutoff, start, markets):
    pair = symbol[:-4] + "/USDT:USDT"
    position = markets.get(symbol)
    if (position is None or position["contractType"] != "PERPETUAL"
            or position["quoteAsset"] != "USDT" or position["marginAsset"] != "USDT"
            or position["status"] != "TRADING"):
        raise _ArchiveUnavailable("MARKET_NOT_SUPPORTED_BY_FROZEN_RETURN_EXECUTOR")
    start_ms = int(start.timestamp() * 1000)
    cutoff_ms = int(cutoff.timestamp() * 1000)
    if not 0 < position["onboardDate"] < start_ms < cutoff_ms <= position["deliveryDate"]:
        raise _ArchiveUnavailable("MARKET_LIFECYCLE_OUTSIDE_ARCHIVE_WINDOW")
    name = pair.replace("/", "_").replace(":", "_") + "-1h-futures.json"
    source = manifest["identity"]["files"][name]
    path = paths._safe(root, Path(pin["path"]).parent / "futures" / name)
    raw = history._regular(path, 16 * 1024 * 1024)
    if len(raw) != source["bytes"] or sha256(raw).hexdigest() != source["sha256"]:
        raise ValueError("coarse_archive_candle_changed")
    # A later metadata snapshot proves executor compatibility. Eligibility at
    # the historical decision comes from a previously closed, traded candle.
    for stamp, opening, high, low, close, volume in json.loads(raw):
        closed = stamp + 3_600_000
        if position["onboardDate"] <= stamp < closed <= start_ms and min(opening, high, low, close, volume) > 0:
            return datetime.fromtimestamp(closed / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    raise _ArchiveUnavailable("NO_POSITIVE_CLOSED_BAR_BEFORE_DEVELOPMENT")


def _next_committed_archive_market(root, policy, old_space, scope, publications, *, next_index, waits):
    """Use committed markets when the fixed archive has no runnable work."""
    if not publications:
        return None
    fixed_markets = policy["markets"]
    parent = fixed_markets[sorted(fixed_markets)[0]]["template"]
    base = _read(root, parent)
    metadata = None
    waiting = False
    for pin, window in publications:
        manifest = _read(root, pin)
        files = manifest["identity"]["files"]
        exact = manifest["download_receipt"].get("funding_completion", {})
        candidates = set()
        for name, source in exact.items():
            match = re.fullmatch(r"([A-Z0-9]{1,24})_USDT_USDT-1h-funding_rate\.json", name)
            if match and source.get("verified_original_events") is True and source.get("pages"):
                prefix = name.removesuffix("funding_rate.json")
                if all(prefix + kind + ".json" in files for kind in ("futures", "mark", "funding_rate")):
                    candidates.add(match[1] + "USDT")
        for symbol in sorted(candidates - fixed_markets.keys()):
            left, right = (datetime.strptime(day, "%Y%m%d").replace(tzinfo=timezone.utc) for day in window.split("-"))
            first = left + timedelta(days=policy.get("start_buffer_days", 0))
            if first >= right - timedelta(days=policy["exit_buffer_days"]):
                continue
            key = "market-" + core.digest(dict(window=window, market=symbol, template=parent,
                campaign=policy["campaign"], start_buffer_days=policy.get("start_buffer_days", 0),
                exit_buffer_days=policy["exit_buffer_days"], block_size=policy["block_size"]))
            context = paths._safe(root, f"records/native-generated-archive/{key}/0")
            if (context / "MARKET_COMPLETED.json").exists():
                done = core.load(context / "MARKET_COMPLETED.json")
                if (type(done) is not dict or set(done) != {"space_sha256", "source", "market"}
                        or done["market"] != symbol or not re.fullmatch(r"[a-f0-9]{64}", str(done["space_sha256"]))
                        or done["source"] != core.load(context / "ARCHIVE.json").get("source")):
                    raise ValueError("coarse_archive_market_completion_receipt")
                continue
            identity = dict(policy_sha256=key, index=0, market=symbol, source_sha256=pin["sha256"])
            receipt = context / ("UNAVAILABLE-" + pin["sha256"] + ".json")
            if receipt.exists():
                previous = core.load(receipt)
                if not isinstance(previous, dict) or any(previous.get(k) != v for k, v in identity.items()):
                    raise ValueError("coarse_archive_unavailable_receipt")
                continue
            if metadata is None:
                cache = public_market_proxy_v1.FrozenPublicCache(base["public_cache_dir"], base["public_freeze"],
                    ledger_sha256=base["public_ledger_sha256"], freeze_sha256=base["public_freeze_sha256"])
                if cache.sha256 != base["recipe_identity"]["public_metadata_sha256"]:
                    raise ValueError("coarse_archive_market_public_source")
                metadata = {row["symbol"]: row for row in public_market_proxy_v1.document(cache.raw)["symbols"]}
            try:
                stem = symbol[:-4] + "_USDT_USDT-1h-funding_rate.json"
                earliest = first - timedelta(hours=max(base["warmup_bars"], 24))
                span = _archive_input_span(manifest["identity"], exact[stem], earliest, left, right)
                reserved = paths.research_reserved_overlap(paths.research_reserved_windows(root), [span])
                if reserved is not None:
                    _coarse_wait(root, "WAIT_GENERATED_RESERVED_WINDOW", scope=scope, reserved_interval=reserved,
                                 archive_slot=dict(policy_sha256=key, index=0))
                    raise _ArchiveReserved(reserved)
                observed = _committed_market_readiness(root, pin, manifest, symbol,
                                                       cutoff=right, start=first, markets=metadata)
                pair = symbol[:-4] + "/USDT:USDT"
                template = deepcopy(base)
                template["recipe_identity"]["pair"] = pair
                template["base_config"]["exchange"]["pair_whitelist"] = [pair]
                universe = dict(schema="pit_universe/v1", source_kind="historical_events", coverage="incomplete",
                    events=[dict(symbol=symbol, market="perpetual", exchange="binance_usdm", quote="USDT",
                        eligible=True, known_at=observed, effective_at=observed)])
                prep = context / pin["sha256"]
                with core.snapshot_writes(root, wait=False):
                    _require_unpaused(root)
                    market = dict(template=_coarse_seal(root, prep / "ADMISSION_TEMPLATE.json", template),
                                  universe=_coarse_seal(root, prep / "ADMISSION_UNIVERSE.json", universe))
                single = dict(policy, sources=[pin], markets={symbol: market})
                successor = _archive_space(root, single, (key, 0, [symbol]), scope)
            except _ArchiveReserved:
                waiting = True
                continue
            except _ArchiveUnavailable as error:
                _seal_archive_gap(root, receipt, identity, error)
                continue
            # Keep the original published prefix interpretable by the prior
            # reader. Granular market completion is tied to ARCHIVE.json.
            old_index = old_space.get("archive_slot", {}).get("index", 0)
            if not 0 <= old_index < next_index:
                raise ValueError("coarse_archive_market_prefix")
            index = old_index if str(old_index) not in waits else next(
                (i for i in range(next_index) if str(i) not in waits), None)
            if index is None:
                # Every fixed slot is still reserved. Leave the fixed cursor
                # unadvanced so it scans the original order after this market.
                del successor["archive_slot"]
            else:
                successor["archive_slot"] = dict(policy_sha256=core.digest(policy), index=index,
                    next_index=next_index, reserved_waits=waits, published_inputs=True)
            return successor
    return COARSE_WAIT if waiting else None


def _activate_configured_successor(root, digest, edges, request_sha, *, previous_scope):
    """Check cycles across both declaration identities before moving the pointer."""
    following = edges[digest]
    seen = set()
    while digest in edges:
        if digest in seen:
            raise ValueError("coarse_continuation_cycle")
        seen.add(digest)
        edge = edges[digest]
        if type(edge) is dict and set(edge) == {"allocation_source"}:
            pin = edge["allocation_source"]
            _allocation_source(root, pin)
            digest = pin["sha256"]
        else:
            _validate_automatic_space(root, edge)
            digest = sha256(core.canonical(edge) + b"\n").hexdigest()
    if set(following) == {"allocation_source"}:
        return _activate_request(root, request_sha, following, previous_scope=previous_scope)
    return _activate_automatic_successor(root, following, request_sha, previous_scope=previous_scope)


def _activate_automatic_successor(root, next_space, request_sha, *, previous_scope):
    digest = sha256(core.canonical(next_space) + b"\n").hexdigest()
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        pin = _coarse_seal(root, paths._safe(root, f"freeze/generated_spaces/{digest}/SPACE.json"), next_space)
    following = _automatic_request(root, pin, 0)
    return _activate_request(root, request_sha, following, previous_scope=previous_scope)


def _allocation_cursor(page, arm):
    receipt = page["allocation"]
    if receipt.get("selected_arm_id") == arm:
        return page["next_cursor"]
    for skipped in receipt["skipped_pages"]:
        if skipped["arm_id"] == arm and skipped["reason"] in {"NO_NEW_PROPOSALS", "DATA_PENDING"}:
            return skipped["next_cursor"]
    raise ValueError("coarse_allocation_cursor")


def _allocation_source(root, pin):
    source = _read(root, pin)
    expected = {"schema", "as_of", "criterion_id", "work_unit", "seed", "pilot_budget", "arms", "total_scan_budget"}
    if (type(source) is not dict or set(source) != expected or source["schema"] != "native_pilot_pool/v1"
            or type(source["total_scan_budget"]) is not int or source["total_scan_budget"] < 1
            or type(source["arms"]) is not dict or not source["arms"]):
        raise ValueError("coarse_allocation_source")
    return source


def _continue_exhausted_allocation(root, pin, request_sha, *, previous_scope):
    _, policy = paths._read_research_slot(root)
    if not isinstance(policy, dict):
        return None
    edges = policy.get("generated_space_continuations", {})
    digest = pin["sha256"]
    if digest not in edges:
        return None
    if paths._profile_queue(policy) is None:
        raise ValueError("coarse_continuation_policy_scope")
    return _activate_configured_successor(root, digest, edges, request_sha, previous_scope=previous_scope)


def _publish_next_allocation(root, request, request_sha, *, previous_scope):
    """Publish one page or its wait receipt using the original coarse pointer."""
    from producer import runtime_context_v1

    if not runtime_context_v1.execution_guard(root)["ok"]:
        return None
    journal = root / "records/qfthin_research.jsonl"
    if (journal.is_file() and history.other_running(root, None)
            or research.next_registered_evaluation(root) is not None):
        return None
    pending = {}
    for _ in _coarse_rows(_coarse_scan(root), pending):
        pass
    if pending:
        _coarse_wait(root, "WAIT_COARSE_ORIGINAL_SCOPE", blocks=list(pending))
        return COARSE_WAIT
    source_pin = request["allocation_source"]
    source = _allocation_source(root, source_pin)
    now = datetime.now(timezone.utc)
    cutoff = datetime.fromisoformat(source["as_of"].replace("Z", "+00:00"))
    if cutoff.tzinfo is None or cutoff > now:
        raise ValueError("coarse_allocation_source_clock")
    progress = dict(source_sha256=source_pin["sha256"], previous=None, arm_pages={}, scanned=0)
    if "allocation_progress" in request:
        progress = _read(root, request["allocation_progress"])
        if (type(progress) is not dict or set(progress) != {"source_sha256", "previous", "arm_pages", "scanned"}
                or progress["source_sha256"] != source_pin["sha256"]
                or type(progress["scanned"]) is not int or not 0 <= progress["scanned"] <= source["total_scan_budget"]
                or type(progress["arm_pages"]) is not dict or not set(progress["arm_pages"]) <= set(source["arms"])):
            raise ValueError("coarse_allocation_progress")
    remaining = source["total_scan_budget"] - progress["scanned"]
    if remaining == 0:
        successor = _continue_exhausted_allocation(root, source_pin, request_sha, previous_scope=previous_scope)
        if successor is not None:
            return successor
        _coarse_wait(root, "FROZEN_ALLOCATION_BUDGET_USED", source_sha256=source_pin["sha256"], scanned=progress["scanned"])
        return COARSE_WAIT
    arms, requests = [], {}
    waiting = []
    reserved = paths.research_reserved_windows(root)
    for name, pin in sorted(source["arms"].items()):
        if type(name) is not str or not name:
            raise ValueError("coarse_allocation_arm")
        original = _read(root, pin)
        _validate_coarse_request(original)
        if set(original) != {"campaign", "universe", "templates", "coarse"}:
            raise ValueError("coarse_allocation_arm_request")
        spec = _read(root, original["campaign"])
        if (datetime.fromisoformat(spec["source_cutoff"].replace("Z", "+00:00")) > cutoff
                or paths.research_reserved_overlap(reserved, _campaign_spans(spec)) is not None):
            waiting.append(name)
            continue
        arm = dict(arm_id=name, spec=spec, universe=_read(root, original["universe"]), cpu_seconds_per_unit=None)
        prior = progress["arm_pages"].get(name)
        if prior is not None:
            cursor = _allocation_cursor(_read(root, prior), name)
            if cursor is None:
                continue
            arm["cursor"] = cursor
        requests[name] = original
        arms.append(arm)
    if not arms:
        if not waiting:
            successor = _continue_exhausted_allocation(root, source_pin, request_sha, previous_scope=previous_scope)
            if successor is not None:
                return successor
        observation = "WAIT_ALLOCATED_FROZEN_INPUT" if waiting else "FROZEN_ALLOCATION_EXHAUSTED"
        _coarse_wait(root, observation, source_sha256=source_pin["sha256"], arms=waiting)
        return COARSE_WAIT

    pool = {key: source[key] for key in ("as_of", "criterion_id", "work_unit", "seed", "pilot_budget")}
    pool.update(schema="research_allocation_pool/v1", policy="pilot", arms=arms, observations=[])
    previous_pin = progress["previous"]
    previous = _read(root, previous_pin) if previous_pin is not None else None

    def history_rows():
        return _coarse_rows(_coarse_scan(root), {})

    page = allocation_rules.allocate_page(pool, history_rows,
        limit=min(item["coarse"]["block_size"] for item in requests.values()),
        scan_limit=remaining, previous=previous)
    decision = page["allocation"]
    if decision["scan_budget"]["scanned"] == 0:
        _coarse_wait(root, "WAIT_ALLOCATED_FROZEN_INPUT", source_sha256=source_pin["sha256"],
                     arms=waiting, detail=decision["skipped_pages"])
        return COARSE_WAIT
    selected = decision["selected_arm_id"]
    raw = core.canonical(page) + b"\n"
    directory = root / "freeze/generated_spaces" / source_pin["sha256"] / "allocation"
    with core.snapshot_writes(root, wait=False):
        _require_unpaused(root)
        page_pin = _coarse_seal(root, directory / (sha256(raw).hexdigest() + ".json"), page)
        arm_pages = dict(progress["arm_pages"])
        for skipped in decision["skipped_pages"]:
            if skipped["reason"] in {"NO_NEW_PROPOSALS", "DATA_PENDING"}:
                arm_pages[skipped["arm_id"]] = page_pin
        if selected is not None:
            arm_pages[selected] = page_pin
        following_progress = dict(progress, previous=page_pin, arm_pages=arm_pages,
                                  scanned=progress["scanned"] + decision["scan_budget"]["scanned"])
        payload = core.canonical(following_progress) + b"\n"
        progress_pin = _coarse_seal(root, directory / (sha256(payload).hexdigest() + ".json"), following_progress)
    following = dict(allocation_source=source_pin, allocation_progress=progress_pin)
    if selected is not None:
        following.update(requests[selected], allocation=dict(page=page_pin, previous=previous_pin,
                         arm_previous=progress["arm_pages"].get(selected)))
    return _activate_request(root, request_sha, following, previous_scope=previous_scope)


def _coarse_advance_scope(root, request, request_sha, scope):
    if research.next_registered_evaluation(root) is not None:
        return None  # Finish the original fine work before using the next frozen scope.
    following = _read(root, request["successor_request"])
    _validate_coarse_request(following)
    if following["campaign"]["sha256"] == request["campaign"]["sha256"]:
        old_allocation, new_allocation = request.get("allocation"), following.get("allocation")
        if (old_allocation is None or new_allocation is None
                or new_allocation["previous"] != old_allocation["page"]
                or new_allocation["page"] == old_allocation["page"]):
            raise ValueError("coarse_successor_unchanged_campaign")
    campaign = _read(root, following["campaign"])
    reserved = paths.research_reserved_windows(root)
    if reserved and _reserved_window_wait(root, reserved, _campaign_spans(campaign), scope):
        return COARSE_WAIT
    if datetime.fromisoformat(campaign["source_cutoff"].replace("Z", "+00:00")) > datetime.now(timezone.utc):
        _coarse_wait(root, "WAIT_COARSE_SUCCESSOR_INPUT", scope=scope, source_cutoff=campaign["source_cutoff"])
        return COARSE_WAIT
    _read(root, following["universe"])
    for template in following["templates"].values():
        plan = _read(root, template)
        if reserved and _reserved_window_wait(root, reserved, [history.generated_input_span(plan)], scope):
            return COARSE_WAIT
    return _activate_request(root, request_sha, following, previous_scope=scope)


def _coarse_close_reserved_pending(root, pending, reserved):
    """Settle only blocks whose frozen inputs are no longer for development."""
    for block, origin in list(pending.items()):
        receipt = paths._safe(root, "records/" + block + "/" + COARSE_RESERVED_FAILURE)
        replay = receipt.exists()
        if not replay and not reserved:
            continue
        base, plan = _coarse_plan(root, origin)
        if replay:
            # A receipt written before the journal append retains its original
            # interval even when the current reservation list has changed.
            prior = json.loads(history._regular(receipt, core.MAX_STATE))
            interval = prior["reserved_interval"]
            if not isinstance(interval, str) or not interval:
                raise ValueError("coarse_reserved_receipt_interval")
        else:
            spans = [history.generated_input_span(_read(root, spec["inputs"]["plan"]))
                     for spec in plan["members"].values()]
            interval = paths.research_reserved_overlap(reserved, spans)
        if interval is not None:
            _require_unpaused(root)
            _coarse_result(root, origin, base, plan, reserved_interval=interval)
            del pending[block]


def _coarse_locked(root, request, request_sha):
    """Keep at most one prepared successor while the current block runs."""
    from producer import runtime_context_v1

    _validate_coarse_request(request)
    automatic = "automatic_space" in request
    if automatic and request != _automatic_request(root, request["automatic_space"], request["range_index"]):
        raise ValueError("coarse_automatic_request_changed")
    scope = _request_scope(request, request_sha)
    current = core.load(root / SCAN_STATE, {})
    allocation = request.get("allocation")
    settled_prior_allocation = ("allocation_source" in request and allocation is not None
        and current.get("allocation_page") == allocation["page"] and current.get("scope") not in (None, scope)
        and current.get("stop") == "FROZEN_CAMPAIGN_SCANNED" and current.get("fine_handoff_complete") is True)
    allocation_scope = current["scope"] if settled_prior_allocation else scope
    pending = {}
    allocation_ready = None
    for row in _coarse_rows(_coarse_scan(root), pending):
        result = row.get("result", {})
        if (allocation is not None and isinstance(result, dict) and result.get("kind") == COARSE_KIND
                and result["state"] == "READY" and result["scope"] == allocation_scope):
            if allocation_ready is not None:
                raise ValueError("coarse_allocation_duplicate_ready")
            allocation_ready = row
    if allocation_ready is not None:
        _, ready = _coarse_plan(root, allocation_ready)
        if ready["cursor"].get("allocation_page") != request["allocation"]["page"]:
            raise ValueError("coarse_allocation_ready")
        if not settled_prior_allocation and (
                current.get("scope") != scope or current.get("scanned", 0) < ready["cursor"]["scanned"]):
            with core.snapshot_writes(root, wait=False):
                _require_unpaused(root)
                current = ready["cursor"]
                core.atomic(root / SCAN_STATE, current)
    if pending and runtime_context_v1.execution_guard(root)["ok"]:
        _coarse_close_reserved_pending(root, pending, paths.research_reserved_windows(root))
    if any(((row["result"].get("automatic_space") != request["automatic_space"]
             or row["result"].get("node_source_manifest_sha256") != os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")) if automatic else
            row["result"]["scope"] != scope) for row in pending.values()):
        _coarse_wait(root, "WAIT_COARSE_ORIGINAL_SCOPE", blocks=list(pending), requested_scope=scope)
        return COARSE_WAIT
    # First consult the original terminal checkpoint before clearing a cursor
    # whose loaded-source identity differs. Only fully settled work can move on.
    if settled_prior_allocation and not pending:
        if allocation_ready is None or current["scanned"] != ready["cursor"]["scanned"]:
            raise ValueError("coarse_allocation_terminal_binding")
        return _publish_next_allocation(root, request, request_sha, previous_scope=allocation_scope)
    if (automatic and not pending and current.get("automatic_space") == request["automatic_space"]
            and current.get("range_index") == request["range_index"]
            and current.get("stop") == "FROZEN_CAMPAIGN_SCANNED" and current.get("fine_handoff_complete") is True
            and (current.get("terminal") or {}).get("state") == "AUTOMATIC_DECLARATION_COMPLETE"
            and not history.other_running(root, None) and runtime_context_v1.execution_guard(root)["ok"]):
        return _automatic_continuation(root, request, request_sha, current)
    if automatic:
        cursors = [_coarse_plan(root, row)[1]["cursor"] for row in pending.values()]
        if current.get("automatic_space") == request["automatic_space"]:
            cursors.append(current)
        # A READY can survive failure of SCAN_STATE. Conversely an empty
        # scanned page can be newer than every pending READY. Index order is
        # not time order once a formerly waiting profile is revisited.
        latest = max(cursors, key=lambda item: (item.get("preparation_sequence", 0), item["range_index"]),
                     default={"range_index": request["range_index"]})
        last_index = latest["range_index"]
        if latest.get("preparation_sequence", 0) > current.get("preparation_sequence", 0):
            with core.snapshot_writes(root, wait=False):
                _require_unpaused(root)
                core.atomic(root / SCAN_STATE, latest)
            current = latest
        if last_index != request["range_index"]:
            following = _automatic_request(root, request["automatic_space"], last_index)
            return _activate_request(root, request_sha, following, previous_scope=scope)
    if current.get("scope") != scope:
        current = (_automatic_cursor(current, request["automatic_space"], request["range_index"])
                   if automatic else {})
        if current.get("scope") != scope:
            current = {}
    matching = [row for row in pending.values() if row["result"]["scope"] == scope]
    if matching:
        newest = matching[-1]
        _, ready = _coarse_plan(root, newest)
        if ready["cursor"]["scanned"] > current.get("scanned", 0):
            current = ready["cursor"]
    if (root / "records/qfthin_research.jsonl").is_file() and history.other_running(root, None):
        return None
    settled = not pending and current.get("stop") == "FROZEN_CAMPAIGN_SCANNED"
    completed = settled and current.get("fine_handoff_complete") is True
    if completed and "allocation_source" in request:
        return _publish_next_allocation(root, request, request_sha, previous_scope=scope)
    if completed and "successor_request" not in request:
        return None
    if not runtime_context_v1.execution_guard(root)["ok"]:
        return None
    if completed:
        return _coarse_advance_scope(root, request, request_sha, scope)
    campaign = _read(root, request["campaign"])
    if datetime.fromisoformat(campaign["source_cutoff"].replace("Z", "+00:00")) > datetime.now(timezone.utc):
        if automatic:
            _coarse_wait(root, "WAIT_COARSE_SUCCESSOR_INPUT", scope=scope, source_cutoff=campaign["source_cutoff"])
            _automatic_wait(root, request)
            following = _automatic_next(root, request, request_sha, scope)
            return following if following in (None, COARSE_WAIT) else SCAN_ADVANCED
        return None
    if settled:
        if automatic:
            handoff = _automatic_handoff(root, request)
            following = _automatic_next(root, request, request_sha, scope)
            if following is not None:
                return following if following == COARSE_WAIT else SCAN_ADVANCED
            if handoff == COARSE_WAIT:
                return COARSE_WAIT
            with core.snapshot_writes(root, wait=False):
                _require_unpaused(root)
                current = core.load(root / SCAN_STATE, current)
                terminal = dict(state="AUTOMATIC_DECLARATION_COMPLETE",
                    space_sha256=request["automatic_space"]["sha256"],
                    ranges=len(_automatic_space(root, request["automatic_space"])["profiles"]),
                    completion_policy="FROZEN_PROFILE_BUDGETS", last_range_space_exhausted=current.get("space_exhausted"),
                    last_range_unscanned_coordinates=current.get("unscanned_coordinates", "UNKNOWN"),
                    range_summaries=sorted(current["range_summaries"].values(), key=lambda item: item["range_index"]))
                terminal["unscanned_coordinates"] = sum(item["unscanned_coordinates"] for item in terminal["range_summaries"])
                core.atomic(root / SCAN_STATE, dict(current, fine_handoff_complete=True, terminal=terminal))
                core.observe_changed(root, nr_evaluation=terminal)
            return SCAN_ADVANCED
        return _coarse_fine_handoff(root, scope, current, campaign)
    universe = _read(root, request["universe"])
    next_block = None
    if not pending:
        origin = _coarse_next(root, request, scope, request_sha, current, campaign, universe)
        if origin == COARSE_WAIT:
            if automatic:
                _automatic_wait(root, request)
                following = _automatic_next(root, request, request_sha, scope)
                return COARSE_WAIT if following in (None, COARSE_WAIT) else SCAN_ADVANCED
            return COARSE_WAIT
        if origin is None:
            return SCAN_ADVANCED
        base, ready = _coarse_plan(root, origin)
        current = ready["cursor"]
    else:
        origin = next(iter(pending.values()))
        base, ready = _coarse_plan(root, origin)
    with ThreadPoolExecutor(max_workers=1) as preparation:
        # Keep one bounded executable successor. With no buffered READY block,
        # known coverage is zero, so refill immediately even without a timing
        # sample; UNKNOWN is never converted to an invented rate or ETA.
        if len(pending) < 2:
            if not current.get("stop"):
                next_block = preparation.submit(_coarse_next, root, request, scope, request_sha, current, campaign, universe)
            elif automatic:
                next_block = preparation.submit(_automatic_next, root, request, request_sha, scope)
        run_started = time.monotonic()
        final = _coarse_result(root, origin, base, ready)
        run_wall_seconds = time.monotonic() - run_started
        following = next_block.result() if next_block is not None else None
    observation = dict(state="COARSE_BLOCK_"+final["result"]["state"], result_record_id=final["record_id"],
        block=origin["experiment_id"], ready_members=len(ready["members"]),
        prepared_successor=following["experiment_id"] if isinstance(following, dict) else None,
        successor_state=following if following == COARSE_WAIT else None)
    if automatic:
        handoff = _automatic_handoff(root, request)
        latest = core.load(root / SCAN_STATE, {})
        buffered = {name: row for name, row in pending.items() if name != origin["experiment_id"]}
        if isinstance(following, dict):
            buffered[following["experiment_id"]] = following
        buffered_members = sum(len(row["result"]["members"]) for row in buffered.values())
        same_scope = all(row["result"]["scope"] == origin["result"]["scope"] for row in buffered.values())
        coverage = (buffered_members * run_wall_seconds / len(ready["members"])
                    if buffered_members and ready["members"] and same_scope else
                    0 if not buffered_members else "UNKNOWN")
        observation.update(automatic_space=request["automatic_space"]["sha256"],
            measured_block_wall_seconds=run_wall_seconds,
            measured_refill_wall_seconds=latest.get("last_refill_wall_seconds", "UNKNOWN"),
            executable_buffer_members=buffered_members, executable_coverage_seconds=coverage,
            coverage_basis="CURRENT_BLOCK_SAME_FROZEN_SCOPE_ONLY" if isinstance(coverage, (int, float)) else "UNKNOWN",
            fine_handoff=handoff)
    with core.snapshot_writes(root):
        core.observe(root, nr_evaluation=observation)
    return SCAN_ADVANCED
