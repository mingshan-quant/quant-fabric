"""R40 new closed-data inputs inside the original resident loop, never a scheduler.

Old jobs retain their original config/data/rules. New IS ranges start 20260901;
after the first range only unused complete UTC days enter another version.
Two complete days are needed by the existing two chronological date-only folds.
"""
from datetime import datetime, timedelta, timezone
import json
import math
from decimal import Decimal
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import time
import supply_core as S

# The resident executes this file directly; Python otherwise puts only the
# producer directory on sys.path, hiding the sibling producer package.
if __name__ == "__main__" and not __package__:
    # Do not put writable project files ahead of Python's standard library.
    root = Path(__file__).resolve().parent.parent
    sys.path.append(str(root))
    # Installed TEST children validate generic expression preheat before staging.
    sys.path.append(str(root / "tools"))

SCOPE = "R40-new-closed-input-v1"
ANCHOR = "20260901"
DOWNLOAD_LIMIT = 2_000_000_000
FILE_LIMIT = 64 * 1024**2
FUNDING_PAGE_LIMIT = 1000
FUNDING_EVENT_IDENTITY = "SYMBOL_TIME_RATE_TYPE_V1"
FUNDING_TIME_CONTRACT = "EXACT_MS_V1"
EXPRESSION_B_ORIGINALS = {
    'profile':'a3159fc97e244171afcf2bc04f0ebed2cea1e4fcd6aee1c0ba714baf92711607',
    'packet':'66d36077c79cdea13864ba904b5f1a5362d26b531bab190da7aa61b59cacc67b',
    'pit':'b89c84f6060c7f1701ca65460190a90c900bee253afeaa297c53cd8f90ae2ac9',
    'source':'e5e2beccf926be08c3cde09ed1b0f332ee36f6ab0113727212c85709f1754c78',
    'config':'e0e366439e25000fcef6987af1a254722621495594f77c2b46f1f546f0e6fe28',
    'funding_index':'c7382e799dda09488f8c98b857487496fc6ccb17879fde679138ac1ddd0f5406',
}


def expression_b_originals(root):
    """Read this one frozen research bundle; never select or register a job."""
    result={}
    for name,digest in EXPRESSION_B_ORIGINALS.items():
        path=safe(root,'freeze/expression-b-originals/'+name)
        if not path.is_file() or path.is_symlink() or not 0<path.stat().st_size<=8_000_000:
            raise ValueError('input_expression_b_original_changed')
        raw=path.read_bytes()
        if S.digest(raw)!=digest:raise ValueError('input_expression_b_original_changed')
        result[name]=raw
    return result
PAIR_NAMES = ("BTC_USDT_USDT", "ETH_USDT_USDT", "BNB_USDT_USDT")
KINDS = ("futures", "mark", "funding_rate")
NAMES = tuple(p + "-1h-" + k + ".json" for p in PAIR_NAMES for k in KINDS)
SOURCE_PINS = {
    "runner/download_data.ps1": "909cb785d9767afccec53078877e8115ef061771dae16945fef1be305a9aee55",
    "config/qfthin_dl.json": "a9b59e5e7bb93b1485ec51b76858db9c52a743b8054937fb550a3cdfe54bdf13",
}
CHILD_ERROR_CLASSES = frozenset({
    "ModuleNotFoundError", "ImportError", "FileNotFoundError", "PermissionError",
    "ValueError", "TypeError", "OSError", "TimeoutError", "RuntimeError", "KeyError",
})
NATIVE_PROFILE = {"mode": "TEST", "live": False, "engine": "2026.10",
                  "platform": "linux/arm64",
                  "manifest_digest": "sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c",
                  "pairs": ["BTC/USDT:USDT"], "timeframe": "1h"}
BO2_PREHEAT = "R55-BO2-unchanged-window-preheat-v1"


def _configured_native_profile(pairs, *, version=None):
    if version is None and os.environ.get("QF_NATIVE_ENGINE_IMAGE"):
        from producer.runtime_context_v1 import configured_engine
        version = configured_engine()[1]["version"]
    if version in (None, "2026.10"):
        return dict(NATIVE_PROFILE, pairs=pairs)
    if version == "2026.11":
        from producer.node_runtime_v1 import LOCAL_ENGINE_11
        return dict(NATIVE_PROFILE, pairs=pairs, engine=version,
                    manifest_digest=LOCAL_ENGINE_11["manifest_digest"])
    raise ValueError("native_input_profile")


def native_plan(plan):
    if type(plan) is not dict or type(plan.get("identity")) is not dict:
        return False
    profile = plan["identity"].get("native_profile")
    if profile is None:
        return False
    configured = plan["identity"].get("research_configuration")
    expected = NATIVE_PROFILE
    if configured is not None:
        import continuing_plan as C
        configuration = C.research_configuration(configured["value"])
        if plan['identity'].get('funding_time_contract') != configuration.get('funding_time_contract'):
            raise ValueError('native_funding_time_contract_identity')
        if plan['identity'].get('funding_archive_index_sha256') != configuration.get('funding_archive_index_sha256'):
            raise ValueError('native_funding_archive_index_identity')
        if type(profile) is not dict or "engine" not in profile:
            raise ValueError("native_input_profile")
        expected = _configured_native_profile(configuration["pairs"], version=profile["engine"])
    elif plan['identity'].get('funding_time_contract') is not None:
        raise ValueError('native_funding_time_contract_identity')
    if S.canonical(profile) != S.canonical(expected):
        raise ValueError("native_input_profile")
    return True


def native_preheat(plan):
    identity = plan.get("identity", {}) if type(plan) is dict else {}
    if type(identity) is not dict:
        raise ValueError("native_preheat_scope")
    target = identity.get("preheat_completion")
    if target is None:
        return False
    if (not native_plan(plan) or type(target) is not dict or set(target) != {
            "purpose", "only_legacy_param_id", "required_previous_hours", "source_input_version",
            "source_catalogue_id", "source_member_id", "source_candidate_hash",
            "original_startup_candle_count", "effective_startup_candle_count"}
            or target["purpose"] != BO2_PREHEAT or target["only_legacy_param_id"] != "BO2"
            or type(target["required_previous_hours"]) is not int or target["required_previous_hours"] != 55
            or type(target["original_startup_candle_count"]) is not int or target["original_startup_candle_count"] != 40
            or type(target["effective_startup_candle_count"]) is not int
            or target["effective_startup_candle_count"] != max(target["original_startup_candle_count"], target["required_previous_hours"])
            or type(identity.get("preheat_days")) is not int or identity["preheat_days"] != 3
            or target["source_input_version"] != identity.get("previous_input_version")
            or any(type(target[k]) is not str or not re.fullmatch(r"[0-9a-f]{64}", target[k])
                   for k in ("source_input_version", "source_catalogue_id", "source_member_id", "source_candidate_hash"))):
        raise ValueError("native_preheat_scope")
    return True


def preheat_days(plan):
    if plan["identity"].get("research_configuration") is not None:
        import continuing_plan as C
        configuration = C.research_configuration(plan["identity"]["research_configuration"]["value"])
        return configuration["preheat_hours"] // 24
    if native_preheat(plan):
        return 3
    if type(plan["identity"].get("preheat_days", 2)) is not int or plan["identity"].get("preheat_days", 2) != 2:
        raise ValueError("input_preheat_scope")
    return 2


def make_native_preheat_plan(root, source_version, target, attempt=1):
    """One BO2's missing warmup; evaluation, rules and global current stay fixed."""
    root = Path(root)
    if type(attempt) is not int or not 1 <= attempt <= 2:
        raise ValueError("native_preheat_attempt_bound")
    old = resolve(root, {"input_version": source_version})
    if not native_plan(old["manifest"]) or native_preheat(old["manifest"]):
        raise ValueError("native_preheat_original_input_required")
    start, end = map(day, old["manifest"]["identity"]["timerange"].split("-"))
    if (end-start < timedelta(days=2) or end-start > timedelta(days=29)
            or start-timedelta(days=3) <= day(old["rules"]["ranges"]["out_of_sample_reserved"].split("-")[1])):
        raise ValueError("native_preheat_window_scope")
    base = old["config_path"].parent
    sources = {str((base/n).relative_to(root)): S.file_hash(base/n)
               for n in ("config.json", "rules.json", "MANIFEST.json", *("futures/"+n for n in S.DATA_NAMES))}
    identity = {"scope": SCOPE, "native_profile": json.loads(S.canonical(NATIVE_PROFILE)),
                "timerange": old["manifest"]["identity"]["timerange"], "preheat_days": 3,
                "previous_input_version": source_version, "sources": sources,
                "preheat_completion": json.loads(S.canonical(target))}
    plan = {"ready": True, "identity": identity, "plan_id": S.digest(identity),
            "execution_id": S.digest(identity)+"-%04d" % attempt, "attempt": attempt,
            "download_timerange": (start-timedelta(days=3)).strftime("%Y%m%d")+"-"+end.strftime("%Y%m%d")}
    native_preheat(plan)
    return plan


def _preheat_overlap(root, plan, base):
    """Compare every prior row/column, including its original 48h warmup."""
    native_preheat(plan)
    version = plan["identity"]["previous_input_version"]
    old_base = version_path(root, version, native=True)
    if "preheat_completion" in S.load(old_base/"MANIFEST.json")["identity"]:
        raise ValueError("native_preheat_original_input_required")
    old = resolve(root, {"input_version": version})
    if (not native_plan(old["manifest"]) or preheat_days(old["manifest"]) != 2
            or plan["identity"]["timerange"] != old["manifest"]["identity"]["timerange"]):
        raise ValueError("native_preheat_window_changed")
    proof = {}
    for name in S.DATA_NAMES:
        old_path = old_base/"futures"/name
        meta = validate_data(old_path, name, old["manifest"])
        rows = json.loads(old_path.read_bytes())
        extended = json.loads((base/"futures"/name).read_bytes())
        overlap = [row for row in extended if row[0] >= meta["first_utc_ms"]]
        if S.canonical(overlap) != S.canonical(rows):
            raise ValueError("native_preheat_original_rows_changed")
        proof[name] = {"source_sha256": meta["sha256"], "source_rows": len(rows),
                       "row_values_sha256": S.digest(S.canonical(rows))}
    return proof


def complete_native_preheat(root, plan, python, *, run=None):
    """A bounded existing downloader call, not a new scheduler/current writer."""
    if not native_preheat(plan):
        raise ValueError("native_preheat_scope")
    expected = make_native_preheat_plan(root, plan["identity"]["previous_input_version"],
                                        plan["identity"]["preheat_completion"], plan["attempt"])
    if plan != expected:
        raise ValueError("native_preheat_plan_changed")
    root = Path(root)
    with S.lock(root/"state/.core-input.lock", wait=False):
        if S.control(root)["pause_new"]:
            return {"state": "PAUSED_NEW_INPUT"}
        path = safe(root, "state/input_download/"+plan["execution_id"]+".plan.json")
        S.exclusive(path, S.canonical(plan)+b"\n")
        receipt_path = path.with_name(plan["execution_id"]+".receipt.json")
        receipt = S.load(receipt_path)
        if receipt is None:
            if stage_path(root, plan).exists():
                return {"state": "DOWNLOAD_RECONCILE_REQUIRED", "reason": "unreceipted_stage"}
            guard = _download_admission(root)
            if not guard['ok']:return {'state':'WAIT_INPUT_RESOURCES','reason':guard['reason']}
            (run or child)(root, plan, python)
            receipt = S.load(receipt_path)
        if receipt is None or receipt.get("status") != "EXITED":
            return {"state": "DOWNLOAD_RECONCILE_REQUIRED", "reason": "inspect_original_receipt_no_recompute"}
        if receipt.get("exit_code") != 0 or receipt.get("resource_stop"):
            return {"state": "DOWNLOAD_FAILED", "execution_id": plan["execution_id"], "receipt": receipt}
        return {"state": "PREHEAT_PUBLISHED_NOT_GLOBAL_CURRENT", "input_version": publish(root, plan, receipt)}


def stage_path(root, plan):
    prefix = "state/native_input_staging/" if native_plan(plan) else "data/input_staging/"
    return safe(root, prefix + plan["execution_id"])


def version_path(root, version, *, native=False):
    return safe(root, ("state/native_input_versions/" if native else "data/input_versions/") + version)


def input_names(plan):
    if plan.get("identity", {}).get("research_configuration") is not None:
        configuration = plan["identity"]["research_configuration"]["value"]
        return tuple(pair.replace("/", "_").replace(":", "_")+"-1h-"+kind+".json"
                     for pair in configuration["pairs"] for kind in KINDS)
    return S.DATA_NAMES if native_plan(plan) else NAMES


def day(value):
    if type(value) is not str or not re.fullmatch(r"\d{8}", value):
        raise ValueError("input_day")
    return datetime.strptime(value, "%Y%m%d").replace(tzinfo=timezone.utc)


def safe(root, rel):
    root, path = Path(root), Path(root) / rel
    if path.resolve().is_relative_to(root.resolve()) is False:
        raise ValueError("input_path")
    current = path
    while current != root:
        if current.is_symlink():
            raise ValueError("input_symlink")
        current = current.parent
    return path


def managed_bytes(root):
    """Physical new download files, including incomplete attempts; never reset."""
    total = 0
    for rel in ("data/futures", "data/input_versions", "data/input_staging",
                "state/native_input_versions", "state/native_input_staging", "state/native_input_seeds"):
        directory = safe(root, rel)
        if not directory.exists():
            continue
        for path in directory.rglob("*"):
            if path.is_symlink():
                raise ValueError("input_symlink")
            if path.is_file() and rel.startswith("state/native_input_"):
                total += path.stat().st_size
            elif path.is_file() and path.name in NAMES:
                total += path.stat().st_size
            elif path.is_file() and path.suffix == ".json" and path.name not in ("MANIFEST.json", "config.json", "rules.json"):
                # An unknown data object is not a free unaccounted allowance.
                total += path.stat().st_size
    return total


