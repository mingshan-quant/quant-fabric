# R40 ranking hold-band development probe

Original cloud GPT experiment, 2026-12-01 JST. This commit preserves development evidence only and is not a deployment or live-trading candidate. No main-branch merge is requested.

Source main: a0319b12fa62d6a9d1ff74bc9c3a2372904f8943. Before fetching outcomes the isolated research context chose a fixed six-coin set, lagged 24-hour momentum and one buy/hold-band alternative. Decisions use 01:00/09:00/17:00 UTC, a fully closed input ending at least eight hours earlier. The exact evaluated interval is 2025-12-01T01:00Z to 2026-01-31T17:00Z, 185 paired periods.

Each arm starts at 10,000 USDT and targets +49%/-49% of after-cost equity. A holds the first/last-ranked coin; B retains an existing leg while it remains among the first/last two. Same-coin opposing legs are forbidden. Commission is a 14 bp-per-side model assumption and execution-price displacement 5 bp. Real historical funding timestamps, rates and settlement mark prices are used. These are estimated execution costs, not account fills or a full liquidity/filter model.

inputs.json lists all 30 fixed public requests and hashes of the saved provider-row JSON. Klines and mark klines each contain 1,536 one-hour rows per coin; funding contains 192 settlement rows per coin. Source request rows are available from those public endpoints; archive material is not duplicated in Git. To rerun, place the corresponding JSON {endpoint,args,rows} files alongside probe.py and verify the listed hashes. Run `python probe.py` with NumPy. It writes result.json and book.json.

The committed result is the original output. Both arms lost money; no holdout was opened and neither arm qualifies for promotion. Preserve the negative coordinate and its cost breakdown. Reopen only under a new registered mechanism, new evidence window or verified different cost conditions. The hold-band method can be tested as a new challenger on a different already-promising signal; this result does not establish a universal improvement. The separate Decimal cash-book check by the same researcher agreed within 1e-7 USDT; that is a second implementation, not independent-person approval.

External mechanism source: https://www.nber.org/papers/w20721 (equity cost mitigation; it does not prove crypto profitability). Binance endpoint definitions: https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data .
