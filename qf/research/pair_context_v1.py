"""Pure, candidate-only per-job inputs for the existing native runner.

No file/network/clock/authority operations. Main supplies the original pinned
H/S modules and already validated selected_data() bytes. The original owner
must publish this finite plan under its existing lock and bind the manifest
hash in its intent before I.resolve may call resolve_context(). A context is
not an authorization, a selector, a reservation, or a new historical budget.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import PurePosixPath, PureWindowsPath
import re

VERSION = "R41-pair-context-v1"
LEGACY_SELECTOR = "R41-L0-informed-BTC-15-v1"
META_LIMIT = 50_000
DATA_FILE_LIMIT = 64 * 1024**2  # Same per-file boundary as history_runtime.
HEX = re.compile(r"[0-9a-f]{64}\Z")
KINDS = ("futures", "mark", "funding_rate")
LINEAGE = {"parent_plan_id", "parent_scope_sha256", "l0_run_id",
           "selector_version", "selector_sha256"}


def _raw(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha(value):
    return hashlib.sha256(value if type(value) is bytes else _raw(value)).hexdigest()


def _hex(value):
    return type(value) is str and HEX.fullmatch(value) is not None


def _pairs(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError("pair_context_duplicate_key")
        obj[key] = value
    return obj


def _json(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= META_LIMIT:
        raise ValueError("pair_context_metadata_bound")
    value = json.loads(raw, object_pairs_hook=_pairs,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError("pair_context_nonfinite")))
    if type(value) is not dict:
        raise ValueError("pair_context_metadata_object")
    _raw(value)  # Reject invalid UTF-8/unpaired Unicode without rewriting it.
    return value


def _root(value):
    if type(value) is not str or not 1 <= len(value) <= 256 or any(ord(c) < 32 for c in value):
        raise ValueError("pair_context_root")
    cls = PureWindowsPath if "\\" in value or re.match(r"^[A-Za-z]:", value) else PurePosixPath
    path = cls(value)
    if not path.is_absolute() or ".." in path.parts or str(path) != value or value.startswith("\\\\"):
        raise ValueError("pair_context_root")
    return path


def _names(pair, history):
    if type(pair) is not str or pair not in history.PAIRS:
        raise ValueError("pair_context_pair")
    return {kind: pair.replace("/", "_").replace(":", "_") + "-1h-" + kind + ".json"
            for kind in KINDS}


def _lineage(value):
    if (type(value) is not dict or set(value) != LINEAGE
            or any(not _hex(value[k]) for k in LINEAGE - {"selector_version"})
            or type(value["selector_version"]) is not str
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", value["selector_version"])
            or value["selector_version"] == LEGACY_SELECTOR):
        raise ValueError("pair_context_separate_frozen_selector_required")
    return deepcopy(value)


def _provenance(value):
    keys = {"kind", "history_manifest_version", "manifest_ref", "manifest_sha256", "context_relative"}
    if (type(value) is not dict or set(value) != keys or value.get("kind") != "HISTORY_SELECTED_INPUTS_V1"
            or not _hex(value.get("history_manifest_version")) or not _hex(value.get("manifest_sha256"))
            or value.get("manifest_ref") != "freeze/history/" + value["history_manifest_version"] + ".json"
            or type(value.get("context_relative")) is not str or not value["context_relative"].startswith("data/")
            or len(value["context_relative"]) > 512 or "\\" in value["context_relative"] or ":" in value["context_relative"]
            or any(p in ("", ".", "..") for p in value["context_relative"].split("/"))):
        raise ValueError("pair_context_input_provenance")
    return deepcopy(value)


def prepare_context(*, root, pair, config_raw, rules_raw, selected_data,
                    data_binding, lineage, history, input_provenance=None):
    """Return byte-exact finite publication inputs; never write or adopt them.

    data_binding must be the original H.validate_data_binding/selected_data
    result. This helper checks bytes/rows against that result; it does not
    replace the original gap/alignment/read-path validator or prove its source.
    Caller retains original data provenance and enforces actual D capacity.
    """
    path = _root(root); names = _names(pair, history)
    cfg, rules = _json(config_raw), _json(rules_raw)
    lineage = _lineage(lineage)
    if (type(cfg.get("exchange")) is not dict or type(rules.get("engine")) is not dict
            or type(rules.get("ranges")) is not dict or type(rules.get("costs")) is not dict
            or type(rules.get("keep_rules")) is not dict
            or cfg.get("timeframe") != "1h" or cfg.get("trading_mode") != "futures"
            or cfg.get("margin_mode", "isolated") != "isolated"
            or cfg.get("exchange", {}).get("pair_whitelist") != [history.PAIRS[0]]
            or rules.get("engine", {}).get("version_expected") != "2026.9"
            or rules.get("ranges", {}).get("in_sample") != history.IS_RANGE
            or rules.get("ranges", {}).get("out_of_sample_reserved") != history.OLD_OOS):
        raise ValueError("pair_context_original_basis")
    if any(cfg["exchange"].get(k) for k in ("key", "secret", "password", "uid")):
        raise ValueError("pair_context_research_no_exchange_secret")
    history.validate_data_binding(data_binding, pair)
    if type(selected_data) is not dict or set(selected_data) != set(names.values()):
        raise ValueError("pair_context_three_selected_files")
    pins = {}
    for kind, name in names.items():
        raw = selected_data[name]
        if type(raw) is not bytes or not 0 < len(raw) <= DATA_FILE_LIMIT:
            raise ValueError("pair_context_data_bound")
        if _sha(raw) != data_binding[kind]["interval_sha256"]:
            raise ValueError("pair_context_selected_data_changed")
        rows = json.loads(raw)
        if type(rows) is not list or len(rows) != data_binding[kind]["rows"]:
            raise ValueError("pair_context_selected_data_rows")
        pins[name] = {"bytes": len(raw), "sha256": _sha(raw)}
    identity = {"schema_version": 1, "version": VERSION, "root": str(path),
                "pair": pair, "timeframe": "1h", "timerange": history.IS_RANGE,
                "engine_version": "2026.9", "config_source_sha256": _sha(config_raw),
                "rules_file_sha256": _sha(rules_raw), "data_binding": deepcopy(data_binding),
                "files": pins, "lineage": lineage}
    if input_provenance is not None:
        identity["input_provenance"] = _provenance(input_provenance)
    context_id = _sha(identity)
    relative = "data/pair_contexts/" + context_id + "/" + pair.split("/")[0]
    derived = deepcopy(cfg)
    derived["datadir"] = str(path.joinpath(*relative.split("/")))
    derived["exchange"]["pair_whitelist"] = [pair]
    config_bytes = _raw(derived) + b"\n"
    if len(config_bytes) > META_LIMIT:
        raise ValueError("pair_context_metadata_bound")
    manifest = {"schema_version": 1, "kind": VERSION, "context_id": context_id,
                "identity": identity, "relative": relative,
                "config_sha256": _sha(config_bytes), "evaluation_sha256": _sha(rules),
                "admission": "ORIGINAL_LOOP_ATOMIC_INTENT_REQUIRED",
                "old_history_7200": "UNCHANGED_NOT_REUSED"}
    manifest_raw = _raw(manifest) + b"\n"
    if len(manifest_raw) > META_LIMIT:
        raise ValueError("pair_context_metadata_bound")
    files = {"config.json": config_bytes, "rules.json": rules_raw}
    files.update({"futures/" + name: raw for name, raw in selected_data.items()})
    return {"relative": relative, "manifest": manifest, "manifest_raw": manifest_raw,
            "files": files, "job_context": {"pair": pair, "pair_context_id": context_id,
            "pair_context_manifest_sha256": _sha(manifest_raw)}}


def resolve_context(*, root, manifest_raw, files, job, history):
    """Pure verifier for explicit new-job bindings, not a fallback for old jobs.

    Main's I.safe/pinned reader must read only the fixed relative context path,
    reject symlinks and check each real file's bound before passing these bytes.
    A missing/changed manifest is a wait/error, never the global BTC fallback.
    """
    manifest = _json(manifest_raw)
    if type(job) is not dict or any(job.get(k) for k in ("historical_version", "input_version")):
        raise ValueError("pair_context_no_version_alias")
    context_id = job.get("pair_context_id")
    if (not _hex(context_id) or _sha(manifest_raw) != job.get("pair_context_manifest_sha256")
            or manifest.get("context_id") != context_id or manifest.get("kind") != VERSION
            or manifest.get("schema_version") != 1 or type(manifest.get("identity")) is not dict
            or _sha(manifest.get("identity")) != context_id):
        raise ValueError("pair_context_manifest_binding")
    identity = manifest["identity"]; pair = identity.get("pair")
    if "input_provenance" in identity:
        _provenance(identity["input_provenance"])
    path = _root(root); names = _names(pair, history); _lineage(identity["lineage"])
    if (identity.get("root") != str(path) or identity.get("version") != VERSION
            or identity.get("schema_version") != 1 or identity.get("timeframe") != "1h"
            or identity.get("engine_version") != "2026.9"
            or identity.get("timerange") != history.IS_RANGE or job.get("pair") != pair
            or job.get("stage") != "IS" or job.get("timerange") != history.IS_RANGE):
        raise ValueError("pair_context_job_scope")
    relative = "data/pair_contexts/" + context_id + "/" + pair.split("/")[0]
    if manifest.get("relative") != relative:
        raise ValueError("pair_context_relative_path")
    expected = {"config.json", "rules.json"} | {"futures/" + name for name in names.values()}
    if type(files) is not dict or set(files) != expected:
        raise ValueError("pair_context_file_set")
    cfg, rules = _json(files["config.json"]), _json(files["rules.json"])
    if (type(cfg.get("exchange")) is not dict
            or _sha(files["config.json"]) != manifest.get("config_sha256")
            or _sha(files["rules.json"]) != identity.get("rules_file_sha256")
            or _sha(rules) != manifest.get("evaluation_sha256")
            or cfg.get("datadir") != str(path.joinpath(*relative.split("/")))
            or cfg.get("exchange", {}).get("pair_whitelist") != [pair]
            or cfg.get("timeframe") != "1h" or cfg.get("trading_mode") != "futures"
            or cfg.get("margin_mode", "isolated") != "isolated"):
        raise ValueError("pair_context_frozen_basis_changed")
    history.validate_data_binding(identity["data_binding"], pair)
    if type(identity.get("files")) is not dict or set(identity["files"]) != set(names.values()):
        raise ValueError("pair_context_data_pins")
    data = {}
    for kind, name in names.items():
        raw, pin = files["futures/" + name], identity["files"][name]
        if (type(raw) is not bytes or not 0 < len(raw) <= DATA_FILE_LIMIT
                or pin != {"bytes": len(raw), "sha256": _sha(raw)}
                or pin["sha256"] != identity["data_binding"][kind]["interval_sha256"]):
            raise ValueError("pair_context_frozen_data_changed")
        data[name] = pin["sha256"]
    return {"config_path": str(path.joinpath(*relative.split("/"), "config.json")),
            "config": cfg, "rules": rules, "data_sha256": data, "input_version": None,
            "pair": pair, "pair_context_id": context_id,
            "pair_context_manifest_sha256": _sha(manifest_raw), "manifest": manifest}


def candidate_binding(spec, context, strategy_raw, *, supply, history):
    """Return pair-aware hashes for the original intent; never render or rewrite.

    The original selector/source pin and native seen-set remain caller-owned.
    candidate_identity_key deliberately excludes context, alias and plan IDs:
    a repack, new selector or different data path cannot make an old mechanism
    newly untried. Caller must use this key against its full original seen set.
    """
    if (type(spec) is not dict or spec.get("pair") != context.get("pair")
            or spec.get("stage") != "IS" or spec.get("timerange") != history.IS_RANGE
            or spec.get("family") not in history.FAMILIES
            or any(spec.get(k) for k in ("historical_version", "input_version"))
            or type(strategy_raw) is not bytes or not 0 < len(strategy_raw) <= META_LIMIT
            or _sha(strategy_raw) != spec.get("source_sha256")):
        raise ValueError("pair_context_frozen_candidate")
    text = strategy_raw.decode("utf-8")
    mechanism = history.mechanism_semantic_hash(text)
    if mechanism != spec.get("mechanism_semantic_sha256"):
        raise ValueError("pair_context_mechanism_changed")
    rules = context["rules"]
    binding = {"strategy_semantic_sha256": supply.semantic_hash(text), "stage": "IS",
               "timerange": history.IS_RANGE, "pair": context["pair"],
               "pair_context_id": context["pair_context_id"], "data_sha256": deepcopy(context["data_sha256"]),
               "costs": deepcopy(rules["costs"]), "evaluation": deepcopy(rules["keep_rules"]),
               "engine": rules["engine"]["version_expected"], "family": spec["family"]}
    job_fields = {k: context[k] for k in ("pair", "pair_context_id", "pair_context_manifest_sha256")}
    job_fields.update(strategy_sha256=_sha(strategy_raw), data_sha256=deepcopy(context["data_sha256"]),
                      config_sha256=context["manifest"]["config_sha256"], evaluation_sha256=_sha(rules))
    return {"candidate_hash": supply.digest(binding), "binding": binding, "job_fields": job_fields,
            "candidate_identity_key": history.candidate_identity_key(context["pair"], mechanism)}