def resolve(root, job=None):
    """Only an explicit version binding changes a job's inputs; old paths stay."""
    root = Path(root)
    if (job or {}).get("cost_context") is not None:
        import cost_application_runtime_v1 as Cost
        return Cost.resolve(root, job)
    if any(k in (job or {}) for k in ("pair_context_id", "pair_context_manifest_sha256")):
        return _pair_context(root, job)
    if (job or {}).get("historical_version"):
        import history_runtime as H
        return H.context(root, job)
    if (job or {}).get("pair") not in (None, "BTC/USDT:USDT"):
        raise ValueError("explicit_pair_context_required")
    version = (job or {}).get("input_version")
    if version is None:
        config = root / "config/qfthin_bt.json"
        rules = S.load(root / "freeze/rules.json")
        return {"config_path": config, "config": S.load(config), "rules": rules,
                "data_sha256": S.data_identity(root, rules), "input_version": None}
    if type(version) is not str or not re.fullmatch(r"[0-9a-f]{64}", version):
        raise ValueError("input_version_identity")
    native_base = safe(root, "state/native_input_versions/" + version)
    base = native_base if native_base.exists() else safe(root, "data/input_versions/" + version)
    manifest = S.load(base / "MANIFEST.json")
    if not manifest or manifest.get("version") != version or S.digest(manifest.get("identity")) != version:
        raise ValueError("input_manifest_identity")
    if base == native_base and not native_plan(manifest):
        raise ValueError("native_input_profile")
    config = base / "config.json"
    if S.file_hash(config) != manifest["config_sha256"] or S.file_hash(base / "rules.json") != manifest["rules_file_sha256"]:
        raise ValueError("input_config_or_rules_changed")
    cfg, rules = S.load(config), S.load(base / "rules.json")
    if cfg["datadir"] != str(base):
        raise ValueError("input_data_path")
    for name, entry in manifest["identity"]["files"].items():
        if name not in input_names(manifest):
            raise ValueError("input_file_name")
        path = safe(root, str((base / "futures" / name).relative_to(root)))
        if path.stat().st_size != entry["bytes"] or S.file_hash(path) != entry["sha256"]:
            raise ValueError("input_data_changed")
    for name, entry in manifest["identity"].get("download_raw", {}).items():
        if name not in input_names(manifest) or entry.get("raw_relative_path") != "raw/futures/"+name:
            raise ValueError("input_file_name")
        path = safe(root,str((base/entry["raw_relative_path"]).relative_to(root)))
        if path.stat().st_size != entry["raw_bytes"] or S.file_hash(path) != entry["raw_sha256"]:
            raise ValueError("input_data_changed")
    if job and job.get("timerange") and job["timerange"] != manifest["identity"]["timerange"]:
        raise ValueError("input_job_interval")
    if native_preheat(manifest):
        if manifest["identity"].get("unchanged_overlap") != _preheat_overlap(root, manifest, base):
            raise ValueError("native_preheat_overlap_proof")
        old = resolve(root, {"input_version": manifest["identity"]["previous_input_version"]})
        cfg_without_path, old_cfg = dict(cfg), dict(old["config"])
        old_cfg['startup_candle_count'] = manifest['identity']['preheat_completion']['effective_startup_candle_count']
        cfg_without_path.pop("datadir", None); old_cfg.pop("datadir", None)
        if (S.canonical(cfg_without_path) != S.canonical(old_cfg)
                or (base/"rules.json").read_bytes() != (old["config_path"].parent/"rules.json").read_bytes()):
            raise ValueError("native_preheat_economic_config_changed")
    result = {"config_path": config, "config": cfg, "rules": rules,
            "data_sha256": {n: manifest["identity"]["files"][n]["sha256"] for n in
                (input_names(manifest) if manifest["identity"].get("research_configuration") is not None else S.DATA_NAMES)},
            "input_version": version, "manifest": manifest}
    if manifest['identity'].get('research_configuration',{}).get('value',{}).get('research_expression_b') is True:
        from producer import runtime_context_v1 as R
        pins=manifest['identity'].get('expression_originals')
        if type(pins) is not dict or set(pins)!=set(EXPRESSION_B_ORIGINALS):
            raise ValueError('input_expression_b_original_changed')
        raw={}
        for name,digest in EXPRESSION_B_ORIGINALS.items():
            pin=pins[name];relative='expression-b/'+name
            if type(pin) is not dict or set(pin)!={'path','bytes','sha256'} or pin.get('path')!=relative or pin.get('sha256')!=digest:
                raise ValueError('input_expression_b_original_changed')
            path=safe(root,str((base/relative).relative_to(root)))
            if not path.is_file() or path.is_symlink() or path.stat().st_size!=pin['bytes'] or S.file_hash(path)!=digest:
                raise ValueError('input_expression_b_original_changed')
            raw[name]=path.read_bytes()
        R._expression_isolated_binding(json.loads(raw['profile']),raw['packet'],raw['pit'],raw['source'],raw['config'])
        result['expression_originals']=dict(raw,profile=json.loads(raw['profile']))
    if manifest["identity"].get("research_configuration") is not None:
        import continuing_plan as C
        result = C.research_context(root, result)
        if (job or {}).get("research_pair") is not None:
            result = C.research_pair(result, job["research_pair"], panel=job.get("research_panel",False),
                                     panel_kind=job.get("research_panel_kind","futures"))
    return result


def _context_bytes(root, relative, maximum):
    """Fixed context reader, not an arbitrary export or file download entry."""
    path = safe(root, relative)
    if not path.is_file() or not 0 < path.stat().st_size <= maximum:
        raise ValueError("pair_context_file_bound")
    before = path.stat(); raw = path.read_bytes()
    if (len(raw) != before.st_size or path.stat().st_mtime_ns != before.st_mtime_ns
            or len(raw) > maximum):
        raise ValueError("pair_context_file_changed")
    return raw


def _pair_context(root, job):
    import historical_research_v1 as H
    import pair_context_v1 as P
    version, pair = job.get("pair_context_id"), job.get("pair")
    if type(version) is not str or not re.fullmatch(r"[0-9a-f]{64}", version) or pair not in H.PAIRS[1:]:
        raise ValueError("pair_context_explicit_nonbtc_identity")
    base = "data/pair_contexts/" + version + "/" + pair.split("/")[0]
    manifest = _context_bytes(root, base + "/MANIFEST.json", P.META_LIMIT)
    names = ["config.json", "rules.json"] + ["futures/" + n for n in P._names(pair, H).values()]
    files = {name:_context_bytes(root, base + "/" + name,
                P.DATA_FILE_LIMIT if name.startswith("futures/") else P.META_LIMIT) for name in names}
    result = P.resolve_context(root=str(Path(root).resolve()), manifest_raw=manifest, files=files, job=job, history=H)
    result["config_path"] = safe(root, base + "/config.json")
    return result


def freeze_pair_context_locked(root, state, pair, lineage):
    """Original Core owner only: freeze existing H inputs, not its old budget.

    No new scan/download/issuer. Caller already owns .core-write.lock. The
    original C authority is checked; only immutable selected inputs are reused.
    Actual free-space/resource admission remains the original loop's guard.
    """
    import continuing_plan as C
    import historical_research_v1 as H
    import history_runtime as R
    import pair_context_v1 as P
    root = Path(root).resolve()
    if pair not in H.PAIRS[1:] or not C._authorized(root, state):
        raise ValueError("pair_context_original_authority")
    lineage = P._lineage(lineage)
    pointer = state.get("l0_refinement", {})
    parents = {state.get("continuing_research", {}).get("plan_id"), pointer.get("active_proposal")}
    if (lineage["parent_scope_sha256"] != S.digest(C.RULE)
            or lineage["parent_plan_id"] not in parents or lineage["l0_run_id"] != pointer.get("run_id")):
        raise ValueError("pair_context_original_lineage")
    refs = state.setdefault("pair_contexts", {})
    if type(refs) is not dict or len(refs) > 2 or set(refs) - set(H.PAIRS[1:]):
        raise ValueError("pair_context_pointer_bound")
    if pair in refs:
        result = resolve(root, dict(refs[pair], stage="IS", timerange=H.IS_RANGE))
        old = result["manifest"]["identity"]
        if (old["config_source_sha256"] != S.file_hash(root/"config/qfthin_bt.json")
                or old["rules_file_sha256"] != S.file_hash(root/"freeze/rules.json")
                or any(old["lineage"][key] != lineage[key] for key in
                       ("parent_scope_sha256", "l0_run_id", "selector_version", "selector_sha256"))):
            raise ValueError("pair_context_frozen_basis_changed")
        return result
    historical = state.get("historical_research", {}).get("version")
    manifest = R.manifest(root, historical)  # Read proof only, never available/reserve/activate.
    source = manifest["contexts"].get(pair)
    binding = manifest["identity"].get("data", {}).get(pair)
    if type(source) is not dict or type(binding) is not dict:
        raise ValueError("pair_context_original_data_unavailable")
    relative = source["relative"]
    for name, key in (("config.json","config_sha256"),("rules.json","rules_sha256")):
        if S.digest(_context_bytes(root, relative + "/" + name, S.MAX_STATE)) != source[key]:
            raise ValueError("pair_context_original_basis_changed")
    names = set(P._names(pair, H).values())
    if set(source["data_sha256"]) != names:
        raise ValueError("pair_context_original_data_files")
    data = {name:_context_bytes(root, relative + "/futures/" + name, P.DATA_FILE_LIMIT) for name in names}
    if any(S.digest(data[name]) != source["data_sha256"][name] for name in names):
        raise ValueError("pair_context_original_data_changed")
    plan = P.prepare_context(root=str(root), pair=pair,
        config_raw=_context_bytes(root, "config/qfthin_bt.json", P.META_LIMIT),
        rules_raw=_context_bytes(root, "freeze/rules.json", P.META_LIMIT),
        selected_data=data, data_binding=binding, lineage=lineage, history=H,
        input_provenance={"kind":"HISTORY_SELECTED_INPUTS_V1", "history_manifest_version":historical,
            "manifest_ref":"freeze/history/"+historical+".json", "manifest_sha256":S.file_hash(
                safe(root,"freeze/history/"+historical+".json")), "context_relative":relative})
    for name, raw in plan["files"].items():
        S.exclusive(safe(root, plan["relative"] + "/" + name), raw)
    S.exclusive(safe(root, plan["relative"] + "/MANIFEST.json"), plan["manifest_raw"])
    result = resolve(root, dict(plan["job_context"], stage="IS", timerange=H.IS_RANGE))
    refs[pair] = plan["job_context"]
    S.save_state(root, state)  # Only small refs; a crash reuses exact frozen files.
    return result


def current(root):
    version = S.load(Path(root) / "state/continuation.json", {}).get("input_version_current")
    return resolve(root, {"input_version": version}) if version else None


def _reviewed_order(root, identity):
    """Read old inline order or verify a content-addressed order chain."""
    old = identity.get('reviewed_profile_order')
    head = identity.get('reviewed_profile_order_shard')
    if old is not None and head is not None:
        raise ValueError('reviewed_profile_order_changed')
    if head is None:
        return old if old is not None else []
    import research_tail_shards as shards
    if identity.get('sources', {}).get(shards.PREFIX+str(head)+'.json') != head:
        raise ValueError('tail_shard_identity')
    slot = shards.restore(root, None, head)
    import continuing_plan as C
    return [entry['sha256'] for entry in C._profile_queue(slot)]


def expression_analysis_originals(root,configuration):
    """Rebuild generic analysis inputs from their original terminal and receipt."""
    from producer import expression_renderer_research_v1 as Renderer, expression_preheat_research_v1 as Preheat
    from producer import fine_analysis_bridge as Bridge
    root=Path(root);source=configuration['research_expression_generic'];packet_rel='freeze/coarse-books/'+source['packet_sha256']+'/PACKET.json'
    packet_path=safe(root,packet_rel);packet_raw=packet_path.read_bytes();packet=json.loads(packet_raw)
    if S.digest(packet_raw)!=source['packet_sha256']:raise ValueError('expression_analysis_packet_changed')
    template=safe(root,source['template_path']);template_raw=template.read_bytes()
    coarse=safe(root,source['coarse_state']);index_path=safe(root,source['funding_index_path']);index_raw=index_path.read_bytes()
    request=Bridge.request_for_terminal(root,source['experiment_id'],minimum_trades=1)
    rendered=Renderer.render_from_original(root=root,coarse_state=coarse,experiment_id=source['experiment_id'],
                                           packet_bytes=packet_raw,template_bytes=template_raw)
    if (rendered['identity']['request_id']!=request['request_id'] or rendered['identity']['spec']['expression']!=source['expression']
        or list(rendered['identity']['spec']['pairs'])!=configuration['pairs']
        or S.digest(index_raw)!=packet.get('exact_funding_index_sha256')
        or S.digest(index_raw)!=configuration.get('funding_archive_index_sha256')):
        raise ValueError('expression_analysis_original_identity')
    config_rel='records/'+source['experiment_id']+'/native_history/config.json';original_config=safe(root,config_rel).read_bytes()
    if S.digest(original_config)!=request['execution_config_sha256']:raise ValueError('expression_analysis_config_changed')
    cfg=json.loads(original_config)
    if (Decimal(str(cfg['fee']))!=Decimal(str(packet['source_fee_per_side']))*2
        or Decimal(str(configuration['fee_per_side']))!=Decimal(str(packet['source_fee_per_side']))):
        raise ValueError('expression_analysis_fee_changed')
    left,right=configuration['training_interval'].split('-');start=int((day(left)-timedelta(hours=configuration['preheat_hours'])).timestamp()*1000);end=int(day(right).timestamp()*1000)
    packet_end=None
    if source['schema'] in ('qf.expression-research-source.v2','qf.expression-research-source.v3'):
        packet_end=packet.get('data_end_ms')
        if (type(packet_end)is not int or packet_end%3600000 or not end-86400000<packet_end<=end
                or packet.get('data_start_ms')!=start):
            raise ValueError('expression_analysis_packet_window_changed')
        end=packet_end
    members=packet['path_members'];clock=None;futures={}
    for name,pin in members.items():
        if Path(name).name!=name:raise ValueError('expression_analysis_data_name')
        path=safe(root,'freeze/coarse-books/'+source['packet_sha256']+'/futures/'+name);raw=path.read_bytes()
        if len(raw)!=pin['bytes'] or S.digest(raw)!=pin['sha256']:raise ValueError('expression_analysis_data_changed')
        if name.endswith('-1h-futures.json'):
            futures[name]=raw
            rows=json.loads(raw);times=[row[0] for row in rows]
            if clock is None:clock=times
            elif times!=clock:raise ValueError('expression_analysis_clock_changed')
    proof=Preheat.verify_clock(rendered['identity']['spec'],clock,download_start_ms=start,download_end_ms=end,
                               preheat_hours=configuration['preheat_hours'],packet_end_ms=packet_end)
    block_rel=source['coarse_state']+'/blocks.jsonl';receipt_rel=source['coarse_state']+'/receipts/'+packet['coarse_original_block']+'.json'
    paths=[packet_rel,source['template_path'],source['funding_index_path'],config_rel,block_rel,receipt_rel]
    activity=None
    if source['schema']=='qf.expression-research-source.v3':
        from producer import expression_pit_lineage_v1 as Lineage
        import run_research_block as OriginalBlock
        activity_path=safe(root,source['activity_path']);activity_raw=activity_path.read_bytes()
        if S.digest(activity_raw)!=source['activity_sha256']:
            raise ValueError('expression_analysis_activity_changed')
        manifest_path=safe(root,source['activity_manifest_path']);config_path=safe(root,source['activity_config_path'])
        if (manifest_path.name!='manifest.json' or S.file_hash(manifest_path)!=source['activity_manifest_sha256']
                or S.file_hash(config_path)!=source['activity_config_sha256']):
            raise ValueError('expression_analysis_activity_source_changed')
        original_config=json.loads(config_path.read_bytes());reserved=set()
        if original_config.get('sealed_interval_utc'):reserved.add('/'.join(original_config['sealed_interval_utc']))
        for profile in original_config['profiles']:reserved.update(profile['value'].get('reserved_intervals',[]))
        index=OriginalBlock.manifest_index(manifest_path.parent)
        index['exact_settlement_index_sha256']=packet['exact_funding_index_sha256']
        receipt=json.loads(safe(root,receipt_rel).read_bytes())
        fingerprint,reason,_=OriginalBlock.inputs_of(index,receipt['spec'],reserved)
        if reason is not None or fingerprint!=packet['input_source']:
            raise ValueError('expression_analysis_activity_fingerprint_changed')
        activity=Lineage.validate(manifest_path,packet_raw,futures,activity_raw,rendered['source'].encode(),
            manifest_sha256=source['activity_manifest_sha256'],packet_sha256=source['packet_sha256'],
            pit_sha256=source['activity_sha256'],strategy_sha256=rendered['source_sha256'])
        activity['fingerprint_recomputed']=fingerprint
        paths.extend((source['activity_path'],source['activity_manifest_path'],source['activity_config_path']))
    sources={rel:S.file_hash(safe(root,rel)) for rel in paths}
    result={'request_id':request['request_id'],'terminal_record_id':request['terminal_record_id'],
            'packet_sha256':source['packet_sha256'],'strategy_sha256':rendered['source_sha256'],
            'scientific_id':rendered['scientific_id'],'original_config_sha256':request['execution_config_sha256'],
            'account':{k:cfg[k] for k in ('dry_run_wallet','available_capital','stake_amount','max_open_trades')},
            'preheat':proof,'sources':sources,'config':cfg}
    if activity is not None:result['activity_projection']=activity
    return result


