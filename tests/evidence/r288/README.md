# R288 simulated multi-address connect

Run python3 tests/evidence/r288/R288_CONNECT.py. All connect outcomes are
injected time simulations; this script makes no network connections. A
uses a per-address timeout, B shares one total deadline, and C races daemon
threads without cancelling remaining attempts. B times out blackholes
within the shared deadline and reaches the second simulated address after
the first fails. C leaves threads running. Closing is a recorded simulation,
not proof of socket closure. Linux output ran in the network-disabled
Freqtrade 2026.11 image 0aca0d03bcdd with Python 3.14.10. Real DNS, TCP,
TLS and production recovery remain unproven.
