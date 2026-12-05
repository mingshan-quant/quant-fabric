# R283 deadline comparison

Run in a disposable local environment:

    python3 tests/evidence/r283/R283_SOCKET.py

Four variants run concurrently against a loopback HTTP fixture. A is direct
urllib, B kills and reaps a subprocess after three seconds, C stops waiting
on a live thread, D wraps the connected socket with a common read deadline.
Each receives 30 simulated 503 responses and the same slow-header and
slow-body cases. This tests neither exchange traffic nor live orders.

R283_SOCKET.json is the first run and retains a harness error: a thread's
closure could write a late response into the following case's result. The
corrected script and R283_SOCKET_FINAL.json bind each case separately.
R283_SOCKET_LINUX.json is the corrected script in isolated network-disabled
Freqtrade 2026.11 image 0aca0d03bcdd. D does not prove DNS, TLS handshake,
private network, real exchange behavior, response bounds, or integration with
persistent request identity. It is a prototype, not production code.
