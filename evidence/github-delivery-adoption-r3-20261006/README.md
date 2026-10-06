# Queue-r2 adoption candidate r3

This is the original Cloud task/branch, a candidate for the existing Mac/Hub
integration. It is not a production run, new queue, signature, resource grant,
deployment acceptance, Provider call, or release of001/002. finance remains HELD.
The docs-only 4f0d7b entry change is unchanged.

The real onsite r2 probe exposed a legitimate old r3 completion marker pointing
to descendant 3e308181412368d82b26752e755cc10e8fc7dc3f instead of immutable
receipt origin 01ade16e2c0dbc35ea394fbd54357f66ad989ccc. r2 correctly rejects it.
This candidate repairs exactly that identity after proving the original evidence;
it does not weaken r2 or edit the old queue, receipts, staged payload or timestamps.

## Runtime closure and interfaces

- `candidate/adopt_r2.py` is the bounded entry point.
- `candidate/installer.py` is derived from the exact supplied 13000B original.
  Its patch and reproducible offline constructor are included.
- The third runtime source is the ALREADY fixed r2 receiver, not duplicated here:
  1b66af78c7fa915b1ee46b0e1f55d53be0200de1,
  `evidence/github-delivery-queue-r2-20261006/candidate/hub_github_delivery.py`,
  30464B / bcfecafc6cf8d87d4cd5ee8979f4c383b18b86fb84263be5bc64e8317d676f7f.
  Supply its actual staged/materialized path; do not guess Hub prefixes.
- Original receiver config is an external pinned input, not a new config file.
  Source/config SHA is rechecked on the installer's actual bounded read, not just
  the earlier wrapper load. Fresh actual source/config/observer/binding/journal and marker metadata are
  checked under both existing locks, before any transaction targets change.

The wrapper holds existing control-cycle then receiver locks; installer uses the
same inner FD, with `lock_path` set to the real receiver lock. It never opens a
second FD to relock an already-held outer/inner lock. Missing/busy/symlink/wrong
FD locks reject. Historical no-holder observations confer no current exclusion.

One stable real feedback snapshot, r2's immutable-history validator, exact local/
origin/old-marker-commit bytes, old commit reachability and actual staged packet
guards must pass. `completed_delivery` is called unchanged; only its precisely
expected FEEDBACK_COMMIT_BINDING_CONFLICT is admitted to this ONE migration.
Proof and old metadata are written into the original installer journal.

The existing source/config/observer/binding transaction has one fixed fifth
target: the old r3 marker. Its private extension accepts just the fixed identity
and two exact byte states; there is no arbitrary marker CLI. Original bytes,
mode, owner/group, atime/mtime, dev/inode/ctime observation are retained. Atomic
rename necessarily changes inode/ctime; the candidate never claims those stayed
identical. Initial CAS compares original inode/ctime too. Recovery accepts only
known original/canonical bytes and preserved logical metadata; a previously
restored original marker can resume without pretending its inode is unchanged.

PREPARED rollback validates ALL target states and backup hashes before restoring.
Unknown bytes or metadata remain HELD/UNKNOWN, not an invented successful
rollback or release. Ordinary failure restores the original binding and marker;
power-loss-style interruption retains PREPARED for explicit dual-lock recovery.
An already COMMITTED transaction returns NO_PENDING from recovery, not rollback.
`reverse_install` creates a NEW inverse transaction restoring only the exact old
receiver, with unchanged config/observer and a NEW matching binding/journal.
Canonical marker, old transactions, receipts and queue stay preserved.

## Offline evidence and reproduction

17 distinct NEW checks have pass evidence in the recorded incremental runs;
there was no final combined rerun and no rerun of old15 or author13. First new
run: 11pass/1fail, retained in `tests-first.txt`; fixture atime observation was
corrected and affected/new checks rerun. Actual local Git objects/history and
real OS flock/rename/fsync are exercised, with explicit synthetic inputs.
Provider/network are blocked. The synthetic FakeGit has no remote transport;
the local-Git test intercepts feedback fetch/advertisement locally and permits
only local object/history commands, not Git network or push.

Test utilities are referenced prior Git files, not active runtime dependencies.
Materialize the r2 package plus its r1 helper/candidate files and original receiver as
identified in `source-index.json`; set `QF_R2_FIXTURES`, `QF_QUEUE_R1` and
`QF_QUEUE_PARENT` to those exact isolated directories/file. Only NEW tests run:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_adoption
```

No original production bytes are used as fixtures. Production source pins are
never rewritten; synthetic fixture identities/metadata/pins are replaced only
in ephemeral loaded module instances. This verifies parser/transaction behavior,
not real qualification, signatures, accepted payload identity or production CAS.

## Mac handoff, not executed by Cloud

From the actual verified custody location, source/config arguments must be
materialized originals. The wrapper's production root and lock paths are fixed.
Candidate invocation shapes (DO NOT run before applicable fresh qualification):

```text
python NEW_CANDIDATE/adopt_r2.py --source PINNED_R2_SOURCE --config ORIGINAL_CONFIG
python NEW_CANDIDATE/adopt_r2.py --recover-transaction EXACT_PREPARED_JOURNAL
python NEW_CANDIDATE/adopt_r2.py --reverse-transaction EXACT_NEW_COMMITTED_ID --source EXACT_OLD_SOURCE --config ORIGINAL_CONFIG
```

Mac retains onsite installation, fresh locks/preimages, independent qualification
and original governance responsibility. The actual r2 Hub Python/Git/observer
compatibility report is reused as parent evidence, not a Cloud production rerun.
This new combined candidate still needs a narrow independent review and isolated
onsite positive/negative qualification with original source identities before
authorized adoption. Later unattended communication and visibility feedback
are separate evidence; active/staged does not prove research/trading mode or claim.
