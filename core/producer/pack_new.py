"""Immutable TEST packaging and independent bounded outbox delivery (contract v1)."""
import argparse
from contextlib import ExitStack
import io
import json
import os
from pathlib import Path
import re
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone, timedelta
import contract_v1 as C
import supply_core as S

ROOT = Path(os.environ.get('QF_THIN_ROOT','/qf/runtime'))
FILES = ("strategy.py", "params.json", "config_fragment.json", "evidence.json")
ERROR_BODY_LIMIT = 4096
ERROR_HISTORY_LIMIT = 64
RECOVERY_HISTORY_LIMIT = 8
# Exact server literals only. Never store a reflected detail, URL, header or body.
ERROR_REASONS = frozenset("""
illegal_unicode json_depth unsafe_integer ascii_object_keys_required unsupported_json_value
duplicate_key float_or_constant_forbidden json_bytes_or_limit invalid_json signed_object_required
public_key_format signature_format signature_invalid utc_z_required invalid_utc
manifest_object_required manifest_schema manifest_identity manifest_class_or_test
manifest_expired_or_future manifest_file_set manifest_file_entry manifest_file_hash manifest_file_size
duplicate_data_key nonfinite_data_number invalid_data_json upload_limit zip_fixed_file_set
zip_expanded_limit zip_entry_boundary zip_invalid file_bytes_or_hash strategy_size
config_allowlist config_market_mode config_leverage config_timeframe config_pairs
evidence_required_fields test_must_be_true freqtrade_version_not_accepted evidence_trade_count
params_object producer_not_registered intake_capacity_reached https_required
content_encoding_not_supported request_byte_limit application_zip_required
ed25519_dependency_unavailable retention_ledger_inconsistent retention_database_path_unknown
retention_recovery_unknown_entry retention_backup_size retention_backup_missing retention_backup_hash
retention_path_or_symlink retention_path_unavailable retention_path_owner_or_mode
research_result_schema research_result_identity research_result_fields research_result_hash
research_result_decision_or_reference research_result_time_order research_result_body_hash
research_result_aware_now research_result_nonce_replay research_result_receipt_integrity
research_result_transport_time_window research_result_capacity_reached
intake_capacity_protected_set_full retention_selection_writer_inventory_required
retention_selection_writer_inventory_changed retention_selection_writer_inventory_unknown
retention_selection_writer_source_changed retention_consumer_unreadable retention_selection_changed
retention_backup_extra_pending retention_backup_conflict retention_consumer_directory_reference
retention_consumer_schema_unknown retention_consumer_reference retention_consumer_inventory_required
retention_selection_inventory_required retention_selection_schema_unknown retention_inventory_bound
research_result_storage_unknown research_result_storage_schema_unknown research_result_storage_integrity
""".split())
CAPACITY_REASONS = frozenset(("intake_capacity_reached", "research_result_capacity_reached",
                              "intake_capacity_protected_set_full"))
# These fixed server-side state failures do not make the signed package invalid.
# Retry with the existing bounded backoff; no automatic ledger repair or reset.
SERVER_STATE_REASONS = frozenset(("retention_selection_writer_inventory_required",
    "retention_selection_writer_inventory_changed", "retention_selection_writer_inventory_unknown",
    "retention_selection_writer_source_changed", "retention_consumer_unreadable",
    "retention_selection_changed", "research_result_transport_time_window",
    "retention_ledger_inconsistent", "retention_database_path_unknown",
    "retention_recovery_unknown_entry", "retention_backup_size", "retention_backup_missing",
    "retention_backup_hash", "retention_backup_extra_pending", "retention_backup_conflict",
    "retention_path_or_symlink", "retention_path_unavailable", "retention_path_owner_or_mode",
    "retention_consumer_directory_reference", "retention_consumer_schema_unknown",
    "retention_consumer_reference", "retention_consumer_inventory_required",
    "retention_selection_inventory_required", "retention_selection_schema_unknown",
    "retention_inventory_bound", "research_result_storage_unknown",
    "research_result_storage_schema_unknown", "research_result_storage_integrity"))


def _unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate_key")
        value[key] = item
    return value


def safe_upload_error(exc):
    """Bounded diagnostics, not a copy of an untrusted response or exception."""
    if not isinstance(exc, urllib.error.HTTPError):
        kind = type(exc).__name__
        reason, category = "UNKNOWN_EXCEPTION", "TRANSPORT_OR_RECEIPT"
        if kind in ("TimeoutError", "URLError", "ConnectionError", "ConnectionResetError", "OSError"):
            reason = kind
        elif isinstance(exc, ValueError) and str(exc) in ("receipt_size", "receipt_schema", "receipt_identity"):
            reason = str(exc)
            category = "RECEIPT_INVALID"
        elif isinstance(exc, json.JSONDecodeError):
            reason, category = "invalid_receipt_json", "RECEIPT_INVALID"
        return {"http_status": 0, "reason": reason, "category": category,
                "body_bytes_read": 0, "body_truncated": False}
    code = exc.code if type(exc.code) is int and 100 <= exc.code <= 599 else 0
    raw, reason, truncated = b"", "UNKNOWN", False
    try:
        raw = exc.read(ERROR_BODY_LIMIT + 1)
        truncated = len(raw) > ERROR_BODY_LIMIT
        if not truncated:
            obj = json.loads(raw, object_pairs_hook=_unique_pairs)
            if type(obj) is dict and set(obj) == {"detail"} and type(obj["detail"]) is str and obj["detail"] in ERROR_REASONS:
                reason = obj["detail"]
    except Exception:
        pass  # No exception text or response bytes escape this boundary.
    finally:
        try:
            exc.close()
        except Exception:
            pass
    if code == 422 and reason in CAPACITY_REASONS:
        category = "CAPACITY"
    elif code == 422 and reason in SERVER_STATE_REASONS:
        category = "SERVER_STATE_WAIT"
    elif code in (408, 425, 429) or code >= 500:
        category = "TRANSIENT_HTTP"
    elif code in (401, 403):
        category = "AUTH"
    elif 400 <= code < 500:
        category = "CONTRACT_OR_REQUEST"
    else:
        category = "HTTP_UNKNOWN"
    return {"http_status": code, "reason": reason, "category": category,
            "body_bytes_read": min(len(raw), ERROR_BODY_LIMIT + 1), "body_truncated": truncated}


def _preserve_outbox(path):
    """Local recovery original only; never uploaded or printed."""
    raw = path.read_bytes()
    identity = S.digest(raw)
    name = path.stem + "." + identity + ".json"
    recovery = path.parent / "recovery"
    if recovery.is_symlink() or recovery.resolve().parent != path.parent.resolve():
        raise ValueError("recovery_backup_path")
    S.exclusive(recovery / name, raw)
    return {"sha256": identity, "filename": name}


def _archive_identity(root, row):
    archive = Path(row["zip"])
    if (archive.is_symlink() or archive.parent.resolve() != (root / "packages").resolve()
            or archive.name != row["package_id"] + ".zip" or not archive.is_file()
            or S.file_hash(archive) != row["archive_sha256"]):
        raise ValueError("outbox_archive_identity")
    if archive.stat().st_size > 4_000_000:
        raise ValueError("outbox_archive_size")
    return archive


