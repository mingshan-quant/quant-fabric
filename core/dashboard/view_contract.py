"""Pure local display adapter for the existing PIPELINE and observed state.

No network, dispatch, package signing, or business writes. The caller supplies
original observations; a refresh never changes their evidence timestamps.
"""
import hashlib
from pathlib import Path
import re
from datetime import datetime, timezone

LEGACY_KEYS = ("P1-data", "P2-cost-bt", "P3-quality", "P4-pack-sign",
               "P5-hub-accept", "P6-sim", "P7-recon", "M1-intake",
               "M2-build", "M3-audit", "M4-release", "M5-knowledge")


def stamp(value):
    if not isinstance(value, str):
        raise ValueError("time_missing")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("time_offset_required")
    return dt.astimezone(timezone.utc)


def fresh(at, now, seconds=900):
    try:
        return 0 <= (now - stamp(at)).total_seconds() <= seconds
    except (ValueError, TypeError):
        return False


def pipeline_definition(path):
    raw = Path(path).read_bytes()
    if not 0 < len(raw) <= 3000:
        raise ValueError("pipeline_size")
    text = raw.decode("utf-8")
    machines, views, line, legacy = [], [], None, []
    for row in text.splitlines():
        if row in ("## 生产", "## 管理"):
            line = row[3:]
        if row.startswith("| `"):
            cols = [v.strip() for v in row.strip("|").split("|")]
            match = re.fullmatch(r"`([a-z][a-z0-9_]*)` (.+)", cols[0])
            if line is None or len(cols) != 6 or not match or not all(cols):
                raise ValueError("pipeline_machine_row")
            machines.append(dict(zip(("station_id", "station_name", "line", "owner",
                "input", "output", "done", "source"), (match[1], match[2], line, *cols[1:]))))
        match = re.fullmatch(r"<!-- views (生产|管理) (.+) -->", row)
        if match:
            for item in match[2].split(","):
                key, label, members = item.split(":")
                if not re.fullmatch(r"[pm][1-9][0-9]*", key):
                    raise ValueError("pipeline_view_id")
                refs = [v.split("/") for v in members.split("+")]
                if any(len(v) > 2 or not all(re.fullmatch(r"[a-z][a-z0-9_]*", x) for x in v) for v in refs):
                    raise ValueError("pipeline_view_member")
                views.append({"station_id": key, "station_name": label,
                    "line": match[1], "members": refs})
        if row.startswith("| P") or row.startswith("| M"):
            cols = [v.strip() for v in row.strip("|").split("|")]
            if len(cols) != 6:
                raise ValueError("legacy_pipeline_row")
            legacy.append(dict(zip(("station_id", "station_name", "line", "color_kind",
                "owner", "stale_after_minutes"), (*cols[:5], int(cols[5])))))
    if machines:
        ids = {r["station_id"] for r in machines}
        if (len(ids) != 13 or len(machines) != 13 or
                [sum(r["line"] == v for r in machines) for v in ("生产", "管理")] != [6, 7] or
                [sum(r["line"] == v for r in views) for v in ("生产", "管理")] != [7, 5] or
                tuple(v["station_id"] for v in views) != tuple(["p"+str(i) for i in range(1, 8)] + ["m"+str(i) for i in range(1, 6)]) or
                {v[0] for r in views for v in r["members"]} != ids):
            raise ValueError("pipeline_mapping")
        metadata = {r["station_id"]: r for r in machines}
        for mid in ids:
            refs = [(r, v) for r in views for v in r["members"] if v[0] == mid]
            if any(r["line"] != metadata[mid]["line"] for r, _ in refs):
                raise ValueError("pipeline_line_mismatch")
            if len(refs) > 1 and (any(len(v) != 2 for _, v in refs) or
                    len({v[1] for _, v in refs}) != len(refs)):
                raise ValueError("pipeline_ambiguous_split")
        for view, old in zip(views, LEGACY_KEYS):
            view.update(source_key=old, color_kind="tech", stale_after_minutes=60,
                        owner=" / ".join(dict.fromkeys(metadata[v[0]]["owner"] for v in view["members"])))
        kind = "FIXED_13_MACHINE_7_PRODUCTION_5_MANAGEMENT"
    else:
        if tuple(r["station_id"] for r in legacy) != LEGACY_KEYS:
            raise ValueError("legacy_pipeline_mapping")
        views = [dict(r, source_key=r["station_id"], members=[[r["station_id"]]]) for r in legacy]
        machines, kind = legacy, "LEGACY_PROVISIONAL_NOT_FIXED_MAPPING"
    return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
            "kind": kind, "machines": machines, "views": views}


