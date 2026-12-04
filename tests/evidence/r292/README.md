# R292 isolated fixed-intent comparison

Run in a disposable environment with Python and openssl:

    python3 tests/evidence/r292/R292_PARALLEL.py tests/evidence/r292/R292_WORKER.py tests/evidence/r292/R292_UNIFIED.py

Three processes use separate temporary local TLS servers and fixed synthetic
requests. A models the R289 prototype's caller-selected per-request marker;
it is not the existing production guard. B uses one fixed marker per state
directory and the existing identity field names. C intentionally writes
after sending. Race contenders in each process are threads, not a cross-process
race. The crash test kills only its own test process. The write-failure test
injects an exception; it is not a physical disk failure. All traffic is
loopback and the temporary certificate is not an account credential.

R292_COMPARE.json retains the first failed harness run: bytes could not be
serialized to JSON. R292_COMPARE_FINAL.json is an intermediate run whose
marker enumeration omitted per-request files. FINAL2 fixes both, and LINUX
is the same corrected code in network-disabled Freqtrade 2026.11 image
0aca0d03bcdd, Python 3.14.10. The server stderr can include BrokenPipe when a
test deliberately closes a connection.

The code is a research prototype only. It does not integrate the original
guard, receipt resolution, schema enforcement, live strategy or account,
and does not establish a safe automatic recovery path after uncertainty.
