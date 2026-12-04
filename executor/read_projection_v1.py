"""Opt-in receipt reads on the existing TLS app; no ledger/runtime constructors.

X-QF-Read-Envelope is the exact canonical JSON produced by contract_v1.sign:
{schema_version:1, domain:"qf.research.read.v1", method:"GET", path:<exact path>,
 query:"", producer_id:<fixed producer>, generated_at:<UTC/Z>, nonce:<32hex>,
 signature:<128hex>}. Existing Ed25519 verification and registered keys apply.

Signed reads replay for five minutes without mutating registrations,
nonces, packages, orders or tasks. No writable read ledger is introduced.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import asyncio
import base64
import gzip
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from producer.contract_v1 import (ContractError, IDENTIFIER, canonical, sha256,
                                  strict_json, utc, verify)

from executor.cost_status_v1 import collect, attach, _fits

STATUS_PATH = "/api/research/status"
ARTIFACT_PATH = "/api/research/artifacts"
DOMAIN = "qf.research.read.v1"
HEADER = "x-qf-read-envelope"
MAX_BYTES = 50_000
MAX_GZIP_LOGICAL_BYTES = 256 * 1024  # candidate, separate from the wire ceiling
MAX_GZIP_RATIO = 64
MAX_ROWS = 32
MAX_RUN_RECORD_BYTES = 50_000
MAX_ORDER_STATE_ROWS = 16
MAX_ORDER_COUNT_ROWS = 4096
ARTIFACT_NAMES = frozenset({
    "PIPELINE.md", "contract_v1.py", "summary_v2.py",
    "contract_vectors_v1.json", "manifest_v1.schema.json", "INTERFACE.md",
    "git-index.json", "pairing_client_v1.py", "cross_contract_vectors_v1.json",
    "research_activity_v1.py",
    "engineering_inventory_v1.py", "engineering_client_v1.py", "engineering_client_v1.zip",
    "source_file_policy.json", "execution_compatibility_v1.json",
    "producer_core_v1.zip", "r41_runtime_policy_v1.json",
    "feedback_state_component_v1.zip",
    "history_runtime_component_v1.zip",
    "continuing_runtime_component_v1.zip",
    "l0_runtime_component_v1.zip",
    "state_runtime_v1.zip", "cost_runtime_v1.zip",
    "outbox_fairness_v1.zip", "outbox_fairness_v1.json",
    "l0_downstream_runtime_v1.zip",
    "cost_quote_runtime_v2.zip",
    "OPERATING_SOP.md", "START_HERE.md", "PROJECT_EXPERIENCE.md",
})
ENVELOPE_KEYS = frozenset({"schema_version", "domain", "method", "path", "query",
                           "producer_id", "generated_at", "nonce", "signature"})
RUN_FIELDS = frozenset({"schema_version", "package_sha256", "receipt_id", "producer_id",
    "strategy_class", "run_id", "mode", "freqtrade_version_required", "expires_at",
    "isolation", "loaded_runtime", "risk_guardian"})
ORDER_FIELDS = frozenset({"package_sha256", "run_id", "strategy_class", "pair",
    "order_id", "trade_id", "status", "signal_at", "order_at", "snapshot_sha256", "mode"})
CHECK_FIELDS = frozenset({"config", "file_hashes", "signature", "qualification",
                          "code_isolation", "profitability_accepted"})


def _stamp(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _status_response_bytes(value):
    # The adopted producer refresh stores parsed responses through S.atomic:
    # UTF-8, sorted compact JSON plus one LF. Preserve those exact HTTP bytes
    # so its original-response digest still binds the local status file.
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def _explicit_gzip(headers):
    """Only an explicit positive gzip token; '*' never opts a client in."""
    values = [value for key, value in headers if key.lower() == b'accept-encoding']
    if sum(len(value) for value in values) > 256:
        raise ValueError('accept_encoding_limit')
    selected = None
    for token in b','.join(values).split(b','):
        pieces = [part.strip().lower() for part in token.split(b';')]
        if pieces[0] != b'gzip':
            continue
        if selected is not None or len(pieces) > 2:
            raise ValueError('accept_encoding_ambiguous')
        quality = pieces[1] if len(pieces) == 2 else b'q=1'
        if not re.fullmatch(rb'q=(?:0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)', quality):
            raise ValueError('accept_encoding_quality')
        selected = Decimal(quality[2:].decode('ascii')) > 0
    return selected is True


def _source_time(value):
    if type(value) is not str:
        raise ContractError("read_source_timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError()
        return _stamp(parsed)
    except ValueError:
        raise ContractError("read_source_timestamp") from None


def _latest(values):
    values = [v for v in values if v is not None]
    return max(values, key=utc) if values else None


def _json(raw, *, limit=8192):
    if not isinstance(raw, (str, bytes)) or len(raw) > limit:
        raise ContractError("read_source_row_limit")
    def pairs(rows):
        result = {}
        for k, v in rows:
            if k in result:
                raise ContractError("read_source_duplicate_key")
            result[k] = v
        return result
    def nonfinite(_):
        raise ContractError("read_source_nonfinite")
    try:
        result = json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)
    except (ValueError, UnicodeError, RecursionError):
        raise ContractError("read_source_json") from None
    if type(result) is not dict:
        raise ContractError("read_source_object")
    return result


def _fields(value, allowed):
    # Projection contains only known nonsecret receipt fields, never arbitrary
    # record extensions, a strategy archive, public keys, or local paths.
    result = {k: v for k, v in value.items() if k in allowed}
    if any(type(v) not in (str, bool, int) or type(v) is str and len(v) > 512
           for v in result.values()):
        raise ContractError("read_source_field")
    return result


def _readonly_uri(path):
    path = Path(path).absolute()
    if not path.exists():
        raise FileNotFoundError()
    if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
        raise ContractError("read_source_file_boundary")
    return path.as_uri() + "?mode=ro"


@contextmanager
def _readonly(path):
    # mode=ro cannot create a missing DB or execute SQL writes. query_only is
    # defense in depth; no Intake, Pairing or Consumer object is constructed.
    conn = sqlite3.connect(_readonly_uri(path), uri=True, timeout=0.25,
                           isolation_level=None)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.set_progress_handler(lambda: 1, 100_000)
        conn.execute("BEGIN")
        yield conn
    finally:
        conn.close()


def _file_snapshot(path, *, limit=MAX_BYTES, private_owner=None):
    """Freeze bounded regular bytes at attach, checking replacement/read races."""
    path = Path(path).absolute()
    if path.resolve(strict=True) != path:
        raise ContractError("read_artifact_symlink")
    before = path.lstat()
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        same = lambda a, b: (a.st_dev, a.st_ino, a.st_size, a.st_mtime_ns, a.st_ctime_ns) == (
            b.st_dev, b.st_ino, b.st_size, b.st_mtime_ns, b.st_ctime_ns)
        if (not stat.S_ISREG(opened.st_mode) or not same(before, opened)
                or opened.st_nlink != 1 or not 0 < opened.st_size <= limit
                or (private_owner is not None and
                    (opened.st_uid != private_owner or opened.st_mode & 0o077))):
            raise ContractError("read_artifact_file_boundary")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(limit + 1)
        if (len(raw) != opened.st_size or len(raw) > limit
                or not same(opened, os.fstat(fd)) or not same(opened, path.lstat())
                or path.resolve(strict=True) != path):
            raise ContractError("read_artifact_changed")
        return raw
    finally:
        os.close(fd)


def _native_result_tables(db):
    st = db.stat()
    if st.st_nlink != 1 or st.st_size > 160_000_000:
        raise ContractError("read_native_result_file")
    with _readonly(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
        tables = {}
        for name in ("trades", "orders"):
            schema = conn.execute("SELECT type,rootpage,sql FROM sqlite_schema WHERE name=?", (name,)).fetchone()
            if (schema is None or schema[0] != "table" or schema[1] <= 0
                    or not schema[2].lstrip().upper().startswith("CREATE TABLE")):
                raise ContractError("read_native_result_table")
            rows = [dict(row) for row in conn.execute("SELECT * FROM " + name + " LIMIT 257")]
            if len(rows) > 256:
                raise ContractError("read_native_result_capacity")
            tables[name] = rows
    return tables


def _retained_result_tables(base, run, owner):
    from executor.feedback_v1 import (MAX_RESULT_DOCUMENT, RESULT_SNAPSHOT, native_document,
                                      result_identity, result_tables_bytes)
    raw = _file_snapshot(base / "control" / RESULT_SNAPSHOT, limit=MAX_RESULT_DOCUMENT, private_owner=owner)
    value = native_document(raw)
    if type(value) is not dict or "tables" not in value:
        raise ContractError("read_native_retained_result_shape")
    tables = value.pop("tables")
    if type(value.get("schema_version")) is not int or value != {"schema_version": 1, **result_identity(run)}:
        raise ContractError("read_native_retained_result_binding")
    result_tables_bytes(tables)
    return tables


class ReadProjection:
    def __init__(self, intake_db, *, producer_id="local-01-qfthin", consumer_db=None, clock=None, read_owners=None):
        if type(producer_id) is not str or not IDENTIFIER.fullmatch(producer_id):
            raise ContractError("read_fixed_producer_scope")
        self.intake_db = Path(intake_db)
        self.consumer_db = Path(consumer_db) if consumer_db is not None else None
        if self.consumer_db is not None and self.consumer_db.parent.name=='research_consumer_v1':
            from executor.live_selection_v1 import paths
            self.consumer_db=paths(self.consumer_db.parent.parent.parent)[1]
        self.producer_id = producer_id
        self.read_owners = [producer_id] if read_owners is None else list(read_owners)
        if (not 0 < len(self.read_owners) <= 4 or producer_id not in self.read_owners
                or len(set(self.read_owners)) != len(self.read_owners)
                or any(type(x) is not str or not IDENTIFIER.fullmatch(x) for x in self.read_owners)):
            raise ContractError("read_fixed_owner_scope")
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _envelope(self, raw, path, query=b"", method="GET"):
        value = strict_json(raw, limit=4096)
        if (type(value) is not dict or set(value) != ENVELOPE_KEYS
                or canonical(value) != raw or type(value["schema_version"]) is not int
                or value["schema_version"] != 1 or value["domain"] != DOMAIN):
            raise ContractError("read_auth_schema")
        if (method != "GET" or query != b"" or value["method"] != method
                or value["path"] != path or value["query"] != ""):
            raise ContractError("read_auth_request_binding")
        if value["producer_id"] != self.producer_id:
            raise ContractError("read_auth_producer_scope")
        if type(value["nonce"]) is not str or not re.fullmatch(r"[0-9a-f]{32}", value["nonce"]):
            raise ContractError("read_auth_nonce")
        age = (self.clock() - utc(value["generated_at"])).total_seconds()
        if not 0 <= age <= 300:
            raise ContractError("read_auth_time_window")
        return value

    def _authenticate(self, conn, value):
        row = conn.execute("SELECT pubkey FROM producers WHERE producer=?", (self.producer_id,)).fetchone()
        if row is None:
            raise ContractError("producer_registration_pending")
        verify(value, row[0])

    def authenticate(self, raw, path, query=b"", method="GET"):
        value = self._envelope(raw, path, query, method)
        try:
            with _readonly(self.intake_db) as conn:
                self._authenticate(conn, value)
        except FileNotFoundError:
            raise ContractError("producer_registration_pending") from None

    def snapshot(self, raw, *, path=STATUS_PATH, query=b"", method="GET", gzip_transport=False):
        if type(gzip_transport) is not bool:
            raise ContractError('read_response_transport')
        value = self._envelope(raw, path, query, method)
        try:
            with _readonly(self.intake_db) as conn:
                self._authenticate(conn, value)
                marks = ','.join('?' for _ in self.read_owners)
                packages = conn.execute("""SELECT digest,receipt,status,substr(reason,1,513),checks,manifest FROM packages
                    WHERE producer IN ("""+marks+""") AND length(checks)<=8192 AND length(manifest)<=8192
                    ORDER BY rowid DESC LIMIT ?""", (*self.read_owners, MAX_ROWS + 1)).fetchall()
                total = conn.execute("SELECT COUNT(*) FROM packages WHERE producer IN ("+marks+")", self.read_owners).fetchone()[0]
                rows = []
                for digest, receipt, status_, reason, checks, manifest in packages[:MAX_ROWS]:
                    if len(reason) > 512:
                        raise ContractError("read_source_field")
                    m = _json(manifest)
                    rows.append({"package_sha256": digest, "receipt_id": receipt, "status": status_,
                        "reason": reason, "checks": _fields(_json(checks), CHECK_FIELDS),
                        **_fields(m, {"strategy_class", "test", "generated_at", "expires_at"})})
                events = conn.execute("""SELECT e.id,e.receipt,e.status,substr(e.at,1,128),substr(e.evidence,1,513) FROM events e
                    JOIN packages p ON p.receipt=e.receipt WHERE p.producer IN ("""+marks+""")
                    ORDER BY e.id DESC LIMIT ?""", (*self.read_owners, MAX_ROWS + 1)).fetchall()
                event_rows = [{"event_id": x[0], "receipt_id": x[1], "status": x[2],
                    "at": _source_time(x[3]), "evidence": x[4]} for x in events[:MAX_ROWS]]
                if any(len(x["evidence"]) > 512 for x in event_rows):
                    raise ContractError("read_source_field")
        except FileNotFoundError:
            raise ContractError("producer_registration_pending") from None
        intake_at = _latest([x["at"] for x in event_rows])
        prepared, order_rows, consumer_state, order_summary = self._consumer(
            {x["package_sha256"]: (x.get("strategy_class"), x["status"]) for x in rows},
            include_order_summary=True)
        dryrun = [x for x in event_rows if x["status"] == "DRYRUN"]
        native = [self._native_observation(run) for run in prepared]
        native = [row for row in native if row is not None]
        active = [row for row in native if row["run_status"] in ("RUNNING", "STARTING", "UNVERIFIED")]
        current = active[0] if active else None
        if len(active) > 1:
            current = {**current, "runtime_state": "FAULT_MULTIPLE_ACTIVE_RUNS",
                       "reconcile_state": "UNKNOWN_OR_FAILED"}
        simulation_at = current["source_at"] if current else _latest([x["at"] for x in dryrun])
        reconcile_at = current["source_at"] if current else None
        simulation_state = (current["runtime_state"] if current else "RECORDED" if dryrun else "UNKNOWN")
        orders_at = _latest([x.get("order_at") for x in order_rows])
        runs_at = _latest([x["prepared_at"] for x in prepared])
        observations = {row["run_id"]: row for row in native}
        costs = {}
        results = [self._native_results(run, observations.get(run["run_id"]), costs) for run in prepared]
        result_events = sorted([event for row in results for event in row["events"]],
                               key=lambda event: (event["closed_at"], event["event_id"]), reverse=True)
        result = {"schema_version": 1, "projection_kind": "hub_receipts_v1",
            "producer_id": self.producer_id, "generated_at": _stamp(self.clock()),
            "source_list": [{"source_id": sid, "source_at": at, "ref": ref} for sid, at, ref in (
                ("hub_intake", intake_at, "research_intake_v1:events"),
                ("hub_prepared_runs", runs_at, "freqtrade_consumer:runs"),
                ("hub_simulation", simulation_at, "native:entry_gate" if current else "research_intake_v1:DRYRUN_events"),
                ("hub_orders", orders_at, "freqtrade_consumer:order_events"),
                ("hub_reconcile", reconcile_at, "native:entry_gate" if current else "UNKNOWN"))],
            "intake": {"state": "RECORDED" if rows else "UNKNOWN", "source_at": intake_at,
                "packages": rows, "events": event_rows,
                "truncated": total > len(rows) or len(events) > MAX_ROWS},
            "simulation": {"state": simulation_state, "source_at": simulation_at,
                "prepared_runs": prepared, "execution_events": dryrun,
                "native_observations": native,
                "result_events": result_events[:MAX_ROWS],
                "result_sources": [{k: v for k, v in row.items() if k != "events"} for row in results],
                "result_truncated": len(result_events) > MAX_ROWS,
                "historical_dryrun_event_recorded": bool(dryrun),
                "consumer_source": consumer_state},
            "orders": {"state": "RECORDED_NOT_INDEPENDENTLY_VERIFIED" if order_rows else "UNKNOWN",
                "source_at": orders_at, "events": order_rows},
            "reconcile": {"state": current["reconcile_state"] if current else "UNKNOWN",
                "source_at": reconcile_at, "scope": "RUN_LOCAL_ACCOUNTING_NOT_LIVE_ACCOUNT",
                "events": [current] if current else []}}
        # Preserve the published no-consumer contract byte shape. Native
        # extensions exist only for an explicitly bound consumer ledger.
        if self.consumer_db is None:
            for key in ("native_observations", "result_events", "result_sources",
                        "result_truncated", "historical_dryrun_event_recorded"):
                result["simulation"].pop(key)
            result["reconcile"].pop("scope")
        else:
            result["orders"].update(order_summary)
            live=any(r.get('mode')=='LIVE'and current and r.get('run_id')==current['run_id']for r in prepared)
            result['simulation']['execution_environment']='LIVE'if live else'TEST'
            if live:result['reconcile']['scope']='LIVE_ACCOUNT_AND_NATIVE_RUN'
        attach(result,costs,gzip_transport)
        if len(_status_response_bytes(result)) > (MAX_GZIP_LOGICAL_BYTES if gzip_transport else MAX_BYTES):
            raise ContractError("read_projection_byte_limit")
        return result

    def _native_results(self, run, observation, costs=None):
        """Read completed positions, bound to the original Root observer hash.

        A closed entry order is not a closed position. The exact SQLite rows
        must match the protected observer's reconciled snapshot before a result
        can feed research. No native/consumer DB or cursor is written here.
        """
        unknown = {"run_id": run["run_id"], "state": "UNKNOWN", "source_at": None, "events": []}
        snapshot_hash = observation.get("snapshot_sha256") if observation else None
        if (not observation or observation.get("reconciliation") != "PASS"
                or run.get("intake_status") not in ("VERIFIED", "DRYRUN", "LIVE")
                or not isinstance(snapshot_hash, str)
                or not re.fullmatch(r"[0-9a-f]{64}", snapshot_hash)):
            return unknown
        try:
            from executor.execution_environment import database_name, order_id_valid
            base = self.consumer_db.parent / run["package_sha256"]
            try:
                tables = _native_result_tables(base / "state" / database_name(run))
            except PermissionError:
                # The restricted service cannot traverse the worker's private state.
                tables = _retained_result_tables(base, run, self.consumer_db.stat().st_uid)
            encoded = json.dumps(tables, ensure_ascii=False, sort_keys=True,
                                 separators=(",", ":"), allow_nan=False).encode()
            if len(encoded) > 2_000_000 or sha256(encoded) != snapshot_hash:
                raise ContractError("read_native_result_snapshot_changed")
            # A closed, zero-TTL control is an immutable terminal observation,
            # never a runtime permit. Its original flatness must still hold.
            if (run.get("status") == "STOPPED"
                    and observation.get("valid_until") == observation.get("source_at")
                    and any(trade.get("is_open") != 0 for trade in tables["trades"])):
                raise ContractError("read_native_terminal_not_flat")
            def number(value):
                value = Decimal(str(value if value is not None else 0))
                if not value.is_finite() or value < 0:
                    raise ContractError("read_native_result_amount")
                return value
            def at(value):
                value = datetime.fromisoformat(str(value))
                # Freqtrade 2026.9 attaches UTC to its timezone-less SQLite dates.
                return _stamp(value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value)
            events = []
            for trade in tables["trades"]:
                tid = trade["id"]
                if (type(tid) is not int or not 0 < tid <= 2**53-1
                        or trade["strategy"] != run["strategy_class"]
                        or trade["pair"] not in run.get('pairs', ("ETH/USDT:USDT", "BNB/USDT:USDT", "BTC/USDT:USDT"))
                        or trade["is_open"] not in (0, 1)):
                    raise ContractError("read_native_result_trade_binding")
                relevant = [order for order in tables["orders"] if order["ft_trade_id"] == tid]
                if any(order["ft_pair"] != trade["pair"] or not order_id_valid(str(order["order_id"]),run['mode'])
                       for order in relevant):
                    raise ContractError("read_native_result_order_binding")
                entry_side = "sell" if trade.get("is_short") else "buy"
                entries = [order for order in relevant if order["ft_order_side"] == entry_side and number(order.get("filled")) > 0]
                exits = [order for order in relevant if order["ft_order_side"] != entry_side and number(order.get("filled")) > 0]
                entered = sum((number(order["filled"]) for order in entries), Decimal(0))
                exited = sum((number(order["filled"]) for order in exits), Decimal(0))
                if trade["is_open"] or not entries or not exits:
                    continue
                if abs(entered-exited) > max(Decimal("0.00000001"), entered * Decimal("0.000001")):
                    raise ContractError("read_native_result_position_mismatch")
                if any(order["status"] not in ("closed", "canceled", "expired") or order.get("ft_is_open") for order in relevant):
                    raise ContractError("read_native_result_order_unresolved")
                closed = at(trade["close_date"])
                if utc(closed) > utc(observation["source_at"]):
                    raise ContractError("read_native_result_future_close")
                entries.sort(key=lambda order: (str(order["order_date"]), str(order["order_id"])))
                exits.sort(key=lambda order: (str(order["order_date"]), str(order["order_id"])))
                eid = sha256(canonical({"run_id": run["run_id"], "event_type": "ROUND_CLOSED", "sequence": tid}))
                events.append({"event_id": "round-"+eid, "result_type": "ROUND_CLOSED", "event_type": "ROUND_CLOSED",
                    "sequence": tid, "trade_id": tid, "run_id": run["run_id"], "package_sha256": run["package_sha256"],
                    "strategy_class": run["strategy_class"], "pair": trade["pair"], "mode": run['mode'],
                    "entry_order_id": str(entries[0]["order_id"]), "exit_order_id": str(exits[-1]["order_id"]),
                    "entry_order_ids": [str(order["order_id"]) for order in entries],
                    "exit_order_ids": [str(order["order_id"]) for order in exits],
                    "closed_at": closed, "observed_at": observation["source_at"],
                    "reconcile": "PASS", "snapshot_sha256": observation["snapshot_sha256"],
                    "qualification": "NOT_EVALUATED"})
            collect(costs,self,run,observation,tables,events)
            return {"run_id": run["run_id"], "state": "OBSERVED", "source_at": observation["source_at"], "events": events}
        except (OSError, ValueError, ArithmeticError, sqlite3.Error, ContractError, KeyError, TypeError,
                ImportError, RecursionError):
            return unknown

    def _order_summary(self, conn, bindings, returned):
        """Count original revisions/orders, not the bounded recent-state view.

        Only the already producer-bound projected runs are in scope. A bounded
        strict scan verifies identities; incomplete counts stay UNKNOWN. This
        does not replace native closed-position result events or risk sources.
        """
        summary = {"view_kind": "RECENT_ORDER_STATE_REVISIONS", "limit": MAX_ORDER_STATE_ROWS,
            "returned": returned, "truncated": None, "total_state_revisions": None,
            "unique_order_count": None, "count_state": "UNKNOWN",
            "count_scope": "PROJECTED_PRODUCER_RUNS", "unique_order_identity": ["run_id", "order_id"],
            "source": "freqtrade_consumer:order_events", "count_scan_limit": MAX_ORDER_COUNT_ROWS}
        if not bindings:
            return {**summary, "truncated": False, "total_state_revisions": 0,
                    "unique_order_count": 0, "count_state": "AVAILABLE"}
        ids = list(bindings); marks = ",".join("?" for _ in ids)
        try:
            total = conn.execute(f"SELECT COUNT(*) FROM order_events WHERE run_id IN ({marks})", ids).fetchone()[0]
            summary.update(total_state_revisions=total, truncated=total > returned)
            if total > MAX_ORDER_COUNT_ROWS:
                return summary
            identities = set()
            for rid, raw in conn.execute(f"SELECT run_id,body FROM order_events WHERE run_id IN ({marks})", ids):
                row = _fields(_json(raw), ORDER_FIELDS)
                if (row.get("run_id") != rid or row.get("mode") not in ("DRYRUN","LIVE")
                        or (row.get("package_sha256"), row.get("strategy_class")) != bindings[rid]
                        or type(row.get("order_id")) not in (str, int)
                        or type(row.get("order_id")) is str and not row["order_id"]):
                    raise ContractError("read_order_count_binding")
                identities.add((rid, str(row["order_id"])))
            return {**summary, "unique_order_count": len(identities), "count_state": "AVAILABLE"}
        except (sqlite3.Error, ContractError, KeyError, TypeError):
            return summary

    def _consumer(self, digests, *, include_order_summary=False):
        def finish(prepared, rows, state, summary=None):
            if include_order_summary:
                if summary is None:
                    summary = {"view_kind": "RECENT_ORDER_STATE_REVISIONS", "limit": MAX_ORDER_STATE_ROWS,
                        "returned": len(rows), "truncated": None, "total_state_revisions": None,
                        "unique_order_count": None, "count_state": "UNKNOWN",
                        "count_scope": "PROJECTED_PRODUCER_RUNS", "unique_order_identity": ["run_id", "order_id"],
                        "source": "freqtrade_consumer:order_events", "count_scan_limit": MAX_ORDER_COUNT_ROWS}
                return prepared, rows, state, summary
            return prepared, rows, state
        if self.consumer_db is None:
            return finish([], [], "UNKNOWN")
        try:
            with _readonly(self.consumer_db) as conn:
                # Scope to receipts before paging. An unprojectable active run
                # makes this view incomplete even when another run fits.
                conn.execute("ATTACH DATABASE ? AS receipts", (_readonly_uri(self.intake_db),))
                owners = ",".join("?" for _ in self.read_owners)
                runs = conn.execute(f"""WITH scoped AS (
                    SELECT r.digest, r.run_id, r.status, r.prepared_at, r.record,
                           r.status IN ('RUNNING','STARTING','UNVERIFIED') AS active,
                           length(CAST(r.record AS BLOB)) AS record_bytes,
                           p.producer, p.manifest, p.status AS intake_status
                    FROM main.runs r JOIN receipts.packages p ON p.digest=r.digest
                    WHERE p.producer IN ({owners}))
                    SELECT digest, run_id, status, prepared_at,
                           CASE WHEN record_bytes<=? THEN CAST(record AS BLOB) END,
                           producer, intake_status,
                           CASE WHEN length(CAST(manifest AS BLOB))<=8192 THEN manifest END, active
                    FROM scoped WHERE active OR record_bytes<=?
                    ORDER BY active DESC, prepared_at DESC, digest LIMIT ?""",
                    (*self.read_owners, MAX_RUN_RECORD_BYTES, MAX_RUN_RECORD_BYTES, MAX_ROWS + 1))
                prepared = []
                for index, (digest, rid, state, at, record, producer, intake_state, manifest, active) in enumerate(runs):
                    if index == MAX_ROWS:
                        if active:
                            raise ContractError("read_active_run_page_limit")
                        break
                    bound = digests.get(digest)
                    strategy = bound[0] if bound else _fields(_json(manifest), {"strategy_class"}).get("strategy_class")
                    r = _fields(_json(record, limit=MAX_RUN_RECORD_BYTES), RUN_FIELDS)
                    if (r.get("producer_id") != producer or r.get("run_id") != rid
                            or r.get("package_sha256") != digest or r.get("strategy_class") != strategy):
                        raise ContractError("read_run_binding")
                    prepared.append({**r, "status": state, "prepared_at": _source_time(at),
                                     "intake_status": intake_state})
                bindings = {x["run_id"]: (x["package_sha256"], x["strategy_class"]) for x in prepared}
                run_ids = list(bindings)
                if not run_ids:
                    return finish(prepared, [], "AVAILABLE", self._order_summary(conn, bindings, 0))
                marks = ",".join("?" for _ in run_ids)
                orders = conn.execute(f"""SELECT event_id,run_id,body FROM order_events
                    WHERE run_id IN ({marks}) AND length(body)<=8192
                    ORDER BY rowid DESC LIMIT ?""", (*run_ids, MAX_ORDER_STATE_ROWS)).fetchall()
                rows = []
                for eid, rid, raw in orders:
                    row = _fields(_json(raw), ORDER_FIELDS)
                    if (row.get("run_id") != rid
                            or (row.get("package_sha256"), row.get("strategy_class")) != bindings[rid]
                            or row.get("mode") not in ("DRYRUN","LIVE")):
                        raise ContractError("read_order_binding")
                    row["order_at"] = _source_time(row["order_at"])
                    rows.append({**row, "event_id": eid})
                summary = self._order_summary(conn, bindings, len(rows)) if include_order_summary else None
                return finish(prepared, rows, "AVAILABLE", summary)
        except (FileNotFoundError, sqlite3.Error, ContractError, KeyError):
            return finish([], [], "UNKNOWN")

    def _native_observation(self, run):
        """Project the existing protected observer gate, never infer fills.

        RUNNING in the SQL ledger alone is not fresh runtime proof. The gate is
        written by the existing native observer only after process identity,
        loaded-source, heartbeat, native SQLite and independent market checks.
        A stale confirmed failure remains a failure; collection time is not its
        source time. Missing/corrupt optional files preserve UNKNOWN.
        """
        digest = run["package_sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or run.get("mode") not in ("DRYRUN","LIVE"):
            return None
        path = self.consumer_db.parent / digest / "control/entry_gate.json"
        try:
            st = path.stat()
            owner = self.consumer_db.stat().st_uid
            if st.st_uid != owner or st.st_mode & 0o022:
                raise ContractError("read_native_control_owner")
            raw = _file_snapshot(path)
            gate = _json(raw)
            if (gate.get("schema_version") != 1 or type(gate.get("schema_version")) is not int
                    or gate.get("package_sha256") != digest or gate.get("run_id") != run["run_id"]
                    or type(gate.get("new_entries_allowed")) is not bool
                    or gate.get("reconciliation") not in ("PASS", "UNKNOWN_OR_FAILED")):
                raise ContractError("read_native_control_binding")
            observed, until = _source_time(gate["observed_at"]), _source_time(gate["valid_until"])
            age = (self.clock() - utc(observed)).total_seconds()
            lifetime = (utc(until) - utc(observed)).total_seconds()
            terminal = (run["status"] == "STOPPED" and lifetime == 0
                        and gate["new_entries_allowed"] is False
                        and gate["reconciliation"] == "PASS")
            if age < 0 or not (terminal or 0 < lifetime <= 20):
                raise ContractError("read_native_control_time")
            fresh = not terminal and age <= 20 and self.clock() < utc(until)
            fault = (gate["reconciliation"] != "PASS" or run["status"] == "UNVERIFIED"
                     or run.get("intake_status") not in ("VERIFIED", "DRYRUN", "LIVE"))
            runtime_state = ("FAULT_RECORDED" if fault else "RUNNING_OBSERVED"
                if run["status"] == "RUNNING" and fresh else "NOT_RUNNING" if terminal
                else "STALE" if not fresh else "NOT_RUNNING")
            fields = _fields(gate, {"reconciliation", "new_entries_allowed", "snapshot_sha256",
                "market_sha256", "reason", "capacity_blocker", "day_halt", "drawdown_halt", "risk_date"})
            return {"package_sha256": digest, "run_id": run["run_id"],
                "strategy_class": run["strategy_class"], "run_status": run["status"],
                "source_at": observed, "valid_until": until, "fresh": fresh,
                "runtime_state": runtime_state,
                "reconcile_state": "UNKNOWN_OR_FAILED" if fault else "PASS" if fresh else "STALE",
                "source_sha256": sha256(raw),
                "account_reconciliation": self._account_reconciliation(run, gate), **fields}
        except (OSError, ValueError, ContractError, KeyError, TypeError):
            # A current SQL state must not disappear and expose a historical
            # DRYRUN as the current green state just because a file is missing.
            return {"package_sha256": digest, "run_id": run["run_id"],
                "strategy_class": run["strategy_class"], "run_status": run["status"],
                "source_at": None, "valid_until": None, "fresh": False,
                "runtime_state": "FAULT_RECORDED" if run["status"] == "UNVERIFIED" else "UNKNOWN",
                "reconcile_state": "UNKNOWN_OR_FAILED" if run["status"] == "UNVERIFIED" else "UNKNOWN",
                "source_sha256": None, "reason": "native_control_unavailable",
                "account_reconciliation": self._account_reconciliation(run, None)}

    def _account_reconciliation(self, run, gate):
        """Read the ORIGINAL shared TEST scope; WAIT is not an unknown order.

        Run-local PASS remains run-local. The extra observation lets display
        consumers combine it with the original account ledger without reading
        a worker token, constructing AccountGate, or changing any intent.
        ledger_observed_at is this SQL observation, never an intent creation or
        settlement timestamp. source_at remains the original scope observation.
        """
        result = {"state": "UNKNOWN", "scope": None, "source_at": None,
            "source_sha256": None, "ledger_observed_at": _stamp(self.clock()),
            "ledger_snapshot_sha256": None, "fresh": False, "unknown_intents": None,
            "held_intents": None, "run_id": run["run_id"],
            "package_sha256": run["package_sha256"], "reason": "account_source_unavailable"}
        try:
            st = self.consumer_db.lstat()
            if st.st_uid != self.intake_db.stat().st_uid or st.st_nlink != 1 or st.st_mode & 0o022:
                raise ContractError("read_account_database_owner")
            with _readonly(self.consumer_db) as conn:
                conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
                for name in ("runs", "account_gate_scope", "account_gate_intents"):
                    table = conn.execute("SELECT type,rootpage,sql FROM sqlite_schema WHERE name=?", (name,)).fetchone()
                    if (table is None or table[0] != "table" or table[1] <= 0
                            or not table[2].lstrip().upper().startswith("CREATE TABLE")):
                        raise ContractError("read_account_table")
                records = conn.execute("""SELECT CAST(record AS BLOB) FROM runs WHERE digest=? AND run_id=?
                    AND length(CAST(record AS BLOB))<=? LIMIT 2""",
                    (run["package_sha256"], run["run_id"], MAX_RUN_RECORD_BYTES)).fetchall()
                if len(records) != 1:
                    raise ContractError("read_account_current_run")
                record = _json(records[0][0], limit=MAX_RUN_RECORD_BYTES)
                if any(record.get(k) != run.get(k) for k in ("run_id", "package_sha256", "strategy_class", "mode")) or record.get("producer_id") not in self.read_owners:
                    raise ContractError("read_account_run_binding")
                cfg = record.get("account_gate_scope")
                live=record.get('mode')=='LIVE'
                if (type(cfg) is not dict or cfg.get("environment") != ('LIVE'if live else'TEST')
                        or cfg.get("adapter_status") not in (('LIVE_NATIVE_SHARED_BRIDGE_V1',)if live else("TEST_DAILY_NATIVE_BRIDGE_V1", "TEST_NATIVE_SHARED_BRIDGE_V2"))
                        or any(type(cfg.get(k)) is not str or not IDENTIFIER.fullmatch(cfg[k]) for k in ("exchange", "account_id"))
                        or not re.fullmatch(r"[0-9a-f]{40}", cfg.get("source_commit", ""))):
                    raise ContractError("read_account_scope_binding")
                scope = canonical([cfg[k] for k in ("environment", "exchange", "account_id")]).decode()
                result["scope"] = scope
                scopes = conn.execute("SELECT policy_hash,body FROM account_gate_scope WHERE scope=? LIMIT 2", (scope,)).fetchall()
                if len(scopes) != 1 or not re.fullmatch(r"[0-9a-f]{64}", scopes[0][0]):
                    raise ContractError("read_account_scope_row")
                policy_hash, scope_raw = scopes[0]
                scope_state = _json(scope_raw)
                held = conn.execute("""SELECT intent_id,state,reason,order_id,body FROM account_gate_intents
                    WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')
                    ORDER BY intent_id LIMIT 129""", (scope,)).fetchall()
                if len(held) > 128:
                    raise ContractError("read_account_held_limit")
                rows = []
                for intent, state, reason, order, raw in held:
                    body = _json(raw)
                    if (body.get("scope") != scope or body.get("policy_sha256") != policy_hash
                            or body.get("intent_id") != intent
                            or any(type(body.get(k)) is not str or not IDENTIFIER.fullmatch(body[k])
                                   for k in ("run_id", "strategy_id", "signal_id"))
                            or not re.fullmatch(r"[0-9a-f]{64}", body.get("package_sha256", ""))):
                        raise ContractError("read_account_intent_binding")
                    rows.append({"intent_id": intent, "state": state, "body_sha256": sha256(raw.encode() if isinstance(raw, str) else raw)})
                run_record_sha256 = sha256(records[0][0].encode() if isinstance(records[0][0], str) else records[0][0])
                result.update(held_intents=len(rows), unknown_intents=sum(r["state"] == "UNKNOWN" for r in rows),
                    ledger_snapshot_sha256=sha256(canonical({"run_record_sha256": run_record_sha256,
                        "scope": scope, "policy_hash": policy_hash, "scope_body_sha256": sha256(scope_raw.encode() if isinstance(scope_raw, str) else scope_raw), "held": rows})))
                observation = scope_state.get("observation")
                if type(observation) is dict:
                    try:
                        result["source_at"] = _source_time(observation["observed_at"])
                    except (ContractError, KeyError):
                        pass
                    if type(observation.get("source_sha256")) is str and re.fullmatch(r"[0-9a-f]{64}", observation["source_sha256"]):
                        result["source_sha256"] = observation["source_sha256"]
                # A current protected UNKNOWN is a confirmed unresolved fault,
                # even if the independent market/account observation is stale.
                if result["unknown_intents"]:
                    return {**result, "state": "UNKNOWN_HELD", "reason": "UNKNOWN_ORDER_RESERVATION_HELD"}
                if (type(observation) is not dict or any(observation.get(k) != cfg[k] for k in ("environment", "exchange", "account_id"))
                        or observation.get("execution_version") != cfg["source_commit"]
                        or observation.get("source_kind") != ('OWNER_ACCOUNT_ALL_WRITERS'if live else'SIMULATOR_ALL_RUNS')
                        or not re.fullmatch(r"[0-9a-f]{64}", observation.get("source_sha256", ""))
                        or type(observation.get("reconciled")) is not bool
                        or type(observation.get("unknown_orders")) is not int or observation["unknown_orders"] < 0):
                    raise ContractError("read_account_observation_binding")
                nested = gate.get("account_gate") if type(gate) is dict else None
                if (type(nested) is not dict or nested.get("scope") != scope
                        or nested.get("observed_at") != observation["observed_at"]
                        or nested.get("source_sha256") != observation["source_sha256"]):
                    raise ContractError("read_account_gate_binding")
                age = (self.clock() - utc(result["source_at"])).total_seconds()
                if age < 0:
                    raise ContractError("read_account_future_observation")
                result.update(run_record_sha256=run_record_sha256, account_policy_sha256=policy_hash)
                result["fresh"] = age <= 20
                if not observation["reconciled"]:
                    return {**result, "state": "UNRECONCILED", "reason": "ACCOUNT_OBSERVATION_UNRECONCILED"}
                if not result["fresh"]:
                    return {**result, "state": "STALE", "reason": "ACCOUNT_OBSERVATION_STALE"}
                if held or observation["unknown_orders"]:
                    return {**result, "state": "PENDING", "reason": "ACCOUNT_HAS_UNSETTLED_INTENTS_OR_ORDERS"}
                return {**result, "state": "PASS", "reason": "ORIGINAL_ACCOUNT_SCOPE_RECONCILED"}
        except ContractError as exc:
            reason = str(exc)
            return {**result, "reason": reason if re.fullmatch(r"[a-z0-9_]{1,90}", reason) else "account_source_unavailable"}
        except (OSError, ValueError, sqlite3.Error, KeyError, TypeError):
            return result


def engineering_receipts(directory, producer_id):
    """Only bounded review receipts from two fixed stores; never source bodies."""
    empty = {"state": "NOT_INITIALIZED", "inventories": [], "sources": []}
    root = Path(directory).absolute() / producer_id
    if not root.exists():
        return empty
    try:
        if root.resolve(strict=True) != root or not root.is_dir():
            raise ContractError("read_source_engineering_boundary")
        output = {"state": "AVAILABLE", "inventories": [], "sources": []}
        for kind, fields, digest_key in (
                ("inventories", {"receipt_id", "inventory_sha256", "status"}, "inventory_sha256"),
                ("sources", {"receipt_id", "archive_sha256", "manifest_sha256", "status"}, "archive_sha256")):
            parent = root / kind
            if not parent.exists():
                continue
            if parent.resolve(strict=True) != parent or not parent.is_dir():
                raise ContractError("read_source_engineering_boundary")
            children = []
            for child in parent.iterdir():
                children.append(child)
                if len(children) > 8:
                    raise ContractError("read_source_engineering_count")
            for child in sorted(children):
                if (not re.fullmatch(r"[0-9a-f]{64}", child.name)
                        or child.resolve(strict=True) != child or not child.is_dir()):
                    raise ContractError("read_source_engineering_boundary")
                row = _json(_file_snapshot(child / "receipt.json"))
                if (set(row) != fields or row.get(digest_key) != child.name
                        or row.get("status") != "RECEIVED_FOR_REVIEW"
                        or any(type(x) is not str or len(x) > 128 for x in row.values())):
                    raise ContractError("read_source_engineering_receipt")
                output[kind].append(row)
        return output
    except (OSError, ContractError, ValueError):
        return {**empty, "state": "UNAVAILABLE"}


def _execution_commission_view(path, producer, at):
    """Read one fixed protected original; never obtain credentials or call a venue."""
    unavailable={'state':'UNKNOWN'}
    if path is None:return unavailable
    try:
        raw=_file_snapshot(path);doc=strict_json(raw)
        if (set(doc)!={'schema_version','producer_id','account_scope','reader_source_commit',
                     'valid_until','original_sources'} or type(doc['schema_version'])is not int or doc['schema_version']!=1
                or doc['producer_id']!=producer or type(doc['account_scope'])is not list
                or len(doc['account_scope'])!=3 or doc['account_scope'][:2]!=['LIVE','binance']
                or not all(type(x)is str and x for x in doc['account_scope'])
                or not re.fullmatch('[0-9a-f]{40}',doc['reader_source_commit'])
                or not utc(doc['valid_until'])>at
                or type(doc['original_sources'])is not list or not doc['original_sources']):
            return unavailable
        for ref in doc['original_sources']:
            # Only original fee bodies may leave this protected file, never
            # headers, URLs, paths, credentials or unrelated account originals.
            if (set(ref)-{'endpoint','http_status','received_at','bytes','sha256','body_base64'}
                    or ref['endpoint']!='/fapi/v1/commissionRate' or ref.get('http_status',200)!=200
                    or utc(ref['received_at'])>at):return unavailable
            body=base64.b64decode(ref['body_base64'],validate=True);row=strict_json(body)
            if (len(body)!=ref['bytes'] or sha256(body)!=ref['sha256']
                    or set(row)-{'symbol','makerCommissionRate','takerCommissionRate','rpiCommissionRate'}
                    or not {'symbol','makerCommissionRate','takerCommissionRate'}<=set(row)):
                return unavailable
            fields=('makerCommissionRate','takerCommissionRate')+(('rpiCommissionRate',)if 'rpiCommissionRate'in row else())
            if (not re.fullmatch('[A-Z0-9]+USDT',row['symbol']) or not all(
                    type(row[k])is str and Decimal(row[k]).is_finite() for k in fields)):
                return unavailable
        return {'state':'AVAILABLE','bytes':len(raw),'sha256':sha256(raw),
                'body_base64':base64.b64encode(raw).decode()}
    except (OSError,ValueError,KeyError,TypeError,ArithmeticError):return unavailable


def _separate_fee_readers(primary, incumbent):
    if primary.get('state')!='AVAILABLE' or incumbent.get('state')!='AVAILABLE':
        return False
    current=strict_json(base64.b64decode(primary['body_base64']))
    previous=strict_json(base64.b64decode(incumbent['body_base64']))
    return (current['account_scope']==previous['account_scope']
            and current['reader_source_commit']!=previous['reader_source_commit'])


def attach_read_routes(app, intake_db, *, artifact_files, source_commit,
                       producer_id="local-01-qfthin", consumer_db=None, engineering_root=None, clock=None,
                       read_scope_policy=None, execution_commission_path=None):
    """Main opts into its original app; freeze only exact approved artifact names.

    Artifact index is public metadata. File bytes require the same registered
    producer signed GET as status. Only the preexisting pairing route publishes
    bootstrap vectors; this helper creates no new anonymous source-code route.
    """
    from fastapi import APIRouter, HTTPException, Request
    from fastapi.responses import Response
    if not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise ContractError("read_fixed_source_commit")
    if (type(artifact_files) is not dict or not artifact_files
            or not set(artifact_files) <= ARTIFACT_NAMES):
        raise ContractError("read_artifact_allowlist")
    if execution_commission_path is not None:
        execution_commission_path=Path(execution_commission_path)
        if (not execution_commission_path.is_absolute()
                and execution_commission_path!=Path('live_sources/COMMISSION_CURRENT.json')):
            raise ContractError('read_fixed_commission_path')
    frozen = {name: _file_snapshot(path) for name, path in artifact_files.items()}
    urls = {name: f"{ARTIFACT_PATH}/{source_commit}/{name}" for name in frozen}
    paths = {STATUS_PATH, ARTIFACT_PATH, *urls.values()}
    if paths & set(app.openapi().get("paths", {})):
        raise RuntimeError("research_read_routes_already_present")
    projection = ReadProjection(intake_db, producer_id=producer_id, consumer_db=consumer_db, clock=clock)
    scopes = {} if read_scope_policy is None else read_scope_policy
    if type(scopes) is not dict:
        raise ContractError('read_fixed_owner_scope')
    for actor, owners in scopes.items():
        ReadProjection(intake_db, producer_id=actor, read_owners=owners)
    def selected(raw):
        value = strict_json(raw, limit=4096)
        if type(value) is not dict:
            raise ContractError('read_auth_schema')
        actor = value.get('producer_id')
        if actor == producer_id and actor not in scopes:
            return ReadProjection(intake_db,producer_id=producer_id,consumer_db=consumer_db,clock=clock)
        if type(actor) is not str or actor not in scopes:
            raise ContractError('read_auth_producer_scope')
        return ReadProjection(intake_db, producer_id=actor, read_owners=scopes[actor],
                              consumer_db=consumer_db, clock=clock)
    routes = APIRouter()

    async def guard(request, authenticate=True):
        if request.url.scheme != "https":
            raise HTTPException(status_code=400, detail="https_required")
        if request.scope.get("query_string", b""):
            raise HTTPException(status_code=400, detail="read_query_not_supported")
        lengths = [v for k, v in request.scope["headers"] if k.lower() == b"content-length"]
        if (lengths not in ([], [b"0"])
                or any(k.lower() == b"transfer-encoding" for k, _ in request.scope["headers"])):
            raise HTTPException(status_code=400, detail="read_body_not_supported")
        # Exactly one empty ASGI event, with a deadline: never accumulate a GET
        # body or await an unbounded stream of empty/delayed body chunks.
        try:
            message = await asyncio.wait_for(request.receive(), timeout=1.0)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=408, detail="read_body_timeout") from None
        if (message.get("type") != "http.request" or message.get("body")
                or message.get("more_body", False)):
            raise HTTPException(status_code=400, detail="read_body_not_supported")
        if not authenticate:
            return None
        headers = [v for k, v in request.scope["headers"] if k.lower() == HEADER.encode()]
        if len(headers) != 1:
            raise HTTPException(status_code=401, detail="read_signature_required")
        return headers[0]

    def safe(operation):
        try:
            return operation()
        except ContractError as error:
            code = 503 if str(error).startswith("read_source") or str(error) == "read_projection_byte_limit" else 401
            raise HTTPException(status_code=code, detail=str(error)) from None
        except ImportError:
            raise HTTPException(status_code=503, detail="ed25519_dependency_unavailable") from None
        except (OSError, sqlite3.Error, KeyError, ValueError):
            raise HTTPException(status_code=503, detail="read_source_unavailable") from None

    @routes.get(STATUS_PATH)
    async def status_view(request: Request):
        raw = await guard(request)
        try:
            use_gzip = _explicit_gzip(request.scope['headers'])
        except ValueError:
            raise HTTPException(status_code=400, detail='read_accept_encoding') from None
        projection = safe(lambda: selected(raw))
        result = safe(lambda: projection.snapshot(raw, gzip_transport=use_gzip))
        if consumer_db is not None:
            # Same immutable attach-time source as the artifact index. This
            # binding alone is not proof of the loaded Root process/code.
            result["api_source_commit"] = source_commit
        if engineering_root is not None:
            result["engineering_receipts"] = engineering_receipts(engineering_root, result['producer_id'])
        attach(result,None,use_gzip)
        if execution_commission_path is not None:
            # Admit only this optional field AFTER existing rows/costs fit.
            # It cannot evict old business rows or make their response fail.
            path=execution_commission_path
            if not path.is_absolute():
                path=projection.consumer_db.parent/path if projection.consumer_db is not None else None
            quote=_execution_commission_view(path,result['producer_id'],projection.clock())
            if not _fits({**result,'execution_commission':quote},use_gzip):
                quote={'state':'WAIT_STATUS_RESPONSE_CAPACITY'}
            if _fits({**result,'execution_commission':quote},use_gzip):result['execution_commission']=quote
            if path is not None:
                candidate=path.with_name('COMMISSION_CANDIDATE.json')
                if candidate.is_file():
                    staged=_execution_commission_view(candidate,result['producer_id'],projection.clock())
                    if _fits({**result,'execution_commission_candidate':staged},use_gzip):
                        result['execution_commission_candidate']=staged
                incumbent=path.with_name('COMMISSION_PAPER_INCUMBENT.json')
                if incumbent.is_file():
                    paper_quote=_execution_commission_view(incumbent,result['producer_id'],projection.clock())
                    paper_fields={'execution_commission_paper_incumbent':paper_quote}
                    primary=result.get('execution_commission',{})
                    # The live reader may already be the successor's reader.
                    # Offer its byte-identical original only with its incumbent.
                    if not os.path.lexists(candidate) and _separate_fee_readers(primary,paper_quote):
                        pair={**paper_fields,'execution_commission_candidate':primary}
                        if _fits({**result,**pair},use_gzip):
                            paper_fields=pair
                    if _fits({**result,**paper_fields},use_gzip):
                        result.update(paper_fields)
        body = _status_response_bytes(result)
        headers = {'Cache-Control': 'no-store', 'Vary': 'Accept-Encoding'}
        if use_gzip:
            if len(body) > MAX_GZIP_LOGICAL_BYTES:
                raise HTTPException(status_code=503, detail='read_projection_byte_limit')
            logical_size = len(body)
            body = gzip.compress(body, compresslevel=6, mtime=0)
            if logical_size > len(body) * MAX_GZIP_RATIO:
                raise HTTPException(status_code=503, detail='read_projection_compression_ratio')
            headers['Content-Encoding'] = 'gzip'
        if len(body) > MAX_BYTES:
            raise HTTPException(status_code=503, detail="read_projection_byte_limit")
        return Response(body, media_type="application/json", headers=headers)

    index = {"schema_version": 1, "source_commit": source_commit,
        "file_authentication": "registered_producer_signed_GET",
        "files": {name: {"bytes": len(raw), "sha256": sha256(raw), "url": urls[name]}
                  for name, raw in frozen.items()}}

    @routes.get(ARTIFACT_PATH)
    async def artifact_index(request: Request):
        await guard(request, authenticate=False)
        return Response(json.dumps(index), media_type="application/json", headers={"Cache-Control": "no-cache"})

    def file_view(name):
        async def view(request: Request):
            raw = await guard(request)
            safe(lambda: selected(raw).authenticate(raw, urls[name]))
            data = frozen[name]
            return Response(data, media_type="application/octet-stream", headers={
                "Cache-Control": "private, no-store", "ETag": '"' + sha256(data) + '"',
                "X-Content-Type-Options": "nosniff"})
        return view

    for name in sorted(frozen):
        routes.add_api_route(urls[name], file_view(name), methods=["GET"], name="read_artifact_" + name)
    app.include_router(routes)
    app.openapi_schema = None
    return index
