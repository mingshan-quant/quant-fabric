"""W27 offline wallet-evidence sidecar (#1240 F-15, #1315). Standard library only: no network, no venue
reader, no key material, no production path. Callers hand in receipt bytes, parsed rows and a store dir.

Known from the existing wallet entry: venue-returned wallet rows (name, active, USDT-quoted balance),
source pins (endpoint, received_at, bytes, sha256) with private bodies, a USD-M basis label, asset-row
counts. UNKNOWN there: Binance account identity, per-asset valuation, transfer initiator, external-flow
coverage, other-product settlement, whole-account valuation.
Entry gap: detail originals are named by the package digest alone and opened O_EXCL, so a package keeps
one point forever (a failed capture blocks it too); neither account nor time is in the key. Here an
original is keyed by (account, package, first received_at ms); the old entry, originals and cursors stay.
"""
from base64 import b64decode
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import os
import re
import tempfile

SCHEMA = "qf.wallet-evidence-shadow.v1"
WALLET_BALANCE = "/sapi/v1/asset/wallet/balance"
QUOTE_ASSET = "USDT"
GUARD_MS = 1000  # inside +/-1000 ms of a snapshot it is unproven whether the snapshot holds a leg
SPLIT_KINDS = frozenset({"FEE", "FUNDING", "PNL"})  # already inside balances: reported, never deducted
KINDS = SPLIT_KINDS | {"INTERNAL", "EXTERNAL"}
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
HEX64 = re.compile(r"[0-9a-f]{64}")


class EvidenceError(ValueError):
    """Malformed or conflicting input, coded W27_*."""


def _dec(value):
    try:
        amount = Decimal(value) if type(value) is str else None
    except InvalidOperation:
        amount = None
    if (amount is None or not amount.is_finite() or amount.copy_abs() >= Decimal("1e20")
            or amount.as_tuple().exponent < -18):
        raise EvidenceError("W27_AMOUNT")
    return amount


def _ms(text):
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        at = None
    if at is None or at.utcoffset() is None or at < EPOCH:
        raise EvidenceError("W27_OBSERVED_AT")
    return (at - EPOCH) // timedelta(milliseconds=1)


def _day(ms):
    return (EPOCH + timedelta(milliseconds=ms)).date().isoformat()


def _receipt(raw):
    """Existing receipt shape; every source must carry its original body matching its own pin."""
    try:
        receipt = json.loads(raw)
        package, sources = receipt["selected_package_sha256"], receipt["sources"]
        bodies = [b64decode(source["body_base64"], validate=True) for source in sources]
    except (TypeError, ValueError, KeyError):
        raise EvidenceError("W27_RECEIPT") from None
    if type(package) is not str or not HEX64.fullmatch(package) or not bodies:
        raise EvidenceError("W27_RECEIPT")
    for source, body in zip(sources, bodies):
        if source.get("bytes") != len(body) or source.get("sha256") != hashlib.sha256(body).hexdigest():
            raise EvidenceError("W27_SOURCE_PIN")
    return package, sources, bodies


def seal(root, account, raw):
    """Append one original under (account, package, first received_at ms). Same point and bytes:
    DUPLICATE, no new entry. Same point, other bytes: refused; a sealed file is never replaced."""
    if type(account) is not str or not HEX64.fullmatch(account):
        raise EvidenceError("W27_KEY")
    if type(raw) is not bytes:
        raise EvidenceError("W27_RECEIPT")
    package, sources, _ = _receipt(raw)
    observed = min(_ms(source.get("received_at")) for source in sources)
    folder = os.path.join(root, account, package)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    final, digest = os.path.join(folder, f"{observed:015d}.json"), hashlib.sha256(raw).hexdigest()
    handle, pending = tempfile.mkstemp(prefix=".pending-", dir=folder)
    try:
        with os.fdopen(handle, "wb") as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
        try:
            os.link(pending, final)  # atomic create-only publish
            status = "SEALED"
        except FileExistsError:
            with open(final, "rb") as sealed:
                if hashlib.sha256(sealed.read()).hexdigest() != digest:
                    raise EvidenceError("W27_SAME_POINT_DIFFERENT_CONTENT") from None
            status = "DUPLICATE"
    finally:
        os.unlink(pending)
    directory = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    return {"status": status, "new_entries": int(status == "SEALED"), "account": account,
            "package": package, "observed_ms": observed, "bytes": len(raw), "sha256": digest}


