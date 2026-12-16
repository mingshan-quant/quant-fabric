#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -IB
"""One bounded scan of signed forward nominations. Run separately from the live worker."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import sqlite3
import stat
import sys
import time

PUBLISHER = Path("/usr/local/sbin/qf-live-development")
PUBLISHER_SHA256 = "d41fbbda905d80153f5dd459a7bc9c3d6cec77c465020c415f48fe10d57a3710"
STATE = Path("/var/lib/qf-development-dispatch")
POLICY = "09_configs/research_executor_v1/live_development_dispatch.json"
KIND = "FROZEN_DEVELOPMENT_MINIMUM_V1"
HEX = re.compile("[0-9a-f]{64}")
# #1167 / 7605137900. Even an empty additional deny list cannot revoke that decision.
VETO = "c0bdc7d4fbdbaf7b437cd42ace577abc260a82eeb042a248d9e8c8dc0605bbe8"


def need(ok, code):
    if not ok:
        raise ValueError(code)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def private(path, directory=False):
    info = path.lstat()
    need(path.resolve(strict=True) == path and info.st_uid == os.geteuid()
         and not info.st_mode & 0o022 and (stat.S_ISDIR(info.st_mode) if directory else
         stat.S_ISREG(info.st_mode) and info.st_nlink == 1), "dispatch_boundary")


def policy(gate, root, manifest):
    data = gate["_json"](gate["_read"](root / POLICY, 64_000, owner=os.geteuid()))
    need(type(data) is dict and set(data) == {"schema", "publisher_manifest_sha256", "denied"}
         and data["schema"] == "qf.forward-development-dispatch.v1"
         and data["publisher_manifest_sha256"] == manifest and type(data["denied"]) is list
         and all(type(k) is str and HEX.fullmatch(k) for k in data["denied"]), "dispatch_policy")
    return set(data["denied"]) | {VETO}


def queue(root):
    path = root / "14_ledgers/research_intake_v1/intake.sqlite3"
    private(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        # Defer decoding to the per-row boundary, including malformed SQLite TEXT.
        return db.execute(
            "SELECT rowid, CASE WHEN typeof(digest)='text' AND length(CAST(digest AS BLOB))=64 "
            "AND digest NOT GLOB '*[^0-9a-f]*' AND length(digest)=64 THEN digest END, "
            "CAST(manifest AS BLOB) FROM packages WHERE status='VERIFIED' "
            "AND instr(manifest, ?) > 0 ORDER BY rowid", (b'"development-',)).fetchall()


def forward_manifest(gate, raw, now):
    manifest = gate["_json"](raw)
    version = manifest.get("package_version", "")
    if (version.startswith("development-") and manifest.get("test") is True
            and re.fullmatch("QFForward[0-9a-f]{16}", manifest.get("strategy_class", ""))
            and datetime.fromisoformat(manifest["expires_at"].replace("Z", "+00:00")) > now):
        return manifest


def evaluation_binding(gate, path):
    if path.lstat().st_size > 50_000:
        return None
    raw = gate["_read"](path, 50_000, owner=os.geteuid())
    if b"qf.live.development-evaluation.v1" not in raw:
        return None
    item = gate["_json"](raw)
    if type(item) is not dict or item.get("schema") != "qf.live.development-evaluation.v1":
        return None
    freeze = item["freeze_sha256"]
    need(HEX.fullmatch(freeze) and digest(raw) == path.stem, "dispatch_evaluation")
    record = path.parent / (freeze + ".registered.json")
    if not os.path.lexists(record):
        return None
    return freeze, digest(gate["_read"](record, 8192, owner=os.geteuid()))


def nomination(gate, directory, manifest, existing=None, *, db, now):
    """Recover only the exact signed Mini request. Never choose the latest positive result."""
    read = gate["_read"]
    parse = gate["_json"]
    pin = manifest["package_version"].removeprefix("development-")
    need(HEX.fullmatch(pin), "dispatch_nomination")
    files = {name: item["sha256"] for name, item in manifest["files"].items()}
    expiry = manifest["expires_at"]
    boundary = directory / (pin + ".json")
    discovering = False
    if os.path.lexists(boundary):
        raw = read(boundary, 50_000, owner=os.geteuid())
        need(digest(raw) == pin, "dispatch_request_changed")
        request = parse(raw)
        evaluation = request["evaluation_sha256"]
        need(HEX.fullmatch(evaluation), "dispatch_evaluation")
        paths = [directory / (evaluation + ".json")]
        expiry = request["not_after"]
        need(datetime.fromisoformat(expiry.replace("Z", "+00:00")) >=
             datetime.fromisoformat(manifest["expires_at"].replace("Z", "+00:00")), "dispatch_expiry")
    elif existing is not None:
        need(HEX.fullmatch(existing), "dispatch_evaluation")
        paths = [directory / (existing + ".json")]
    else:
        # A capped lifetime cannot be inferred. Without the original nomination,
        # only an exact preimage including the signed expiry can match.
        discovering = True
        paths = directory.glob("*.json")
    for path in paths:
        if not HEX.fullmatch(path.stem):
            continue
        # An unbound directory entry must not put every package in backoff.
        # A named original, and all checks after the pin matches, remain strict.
        issue = "original:" + path.stem
        try:
            candidate = evaluation_binding(gate, path)
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            if not discovering:
                raise
            if not deferred(db, now, issue):
                block(db, now, issue, error)
            continue
        if candidate is None:
            continue
        freeze, registration = candidate
        if discovering and db.execute("SELECT 1 FROM progress WHERE package=? AND failures>0",
                                      (issue,)).fetchone():
            remember(db, now, issue, "RECOVERED")
        value = dict(schema="qf.native.development-package.v1", files=files,
                     strategy_class=manifest["strategy_class"], not_after=expiry,
                     freeze_sha256=freeze, registration_sha256=registration, evaluation_sha256=path.stem)
        if digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()) != pin:
            continue
        original = read(directory / (freeze + ".json"), 50_000, owner=os.geteuid())
        spec = parse(original)
        need(digest(original) == freeze and spec["schema"] == "qf.live.development-freeze.v1"
             and spec["engine"] == "2026.11"
             and spec["pool_realized_drawdown"]["basis"] == "SIMULTANEOUS_CLOSE_MS_V1"
             and all(HEX.fullmatch(spec[k]) for k in ("pool_forward_plan_sha256",
                     "pool_forward_terminal_sha256", "pool_packet_sha256", "pool_result_sha256")),
             "dispatch_forward_scope")
        return value
    raise ValueError("dispatch_nomination_unresolved")


def receipt(gate, target, key, request, manifest):
    raw = gate["_read"](target, 8192, owner=os.geteuid())
    saved = gate["_json"](raw)
    need(saved["kind"] == KIND and saved["package_sha256"] == key
         and saved["schema_version"] == 1 and saved["valid_until"] == manifest["expires_at"]
         and saved["evidence_sha256"] == request["files"]["evidence.json"]
         and saved["original_sha256"] == request["evaluation_sha256"]
         and saved["decision"]["economic_qualification"] == "NOT_GRANTED", "dispatch_conflict")
    return digest(raw)


def publish(gate, root, selected, controller, key, manifest, request, target):
    # Keep status, veto, publisher selection and first write under the original
    # admission lock. Calling the CLI inside this section would reacquire it.
    with controller._admission_publisher(selected[3], "holdout", set()) as (consumer, profile):
        need(callable(getattr(consumer, "_bind_development_request", None)), "dispatch_old_publisher")
        need(consumer.live_entry_receipt_path(key) == target, "dispatch_target")
        controller.holdout_custody_ready(target.parent)
        with consumer.intake.connect() as db:
            row = db.execute("SELECT status, manifest FROM packages WHERE digest=?", (key,)).fetchone()
        need(row and row[0] == "VERIFIED" and gate["_json"](row[1]) == manifest, "dispatch_changed")
        with consumer.connect() as db:
            need(not db.execute("SELECT 1 FROM runs WHERE digest=?", (key,)).fetchone()
                 and not os.path.lexists(consumer.directory / key), "dispatch_existing_run")
        if os.path.lexists(target):
            return "EXISTING", receipt(gate, target, key, request, manifest)
        denied = policy(gate, root, selected[1])
        references = {key, manifest["package_version"].removeprefix("development-"),
                      request["freeze_sha256"], request["registration_sha256"], request["evaluation_sha256"]}
        need(denied.isdisjoint(references), "dispatch_veto")
        proof = consumer.publish_live_holdout(
            key, profile, now=controller.clock(), evaluation_sha256=request["evaluation_sha256"], kind=KIND)
        need(receipt(gate, target, key, request, manifest) == proof, "dispatch_readback")
        return "PUBLISHED", proof


@contextmanager
def exclusive(state):
    private(state, directory=True)
    need(not state.stat().st_mode & 0o077, "dispatch_state_private")
    fd = os.open(state, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = state / "dispatch.sqlite3"
        if os.path.lexists(path):
            private(path)
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("CREATE TABLE IF NOT EXISTS progress (package TEXT PRIMARY KEY, "
                       "result TEXT, failures INTEGER, retry_after INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS events (at INTEGER, package TEXT, "
                       "result TEXT, previous TEXT, receipt TEXT)")
            yield db
    finally:
        os.close(fd)


def remember(db, now, key, result, pin=None):
    old = db.execute("SELECT result,failures FROM progress WHERE package=?", (key,)).fetchone()
    failed = result.startswith("BLOCKED/")
    count = (old[1] + 1 if old else 1) if failed else 0
    retry = now + min(3600, 120 * 2 ** min(count - 1, 5)) if failed else 0
    previous = old[0] if old else None
    with db:
        db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?)", (key, result, count, retry))
        if result != previous:
            db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (now, key, result, previous, pin))
    if result != previous:
        print(("<3>" if failed else "<6>") + json.dumps(dict(at=now, package=key, result=result,
              previous=previous, receipt=pin)), flush=True)


def block(db, now, key, error):
    code = str(error)
    if not isinstance(error, ValueError) or not re.fullmatch("[a-z0-9_]{1,96}", code):
        code = type(error).__name__
    remember(db, now, key, "BLOCKED/" + code)


def deferred(db, now, key):
    row = db.execute("SELECT retry_after FROM progress WHERE package=?", (key,)).fetchone()
    return row and row[0] > now


def rotation(db, rows, receipts):
    """Finish a bounded round before admitting arrivals to the next round."""
    db.execute("CREATE TABLE IF NOT EXISTS rotation (id INTEGER PRIMARY KEY, last INTEGER, "
               "high INTEGER, package TEXT)")
    checkpoint = db.execute("SELECT last, high, package FROM rotation WHERE id = 1").fetchone()
    last, high, previous = checkpoint or (0, 0, None)
    end = rows[-1][0] if rows else 0

    def rank(row):
        # An interrupted publisher may have written its receipt before recording
        # success. Let scan reconcile that file under the usual checks first.
        if previous and row[1] == previous and os.path.lexists(receipts / (previous + ".json")):
            return -1
        return 0 if last < row[0] <= high else 1

    for rowid, package, raw in sorted(rows, key=rank):
        # Keep the original high watermark until we wrap. Extending it on every
        # tick would let a steady stream of arrivals starve earlier retries.
        yield rowid, package, raw, high if last < rowid <= high else end


def scan(gate, root, db, now):
    selected = gate["checked_release"](root)
    denied = policy(gate, root, selected[1])
    receipts = root / "14_ledgers/research_live_consumer_v1/live_entry_receipts"
    private(receipts, directory=True)
    clock = datetime.fromtimestamp(now, timezone.utc)
    for rowid, package, raw, high in rotation(db, queue(root), receipts):
        # Invalid keys must never alias the global "scan" backoff or enter a path.
        key = package if package is not None else f"invalid-row-{rowid}"
        if deferred(db, now, key):
            continue
        attempted = False
        try:
            need(HEX.fullmatch(key), "dispatch_package")
            manifest = forward_manifest(gate, raw, clock)
            if manifest is None:
                continue
            need(not denied.intersection({key, manifest["package_version"].removeprefix("development-")}),
                 "dispatch_veto")
            target = receipts / (key + ".json")
            prior = db.execute("SELECT receipt FROM events WHERE package=? AND receipt IS NOT NULL "
                               "ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
            if os.path.lexists(target):
                raw = gate["_read"](target, 8192, owner=os.geteuid())
                pin = digest(raw)
                need(not prior or prior[0] == pin, "dispatch_receipt_changed")
                if not prior:
                    existing = gate["_json"](raw)["original_sha256"]
                    request = nomination(gate, receipts / "originals", manifest, existing,
                                         db=db, now=now)
                    need(receipt(gate, target, key, request, manifest) == pin, "dispatch_receipt_changed")
                if not prior or db.execute("SELECT 1 FROM progress WHERE package=? AND failures>0",
                                           (key,)).fetchone():
                    remember(db, now, key, "EXISTING", pin)
                continue
            need(not prior, "dispatch_receipt_lost")
            # Commit only scheduling position before either slow operation. A
            # timeout is not a verdict. Retry, veto and receipt state stay keyed
            # by the package digest, never by the intake row number.
            with db:
                db.execute("INSERT OR REPLACE INTO rotation VALUES (1,?,?,?)", (rowid, high, key))
            request = nomination(gate, receipts / "originals", manifest, db=db, now=now)
            attempted = True
            with gate["_controller"](root, selected) as (controller, kind):
                need(kind == KIND, "dispatch_kind")
                status, pin = publish(gate, root, selected, controller, key, manifest, request, target)
            remember(db, now, key, status, pin)
            return
        except Exception as error:
            block(db, now, key, error)
            if attempted:
                return


def tick(gate, root, state, now):
    with exclusive(state) as db:
        if deferred(db, now, "scan"):
            return
        try:
            scan(gate, root, db, now)
        except Exception as error:
            block(db, now, "scan", error)
        else:
            if db.execute("SELECT 1 FROM progress WHERE package='scan' AND failures>0").fetchone():
                remember(db, now, "scan", "RECOVERED")


def main():
    need(len(sys.argv) == 1 and os.geteuid() == 0 and sys.flags.isolated
         and sys.dont_write_bytecode, "dispatch_isolation")
    for parent in PUBLISHER.parents:
        private(parent, directory=True)
    private(PUBLISHER)
    need(digest(PUBLISHER.read_bytes()) == PUBLISHER_SHA256, "dispatch_launcher")
    gate = runpy.run_path(str(PUBLISHER))
    tick(gate, gate["ROOT"], STATE, int(time.time()))


if __name__ == "__main__":
    main()
