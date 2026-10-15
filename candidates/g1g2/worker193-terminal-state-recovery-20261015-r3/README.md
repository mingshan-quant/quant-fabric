# Frozen r3 recovery candidate for Main's independent delta review

No production execution, source-author adoption or Windows native acceptance
is claimed. r1/r2 remain unchanged for the already assigned reviewer.

r3 only changes the bounded same-task outbox refusal check and its tests from
r2. It rejects partial result_conflicts/<slot>/original.json even without a
hold.json, and checks top-level AND nested payload/identity task IDs. Empty or
conflicting payload cannot hide this TASK. Reads stay within the original two
outbox roots, one conflict-slot level,4096 entries/32MiB/10s; unrelated7953 or
UNKNOWN partial originals stay untouched and are not required to settle.

Files beside the script: two exact Main canonical projection proofs and exact
10871B V2 receipt. The script pins all three raw SHA256 values. No external
provider, Hub/QQ request, task mutation, package edit or restart occurs.

Qualification-only on the original Windows node:

    python recover_original_terminal_state.py

Only Main, after its separate independent review, may request the single
original archival action:

    python recover_original_terminal_state.py --archive-original

This document is not authorization to execute that command. The script has
not been run on Windows here. No administrator elevation or Task stop is used.

The script acquires the same local-01.worker.instance.lock byte0 as original
Worker. It then holds native parent handles and source read/write/delete handle
denying other writes/deletes, verifies exact preimage/hash/ten keys/COMMITTING/
claim/generation/no retained FIELD, exact canonical terminal/release, existing
D preservation copy and result details/result-id hash. Details normalization
executes only THREE pure methods AST-extracted from SHA-pinned original193.

r2 does not guess config defaults: work_dir and outbox_dir MUST be original
explicit absolute values; absent/relative values are HOLD, not cwd inference.
Original pointer supplies release_dir and source_hash. Its fixed193 source is
actually rehashed. Config/pointer bytes are rechecked immediately before move.
Outbox results/evidence are derived from the actual original outbox_dir; only
this asset task's pending entries/holds block it. Other7953/UNKNOWN/HELD entries
are neither settled nor deleted. No global resource/CP clean-history gate.

The action writes small secret-free PREPARED and COMMITTED receipts and uses
SetFileInformationByHandle FileRenameInfo, ReplaceIfExists=false, on the held
source handle to a fixed sibling archive leaf. No os.replace/copy-delete or
empty replacement state. Handle fileID/volume/size/creation/hash/final-path are
read back; source and archive flushes are requested. Any uncertain outcome
holds. Atomic operation and readback are not a power-loss durability proof.
Existing archive refuses overwrite; operator must inspect preserved receipts,
not force a second move. Never roll an old archive over a new generation state.

Native ABI/Windows ACL/sharing, actual config fields and real details hash must
be qualified by the independent reviewer/Main. Local tests use fake native
handles and original proof bytes. Any HOLD prints finite secret-free status;
it performs no restart or automatic follow-up. Successful qualification alone
does not call rename or create recovery receipts.

The currently source-verified guard FIELD absence returns immediately, so no
unrelated history is cleared or required to become known. Frozen193 is not
modified; its ordinary supervisor/Hub decide subsequent SAME7981 consumption.