def snapshot(raw):
    """Wallet rows of one receipt. The existing shape has no per-asset valuation, so assets stay None."""
    _, sources, bodies = _receipt(raw)
    found = [(source, body) for source, body in zip(sources, bodies) if source.get("endpoint") == WALLET_BALANCE]
    if len(found) != 1:
        raise EvidenceError("W27_WALLET_SOURCE")
    rows, wallets = json.loads(found[0][1]), {}
    for row in rows if type(rows) is list else ():
        name = row.get("walletName") if type(row) is dict else None
        if type(name) is not str or not name or name in wallets:
            raise EvidenceError("W27_WALLET_ROWS")
        wallets[name] = {"balance": format(_dec(row.get("balance")), "f"), "assets": None}
    if not wallets:
        raise EvidenceError("W27_WALLET_ROWS")
    return {"observed_ms": _ms(found[0][0].get("received_at")), "wallets": wallets}


def _rows(page):
    if "rows" in page:
        return page["rows"] if type(page["rows"]) is list else None
    return [] if type(page.get("total")) is int and page["total"] == 0 else None  # explicit empty total


def _coverage(stream, lo, hi, reasons, gaps):
    """Pages 1..k contiguous; a declared total met or an empty tail page; [lo, hi] covered in time."""
    pages, first, last = stream.get("pages"), stream.get("from_ms"), stream.get("to_ms")
    if type(first) is not int or type(last) is not int or type(stream.get("name")) is not str:
        raise EvidenceError("W27_STREAM_SCHEMA")
    for a, b in ((lo, min(first - 1, hi)), (max(last + 1, lo), hi)):
        if a <= b:
            gaps.append([stream["name"], a, b])
            reasons.add("W27_TIME_GAP")
    if (type(pages) is not list or not pages or any(type(page) is not dict for page in pages)
            or [page.get("page") for page in pages] != list(range(1, len(pages) + 1))
            or any(type(page["page"]) is not int for page in pages)):  # True == 1 is no page number
        reasons.add("W27_PAGE_MISSING")
        return []
    if any("total" in page and (type(page["total"]) is not int or page["total"] < 0) for page in pages):
        reasons.add("W27_PAGE_TOTAL_INVALID")
        return []
    rows = [_rows(page) for page in pages]
    if None in rows:
        reasons.add("W27_PAGE_ROWS_MISSING")
        return []
    flat = [row for page_rows in rows for row in page_rows]
    for row in flat:
        _leg(row)
    if any(not first <= row["time"] <= last for row in flat):
        reasons.add("W27_ROW_OUTSIDE_COVERAGE")  # a row past its own declared span cannot fill a page total
    unique = {(row["wallet"], row["kind"], row["id"]) for row in flat}
    if len(unique) != len(flat):
        reasons.add("W27_ROW_DUPLICATE")  # a repeated row or page inside one stream never fills a total
    totals = {page["total"] for page in pages if "total" in page}
    if totals and (len(totals) != 1 or len(unique) not in totals):
        reasons.add("W27_PAGE_TOTAL_MISMATCH")
    elif not totals and rows[-1]:
        reasons.add("W27_PAGE_TAIL_NOT_EMPTY")
    return flat


def _leg(row):
    if (type(row) is not dict or type(row.get("time")) is not int
            or not all(type(row.get(key)) is str and row[key] for key in ("wallet", "kind", "id", "asset"))
            or row["kind"] not in KINDS):
        raise EvidenceError("W27_ROW_SCHEMA")
    _dec(row.get("amount"))