def requeue_one(root, package_id, *, expected_outbox_sha256, expected_archive_sha256,
                expected_manifest_sha256, expected_attempts, evidence_sha256, mode):
    """Local authorized maintenance only: one exact item, no wildcard or HTTP entry.

    The evidence hash references Main's reviewed receipt; a hash is not authority.
    Legacy unknown 422 permits one diagnostic attempt, never a bulk retry reset.
    """
    root = Path(root)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,179}", package_id):
        raise ValueError("recovery_package_id")
    hashes = (expected_outbox_sha256, expected_archive_sha256, expected_manifest_sha256, evidence_sha256)
    if any(type(v) is not str or not re.fullmatch(r"[0-9a-f]{64}", v) for v in hashes):
        raise ValueError("recovery_hash")
    if type(expected_attempts) is not int or expected_attempts < 0 or mode not in ("capacity_released", "diagnose_legacy_422"):
        raise ValueError("recovery_request")
    path = root / "outbox" / (package_id + ".queued")
    rid = S.digest({"outbox": expected_outbox_sha256, "archive": expected_archive_sha256,
                    "manifest": expected_manifest_sha256, "mode": mode, "evidence": evidence_sha256})
    with S.lock(root / "state/.core-upload.lock", wait=False):
        row = S.load(path)
        if not row or row.get("schema_version") != 1 or row.get("package_id") != package_id:
            raise ValueError("recovery_outbox_identity")
        if row.get("archive_sha256") != expected_archive_sha256 or row.get("manifest_sha256") != expected_manifest_sha256:
            raise ValueError("recovery_package_identity")
        archive = _archive_identity(root, row)
        with zipfile.ZipFile(archive) as z:
            if sorted(z.namelist()) != sorted(FILES + ("manifest.json",)) or z.getinfo("manifest.json").file_size > 50000:
                raise ValueError("recovery_archive_members")
            manifest = json.loads(z.read("manifest.json"), object_pairs_hook=_unique_pairs)
        unsigned = {k: v for k, v in manifest.items() if k != "signature"}
        if S.digest(C.canonical_bytes(unsigned)) != expected_manifest_sha256:
            raise ValueError("recovery_manifest_identity")
        history = row.get("recovery_history", [])
        if any(x.get("recovery_id") == rid for x in history):
            return {"state": row["status"], "recovery_id": rid, "duplicate": True}
        if S.file_hash(path) != expected_outbox_sha256 or row.get("attempts") != expected_attempts or row.get("status") != "NEEDS_REPAIR":
            raise ValueError("recovery_compare_and_swap")
        if len(history) >= RECOVERY_HISTORY_LIMIT:
            raise ValueError("recovery_history_bound")
        if mode == "capacity_released":
            detail = row.get("last_error_detail", {})
            if detail.get("http_status") != 422 or detail.get("reason") not in CAPACITY_REASONS:
                raise ValueError("recovery_capacity_not_proven")
        elif (row.get("last_error") != "422" or row.get("error_history")
              or any(x.get("mode") == mode for x in history)):
            raise ValueError("recovery_legacy_probe_not_eligible")
        backup = _preserve_outbox(path)
        entry = {"recovery_id": rid, "mode": mode, "evidence_sha256": evidence_sha256,
                 "at": S.now(), "attempts_before": expected_attempts, "original": backup}
        row["recovery_history"] = history + [entry]
        row.update(status="RETRY", next_attempt_epoch=0)
        if mode == "diagnose_legacy_422":
            row["recovery_probe"] = rid
        S.atomic(path, row)
        return {"state": "RETRY", "recovery_id": rid, "duplicate": False}


def _record_upload_error(row, exc, attempt, probe):
    detail = safe_upload_error(exc)
    fault = "%s:%s:%s" % (detail["http_status"], detail["category"], detail["reason"])
    repeats = row.get("same_error_count", 0) + 1 if row.get("last_error") == fault else 1
    history = row.setdefault("error_history", [])
    entry = next((x for x in history if x["signature"] == fault), None)
    at = S.now()
    if entry is None:
        entry = {"signature": fault, "first_attempt": attempt, "first_at": at, "count": 0}
        history.append(entry)
    entry.update(last_attempt=attempt, last_at=at, count=entry["count"] + 1, detail=detail)
    permanent = detail["category"] in ("AUTH", "CONTRACT_OR_REQUEST", "RECEIPT_INVALID")
    row.update(status="NEEDS_REPAIR" if probe or (permanent and repeats >= 2) else "RETRY",
               last_error=fault, last_error_detail=detail, same_error_count=repeats, attempts=attempt,
               next_attempt_epoch=int(time.time() + min(3600, 60 * 2 ** min(attempt - 1, 6))))


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def _native_h9(result):
    if type(result)is not dict:raise ValueError('research_result_document_required')
    return any(k in result for k in ('native_h9_profile','native_h9_version','native_h9_result_sha256'))


def _native_configured(result):
    return (any(k in result for k in ('configured_test_profile','configured_result_sha256'))
            or result.get('research_purpose') == 'DEVELOPMENT_ONLY'
               and 'research_config_sha256' in result)


def _native_view(root,result,item,param):
    if _native_configured(result):
        from analysis_gate_v1 import configured_packaging_view
        view,_=configured_packaging_view(root,result)
        if view['item']!=item or view['param_id']!=param:
            raise ValueError('configured_TEST_package_identity')
        return view
    return _native_h9_view(root,result,item,param)


def _native_result_sha(result):
    return result['configured_result_sha256']if _native_configured(result)else result['native_h9_result_sha256']


def _native_outbox_metadata(root,result):
    if _native_configured(result):
        path='freeze/native_plans/'+result['local_plan_id']+'.json'
        value = {'kind':'NATIVE_CONFIGURED_FULL_TEST_PACKAGE',
            'configured_test_profile':result['configured_test_profile'],
            'configured_result_sha256':result['configured_result_sha256'],
            'configured_plan_ref':{'path':path,'sha256':S.file_hash(Path(root)/path)}}
        if result.get('configured_package_selection_ref'):
            value['configured_package_selection_ref'] = result['configured_package_selection_ref']
        return value
    return {'kind':'NATIVE_H9_FULL_TEST_PACKAGE','native_h9_version':result['native_h9_version'],
        'native_h9_result_sha256':result['native_h9_result_sha256']}


