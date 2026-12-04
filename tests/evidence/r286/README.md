# R286 isolated TLS content and certificate counterexamples

Run: python3 tests/evidence/r284/R284_TLS_RUN.py tests/evidence/r286/R286_TLS.py

All TLS traffic is local and uses an ephemeral test certificate. A reproduces
the old prototype, B checks the error-response 65536-byte framing limit, and C
intentionally disables certificate verification as a negative control. This
B has a uniform 65536-byte limit and therefore is not suitable for valid
larger success responses; R287 tests the separate existing success limit.
Neither prototype is production code.