def _same(a, b):
    """Exact structural equality: True is not 1 and 1 is not 1.0, so only an exact copy is a replay."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return all(type(k) is str for k in a) and a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if type(a) in (list, tuple):
        return len(a) == len(b) and all(map(_same, a, b))
    return a == b


def _total(snap, reasons):
    wallets = snap.get("wallets")
    if type(wallets) is not dict or not wallets:
        raise EvidenceError("W27_WALLET_ROWS")
    total = Decimal(0)
    for row in wallets.values():
        balance, assets = _dec(row.get("balance")), row.get("assets")
        if (type(assets) is not list
                or any(type(a) is not dict or type(a.get("asset")) is not str or not a["asset"] for a in assets)
                or len({a["asset"] for a in assets}) != len(assets)
                or sum((_dec(a.get("value")) for a in assets), Decimal(0)) != balance):
            reasons.add("W27_PER_ASSET_VALUATION_UNPROVEN")  # per-coin evidence absent or not summing
        total += balance
    return total


def reconcile(start, end, streams, required, guard_ms=GUARD_MS):
    """Net = wallet-total change minus valued net external flow, within the declared streams only.
    Fees, funding and PnL already sit in the balances and are never deducted again. Any gap gives
    UNKNOWN; attribution is always UNKNOWN here (no run/strategy/order linkage, never AI)."""
    if type(guard_ms) is not int or guard_ms < GUARD_MS:
        raise EvidenceError("W27_GUARD")  # a narrower band would date unproven legs
    t0, t1 = start.get("observed_ms"), end.get("observed_ms")
    if type(t0) is not int or type(t1) is not int or not t0 + 2 * guard_ms < t1:
        raise EvidenceError("W27_WINDOW")
    if (type(streams) not in (list, tuple) or type(required) not in (list, tuple)
            or any(type(stream) is not dict or type(stream.get("name")) is not str for stream in streams)
            or any(type(name) is not str or not name for name in required)):
        raise EvidenceError("W27_STREAM_SCHEMA")  # a one-shot iterator would be drained by the name check
    declared, reasons, gaps, legs = set(required), set(), [], {}
    if not declared or not declared <= {stream["name"] for stream in streams}:
        reasons.add("W27_STREAM_MISSING")
    seen = {}
    for stream in streams:
        if stream["name"] not in declared:
            reasons.add("W27_STREAM_UNDECLARED")  # outside declared_streams a stream may not move the net
        if stream["name"] in seen:
            if _same(seen[stream["name"]], stream):
                continue  # a whole-stream replay adds nothing
            reasons.add("W27_STREAM_CONFLICT")  # one name, two contents: neither copy proves its coverage
        for row in _coverage(stream, t0 - guard_ms, t1 + guard_ms, reasons, gaps):
            if not _same(legs.setdefault((row["wallet"], row["kind"], row["id"]), row), row):
                reasons.add("W27_RECORD_CONFLICT")  # replayed identity with other content
        seen.setdefault(stream["name"], stream)
    with localcontext() as context:
        context.prec = 64
        delta = _total(end, reasons) - _total(start, reasons)
        if set(start["wallets"]) != set(end["wallets"]):
            reasons.add("W27_WALLET_SET_CHANGED")
        external, split, internal, pairs = Decimal(0), {}, {}, {}
        for row in legs.values():  # each record is dated by its own millisecond, never by its page
            moment, kind, amount = row["time"], row["kind"], _dec(row["amount"])
            interior = t0 + guard_ms < moment < t1 - guard_ms
            if not t0 - guard_ms <= moment <= t1 + guard_ms:
                continue
            elif row["wallet"] not in start["wallets"] or row["wallet"] not in end["wallets"]:
                reasons.add("W27_LEG_WALLET_UNTRACKED")  # a snapshot cannot hold this leg, fee/funding/PnL too
            elif kind in SPLIT_KINDS:
                if interior:
                    key = f"{kind}|{row['asset']}"
                    split[key] = split.get(key, Decimal(0)) + amount
            elif not interior:
                reasons.add("W27_GUARD_BAND")
            elif kind == "EXTERNAL":
                value = row.get("value", row["amount"] if row["asset"] == QUOTE_ASSET else None)
                if value is None:
                    reasons.add("W27_EXTERNAL_VALUE_MISSING")
                elif (_dec(value) != amount if row["asset"] == QUOTE_ASSET
                      else (_dec(value) > 0) - (_dec(value) < 0) != (amount > 0) - (amount < 0)):
                    reasons.add("W27_EXTERNAL_VALUE_CONFLICT")  # valuation contradicts the leg itself
                elif row["asset"] != QUOTE_ASSET:
                    reasons.add("W27_EXTERNAL_VALUE_UNPROVEN")  # a row's own value is no independent price
                else:
                    external += _dec(value)
            else:
                pairs.setdefault(row["id"], []).append(row)
                key = f"{_day(moment)}|{row['wallet']}|{row['asset']}"
                internal[key] = internal.get(key, Decimal(0)) + amount
        for group in pairs.values():
            a, b = group[0], group[-1]
            if (len(group) != 2 or a["wallet"] == b["wallet"] or a["asset"] != b["asset"]
                    or _dec(a["amount"]) + _dec(b["amount"]) or not _dec(a["amount"])
                    or abs(a["time"] - b["time"]) > guard_ms):
                reasons.add("W27_INTERNAL_UNPAIRED")  # a lone leg may be external: never offset
        net = "UNKNOWN" if reasons else format(delta - external, "f")
    return {"schema": SCHEMA, "status": "UNKNOWN" if reasons else "READ", "reasons": sorted(reasons),
            "gaps": gaps, "scope": "DECLARED_STREAMS_ONLY", "declared_streams": sorted(declared),
            "net_usdt": net, "attribution": "UNKNOWN",
            "split_not_deducted": {k: format(v, "f") for k, v in sorted(split.items())},
            "internal_by_day": {k: format(v, "f") for k, v in sorted(internal.items())}}
