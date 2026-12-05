"""Bounded signed intake. No strategy imports, subprocesses, credentials or orders.

Producer registration is a local Main operation using an independently received
handoff plus a signed sample. A public key proving itself is insufficient.
"""
from __future__ import annotations

import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import zipfile
import zlib
from datetime import datetime, timezone

from producer.contract_v1 import (ContractError, FILES, HEX64, IDENTIFIER, canonical,
    identity_hash, sha256, strict_json, validate_manifest, validate_summary, verify)
from producer.summary_v2 import ensure_summary_v2_tables, receive_summary_v2, validate_summary_v2
from executor.rejected_retention_v1 import ensure_retention_table, retention_usage
from executor.research_result_v1 import (ensure_tables as ensure_result_tables,
    receive as receive_result, Capacity as ResultCapacity, LEGACY_CAPACITY,
    check_retained_write)

MAX_UPLOAD = 2_000_000
MAX_STORED_PACKAGES = 32
MAX_STORED_ARCHIVE_BYTES = 64_000_000


class _TurnoverRequired(Exception):
    """Internal retry signal after the intake-only transaction has closed."""


def _sqlite_busy(exc):
    code = getattr(exc, 'sqlite_errorcode', None)
    return type(code) is int and code & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


MIN_FREE_BYTES = 512 * 1024 * 1024
# The receiver validates wire evidence independently of the trading worker.
TEST_EVIDENCE_VERSIONS = ("2026.10", "2026.11")
CONFIG_KEYS = {"pairs", "timeframe", "trading_mode", "margin_mode", "leverage_max"}
EVIDENCE_KEYS = {"data_interval", "data_sha256", "freqtrade_version", "fee_basis",
    "funding_basis", "trade_count", "profit", "max_drawdown", "walk_forward",
    "double_cost", "lookahead", "recursive", "decision", "generated_at"}


def _json_data(raw):
    # Evidence/params may contain real-valued metrics. Do not coerce or rewrite.
    def pairs(rows):
        d = {}
        for k, v in rows:
            if k in d:
                raise ContractError("duplicate_data_key")
            d[k] = v
        return d
    def nonfinite(_):
        raise ContractError("nonfinite_data_number")
    def finite_float(raw):
        value = float(raw)
        if not math.isfinite(value):
            raise ContractError("nonfinite_data_number")
        return value
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                          parse_float=finite_float, parse_constant=nonfinite)
    except ContractError:
        raise
    except (UnicodeError, ValueError, RecursionError) as e:
        raise ContractError("invalid_data_json") from e


def unpack(raw: bytes) -> tuple[dict, dict[str, bytes]]:
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_UPLOAD:
        raise ContractError("upload_limit")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            rows = z.infolist()
            names = [x.filename for x in rows]
            if len(names) != 5 or len(set(names)) != 5 or set(names) != FILES | {"manifest.json"}:
                raise ContractError("zip_fixed_file_set")
            if sum(x.file_size for x in rows) > MAX_UPLOAD:
                raise ContractError("zip_expanded_limit")
            for x in rows:
                mode = x.external_attr >> 16
                if (x.orig_filename != x.filename or '\x00' in x.orig_filename
                        or x.is_dir() or x.flag_bits & 1 or stat.S_ISLNK(mode)
                        or stat.S_IFMT(mode) not in (0, stat.S_IFREG)
                        or x.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or not 0 < x.file_size <= 1_000_000
                        or x.file_size > max(1, x.compress_size) * 1000):
                    raise ContractError("zip_entry_boundary")
            data = {x.filename: z.read(x) for x in rows}
    except ContractError:
        raise
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error,
            EOFError, UnicodeError, ValueError) as e:
        raise ContractError("zip_invalid") from e
    manifest = strict_json(data.pop("manifest.json"))
    return manifest, data


def validate_file_bindings(manifest, files):
    for name, row in manifest["files"].items():
        if len(files[name]) != row["bytes"] or sha256(files[name]) != row["sha256"]:
            raise ContractError("file_bytes_or_hash")


