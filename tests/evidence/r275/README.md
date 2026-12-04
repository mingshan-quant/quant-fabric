# R275 offline chunk parsing experiment

Run from the repository root. Both commands use loopback servers and do not
contact an exchange or access account credentials:

```sh
python3 tests/evidence/r275/R275_PARALLEL.py tests/evidence/r275/R275_PROTOTYPE.py
python3 tests/evidence/r275/R275_TLS_RUN.py
```

The TLS command generates a temporary self-signed test certificate and uses
unverified TLS only for loopback. It does not change production TLS settings.
The JSON files are original outputs, with timings and resource use from the
local run. A holds unknown; B is a strict bounded research prototype; C uses
the standard decoder. The byte fixtures are embedded in the prototype.
The prototype has not been integrated or reviewed for production.
