# R3 State-Link Source Handoff

Status: complete offline source closure, not installed, not native-qualified,
not sent. Gauss affected-scope independent review is pending. No self-signature.
Main retains production execution. No existing R2, Cloud R9 capsule, SDK, Python,
HOME, Worker, Root, member, cron, report-seal/revision or delivery file is changed
by this package's author. There is no Hub transport or production-write command
in the source generator.

## What Changed

Old closure: `fa09574692c404713f2b02489fa8d25f3aa9bdea10d12c8c941299dc09684bb5`.
New closure: `a4b3267987bb5653a4e72ec3264a8985706673d3156fa7df57997ee58f809223`.
Old entry SHA: `539fa85efdfb85273acb9aad73ab3a0df2353bcfbf49ca81a74e0c88477d45e4`.
New entry SHA: `314294ca2cd682e51308834fcc80ee9e929796df703e23e274f30fc496a3707f`.
New operating source SHA: `735f1f1b365d33374b8eb8e919a5dc400a9d8e37d9e78a44f2c8d641b1cc46fc`.

`R3_REPORT_DELTA.patch` changes just the PM guard definition, adds one private
scope-verification helper and embeds the measured state-link binding literal.
All other R2 operating-source definitions and four dependency modules remain
exact. The physical216 SDK binding (including eight source pins), physical
Python3.14 SHA/path, original HOME and original sender/delivery owners are exact
R2 values. First-failure sidecars/history and report/delivery idempotency code
are unchanged; source fixes never resolve or release a delivery UNKNOWN.

## Reconstructible Identity Contract

Two complete Main evidence receipts are preserved in `evidence/`; their whole
byte hashes are frozen in the generator and source manifest. The diagnostic
records R2 refusal at the original runtime_lock state.mkdir(exist_ok=True),
before any send. It is not evidence of an unauthorized file write. R3 admits
that no-op mkdir only for this exact already-existing alias/target:

* Logical state: `/opt/quant-fabric/09_configs/hermes/installs/f6f3f8b09786d752`,
  link identity dev=64771, ino=1063781, mode=41471, uid=gid=0, size=174.
* Physical state: the retained216 candidate's `final/installs/f6f3f8b09786d752`,
  dev=64771, ino=2912551. All measured physical ancestors are pinned too.
* Existing `.install.lock`: ino=2917621, protected regular single-link file,
  exact measured mode/uid/gid/size. R3 does not permit creating a replacement lock.
* `facts.json`: ino=2920048, 721 bytes, SHA256
  `e8ad368c212a2a0121cba4393b40634d5a16c53c2eb962dd1c7114382d183a2b`.

Full paths, device/mode/ownership values and all eleven measured objects are in
`release/STATE_LINK_BINDING.json` and embedded in the new operating source.
No runtime sidecar, alias selection, target override or broad symlink permission
is introduced. A replaced link is refused even with the same readlink target.

Main's supplied receipt contains the exact facts hash and stat, not its contents
or a generation name. R3 therefore does not invent either. At guard entry, before
any SDK activation, it reads only the protected, no-follow physical facts file,
checks its complete pinned identity/size/hash, rejects duplicate/nonfinite JSON,
and uses the original PM field `packages.venv.environment`. That value must map
through the one measured alias, if logical, to a canonical physical
`environments/<one-generation>/venv` directory. Missing/malformed/deeper/escaping
or symlinked selections refuse; there is no payload/base-venv fallback.

At entry it captures protected selected-generation/environment/ancestor
identities, pyvenv.cfg bytes/identity, lease-managed marker bytes/identity and any
existing .leases directory identity. Measured identities, facts bytes, dynamic
captured identities and pending-journal absence are rechecked before admitted
effects and on context exit. Directory sizes/timestamps/nlink are not frozen
because legitimate lease lifecycle updates them; inode/mode/owner remain pinned.
The unmeasured logical ancestors are protected and captured per invocation, not
filled in with guessed historical inode values.

Only these PM activation effects are allowed:

* No-op mkdir of the existing measured logical/physical state directory.
* Original existing `.install.lock` open with O_CREAT|O_RDWR, without truncation
  or append, preserving the original lock's inode and contents.
* If the selected generation is lease-managed: mkdir of its one `.leases`,
  open its 32-lowercase-hex lease files with original create-exclusive/read-write
  or existing read-write prune flags, and remove those lease files.

Both logical and physical spellings map to that same scope. Every descendant
effect path and ancestor is checked for nested symlinks/reparse tags and protected
custody; lease files must be regular single-link files. Other generations,
relative/parent traversal, dirfd-relative mutations, rename/chmod/truncate and
out-of-scope writes remain refused. SDK-import contexts without a PM state
still permit no writes. Socket/process audit events remain forbidden. A caught
.pth error cannot erase the first denied effect; the context rethrows that first
finite failure. A present or dangling publication.json refuses before any read
or recovery; its contents are never exported or changed.

The original kernel install lock, leases, prune and release callbacks remain
the original pinned SDK implementation, not a new PM controller. As with R2,
activation/import audit windows are process-local guards, not an OS sandbox
against arbitrary root/ctypes code or an atomic defense against a concurrent
privileged rename between audit and syscall. Main must retain original protected
custody and install-lock maintenance discipline. Original atexit cleanup is
unchanged; this package does not add a global lifetime audit hook or new ledger.

