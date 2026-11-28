"""Read the wallet view returned by Binance using the existing account binding."""
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
from importlib.util import find_spec
import json
from pathlib import Path
import re
import runpy
import sys

ROOT = Path("/opt/quant-fabric")
WALLET_BALANCE = "/sapi/v1/asset/wallet/balance"
QUOTE_ASSET = "USDT"


def _wallet_amount(value):
    if type(value) is not str:
        raise ValueError("ACCOUNT_REPORT_WALLET_AMOUNT")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("ACCOUNT_REPORT_WALLET_AMOUNT") from None
    if (not amount.is_finite() or amount.copy_abs() >= Decimal("1e20")
            or amount.as_tuple().exponent < -18):
        raise ValueError("ACCOUNT_REPORT_WALLET_AMOUNT")
    return amount


def _reader_for(selected):
    path = ROOT / "06_services/research-executor-v1/readonly-tools/claude_field_exchange_counts.py"
    binding = runpy.run_path(str(path))["_binding"]
    _, scope, original = binding(ROOT)
    if selected != scope["package_sha256"]:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")

    # Use this immutable read-only bundle. The live release supplies identity
    # through the existing Root helper, never Python imports for the wallet GET.
    executor = Path(__file__).resolve().parents[1] / "executor"
    for module, filename in (("executor", "__init__.py"),
                             ("executor.live_credentials_v1", "live_credentials_v1.py"),
                             ("executor.live_venue_v1", "live_venue_v1.py")):
        spec = find_spec(module)
        if spec is None or not spec.origin or Path(spec.origin).resolve() != executor / filename:
            raise ValueError("ACCOUNT_REPORT_WALLET_READER_SOURCE")

    from executor.live_venue_v1 import BinanceReads
    pin = hashlib.sha256((executor / "live_venue_v1.py").read_bytes()).hexdigest()
    reader = BinanceReads(scope["credentials_file"], credential_identity=scope["credentials_identity"])
    return reader, scope, binding, original, pin


def collect(selected):
    reader, scope, binding, original, reader_pin = _reader_for(selected)
    rows = reader.read(WALLET_BALANCE, {"quoteAsset": QUOTE_ASSET})
    if type(rows) is not list or not rows:
        raise ValueError("ACCOUNT_REPORT_WALLET_RESPONSE")
    if len(reader.sources) != 1 or reader.sources[0].get("endpoint") != WALLET_BALANCE:
        raise ValueError("ACCOUNT_REPORT_WALLET_SOURCE_PIN")

    wallets = {}
    names = set()
    with localcontext() as context:
        context.prec = 64
        total = Decimal(0)
        for row in rows:
            name, active = row["walletName"], row["activate"]
            if (type(name) is not str or not name.strip() or name != name.strip()
                    or not name.isprintable() or type(active) is not bool):
                raise ValueError("ACCOUNT_REPORT_WALLET_ROW")
            folded = name.casefold()
            if folded in names:
                raise ValueError("ACCOUNT_REPORT_WALLET_DUPLICATE")
            names.add(folded)
            balance = _wallet_amount(row["balance"])
            wallets[name] = dict(active=active, balance=format(balance, "f"))
            total += balance

    if binding(ROOT)[2] != original:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    pin = reader.sources[0]
    return {
        "schema": "qf.report-wallet-observation.v1",
        "status": "READ",
        "coverage": "VENUE_RETURNED_WALLETS",
        "valuation": "VENUE_REPORTED_WALLET_BALANCE",
        "requested_quote_asset": QUOTE_ASSET,
        "wallets": wallets,
        "reported_wallet_rows_sum": format(total, "f"),
        "run_id": scope["run_id"],
        "selected_package_sha256": selected,
        "reader_module_sha256": reader_pin,
        "binding_record_sha256": hashlib.sha256(original.encode()).hexdigest()
        if type(original) is str else None,
        "source_pin": {key: pin[key] for key in ("endpoint", "received_at", "bytes", "sha256")},
    }


def main():
    try:
        selected, = sys.argv[1:]
        reply = collect(selected)
    except Exception as error:
        reason = str(error)
        if not re.fullmatch(r"ACCOUNT_REPORT_[A-Z0-9_]{1,100}|live_read_[a-z0-9_]{1,100}", reason):
            reason = type(error).__name__
        print(json.dumps({"status": "UNKNOWN", "reason": reason}, sort_keys=True))
        return 2
    print(json.dumps(reply, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