def _diagnostic_binding(root, value):
    """A prepared analysis must match both the original decision and the resident selection."""
    import continuing_plan as C
    from producer import fine_analysis_bridge as bridge
    profile = C.research_configuration(value)
    source = profile.get('research_expression_generic')
    if not source or source['schema'] != 'qf.expression-research-source.v3':
        raise ValueError('diagnostic_configuration_scope')
    threshold = bridge.RESIDENT_MINIMUM_TRADES
    request = bridge.request_for_terminal(root, source['experiment_id'], minimum_trades=threshold)
    if source['packet_sha256'] != request['packet_sha256']:
        raise ValueError('diagnostic_packet_changed')
    original = {k: v for k, v in request.items() if k not in ('isolated_originals', 'selection_minimum_trades')}
    terminal = original['terminal_record_id']
    selection = bridge.require_request_selection(root, original, minimum_trades=threshold)
    _, receipt = bridge._request_selection(root, original, threshold)
    rel = 'freeze/fine-analysis-requests/' + terminal
    raw = _context_bytes(root, rel + '.json', 50000)
    if raw != S.canonical(original) + b'\n':
        raise ValueError('diagnostic_request_changed')
    selection_rel = rel + '.' + str(threshold) + '.selection'
    binding = dict(request_id=original['request_id'], selection_sha256=selection, configuration=profile)
    return terminal, binding, {rel + '.json': S.digest(raw), selection_rel: S.digest(S.canonical(receipt) + b'\n')}


def stage_analysis_input(root, value):
    """Freeze one already sourced research profile without replacing the ordinary queue."""
    if os.environ.get('QF_NATIVE_TEST_RESIDENT') != '1':
        raise ValueError('diagnostic_input_test_only')
    terminal, binding, _ = _diagnostic_binding(root, value)
    raw = S.canonical(binding) + b'\n'
    if len(raw) > 32768:
        raise ValueError('diagnostic_configuration_size')
    original = expression_analysis_originals(root, value)
    if original['request_id'] != binding['request_id'] or original['terminal_record_id'] != terminal:
        raise ValueError('diagnostic_original_changed')
    target = safe(root, 'freeze/fine-analysis-inputs/' + terminal + '.json')
    S.exclusive(target, raw, single_link=True)
    return binding['request_id']


def _analysis_packets(root, seen, source):
    """Prefer already received work. Defer only small identifiers, never the packet bodies."""
    from producer import fine_analysis_bridge as bridge
    waiting = []
    requests = safe(root, 'freeze/fine-analysis-requests')
    for path in sorted(requests.glob('*.json')):
        if not re.fullmatch(r'[a-f0-9]{64}\.json', path.name):
            raise ValueError('diagnostic_request_name')
        request = json.loads(bridge._small_regular_file(path, 50000))
        if request.get('selection_scope') != 'DEVELOPMENT_FINE_ONLY' or request['request_id'] in seen:
            continue
        if path.stem != request['terminal_record_id']:
            raise ValueError('diagnostic_request_changed')
        bridge.require_request_selection(root, request, minimum_trades=bridge.RESIDENT_MINIMUM_TRADES)
        packet_id = request['packet_sha256']
        if not isinstance(packet_id, str) or not re.fullmatch('[0-9a-f]{64}', packet_id):
            raise ValueError('diagnostic_packet_changed')
        raw = _context_bytes(root, 'freeze/coarse-books/'+packet_id+'/PACKET.json', 500000)
        packet = json.loads(raw)
        if S.digest(raw) != packet_id or packet.get('selection_scope') != 'DEVELOPMENT_FINE_ONLY':
            raise ValueError('diagnostic_packet_changed')
        block = packet['coarse_original_block']
        if not isinstance(block, str) or not re.fullmatch('[0-9a-f]{64}', block):
            raise ValueError('diagnostic_block')
        receipt = source+'coarse/receipts/'+block+'.json'
        if safe(root, receipt).exists():
            yield path, request, raw, packet, _context_bytes(root, receipt, 8000000)
            return
        waiting.append((path, request['request_id'], packet_id, block))

    # This is the receiver's immutable snapshot, not the newer host journal.
    journal = safe(root, source+'coarse/blocks.jsonl')
    if not waiting or not journal.exists():
        return
    import run_research_block as blocks
    snapshot = bridge._small_regular_file(journal, 64_000_000)
    rows = blocks.decode_log(snapshot, journal)
    if any(not isinstance(r, dict) or not isinstance(r.get('spec'), dict) for r in rows):
        raise ValueError('diagnostic_journal_row')
    latest = blocks.latest_of(rows)
    selected = blocks.family_results(rows)
    for path, request_id, packet_id, block in waiting:
        row = latest.get(block)
        if (not row or row['status'] != 'DONE' or blocks.receipt_name(row) != block+'.json'
                or selected.get(blocks.family_test_id(row['spec'])) is not row):
            continue
        book = 'freeze/coarse-books/'+packet_id+'/'
        original = safe(root, book+'RECEIPT.json')
        if not original.exists():
            continue
        request = bridge.published_request(root, path.stem, request_id)
        bridge.require_request_selection(root, request, minimum_trades=bridge.RESIDENT_MINIMUM_TRADES)
        raw = bridge._small_regular_file(safe(root, book+'PACKET.json'), 500000)
        packet = json.loads(raw)
        if (S.digest(raw) != packet_id or request['packet_sha256'] != packet_id
                or packet['coarse_original_block'] != block):
            raise ValueError('diagnostic_packet_changed')
        data = bridge._small_regular_file(original, 8000000)
        proof = json.loads(data)
        if (S.digest(data) != row['receipt_sha256'] or row['receipt_sha256'] != packet['coarse_original_receipt']
                or not isinstance(row.get('attempt_start'), dict)
                or row['attempt_start'].get('block_id') != block
                or proof.get('uncommitted_receipt_sha256') is not None
                or any(proof.get(k) != row[k] for k in ('block_id', 'attempt_start', 'status', 'input_fingerprint', 'spec'))
                or packet['input_source'] != row['input_fingerprint']
                or packet['question_id'] not in proof['effective_ids']):
            raise ValueError('diagnostic_receipt_identity')
        if bridge._small_regular_file(journal, len(snapshot)) != snapshot:
            raise ValueError('diagnostic_journal_changed')
        dest = safe(root, source+'coarse/receipts/'+block+'.json')
        S.exclusive(dest, data, single_link=True)
        if blocks.bound_receipt_bytes(journal.parent, row) != data:
            raise ValueError('diagnostic_receipt_changed')
        yield path, request, raw, packet, data
        return


