# R280 parent death and in-flight request experiment

Run in a disposable checkout: PYTHONPATH=. python3 tests/evidence/r280/R280_CRASH.py

All requests go to a temporary loopback server. A kills the direct request
process after it has written an intent. B kills the parent while its child
request remains in flight and the intent exists. C does the same without an
intent. The harness restarts a collector, records actual loopback requests,
and explicitly terminates only the test children it created. A and B block
repeated requests; the B child survives parent death until the harness
terminates it. C issues two more requests. The original JSON records process
states and results. This is an isolated experiment, not a production recovery
implementation.