def _native_h9_view(root, supplied, item, param):
    """Derive legacy presentation fields without rewriting a Native original."""
    import copy
    from producer import runtime_context_v1 as R
    path=R.C._safe(root,'items/'+item+'/result.json')
    if path.is_symlink()or not path.is_file()or not 0<path.stat().st_size<=S.MAX_STATE:
        raise ValueError('native_h9_immutable_complete_original_required')
    raw=path.read_bytes()
    original=json.loads(raw)
    additions={'main','cost2x','walk_forward','fees','generated_at_utc','native_h9_result_sha256'}
    if (not 0<len(raw)<=S.MAX_STATE or type(original)is not dict
            or original.get('native_h9_profile')!=R.NATIVE_H9_PROFILE or param not in ('P1','BO1','MR1')
            or original.get('item')!=item or original.get('param_id')!=param
            or original.get('research_status')!='LOCAL_UNSIGNED_COMPLETE'
            or additions&set(original)):
        raise ValueError('native_h9_immutable_complete_original_required')
    plan=R.native_h9_context(root,original['native_h9_version'])['native_h9_plan']
    from analysis_gate_v1 import native_h9_arm_fields
    markers=native_h9_arm_fields(param)
    reserved={'native_h9_arm','analysis_config_policy','param_id','strategy_class'}
    identity=plan.get('identity',{})
    if (plan.get('param_id','P1')!=param
            or (param!='P1' and any(identity.get(k)!=v for k,v in markers.items()))
            or (param=='P1' and any(k in identity for k in reserved))
            or original.get('strategy_class')!='QFThin'+param):
        raise ValueError('native_h9_frozen_parameter_identity')
    runs=original.get('runs')
    if type(runs)is not list or [r.get('tag')for r in runs]!=['main','cost2x','wf1','wf2','wf3','wf4','wf5']:
        raise ValueError('native_h9_seven_backtests_required')
    def stage(row):
        value=copy.deepcopy(row['core_result'])
        value.update(metrics=copy.deepcopy(row['metrics']),timerange=row['interval'])
        return value
    cfg=S.load(root/'items'/item/'execution/config.json')
    doubled=S.load(root/'items'/item/'execution/config_cost2x.json')
    view=copy.deepcopy(original)
    view.update(research_status='COMPLETE',native_h9_result_sha256=S.digest(raw),
        main=stage(runs[0]),cost2x=stage(runs[1]),walk_forward=[stage(r)for r in runs[2:]],
        fees={'declared':cfg['fee'],'doubled':doubled['fee']},generated_at_utc=original['generated_at'])
    if S.canonical(supplied)not in(S.canonical(original),S.canonical(view)):
        raise ValueError('native_h9_package_view_changed')
    return view


def _package_context(root,result):
    if _native_configured(result):
        from analysis_gate_v1 import configured_packaging_view
        return configured_packaging_view(root,result)[1]
    if _native_h9(result):
        from producer import runtime_context_v1 as R
        return R.native_h9_context(root,result['native_h9_version'])
    import input_versions as I
    import cost_application_runtime_v1 as Cost
    bound=result.get('input_binding',{})
    return I.resolve(root,{'input_version':bound.get('input_version'),
        'historical_version':bound.get('historical_version'),'candidate_hash':result.get('candidate_hash'),
        'timerange':result['timerange'],**_pair_ref(result),**Cost.result_context(result)})


def validate_result(result, item, param):
    if result.get("research_status") != "COMPLETE":
        raise ValueError("research_not_complete")
    if result.get("item") != item or result.get("param_id") != param:
        raise ValueError("result_identity")
    stages = [result.get("main", {}), result.get("cost2x", {})] + result.get("walk_forward", [])
    expected = 7 if (_native_h9(result) or _native_configured(result) or result.get("history_protocol") == "R41-history-v1" and result.get("historical_version")) else 4
    if len(stages) != expected or any(r.get("exit_code") != 0 or r.get("timed_out") or r.get("resource_stop") for r in stages):
        raise ValueError("research_incomplete_or_failed")
    if result.get("strategy_class") != "QFThin" + param:
        raise ValueError("strategy_identity")


def _pair_ref(result):
    """Carry an explicit new context through both original packaging reads."""
    bound = result.get("input_binding", {})
    keys = ("pair", "pair_context_id", "pair_context_manifest_sha256")
    if not any(k in bound or k in result for k in keys[1:]):
        return {}
    if any(k not in bound or (k in result and result[k] != bound[k]) for k in keys):
        raise ValueError("result_pair_context_binding")
    return {**{k:bound[k] for k in keys}, "stage":result["stage"]}


def build_files(root, result, param):
    if _native_h9(result)or _native_configured(result):result=_native_view(root,result,result['item'],param)
    from analysis_gate_v1 import require_pass
    analysis = require_pass(root, result)
    import input_versions as I
    context = _package_context(root,result)
    rules, cfg = context["rules"], context["config"]
    data = result.get("input_binding", {}).get("data_sha256")
    if data != context["data_sha256"]:
        raise ValueError("research_data_changed_since_execution")
    if not data:
        raise ValueError("result_input_binding_missing")
    strategy = (context['native_configured_plan']['strategy_source'].encode()if _native_configured(result)
                else context['native_h9_plan']['strategy_source'].encode()if _native_h9(result)
                else(root / ("strategies/qfthin_%s.py" % param.lower())).read_bytes())
    if S.digest(strategy) != result["input_binding"].get("strategy_sha256"):
        raise ValueError("strategy_changed_since_research")
    metric = result["main"].get("metrics", {})
    e = {"data_interval": result["timerange"], "data_sha256": S.digest(data),
         "freqtrade_version": result.get("engine_version", "UNKNOWN"),
         "fee_basis": {"declared": result["fees"]["declared"], "doubled": result["fees"]["doubled"]},
         "funding_basis": {"declared": rules["costs"].get("funding_rate", "UNKNOWN"), "verified_application": "UNKNOWN"},
         "trade_count": metric.get("trades", "UNKNOWN"), "profit": metric.get("Absolute profit", "UNKNOWN"),
         "max_drawdown": metric.get("Absolute drawdown", "UNKNOWN"),
         "walk_forward": [{"timerange": x["timerange"], "metrics": x.get("metrics", {}), "exit_code": x["exit_code"]} for x in result["walk_forward"]],
         "double_cost": result["cost2x"].get("metrics", {}), "lookahead": analysis["lookahead"], "recursive": analysis["recursive"],
         "decision": "TEST", "generated_at": result["generated_at_utc"],
         "research_result_sha256": S.file_hash(root / "items" / result["item"] / "result.json"),
         "candidate_hash": result.get("candidate_hash", "UNKNOWN"),
         "qualification": "NOT_EVALUATED_COMPLETE_ORIGINAL_QUALIFICATION" if result.get("historical_version") else "NOT_QUALIFIED_TWO_FOLDS_ONLY", "source_frozen_parameters": True}
    if _native_h9(result):
        e.update(data_sha256=data,qualification='NOT_FORMALLY_EVALUATED_DEVELOPMENT_TEST',
            native_h9_version=result['native_h9_version'],native_h9_result_sha256=result['native_h9_result_sha256'],
            first_discovery_countable=False,global_total_trials='UNKNOWN_NOT_RESET',
            economic_evidence=result['economic_evidence'],formal_qualification='NOT_EVALUATED')
        if result.get('configured_package_selection_ref'):
            e['TEST_queue_selection'] = result['configured_package_selection_ref']
    if _native_configured(result):
        e.update(data_sha256=data,qualification='NOT_FORMALLY_EVALUATED_DEVELOPMENT_TEST',
            configured_test_profile=result['configured_test_profile'],
            configured_result_sha256=result['configured_result_sha256'],
            research_question_sha256=result['research_question_sha256'],
            first_discovery_countable=False,global_total_trials='UNKNOWN_NOT_RESET',
            economic_evidence=result['economic_evidence'],formal_qualification='NOT_EVALUATED')
    if context["input_version"]:
        e["input_version"] = context["input_version"]
    if context.get("pair_context_id"):
        e.update({key: context[key] for key in ("pair", "pair_context_id", "pair_context_manifest_sha256")})
    if context.get("historical_version"):
        e["historical_version"] = context["historical_version"]
        e["new_forward_evidence"] = False
    # The complete strategy source freezes each family's actual parameters. Never label MR/BO as EMA.
    config = {"pairs": cfg["exchange"]["pair_whitelist"], "timeframe": cfg.get("timeframe", "1h"),
              "trading_mode": "futures", "margin_mode": "isolated", "leverage_max": "EXCHANGE"}
    return {"strategy.py": strategy, "params.json": encode({}),
            "config_fragment.json": encode(config), "evidence.json": encode(e)}


