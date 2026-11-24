def _current_queue_wait(value):
    """Validate the optional signed queue duration, retaining old v2 receipts."""
    keys = {'scope','status','queue_id','empty_queue_ms','valid_wait_ms','blocked_ms',
            'observed_ms','unknown_ms','window_complete','interval_count','instance_ids','source_sha256'}
    if (type(value) is not dict or set(value) != keys
            or value['scope'] != 'NATIVE_RESIDENT_CLOSED_WAITS_ONLY'
            or type(value['window_complete']) is not bool):
        raise ValueError('CURRENT_QUEUE_FIELDS')
    for name in ('observed_ms','unknown_ms','interval_count'):
        if type(value[name]) is not int or value[name] < 0:raise ValueError('CURRENT_QUEUE_COUNT')
    ids = value['instance_ids']
    if (type(ids) is not list or len(ids)>64
            or any(type(i) is not str or not re.fullmatch(r'[0-9a-f]{32}',i) for i in ids)
            or len(set(ids)) != len(ids)):raise ValueError('CURRENT_QUEUE_INSTANCES')
    values = [value[name] for name in ('empty_queue_ms','valid_wait_ms','blocked_ms')]
    if value['status'] == 'UNKNOWN':
        if (values != ['UNKNOWN']*3 or value['queue_id'] != 'UNKNOWN' or value['source_sha256'] != 'UNKNOWN'
                or value['observed_ms'] != 0 or value['unknown_ms'] != 86400000
                or value['window_complete'] or value['interval_count'] or ids):
            raise ValueError('CURRENT_QUEUE_UNKNOWN')
    elif value['status'] == 'OBSERVED_LOWER_BOUND':
        if (any(type(v) is not int or v<0 for v in values)
                or not sum(values)<=value['observed_ms']<=86400000
                or value['unknown_ms'] != 86400000-sum(values)
                or value['window_complete'] != (value['unknown_ms']==0)
                or not ids or not value['interval_count']
                or any(type(value[k]) is not str or not re.fullmatch(r'[0-9a-f]{64}',value[k])
                       for k in ('queue_id','source_sha256'))):raise ValueError('CURRENT_QUEUE_COVERAGE')
    else:raise ValueError('CURRENT_QUEUE_STATUS')
    return value


