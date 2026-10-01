"""Builder-side runtime check for the process-scoped offline metadata loader."""

import asyncio
import json

import ccxt
import ccxt.async_support as ccxt_async


async def run():
    exchange = ccxt_async.binanceusdm({"enableRateLimit": True})
    try:
        markets = await exchange.load_markets(reload=True)
        row = markets.get("BNB/USDT:USDT") or {}
        if not row or row.get("symbol") != "BNB/USDT:USDT":
            raise RuntimeError("offline_market_not_loaded")
        blocked = ""
        try:
            await exchange.fetch_time()
        except Exception as exc:
            blocked = str(exc)
        if "qf_offline_metadata_network_forbidden" not in blocked:
            raise RuntimeError("network_kill_switch_not_enforced:" + blocked[:200])
        print(json.dumps({
            "status": "pass",
            "ccxt": ccxt.__version__,
            "market_symbol": row.get("symbol"),
            "market_id": row.get("id"),
            "network_blocked": True,
        }, sort_keys=True))
    finally:
        await exchange.close()


asyncio.run(run())