def _shadow_signing_record(path):
    record = S.load(path)
    if (type(record) is not dict or set(record) != {'unsigned_manifest', 'shadow_arm'}
            or type(record['unsigned_manifest']) is not dict
            or record['shadow_arm'] is not None and type(record['shadow_arm']) is not dict):
        raise ValueError('frozen_shadow_signing_record')
    S.sync_file(path, S.canonical(record))
    return record


def _prepare_shadow_signing(path, proposed, deadline, provider, before_sign=None):
    if path.exists():
        record = _shadow_signing_record(path)
        candidate = record['unsigned_manifest']
        generated = datetime.fromisoformat(candidate['generated_at'].replace('Z', '+00:00'))
        if generated.tzinfo is None or generated > datetime.now(timezone.utc):
            raise ValueError('frozen_shadow_manifest_changed')
        expires = generated + timedelta(days=30)
        if deadline is not None:
            expires = min(expires, deadline)
        if candidate != dict(proposed, generated_at=C.rfc3339_z(generated),
                             expires_at=C.rfc3339_z(expires)):
            raise ValueError('frozen_shadow_manifest_changed')
    else:
        candidate = proposed
        record = {'unsigned_manifest': candidate, 'shadow_arm': None}
        S.exclusive(path, S.canonical(record))
    # Without a signed package a previously persisted arm may already have reached the key.
    # Only the caller that writes the arm can prove a later pre-sign refusal made no key call.
    if before_sign is not None and record['shadow_arm'] is not None:
        raise ValueError('return_prepare_original_delivery_inspect')
    expires_at = datetime.fromisoformat(candidate['expires_at'].replace('Z', '+00:00'))
    if datetime.now(timezone.utc) >= expires_at:
        raise ValueError('frozen_checkpoint_expired_before_sign')
    raw = C.canonical_bytes(candidate)
    # The provider checks a running keyless original for these exact bytes.
    # It may durably arrange the arm and return None while it is starting.
    arm = provider(raw, S.digest(raw))
    if arm is None:
        return candidate, None
    if type(arm) is not dict or not arm or record['shadow_arm'] not in (None, arm):
        raise ValueError('frozen_shadow_arm_changed')

    def check_at_signing_time():
        when = datetime.now(timezone.utc)
        if when >= expires_at:
            raise ValueError('frozen_checkpoint_expired_before_sign')
        if before_sign is not None:
            before_sign(when)

    if before_sign is not None:
        check_at_signing_time()  # The evidence write and final Root read can cross either clock.
    if record['shadow_arm'] is None:
        armed = S.canonical(dict(record, shadow_arm=arm))
        S.atomic_bytes(path, armed)
    try:
        check_at_signing_time()  # Recheck after fsync, immediately before returning to the key call.
    except ValueError:
        if before_sign is not None:
            # This invocation still holds the pack lock and has never entered signer.sign.
            # An interrupted key call, an unknown write, or an earlier arm cannot take this path.
            S.sync_file(path, armed)
            S.atomic_bytes(path, S.canonical(record))
        raise
    return candidate, arm