def _current_signed_summary(path, *, window_start, window_end, observed_at, result_capacity=False):
    from datetime import timedelta
    import sqlite3
    start, end, observed = map(_ri_time, (window_start, window_end, observed_at))
    day = (end + timedelta(hours=9)).date().isoformat()
    if ((end - start) != timedelta(days=1) or observed < end
            or (end.hour, end.minute, end.second, end.microsecond) != (22, 0, 0, 0)):
        raise ValueError("CURRENT_SUMMARY_WINDOW")

    result = {"producer_id": CURRENT_ACTOR, "business_date": day, "status": "UNKNOWN",
              "summary": None, "summary_history": [], "reason": "NO_CURRENT_SUMMARY_KNOWN_AT_CUTOFF"}
    connection = None
    eligible = []
    failure_at = None
    try:
        connection = _ri_readonly(path, result_capacity=result_capacity)
        key = connection.execute("SELECT pubkey FROM producers WHERE producer=?", (CURRENT_ACTOR,)).fetchone()
        if key is None:
            return dict(result, reason="CURRENT_SUMMARY_PRODUCER_UNREGISTERED")
        args = (CURRENT_ACTOR, day)
        connection.create_function("qf_summary_known", 1, lambda stamp: int(_ri_time(stamp) <= observed),
                                   deterministic=True)
        known = " WHERE producer=? AND business_date=? AND qf_summary_known(first_received_at)=1"
        count, size = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(length(report)),0) FROM summary_v2_documents" + known, args).fetchone()
        if count > 128 or size > 512_000:
            raise ValueError("CURRENT_SUMMARY_HISTORY_BOUND")
        rows = connection.execute(
            "SELECT revision,body_sha256,receipt,report,first_received_at FROM summary_v2_documents" + known
            + " AND length(report)<=50000 ORDER BY revision", args).fetchall()
        if len(rows) != count:
            raise ValueError("CURRENT_SUMMARY_BODY_BOUND")
        # A later live head cannot certify or invalidate a historical knowledge cutoff.
        future = connection.execute("SELECT 1 FROM summary_v2_documents WHERE producer=? AND business_date=? "
                                    "AND qf_summary_known(first_received_at)=0 LIMIT 1", args).fetchone()
        previous_hash, previous_received = "", None
        available = end
        for index, (revision, digest, receipt, raw, first_received) in enumerate(rows, 1):
            received = _ri_time(first_received)
            failure_at = received
            report = _ri_json(raw)
            if (revision != index or report["revision"] != index or report["previous_report_sha256"] != previous_hash
                    or (previous_received is not None and received < previous_received)):
                raise ValueError("CURRENT_SUMMARY_REVISION_CHAIN")
            first = connection.execute(
                "SELECT digest,envelope FROM summary_v2_transports WHERE producer=? AND receipt=? "
                "AND received_at=? AND length(envelope)<=50000 ORDER BY rowid LIMIT 1",
                (CURRENT_ACTOR, receipt, first_received)).fetchone()
            if first is None:
                raise ValueError("CURRENT_SUMMARY_MISSING_SIGNED_TRANSPORT")
            envelope = _ri_json(first[1])
            if type(envelope) is not dict:
                raise ValueError("CURRENT_SUMMARY_ENVELOPE")
            signature = envelope.pop('signature')
            signed = _ri_dump(envelope)
            expected_receipt = "daily-v2-" + hashlib.sha256(_ri_dump(
                {"schema_version": 2, "producer_id": CURRENT_ACTOR, "report": report})).hexdigest()
            sent, event = _ri_time(envelope["sent_at"]), _ri_time(report["event_at"])
            if (envelope.get("schema_version") != 2 or envelope.get("producer_id") != CURRENT_ACTOR
                    or envelope.get("report") != report or envelope.get("body_sha256") != digest
                    or hashlib.sha256(_ri_dump(report)).hexdigest() != digest
                    or hashlib.sha256(signed).hexdigest() != first[0] or receipt != expected_receipt
                    or report["business_date"] != day or _ri_time(report["window_start"]) != start
                    or _ri_time(report["window_end"]) != end or not end <= event <= sent
                    or abs((received - sent).total_seconds()) > 300):
                raise ValueError("CURRENT_SUMMARY_RECEIPT")
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            try:
                Ed25519PublicKey.from_public_bytes(bytes.fromhex(key[0])).verify(bytes.fromhex(signature), signed)
            except InvalidSignature as exc:
                raise ValueError("CURRENT_SUMMARY_SIGNATURE") from exc
            counts = report["summary"]
            required = {"research_count", "keep_count", "reject_count", "effective_bytes", "first_blocker", "next_step"}
            if not isinstance(counts, dict) or set(counts) not in (required, required | {"queue_wait"}):
                raise ValueError("CURRENT_SUMMARY_FIELDS")
            numeric = {name: _ri_count(counts[name]) for name in
                       ("research_count", "keep_count", "reject_count", "effective_bytes")}
            if numeric["keep_count"] + numeric["reject_count"] > numeric["research_count"]:
                raise ValueError("CURRENT_SUMMARY_COUNTS")
            available = max(available, received, event)
            if available <= observed:
                selected = {"revision": revision, "receipt_id": receipt, "received_at": first_received,
                            "available_at": _ri_z(available), "body_sha256": digest, "counts": numeric}
                if "queue_wait" in counts:selected["queue_wait"] = _current_queue_wait(counts["queue_wait"])
                eligible.append(selected)
            previous_hash, previous_received = digest, received
        if future is None:
            heads = connection.execute(
                "SELECT revision,body_sha256,receipt FROM summary_v2_heads WHERE producer=? AND business_date=?",
                args).fetchall()
            if heads != ([rows[-1][:3]] if rows else []):
                raise ValueError("CURRENT_SUMMARY_HEAD")
        if eligible:
            result.update(status="READ", summary=eligible[-1], summary_history=eligible, reason=None)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, ImportError) as error:
        result["reason"] = "CURRENT_SUMMARY_READ_OR_INTEGRITY_FAILED"
        result["error_class"] = type(error).__name__
        if failure_at is not None:
            result["integrity_failed_at"] = _ri_z(failure_at)
            result["summary_history"] = [row for row in eligible if _ri_time(row["available_at"]) < failure_at]
    finally:
        if connection is not None:
            connection.close()
    return result

_summary_previous_collect = collect_research_operating_v1
_summary_previous_project = project_research_operating_v1
_summary_previous_render = _owner_scale_markdown


