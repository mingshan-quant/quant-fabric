# R284 verified loopback TLS deadline comparison

Run in a disposable environment with Python and openssl:

    python3 tests/evidence/r284/R284_TLS_RUN.py tests/evidence/r284/R284_TLS.py

The runner generates an ephemeral self-signed certificate in a temporary
directory and the clients trust that certificate and verify localhost.
The wrong-certificate preflight is expected to reject it. The four variants
use only loopback; 30 normal responses and two slow-response cases are
simulated. TLS handshake, DNS, real exchange connectivity, full request
identity and crash recovery are not proven by these cases. No strategy,
account credential or real order is accessed.

R284_TLS.stderr records the failed first attempt: a script-generation
assertion prevented the TLS script from being created. The FINAL and LINUX
JSON files are from the corrected script. LINUX ran in network-disabled
Freqtrade 2026.11 image 0aca0d03bcdd with Python 3.14.10.