def _prepare_analysis_input(root, seen):
    """A TEST material bundle is shared. Derive just the next selected development request."""
    from producer import expression_pit_lineage_v1 as lineage
    source = 'freeze/fine-analysis-sources/'
    if os.environ.get('QF_NATIVE_TEST_RESIDENT') != '1' or not safe(root, source).is_dir():
        return None
    for path, request, raw, packet, receipt_raw in _analysis_packets(root, seen, source):
        packet_id = request['packet_sha256']
        if S.digest(receipt_raw) != packet['coarse_original_receipt']:
            raise ValueError('diagnostic_receipt_changed')
        spec = json.loads(receipt_raw)['spec']
        coarse = _context_bytes(root, source+'coarse-config.json', 32768)
        profiles = [p['value'] for p in json.loads(coarse)['profiles']]
        if not profiles or any(p['criteria'] != profiles[0]['criteria'] for p in profiles):
            raise ValueError('diagnostic_criteria_ambiguous')
        left, right = (datetime.strptime(d, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
                       for d in spec['window'])
        if (any(t.hour or t.minute or t.second for t in (left, right)) or left >= right
                or spec['pool'] != packet['pool']
                or int(left.timestamp()*1000) != packet['rebalance_points'][0]['executable_open_ms']
                or Decimal(str(spec['fee_bps'])) != Decimal(str(packet['source_fee_per_side']))*10000):
            raise ValueError('diagnostic_receipt_scope')
        manifest = source+'pit/manifest.json'
        manifest_pin = S.file_hash(safe(root, manifest))
        activity = lineage.project_activity(safe(root, manifest), raw)
        activity_path = 'freeze/fine-analysis-activity/'+S.digest(activity)+'.json.gz'
        generic = dict(schema='qf.expression-research-source.v3',
                       experiment_id=request['experiment_id'], packet_sha256=packet_id,
                       expression=packet['expression'], coarse_state=source+'coarse',
                       template_path=source+'template.py', funding_index_path=source+'funding-index.json',
                       activity_path=activity_path, activity_sha256=S.digest(activity),
                       activity_manifest_path=manifest, activity_manifest_sha256=manifest_pin,
                       activity_config_path=source+'coarse-config.json', activity_config_sha256=S.digest(coarse))
        value = dict(schema_version=2, purpose='DEVELOPMENT_ONLY', concurrency=1, timeframe='1h',
                     training_clock='FIXED_CLOSED_UTC_WINDOW', minimum_training_days=(right-left).days,
                     training_interval=left.strftime('%Y%m%d')+'-'+right.strftime('%Y%m%d'),
                     preheat_hours=spec['warmup_hours'], fee_per_side=packet['source_fee_per_side'],
                     funding_time_contract=FUNDING_TIME_CONTRACT,
                     funding_archive_index_sha256=packet['exact_funding_index_sha256'],
                     criteria=profiles[0]['criteria'], coordinates=[], research_expression_generic=generic,
                     reserved_intervals=sorted({r for p in profiles for r in p['reserved_intervals']}),
                     pairs=[s[:-4]+'/USDT:USDT' for s in packet['pool']])
        S.exclusive(safe(root, activity_path), activity, single_link=True)
        if stage_analysis_input(root, value) != request['request_id']:
            raise ValueError('diagnostic_input_changed')
        return safe(root, 'freeze/fine-analysis-inputs/'+path.name)
    return None


def _next_analysis_input(root):
    """Use a staged profile first, then prepare from shared sources after ordinary work."""
    if os.environ.get('QF_NATIVE_TEST_RESIDENT') != '1':
        return None
    directory = safe(root, 'freeze/fine-analysis-inputs')
    if not directory.exists() and not safe(root, 'freeze/fine-analysis-sources').is_dir():
        return None
    from producer import fine_analysis_bridge as bridge
    seen = {j.get('analysis_request_id') for j in S.jobs(root) if j.get('stage') == 'FINE_ANALYSIS'}

    def candidates():
        yield from sorted(directory.glob('*.json'))
        prepared = _prepare_analysis_input(root, seen)
        if prepared is not None:
            yield prepared

    for path in candidates():
        if not re.fullmatch(r'[a-f0-9]{64}\.json', path.name):
            raise ValueError('diagnostic_input_name')
        raw = bridge._small_regular_file(path, 32768)
        entry = json.loads(raw)
        if entry['request_id'] in seen:
            continue
        value = entry['configuration']
        terminal, expected, pins = _diagnostic_binding(root, value)
        if terminal != path.stem or raw != S.canonical(expected) + b'\n':
            raise ValueError('diagnostic_input_changed')
        pins[str(path.relative_to(root))] = S.digest(raw)
        profile = S.canonical(value) + b'\n'
        pin = S.digest(profile)
        relative = 'freeze/research_configs/' + pin + '.json'
        S.exclusive(safe(root, relative), profile)
        return dict(value=value, sha256=pin), relative, pins
    return None


def make_native_plan(root, at=None, attempt=1, *, allow_auto_tail=False):
    """Same calendar-only S6 frontier; no Windows launcher or outcome access."""
    root = Path(root)
    at = at or datetime.now(timezone.utc)
    if at.tzinfo is None or type(attempt) is not int or not 1 <= attempt <= 9999:
        raise ValueError("native_input_plan_arguments")
    old = current(root)
    if old is None:
        raise ValueError("native_previous_frozen_input_required")
    import continuing_plan as C
    configuration = C.node_research(root)
    if configuration is None and old["manifest"]["identity"].get("research_configuration") is not None:
        return {"ready":False, "reason":"WAIT_PREREGISTERED_RESEARCH_CONFIGURATION"}
    if configuration is not None:
        previous_configuration = old["manifest"]["identity"].get("research_configuration")
        slot_raw, slot = C._read_research_slot(root)
        queue = C._profile_queue(slot)
        snapshot = None
        if queue is not None and allow_auto_tail and slot.get('automatic_tail') is not None:
            import automatic_research_tail as tail
            static_slot = slot
            slot = tail.load_previous(root, static_slot, old['manifest']['identity'])
            queue = C._profile_queue(slot)
            prior_sources = old['manifest']['identity'].get('sources', {})
            if (any(key.startswith(tail.PREFIXES) for key in prior_sources)
                    and previous_configuration not in queue):
                raise ValueError('research_tail_original_cursor_missing')
            if C.queued_successor(queue, previous_configuration) is None:
                candidate = tail.generate(root, static_slot, slot, at, previous_identity=old['manifest']['identity'])
                if candidate is not None:
                    slot, relative, pin = candidate
                    snapshot = (relative, pin)
                    queue = C._profile_queue(slot)
            else:
                prior_sources = old['manifest']['identity'].get('sources', {})
                prior = [(key, value) for key, value in prior_sources.items()
                         if key.startswith(tail.PREFIXES) and key.endswith('.json')]
                if prior:
                    snapshot = prior[0]
        if queue is not None:
            order = [entry["sha256"] for entry in queue]
            previous_order = _reviewed_order(root, old['manifest']['identity'])
            if slot["schema"] == "fixed_development_queue_tail_v1":
                if not isinstance(previous_order, list) or order[0] not in previous_order:
                    raise ValueError("reviewed_profile_rotation_anchor_required")
                if previous_configuration not in queue:
                    raise ValueError("reviewed_profile_rotation_cursor_required")
                # The prior immutable input owns the omitted prefix. The
                # current profile and every already declared successor stay.
                order = previous_order[:previous_order.index(order[0])] + order
            if order[:len(previous_order)] != previous_order:
                raise ValueError("reviewed_profile_order_changed")
            configuration = C.queued_successor(queue, previous_configuration)
        else:
            configuration = C.next_node_research(root, previous_configuration)
        diagnostic_sources = {}
        if configuration is None:
            staged = _next_analysis_input(root) if queue is not None and allow_auto_tail else None
            if staged is None:
                return {"ready":False, "reason":"WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED"}
            configuration, frozen_configuration, diagnostic_sources = staged
            # This is not a member or a successor of the ordinary research queue.
            queue = snapshot = None
        else:
            frozen_configuration = C.freeze_node_research(
                root, configuration, reviewed_queue=slot if snapshot is not None else None,
                incremental=snapshot is not None and snapshot[0].startswith('state/research_tail_shards/'))
        if old["manifest"]["identity"].get("research_configuration") == configuration:
            if configuration["value"].get("training_clock"):
                end = day(configuration["value"]["training_interval"].split("-")[1])
                return {"ready":False, "reason":"WAIT_NEXT_PREREGISTERED_CLOSED_UTC_DAY",
                        "next_check_utc":(end+timedelta(days=1)).isoformat()}
            return {"ready":False, "reason":"WAIT_PREREGISTERED_RESEARCH_INPUT_CHANGE"}
        value = configuration["value"]
        if value["schema_version"] == 1 and old["rules"]["ranges"]["out_of_sample_reserved"] != C.H.OLD_OOS:
            raise ValueError("research_original_holdout_changed")
        base = old["config_path"].parent
        sources = {str((base/n).relative_to(root)):S.file_hash(base/n) for n in ("config.json", "rules.json", "MANIFEST.json")}
        sources[frozen_configuration] = configuration["sha256"]
        sources.update(diagnostic_sources)
        if value.get('research_expression_b') is True:
            expression_b_originals(root)
            sources.update({'freeze/expression-b-originals/'+name:digest for name,digest in EXPRESSION_B_ORIGINALS.items()})
        generic_originals=None
        if value.get('research_expression_generic') is not None:
            generic_originals=expression_analysis_originals(root,value)
            sources.update(generic_originals['sources'])
        identity = dict(scope=C.NODE_RESEARCH_VERSION, native_profile=_configured_native_profile(value["pairs"]),
            research_configuration=configuration, timerange=value["training_interval"],
            preheat_days=value["preheat_hours"]//24, previous_input_version=old["input_version"], sources=sources)
        if generic_originals is not None:
            identity['expression_analysis_originals']={k:v for k,v in generic_originals.items() if k not in ('sources','config')}
            identity['analysis_only']=True
            identity['analysis_publication_contract']='MULTIPARENT_FUNDING_V1'
        if value.get('funding_time_contract') == FUNDING_TIME_CONTRACT:
            identity['funding_time_contract'] = FUNDING_TIME_CONTRACT
        if value.get('funding_archive_index_sha256') is not None:
            identity['funding_archive_index_sha256'] = value['funding_archive_index_sha256']
        if queue is not None:
            if snapshot is not None and snapshot[0].startswith('state/research_tail_shards/'):
                identity['reviewed_profile_order_shard'] = snapshot[1]
            else:
                identity["reviewed_profile_order"] = order
            # Publication already rechecks every source after the download.
            sources[C.NODE_RESEARCH_PATH] = S.digest(slot_raw)
            if S.file_hash(safe(root, C.NODE_RESEARCH_PATH)) != sources[C.NODE_RESEARCH_PATH]:
                raise ValueError("research_queue_changed_during_planning")
            seed = slot.get("archive_seeds", {}).get(configuration["sha256"])
            if seed is not None:
                identity["archive_seed_sha256"] = seed
                sources[archive_seed_manifest(seed)] = seed
        left,right = value["training_interval"].split("-")
        download_timerange = (day(left)-timedelta(hours=value["preheat_hours"])).strftime("%Y%m%d")+"-"+right
        if snapshot is not None:
            sources[snapshot[0]] = snapshot[1]
            import research_reservation_snapshot as reservations
            reservations.capture(root, {'identity':identity, 'download_timerange':download_timerange},
                                 linked=snapshot[0].startswith('state/research_tail_shards/'),
                                 previous_identity=old['manifest']['identity'])
        plan_id = S.digest(identity)
        return dict(ready=True, identity=identity, plan_id=plan_id, execution_id=plan_id+"-%04d"%attempt,
            attempt=attempt, download_timerange=download_timerange)
    start = day(old["manifest"]["identity"]["timerange"].split("-")[1])
    end = at.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if end-start < timedelta(days=2):
        return {"ready": False, "reason": "WAIT_TWO_UNUSED_CLOSED_UTC_DAYS",
                "next_check_utc": (start+timedelta(days=2)).isoformat()}
    if end-start > timedelta(days=29) or start-timedelta(days=2) <= day(
            old["rules"]["ranges"]["out_of_sample_reserved"].split("-")[1]):
        raise ValueError("native_input_window_scope")
    cfg = old["config"]
    if (cfg.get("dry_run") is not True or cfg.get("trading_mode") != "futures"
            or cfg.get("timeframe") != "1h" or cfg.get("margin_mode") != "isolated"
            or cfg.get("exchange", {}).get("name") != "binance"
            or cfg.get("exchange", {}).get("pair_whitelist") != ["BTC/USDT:USDT"]):
        raise ValueError("native_input_config_scope")
    base = old["config_path"].parent
    sources = {str((base/n).relative_to(root)): S.file_hash(base/n)
               for n in ("config.json", "rules.json", "MANIFEST.json")}
    identity = {"scope": SCOPE, "native_profile": json.loads(S.canonical(NATIVE_PROFILE)),
                "timerange": start.strftime("%Y%m%d")+"-"+end.strftime("%Y%m%d"),
                "preheat_days": 2, "previous_input_version": old["input_version"],
                "sources": sources}
    plan_id = S.digest(identity)
    return {"ready": True, "identity": identity, "plan_id": plan_id,
            "execution_id": plan_id+"-%04d" % attempt, "attempt": attempt,
            "download_timerange": (start-timedelta(days=2)).strftime("%Y%m%d")+"-"+end.strftime("%Y%m%d")}


def make_plan(root, at=None, attempt=1):
    at = at or datetime.now(timezone.utc)
    if at.tzinfo is None:
        raise ValueError("input_time_timezone")
    end = at.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    old = current(root)
    start = day(old["manifest"]["identity"]["timerange"].split("-")[1] if old else ANCHOR)
    if end - start < timedelta(days=2):
        return {"ready": False, "reason": "WAIT_TWO_UNUSED_CLOSED_UTC_DAYS",
                "next_check_utc": (start + timedelta(days=2)).isoformat().replace("+00:00", "Z")}
    timerange = start.strftime("%Y%m%d") + "-" + end.strftime("%Y%m%d")
    sources = {}
    for rel, expected in SOURCE_PINS.items():
        actual = S.file_hash(safe(root, rel))
        if actual != expected:
            raise ValueError("download_source_changed")
        sources[rel] = actual
    rules = S.load(Path(root) / "freeze/rules.json")
    if start < day(rules["ranges"]["out_of_sample_reserved"].split("-")[1]):
        raise ValueError("new_input_overlaps_old_oos")
    cfg = S.load(Path(root) / "config/qfthin_bt.json")
    if (cfg.get("timeframe") != "1h" or cfg.get("trading_mode") != "futures"
            or cfg.get("exchange", {}).get("pair_whitelist") != ["BTC/USDT:USDT"]):
        raise ValueError("new_input_research_config_scope")
    sources.update({"config/qfthin_bt.json": S.file_hash(Path(root)/"config/qfthin_bt.json"),
                    "freeze/rules.json": S.file_hash(Path(root)/"freeze/rules.json")})
    basis = {"scope": SCOPE, "timerange": timerange, "preheat_days": 2, "sources": sources,
             "previous_input_version": old["input_version"] if old else None}
    if type(attempt) is not int or not 1 <= attempt <= 9999:
        raise ValueError("download_attempt_bound")
    return {"ready": True, "identity": basis, "plan_id": S.digest(basis),
            "execution_id": S.digest(basis)+"-%04d" % attempt, "attempt": attempt,
            "download_timerange": (start-timedelta(days=2)).strftime("%Y%m%d") + "-" + end.strftime("%Y%m%d")}


def native_funding_events(name, plan):
    # Binance settlement intervals vary by contract and can change over time.
    # Native snapshots verify these events against paginated fundingRate originals.
    return "funding_rate" in name and native_plan(plan)


def timestamp_coverage(stamps, name, plan, left, right):
    if native_funding_events(name, plan):
        return bool(stamps) and stamps == sorted(set(stamps))
    step = 8*3600000 if "funding_rate" in name else 3600000
    return stamps == list(range(left, right, step))


def _analysis_cutoff(plan, calendar_end):
    """Use the packet-bound half-open end only for explicit v2/v3 sources."""
    identity=plan.get('identity',{})
    config=identity.get('research_configuration',{}).get('value',{})
    source=config.get('research_expression_generic')
    if not isinstance(source,dict) or source.get('schema') not in ('qf.expression-research-source.v2','qf.expression-research-source.v3'):
        return calendar_end
    original=identity.get('expression_analysis_originals',{})
    proof=original.get('preheat',{}) if isinstance(original,dict) else {}
    end=proof.get('download_end_ms') if isinstance(proof,dict) else None
    if (type(end)is not int or end%3600000 or not calendar_end-86400000<end<=calendar_end):
        raise ValueError('expression_analysis_cutoff_changed')
    return end


def _validate_data(path, name, plan, warmup=None):
    if name not in input_names(plan) or path.is_symlink() or not 0 < path.stat().st_size <= FILE_LIMIT:
        raise ValueError("input_file_bound")
    raw = path.read_bytes()
    rows = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("input_nonfinite")))
    if type(rows) is not list or not rows or len(rows) > 500_000:
        raise ValueError("input_rows")
    start, end = map(day, plan["identity"]["timerange"].split("-"))
    days = preheat_days(plan) if warmup is None else warmup
    left, right = int((start-timedelta(days=days)).timestamp()*1000), _analysis_cutoff(plan,int(end.timestamp()*1000))
    events = native_funding_events(name, plan)
    step = 3600000 if events else 8*3600000 if "funding_rate" in name else 3600000
    timestamps = []
    for row in rows:
        widths = (2, 6) if "funding_rate" in name else (6,)
        if (type(row) is not list or len(row) not in widths or type(row[0]) is not int
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in row)):
            raise ValueError("input_candle_schema")
        stamp = row[0]
        if stamp % step or stamp < left or stamp >= right:
            raise ValueError("input_unclosed_or_outside_declared_range")
        timestamps.append(stamp)
    if not timestamp_coverage(timestamps, name, plan, left, right):
        raise ValueError("input_missing_duplicate_or_unordered_candle")
    if len({len(row) for row in rows}) != 1:
        raise ValueError("input_candle_schema")
    if events:
        gaps = {b-a for a,b in zip(timestamps, timestamps[1:])}
        step = gaps.pop() if len(gaps) == 1 else None
    return {"bytes": len(raw), "sha256": S.digest(raw), "rows": len(rows), "row_width": len(rows[0]),
            "first_utc_ms": timestamps[0], "last_utc_ms": timestamps[-1], "step_ms": step}


def validate_data(path, name, plan):
    return _validate_data(path, name, plan)


def validate_data_batch(directory, plan):
    """Validate one complete input set; its shared frozen configuration once."""
    days = preheat_days(plan)
    return {name: _validate_data(Path(directory)/name, name, plan, days)
            for name in input_names(plan)}


def _adopt(root, plan, version):
    if plan.get('identity',{}).get('analysis_only') is True:
        raise ValueError('analysis_input_adoption_forbidden')
    if native_preheat(plan):
        # This version is supplied only to BO2's explicit frozen plan. Never
        # reopen the 15 completed mechanisms through input_version_current.
        return version
    if native_plan(plan):
        root=Path(root)
        with S.lock(root/"state/.core-write.lock"):
            state=S.state_locked(root);old=state.get("input_version_current")
            if old==version:
                return version
            if old!=plan["identity"]["previous_input_version"]:
                raise ValueError("input_publish_cursor_conflict")
            before=safe(root,"records/native-input-adoption/"+plan["plan_id"]+"/continuation.before.json")
            if state.get("native_input_publication_base") is None:
                base, _ = _native_publication_chain(root, state)
                state["native_input_publication_base"] = base
            if not before.exists():
                S.exclusive(before,safe(root,"state/continuation.json").read_bytes())
            elif S.load(before).get("input_version_current")!=old:
                raise ValueError("native_input_preimage_conflict")
            state.update(input_version_current=version,
                input_update={"state":"PUBLISHED","version":version,"plan_id":plan["plan_id"],
                "timerange":plan["identity"]["timerange"],"published_at":S.now(),
                "new_download_bytes":managed_bytes(root),"download_limit_bytes":DOWNLOAD_LIMIT})
            S.save_state(root,state)
            return version
    old = S.load(Path(root)/"state/continuation.json", {}).get("input_version_current")
    if old not in (plan["identity"]["previous_input_version"], version):
        raise ValueError("input_publish_cursor_conflict")
    S.observe(root, input_version_current=version, input_update={"state": "PUBLISHED", "version": version,
              "plan_id": plan["plan_id"], "timerange": plan["identity"]["timerange"], "published_at": S.now(),
              "new_download_bytes": managed_bytes(root), "download_limit_bytes": DOWNLOAD_LIMIT})
    return version


def _publication_original(root, relative):
    path = safe(root, relative)
    try:
        path.stat()
    except FileNotFoundError:
        return None
    value = json.loads(_context_bytes(root, relative, S.MAX_STATE))
    if type(value) is not dict:
        raise ValueError("native_input_publication_originals")
    return value


def _native_publication_chain(root, state):
    base = state.get("native_input_publication_base")
    recover = base is None
    if not recover and (not isinstance(base, str) or not re.fullmatch("[0-9a-f]{64}", base)):
        raise ValueError("native_input_publication_cursor")
    version = state.get("input_version_current")
    originals = []
    seen = set()
    while version != base:
        if not isinstance(version, str) or not re.fullmatch("[0-9a-f]{64}", version) or version in seen:
            raise ValueError("native_input_publication_chain")
        seen.add(version)
        path = version_path(root, version, native=True) / "MANIFEST.json"
        if recover and not path.exists():
            legacy = _publication_original(root, version_path(root, version).relative_to(root) / "MANIFEST.json")
            if (legacy is None or legacy.get("version") != version
                    or S.digest(legacy.get("identity")) != version or native_plan(legacy)):
                raise ValueError("native_input_publication_chain")
            base = version
            break
        raw = _context_bytes(root, path.relative_to(root), S.MAX_STATE)
        manifest = json.loads(raw)
        if manifest.get("version") != version or S.digest(manifest.get("identity")) != version:
            raise ValueError("native_input_publication_manifest")
        identity = manifest["identity"]
        if recover and not any(key in identity for key in ('reviewed_profile_order','reviewed_profile_order_shard')):
            # The immutable manifest identifies where the reviewed queue began.
            # Missing commit files alone cannot truncate this recovered queue.
            base = version
            break
        if recover:
            order = _reviewed_order(root,identity)
            if (not isinstance(order, list) or not order
                    or not all(isinstance(item, str) and re.fullmatch("[0-9a-f]{64}", item) for item in order)):
                raise ValueError("native_input_publication_manifest")
        if not native_plan(manifest) or native_preheat(manifest):
            raise ValueError("native_input_publication_manifest")
        receipt = manifest["download_receipt"]
        plan_id = receipt.get("plan_id")
        if (type(plan_id) is not str or not re.fullmatch("[0-9a-f]{64}", plan_id)
                or not re.fullmatch(plan_id + "-[0-9]{4}", str(receipt.get("execution_id")))
                or receipt.get("status") != "EXITED" or receipt.get("exit_code") != 0
                or receipt.get("resource_stop") or receipt.get("engine_version") != identity["native_profile"]["engine"]):
            raise ValueError("native_input_publication_receipt")
        pin = dict(path=str(path), bytes=len(raw), sha256=S.digest(raw))
        intent_path = "state/input_download/" + plan_id + ".publish.json"
        if recover:
            # Older continuations have the original commit files but no explicit base.
            intent = _publication_original(root, intent_path)
            terminal = _publication_original(root, "state/input_download/" + receipt["execution_id"] + ".receipt.json")
            before = _publication_original(root, "records/native-input-adoption/" + plan_id + "/continuation.before.json")
            if terminal != receipt or before is None or before.get("input_version_current") != identity["previous_input_version"]:
                raise ValueError("native_input_publication_originals")
        else:
            intent = json.loads(_context_bytes(root, intent_path, S.MAX_STATE))
        if intent != {"version": version, "manifest_sha256": pin["sha256"]}:
            raise ValueError("native_input_publication_intent")
        originals.append((pin, identity["timerange"]))
        version = identity["previous_input_version"]
    return base, list(reversed(originals))


