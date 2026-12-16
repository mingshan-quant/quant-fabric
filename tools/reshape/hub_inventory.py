"""Read-only inventory. Run on the host with a local ledger directory, no API client."""
import hashlib
import json
import re
import sqlite3
import stat
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def utc(value):
    stamp = re.sub(r"([+-]\d\d):(\d\d)$", r"\1\2", value.replace("Z", "+0000"))
    pattern = "%Y-%m-%dT%H:%M:%S" + (".%f" if "." in stamp else "") + "%z"
    instant = datetime.strptime(stamp, pattern)
    require(instant.tzinfo, "missing timezone")
    return instant.astimezone(timezone.utc)


def file(path):
    info = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1, "non-physical input")
    return path


def read(path):
    with file(path).open("rb") as stream:
        body = stream.read(4_000_001)
    require(0 < len(body) <= 4_000_000, "file size")
    return body


def query(db, sql, args=()):
    deadline = time.monotonic() + 2
    with closing(sqlite3.connect(file(db).as_uri() + "?mode=ro", uri=True, timeout=.15)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 500)
        rows = conn.execute(sql, args).fetchmany(10001)
        require(len(rows) <= 10000, "inventory truncated")
        return rows


def snapshot(folder):
    db = folder / "consumer.sqlite3"
    intake = folder.parent / "research_intake_v1/intake.sqlite3"
    writer, = query(db, """SELECT digest,run_id,record FROM runs WHERE status='RUNNING'
        AND json_extract(record,'$.mode')='LIVE' LIMIT 2""")
    package, run, record = writer
    record = json.loads(record)
    require(re.fullmatch("[a-f0-9]{64}", package) and record["package_sha256"] == package
            and record["run_id"] == run, "writer mismatch")
    scope = record["account_gate_scope"]
    require(scope["environment"] == "LIVE", "wrong environment")
    identity = canonical([scope["environment"], scope["exchange"], scope["account_id"]]).decode()
    pub = query(db, """SELECT p.revision,p.revision_sha256,r.body FROM live_rule_publications p
        LEFT JOIN live_rule_revisions r USING(scope,revision,revision_sha256)
        WHERE p.scope=? AND p.run_id=? ORDER BY p.revision""", (identity, run))
    prior = {package}
    for seq, pin, body in pub:
        doc = json.loads(body)
        require(sha(canonical(doc)) == pin and doc["revision"] == seq and doc["writer_run_id"] == run
                and doc["writer_package_sha256"] == package, "invalid revision")
        prior.update(rule["package_sha256"] for rule in doc["rules"])
    require(pub, "no publication")
    control = folder / package / "control"
    gate = json.loads(read(control / "entry_gate.json"))
    require(gate["live_rule_revision_sha256"] == pin and gate["live_rule_execution"] == "SIGNED_NET_TARGET_V1"
            and read(control / "rule-revisions" / (pin + ".json")) == body.encode(), "pin mismatch")
    raw = read(folder / package / "state/loaded_runtime.json")
    loaded = json.loads(raw)
    require(loaded["run_id"] == run and loaded["package_sha256"] == package
            and loaded["dry_run"] is False, "runtime mismatch")
    rules = doc["rules"]
    active = [r for r in rules if r.get("exit_only_carry") is not True]
    require(active and len({r["package_sha256"] for r in rules}) == len(rules), "empty or duplicated")
    first, end = min(utc(r["expires_at"]) for r in active), max(utc(r["expires_at"]) for r in active)
    require(utc(gate["live_rule_entry_until"]) == first, "deadline mismatch")
    candidates = query(intake, """SELECT digest,status,json_type(manifest,'$.test'),
        json_extract(manifest,'$.expires_at') FROM packages WHERE status IN ('VERIFIED','DRYRUN')
        AND length(archive)>0 ORDER BY digest""")
    runs = query(db, "SELECT digest,status,json_extract(record,'$.mode') FROM runs ORDER BY digest")
    require(len(runs) == len({r[0] for r in runs}), "duplicate run")
    prepared = {k for k, state, mode in runs if state == "PREPARED" and mode == "LIVE"}
    receipts = folder / "live_entry_receipts"
    require(receipts.resolve(strict=True) == receipts and receipts.is_dir(), "receipt root")
    def receipt(key):
        require(re.fullmatch(r"[a-f0-9]{64}", key), "digest")
        try:
            file(receipts / (key + ".json"))
            return True
        except FileNotFoundError:
            return False
    beyond = []
    for key, status, test, expiry in candidates:
        if key not in prior and expiry and utc(expiry) > end:
            beyond.append([key, status, test, key in prepared, receipt(key)])
    external = prepared - prior
    versions = {k: v for k, v in loaded.items() if "version" in k and isinstance(v, str)
                and re.fullmatch(r"[0-9.]+", v)}
    return dict(revision=seq, revision_sha256=pin, loaded_sha256=sha(raw),
                loaded_versions=versions or "UNKNOWN", source=loaded.get("account_gate_source_commit", "UNKNOWN"),
                ordinary=len(active), exit_only=len(rules)-len(active), first_expiry=first.isoformat(),
                last_expiry=end.isoformat(), intake=len(candidates), past=len(prior),
                prepared_live=len(prepared), other_prepared_live=len(external),
                other_with_receipt=sum(map(receipt, external)), beyond=len(beyond),
                beyond_test=sum(tag == 'true' for _, _, tag, _, _ in beyond),
                beyond_live=sum(tag == 'false' for _, _, tag, _, _ in beyond),
                beyond_unknown=sum(tag not in ('true', 'false') for _, _, tag, _, _ in beyond),
                possible_prepared=sum(ready and admitted for _, _, _, ready, admitted in beyond),
                evidence=sha(canonical([candidates, runs, beyond])))


if __name__ == "__main__":
    obj = snapshot(Path(sys.argv[1]))
    require(obj == snapshot(Path(sys.argv[1])), "snapshot changed")
    print(json.dumps(obj, sort_keys=True))
