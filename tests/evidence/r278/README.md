# R278 slow HTTP header test

Run from a disposable checkout with Python 3:

    python3 tests/evidence/r278/R278_HEADER.py

All traffic stays on loopback. A performs the existing urllib request with a
two-second socket timeout; C has no socket timeout. Both are killed after five
seconds by the test harness. B uses a separate process and is killed after
three seconds. This is only a bounded-process experiment; it has not been
integrated with the live request, rate guard, or crash recovery. The handler
sends a header byte every 250 ms. The original output is R278_HEADER.json.