def committed_native_inputs(root):
    """Read native publications after the first committed predecessor, in order."""
    _, publications = _native_publication_chain(root, S.state_locked(root))
    return publications


def publish(root, plan, receipt, *, adopt=True):
    """Publish through the original input lock; analysis never changes the cursor."""
    if type(adopt) is not bool:raise ValueError('input_publication_mode')
    if plan.get('identity',{}).get('analysis_only') is True and adopt:
        raise ValueError('analysis_input_adoption_forbidden')
    if not adopt:
        with S.lock(Path(root)/'state/.core-input.lock',wait=False):
            return _publish(root,plan,receipt,adopt=False)
    return _publish(root,plan,receipt,adopt=True)


def _publish(root, plan, receipt, *, adopt):
    """Original locked caller's implementation; no second download is started."""
    root = Path(root)
    if receipt.get("status") != "EXITED" or receipt.get("exit_code") != 0 or receipt.get("resource_stop"):
        raise ValueError("download_not_successful")
    if receipt.get("plan_id") != plan["plan_id"] or receipt.get("execution_id") != plan["execution_id"]:
        raise ValueError("download_receipt_identity")
    native = native_plan(plan)
    preheat = native_preheat(plan)
    if native and receipt.get("engine_version") != plan["identity"]["native_profile"]["engine"]:
        raise ValueError("native_download_engine_identity")
    intent_path = safe(root, "state/input_download/"+plan["plan_id"]+".publish.json")
    intent = S.load(intent_path)
    if intent:
        if (intent.get('publication_mode') == 'ANALYSIS_ONLY') != (not adopt):
            raise ValueError('input_publication_mode_changed')
        if plan['identity'].get('analysis_publication_contract')=='MULTIPARENT_FUNDING_V1':
            sources=receipt.get('funding_completion',{})
            bindings={name:source.get('archive_parent') for name,source in sorted(sources.items())}
            if intent.get('funding_parent_bindings_sha256')!=S.digest(bindings):
                raise ValueError('input_publish_parent_conflict')
        destination = version_path(root, intent["version"], native=native)
        if destination.exists():
            if S.file_hash(destination/"MANIFEST.json") != intent["manifest_sha256"]:
                raise ValueError("input_publish_conflict")
            resolve(root, {"input_version": intent["version"]})
            if preheat:
                S.sync_directory(stage_path(root, plan).parent)
            if preheat or plan['identity'].get('analysis_only') is True:
                S.sync_directory(destination.parent)
            return _adopt(root, plan, intent["version"]) if adopt else intent["version"]
    def publication_file(path, raw):
        if intent:
            if not path.is_file() or path.is_symlink() or path.read_bytes()!=raw:
                raise ValueError('input_publish_staged_conflict')
        else:
            S.exclusive(path,raw)
    # Committed versions remain readable above; a new native input needs its raw snapshot.
    if native and type(receipt.get("closed_snapshot")) is not dict:
        raise ValueError("native_download_snapshot_required")
    stage = stage_path(root, plan)
    if managed_bytes(root) > DOWNLOAD_LIMIT:
        raise ValueError("download_new_data_limit")
    # Never adopt a changed old config/rule while a request was in progress.
    for rel, digest in plan["identity"]["sources"].items():
        if S.file_hash(safe(root, rel)) != digest:
            raise ValueError("download_source_changed")
    if any(key in plan["identity"] for key in ('research_reservation_snapshot','research_reservation_chain')):
        import research_reservation_snapshot as reservations
        reservations.verify_for_publication(root, plan)
    # A shard head is not proof of its ancestors: hash and validate each link
    # against the fixed source config before publishing any input.
    shard_sources = [(rel,digest) for rel,digest in plan['identity']['sources'].items()
                     if rel.startswith('state/research_tail_shards/')]
    if shard_sources:
        if S.digest(plan['identity']) != plan.get('plan_id'):
            raise ValueError('tail_shard_plan_changed')
        import research_tail_shards as shards
        import continuing_plan as C
        if len(shard_sources) != 1:
            raise ValueError('tail_shard_identity')
        relative,digest = shard_sources[0]
        if relative != shards.PREFIX+digest+'.json':
            raise ValueError('tail_shard_identity')
        static_raw,_ = C._read_research_slot(root)
        restored = shards.restore(root,static_raw,digest)
        profiles = C._profile_queue(restored)
        selected = plan['identity'].get('research_configuration')
        if ([entry['sha256'] for entry in profiles] != _reviewed_order(root,plan['identity'])
                or selected not in profiles
                or restored.get('archive_seeds', {}).get(selected['sha256'])
                    != plan['identity'].get('archive_seed_sha256')):
            raise ValueError('tail_shard_plan_changed')
    files = {name: validate_data(stage / "futures" / name, name, plan) for name in input_names(plan)}
    identity = dict(plan["identity"], files=files)
    expression_originals=None
    if plan['identity'].get('research_configuration',{}).get('value',{}).get('research_expression_b') is True:
        from producer import runtime_context_v1 as R
        expression_originals=expression_b_originals(root)
        R._expression_isolated_binding(json.loads(expression_originals['profile']),expression_originals['packet'],
            expression_originals['pit'],expression_originals['source'],expression_originals['config'])
        identity['expression_originals']={}
        for name,raw in expression_originals.items():
            relative='expression-b/'+name
            publication_file(stage/relative,raw)
            identity['expression_originals'][name]={'path':relative,'bytes':len(raw),'sha256':S.digest(raw)}
    sources = receipt.get('funding_completion', {})
    generic = plan['identity'].get('research_configuration',{}).get('value',{}).get('research_expression_generic')
    if generic is not None:
        expected={name for name in input_names(plan) if name.endswith('-funding_rate.json')}
        if set(sources)!=expected or any(type(source.get('archive_parent')) is not dict
                or type(source['archive_parent'].get('pages')) is not list for source in sources.values()):
            raise ValueError('expression_analysis_funding_parents_required')
    for source in sources.values():
        parent=source.get('archive_parent')
        if parent is not None and (type(parent) is not dict or type(parent.get('index')) is not dict
                or parent['index'].get('sha256')!=plan['identity'].get('funding_archive_index_sha256')):
            raise ValueError('input_funding_parent_index_identity')
    typed_sources = {name:source for name,source in sources.items()
                     if source.get('event_identity') == FUNDING_EVENT_IDENTITY}
    if typed_sources and not _complete_reviewed_funding(stage, typed_sources, plan['download_timerange'],plan=plan):
        raise ValueError('input_funding_source_mismatch')
    if generic is not None:
        # Parent provenance changes the immutable version identity; otherwise
        # an earlier version with identical projections could be returned.
        identity['funding_parent_bindings']={name:sources[name]['archive_parent'] for name in sorted(sources)}
    configuration=plan['identity'].get('research_configuration',{}).get('value',{})
    if (any(source.get('raw_replay_required') for source in typed_sources.values())
            and configuration.get('mark_price_deviation',{}).get('funding_contract') != 'RAW_MS_FUNDING_EXIT_ENTRY_V1'
            and configuration.get('funding_time_contract') != FUNDING_TIME_CONTRACT):
        # The adoption point also covers a reviewed snapshot reused by the
        # next profile; having a raw-capable predecessor is not sufficient.
        raise ValueError('input_typed_funding_requires_raw_replay')
    variable = [name for name,pin in files.items()
                if native and "funding_rate" in name
                and (pin['step_ms'] != 8*3600000 or name in typed_sources)]
    if variable:
        for name in variable:
            source = sources.get(name, {})
            rows = json.loads((stage/'futures'/name).read_bytes())
            raw = S.canonical([[row[0],row[1]] for row in rows])+b'\n'
            if (source.get('verified_original_events') is not True
                    or source.get('rows') != len(rows) or source.get('sha256') != S.digest(raw)
                    or not source.get('pages')
                    or any(S.file_hash(safe(stage,p['path'])) != p['sha256'] for p in source['pages'])):
                raise ValueError('input_funding_source_mismatch')
        identity['funding_event_sources'] = {name:sources[name] for name in variable}
    if preheat:
        identity["unchanged_overlap"] = _preheat_overlap(root, plan, stage)
    snapshot = receipt.get("closed_snapshot")
    if snapshot is not None:
        raw_files = snapshot.get("files", {})
        if set(raw_files) != set(input_names(plan)) or snapshot.get("timerange") != plan["download_timerange"]:
            raise ValueError("input_snapshot_identity")
        for name, entry in raw_files.items():
            if entry.get("raw_relative_path") != "raw/futures/"+name:
                raise ValueError("input_snapshot_identity")
            raw_path = safe(root,str((stage/entry["raw_relative_path"]).relative_to(root)))
            if (raw_path.stat().st_size != entry["raw_bytes"] or S.file_hash(raw_path) != entry["raw_sha256"]
                    or files[name]["sha256"] != entry["selected_sha256"] or files[name]["bytes"] != entry["selected_bytes"]):
                raise ValueError("input_snapshot_identity")
        identity["download_raw"] = raw_files
    version = S.digest(identity)
    destination = version_path(root, version, native=native)
    prior = resolve(root, {"input_version": plan["identity"]["previous_input_version"]}) if native else None
    cfg = json.loads(S.canonical(prior["config"])) if native else S.load(root / "config/qfthin_bt.json")
    cfg["datadir"] = str(destination)
    if preheat:
        cfg['startup_candle_count'] = plan['identity']['preheat_completion']['effective_startup_candle_count']
    rules = json.loads(S.canonical(prior["rules"])) if native else S.load(root / "freeze/rules.json")
    if native and not preheat:
        rules["engine"]["version_expected"] = identity["native_profile"]["engine"]
    if not preheat:
        rules["ranges"]["in_sample"] = identity["timerange"]
        rules["new_input_scope"] = {"scope": SCOPE, "old_oos_not_reused": True,
                                  "new_oos_validation": "NOT_DECLARED", "parameters_from":
                                  "PREDECLARED_CLOSE_RETURN_24H_LONG_1X" if native else "unchanged_B1_B9"}
    if identity.get("research_configuration") is not None:
        configuration = identity["research_configuration"]["value"]
        if configuration.get('research_expression_b') is True:
            derived=R._expression_isolated_native_config(json.loads(expression_originals['profile']),expression_originals['packet'],
                expression_originals['pit'],expression_originals['source'],expression_originals['config'])
            cfg=dict(derived['economic'],datadir=str(destination))
        if configuration.get('research_expression_generic') is not None:
            from producer import runtime_context_v1 as R
            original=expression_analysis_originals(root,configuration)
            if {k:v for k,v in original.items() if k not in ('sources','config')}!=identity.get('expression_analysis_originals'):
                raise ValueError('expression_analysis_original_identity')
            historical=dict(original['config']);historical.pop('qf_panel_history',None);historical.pop('strategy',None)
            # The original offline replay records its own egress endpoint. The
            # published execution config carries no transport credentials or
            # endpoint; preserve all economic fields and the original hash.
            historical['exchange']=dict(historical['exchange'])
            historical['exchange'].pop('ccxt_config',None)
            historical['fee']=configuration['fee_per_side']
            cfg=dict(R.execution_config(historical),datadir=str(destination))
        cfg["exchange"]["pair_whitelist"] = configuration["pairs"]
        cfg["fee"] = configuration["fee_per_side"]
        cfg.pop("startup_candle_count", None)
        rules["costs"] = dict(rules["costs"], research_declared_fee_per_side=cfg["fee"], cost_multiplier=2)
        rules["node_research"] = dict(criteria=configuration["criteria"], reserved_intervals=configuration["reserved_intervals"])
        if configuration["schema_version"] == 2:
            rules["ranges"]["out_of_sample_reserved"] = configuration["reserved_intervals"][0]
            rules["new_input_scope"] = dict(scope=SCOPE, old_experiments_unchanged=True,
                historical_data_use="CURRENT_DEVELOPMENT_ONLY_NOT_OLD_OOS_VALIDATION",
                new_oos_validation="FROZEN_FORWARD_ONLY_NOT_EVALUATED", parameters_from="PREDECLARED_NODE_CONFIGURATION")
    config_bytes = S.canonical(cfg)+b"\n"
    rules_bytes = (prior["config_path"].parent/"rules.json").read_bytes() if preheat else S.canonical(rules)+b"\n"
    manifest = {"version": version, "identity": identity, "download_receipt": receipt,
                "config_sha256": S.digest(config_bytes), "rules_file_sha256": S.digest(rules_bytes)}
    publication_file(stage / "config.json", config_bytes)
    publication_file(stage / "rules.json", rules_bytes)
    publication_file(stage / "MANIFEST.json", S.canonical(manifest)+b"\n")
    publication_intent={"version": version,"manifest_sha256": S.digest(S.canonical(manifest)+b"\n")}
    if not adopt:publication_intent['publication_mode']='ANALYSIS_ONLY'
    if generic is not None:publication_intent['funding_parent_bindings_sha256']=S.digest(identity['funding_parent_bindings'])
    if intent:
        if intent!=publication_intent:raise ValueError('input_publish_intent_conflict')
    else:
        S.exclusive(intent_path, S.canonical(publication_intent)+b"\n")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if S.file_hash(destination/"MANIFEST.json") != S.digest(S.canonical(manifest)+b"\n"):
            raise ValueError("input_publish_conflict")
    else:
        os.rename(stage, destination)
    if preheat or identity.get('analysis_only') is True:
        S.sync_directory(stage.parent)
        S.sync_directory(destination.parent)
    return _adopt(root, plan, version) if adopt else version


def _funding_type(event, *, legacy):
    if "rateType" not in event:
        if legacy:return "LEGACY_UNTYPED"
        raise ValueError("input_funding_rate_type_missing")
    if event["rateType"] not in ("Regular", "Special"):
        raise ValueError("input_funding_rate_type_unknown")
    return event["rateType"]