def validate_contents(manifest, files):
    validate_file_bindings(manifest, files)
    if len(files["strategy.py"]) > 1_000_000:
        raise ContractError("strategy_size")
    # This is a config check, not a claim that untrusted Python is isolated.
    c = strict_json(files["config_fragment.json"])
    if type(c) is not dict or set(c) != CONFIG_KEYS:
        raise ContractError("config_allowlist")
    if c["trading_mode"] != "futures" or c["margin_mode"] != "isolated":
        raise ContractError("config_market_mode")
    if c['leverage_max']!='EXCHANGE' and (type(c['leverage_max']) is not int or not 1<=c['leverage_max']<=3):
        raise ContractError("config_leverage")
    if c["timeframe"] not in ("1m", "3m", "5m", "15m", "30m", "1h", "4h", "1d"):
        raise ContractError("config_timeframe")
    if (type(c["pairs"]) is not list or not c["pairs"]
            or any(type(p) is not str for p in c["pairs"])
            or len(set(c["pairs"])) != len(c["pairs"])
            or any(not re.fullmatch(r"[A-Z0-9]{1,32}/USDT:USDT",p) for p in c["pairs"])):
        raise ContractError("config_pairs")
    e = _json_data(files["evidence.json"])
    if type(e) is not dict or not EVIDENCE_KEYS.issubset(e):
        raise ContractError("evidence_required_fields")
    if e["decision"] not in ("KEEP", "TEST") or e["decision"] == "TEST" and manifest["test"] is not True:
        raise ContractError("test_must_be_true")
    version = e['freqtrade_version']
    if version != '2026.9' and version not in TEST_EVIDENCE_VERSIONS:
        raise ContractError("freqtrade_version_not_accepted")
    if version in TEST_EVIDENCE_VERSIONS and (manifest['test'] is not True or e['decision'] != 'TEST'):
        raise ContractError('freqtrade_' + version.replace('.', '_') + '_TEST_only')
    count = e["trade_count"]
    unknown_test = (manifest["test"] is True and e["decision"] == "TEST"
                    and type(count) is str and count == "UNKNOWN")
    if not unknown_test and (type(count) is not int or count < 0):
        raise ContractError("evidence_trade_count")
    if type(_json_data(files["params.json"])) is not dict:
        raise ContractError("params_object")
    return {"config": "PASS", "file_hashes": "PASS", "signature": "PASS",
            "qualification": "UNKNOWN", "code_isolation": "NOT_LOADED",
            "profitability_accepted": False}


class _ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


