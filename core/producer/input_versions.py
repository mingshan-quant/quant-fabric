"""R40 new closed-data inputs inside the original resident loop, never a scheduler.

Old jobs retain their original config/data/rules. New IS ranges start 20260901;
after the first range only unused complete UTC days enter another version.
Two complete days are needed by the existing two chronological date-only folds.
"""
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import supply_core as S

SCOPE = "R40-new-closed-input-v1"
ANCHOR = "20260901"
DOWNLOAD_LIMIT = 2_000_000_000
FILE_LIMIT = 64 * 1024**2
PAIR_NAMES = ("BTC_USDT_USDT", "ETH_USDT_USDT", "BNB_USDT_USDT")
KINDS = ("futures", "mark", "funding_rate")
NAMES = tuple(p + "-1h-" + k + ".json" for p in PAIR_NAMES for k in KINDS)
def required_names(plan):
    """R53 is an explicit BTC-only new input, never an old nine-file restore."""
    return tuple(S.DATA_NAMES) if plan.get("identity", {}).get("scope") == "R53-native-closed-input-v1" else NAMES


SOURCE_PINS = {
    "runner/download_data.ps1": "909cb785d9767afccec53078877e8115ef061771dae16945fef1be305a9aee55",
    "config/qfthin_dl.json": "a9b59e5e7bb93b1485ec51b76858db9c52a743b8054937fb550a3cdfe54bdf13",
}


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
    for rel in ("data/futures", "data/input_versions", "data/input_staging"):
        directory = safe(root, rel)
        if not directory.exists():
            continue
        for path in directory.rglob("*"):
            if path.is_symlink():
                raise ValueError("input_symlink")
            if path.is_file() and path.name in NAMES:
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
    base = safe(root, "data/input_versions/" + version)
    manifest = S.load(base / "MANIFEST.json")
    if not manifest or manifest.get("version") != version or S.digest(manifest.get("identity")) != version:
        raise ValueError("input_manifest_identity")
    config = base / "config.json"
    if S.file_hash(config) != manifest["config_sha256"] or S.file_hash(base / "rules.json") != manifest["rules_file_sha256"]:
        raise ValueError("input_config_or_rules_changed")
    cfg, rules = S.load(config), S.load(base / "rules.json")
    if cfg["datadir"] != str(base):
        raise ValueError("input_data_path")
    for name, entry in manifest["identity"]["files"].items():
        if name not in NAMES:
            raise ValueError("input_file_name")
        path = safe(root, str((base / "futures" / name).relative_to(root)))
        if path.stat().st_size != entry["bytes"] or S.file_hash(path) != entry["sha256"]:
            raise ValueError("input_data_changed")
    for name, entry in manifest["identity"].get("download_raw", {}).items():
        if name not in NAMES or entry.get("raw_relative_path") != "raw/futures/"+name:
            raise ValueError("input_file_name")
        path = safe(root,str((base/entry["raw_relative_path"]).relative_to(root)))
        if path.stat().st_size != entry["raw_bytes"] or S.file_hash(path) != entry["raw_sha256"]:
            raise ValueError("input_data_changed")
    if manifest["identity"].get("scope") == "R53-native-closed-input-v1":
        if set(manifest["identity"]["files"]) != set(S.DATA_NAMES):
            raise ValueError("native_selected_pair_file_set")
        public_refs = manifest["identity"].get("native_public_data", {})
        if type(public_refs) is not dict or "NATIVE_PUBLIC_DATA_RECEIPT.json" not in public_refs or len(public_refs) > 10:
            raise ValueError("native_public_data_ref")
        for ref, entry in public_refs.items():
            if ref != "NATIVE_PUBLIC_DATA_RECEIPT.json" and ref not in {"raw_http/" + n for n in NAMES}:
                raise ValueError("native_public_data_ref")
            path = safe(root, str((base / ref).relative_to(root)))
            if path.stat().st_size != entry["bytes"] or S.file_hash(path) != entry["sha256"]:
                raise ValueError("native_public_data_changed")
        for ref, expected in manifest["identity"]["parent_original"]["refs"].items():
            if ref != "freeze/native_input_bootstrap.json" and not ref.startswith(("original_input/", "freeze/")):
                raise ValueError("native_parent_ref")
            if S.file_hash(safe(root, ref)) != expected:
                raise ValueError("native_parent_changed")
    if job and job.get("timerange") and job["timerange"] != manifest["identity"]["timerange"]:
        raise ValueError("input_job_interval")
    return {"config_path": config, "config": cfg, "rules": rules,
            "data_sha256": {n: manifest["identity"]["files"][n]["sha256"] for n in S.DATA_NAMES},
            "input_version": version, "manifest": manifest}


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