def machine_rows(display, definition):
    if definition["kind"].startswith("LEGACY"):
        return display
    result = []
    severity = {"red": 4, "gray": 3, "yellow": 2, "green": 1}
    for meta in definition["machines"]:
        rows = [r for r in display if any(v[0] == meta["station_id"] for v in r["members"])]
        chosen = max(rows, key=lambda r: severity[r["color"]])
        # Display aliases/members stay in display_stations. Shared machine
        # records keep the existing status_v1 station-field contract.
        fields = ("color", "color_kind", "last_evidence_at", "evidence_ref", "blocker",
                  "next_action", "stale_after_minutes", "activity")
        result.append({**meta, **{key: chosen.get(key) for key in fields},
                       "is_stale": bool(chosen.get("stale", False))})
    return result


def current_registration(feedback, status_sha256, now, previous=None):
    """A historical VERIFIED package never stands in for current authentication."""
    previous = previous if type(previous) is dict else {}
    feedback = feedback if type(feedback) is dict else {}
    # This is the fixed registered producer used by the original signed GET.
    # An explicit different producer cannot recover this source's fault.
    producer = "local-01-qfthin"
    identity_ok = feedback.get("producer_id", producer) == producer
    explicit_fault = (feedback.get("state") in ("REVOKED", "DENIED") or
                      feedback.get("http_status") in (401, 403))
    # Original source time wins. A later local collection never refreshes an
    # explicitly older/malformed source timestamp. Only a negative original
    # HTTP-response event may use its captured collected_at as its event time.
    # A positive response needs the server's original projection time too.
    if feedback.get("http_status") in (401, 403):
        at, time_kind = feedback.get("collected_at"), "ORIGINAL_HTTP_FAILURE_EVENT"
    elif "source_at" in feedback:
        at, time_kind = feedback.get("source_at"), "ORIGINAL_SOURCE_AT"
    elif "source_generated_at" in feedback:
        at, time_kind = feedback.get("source_generated_at"), "SERVER_PROJECTION_GENERATED_AT"
    elif explicit_fault:
        at, time_kind = feedback.get("collected_at"), "ORIGINAL_AUTH_FAILURE_OBSERVATION"
    else:
        at, time_kind = None, "ORIGINAL_SOURCE_TIME_UNAVAILABLE"
    previous_at = previous.get("source_at", previous.get("observed_at"))
    same_identity = previous.get("producer_id", producer) == producer and identity_ok
    def carry():
        return dict(previous, is_stale=not fresh(previous_at, now))
    def newer():
        try:
            return (same_identity and stamp(at) > stamp(previous_at)
                    and (previous.get("collected_at") is None or
                         stamp(feedback.get("collected_at")) > stamp(previous["collected_at"])))
        except (ValueError, TypeError):
            return False
    try:
        past = stamp(at) <= now
    except (ValueError, TypeError):
        past = False
    if explicit_fault and past and identity_ok:
        if previous.get("fault") and not newer():
            return carry()
        return {"registered": False, "state": "AUTH_FAILED", "color": "red",
                "producer_id": producer, "source_at": at, "collected_at": feedback.get("collected_at"),
                "source_time_kind": time_kind,
                "observed_at": at, "ref": "state/hub_feedback.json", "fault": True,
                "is_stale": not fresh(at, now)}
    if (identity_ok and feedback.get("state") == "RECEIVED" and fresh(at, now)
            and fresh(feedback.get("collected_at"), now) and
            status_sha256 and feedback.get("source_sha256") == status_sha256):
        if previous.get("fault") and not newer():
            return carry()
        return {"registered": True, "state": "CURRENT_AUTH_OBSERVED", "color": "green",
                "producer_id": producer, "source_at": at, "collected_at": feedback.get("collected_at"),
                "source_time_kind": time_kind,
                "observed_at": at, "ref": "state/hub_feedback.json", "fault": False}
    if previous and previous.get("fault"):
        return carry()
    return {"registered": None, "state": "STALE_OR_UNKNOWN_AUTH", "color": "gray",
            "source_at": at if past else None, "observed_at": at if past else None,
            "collected_at": feedback.get("collected_at"), "source_time_kind": time_kind,
            "ref": "state/hub_feedback.json", "fault": False}


