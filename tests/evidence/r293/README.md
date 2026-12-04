# R293 isolated cross-process marker experiment

Run in a disposable checkout with Python and openssl:

    python3 tests/evidence/r292/R292_PARALLEL.py tests/evidence/r293/R293_WORKER.py tests/evidence/r292/R292_UNIFIED.py

A, B and C run in parallel processes with separate local TLS servers and
temporary state directories. Within each variant, two independently spawned
processes start against the same directory. A uses a per-request marker, B
uses a fixed marker and exclusive file creation, and C deliberately sends
before marker creation. C's race is synchronized after sending to make that
failure deterministic. The mid-write case creates and fsyncs an empty marker
then immediately exits; a restart tries a new request identity. It simulates a
process crash, not power loss. Only local test processes are terminated.

The Linux JSON is from network-disabled Freqtrade 2026.11 image 0aca0d03bcdd,
Python 3.14.10. These prototypes are not the existing production guard and
do not establish original receipt recovery or authorize deployment. Some
server stderr can contain BrokenPipe from deliberate test disconnections.