def make_plan(root, at=None, attempt=1):
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1" and (Path(root) / "freeze/native_input_bootstrap.json").exists():
        import native_input_v1 as N
        return N.make_plan(root, at, attempt)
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
    pins = dict(SOURCE_PINS)
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1":
        if sys.platform != "linux":
            raise ValueError("native_input_download_requires_linux_arm64_factory")
        pins.pop("runner/download_data.ps1")
        # The actual native Python downloader is in the fixed installed source
        # closure. Freeze its bytes in each new plan; never require/run PS1.
        native = safe(root, "producer/input_versions.py")
        if native.resolve() != Path(__file__).resolve():
            raise ValueError("native_input_downloader_origin")
        sources["producer/input_versions.py"] = S.file_hash(native)
    for rel, expected in pins.items():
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


def validate_data(path, name, plan):
    if name not in NAMES or path.is_symlink() or not 0 < path.stat().st_size <= FILE_LIMIT:
        raise ValueError("input_file_bound")
    raw = path.read_bytes()
    rows = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("input_nonfinite")))
    if type(rows) is not list or not rows or len(rows) > 500_000:
        raise ValueError("input_rows")
    start, end = map(day, plan["identity"]["timerange"].split("-"))
    left, right = int((start-timedelta(days=2)).timestamp()*1000), int(end.timestamp()*1000)
    step = 8*3600000 if "funding_rate" in name else 3600000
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
    if timestamps != list(range(left, right, step)):
        raise ValueError("input_missing_duplicate_or_unordered_candle")
    if len({len(row) for row in rows}) != 1:
        raise ValueError("input_candle_schema")
    return {"bytes": len(raw), "sha256": S.digest(raw), "rows": len(rows), "row_width": len(rows[0]),
            "first_utc_ms": timestamps[0], "last_utc_ms": timestamps[-1], "step_ms": step}


def _adopt(root, plan, version):
    old = S.load(Path(root)/"state/continuation.json", {}).get("input_version_current")
    if old not in (plan["identity"]["previous_input_version"], version):
        raise ValueError("input_publish_cursor_conflict")
    S.observe(root, input_version_current=version, input_update={"state": "PUBLISHED", "version": version,
              "plan_id": plan["plan_id"], "timerange": plan["identity"]["timerange"], "published_at": S.now(),
              "new_download_bytes": managed_bytes(root), "download_limit_bytes": DOWNLOAD_LIMIT})
    return version


