# R290 synthetic candle data validation comparison

The script generates identical synthetic 675-candle inputs, including padded
120 KB and 2 MB JSON, malformed values, order errors and a simulated 429. Input
hashes are in each JSON output. Three variants ran concurrently in isolated,
network-disabled Freqtrade 2026.11 image 0aca0d03bcdd, Python 3.14.10 and
ccxt 4.5.94. B uses the existing SDK parser and existing page-merge guard. A
models only the HTTP JSON stage, not the complete existing pipeline; the
existing downstream guard must not be credited as a new improvement. C is an
intentionally unsafe empty-data fallback.

R290_DATA_FIRST.py and R290_A_FIRST.json preserve the first baseline error:
that version accidentally allowed NaN/Infinity whereas the real fetch rejects
them. R290_DATA.py corrects the baseline. The FINAL JSON files were generated
with that same corrected script. This is synthetic data and offline parsing;
it does not prove a strategy was loaded, a network response was supplied, or
any real return. The original R168 historical evidence remains separately
preserved and is not recreated here.