def _project_funding_page(raw, symbol, cursor, right, rows, *, event_state=None):
    page = json.loads(raw)
    if type(page) is not list or len(page) > FUNDING_PAGE_LIMIT:
        raise ValueError("input_funding_schema")
    if event_state is not None:
        # New acquisitions use inclusive boundary replay. A fee identity is
        # not just its timestamp: a stock dividend can coincide with Regular.
        previous = cursor
        for event in page:
            if (type(event) is not dict or event.get("symbol") != symbol
                    or type(event.get("fundingTime")) is not int
                    or not previous <= event["fundingTime"] < right
                    or type(event.get("fundingRate")) not in (str, int, float)):
                raise ValueError("input_funding_schema")
            kind = _funding_type(event, legacy=False)
            rate = float(event["fundingRate"])
            if not math.isfinite(rate):raise ValueError("input_funding_schema")
            previous = event["fundingTime"]
            key = (previous, kind)
            if key in event_state and event_state[key] != event:
                raise ValueError("input_funding_conflicting_event")
            event_state[key] = event
        if len(page) == FUNDING_PAGE_LIMIT and previous <= cursor:
            # No type/page token exists in this API. Do not guess that every
            # event at a saturated timestamp was observed, or skip it by +1.
            raise ValueError("input_funding_boundary_not_complete")
        hours = {}
        for event in event_state.values():
            hour = event["fundingTime"] // 3600000 * 3600000
            hours[hour] = hours.get(hour, Decimal(0)) + Decimal(str(event["fundingRate"]))
        rows[:] = [[stamp, float(hours[stamp])] for stamp in sorted(hours)]
        return len(page), previous
    # Frozen pre-typed original pages retain their old projection and cursor.
    previous = cursor - 1
    for event in page:
        if (type(event) is not dict or event.get("symbol") != symbol
                or type(event.get("fundingTime")) is not int
                or not previous < event["fundingTime"] < right
                or type(event.get("fundingRate")) not in (str, int, float)):
            raise ValueError("input_funding_schema")
        if _funding_type(event, legacy=True) == "Special":
            raise ValueError("input_funding_typed_contract_required")
        rate = float(event["fundingRate"])
        if not math.isfinite(rate):
            raise ValueError("input_funding_schema")
        previous = event["fundingTime"]
        rows.append([previous // 3600000 * 3600000, rate])
    return len(page), previous + 1


def _complete_reviewed_funding(base, funding, timerange, *, plan=None):
    left, right = (int(day(value).timestamp() * 1000) for value in timerange.split("-"))
    if plan is not None:right=_analysis_cutoff(plan,right)
    for name, source in funding.items():
        symbol = name.removesuffix("_USDT_USDT-1h-funding_rate.json") + "USDT"
        rows = []
        typed = source.get("event_identity") == FUNDING_EVENT_IDENTITY
        if source.get("event_identity") not in (None, FUNDING_EVENT_IDENTITY):return False
        events = {} if typed else None
        if typed and (source.get("start_ms") != left or source.get("end_ms") != right):return False
        cursor = left
        for page in source["pages"]:
            expected = f"public-funding/{symbol}/{cursor}.json"
            if cursor >= right or page["path"] != expected:
                return False
            original = safe(base, expected)
            if not original.is_file() or not 0 < original.stat().st_size == page["bytes"] <= FILE_LIMIT:
                return False
            count, cursor = _project_funding_page(original.read_bytes(), symbol, cursor, right, rows,
                                                  event_state=events)
            if count != page["rows"]:
                return False
            if count < FUNDING_PAGE_LIMIT:
                cursor = right
        if 'archive_parent' in source:
            if len(source['pages']) != 1:return False
            from producer import funding_source_lineage_v1 as Parent
            captured=safe(base,source['pages'][0]['path']).read_bytes()
            Parent.verify(base,source['archive_parent'],symbol,left,right,captured)
        raw = json.loads(safe(base, "raw/futures/" + name).read_bytes())
        selected = [[row[0], row[1]] for row in raw if left <= row[0] < right]
        if (cursor < right or len(rows) != source["rows"] or rows != selected
                or S.digest(S.canonical(rows) + b"\n") != source["sha256"]):
            return False
        time_contract=source.get('time_resolution_contract')
        if time_contract not in (None,FUNDING_TIME_CONTRACT):return False
        if typed and (source.get("event_count") != len(events)
                or source.get("rate_types") != sorted({e["rateType"] for e in events.values()})
                or source.get("raw_replay_required") != (
                    any(e["rateType"] == "Special" for e in events.values()) or len(events) != len(rows)
                    or (time_contract==FUNDING_TIME_CONTRACT and any(e['fundingTime']%3600000 for e in events.values())))):
            return False
        sdk = source.get("original_sdk_projection")
        if sdk is not None:
            path = safe(base, sdk["path"])
            if path.stat().st_size != sdk["bytes"] or S.file_hash(path) != sdk["sha256"]:
                return False
    return True


def seed_reviewed_snapshot(root, plan, prior):
    """Reuse original public inputs within one fixed development queue."""
    identity = plan["identity"]
    previous = prior["manifest"]["identity"]
    order = _reviewed_order(root,identity)
    previous_order = _reviewed_order(root,previous)
    # Appending frozen questions changes the queue, not its closed market input.
    # The original order must remain intact; all data/coverage pins below remain.
    if (not order or not previous_order or order[:len(previous_order)] != previous_order
            or any(identity[key] != previous[key] for key in ("timerange", "preheat_days", "native_profile"))):
        return None

    names = input_names(plan)
    base = prior["config_path"].parent
    receipt = prior["manifest"]["download_receipt"]
    snapshot = receipt.get("closed_snapshot", {})
    raw_files = previous.get("download_raw", {})
    funding = receipt.get("funding_completion", {})
    if (snapshot.get("timerange") != plan["download_timerange"]
            or not raw_files or snapshot.get("files") != raw_files or set(raw_files) != set(names)
            or set(funding) != {name for name in names if name.endswith("-funding_rate.json")}
            or any(not value.get("pages") or value.get("verified_original_events") is not True
                   for value in funding.values())):
        return None

    manifest = base / "MANIFEST.json"
    if identity["sources"][str(manifest.relative_to(root))] != S.file_hash(manifest):
        raise ValueError("download_source_changed")
    if not _complete_reviewed_funding(base, funding, plan["download_timerange"],plan=plan):
        return None
    copies = {
        "raw/futures/" + name: (value["raw_bytes"], value["raw_sha256"])
        for name, value in raw_files.items()
    }
    for value in funding.values():
        for page in value["pages"]:
            copies[page["path"]] = (page["bytes"], page["sha256"])
        if value.get("original_sdk_projection"):
            pin = value["original_sdk_projection"]
            copies[pin["path"]] = (pin["bytes"], pin["sha256"])
    if managed_bytes(root) + sum(size for size, _ in copies.values()) > DOWNLOAD_LIMIT:
        raise ValueError("download_new_data_limit")

    stage = stage_path(root, plan)
    for relative, (size, digest) in copies.items():
        original = safe(base, relative)
        if not 0 < original.stat().st_size == size <= FILE_LIMIT:
            raise ValueError("input_data_changed")
        raw = original.read_bytes()
        if len(raw) != size or S.digest(raw) != digest:
            raise ValueError("input_data_changed")
        S.exclusive(safe(stage, relative), raw)
    return {"state": "REUSED_REVIEWED_CLOSED_SNAPSHOT", "phases": [], "files": raw_files,
            "source_input_version": prior["input_version"], "funding_completion": funding}


def archive_seed_manifest(pin):
    if type(pin) is not str or not re.fullmatch(r"[a-f0-9]{64}", pin):
        raise ValueError("input_archive_seed_identity")
    return f"state/native_input_seeds/{pin}/MANIFEST.json"


def seed_archive_snapshot(root, plan, *, deadline):
    """Replay reviewed closed archive inputs through the ordinary publisher."""
    from bisect import bisect_left
    from urllib.parse import parse_qs, urlsplit

    seed = plan["identity"]["archive_seed_sha256"]
    manifest_path = archive_seed_manifest(seed)
    raw = _context_bytes(root, manifest_path, S.MAX_STATE)
    if S.digest(raw) != seed or plan["identity"]["sources"].get(manifest_path) != seed:
        raise ValueError("input_archive_seed_identity")
    manifest = json.loads(raw)
    names = input_names(plan)
    if (type(manifest) is not dict
            or set(manifest) != {"schema_version", "download_timerange", "archive_manifest_sha256", "files"}
            or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1
            or manifest["download_timerange"] != plan["download_timerange"]
            or type(manifest["archive_manifest_sha256"]) is not str
            or not re.fullmatch(r"[a-f0-9]{64}", manifest["archive_manifest_sha256"])
            or type(manifest["files"]) is not dict or set(manifest["files"]) != set(names)):
        raise ValueError("input_archive_seed_scope")
    source = Path(manifest_path).parent
    target = stage_path(root, plan)
    left, right = (int(day(value).timestamp() * 1000) for value in plan["download_timerange"].split("-"))
    for pin in manifest["files"].values():
        if (type(pin) is not dict or set(pin) != {"bytes", "sha256"}
                or type(pin["bytes"]) is not int or not 0 < pin["bytes"] <= FILE_LIMIT
                or type(pin["sha256"]) is not str or not re.fullmatch(r"[a-f0-9]{64}", pin["sha256"])):
            raise ValueError("input_archive_seed_file")
    if managed_bytes(root) + sum(pin["bytes"] for pin in manifest["files"].values()) > DOWNLOAD_LIMIT:
        raise ValueError("download_new_data_limit")

    def read_pinned(name):
        body = _context_bytes(root, source / name, FILE_LIMIT)
        pin = manifest["files"][name]
        if len(body) != pin["bytes"] or S.digest(body) != pin["sha256"]:
            raise ValueError("input_archive_seed_file")
        return body

    funding_files = {}
    for name in names:
        if name.endswith("-funding_rate.json"):
            funding_files[name.removesuffix("_USDT_USDT-1h-funding_rate.json") + "USDT"] = name
        else:
            S.exclusive(target / "futures" / name, read_pinned(name))

    active_symbol, events, times = None, [], []

    def read(url):
        nonlocal active_symbol, events, times
        request = parse_qs(urlsplit(url).query)
        symbol = request["symbol"][0]
        if symbol != active_symbol:
            events = json.loads(read_pinned(funding_files[symbol]))
            if (type(events) is not list or not 0 < len(events) <= 500000
                    or any(type(event) is not dict or event.get("symbol") != symbol
                           or type(event.get("fundingTime")) is not int
                           or not left <= event["fundingTime"] < right for event in events)):
                raise ValueError("input_archive_seed_funding_scope")
            times = [event["fundingTime"] for event in events]
            if times != sorted(times):
                raise ValueError("input_archive_seed_funding_scope")
            active_symbol = symbol
        start = bisect_left(times, int(request["startTime"][0]))
        end = bisect_left(times, int(request["endTime"][0]) + 1)
        return S.canonical(events[start:min(end, start + int(request["limit"][0]))])

    completion = complete_public_funding(root, plan, deadline=deadline, read=read)
    return {"state": "REUSED_REVIEWED_ARCHIVE_SNAPSHOT", "phases": [],
            "archive_seed_sha256": seed, "archive_manifest_sha256": manifest["archive_manifest_sha256"],
            "funding_completion": completion}


def seed_stage(root, plan):
    if native_plan(plan):
        if "archive_seed_sha256" in plan["identity"]:
            return seed_archive_snapshot(root, plan, deadline=time.monotonic() + 600)
        # Coordinates and shadow selectors do not create new market data.
        # Reuse only the exact already-verified closed snapshot; changed
        # windows, warmup, fees, pairs or evaluation keep the normal downloader.
        current=plan['identity'].get('research_configuration')
        previous=plan['identity'].get('previous_input_version')
        if current is not None and previous is not None:
            prior=resolve(root,{'input_version':previous})
            reviewed = seed_reviewed_snapshot(root, plan, prior)
            if reviewed is not None:
                return reviewed
            original=prior['manifest']['identity'].get('research_configuration')
            mechanism_fields=('coordinates','cross_sectional_momentum','cross_sectional_funding',
                              'leader_following','training_clock','reserved_intervals')
            if (original is not None and current!=original
                    and {k:v for k,v in current['value'].items()if k not in mechanism_fields}
                        =={k:v for k,v in original['value'].items()if k not in mechanism_fields}):
                source=prior['config_path'].parent/'futures';stage=stage_path(root,plan)
                files={}
                for name in input_names(plan):
                    p=source/name;pin=prior['manifest']['identity']['files'][name]
                    if p.stat().st_size!=pin['bytes']or S.file_hash(p)!=pin['sha256']:
                        raise ValueError('input_data_changed')
                    S.exclusive(stage/'futures'/name,p.read_bytes())
                    files[name]=dict(pin)
                return {'state':'REUSED_VERIFIED_COORDINATE_ONLY_NATIVE_SNAPSHOT',
                    'source_input_version':previous,'phases':[],'files':files}
        # A failed public download is not a failed economic trial. Reuse its
        # exact same-plan partial bytes; the complete snapshot is still checked.
        for attempt in range(plan['attempt']-1, 0, -1):
            execution = plan['plan_id']+'-%04d'%attempt
            receipt_path = safe(root, 'state/input_download/'+execution+'.receipt.json')
            receipt = S.load(receipt_path, {})
            prior = S.load(receipt_path.with_name(execution+'.plan.json'), {})
            if (receipt.get('status') != 'EXITED' or receipt.get('download_exit_code') != 0
                    or receipt.get('resource_stop') or not receipt.get('exit_code')
                    or prior.get('identity') != plan['identity']):continue
            source = stage_path(root, prior)/'futures';files={}
            for name in input_names(plan):
                path = safe(root, str((source/name).relative_to(root)))
                if not path.is_file():continue
                if not 0 < path.stat().st_size <= FILE_LIMIT:raise ValueError('input_file_bound')
                raw = path.read_bytes()
                if managed_bytes(root)+len(raw) > DOWNLOAD_LIMIT:raise ValueError('download_new_data_limit')
                S.exclusive(stage_path(root,plan)/'futures'/name,raw)
                files[name]={'path':str(path.relative_to(root)),'bytes':len(raw),'sha256':S.digest(raw)}
            if files:return {'state':'REUSED_FAILED_NATIVE_PUBLIC_DOWNLOAD',
                             'phases':[] if set(files)==set(input_names(plan)) else ['append'],
                             'receipt_sha256':S.file_hash(receipt_path),'files':files}
        # The native branch has an explicit fixed download, not the old
        # Windows source/seed contract. No missing candle is fabricated.
        return {"state": "NATIVE_FIXED_CLOSED_WINDOW", "phases": ["append"], "files": {}}
    """Reuse verified local bytes without changing the original or any old version."""
    previous = plan["identity"]["previous_input_version"]
    if previous:
        source = resolve(root, {"input_version": previous})["config_path"].parent / "futures"
    else:
        source = safe(root, "data/futures")
    if not source.exists() or not all((source/name).is_file() for name in NAMES):
        return {"state": "NO_COMPLETE_LOCAL_SEED", "phases": ["append"], "files": {}}
    left, right = map(day, plan["download_timerange"].split("-"))
    first, last = int(left.timestamp()*1000), int(right.timestamp()*1000)
    selected, metadata = {}, {}
    for name in NAMES:
        path = safe(root, str((source/name).relative_to(root)))
        if not 0 < path.stat().st_size <= FILE_LIMIT:
            raise ValueError("input_file_bound")
        raw=path.read_bytes(); rows=json.loads(raw)
        if type(rows) is not list:
            raise ValueError("input_rows")
        included=[]; step=8*3600000 if "funding_rate" in name else 3600000
        for row in rows:
            if type(row) is not list or not row or type(row[0]) is not int:
                raise ValueError("input_candle_schema")
            if first <= row[0] < last:
                if (len(row) not in ((2,6) if "funding_rate" in name else (6,)) or row[0]%step
                        or any(type(v) not in (int,float) or not math.isfinite(v) for v in row)):
                    raise ValueError("input_candle_schema")
                included.append(row)
        if not included:
            return {"state": "NO_SHARED_LOCAL_SEED_INTERVAL", "phases": ["append"], "files": {}}
        stamps=[r[0] for r in included]
        if stamps != list(range(stamps[0],stamps[-1]+step,step)):
            raise ValueError("input_seed_internal_gap")
        selected[name]=S.canonical(included)+b"\n"
        metadata[name]={"source_relative_path":str(path.relative_to(root)),"source_bytes":len(raw),
                        "source_sha256":S.digest(raw),"selected_bytes":len(selected[name]),
                        "selected_sha256":S.digest(selected[name]),"first_utc_ms":stamps[0],"last_utc_ms":stamps[-1]}
    if managed_bytes(root)+sum(len(v) for v in selected.values()) > DOWNLOAD_LIMIT:
        raise ValueError("download_new_data_limit")
    stage=safe(root,"data/input_staging/"+plan["execution_id"])/"futures"
    for name,raw in selected.items():
        S.exclusive(stage/name,raw)
    phases=[]
    if any(v["first_utc_ms"]>first for v in metadata.values()):phases.append("prepend")
    if any(v["last_utc_ms"]<last-(8*3600000 if "funding_rate" in name else 3600000) for name,v in metadata.items()):phases.append("append")
    return {"state":"REUSED_LOCAL_SEED","phases":phases,"files":metadata}


def public_download_argv(python, config, stage, userdir, pairs, timeframe, timerange):
    """The existing public downloader, also used by a frozen feedback replay."""
    return [python, "-u", "-m", "freqtrade", "download-data", "--config", str(config),
            "--datadir", str(stage), "--userdir", str(userdir),
            "--pairs", *pairs, "--timeframes", timeframe,
            "--candle-types", "futures", "mark", "funding_rate", "--timerange", timerange,
            "--data-format-ohlcv", "json", "--no-parallel-download"]


def _stage_analysis_parents(root, plan, stage, left, right):
    """Bind each public capture to every archived page of its original symbol."""
    from producer import funding_source_lineage_v1 as Parent
    identity = plan['identity']
    cfg = identity['research_configuration']['value']
    relative = cfg['research_expression_generic']['funding_index_path']
    digest = identity.get('funding_archive_index_sha256')
    if (identity.get('analysis_only') is not True
            or identity.get('analysis_publication_contract') != 'MULTIPARENT_FUNDING_V1'
            or cfg.get('funding_archive_index_sha256') != digest
            or identity['sources'].get(relative) != digest):
        raise ValueError('input_funding_parent_index_identity')
    raw = _context_bytes(root, relative, 8_000_000)
    if S.digest(raw) != digest:
        raise ValueError('input_funding_parent_index_identity')
    index = Parent._json(raw)
    index_pin = dict(path='original-index.json', bytes=len(raw), sha256=digest)
    copies = {index_pin['path']: (relative, index_pin)}
    parents = {}
    for name in input_names(plan):
        if not name.endswith('-funding_rate.json'):
            continue
        symbol = name.removesuffix('_USDT_USDT-1h-funding_rate.json') + 'USDT'
        entries = index.get(symbol) if type(index) is dict else None
        if type(entries) is not list or not entries:
            raise ValueError('funding_parent_index_mismatch')
        pages = []
        for entry in entries:
            if (type(entry) is not dict or type(entry.get('sha256')) is not str
                    or not re.fullmatch('[0-9a-f]{64}', entry['sha256'])
                    or type(entry.get('bytes')) is not int or not 0 < entry['bytes'] <= 8_000_000):
                raise ValueError('funding_parent_pin')
            # The original index contains historical Host paths. Only the hash
            # selects an object in the local, frozen research bundle.
            filename = entry['sha256'] + '.json'
            pin = dict(path='original-pages/' + filename, bytes=entry['bytes'], sha256=entry['sha256'])
            copies[pin['path']] = (Path(relative).parent / 'funding-pages' / filename, pin)
            pages.append(pin)
        parents[name] = dict(index=index_pin, pages=pages, start_ms=left, end_ms=right)
    if managed_bytes(root) + sum(pin['bytes'] for _, pin in copies.values()) > DOWNLOAD_LIMIT:
        raise ValueError('download_new_data_limit')
    for source, pin in copies.values():
        data = _context_bytes(root, source, pin['bytes'])
        if len(data) != pin['bytes'] or S.digest(data) != pin['sha256']:
            raise ValueError('funding_parent_source_changed')
        S.exclusive(safe(stage, pin['path']), data, single_link=True)
    return parents


def complete_public_funding(
    root, plan, *, deadline, read=None, verify_existing=False, failure_detail=None, archive_parents=None,
):
    """Fill missing public files, never missing events, via the same official API.

    FT can exit zero after a per-pair HTTP error. Replay each last timestamp
    inclusively, preserve fee types/originals, and never skip an unseen same-ms
    Special event. The hourly projection is not the raw settlement model.
    The existing closed-snapshot check still rejects gaps or changed intervals.
    """
    from urllib.error import HTTPError
    import urllib.request
    import urllib.parse
    def public_read(url):
        with urllib.request.urlopen(url,timeout=20) as response:return response.read(FILE_LIMIT+1)
    read = read or public_read;stage=stage_path(root,plan);records={}
    left,right=(int(day(v).timestamp()*1000) for v in plan['download_timerange'].split('-'))
    right=_analysis_cutoff(plan,right)
    if archive_parents is None and plan['identity'].get('analysis_only') is True:
        archive_parents = _stage_analysis_parents(root, plan, stage, left, right)
        verify_existing = True
    if archive_parents is None:archive_parents={}
    if type(archive_parents) is not dict or not set(archive_parents)<=set(input_names(plan)):
        raise ValueError('input_funding_parent_scope')
    if any(type(p) is not dict or type(p.get('index')) is not dict
           or p['index'].get('sha256')!=plan['identity'].get('funding_archive_index_sha256')
           for p in archive_parents.values()):
        raise ValueError('input_funding_parent_index_identity')
    for name in input_names(plan):
        path=stage/'futures'/name
        if not name.endswith('-funding_rate.json') or path.exists() and not verify_existing:continue
        symbol=name.removesuffix('_USDT_USDT-1h-funding_rate.json')+'USDT'
        cursor=left;rows=[];pages=[];events={}
        while cursor<right:
            if time.monotonic()>deadline:raise ValueError('input_funding_timeout')
            url='https://fapi.binance.com/fapi/v1/fundingRate?'+urllib.parse.urlencode(
                dict(symbol=symbol,startTime=cursor,endTime=right-1,limit=FUNDING_PAGE_LIMIT))
            try:
                raw = read(url)
            except Exception as exc:
                if failure_detail is not None:
                    failure_detail.update(funding_symbol=symbol, funding_start_utc_ms=cursor)
                    if isinstance(exc, HTTPError):
                        failure_detail['http_status'] = exc.code
                raise
            if not 0<len(raw)<=FILE_LIMIT:raise ValueError('input_file_bound')
            if name in archive_parents:
                if pages:raise ValueError('input_funding_parent_multiple_pages')
                from producer import funding_source_lineage_v1 as Parent
                Parent.verify(stage,archive_parents[name],symbol,left,right,raw)
            count, next_cursor = _project_funding_page(raw, symbol, cursor, right, rows,
                                                     event_state=events)
            relative='public-funding/'+symbol+'/'+str(cursor)+'.json'
            if managed_bytes(root)+len(raw)>DOWNLOAD_LIMIT:raise ValueError('download_new_data_limit')
            S.exclusive(stage/relative,raw)
            pages.append({'url':url,'path':relative,'bytes':len(raw),'sha256':S.digest(raw),'rows':count})
            if len(events)>500000:raise ValueError('input_rows')
            # Binance truncates the bounded interval only when it exceeds the limit.
            if count < FUNDING_PAGE_LIMIT:
                break
            cursor=next_cursor
            if cursor<right:time.sleep(1)
        time_contract=plan['identity'].get('funding_time_contract')
        if time_contract not in (None,FUNDING_TIME_CONTRACT):
            raise ValueError('input_funding_time_contract')
        raw_required = (any(e['rateType']=='Special' for e in events.values()) or len(events)!=len(rows)
                        or (time_contract==FUNDING_TIME_CONTRACT
                            and any(e['fundingTime']%3600000 for e in events.values())))
        configuration=plan['identity'].get('research_configuration',{}).get('value',{})
        if (raw_required and configuration.get('mark_price_deviation',{}).get('funding_contract') != 'RAW_MS_FUNDING_EXIT_ENTRY_V1'
                and configuration.get('funding_time_contract') != FUNDING_TIME_CONTRACT):
            raise ValueError('input_typed_funding_requires_raw_replay')
        body=S.canonical(rows)+b'\n'
        if managed_bytes(root)+len(body)>DOWNLOAD_LIMIT:raise ValueError('download_new_data_limit')
        existing = path.exists()
        original_sdk = None
        if existing:
            original_bytes = path.read_bytes()
            original = json.loads(original_bytes)
            projected = [[row[0],row[1]] for row in original if left <= row[0] < right]
            if projected != rows:
                if not raw_required:raise ValueError('input_funding_source_mismatch')
                # Only this new, not-yet-published stage is normalized. Preserve
                # the SDK download verbatim; actual fees use the typed raw pages.
                relative='original-sdk-funding/'+name
                if managed_bytes(root)+len(original_bytes)>DOWNLOAD_LIMIT:
                    raise ValueError('download_new_data_limit')
                S.exclusive(stage/relative, original_bytes)
                original_sdk={'path':relative,'bytes':len(original_bytes),'sha256':S.digest(original_bytes)}
                S.atomic(path, rows)
        else:S.exclusive(path,body)
        # A restart after normalization must retain the same SDK preimage pin.
        preserved=stage/'original-sdk-funding'/name
        if original_sdk is None and preserved.exists():
            if not raw_required:raise ValueError('input_funding_source_mismatch')
            original_sdk={'path':str(preserved.relative_to(stage)),
                          'bytes':preserved.stat().st_size,'sha256':S.file_hash(preserved)}
        records[name]={'pages':pages,'normalization':'FT2026.10_HOURLY_SUM_TYPED_EVENTS_NO_FILL',
                       'rows':len(rows),'bytes':len(body),'sha256':S.digest(body),
                       'matched_existing':existing,'verified_original_events':True,
                       'event_identity':FUNDING_EVENT_IDENTITY,'start_ms':left,'end_ms':right,
                       'event_count':len(events),'rate_types':sorted({e['rateType'] for e in events.values()}),
                       'raw_replay_required':raw_required}
        if time_contract is not None:records[name]['time_resolution_contract']=time_contract
        if name in archive_parents:records[name]['archive_parent']=archive_parents[name]
        if original_sdk is not None:records[name]['original_sdk_projection']=original_sdk
    return records


def command(root, plan, python, phase="append"):
    stage = stage_path(root, plan)
    if phase not in ("prepend", "append"):
        raise ValueError("download_phase")
    config = stage / "download.config.json" if native_plan(plan) else Path(root)/"config/qfthin_dl.json"
    pairs = (plan["identity"]["research_configuration"]["value"]["pairs"]
             if plan["identity"].get("research_configuration") is not None else
             ["BTC/USDT:USDT"] if native_plan(plan) else ["BTC/USDT:USDT", "ETH/USDT:USDT", "BNB/USDT:USDT"])
    userdir = stage/"user_data" if native_plan(plan) else Path(root)/"user_data"
    argv = public_download_argv(python, config, stage, userdir, pairs, "1h", plan["download_timerange"])
    return argv + (["--prepend"] if phase == "prepend" else [])


def freeze_closed_snapshot(root, plan):
    """Preserve raw downloads; select only the declared closed interval for research.

    Freqtrade 2026.9 until_ms bounds request starts, not the final response rows.
    Raw and selected bytes remain accounted; missing/invalid data is never filled.
    """
    stage = stage_path(root, plan)
    left, right = map(day, plan["download_timerange"].split("-"))
    left, right = int(left.timestamp()*1000), _analysis_cutoff(plan,int(right.timestamp()*1000))
    chosen, metadata, additional = {}, {}, 0
    for name in input_names(plan):
        original = safe(root, str((stage/"raw/futures"/name).relative_to(root)))
        current = safe(root, str((stage/"futures"/name).relative_to(root)))
        source = original if original.exists() else current
        if not 0 < source.stat().st_size <= FILE_LIMIT:
            raise ValueError("input_file_bound")
        raw = source.read_bytes()
        rows = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("input_nonfinite")))
        if type(rows) is not list or not rows or len(rows)>500_000:
            raise ValueError("input_rows")
        step = 3600000 if native_funding_events(name,plan) else 8*3600000 if "funding_rate" in name else 3600000
        previous = None
        for row in rows:
            if (type(row) is not list or len(row) not in ((2,6) if "funding_rate" in name else (6,))
                    or type(row[0]) is not int or row[0]%step
                    or any(type(v) not in (int,float) or not math.isfinite(v) for v in row)):
                raise ValueError("input_candle_schema")
            if previous is not None and row[0] <= previous:
                raise ValueError("input_missing_duplicate_or_unordered_candle")
            previous = row[0]
        if len({len(row) for row in rows}) != 1:
            raise ValueError("input_candle_schema")
        selected = [row for row in rows if left <= row[0] < right]
        if not timestamp_coverage([row[0] for row in selected],name,plan,left,right):
            raise ValueError("input_missing_duplicate_or_unordered_candle")
        chosen[name] = S.canonical(selected)+b"\n"
        additional += 0 if original.exists() and current.exists() else len(chosen[name])
        metadata[name] = {"raw_relative_path":"raw/futures/"+name,"raw_bytes":len(raw),
                          "raw_sha256":S.digest(raw),"raw_rows":len(rows),
                          "selected_bytes":len(chosen[name]),"selected_sha256":S.digest(chosen[name]),
                          "selected_rows":len(selected),"excluded_rows":len(rows)-len(selected)}
        if native_plan(plan):
            metadata[name]["projection"] = {"kind": "PREDECLARED_UTC_HALF_OPEN_INTERVAL",
                "left_utc_ms": left, "right_utc_ms_exclusive": right,
                "excluded_before": sum(row[0] < left for row in rows),
                "excluded_after": sum(row[0] >= right for row in rows),
                "missing_or_duplicate_selected_rows": False, "filled_rows": 0}
    if managed_bytes(root)+additional > DOWNLOAD_LIMIT:
        raise ValueError("download_new_data_limit")
    for name, selected in chosen.items():
        original, current = stage/"raw/futures"/name, stage/"futures"/name
        if not original.exists():
            original.parent.mkdir(parents=True,exist_ok=True)
            os.rename(current,original)
        S.exclusive(current,selected)
    return {"policy":"declared_closed_interval_only_raw_preserved","timerange":plan["download_timerange"],"files":metadata}