class Intake:
    def __init__(self, directory: Path, *, research_result_capacity=LEGACY_CAPACITY):
        if (research_result_capacity is not LEGACY_CAPACITY
                and research_result_capacity is not None
                and not isinstance(research_result_capacity, ResultCapacity)):
            raise ContractError('research_result_capacity_policy')
        self.research_result_capacity = research_result_capacity
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.is_symlink() or self.directory.resolve() != self.directory.absolute():
            raise ContractError("storage_directory")
        self.db = self.directory / "intake.sqlite3"
        if self.db.is_symlink():
            raise ContractError("storage_database")
        with self.connect() as c:
            c.executescript('''
                CREATE TABLE IF NOT EXISTS producers (
                    producer TEXT PRIMARY KEY, pubkey TEXT NOT NULL, evidence TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS packages (
                    digest TEXT PRIMARY KEY, producer TEXT NOT NULL, receipt TEXT UNIQUE NOT NULL,
                    status TEXT NOT NULL, reason TEXT NOT NULL, checks TEXT NOT NULL,
                    manifest BLOB NOT NULL, archive BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, receipt TEXT NOT NULL, status TEXT NOT NULL,
                    at TEXT NOT NULL, evidence TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS summaries (
                    producer TEXT NOT NULL, date TEXT NOT NULL, nonce TEXT NOT NULL,
                    digest TEXT NOT NULL, body BLOB NOT NULL,
                    PRIMARY KEY(producer,date), UNIQUE(producer,nonce));
            ''')
            ensure_retention_table(c)
        os.chmod(self.db, 0o600)
        ensure_summary_v2_tables(self.connect)
        ensure_result_tables(self.connect)
        # Main installs this only after all deployed archive readers are compatible.
        # No request body or producer identity can enable a retention writer.
        self.turnover_policy = None

    def retained_limit(self):
        if self.research_result_capacity is LEGACY_CAPACITY:
            return MAX_STORED_ARCHIVE_BYTES
        if not isinstance(self.research_result_capacity, ResultCapacity):
            raise ContractError('research_result_capacity_policy_required')
        return self.research_result_capacity.full_retained_bytes

    def reserve_retained_write(self, c, usage, added_bytes):
        check_retained_write(c, self.research_result_capacity, usage, added_bytes)

    def enable_turnover(self, *, consumer_directory, consumer_inventory_sha256, selection_files,
                        selection_writer_inventory=None, selection_writer_inventory_sha256=None):
        from executor.rejected_retention_v1 import checked_turnover_policy
        self.turnover_policy = checked_turnover_policy(
            consumer_directory, consumer_inventory_sha256, selection_files,
            selection_writer_inventory, selection_writer_inventory_sha256)

    def connect(self, *, nonblocking=False):
        c = sqlite3.connect(self.db, timeout=0 if nonblocking else 5, factory=_ClosingConnection)
        c.execute("PRAGMA foreign_keys=ON")
        return c

    def register(self, producer, pubkey, signed_sample, *, trusted_receipt_sha256, receiver):
        if (not IDENTIFIER.fullmatch(producer) or not HEX64.fullmatch(trusted_receipt_sha256)
                or receiver != "Main" or signed_sample.get("producer_id") != producer):
            raise ContractError("independent_handoff_receipt_required")
        validate_manifest(signed_sample)
        verify(signed_sample, pubkey)  # proof of possession, not authorization
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT pubkey,evidence FROM producers WHERE producer=?", (producer,)).fetchone()
            if row and row != (pubkey, trusted_receipt_sha256):
                raise ContractError("producer_already_bound_no_implicit_rotation")
            c.execute("INSERT OR IGNORE INTO producers VALUES(?,?,?)", (producer, pubkey, trusted_receipt_sha256))
        return {"producer_id": producer, "public_key_sha256": sha256(bytes.fromhex(pubkey)),
                "registration_status": "REGISTERED", "handoff_receipt_sha256": trusted_receipt_sha256}

    def key(self, producer):
        with self.connect() as c:
            row = c.execute("SELECT pubkey FROM producers WHERE producer=?", (producer,)).fetchone()
        if row is None:
            raise ContractError("producer_not_registered")
        return row[0]

    @staticmethod
    def event(c, receipt, status, evidence=""):
        c.execute("INSERT INTO events(receipt,status,at,evidence) VALUES(?,?,?,?)",
                  (receipt, status, datetime.now(timezone.utc).isoformat(), evidence))

    def package(self, raw):
        manifest, files = unpack(raw)
        validate_manifest(manifest)
        verify(manifest, self.key(manifest["producer_id"]))
        # A corrupt/unbound transport cannot reserve a valid signed identity.
        # Only bytes matching the signed manifest enter the idempotent ledger.
        validate_file_bindings(manifest, files)
        digest = identity_hash(manifest)
        receipt = "package-" + digest
        # An immutable known identity requires no retirement/selection writer.
        # Preserve idempotency even if later writer-source verification blocks
        # new admissions. The transaction below repeats this lookup for races.
        nonblocking = self.turnover_policy is not None
        try:
            with self.connect(nonblocking=nonblocking) as c:
                old = c.execute("SELECT status,reason,checks FROM packages WHERE digest=?", (digest,)).fetchone()
        except sqlite3.OperationalError as exc:
            if nonblocking and _sqlite_busy(exc):
                raise ContractError('intake_admission_busy_retry') from None
            raise
        if old:
            return {"receipt_id": receipt, "manifest_sha256": digest, "status": old[0],
                    "reason": old[1], "checks": json.loads(old[2]), "duplicate": True}
        # Pure validation precedes either write-lock. Its immutable result is
        # reused; a bad new package can never cause retirement.
        try:
            prepared = ('VERIFIED', 'awaiting_isolated_dryrun', validate_contents(manifest, files))
        except ContractError as exc:
            prepared = ('REJECTED', str(exc), {})
        if nonblocking:
            try:
                # Ordinary admission never acquires the consumer write-lock.
                return self._receive_package(raw, manifest, files, digest, receipt,
                    prepared=prepared, defer_turnover=True, nonblocking=True)
            except _TurnoverRequired:
                pass  # the first intake transaction has rolled back and closed
            from executor.rejected_retention_v1 import turnover_consumer_lock
            with turnover_consumer_lock(self.turnover_policy, nonblocking=True):
                return self._receive_package(raw, manifest, files, digest, receipt,
                    prepared=prepared, turnover=self.turnover_policy, nonblocking=True)
        return self._receive_package(raw, manifest, files, digest, receipt, prepared=prepared)

    def _receive_package(self, raw, manifest, files, digest, receipt, *, prepared,
                         turnover=None, defer_turnover=False, nonblocking=False):
        try:
            return self._receive_transaction(raw, manifest, files, digest, receipt, prepared=prepared,
                turnover=turnover, defer_turnover=defer_turnover, nonblocking=nonblocking)
        except sqlite3.OperationalError as exc:
            if nonblocking and _sqlite_busy(exc):
                code = 'intake_turnover_busy_retry' if turnover is not None else 'intake_admission_busy_retry'
                raise ContractError(code) from None
            raise

    def _receive_transaction(self, raw, manifest, files, digest, receipt, *, prepared,
                             turnover, defer_turnover, nonblocking):
        with self.connect(nonblocking=nonblocking) as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT status,reason,checks FROM packages WHERE digest=?", (digest,)).fetchone()
            if old:
                # Signed file bindings were rechecked before this lookup.
                return {"receipt_id": receipt, "manifest_sha256": digest, "status": old[0],
                        "reason": old[1], "checks": json.loads(old[2]), "duplicate": True}
            usage = retention_usage(c)
            count, size = usage["active_packages"], usage["total_retained_bytes"]
            self.reserve_retained_write(c, usage, len(raw))
            if count >= MAX_STORED_PACKAGES and (turnover is not None or defer_turnover):
                space = os.statvfs(self.directory)
                if (size + len(raw) > self.retained_limit()
                        or space.f_bavail * space.f_frsize - 2 * len(raw) < MIN_FREE_BYTES):
                    raise ContractError("intake_capacity_reached")
                # Full validation happens before any retirement. Invalid incoming
                # ZIPs cannot force eviction; the old signed identity stays intact.
                if prepared[0] != 'VERIFIED':
                    raise ContractError(prepared[1])
                if defer_turnover:
                    raise _TurnoverRequired()
                from executor.rejected_retention_v1 import retire_one_unreferenced
                retire_one_unreferenced(self, c, turnover)
                usage = retention_usage(c)
                count, size = usage["active_packages"], usage["total_retained_bytes"]
            # Retirement can create a durable recovery copy before this INSERT.
            # Recheck that coexistence against the same physical reservation.
            self.reserve_retained_write(c, usage, len(raw))
            space = os.statvfs(self.directory)
            if (count >= MAX_STORED_PACKAGES or size + len(raw) > self.retained_limit()
                    or space.f_bavail * space.f_frsize - 2 * len(raw) < MIN_FREE_BYTES):
                raise ContractError("intake_capacity_reached")
            self.event(c, receipt, "RECEIVED")
            status, reason, checks = prepared
            c.execute("INSERT INTO packages VALUES(?,?,?,?,?,?,?,?)",
                      (digest, manifest["producer_id"], receipt, status, reason,
                       json.dumps(checks), canonical(manifest), raw))
            self.event(c, receipt, status, reason)
        return {"receipt_id": receipt, "manifest_sha256": digest, "status": status,
                "reason": reason, "checks": checks, "duplicate": False}

    def research_result(self, raw):
        return receive_result(self.connect, raw, self.key,
            capacity=self.research_result_capacity, full_retained_usage=retention_usage,
            full_retained_limit=(self.research_result_capacity.full_retained_bytes
                if isinstance(self.research_result_capacity, ResultCapacity) else MAX_STORED_ARCHIVE_BYTES))

    def summary(self, raw):
        value = strict_json(raw)
        if type(value) is dict and type(value.get("schema_version")) is int and value["schema_version"] == 2:
            validate_summary_v2(value)
            return receive_summary_v2(self.connect, raw, self.key(value["producer_id"]))
        validate_summary(value)
        verify(value, self.key(value["producer_id"]))
        digest = identity_hash(value)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT digest FROM summaries WHERE producer=? AND date=?",
                            (value["producer_id"], value["date"])).fetchone()
            if old:
                if old[0] != digest:
                    raise ContractError("summary_date_conflict")
                return {"receipt_id": "daily-" + digest, "status": "VERIFIED", "duplicate": True}
            try:
                c.execute("INSERT INTO summaries VALUES(?,?,?,?,?)", (value["producer_id"], value["date"],
                          value["nonce"], digest, raw))
            except sqlite3.IntegrityError as e:
                if (getattr(e, 'sqlite_errorcode', None) == sqlite3.SQLITE_CONSTRAINT_TRIGGER
                        and str(e) == 'producer_new_writes_frozen'):
                    raise ContractError('producer_new_writes_frozen') from None
                raise ContractError("summary_replay") from e
        return {"receipt_id": "daily-" + digest, "status": "VERIFIED", "duplicate": False}

    def mark_dryrun(self, digest, execution_receipt):
        # Internal executor only; deliberately no HTTP transition or LIVE method.
        required = {"isolation", "market_source", "open", "close", "cancel", "reconcile", "circuit_breaker"}
        if (type(execution_receipt) is not dict or not required.issubset(execution_receipt)
                or execution_receipt["isolation"] != "PASS"
                or any(execution_receipt[k] is not True for k in required - {"isolation", "market_source"})
                or not execution_receipt["market_source"]):
            raise ContractError("dryrun_execution_evidence_required")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT status FROM packages WHERE digest=?", (digest,)).fetchone()
            if not row or row[0] != "VERIFIED":
                raise ContractError("verified_package_required")
            c.execute("UPDATE packages SET status='DRYRUN',reason='' WHERE digest=?", (digest,))
            self.event(c, "package-" + digest, "DRYRUN", sha256(canonical(execution_receipt)))
        return {"receipt_id": "package-" + digest, "status": "DRYRUN", "live": False}