def current_execution(hub, now, previous=None):
    previous = previous if type(previous) is dict else {}
    def unavailable():
        if previous.get("fault"):
            old_scope = previous.get("account_reconciliation")
            account_at = old_scope.get("source_at") if type(old_scope) is dict else None
            return dict(previous, is_stale=not (fresh(previous.get("source_at"), now, 20)
                                               and fresh(account_at, now, 20)))
        return {"state": "UNKNOWN_OR_STALE", "color": "gray", "fault": False,
                "source_at": None, "ref": "inbox/hub_status.json:simulation.native_observations",
                "run_id": None, "reason": "待核：无新鲜原生运行及对账证据"}

    if type(hub) is not dict or type(hub.get("simulation")) is not dict:
        return unavailable()
    rows = hub["simulation"].get("native_observations")
    if type(rows) is not list or any(type(row) is not dict for row in rows):
        return unavailable()
    if any(type(row.get("run_status")) is not str for row in rows):
        return unavailable()
    rows = [r for r in rows if r.get("run_status") in ("RUNNING", "STARTING", "UNVERIFIED")]
    if any(type(row.get("run_id")) is not str or not row["run_id"]
           or type(row.get("package_sha256")) is not str
           or not re.fullmatch(r"[0-9a-f]{64}", row["package_sha256"]) for row in rows):
        return unavailable()
    def account(row):
        value = row.get("account_reconciliation")
        return value if (type(value) is dict and value.get("run_id") == row.get("run_id")
            and value.get("package_sha256") == row.get("package_sha256")
            and isinstance(value.get("scope"), str) and value["scope"]) else {}

    def recovery_is_newer(row, scope):
        if not previous.get("fault"):
            return True
        old_scope = previous.get("account_reconciliation")
        if type(old_scope) is not dict:
            return False
        old_package = previous.get("package_sha256", old_scope.get("package_sha256"))
        same = (row.get("run_id") == previous.get("run_id")
                and row.get("package_sha256") == old_package
                and scope.get("scope") == old_scope.get("scope")
                and scope.get("run_id") == old_scope.get("run_id")
                and scope.get("package_sha256") == old_scope.get("package_sha256"))
        try:
            return (same and stamp(row.get("source_at")) > stamp(previous.get("recovery_after_source_at", previous.get("source_at")))
                    and stamp(scope.get("source_at")) > stamp(previous.get("recovery_after_account_source_at", old_scope.get("source_at"))))
        except (ValueError, TypeError):
            return False

    fault = next((r for r in rows if r.get("reconcile_state") == "UNKNOWN_OR_FAILED" or
                  str(r.get("runtime_state", "")).startswith("FAULT") or
                  account(r).get("state") in ("UNKNOWN_HELD", "UNRECONCILED")), None)
    if len(rows) > 1 or fault:
        row = fault or rows[0]
        scope = account(row)
        native_after, account_after = row.get("source_at"), scope.get("source_at")
        if previous.get("fault"):
            old_scope = previous.get("account_reconciliation")
            old_scope = old_scope if type(old_scope) is dict else {}
            same = (row.get("run_id") == previous.get("run_id")
                    and row.get("package_sha256") == previous.get("package_sha256", old_scope.get("package_sha256"))
                    and scope.get("scope") == old_scope.get("scope"))
            if not same:
                return unavailable()
            old_native = previous.get("recovery_after_source_at", previous.get("source_at"))
            old_account = previous.get("recovery_after_account_source_at", old_scope.get("source_at"))
            try:
                if stamp(native_after) <= stamp(old_native) and stamp(account_after) <= stamp(old_account):
                    return unavailable()
                native_after = native_after if stamp(native_after) > stamp(old_native) else old_native
                account_after = account_after if stamp(account_after) > stamp(old_account) else old_account
            except (ValueError, TypeError):
                return unavailable()
        return {"state": "FAULT_RECORDED", "color": "red", "fault": True,
                "source_at": row.get("source_at"), "ref": "inbox/hub_status.json:simulation.native_observations",
                "run_id": row.get("run_id"), "package_sha256": row.get("package_sha256"), "account_reconciliation": scope,
                "recovery_after_source_at": native_after, "recovery_after_account_source_at": account_after,
                "reason": scope.get("reason") if scope.get("state") in ("UNKNOWN_HELD", "UNRECONCILED") else
                          row.get("reason") or "原生运行/对账故障尚未解除"}
    if len(rows) == 1:
        row = rows[0]
        scope = account(row)
        native_fresh = fresh(row.get("source_at"), now, 20)
        try:
            native_fresh = native_fresh and stamp(row.get("valid_until")) > now
        except (ValueError, TypeError):
            native_fresh = False
        scope_fresh = scope.get("fresh") is True and fresh(scope.get("source_at"), now, 20)
        if (row.get("runtime_state") == "RUNNING_OBSERVED" and row.get("reconcile_state") == "PASS"
                and row.get("fresh") is True and native_fresh and scope_fresh
                and scope.get("state") == "PASS"):
            if not recovery_is_newer(row, scope):
                return unavailable()
            return {"state": "RUNNING_RECONCILED_OBSERVED", "color": "green", "fault": False,
                    "source_at": row["source_at"], "ref": "inbox/hub_status.json:simulation.native_observations",
                    "run_id": row.get("run_id"), "package_sha256": row.get("package_sha256"), "account_reconciliation": scope, "reason": ""}
        if native_fresh and scope_fresh and scope.get("state") == "PENDING":
            if not recovery_is_newer(row, scope):
                return unavailable()
            return {"state": "ACCOUNT_PENDING", "color": "yellow", "fault": False,
                    "source_at": row["source_at"], "ref": "inbox/hub_status.json:simulation.native_observations",
                    "run_id": row.get("run_id"), "package_sha256": row.get("package_sha256"), "account_reconciliation": scope,
                    "reason": scope.get("reason", "原账户仍有已知在途")}
    return unavailable()


