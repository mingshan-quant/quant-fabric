# R279 bounded-process public request experiment

Run: python3 tests/evidence/r279/R279_BENCH.py

The three alternatives run concurrently against a loopback server. Each
makes 30 sequential simulated 503 responses with a 20 ms server delay, then
faces the same slowly delivered header. A is a direct request, B runs the
request in a child with an absolute deadline and explicitly kills and reaps
it, C stops waiting on a still-running thread. The server responses are fixed
fixtures. Child CPU and peak RSS are reported separately; timings include
local contention and are not a live throughput forecast. A production guard
would block repeated 503 requests, so the 30 calls measure only overhead.
No exchange, account credential, persistent request identity or recovery
mechanism is used. This is an experiment, not production code.
