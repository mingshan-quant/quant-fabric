# R271 offline public-response comparison

Run from the repository root on macOS, with no exchange or account access:

```sh
git show 53adf922:executor/account_native_ordinary.py > /tmp/r271-parent.py
python3 tests/evidence/r271/R271_PARALLEL.py tests/evidence/r271/R271_COMPARE_WORKER.py /tmp/r271-parent.py
```

Three subprocesses concurrently run the same loopback HTTP responses. A is the
parent source, B is the checkout's source and C is a deliberately unsafe
status-only mutation of A. The worker embeds the byte-level response fixtures.
The JSON file is the original result; resource figures vary by machine. This
simulation does not measure exchange behavior, real costs, returns or drawdown.
The unchanged tests in `test_native_closed_flow.py` also exercise restart,
persistence failure and retry guard behavior.
