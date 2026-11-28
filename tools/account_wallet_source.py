"""Read the wallet view returned by Binance using the existing account binding."""
from decimal import Decimal, localcontext
import hashlib
import json
import sys

from tools import account_report_source as account

WALLET_BALANCE = "/sapi/v1/asset/wallet/balance"
QUOTE_ASSET = "USDT"


def collect(selected):
    reader, scope, binding, original = account._reader_for(selected)
    rows = reader.read(WALLET_BALANCE, {"quoteAsset": QUOTE_ASSET})
    if type(rows) is not list or not rows:
        raise ValueError("ACCOUNT_REPORT_WALLET_RESPONSE")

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
            balance = account._amount(row["balance"])
            wallets[name] = dict(active=active, balance=str(balance))
            total += balance

    if binding(account.ROOT)[2] != original:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    pin = reader.sources[-1]
    return {
        "schema": "qf.report-wallet-observation.v1",
        "status": "READ",
        "coverage": "VENUE_RETURNED_WALLETS",
        "requested_quote_asset": QUOTE_ASSET,
        "wallets": wallets,
        "reported_wallet_rows_sum": str(total),
        "run_id": scope["run_id"],
        "selected_package_sha256": selected,
        "binding_sha256": hashlib.sha256(original.encode()).hexdigest()
        if type(original) is str else None,
        "source_pin": {key: pin[key] for key in ("endpoint", "received_at", "bytes", "sha256")},
    }


def main():
    try:
        selected, = sys.argv[1:]
        reply = collect(selected)
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, AttributeError) as error:
        reply = {"status": "UNKNOWN", "reason": account._reason(error)}
    print(json.dumps(reply, sort_keys=True))


if __name__ == "__main__":
    main()
