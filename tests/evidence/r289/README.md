# R289 unified public-fetch research prototype

Run in a disposable checkout with Python and openssl:

    python3 tests/evidence/r289/R289_RUN.py tests/evidence/r289/R289_TEST.py tests/evidence/r289/R289_UNIFIED.py
    python3 tests/evidence/r289/R289_RUN.py tests/evidence/r289/R289_CRASH.py tests/evidence/r289/R289_UNIFIED.py

Only a local TLS test server and temporary self-signed test certificate are
used. The DNS function is injected; it is not a real DNS test. The crash
test kills only its own test process and checks that its temporary intent
prevents a second request. TEST2 retains the failed first integrated run:
the test server backlog was too small for the concurrent fixture. TEST5 and
the Linux files use the corrected server backlog. Linux runs used a
network-disabled Freqtrade 2026.11 image 0aca0d03bcdd and Python 3.14.10.

This is not production code. It lacks the original system's exact signed
intent and guard integration, real DNS and address behavior, real exchange
inputs, complete deadline and TLS failure coverage, and the frozen A/B/C
same-data comparison. Do not deploy or claim it passes R289.
