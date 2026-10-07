# Real offline Backtesting core: bounded source assessment

Fixed official source reviewed: freqtrade/freqtrade commit
1f394eaebc2f46a83d26971388628707802f8602 (2026.9).
Source identities are in backtest-source-identities.json; they are original
Git blob/SHA256/size bindings, not results of an executed backtest.

The smallest useful real-core entry is:

```python
bt = Backtesting(fixed_config, exchange=qualified_offline_exchange)
bt._set_strategy(bt.strategylist[0])
processed = bt.strategy.advise_all_indicators(fixed_pair_frames)
result = bt.backtest(processed=deepcopy(processed),
                     start_date=fixed_start, end_date=fixed_end)
```

This is the actual core used by official `test_backtest_one`, lines 818–845 of
tests/optimize/test_backtesting.py. That test uses `patch_exchange` and installed
strategy resolution, then checks the complete result DataFrame. The core
constructor at backtesting.py132 accepts `exchange=`; supplying an offline
adapter avoids its `ExchangeResolver.load_exchange` branch at174–176. Passing
no exchange would construct a real resolver path and is not our proposed route.
An adapter is a synthetic exchange fixture, not a live bot or an authoritative
market snapshot. Unexpected adapter methods must fail instead of forwarding.

The official conftest.py220–260 `patch_exchange` binds validation, timeframes,
markets, precision, supported modes, fees and CCXT initialization. It is test
infrastructure; importing/running the whole repository suite is unnecessary and
not done. The successor should version a small explicit fixture adapter for the
real installed core, retaining core/strategy methods rather than mocking them.
Backtesting itself initializes DataProvider, pairlist, wallets, in-memory
LocalTrade/PairLocks and database-disable behavior; these are part of the core
closure and must be verified. Calling LocalTrade.calculate_profit alone skips
that closure and is insufficient for full strategy comparison.

For futures funding, official
`test_backtest_one_detail_futures_funding_fees` (1173–1264) supplies trading/margin
mode, candle type, leverage maintenance, fee, finite whitelist and detail data.
It loads funding/mark/detail fixtures, calls real `backtest`, observes funding
updates and asserts native trades/orders/funding. Its expected funding depends
on maximum position size. A constant final funding value cannot stand in for
that timeline. Its entry/position methods are patched for that particular test;
those patches must not replace the user's fixed strategy in a comparison.

Proposed successor, not implemented or qualified in r1:

1. Bind both installed Backtesting sources, exported schema, selected adapter
   closure and the exact same strategy/config/fee/funding/timestamp data.
   Disable persistent cache and leave research originals untouched.
2. Run the real core with finite synthetic market metadata and mark/funding
   timelines, no ExchangeResolver/CCXT/livebot/network. Keep all per-trade and
   per-order native exports, rejected/timeouts/left-open handling and cost
   decomposition; compare versions with explicit tolerances and missing-field
   rejection. Native changed semantics must remain a difference, not a pass.
3. Measure separately cold import, strategy preparation, one full core run and
   repeated fixed-size core batches. Record actual OS peak, elapsed and new
   output storage for each stratum. Refuse to infer a daily rate from a single
   small sample, micro case count, free disk or available RAM.
4. Worker 2026.9 installation/profile, its actual offline OS isolation and the
   existing controlled handler integration remain onsite dependencies. D is
   reported as disk0's non-system partition on the same NVMe, not an independent
   physical disk. SYSTEM PATH Git is reported absent. These reports are not
   Cloud measurements or admission to run new research.

The Cloud branch delivers a callable micro candidate and this assessed
successor entry. Full core execution, user strategy equivalence, funding
timeline equivalence, tiered throughput and daily capacity are NOT_RUN. No
signature, resource balance or production qualification is created here.
