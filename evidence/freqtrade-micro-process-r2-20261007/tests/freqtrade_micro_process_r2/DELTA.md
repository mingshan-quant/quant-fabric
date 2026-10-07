# Micro process-finalization delta, r2

Original r1 payload0eb9777eb09f91a99343811a91a621e1af8cedf9 and metadata
36bca2356a2a949f267269587a0db5974b1976d9 remain unchanged. This separate candidate
repairs the independent post-spawn exception counterexample; it is not installed
or accepted. Recipe, strategy, price/cost/funding diagnostics and runtime records
are unchanged. The original profiles/strategy are same-byte shared dependencies.

Every successful Popen is now enclosed in finally cleanup. poll/wait integer
return is required for exit confirmation. Signal errors do not imply exit;
bounded terminate/wait(1s), then kill/wait(2s) retain diagnostic error types.
Unconfirmed exit returns UNKNOWN with PID and blocks the next runtime. Confirmed
exit after a preexisting error returns HELD; it is not retried or released here.

RUNNING-save failure also enters cleanup. A failed/possibly partial receipt write
is never retried. Returned in-memory status is UNKNOWN with explicit persistence
failure even if the process exit was confirmed. The existing external supervisor
must receive this result; no fallback channel, hidden receipt or new child is
created. Directory-finalization failure cannot overwrite a prior UNKNOWN.

Ten selected synthetic tests cover stat/save/poll/signal/wait exceptions,
unconfirmed exit, late confirmed exit, already-exited and noninteger results.
They use controlled Popen doubles; no Freqtrade, Worker or provider executes.
The old 17-test suite is not repeated. No resource, independent acceptance,
OS isolation, production adoption or finance qualification is inferred.