def publish(root, plan, receipt):
    """Validate completed fixed files, publish once, then point the original loop."""
    root = Path(root)
    if receipt.get("status") != "EXITED" or receipt.get("exit_code") != 0 or receipt.get("resource_stop"):
        raise ValueError("download_not_successful")
    if receipt.get("plan_id") != plan["plan_id"] or receipt.get("execution_id") != plan["execution_id"]:
        raise ValueError("download_receipt_identity")
    intent_path = safe(root, "state/input_download/"+plan["plan_id"]+".publish.json")
    intent = S.load(intent_path)
    if intent:
        destination = safe(root, "data/input_versions/"+intent["version"])
        if destination.exists():
            if S.file_hash(destination/"MANIFEST.json") != intent["manifest_sha256"]:
                raise ValueError("input_publish_conflict")
            resolve(root, {"input_version": intent["version"]})
            return _adopt(root, plan, intent["version"])
    stage = safe(root, "data/input_staging/" + plan["execution_id"])
    if managed_bytes(root) > DOWNLOAD_LIMIT:
        raise ValueError("download_new_data_limit")
    # Never adopt a changed old config/rule while a request was in progress.
    for rel, digest in plan["identity"]["sources"].items():
        if S.file_hash(safe(root, rel)) != digest:
            raise ValueError("download_source_changed")
    files = {name: validate_data(stage / "futures" / name, name, plan) for name in required_names(plan)}
    identity = dict(plan["identity"], files=files)
    if identity.get("scope") == "R53-native-closed-input-v1":
        public_receipt = safe(root, str((stage / "NATIVE_PUBLIC_DATA_RECEIPT.json").relative_to(root)))
        observed = S.load(public_receipt)
        if (type(observed) is not dict or observed != receipt.get("native_public_data") or observed.get("plan_id") != plan["plan_id"]
                or observed.get("execution_id") != plan["execution_id"] or set(observed.get("files", {})) != set(required_names(plan))):
            raise ValueError("native_public_data_receipt_binding")
        refs = {"NATIVE_PUBLIC_DATA_RECEIPT.json": {"bytes": public_receipt.stat().st_size, "sha256": S.file_hash(public_receipt)}}
        for name, record in observed["files"].items():
            if (type(record) is not dict or record.get("source") not in {"OFFICIAL_CCXT_AND_FT_CONVERTER", "VERIFIED_LOCAL_CACHE"}
                    or type(record.get("http_gets")) is not int
                    or record["http_gets"] != (1 if record["source"] == "OFFICIAL_CCXT_AND_FT_CONVERTER" else 0)):
                raise ValueError("native_public_data_record")
            if record["source"] == "OFFICIAL_CCXT_AND_FT_CONVERTER":
                ref = record["http_ref"]
                if ref != "raw_http/" + name:
                    raise ValueError("native_public_data_ref")
                path = safe(root, str((stage / ref).relative_to(root)))
                if path.stat().st_size != record["http_bytes"] or S.file_hash(path) != record["http_sha256"]:
                    raise ValueError("native_public_data_changed")
                refs[ref] = {"bytes": path.stat().st_size, "sha256": S.file_hash(path)}
            if record.get("selected_sha256", record.get("sha256")) != files[name]["sha256"]:
                raise ValueError("native_public_data_selected_binding")
        identity["native_public_data"] = refs
    snapshot = receipt.get("closed_snapshot")
    if snapshot is not None:
        raw_files = snapshot.get("files", {})
        if set(raw_files) != set(required_names(plan)) or snapshot.get("timerange") != plan["download_timerange"]:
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
    destination = safe(root, "data/input_versions/" + version)
    cfg = S.load(root / "config/qfthin_bt.json")
    cfg["datadir"] = str(destination)
    rules = S.load(root / ("original_input/current_E/rules.json" if identity.get("scope") == "R53-native-closed-input-v1" else "freeze/rules.json"))
    rules["ranges"]["in_sample"] = identity["timerange"]
    rules["new_input_scope"] = {"scope": SCOPE, "old_oos_not_reused": True,
                              "new_oos_validation": "NOT_DECLARED", "parameters_from": "unchanged_B1_B9"}
    config_bytes, rules_bytes = S.canonical(cfg)+b"\n", S.canonical(rules)+b"\n"
    manifest = {"version": version, "identity": identity, "download_receipt": receipt,
                "config_sha256": S.digest(config_bytes), "rules_file_sha256": S.digest(rules_bytes)}
    S.exclusive(stage / "config.json", config_bytes)
    S.exclusive(stage / "rules.json", rules_bytes)
    S.exclusive(stage / "MANIFEST.json", S.canonical(manifest)+b"\n")
    S.exclusive(intent_path, S.canonical({"version": version,
                "manifest_sha256": S.digest(S.canonical(manifest)+b"\n")})+b"\n")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if S.file_hash(destination/"MANIFEST.json") != S.digest(S.canonical(manifest)+b"\n"):
            raise ValueError("input_publish_conflict")
    else:
        os.rename(stage, destination)
    return _adopt(root, plan, version)


