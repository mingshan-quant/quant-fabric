# Independent boundary repair R3

Same original Cloud task and branch. R2 payload
213df5914332a7c0f40c1c0df66e8ef7b6d865a6 and metadata
2b6f9f161c6efe316c51bd6d31098275e3085fbd remain frozen. The original
coordinator supplied two independent HOLD counterexamples: queued signal sends
were not denied; a synthetic secret in raw bootstrap output was base64-exported.
This is a candidate repair, not their independent acceptance or a Hub execution.

## Signal interface

The process-local unit explicitly denies kill, tkill, tgkill,
pidfd_send_signal, rt_sigqueueinfo and rt_tgsigqueueinfo. check_os verifies each
effective native x86_64 syscall with signal=0 (no delivery), only self IDs or an
invalid pidfd and NULL info. Every probe must return EPERM. Unsupported
architecture, ENOSYS, EFAULT, other error or a permitted call is HELD before SDK
import. Cloud tests mock this interface and invoke no real signal syscall.
The kernel's fixed native syscall table supplies the numbers:
https://raw.githubusercontent.com/torvalds/linux/v6.12/arch/x86/entry/syscalls/syscall_64.tbl
The original reviewer identified queued sends in systemd's @process group:
https://raw.githubusercontent.com/systemd/systemd/v257/src/shared/seccomp-util.c

## Confidential original output

The output tmpfs remains 8 MiB. A single additional, NEW, owner-only directory
`<fresh stage>/retained-originals` is bound writable for local original evidence;
it is not an SDK output/config/resource directory and is not production state.
prepare records its original inode. check_os requires the same inode, uid0,
mode0700, no symlink, empty directory and effective RW mount before imports.
No production destination is created or made writable.

Main captures the entire import/getter/SDK boundary, including native FD1/FD2
writes and existing log handlers. Live bootstrap originals survive unit teardown
on the original host. Python writes are additionally bounded to256KiB; existing
LimitFSIZE2MiB also bounds native per-file output. SDK's nested logs are retained
at orderly finalization; an interrupt before this has incomplete evidence, not
a successful qualification. No claim of all timeout originals being complete.

At finalization, at most32 source files /4MiB /1MiB each are copied with
O_EXCL/O_NOFOLLOW, mode0600, and fsync into that protected directory. Opaque
artifact IDs, SHA and size are public; original names and raw content are only
in its private index. Live log mirrors add at most two bounded files; no automatic
deletion, upload, Git export or retention cleanup is implemented. On copy/bound
failure the originals already retained stay intact and status is HELD.

Public output uses a closed metadata projection. It omits raw chunks, base64,
SDK observation dictionaries, arbitrary file names, exception text and warnings.
It includes warning counts, retention-completeness, fixed diagnostic categories
and the original observed session/task/target metadata. The saved parent FD is
used only by this projector; arbitrary SDK stdout/stderr goes to local originals.
Metadata is not evidence of no warnings; original-host review is still necessary.
This replaces R1/R2's raw-chunk export contract, not their sealed evidence.

Original coordinator procedure: prepare(spec); keep its canary FD holder alive;
capture argv_for(c) under the existing consumer; require normal native execution
reason and complete terminal; on the SAME original host verify private-index and
each retained file against the public IDs/size/hash before release(c). Local raw
review has no Git/export authorization. Missing terminal, warning, timeout,
unsupported signal restriction or incomplete retention stays HELD/UNKNOWN.

Seven new targeted tests pass, including a synthetic subprocess proving native
stdout/stderr and warning canaries stay local while metadata contains no canary.
No old16+2 suite, session-only recheck, SDK, systemd, model, paid call, Worker,
production probe, request001/002, deployment or signature was performed.
Namespace/retention/protection behavior on the actual Hub is NOT_RUN_BY_CLOUD;
original independent reviewer and coordinator must verify this R3 identity.
The earlier R7 onsite adoption/partial state return is a separate completed
engineering stage, not a grant for this profile or financial/research acceptance.
Actual historic fees remain UNKNOWN. Requested Sol/High routing NOT_EXPOSED.