## Source Layout And Rebuild

`release/` contains 15 fixed files: SPEC.json, loader/operating_report.py, ten
old/new objects, STATE_LINK_BINDING.json, SDK_BINDING_UNCHANGED.json and RELEASE.json.
The old generation is exactly the currently deployed fa095 NEW generation,
not the pre-R2 a8db implementation. `versions/<new-spec-id>/` preserves the same
complete release slice. `originals/` preserves the five current R2 bytes and
its loader; `candidate/` contains the complete R3 five-module set.

Offline commands, within the Mac/local source package:

```sh
python3 -I -B "$newDir/report-native-binding-state-link-r3/test_state_link.py"
python3 -I -B "$newDir/report-native-binding-state-link-r3/generate_release.py"
```

Generator default is read-only exact reconstruction/check. Initial materialization
uses `--materialize`; it only creates missing files under this fixed local package,
never overwrites differing outputs, and refuses running under /opt/quant-fabric.
It imports no report or SDK and opens no actual HOME/state/interpreter. SDK source
copies are only pinned bytes/AST test inputs, never a replacement SDK installation.
Changing inputs or guard requires a newly fixed, independently reviewed source
revision, not an expanded runtime whitelist.

## Main Publication Plan, Not Executed

1. Gauss reviews the affected guard, measured binding, actual-link counterexamples,
   exact R2 preservation and reproducible new spec. Local test success is not the
   independent review or a native SDK/provider qualification.
2. Main stages this fixed package with its existing protected permissions under
   its same Hub newDir. Keep all R2 source/release/control/publication and diagnostic
   records untouched. Do not invoke the old fixed R2 publisher for R3: its frozen
   old entry/input/spec deliberately do not authorize this new source transition.
3. Main captures fresh exact live directory/opened+named entry.lock identities,
   current entry, full fa095 descriptor and active bytes/stat, and all five current
   fa095 new-generation bytes. Require current entry SHA 539fa85e..., old spec
   fa095..., original lock/directory identities and active generation new. Refuse
   drift rather than rebasing automatically. No future success receipt is a new
   source permission gate; this is the existing exact-preimage CAS prerequisite.
4. Through the existing report publication protocol, Main prepares the new
   spec-ID directory's ten objects and descriptor with exactly spec_id/spec/
   target_lock_identity. The identity is the same original live directory and
   opened/named existing entry.lock, not the separate PM lock. New active has exactly
   schema=quant-fabric/report-closure-pointer/1, this new spec_id, generation=new.
   Never copy an old historical bridge SHA or change the old control/pointer.
5. Preserve that intent and all exact originals; flush files and directory entries;
   acquire the existing `/opt/quant-fabric/10_scripts/.qf-report-closure/entry.lock`
   exclusively with the original bounded wait/hold protocol; recheck all exact
   CAS inputs under lock; atomically replace only the original operating_report.py
   entry with `release/loader/operating_report.py`; fsync/read back and retain result.
   Release entry.lock before any business/PM code. No new control plane/ledger.
6. Main may separately run original --closure-identity using the retained qualified
   physical interpreter. After source identity is confirmed, the matching fixed
   `preflight_report_sender_r3.py` uses the same original interpreter -I -B and
   original HERMES_HOME, creates no report/delivery intent and has no send action.
   Preserve its first diagnostic even on refusal; do not install/download/re-exec,
   repair PM or retry native sending. This author has not performed either action.

This package is the complete source closure and deployment contract, not an
executable rebase of Main's production publisher. Fresh production preimages are
not fabricated from the state-link diagnostic. Main integrates the existing
finite CAS procedure for this new fixed transition after Gauss review.

## Source Recovery

If Main decides source-only rollback, restore the exact preserved fa095 loader
after same-lock current-new closure and original fa095 control/five-byte CAS,
using the already-reviewed r2 source-only recovery contract. Bind the genuine
same publication intent, complete preserved originals and all ten R3 objects;
preserve missing/UNKNOWN publication results instead of forging successful
publication. Qualification precedes restore initialization; historical failed
restore records are retained and do not permanently fence the one qualified
explicit source decision. Repetition only reconciles. Preserve both control
directories and all first failures; do not release a sending reservation, alter
UNKNOWN, delete seal/revisions/delivery records or retry a report.

## Targeted Verification

19 local tests use actual symlinks, protected disposable fixture trees and
AST-selected original runtime_lock/lease/recover/activate definitions. Original
SDK/report module initializers and actual SDK/native environment never run.
Network/process negatives use sys.audit events without performing those effects.
Fixtures reproduce R2's first mkdir failure, exercise R3's original lock and
same-generation lease lifecycle, preserve pending journals and first .pth failure,
and refuse alias/inode/directory/facts/lock drift, nested symlink/hardlink/reparse,
cross-generation/escaping selection, truncation and external effects.

The actual 721-byte facts body and selected environment have not been read on
Hub by this author. Native qualification is deliberately unclaimed. A runtime
refusal is a finite diagnostic, not permission to broaden this binding.