def apply_current(display, floor, registration, execution, stall):
    """One effective state feeds all cards, five rows, and the page footer."""
    for row in display:
        key = row.get("source_key", row["station_id"])
        current = registration if key == "P5-hub-accept" else execution if key in ("P6-sim", "P7-recon") else None
        if current is not None:
            row.update(color=current["color"], last_evidence_at=current.get("source_at") or current.get("observed_at"),
                       evidence_ref=current["ref"], blocker=current.get("reason", "") if current.get("fault") else
                       ("待核：当前认证" if current["color"] == "gray" and key == "P5-hub-accept" else ""),
                       activity="running" if current["color"] == "green" and key == "P6-sim" else "unknown")
    by_id = {r["id"]: r for r in floor}
    by_id[1]["health"] = stall.get("color") or {"stalled": "red", "waiting": "yellow", "healthy": "green"}.get(stall.get("state"), "gray")
    by_id[2]["health"] = registration["color"]
    by_id[3]["health"] = execution["color"]
    by_id[4]["health"] = "red" if execution.get("fault") else "gray" if not by_id[4]["history"] else execution["color"]
    by_id[2]["note"] += "；当前认证=" + registration["state"]
    by_id[3]["note"] += "；当前=" + execution["state"]
    return {"registration": registration, "execution": execution}
