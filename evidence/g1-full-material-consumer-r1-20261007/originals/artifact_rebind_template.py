"""Template-scoped version of the retained artifact_rebind protocol.

Only identities and packaging metadata change. Market member bytes, source,
coverage and normalization provenance survive exactly. No network or publication.
"""
import copy
import hashlib
import io
import json
import math
import re
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(canonical(value))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rebind(raw, old_manifest_raw, expected_bundle_sha, identity, artifact_id, created_at):
    require(sha(raw) == expected_bundle_sha, "source_bundle_hash_mismatch")
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,140}", artifact_id)), "artifact_id_invalid")
    old = json.loads(old_manifest_raw)
    require(old.get("schema_version") == "quant_fabric_research_input_artifact_v1", "artifact_schema")
    require(old.get("artifact_type") == "freqtrade_offline_research_input", "artifact_type")
    require(old.get("research_identity_sha256") == digest(old["research_identity"]), "source_identity_hash")
    keys = set("candidate_id strategy_artifact_sha256 strategy_contract_sha256 execution_contract_sha256 pair pairs timeframe timerange".split())
    require(set(identity) == keys and identity["candidate_id"] == artifact_id, "identity_shape")
    for key in ("strategy_artifact_sha256", "strategy_contract_sha256", "execution_contract_sha256"):
        require(bool(re.fullmatch(r"[0-9a-f]{64}", identity[key])), "identity_hash_invalid")
    for key in ("pair", "pairs", "timeframe", "timerange"):
        require(identity[key] == old["research_identity"][key], "identity_window_or_asset_mismatch")
    require(identity["pairs"] == [identity["pair"]] and identity["timeframe"] == "1h", "unsupported_template_market")
    require(old.get("time_semantics") == {"boundary": "start_inclusive_end_exclusive_utc_v1",
        "event_time_field": "row[0]", "timestamp_unit": "milliseconds", "timezone": "UTC"}, "time_semantics")
    for key, expected in {"completeness_policy": "all_components_complete_required",
            "duplicate_policy": "duplicate_timestamp_reject", "fill_policy": "forbidden",
            "missing_data_policy": "no_fill_fail_closed", "future_data_policy": "requested_end_exclusive_reject"}.items():
        require(old.get(key) == expected, "artifact_policy:" + key)
    window = old["requested_window"]
    require(window["research_timerange"] == identity["timerange"], "window_timerange")
    require(window["semantics"] == "start_inclusive_end_exclusive_utc_v1", "window_semantics")
    start, end = window["start_inclusive_ms"], window["end_exclusive_ms"]
    require(type(start) is int and type(end) is int and 0 <= start < end, "window_bounds")
    date_start, date_end = identity["timerange"].split("-")
    research_start, research_end = [int(datetime.strptime(s, "%Y%m%d").replace(tzinfo=timezone.utc).timestamp()*1000)
                                    for s in (date_start, date_end)]
    require(start <= research_start < research_end == end, "window_scope")
    components = old["components"]
    require(len(components) == 3 and {c["component"] for c in components} == {"ohlcv", "mark", "funding"}, "source_components")
    expected = {c["artifact_path"] for c in components} | {"manifest.json"}
    require(len(expected) == 4, "duplicate_member_path")
    require(len(raw) <= 32*1024*1024, "bundle_size")
    members = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        require(set(archive.namelist()) == expected and len(archive.infolist()) == len(expected), "source_member_set")
        require(archive.getinfo("manifest.json").file_size <= 1024*1024, "manifest_size")
        require(archive.read("manifest.json") == old_manifest_raw, "source_manifest_mismatch")
        for item in components:
            name = item["artifact_path"]
            path = PurePosixPath(name)
            require(not path.is_absolute() and ".." not in path.parts and "\\" not in name
                    and path.parts[:2] == ("data", "futures") and path.suffix == ".json", "source_member_path")
            require(archive.getinfo(name).file_size <= 8*1024*1024, "source_member_size")
            require(item["pair"] == identity["pair"] and item["timeframe"] == identity["timeframe"], "component_market")
            symbol = identity["pair"].replace("/", "_").replace(":", "_")
            suffix = {"ohlcv":"futures", "mark":"mark", "funding":"funding_rate"}[item["component"]]
            require(name == f"data/futures/{symbol}-{identity['timeframe']}-{suffix}.json", "component_filename_identity")
            require(item["artifact_type"] == "freqtrade_json_rows_v1", "component_type")
            for key, value in (("missing_data_policy", "no_fill_fail_closed"),
                               ("duplicate_policy", "duplicate_timestamp_reject"),
                               ("time_boundary", "start_inclusive_end_exclusive_utc_v1")):
                require(item.get(key) == value, "component_policy:" + key)
            event = "funding_settlement_event" if item["component"] == "funding" else "utc_bar_open_time"
            require(item.get("event_semantics") == event, "component_event_semantics")
            source = item.get("source") or {}
            require(all(source.get(k) for k in ("identity", "observed_at_utc", "producing_node", "provenance", "source_sha256")), "component_provenance")
            body = archive.read(name)
            require(sha(body) == item["sha256"] and len(body) == item["byte_size"], "source_member_hash_or_size")
            rows = json.loads(body)
            require(isinstance(rows, list) and bool(rows), "source_rows")
            require(all(isinstance(row, list) and len(row) == 6 and type(row[0]) is int
                        and all(type(v) in (int, float) and math.isfinite(v) for v in row) for row in rows), "source_row_shape")
            cadence = item["expected_cadence_ms"]
            require(type(cadence) is int and cadence > 0 and (end-start) % cadence == 0, "source_cadence")
            if item["component"] != "funding":
                require(cadence == 3600000, "candle_cadence")
            times = [r[0] for r in rows]
            require(len(times) == (end-start)//cadence and
                    all(t == start+i*cadence for i,t in enumerate(times)), "source_grid_or_protected_boundary")
            require(len(rows) == item["row_count"] and times[0] == item["first_timestamp_ms"]
                    and times[-1] == item["last_timestamp_ms"], "coverage_disagrees")
            coverage = {"start_inclusive_ms": start, "end_exclusive_ms": end,
                        "requested_window_start_ms": start, "requested_window_end_exclusive_ms": end,
                        "first_timestamp_ms": times[0], "last_timestamp_ms": times[-1]}
            require(item.get("coverage") == coverage
                    and old["actual_coverage"].get(item["component"]) == coverage, "coverage_summary_disagrees")
            quality = item.get("quality") or {}
            require(all(quality.get(k) == v for k,v in {"passed":True,"boundary_ok":True,
                "sorted":True,"data_completeness":"complete","row_count":len(rows),
                "expected_rows":len(rows),"duplicate_count":0,"gap_count":0,
                "malformed_count":0,"out_of_window_count":0,"expected_cadence_ms":cadence,
                "first_timestamp_ms":times[0],"last_timestamp_ms":times[-1]}.items()), "quality_summary_disagrees")
            members[name] = body
    manifest = copy.deepcopy(old)
    manifest.update(artifact_id=artifact_id, binding_id=artifact_id, artifact_version="v1",
                    research_identity=identity, research_identity_sha256=digest(identity),
                    assembled_at_utc=created_at, publication_state="BUILDER_CANDIDATE_NOT_PUBLISHED")
    manifest["development_rebinding"] = {"source_bundle_sha256": expected_bundle_sha,
        "source_manifest_sha256": sha(old_manifest_raw), "source_identity_not_changed": True,
        "all_market_member_bytes_unchanged": True, "main_publication_required": True,
        "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
        "validation_scope": "declared normalized grid only; not historical exchange event truth"}
    manifest["material_signature_sha256"] = digest({"identity": identity, "window": window,
                                                     "members": {n: sha(v) for n,v in members.items()}})
    distribution = manifest["distribution"]
    require(distribution.get("realtime_proxy") is False, "realtime_proxy_forbidden")
    base = "qf_research_artifact_" + artifact_id + "_v1"
    for kind, suffix in (("manifest", ".json"), ("bundle", ".zip")):
        url = distribution[kind+"_url"]
        require(url.startswith("https://") and url.endswith("/"+distribution[kind+"_filename"]), "distribution_url")
        distribution[kind+"_url"] = url.rsplit("/", 1)[0] + "/" + base + suffix
        distribution[kind+"_filename"] = base + suffix
    manifest_raw = canonical(manifest) + b"\n"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in sorted({**members, "manifest.json": manifest_raw}.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, body)
    bundle_raw = out.getvalue()
    spec = {"artifact_id": artifact_id, "artifact_version": "v1", "source_mode": "hub_prepared_offline",
        "bundle_url": distribution["bundle_url"], "bundle_sha256": sha(bundle_raw),
        "manifest_url": distribution["manifest_url"], "manifest_sha256": sha(manifest_raw),
        "research_identity": identity, "research_identity_sha256": digest(identity),
        "required_components": ["ohlcv", "mark", "funding"]}
    return manifest_raw, bundle_raw, spec