def publish_frozen(root, package_id, *, producer_id, package_version, strategy_class,
                   files, signer, outbox_metadata=None, prepare=None,
                   before_outbox=None, recorded=None, legacy=False, not_after=None,
                   shadow_provider=None, require_prospective=False, recover_only=False, before_sign=None, report_expired_recovery=False):
    """Publish four frozen files through the original pack/capacity transaction.

    No research qualification or transport occurs here. Callbacks keep the old
    cost/light decision, replay and research accounting under the same pack lock.
    A prospective shadow provider receives a durable unsigned manifest and
    must return promptly. A signed recovery only reads the original arm.
    Only the old package caller uses legacy disk-key/unchecked-source recovery.
    All other callers require their original registered RAM signer and files.
    """
    root=Path(root)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,179}',package_id):
        raise ValueError('frozen_package_id')
    if require_prospective and (legacy or not callable(shadow_provider)):
        raise ValueError('frozen_prospective_provider_required')
    if not legacy:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        if (not isinstance(signer,Ed25519PrivateKey)
                or C.public_key_hex(signer.public_key())!=S.load(root/'handoff/HANDOFF.json').get('public_key')):
            raise ValueError('native_h9_RAM_registered_signer_required')
    pdir=root/'packages'/package_id;outpath=root/'outbox'/(package_id+'.queued')
    shadow_path=root/'freeze'/'forward_signing'/(package_id+'.json')
    with S.lock(root/'state/.core-pack.lock'):
        if any(p.is_symlink()for p in(pdir.parent,pdir,outpath.parent,outpath,pdir.with_suffix('.zip'))):
            raise ValueError('existing_package_changed')
        if not pdir.exists() and (outpath.exists() or pdir.with_suffix('.zip').exists()):
            raise ValueError('existing_package_original_requires_reconciliation')
        if recover_only and not pdir.exists():
            raise ValueError('signed_package_original_missing')
        if require_prospective and pdir.exists() and not shadow_path.exists():
            raise ValueError('existing_package_has_no_prospective_paper_arm')
        if shadow_provider is not None or os.path.lexists(shadow_path):
            if (legacy or before_outbox is None
                    or not callable(shadow_provider) and (shadow_provider is not None or not pdir.exists())
                    or any(p.is_symlink() for p in (shadow_path, shadow_path.parent, shadow_path.parent.parent))):
                raise ValueError('frozen_shadow_signing_context')
        if prepare is not None:
            handled,value=prepare(pdir,outpath)
            if handled:return value
        with ExitStack() as capacity_lock:
            import result_delivery as D
            capacity=False;prepared_archive=None
            if not pdir.exists():
                capacity=D._capacity(root)
                if capacity is not False:
                    capacity_lock.enter_context(S.lock(root/'state/.core-result-queue.lock'))
                    D._budget(root,capacity)
            payload=files() if callable(files) and (not pdir.exists() or not legacy) else files
            if not pdir.exists() or not legacy:
                if (type(payload)is not dict or set(payload)!=set(FILES)
                        or any(type(v)is not bytes or not 0<len(v)<=1_000_000 for v in payload.values())):
                    raise ValueError('package_file_size')
            frozen={};shadow_arm=None
            if pdir.exists():
                manifest=S.load(pdir/'manifest.json')
                manifest_raw=(pdir/'manifest.json').read_bytes()
                if json.loads(manifest_raw)!=manifest:raise ValueError('existing_package_changed')
                for name in FILES:
                    raw=(pdir/name).read_bytes();frozen[name]=raw
                    if manifest['files'][name]!={'bytes':len(raw),'sha256':S.digest(raw)}:
                        raise ValueError('existing_package_changed')
                if not legacy and (manifest.get('producer_id')!=producer_id or manifest.get('test')is not True
                        or manifest.get('package_version')!=package_version
                        or manifest.get('strategy_class')!=strategy_class
                        or any((pdir/name).read_bytes()!=raw for name,raw in payload.items())
                        or not C.verify_hex(signer.public_key(),manifest.get('signature'),
                            C.canonical_bytes({k:v for k,v in manifest.items()if k!='signature'}))):
                    raise ValueError('native_h9_existing_package_inspect_required')
                if shadow_path.exists():
                    record = _shadow_signing_record(shadow_path)
                    shadow_arm = record['shadow_arm']
                    if (not shadow_arm or record['unsigned_manifest'] !=
                            {k: v for k, v in manifest.items() if k != 'signature'}):
                        raise ValueError('frozen_shadow_signed_recovery_changed')
            else:
                if signer is None:
                    from cryptography.hazmat.primitives import serialization
                    signer=serialization.load_pem_private_key((root/'handoff/keys/producer_ed25519.pem').read_bytes(),password=None)
                generated=datetime.now(timezone.utc)
                expires=generated+timedelta(days=30)
                deadline=None
                if not_after is not None:
                    deadline=datetime.fromisoformat(not_after.replace('Z','+00:00'))
                    if deadline.tzinfo is None or deadline<=generated:
                        raise ValueError('frozen_checkpoint_expired_before_sign')
                    expires=min(expires,deadline)
                manifest={'schema_version':1,'producer_id':producer_id,'package_version':package_version,
                    'test':True,'strategy_class':strategy_class,'generated_at':C.rfc3339_z(generated),
                    'expires_at':C.rfc3339_z(expires),
                    'files':{name:{'bytes':len(raw),'sha256':S.digest(raw)}for name,raw in payload.items()}}
                if shadow_provider is not None:
                    manifest,shadow_arm=_prepare_shadow_signing(shadow_path,manifest,deadline,shadow_provider,before_sign)
                    if shadow_arm is None:
                        return {'status':'WAIT_SHADOW','package_id':package_id}
                elif before_sign is not None:
                    before_sign(datetime.now(timezone.utc))
                manifest['signature']=signer.sign(C.canonical_bytes(manifest)).hex()
                if capacity is not False:
                    memory=io.BytesIO()
                    with zipfile.ZipFile(memory,'w',zipfile.ZIP_DEFLATED)as z:
                        for name in FILES+('manifest.json',):
                            info=zipfile.ZipInfo(name,(2026,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
                            z.writestr(info,encode(manifest)if name=='manifest.json'else payload[name])
                    prepared_archive=memory.getvalue()
                    D._budget(root,capacity,add_bytes=sum(map(len,payload.values()))+
                        len(encode(manifest))+len(prepared_archive)+S.MAX_STATE)
                pdir.parent.mkdir(parents=True,exist_ok=True)
                stage=Path(tempfile.mkdtemp(prefix=package_id+'.',dir=pdir.parent))
                for name,raw in payload.items():(stage/name).write_bytes(raw)
                manifest_raw=encode(manifest)
                (stage/'manifest.json').write_bytes(manifest_raw)
                os.rename(stage,pdir)
                frozen=dict(payload)
            # Re-establish durability on recovery too; never queue visible-only bytes.
            frozen['manifest.json']=manifest_raw
            for name,raw in frozen.items():S.sync_file(pdir/name,raw)
            mh=S.digest(C.canonical_bytes({k:v for k,v in manifest.items()if k!='signature'}))
            archive=pdir.with_suffix('.zip')
            if not archive.exists():
                tmp=archive.with_suffix('.zip.part')
                if prepared_archive is not None:tmp.write_bytes(prepared_archive)
                else:
                    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED)as z:
                        for name in FILES+('manifest.json',):
                            info=zipfile.ZipInfo(name,(2026,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
                            z.writestr(info,(pdir/name).read_bytes())
                os.replace(tmp,archive)
            with zipfile.ZipFile(archive)as z:
                if sorted(z.namelist())!=sorted(FILES+('manifest.json',)):
                    raise ValueError('existing_archive_members')
                if any(z.read(name)!=(pdir/name).read_bytes()for name in FILES+('manifest.json',)):
                    raise ValueError('existing_archive_changed')
            S.sync_file(archive)
            expired = (report_expired_recovery and recover_only
                       and datetime.now(timezone.utc) >= datetime.fromisoformat(manifest['expires_at'].replace('Z','+00:00')))
            if expired and not require_prospective and not outpath.exists():
                return {'status':'SIGNED_EXPIRED_NOT_QUEUED','package_id':package_id}
            if before_outbox is not None:
                if shadow_arm is None:before_outbox(pdir,manifest,mh)
                else:before_outbox(pdir,manifest,mh,shadow_arm=shadow_arm)
            metadata=outbox_metadata()if callable(outbox_metadata)else dict(outbox_metadata or {})
            identity={'schema_version':1,'package_id':package_id,'zip':str(archive),
                'archive_sha256':S.file_hash(archive),'manifest_sha256':mh}
            if set(metadata)&(set(identity)|{'status','attempts','next_attempt_epoch','created_at'}):
                raise ValueError('frozen_outbox_metadata_reserved')
            identity.update(metadata)
            if not outpath.exists():
                row=dict(identity,status='QUEUED',attempts=0,next_attempt_epoch=0,created_at=S.now())
                if expired:
                    # A recovered signature alone cannot prove the Hub never received it.
                    row.update(status='UNKNOWN',native_package_state='UNKNOWN_HOLD_RECEIPT_LOOKUP')
                S.atomic(outpath,row)
            row=S.load(outpath)
            if any(row.get(k)!=v for k,v in identity.items()):
                raise ValueError('native_h9_original_outbox_inspect_required')
            S.sync_file(outpath)
            if recorded is not None:recorded(row,pdir)
            result = S.load(outpath)
            return dict(result, signed_expired=True) if expired else result


DEVELOPMENT_SAMPLE_KIND = 'NATIVE_DEVELOPMENT_MINIMUM_PACKAGE'
DEVELOPMENT_QUALIFICATION = 'FROZEN_DEVELOPMENT_MINIMUM_V1'


def _development_inputs(root, request_sha256):
    """Open the configuration-pinned, content-addressed originals for one sample."""
    from continuing_plan import _safe
    from decimal import Decimal, localcontext

    def original(pin, suffix, maximum):
        if type(pin) is not str or re.fullmatch('[0-9a-f]{64}', pin) is None:
            raise ValueError('development_original_identity')
        path = _safe(root, f'freeze/development/{pin}.{suffix}')
        if not path.is_file():
            raise ValueError('development_original_missing')
        with path.open('rb') as handle:
            raw = handle.read(maximum + 1)
        if not raw or len(raw) > maximum or S.digest(raw) != pin:
            raise ValueError('development_original_changed')
        return raw

    def document(pin, suffix='json'):
        value = json.loads(original(pin, suffix, 50_000), object_pairs_hook=_unique_pairs)
        if type(value) is not dict:
            raise ValueError('development_original_shape')
        return value

    request = document(request_sha256)
    if (set(request) != {'schema', 'strategy_class', 'not_after', 'files', 'freeze_sha256',
                         'registration_sha256', 'evaluation_sha256'}
            or request['schema'] != 'qf.native.development-package.v1'
            or type(request['strategy_class']) is not str
            or re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,95}', request['strategy_class']) is None
            or type(request['files']) is not dict or set(request['files']) != set(FILES)):
        raise ValueError('development_package_request')
    freeze = document(request['freeze_sha256'])
    registered = document(request['registration_sha256'])
    evaluation = document(request['evaluation_sha256'])
    model = document(freeze['cost_model_sha256'])
    costs = document(evaluation['raw_evaluation_sha256'])
    files = {name: original(pin, 'blob', 50_000 if name == 'strategy.py' else 1_000_000)
             for name, pin in request['files'].items()}
    evidence = json.loads(files['evidence.json'], object_pairs_hook=_unique_pairs)
    if type(evidence) is not dict:
        raise ValueError('development_original_shape')
    strategy_inputs = {name: pin for name, pin in request['files'].items() if name != 'evidence.json'}

    def utc(stamp):
        if type(stamp) is not str or not stamp.endswith('Z'):
            raise ValueError('development_package_clock')
        return datetime.fromisoformat(stamp[:-1] + '+00:00')

    cutoff = utc(request['not_after'])
    evaluated = utc(evaluation['evaluated_at'])
    if (freeze.get('engine') != '2026.11' or freeze.get('schema') != 'qf.live.development-freeze.v1'
            or freeze.get('candidate_sha256') != S.digest(C.canonical_bytes(strategy_inputs))
            or registered.get('schema') != 'qf.live.holdout-registration.v1'
            or registered.get('freeze_sha256') != request['freeze_sha256']
            or evaluation.get('schema') != 'qf.live.development-evaluation.v1'
            or evaluation.get('freeze_sha256') != request['freeze_sha256']
            or not max(utc(registered['observed_at']), utc(freeze['end'])) <= evaluated < cutoff
            or evaluation.get('lookahead') != 'PASS' or evaluation.get('recursive') != 'PASS'
            or model.get('schema') != 'qf.live.development-cost-model.v1' or model.get('commission_multiplier') != 2
            or costs.get('schema') != 'qf.live.development-cost-result.v1' or costs.get('engine') != '2026.11'
            or costs.get('freeze_sha256') != request['freeze_sha256']
            or costs.get('cost_model_sha256') != freeze['cost_model_sha256']
            or costs.get('evaluator_sha256') != model.get('evaluator_sha256')
            or costs.get('history_sha256') != freeze.get('history_sha256')
            or evidence.get('decision') != 'TEST' or evidence.get('freqtrade_version') != '2026.11'
            or evidence.get('qualification') != DEVELOPMENT_QUALIFICATION
            or evidence.get('formal_qualification') != 'NOT_GRANTED'
            or evidence.get('data_sha256') != freeze.get('history_sha256')
            or evidence.get('lookahead') != 'PASS' or evidence.get('recursive') != 'PASS'):
        raise ValueError('development_package_evidence_binding')

    def amount(field, *, signed=False):
        value = costs[field]
        pattern = ('-?' if signed else '') + r'[0-9]{1,18}(?:\.[0-9]{1,18})?'
        if type(value) is not str or re.fullmatch(pattern, value) is None:
            raise ValueError('development_package_cost_number')
        return Decimal(value)

    with localcontext() as ctx:
        ctx.prec = 60
        net = amount('gross_usdt', signed=True) - 2 * amount('commission_usdt') + amount('funding_usdt', signed=True)
        if net <= 0 or evidence.get('profit') != format(net, 'f'):
            raise ValueError('development_package_cost_net')
    return request, files, evaluated, cutoff


def _development_shadow_original(arm, pin, unsigned, digest, pairs):
    """Check the archived Root witness for the exact unsigned development scope."""
    from executor.account_native_client import MINI_TEST_FT11_ENGINE, paper_run_id

    fields={'run_id','public_config_sha256','ready_original','control_original','public_original'}
    if (type(arm) is not dict or set(arm) != fields or any(type(value) is not str for value in arm.values())
            or len(S.canonical(arm)) > 24000):
        raise ValueError('development_paper_original_shape')
    ready, control, public = (json.loads(arm[k],object_pairs_hook=_unique_pairs)
                              for k in ('ready_original','control_original','public_original'))
    if (any(type(value) is not dict for value in (ready,control,public))
            or any(type(ready.get(k)) is not str for k in ('observed_at','valid_until'))):
        raise ValueError('development_paper_original_shape')
    run = paper_run_id(digest,'2026.11')
    expected = dict(schema_version=1,state='RUNNING_KEYLESS_TEST',run_id=run, package_sha256=digest,
        prepared_sha256=pin,public_config_sha256=S.digest(arm['public_original'].encode()),
        control_sha256=S.digest(arm['control_original'].encode()),observed_at=control['observed_at'],
        valid_until=control['valid_until'],engine='2026.11',engine_image=MINI_TEST_FT11_ENGINE['image'],
        dry_run=True,exchange_credentials_present=False)
    parse=lambda value:datetime.fromisoformat(value.replace('Z','+00:00'))
    observed, until=map(parse,(ready['observed_at'],ready['valid_until']))
    account=control['account_gate']
    if (ready != expected or arm['run_id'] != run or arm['public_config_sha256'] != expected['public_config_sha256']
            or (control['run_id'],control['package_sha256'],control['reconciliation']) != (run,digest,'PASS')
            or control['new_entries_allowed'] is not True or account['live_enabled'] is not False
            or json.loads(account['scope']) != ['TEST','binance',run.upper()] or account['scope_run_ids'] != [run]
            or not parse(unsigned['generated_at']) <= observed < min(until,parse(unsigned['expires_at']))
            or (until-observed).total_seconds() > 15
            or public['dry_run'] is not True or public['package_sha256'] != digest or public['engine'] != '2026.11'
            or public['paper_development_request'] != pin or public['pairs'] != pairs
            or public['strategy_sha256'] != unsigned['files']['strategy.py']['sha256']):
        raise ValueError('development_paper_original_binding')
    return S.digest(arm)


def publish_development_sample(root, request_sha256, *, signer, prospective=False,
                               nominated_registration=None):
    """The existing resident publishes one immutable TEST envelope with its RAM key."""
    if signer is None:
        return {'state': 'WAIT_DEVELOPMENT_SIGNER'}
    root = Path(root)
    request, files, evaluated, cutoff = _development_inputs(root, request_sha256)
    if nominated_registration is not None and request['registration_sha256'] != nominated_registration:
        raise ValueError('development_nomination_registration_changed')
    package_id = 'research-01-dev-' + request_sha256
    now = datetime.now(timezone.utc)
    if now < evaluated:
        raise ValueError('development_evaluation_in_future')
    recover_only = now >= cutoff
    if recover_only and not (root / 'packages' / package_id).exists():
        return {'state': 'DEVELOPMENT_REQUEST_EXPIRED', 'package_id': package_id}
    shadow_path = root/'freeze/forward_signing'/(package_id+'.json')
    pairs = json.loads(files['config_fragment.json'])['pairs']
    selected = {}
    metadata = {'kind': DEVELOPMENT_SAMPLE_KIND, 'development_request_sha256': request_sha256}
    has_shadow = prospective or os.path.lexists(shadow_path)

    def provider(unsigned_raw, digest):
        from refresh_hub_status import _native_shadow_ready

        arm = _native_shadow_ready(unsigned_raw,digest,request_sha256,paper_engine='2026.11',development=True)
        if arm is not None:
            _development_shadow_original(arm,request_sha256,json.loads(unsigned_raw),digest,pairs)
            selected.update(raw=unsigned_raw,digest=digest,arm=arm)
        return arm

    def before_sign(_when):
        from refresh_hub_status import _native_shadow_ready

        arm=_native_shadow_ready(selected['raw'],selected['digest'],request_sha256,paper_engine='2026.11',development=True)
        if arm is None:
            raise ValueError('development_paper_current_control_unavailable')
        _development_shadow_original(arm,request_sha256,json.loads(selected['raw']),selected['digest'],pairs)
        if any(arm[key] != selected['arm'][key] for key in ('run_id','public_config_sha256')):
            raise ValueError('development_paper_arm_changed')

    def before_outbox(_directory, manifest, digest, *, shadow_arm=None):
        pin = _development_shadow_original(shadow_arm,request_sha256,manifest,digest,pairs)
        metadata['development_paper_arm_sha256'] = pin

    row = publish_frozen(root, package_id, producer_id='research-01',
        package_version='development-' + request_sha256, strategy_class=request['strategy_class'],
        files=files, signer=signer, not_after=request['not_after'], recover_only=recover_only,
        report_expired_recovery=True, outbox_metadata=lambda:metadata,
        shadow_provider=provider if prospective else None, require_prospective=prospective,
        before_sign=before_sign if prospective else None, before_outbox=before_outbox if has_shadow else None)
    return {'state': 'DEVELOPMENT_PACKAGE_' + row['status'], 'package_id': package_id}


def development_sample_outbox(root, path, row):
    """Verify the same signed archive before the existing POST or receipt lookup."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    pin = row.get('development_request_sha256')
    request, files, evaluated, cutoff = _development_inputs(root, pin)
    package_id = 'research-01-dev-' + pin
    if path.is_symlink() or path.resolve() != path or path.name != package_id + '.queued' or row.get('package_id') != package_id:
        raise ValueError('development_outbox_identity')
    archive = _archive_identity(root, row)
    with zipfile.ZipFile(archive) as zipped:
        if (sorted(zipped.namelist()) != sorted(FILES + ('manifest.json',))
                or any(not 0 < info.file_size <= 1_000_000 for info in zipped.infolist())):
            raise ValueError('development_archive_members')
        manifest = json.loads(zipped.read('manifest.json'), object_pairs_hook=_unique_pairs)
        unsigned = {name: value for name, value in manifest.items() if name != 'signature'}
        public = S.load(root / 'handoff/HANDOFF.json')
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public['public_key']))
        generated = datetime.fromisoformat(manifest['generated_at'].replace('Z', '+00:00'))
        expires = datetime.fromisoformat(manifest['expires_at'].replace('Z', '+00:00'))
        # The wire signs whole seconds, and the actual registration retains microseconds.
        if (set(manifest) != {'schema_version', 'producer_id', 'package_version', 'test', 'strategy_class',
                              'generated_at', 'expires_at', 'files', 'signature'}
                or public['producer_id'] != 'research-01' or manifest['producer_id'] != 'research-01'
                or manifest['package_version'] != 'development-' + pin or manifest['test'] is not True
                or manifest['strategy_class'] != request['strategy_class'] or manifest['schema_version'] != 1
                or not evaluated.replace(microsecond=0) <= generated < expires <= cutoff
                or S.digest(C.canonical_bytes(unsigned)) != row.get('manifest_sha256')
                or manifest['files'] != {name:{'bytes':len(raw), 'sha256':S.digest(raw)}
                                         for name,raw in files.items()}
                or not C.verify_hex(key, manifest.get('signature'), C.canonical_bytes(unsigned))
                or any(zipped.read(name) != raw for name,raw in files.items())):
            raise ValueError('development_archive_evidence_binding')
        paper_pin = row.get('development_paper_arm_sha256')
        shadow_path = Path(root)/'freeze/forward_signing'/(package_id+'.json')
        if paper_pin is not None or os.path.lexists(shadow_path):
            record = _shadow_signing_record(shadow_path)
            if (record['unsigned_manifest'] != unsigned or paper_pin != _development_shadow_original(
                    record['shadow_arm'],pin,unsigned,row['manifest_sha256'],json.loads(files['config_fragment.json'])['pairs'])):
                raise ValueError('development_paper_outbox_binding')
    return path, row, archive, manifest


def package(root, item, param, signer=None):
    root = Path(root)
    if not item.isdigit() or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", param):
        raise ValueError("item_spec")
    result = S.load(root / "items" / item / "result.json")
    native=_native_h9(result)or _native_configured(result)
    if native:
        result=_native_view(root,result,item,param)
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        if (not isinstance(signer,Ed25519PrivateKey)
                or C.public_key_hex(signer.public_key())!=S.load(root/'handoff/HANDOFF.json').get('public_key')):
            raise ValueError('native_h9_RAM_registered_signer_required')
    validate_result(result, item, param)
    bound = result.get("input_binding", {})
    import input_versions as I
    context = _package_context(root,result)
    if (bound.get("data_sha256") != context["data_sha256"]
            or bound.get("config_sha256") != S.file_hash(context["config_path"])
            or bound.get("evaluation_sha256") != S.digest(context["rules"])):
        raise ValueError("research_configuration_or_rules_changed")
    if native:
        from producer import runtime_context_v1 as R
        from analysis_gate_v1 import require_pass
        producer=R.native_policy(root)['producer_id']
        if producer!='research-01':raise ValueError('native_h9_producer_required')
        require_pass(root,result)
        metric=result['main']['metrics']
        minimum = 1 if result.get('configured_package_selection_ref') else 30
        if type(metric.get('trades'))is not int or metric['trades']<minimum:
            raise ValueError('native_h9_sample_insufficient_no_execution_package')
        import result_delivery as D
        D._original_trial(root,item,S.load(root/'items'/item/'result.json'),_native_result_sha(result))
        from consume_feedback import candidate_downgraded
        if candidate_downgraded(root,item,_native_result_sha(result)):
            raise ValueError('native_candidate_downgraded_by_frozen_comparison')
    else:producer = S.load(root / "handoff/HANDOFF.json")["producer_id"]
    pid = producer + "-item" + item + "-" + param + ('-r55cfgv1'if _native_configured(result)else'-r55h9v1'if native else'-r40v1')
    keep = False
    def prepare(pdir, outpath):
        nonlocal keep
        metrics = result["main"].get("metrics", {})
        rule = context["rules"]["keep_rules"]
        keep = (isinstance(metrics.get("trades"), int) and metrics["trades"] >= rule.get("min_trades", 20)
                and isinstance(metrics.get("Absolute profit"), (int,float)) and metrics["Absolute profit"] > rule.get("min_profit_total_abs_usdt", 0)
                and isinstance(metrics.get("Profit factor"), (int,float)) and metrics["Profit factor"] >= rule.get("min_profit_factor", 1.05)
                and isinstance(metrics.get("Absolute drawdown"), (int,float)) and metrics["Absolute drawdown"] <= rule.get("max_drawdown_abs_usdt", 50))
        if native:keep=False
        import result_delivery as D
        if bound.get("cost_context"):
            import copy
            import cost_application_runtime_v1 as Cost
            expected = copy.deepcopy(result)
            Cost.attach(expected, context)
            if expected != result:
                raise ValueError("cost_result_comparison_changed")
            if pdir.exists() or outpath.exists() or not D.use_light(root,result["candidate_hash"]):
                raise BlockingIOError("cost_only_original_result_delivery_required_no_trading_package")
            return True, D.queue(root,item,param,result,"KEEP" if keep else "TEST")
        # Old signed packages/outboxes always take their original recovery path.
        if not native and not pdir.exists() and not outpath.exists() and D.use_light(root, result.get("candidate_hash")):
            return True, D.queue(root, item, param, result, "KEEP" if keep else "TEST")
        return False, None

    def files():
        from analysis_gate_v1 import require_pass
        require_pass(root, result)
        return build_files(root, result, param)

    def before_outbox(pdir, manifest, mh):
        if native:
            from consume_feedback import freeze_package_replay
            freeze_package_replay(root,result,mh,dict(context,package_directory=str(pdir)))

    def recorded(row, pdir):
        mh, archive = row['manifest_sha256'], Path(row['zip'])
        metrics, costs = result["main"].get("metrics", {}), result["cost2x"].get("metrics", {})
        analysis = S.load(pdir / "evidence.json")
        record = {"classification": "RESEARCH_ITEM", "package_id": pid, "item": item,
                  "param_id": param, "stage": result["stage"], "timerange": result["timerange"],
                  "candidate_hash": result.get("candidate_hash"), "package_sha256": mh,
                  "test": True, "economic_qualification": "UNKNOWN", "at": S.now(),
                  "recorded_at_utc": S.now(), "verdict": "KEEP" if keep else "TEST",
                  "metrics": {"trades": metrics.get("trades", "UNKNOWN"),
                              "absolute_profit_usdt": metrics.get("Absolute profit", "UNKNOWN"),
                              "profit_factor": metrics.get("Profit factor", "UNKNOWN"),
                              "max_drawdown_usdt": metrics.get("Absolute drawdown", "UNKNOWN")},
                  "cost_2x": costs, "walk_forward_folds": result["walk_forward"],
                  "lookahead": analysis.get("lookahead", "UNKNOWN"),
                  "recursive": analysis.get("recursive", "UNKNOWN"), "engine_exit": result["main"]["exit_code"],
                  "wall_seconds_main": result["main"].get("wall_seconds"),
                  "manifest_idempotency_hash": mh, "package_zip": str(archive),
                  "package_zip_bytes": archive.stat().st_size, "upload_status": "QUEUED"}
        if native:
            digest_field='configured_result_sha256'if _native_configured(result)else'native_h9_result_sha256'
            record.update(classification='RESEARCH_PACKAGE',source_attempt_id=result['attempt_id'],
                **{digest_field:_native_result_sha(result)},first_discovery_countable=False)
        if context["input_version"]:
            record["input_version"] = context["input_version"]
        if context.get("pair_context_id"):
            record.update({key: context[key] for key in ("pair", "pair_context_id", "pair_context_manifest_sha256")})
        S.append_once(root / "records/qfthin_research.jsonl", record, "package_id", pid)
        if _native_configured(result):
            with S.lock(root/'state/.core-write.lock'):
                state=S.state_locked(root);selected=state['native_test']['configured_candidate']
                if (selected.get('state') not in ('ANALYSIS_PASS','TEST_SELECTED','PACKAGED')
                        or any(selected.get(k)!=result[k]for k in('item','attempt_id','candidate_hash'))
                        or selected.get('result_sha256')!=_native_result_sha(result)
                        or selected.get('state')=='PACKAGED'and selected.get('package_sha256')!=mh):
                    raise ValueError('configured_TEST_package_selection_changed')
                selected.update(state='PACKAGED',package_sha256=mh,package_id=pid)
                S.save_state(root,state)

    metadata = lambda: dict(_native_outbox_metadata(root,result),producer_id=producer,item=item,
                           param_id=param,attempt_id=result['attempt_id']) if native else {}
    version = ("r55-configured-item-" if _native_configured(result) else "r55-h9-item-" if native else "r40-item-") + item
    return publish_frozen(root,pid,producer_id=producer,package_version=version,
        strategy_class=result['strategy_class'],files=files,signer=signer,outbox_metadata=metadata,
        prepare=prepare,before_outbox=before_outbox,recorded=recorded,legacy=not native)


def upload_once(root=ROOT):
    """At most one existing r40 outbox per call; all network failure remains here."""
    from refresh_hub_status import HUB, opener
    root = Path(root)
    control = S.control(root)
    if control["pause_upload"]:
        return {"state": "UPLOAD_PAUSED"}
    with S.lock(root / "state/.core-upload.lock", wait=False), ExitStack() as capacity_lock:
        import result_delivery as D
        if D._capacity(root) is not False:
            capacity_lock.enter_context(S.lock(root/"state/.core-result-queue.lock"))
        for path in sorted((root / "outbox").glob("*.queued")):
            row = S.load(path)
            if row.get("schema_version") != 1 or not row.get("manifest_sha256"):
                continue  # preserve legacy outbox; no implicit re-signing or migration
            if row["status"] in ("VERIFIED", "DRYRUN", "LIVE", "REJECTED", "NEEDS_REPAIR"):
                continue
            if row.get("next_attempt_epoch", 0) > time.time():
                continue
            if len(row.get("error_history", [])) >= ERROR_HISTORY_LIMIT:
                row.update(status="NEEDS_REPAIR", hold_reason="upload_error_history_bound")
                S.atomic(path, row)
                return {"state": row["status"], "package_sha256": row["manifest_sha256"]}
            archive = _archive_identity(root, row)
            if row.get("last_error") and not row.get("error_history") and not row.get("legacy_error_snapshot"):
                row["legacy_error_snapshot"] = _preserve_outbox(path)
            attempt = row.get("attempts", 0) + 1
            probe = row.pop("recovery_probe", None)
            if probe:
                # Persist the one-shot intent before any network operation. A crash
                # leaves this item held for receipt lookup, never another blind probe.
                row.update(status="NEEDS_REPAIR", attempts=attempt, probe_started_at=S.now(),
                           probe_recovery_id=probe)
                S.atomic(path, row)
            req = urllib.request.Request(HUB + "/api/research/package", data=archive.read_bytes(), method="POST", headers={"Content-Type": "application/zip"})
            try:
                with opener().open(req, timeout=20) as response:
                    raw = response.read(50001)
                    if len(raw) > 50000:
                        raise ValueError("receipt_size")
                    try:
                        receipt = json.loads(raw, object_pairs_hook=_unique_pairs)
                    except (ValueError, RecursionError):
                        raise ValueError("receipt_schema") from None
                if type(receipt) is not dict or receipt.get("status") not in ("RECEIVED", "VERIFIED", "DRYRUN", "LIVE", "REJECTED"):
                    raise ValueError("receipt_schema")
                if (receipt.get("manifest_sha256") != row["manifest_sha256"]
                        or receipt.get("receipt_id") != "package-" + row["manifest_sha256"]):
                    raise ValueError("receipt_identity")
                row.update(status=receipt["status"], receipt=receipt, received_at=S.now(), attempts=attempt, next_attempt_epoch=int(time.time()+60))
            except Exception as exc:
                _record_upload_error(row, exc, attempt, probe)
            S.atomic(path, row)
            return {"state": row["status"], "package_sha256": row["manifest_sha256"]}
        return {"state": "NO_DUE_OUTBOX"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--items", nargs="*", default=[])
    ap.add_argument("--upload-once", action="store_true")
    a = ap.parse_args()
    try:
        if a.upload_once:
            print(S.canonical(upload_once(a.root)).decode())
        elif a.items:
            for spec in a.items:
                item, param = spec.split(":")
                row = package(Path(a.root), item, param)
                print("PACKAGED", item, row["manifest_sha256"])
        else:
            raise ValueError("items_required")
        return 0
    except Exception as exc:
        print("pack_error", type(exc).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