def _attach_current_signed_summary(view, field, item):
    view["current_mini_hub_v1"][field] = item
    view.pop("projection_sha256", None)
    if len(_ri_dump(view)) > 1_999_900:
        item.update(status="UNKNOWN", summary=None, summary_history=[], reason="CURRENT_SUMMARY_VIEW_BOUND")
        if len(_ri_dump(view)) > 1_999_900:
            view["current_mini_hub_v1"].pop(field)
    view["projection_sha256"] = hashlib.sha256(_ri_dump(view)).hexdigest()


def collect_research_operating_v1(root, **kwargs):
    from datetime import timedelta
    view = _summary_previous_collect(root, **kwargs)
    if "current_mini_hub_v1" not in view:
        return view
    root = Path(root).resolve()
    capacity, _ = _current_capacity(root)
    intake = root / "14_ledgers/research_intake_v1/intake.sqlite3"
    window = view["window"]
    scope = {"observed_at": view["observed_at"], "result_capacity": capacity}
    current = _current_signed_summary(intake, window_start=window["start"], window_end=window["end"], **scope)
    _attach_current_signed_summary(view, "signed_daily_summary", current)

    previous_end = _ri_time(window["start"])
    previous = _current_signed_summary(intake, window_start=_ri_z(previous_end - timedelta(days=1)),
                                       window_end=window["start"], **scope)
    late = [row for row in previous["summary_history"] if _ri_time(row["available_at"]) > previous_end]
    previous["summary_history"] = late
    if previous["status"] == "READ":
        previous.update(summary=late[-1] if late else None, status="READ" if late else "UNKNOWN",
                        reason=None if late else "NO_PREVIOUS_SUMMARY_AVAILABLE_AFTER_CUTOFF")
    _attach_current_signed_summary(view, "late_previous_signed_daily_summary", previous)
    return view


def project_research_operating_v1(view, *, as_of):
    result = _summary_previous_project(view, as_of=as_of)
    known = _ri_time(as_of)
    for field in ("signed_daily_summary", "late_previous_signed_daily_summary"):
        item = result.get("current_mini_hub_v1", {}).get(field)
        if item is None:
            continue
        # A later bad revision cannot replace a verified prefix at an earlier seal.
        failure = item.get("integrity_failed_at")
        if item["status"] == "READ" or (failure and known < _ri_time(failure)):
            eligible = [row for row in item["summary_history"] if _ri_time(row["available_at"]) <= known]
            item.pop("integrity_failed_at", None)
            item.pop("error_class", None)
            item.update(summary_history=eligible, summary=eligible[-1] if eligible else None,
                        status="READ" if eligible else "UNKNOWN",
                        reason=None if eligible else "NO_CURRENT_SUMMARY_KNOWN_AT_CUTOFF")
            _attach_current_signed_summary(result, field, item)
    return result


def _owner_scale_markdown(report, current, view, test_draft):
    rendered = _summary_previous_render(report, current, view, test_draft)
    for field in ("signed_daily_summary", "late_previous_signed_daily_summary"):
        item = current.get(field)
        if not item or item["status"] != "READ":
            continue
        doc = item["summary"]
        label = "Mini签收摘要"
        if field == "late_previous_signed_daily_summary":
            label += "（前一账日 %s 封口后可验，不计入本期）" % item["business_date"]
        line = "%s｜research-01 自报研究 %s 项，修订 %s。\n" % (
            label, doc["counts"]["research_count"], doc["revision"])
        if 'queue_wait' in doc:
            queue = doc['queue_wait']
            if queue['status'] == 'UNKNOWN':
                line += '研究队列观测空转 UNKNOWN（本队列缺连续区间源；不推算全Mini）。\n'
            else:
                hours = [queue[k]/3600000 for k in
                         ('empty_queue_ms','valid_wait_ms','blocked_ms','unknown_ms')]
                hours[0] = (queue['empty_queue_ms']//3600)/1000  # Display a lower bound, never round it up.
                line += ('研究队列观测空转下界 %.3f 小时；有效等待 %.3f／阻塞 %.3f 小时；'
                         '未知覆盖 %.3f／24 小时；仅本队列已闭合等待，不代表全Mini或有效产量。\n') % tuple(hours)
        if len(rendered) + len(line) <= 4000:
            rendered += line
    return rendered
