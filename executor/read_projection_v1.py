"""Opt-in receipt reads on the existing TLS app; no ledger/runtime constructors.

X-QF-Read-Envelope is the exact canonical JSON produced by contract_v1.sign:
{schema_version:1, domain:"qf.research.read.v1", method:"GET", path:<exact path>,
 query:"", producer_id:<fixed producer>, generated_at:<UTC/Z>, nonce:<32hex>,
 signature:<128hex>}. Existing Ed25519 verification and registered keys apply.

The nonce identifies a read request, not a one-use pairing challenge. A signed
read can replay for at most five minutes; it cannot mutate/consume any nonce,
registration, package, order or task. No writable nonce ledger is introduced.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import asyncio
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from producer.contract_v1 import (ContractError, IDENTIFIER, canonical, sha256,
                                  strict_json, utc, verify)

STATUS_PATH = "/api/research/status"
ARTIFACT_PATH = "/api/research/artifacts"
DOMAIN = "qf.research.read.v1"
HEADER = "x-qf-read-envelope"
MAX_BYTES = 50_000
MAX_ROWS = 32
ARTIFACT_NAMES = frozenset({
    "PIPELINE.md", "status_v1.py", "status_v1.schema.json", "status_v1.sample.json",
    "status_v1.counterexamples.json", "contract_v1.py", "summary_v2.py",
    "contract_vectors_v1.json", "manifest_v1.schema.json", "INTERFACE.md",
    "git-index.json", "pairing_client_v1.py", "cross_contract_vectors_v1.json",
    "research_activity_v1.py",
    "engineering_inventory_v1.py", "engineering_client_v1.py", "engineering_client_v1.zip",
    "source_file_policy.json", "execution_compatibility_v1.json", "ENGINEERING_HANDOFF.md",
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


def _json(raw):
    if not isinstance(raw, (str, bytes)) or len(raw) > 8192:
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


@contextmanager
def _readonly(path):
    path = Path(path).absolute()
    if not path.exists():
        raise FileNotFoundError()
    if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
        raise ContractError("read_source_file_boundary")
    # mode=ro cannot create a missing DB or execute SQL writes. query_only is
    # defense in depth; no Intake, Pairing or Consumer object is constructed.
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.25,
                           isolation_level=None)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.set_progress_handler(lambda: 1, 100_000)
        conn.execute("BEGIN")
        yield conn
    finally:
        conn.close()


def _file_snapshot(path):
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
                or opened.st_nlink != 1 or not 0 < opened.st_size <= MAX_BYTES):
            raise ContractError("read_artifact_file_boundary")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(MAX_BYTES + 1)
        if (len(raw) != opened.st_size or len(raw) > MAX_BYTES
                or not same(opened, os.fstat(fd)) or not same(opened, path.lstat())
                or path.resolve(strict=True) != path):
            raise ContractError("read_artifact_changed")
        return raw
    finally:
        os.close(fd)


class ReadProjection:
    def __init__(self, intake_db, *, producer_id="local-01-qfthin", consumer_db=None, clock=None):
        if type(producer_id) is not str or not IDENTIFIER.fullmatch(producer_id):
            raise ContractError("read_fixed_producer_scope")
        self.intake_db = Path(intake_db)
        self.consumer_db = Path(consumer_db) if consumer_db is not None else None
        self.producer_id = producer_id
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

    def snapshot(self, raw, *, path=STATUS_PATH, query=b"", method="GET"):
        value = self._envelope(raw, path, query, method)
        try:
            with _readonly(self.intake_db) as conn:
                self._authenticate(conn, value)
                packages = conn.execute("""SELECT digest,receipt,status,substr(reason,1,513),checks,manifest FROM packages
                    WHERE producer=? AND length(checks)<=8192 AND length(manifest)<=8192
                    ORDER BY rowid DESC LIMIT ?""", (self.producer_id, MAX_ROWS + 1)).fetchall()
                total = conn.execute("SELECT COUNT(*) FROM packages WHERE producer=?", (self.producer_id,)).fetchone()[0]
                rows = []
                for digest, receipt, status_, reason, checks, manifest in packages[:MAX_ROWS]:
                    if len(reason) > 512:
                        raise ContractError("read_source_field")
                    m = _json(manifest)
                    rows.append({"package_sha256": digest, "receipt_id": receipt, "status": status_,
                        "reason": reason, "checks": _fields(_json(checks), CHECK_FIELDS),
                        **_fields(m, {"strategy_class", "test", "generated_at", "expires_at"})})
                events = conn.execute("""SELECT e.id,e.receipt,e.status,substr(e.at,1,128),substr(e.evidence,1,513) FROM events e
                    JOIN packages p ON p.receipt=e.receipt WHERE p.producer=?
                    ORDER BY e.id DESC LIMIT ?""", (self.producer_id, MAX_ROWS + 1)).fetchall()
                event_rows = [{"event_id": x[0], "receipt_id": x[1], "status": x[2],
                    "at": _source_time(x[3]), "evidence": x[4]} for x in events[:MAX_ROWS]]
                if any(len(x["evidence"]) > 512 for x in event_rows):
                    raise ContractError("read_source_field")
        except FileNotFoundError:
            raise ContractError("producer_registration_pending") from None
        intake_at = _latest([x["at"] for x in event_rows])
        prepared, order_rows, consumer_state = self._consumer(
            {x["package_sha256"]: x.get("strategy_class") for x in rows})
        dryrun = [x for x in event_rows if x["status"] == "DRYRUN"]
        simulation_at = _latest([x["at"] for x in dryrun])
        orders_at = _latest([x.get("order_at") for x in order_rows])
        runs_at = _latest([x["prepared_at"] for x in prepared])
        result = {"schema_version": 1, "projection_kind": "hub_receipts_v1",
            "producer_id": self.producer_id, "generated_at": _stamp(self.clock()),
            "source_list": [{"source_id": sid, "source_at": at, "ref": ref} for sid, at, ref in (
                ("hub_intake", intake_at, "research_intake_v1:events"),
                ("hub_prepared_runs", runs_at, "freqtrade_consumer:runs"),
                ("hub_simulation", simulation_at, "research_intake_v1:DRYRUN_events"),
                ("hub_orders", orders_at, "freqtrade_consumer:order_events"),
                ("hub_reconcile", None, "UNKNOWN"))],
            "intake": {"state": "RECORDED" if rows else "UNKNOWN", "source_at": intake_at,
                "packages": rows, "events": event_rows,
                "truncated": total > len(rows) or len(events) > MAX_ROWS},
            "simulation": {"state": "RECORDED" if dryrun else "UNKNOWN", "source_at": simulation_at,
                "prepared_runs": prepared, "execution_events": dryrun,
                "consumer_source": consumer_state},
            "orders": {"state": "RECORDED_NOT_INDEPENDENTLY_VERIFIED" if order_rows else "UNKNOWN",
                "source_at": orders_at, "events": order_rows},
            "reconcile": {"state": "UNKNOWN", "source_at": None, "events": []}}
        if len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode()) > MAX_BYTES:
            raise ContractError("read_projection_byte_limit")
        return result

    def _consumer(self, digests):
        if self.consumer_db is None or not digests:
            return [], [], "UNKNOWN"
        try:
            with _readonly(self.consumer_db) as conn:
                placeholders = ",".join("?" for _ in digests)
                runs = conn.execute(f"""SELECT digest,run_id,status,prepared_at,record FROM runs
                    WHERE digest IN ({placeholders}) AND length(record)<=8192
                    ORDER BY prepared_at DESC LIMIT ?""", (*sorted(digests), MAX_ROWS)).fetchall()
                prepared = []
                for digest, rid, state, at, record in runs:
                    r = _fields(_json(record), RUN_FIELDS)
                    if (r.get("producer_id") != self.producer_id or r.get("run_id") != rid
                            or r.get("package_sha256") != digest
                            or r.get("strategy_class") != digests[digest]):
                        raise ContractError("read_run_binding")
                    prepared.append({**r, "status": state, "prepared_at": _source_time(at)})
                bindings = {x["run_id"]: (x["package_sha256"], x["strategy_class"]) for x in prepared}
                run_ids = list(bindings)
                if not run_ids:
                    return prepared, [], "AVAILABLE"
                marks = ",".join("?" for _ in run_ids)
                orders = conn.execute(f"""SELECT event_id,run_id,body FROM order_events
                    WHERE run_id IN ({marks}) AND length(body)<=8192
                    ORDER BY rowid DESC LIMIT ?""", (*run_ids, MAX_ROWS)).fetchall()
                rows = []
                for eid, rid, raw in orders:
                    row = _fields(_json(raw), ORDER_FIELDS)
                    if (row.get("run_id") != rid
                            or (row.get("package_sha256"), row.get("strategy_class")) != bindings[rid]
                            or row.get("mode") != "DRYRUN"):
                        raise ContractError("read_order_binding")
                    row["order_at"] = _source_time(row["order_at"])
                    rows.append({**row, "event_id": eid})
                return prepared, rows, "AVAILABLE"
        except (FileNotFoundError, sqlite3.Error, ContractError, KeyError):
            return [], [], "UNKNOWN"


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


def attach_read_routes(app, intake_db, *, artifact_files, source_commit,
                       producer_id="local-01-qfthin", consumer_db=None, engineering_root=None, clock=None):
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
    frozen = {name: _file_snapshot(path) for name, path in artifact_files.items()}
    urls = {name: f"{ARTIFACT_PATH}/{source_commit}/{name}" for name in frozen}
    paths = {STATUS_PATH, ARTIFACT_PATH, *urls.values()}
    if paths & set(app.openapi().get("paths", {})):
        raise RuntimeError("research_read_routes_already_present")
    projection = ReadProjection(intake_db, producer_id=producer_id, consumer_db=consumer_db, clock=clock)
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
        result = safe(lambda: projection.snapshot(raw))
        if engineering_root is not None:
            result["engineering_receipts"] = engineering_receipts(engineering_root, producer_id)
            if len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode()) > MAX_BYTES:
                raise HTTPException(status_code=503, detail="read_projection_byte_limit")
        return Response(json.dumps(result, ensure_ascii=False, allow_nan=False), media_type="application/json",
                        headers={"Cache-Control": "no-store"})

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
            safe(lambda: projection.authenticate(raw, urls[name]))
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
