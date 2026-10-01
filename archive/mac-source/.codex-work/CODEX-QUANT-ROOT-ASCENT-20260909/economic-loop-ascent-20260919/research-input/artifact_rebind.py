"""Rebind one retained development archive without changing any market byte.

No network, publication, registry, authority, controller or dispatch operations.
The old manifest remains source evidence, not the identity of the new strategy.
"""
import copy
import hashlib
import io
import json
import re
import zipfile


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(canonical(value))


def rebind(raw, old_manifest_raw, expected_bundle_sha, identity, artifact_id, created_at):
    if sha(raw) != expected_bundle_sha:
        raise ValueError("source_bundle_hash_mismatch")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,160}", artifact_id):
        raise ValueError("artifact_id_invalid")
    old = json.loads(old_manifest_raw)
    window = old["requested_window"]
    if (window["research_timerange"] != "20250601-20260712"
            or window["start_inclusive_ms"] != 1747872000000
            or window["end_exclusive_ms"] != 1783814400000):
        raise ValueError("development_window_mismatch")
    if set(identity) != set("candidate_id strategy_artifact_sha256 strategy_contract_sha256 execution_contract_sha256 pair pairs timeframe timerange".split()):
        raise ValueError("identity_shape")
    if (identity["pair"] != "BTC/USDT:USDT" or identity["pairs"] != [identity["pair"]]
            or identity["timeframe"] != "1h" or identity["timerange"] != window["research_timerange"]):
        raise ValueError("identity_window_or_asset_mismatch")
    for key in ("strategy_artifact_sha256", "strategy_contract_sha256", "execution_contract_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", identity[key]):
            raise ValueError("identity_hash_invalid")
    components = old["components"]
    expected = {c["artifact_path"] for c in components} | {"manifest.json"}
    if len(expected) != 4 or {c["component"] for c in components} != {"ohlcv", "mark", "funding"}:
        raise ValueError("source_components")
    members = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if set(archive.namelist()) != expected or len(archive.infolist()) != len(expected):
            raise ValueError("source_member_set")
        if archive.read("manifest.json") != old_manifest_raw:
            raise ValueError("source_manifest_mismatch")
        for item in components:
            name = item["artifact_path"]
            if not re.fullmatch(r"data/futures/BTC_USDT_USDT-1h-(futures|mark|funding_rate)\.json", name):
                raise ValueError("source_member_path")
            if archive.getinfo(name).file_size > 2000000:
                raise ValueError("source_member_size")
            body = archive.read(name)
            if sha(body) != item["sha256"] or len(body) != item["byte_size"]:
                raise ValueError("source_member_hash_or_size")
            rows = json.loads(body)
            times = [r[0] for r in rows]
            cadence = item["expected_cadence_ms"]
            if times != list(range(window["start_inclusive_ms"], window["end_exclusive_ms"], cadence)):
                raise ValueError("source_grid_or_protected_boundary")
            members[name] = body
    manifest = copy.deepcopy(old)
    manifest.update(artifact_id=artifact_id, binding_id=artifact_id, artifact_version="v1",
                    research_identity=identity, research_identity_sha256=digest(identity),
                    assembled_at_utc=created_at, publication_state="BUILDER_CANDIDATE_NOT_PUBLISHED")
    manifest["development_rebinding"] = {
        "builder": "MacBook/OpenAI Codex", "main_publication_required": True,
        "source_bundle_sha256": expected_bundle_sha,
        "source_manifest_sha256": sha(old_manifest_raw),
        "source_identity_not_changed": True, "all_market_member_bytes_unchanged": True,
        "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
    }
    manifest["material_signature_sha256"] = digest({"identity": identity, "window": window,
                                                      "members": {n: sha(v) for n, v in members.items()}})
    base = "qf_research_artifact_" + artifact_id + "_v1"
    url = "https://47.239.19.85:18080/api/research-artifact/"
    manifest["distribution"].update(bundle_filename=base+".zip", bundle_url=url+base+".zip",
                                    manifest_filename=base+".json", manifest_url=url+base+".json")
    manifest_raw = canonical(manifest) + b"\n"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in sorted(dict(members, **{"manifest.json": manifest_raw}).items()):
            info = zipfile.ZipInfo(name, (2026, 9, 19, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, body)
    bundle_raw = out.getvalue()
    spec = {"artifact_id": artifact_id, "artifact_version": "v1", "source_mode": "hub_prepared_offline",
            "bundle_url": url+base+".zip", "bundle_sha256": sha(bundle_raw),
            "manifest_url": url+base+".json", "manifest_sha256": sha(manifest_raw),
            "research_identity": identity, "research_identity_sha256": digest(identity),
            "required_components": ["ohlcv", "mark", "funding"]}
    return manifest_raw, bundle_raw, spec