def _settle_download(proc, target, psutil):
    """Only terminate the just-created process handle/tree, never an old PID."""
    if proc is None or proc.poll() is not None:
        return True
    try:
        children = target.children(recursive=True) if target else []
        for member in children[::-1]:
            try: member.terminate()
            except psutil.NoSuchProcess: pass
        proc.terminate()
        _, alive = psutil.wait_procs(children, timeout=3)
        for member in alive:
            try: member.kill()
            except psutil.NoSuchProcess: pass
        try: proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait(timeout=3)
        _, still_alive = psutil.wait_procs(alive, timeout=3)
        return proc.poll() is not None and not still_alive
    except Exception:
        return False


def child(root, plan, python):
    """Finite wrapper records failures; uncertain live children retain reconciliation."""
    import psutil
    root = Path(root)
    receipt_path = safe(root, "state/input_download/" + plan["execution_id"] + ".receipt.json")
    if receipt_path.exists():
        raise ValueError("download_receipt_already_exists")
    stage = stage_path(root, plan)
    stage.mkdir(parents=True, exist_ok=False)
    if native_plan(plan):
        # Official download-data requires this parent; it creates its own subdirs.
        (stage/"user_data").mkdir(mode=0o700)
        old = resolve(root, {"input_version": plan["identity"]["previous_input_version"]})
        cfg = json.loads(S.canonical(old["config"]))
        # Only this public download copy uses the official endpoint. Research
        # keeps its original frozen-cache transport and economic settings.
        cfg["exchange"].get("ccxt_config", {}).pop("urls", None)
        cfg.update(datadir=str(stage), user_data_dir=str(stage/"user_data"),
                   db_url="sqlite://", strategy_path=str(stage/"strategies"))
        S.exclusive(stage/"download.config.json", S.canonical(cfg)+b"\n")
    process = psutil.Process()
    receipt = {"status": "STARTING", "plan_id": plan["plan_id"], "execution_id": plan["execution_id"],
               "attempt": plan["attempt"], "pid": process.pid,
               "born": process.create_time(), "started_at": S.now(), "resource_stop": None}
    S.atomic(receipt_path, receipt)
    wall, proc, target, code, settled = time.monotonic(), None, None, 1, True
    native_logs=[]
    failure_detail = {}
    try:
        check = subprocess.run([python, "-c", "import freqtrade; print(freqtrade.__version__)"],
                               capture_output=True, text=True, timeout=20, check=False)
        expected_engine = plan["identity"]["native_profile"]["engine"] if native_plan(plan) else "2026.9"
        if check.returncode != 0 or check.stdout.strip() != expected_engine:
            code = 13
            receipt["resource_stop"] = "engine_version_mismatch"
        else:
            receipt["engine_version"] = expected_engine
            env = dict(os.environ, TMP=str(root/"tmp"), TEMP=str(root/"tmp"), PYTHONPYCACHEPREFIX=str(root/"tmp/pycache"))
            if native_plan(plan):
                # Numerical pools otherwise size themselves from the VM, not this cgroup.
                from throughput import child_environment
                env.update(child_environment(root))
            seed = seed_stage(root, plan)
            if "funding_completion" in seed:
                receipt["funding_completion"] = seed.pop("funding_completion")
            receipt.update(seed=seed, phases=[])
            if native_plan(plan) and seed.get('state')=='REUSED_FAILED_NATIVE_PUBLIC_DOWNLOAD':
                receipt['funding_completion']=complete_public_funding(
                    root, plan, deadline=wall+600, verify_existing=True, failure_detail=failure_detail)
            S.atomic(receipt_path, receipt)
            code = 0
            for phase in seed["phases"]:
                stdout=stderr=subprocess.DEVNULL
                if native_plan(plan):
                    stdout=(stage/("download-"+phase+".stdout.txt")).open("xb",buffering=0);native_logs.append(stdout)
                    stderr=(stage/("download-"+phase+".stderr.txt")).open("xb",buffering=0);native_logs.append(stderr)
                proc = subprocess.Popen(command(root, plan, python, phase), cwd=root, env=env,
                                        stdin=subprocess.DEVNULL,stdout=stdout, stderr=stderr,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                try:
                    target = psutil.Process(proc.pid)
                except psutil.NoSuchProcess:
                    target = None
                receipt.update(status="RUNNING", download_pid=proc.pid,
                               download_born=target.create_time() if target else None)
                S.atomic(receipt_path, receipt)
                while proc.poll() is None:
                    disk = psutil.disk_usage(str(root))
                    if disk.free < max(5*1024**3, disk.total*.05):
                        receipt["resource_stop"] = "disk_headroom"
                    elif managed_bytes(root) >= DOWNLOAD_LIMIT:
                        receipt["resource_stop"] = "download_new_data_limit"
                    elif time.monotonic()-wall > 600:
                        receipt["resource_stop"] = "download_timeout"
                    elif native_plan(plan) and any(os.fstat(stream.fileno()).st_size>16000000 for stream in native_logs):
                        receipt["resource_stop"] = "download_log_bound"
                    if receipt["resource_stop"]:
                        settled = _settle_download(proc,target,psutil)
                        break
                    time.sleep(.25)
                if not settled:
                    code = 1
                    break
                code = proc.wait()
                receipt["phases"].append({"phase":phase,"exit_code":code,
                                         "resource_stop":receipt["resource_stop"],"ended_at":S.now()})
                S.atomic(receipt_path,receipt)
                if code != 0 or receipt["resource_stop"]:
                    break
            if code == 0 and not receipt["resource_stop"]:
                if native_plan(plan) and not receipt.get('funding_completion'):
                    receipt.setdefault('funding_completion',{}).update(
                        complete_public_funding(
                            root, plan, deadline=wall+600, verify_existing=True, failure_detail=failure_detail))
                receipt["closed_snapshot"] = freeze_closed_snapshot(root,plan)
    except BaseException as exc:
        # Preserve classification, never exception text/argv/URLs or reflected output.
        allowed = {"input_seed_internal_gap","input_file_bound","input_rows","input_candle_schema",
                   "input_nonfinite","input_missing_duplicate_or_unordered_candle","download_new_data_limit",
                   "input_funding_schema","input_funding_timeout","input_funding_source_mismatch",
                   "input_funding_rate_type_missing","input_funding_rate_type_unknown",
                   "input_funding_conflicting_event","input_funding_boundary_not_complete",
                   "input_archive_seed_identity","input_archive_seed_scope","input_archive_seed_file",
                   "input_archive_seed_funding_scope",
                   "input_funding_typed_contract_required","input_typed_funding_requires_raw_replay"}
        reason = (str(exc) if type(exc) is ValueError and str(exc) in allowed else
                  "download_subprocess_timeout" if isinstance(exc,subprocess.TimeoutExpired) else
                  "download_file_not_found" if isinstance(exc,FileNotFoundError) else "download_wrapper_error")
        receipt["failure_reason"] = reason
        receipt["failure_detail"] = dict(failure_detail, exception_class=type(exc).__name__)
        code = 1
        settled = False
        settled = _settle_download(proc,target,psutil)
    finally:
        for stream in native_logs:
            stream.close()
        if proc is not None:
            receipt["download_exit_code"] = proc.poll()
        receipt.update(status="EXITED" if settled else "RECONCILE_REQUIRED",
                       exit_code=code if settled else None, exited_at=S.now() if settled else None,
                       observed_at=S.now(), wall_seconds=round(time.monotonic()-wall,3))
        try: receipt["new_download_bytes"] = managed_bytes(root)
        except Exception: receipt["data_accounting"] = "UNKNOWN"
        S.atomic(receipt_path,receipt)
    return code

def _download_admission(root):
    import throughput as T
    guard=T.guard(root)
    S.observe(root,guardrails=guard)
    return guard


def _child_exit_evidence(argv, root):
    """Bound captured stderr and stop waiting when the direct child exits."""
    if os.name == "nt":
        # Windows pipe handles are not selectable; retain the previous capture
        # until an equivalent bounded Windows reader is available.
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(argv, cwd=root, stdout=subprocess.DEVNULL, stderr=output,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
            output.seek(0)
            return result.returncode, output.read(4097)
    prefix = bytearray()
    with subprocess.Popen(argv, cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
        fd = child.stderr.fileno()
        os.set_blocking(fd, False)
        while True:
            exited = child.poll() is not None
            readable, _, _ = select.select([fd], [], [], 0 if exited else 0.05)
            if readable:
                try:
                    chunk = os.read(fd, 8192)
                except BlockingIOError:
                    chunk = None
                if chunk == b"":
                    break
                if chunk and len(prefix) < 4097:
                    prefix.extend(chunk[:4097-len(prefix)])
            if exited:
                break
        return child.wait(), bytes(prefix)


def advance(root, python, *, at=None, run=None):
    """One finite data operation inside original iteration; side-work remains alive."""
    root = Path(root)
    with S.lock(root/"state/.core-input.lock", wait=False):
        if S.control(root)["pause_new"]:
            return {"state": "PAUSED_NEW_INPUT"}
        state = S.load(root/"state/continuation.json", {})
        previous = state.get("input_update", {})
        if previous.get("state") == "WAIT_DOWNLOAD_REPAIR" or previous.get("next_attempt_epoch", 0) > time.time():
            return previous
        if previous.get("state") in ("DOWNLOAD_STARTING", "DOWNLOAD_RUNNING", "DOWNLOAD_RECONCILE_REQUIRED"):
            old_id = previous.get("execution_id", "")
            if not re.fullmatch(r"[0-9a-f]{64}-\d{4}", old_id):
                raise ValueError("input_pending_plan_identity")
            plan = S.load(safe(root, "state/input_download/"+old_id+".plan.json"))
        else:
            planner = make_native_plan if os.environ.get("QF_NATIVE_TEST_RESIDENT") == "1" else make_plan
            native_tail = {'allow_auto_tail':True} if planner is make_native_plan else {}
            plan = planner(root, at, **native_tail)
            if plan["ready"] and previous.get("state") == "DOWNLOAD_FAILED" and previous.get("plan_id") == plan["plan_id"]:
                # A new bounded attempt keeps every prior receipt and partial input file.
                plan = planner(root, at, previous["attempt"]+1, **native_tail)
        if not plan["ready"]:
            S.observe(root, input_update=plan)
            return plan
        plan_path = safe(root, "state/input_download/"+plan["execution_id"]+".plan.json")
        receipt_path = plan_path.with_name(plan["execution_id"]+".receipt.json")
        S.exclusive(plan_path, S.canonical(plan)+b"\n")
        receipt = S.load(receipt_path)
        if receipt is None and previous.get("state") in ("DOWNLOAD_STARTING", "DOWNLOAD_RUNNING", "DOWNLOAD_RECONCILE_REQUIRED"):
            result = {"state": "DOWNLOAD_RECONCILE_REQUIRED", "reason": "previous_spawn_receipt_missing_no_recompute",
                      "plan_id": plan["plan_id"], "execution_id": plan["execution_id"]}
            S.observe(root, input_update=result)
            return result
        if receipt and receipt.get("status") != "EXITED":
            alive = S.process_alive(receipt.get("pid"), receipt.get("born"))
            result = {"state": "DOWNLOAD_RUNNING" if alive is not False else "DOWNLOAD_RECONCILE_REQUIRED",
                       "plan_id": plan["plan_id"], "execution_id": plan["execution_id"], "observed_at": S.now()}
            S.observe(root, input_update=result)
            return result
        if receipt is None:
            if safe(root, "data/input_staging/"+plan["execution_id"]).exists():
                result = {"state": "DOWNLOAD_RECONCILE_REQUIRED",  "reason": "unreceipted_stage", "plan_id": plan["plan_id"], "execution_id": plan["execution_id"]}
                S.observe(root, input_update=result); return result
            if managed_bytes(root) >= DOWNLOAD_LIMIT:
                return {"state": "WAIT_DOWNLOAD_LIMIT", "new_download_bytes": managed_bytes(root)}
            guard = _download_admission(root)
            if not guard['ok']:return {'state':'WAIT_INPUT_RESOURCES','reason':guard['reason']}
            S.observe(root, input_update={"state": "DOWNLOAD_STARTING", "plan_id": plan["plan_id"], "execution_id": plan["execution_id"], "at": S.now()})
            if run is None:
                argv = [python, "-B", str(root/"producer/input_versions.py"), "--child", str(root), str(plan_path)]
                returncode, error_bytes = _child_exit_evidence(argv, root)
                diagnostic = {"execution_id": plan["execution_id"], "returncode": returncode,
                              "stderr_prefix_sha256": S.digest(error_bytes[:4096]),
                              "stderr_truncated": len(error_bytes) > 4096}
                try:
                    detail = json.loads(error_bytes)
                    if (type(detail) is dict and set(detail) == {"state", "error_class"}
                            and detail["state"] == "INPUT_CHILD_EXCEPTION"
                            and type(detail["error_class"]) is str
                            and detail["error_class"] in CHILD_ERROR_CLASSES):
                        diagnostic["error_class"] = detail["error_class"]
                except (ValueError, TypeError):
                    pass
                S.exclusive(plan_path.with_name(plan["execution_id"] + ".child-exit.json"),
                            S.canonical(diagnostic) + b"\n")
            else:
                run(root, plan, python)
            receipt = S.load(receipt_path)
        if receipt is None or receipt.get("status") != "EXITED":
            result = {"state": "DOWNLOAD_RECONCILE_REQUIRED",  "reason": "missing_terminal_receipt", "plan_id": plan["plan_id"], "execution_id": plan["execution_id"]}
        elif receipt.get("exit_code") != 0 or receipt.get("resource_stop"):
            # Keep the exact failure and partial bytes. Do not hide it or re-run by overwriting.
            result = {"state": "DOWNLOAD_FAILED", "plan_id": plan["plan_id"], "execution_id": plan["execution_id"],
                      "attempt": plan["attempt"], "exit_code": receipt.get("exit_code"),
                      "resource_stop": receipt.get("resource_stop"), "next_attempt_epoch": int(time.time()+min(3600,900*plan["attempt"])),
                      "release_condition": "bounded new attempt on original loop; prior receipts and bytes preserved"}
        else:
            try:
                if plan['identity'].get('analysis_only') is True:
                    # The resident already owns the input lock. Finish the
                    # diagnostic publication without advancing regular input.
                    version = _publish(root, plan, receipt, adopt=False)
                    result = {"state": "WAIT_FINE_ANALYSIS", "plan_id": plan["plan_id"],
                              "execution_id": plan["execution_id"], "input_version": version}
                    if previous != result:
                        S.observe(root, input_update=result)
                    return result
                version = publish(root, plan, receipt)
                return {"state": "PUBLISHED", "input_version": version}
            except (ValueError, FileNotFoundError) as exc:
                allowed = {"input_file_bound", "input_rows", "input_candle_schema", "input_nonfinite",
                    "input_unclosed_or_outside_declared_range", "input_missing_duplicate_or_unordered_candle",
                    "download_new_data_limit", "download_source_changed", "input_publish_conflict",
                    "input_data_changed", "input_config_or_rules_changed", "input_manifest_identity",
                    "native_download_snapshot_required"}
                reason = str(exc) if type(exc) is ValueError and str(exc) in allowed else "input_validation_failed"
                missing = Path(exc.filename).name if isinstance(exc, FileNotFoundError) and exc.filename else None
                result = {"state": "DOWNLOAD_FAILED", "plan_id": plan["plan_id"], "execution_id": plan["execution_id"],
                    "attempt": plan["attempt"], "exit_code": 0, "validation_reason": reason,
                    "missing_file": missing if missing in NAMES else None, "next_attempt_epoch": int(time.time()+900)}
        if result.get("state") == "DOWNLOAD_FAILED" and plan["attempt"] >= 2:
            result.update(state="WAIT_DOWNLOAD_REPAIR", release_condition="two failed attempts; preserve originals for a different evidenced repair")
        S.observe(root, input_update=result)
        return result


if __name__ == "__main__":
    try:
        if len(sys.argv) != 4 or sys.argv[1] != "--child":
            raise ValueError("input_child_arguments")
        root = Path(sys.argv[2])
        plan_path = Path(sys.argv[3])
        plan = S.load(plan_path)
        expected = safe(root, "state/input_download/"+plan["execution_id"]+".plan.json")
        if plan_path.resolve() != expected.resolve() or S.digest(plan["identity"]) != plan["plan_id"]:
            raise ValueError("input_plan_path")
        raise SystemExit(child(root, plan, sys.executable))
    except Exception as exc:
        print(json.dumps({"state": "INPUT_CHILD_EXCEPTION", "error_class": type(exc).__name__}), file=sys.stderr)
        raise SystemExit(1)