def seed_stage(root, plan):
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


def command(root, plan, python, phase="append"):
    stage = safe(root, "data/input_staging/" + plan["execution_id"])
    if plan["identity"].get("scope") == "R53-native-closed-input-v1":
        if phase != "native_public":
            raise ValueError("native_download_phase")
        return [python, "-B", str(Path(root) / "producer/native_input_v1.py"), "--download", str(root),
                str(safe(root, "state/input_download/" + plan["execution_id"] + ".plan.json"))]
    if phase not in ("prepend", "append"):
        raise ValueError("download_phase")
    argv = [python, "-u", "-m", "freqtrade", "download-data", "--config", str(Path(root)/"config/qfthin_dl.json"),
            "--datadir", str(stage), "--userdir", str(Path(root)/"user_data"),
            "--pairs", "BTC/USDT:USDT", "ETH/USDT:USDT", "BNB/USDT:USDT", "--timeframes", "1h",
            "--candle-types", "futures", "mark", "funding_rate", "--timerange", plan["download_timerange"],
            "--data-format-ohlcv", "json", "--no-parallel-download"]
    return argv + (["--prepend"] if phase == "prepend" else [])


def freeze_closed_snapshot(root, plan):
    """Preserve raw downloads; select only the declared closed interval for research.

    Freqtrade 2026.9 until_ms bounds request starts, not the final response rows.
    Raw and selected bytes remain accounted; missing/invalid data is never filled.
    """
    stage = safe(root, "data/input_staging/"+plan["execution_id"])
    left, right = map(day, plan["download_timerange"].split("-"))
    left, right = int(left.timestamp()*1000), int(right.timestamp()*1000)
    chosen, metadata, additional = {}, {}, 0
    for name in required_names(plan):
        original = safe(root, str((stage/"raw/futures"/name).relative_to(root)))
        current = safe(root, str((stage/"futures"/name).relative_to(root)))
        source = original if original.exists() else current
        if not 0 < source.stat().st_size <= FILE_LIMIT:
            raise ValueError("input_file_bound")
        raw = source.read_bytes()
        rows = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("input_nonfinite")))
        if type(rows) is not list or not rows or len(rows)>500_000:
            raise ValueError("input_rows")
        step = 8*3600000 if "funding_rate" in name else 3600000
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
        if [row[0] for row in selected] != list(range(left,right,step)):
            raise ValueError("input_missing_duplicate_or_unordered_candle")
        chosen[name] = S.canonical(selected)+b"\n"
        additional += 0 if original.exists() and current.exists() else len(chosen[name])
        metadata[name] = {"raw_relative_path":"raw/futures/"+name,"raw_bytes":len(raw),
                          "raw_sha256":S.digest(raw),"raw_rows":len(rows),
                          "selected_bytes":len(chosen[name]),"selected_sha256":S.digest(chosen[name]),
                          "selected_rows":len(selected),"excluded_rows":len(rows)-len(selected)}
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
    stage = safe(root, "data/input_staging/" + plan["execution_id"])
    stage.mkdir(parents=True, exist_ok=False)
    process = psutil.Process()
    receipt = {"status": "STARTING", "plan_id": plan["plan_id"], "execution_id": plan["execution_id"],
               "attempt": plan["attempt"], "pid": process.pid,
               "born": process.create_time(), "started_at": S.now(), "resource_stop": None}
    S.atomic(receipt_path, receipt)
    wall, proc, target, code, settled = time.monotonic(), None, None, 1, True
    try:
        check = subprocess.run([python, "-c", "import freqtrade; print(freqtrade.__version__)"],
                               capture_output=True, text=True, timeout=20, check=False)
        if check.returncode != 0 or check.stdout.strip() != "2026.9":
            code = 13
            receipt["resource_stop"] = "engine_version_mismatch"
        else:
            receipt["engine_version"] = "2026.9"
            env = dict(os.environ, TMP=str(root/"tmp"), TEMP=str(root/"tmp"), PYTHONPYCACHEPREFIX=str(root/"tmp/pycache"))
            seed = ({"state": "NATIVE_VERIFIED_CACHE_OR_SINGLE_CLOSED_GET", "phases": ["native_public"], "files": {}}
                    if plan["identity"].get("scope") == "R53-native-closed-input-v1" else seed_stage(root, plan))
            receipt.update(seed=seed, phases=[])
            S.atomic(receipt_path, receipt)
            code = 0
            for phase in seed["phases"]:
                proc = subprocess.Popen(command(root, plan, python, phase), cwd=root, env=env,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                try:
                    target = psutil.Process(proc.pid)
                except psutil.NoSuchProcess:
                    target = None
                receipt.update(status="RUNNING", download_pid=proc.pid,
                               download_born=target.create_time() if target else None)
                S.atomic(receipt_path, receipt)
                while proc.poll() is None:
                    memory, disk = psutil.virtual_memory(), psutil.disk_usage(str(root))
                    if memory.available/memory.total < .25:
                        receipt["resource_stop"] = "memory_headroom_below_25pct"
                    elif disk.free < max(5*1024**3, disk.total*.05):
                        receipt["resource_stop"] = "disk_headroom"
                    elif managed_bytes(root) >= DOWNLOAD_LIMIT:
                        receipt["resource_stop"] = "download_new_data_limit"
                    elif time.monotonic()-wall > 600:
                        receipt["resource_stop"] = "download_timeout"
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
                if plan["identity"].get("scope") == "R53-native-closed-input-v1":
                    receipt["native_public_data"] = S.load(stage / "NATIVE_PUBLIC_DATA_RECEIPT.json")
                receipt["closed_snapshot"] = freeze_closed_snapshot(root,plan)
    except Exception as exc:
        # Preserve classification, never exception text/argv/URLs or reflected output.
        allowed = {"input_seed_internal_gap","input_file_bound","input_rows","input_candle_schema",
                   "input_nonfinite","input_missing_duplicate_or_unordered_candle","download_new_data_limit"}
        reason = (str(exc) if type(exc) is ValueError and str(exc) in allowed else
                  "download_subprocess_timeout" if isinstance(exc,subprocess.TimeoutExpired) else
                  "download_file_not_found" if isinstance(exc,FileNotFoundError) else "download_wrapper_error")
        receipt["failure_reason"] = reason
        code = 1
        settled = _settle_download(proc,target,psutil)
    finally:
        if proc is not None:
            receipt["download_exit_code"] = proc.poll()
        receipt.update(status="EXITED" if settled else "RECONCILE_REQUIRED",
                       exit_code=code if settled else None, exited_at=S.now() if settled else None,
                       observed_at=S.now(), wall_seconds=round(time.monotonic()-wall,3))
        try: receipt["new_download_bytes"] = managed_bytes(root)
        except Exception: receipt["data_accounting"] = "UNKNOWN"
        S.atomic(receipt_path,receipt)
    return code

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
            plan = make_plan(root, at)
            if plan["ready"] and previous.get("state") == "DOWNLOAD_FAILED" and previous.get("plan_id") == plan["plan_id"]:
                # A new bounded attempt keeps every prior receipt and partial input file.
                plan = make_plan(root, at, previous["attempt"]+1)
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
            S.observe(root, input_update={"state": "DOWNLOAD_STARTING", "plan_id": plan["plan_id"], "execution_id": plan["execution_id"], "at": S.now()})
            if run is None:
                argv = [python, "-B", str(root/"producer/input_versions.py"), "--child", str(root), str(plan_path)]
                subprocess.run(argv, cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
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
                version = publish(root, plan, receipt)
                return {"state": "PUBLISHED", "input_version": version}
            except (ValueError, FileNotFoundError) as exc:
                allowed = {"input_file_bound", "input_rows", "input_candle_schema", "input_nonfinite",
                    "input_unclosed_or_outside_declared_range", "input_missing_duplicate_or_unordered_candle",
                    "download_new_data_limit", "download_source_changed", "input_publish_conflict",
                    "input_data_changed", "input_config_or_rules_changed", "input_manifest_identity"}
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
    except Exception:
        raise SystemExit(1)
