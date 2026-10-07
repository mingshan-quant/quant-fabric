# Read-only collector r2 and Worker139

2026-10-07 20:19 Asia/Shanghai: published through the existing heartbeat updater;
native activation and final observation require their later actual receipts.

Original observation001 failed after90519 bytes: the complete Windows-CRLF release
manifest was read, then a discarded hash read applied a64KiB cap to the recursive
active_worker_release.json. Its actual size/type was not in the old error.
No Freqtrade source/READY or outbox had been read at that point.

Collector r2 removes that unused duplicate read, retains the original policy
loader's CURRENT pointer/manifest/process checks, reserves the pointer size within
the existing96MiB budget and checks plain-file identity before/after. Failure
metadata exposes only class, size, cap and regular-file flag, never contents.
This is not a fix for recursive previous_release growth or an OS-level RSS cap.

Source41d1f36736a854ad7bedeb3537a04395035409cf7cda635d07e02639910c8f90.
Independent source review29 tests plus5 pointer negatives passed. Actual package
review binds139 to ead8ca721e5a288d7b4756dba6be41308614a9997f9e859063be5ac51fc392b6
and manifest6a1008ac1b2686869020f6904eb095020897d242c5d47678bcc9abadc7c41870.
Only collector and client VERSION differ from138; other36 files, policy, fixed
original installation inputs, research routing and cost contract are unchanged.

The combined42 collector/outbox tests passed after adapting an old138-only
test assertion to scalar AST VERSION139. Its failure originally printed the whole
source; scalar assertion now bounds that diagnostic. This did not change Worker
behavior or the package. Exact old138 tests/review remain in the original custody.

139 performs no installer or engine rerun, no Freqtrade research switch and no
installer409 settlement. Formal Hermes/Registry acceptance is not implied.
Original001 failure is immutable. The distinct r2 observation request is the
same original candidate's engineering revalidation, not a new economic attempt.
