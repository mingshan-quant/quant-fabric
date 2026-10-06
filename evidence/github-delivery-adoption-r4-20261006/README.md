# Adoption r4: commit confirmation and rollback intent only

Original Cloud task/branch. Frozen r3 payload1486298a2b8195e5834d50f124b068662d5965c9
and metadata2c6a0b0d8f910d260083c9b916bdaf89efc2cb7c remain unchanged, HOLD.
This is a narrow response to the independently reproduced durability-ACK defect,
not a new installer framework or a deployment/qualification acceptance.

The frozen r3 installer could write COMMITTED via os.replace, receive an fsync/
durability error, restore its fifth marker, then be interrupted. Disk journal
stayed COMMITTED while source/binding were new and marker was old; old recover
blindly returned NO_PENDING. `negative-reproduction.json` and new test output
preserve this exact synthetic reproduction, with original r3 source identity.

## Small transition repair

- Before ANY exception-driven rollback target write, persist/ACK
  ROLLBACK_PREPARED with rollback_from PREPARED or COMMITTED.
- If that intent write/ACK fails, stop; do not continue target rollback. Disk
  state may remain COMMITTED(all postimages) or ROLLBACK_PREPARED(all postimages).
  Recovery observes the real state. It does not invent a successful confirmation.
- Recovery preflights every target and original backup. Terminal COMMITTED must
  match ALL postimages and modes; ROLLED_BACK/RECOVERED_ROLLBACK must match ALL
  preimages. Only a complete verified terminal combination returns NO_PENDING.
- PREPARED or a legal ROLLBACK_PREPARED can restore known before/after states;
  recovery first re-ACKs the rollback intent before the first target restore.
  Unknown bytes/mode/metadata/status/transition remain HELD, not accepted.
- Unexplained inconsistent old COMMITTED is HELD without starting an invented
  transition. A real old failure needing repair requires the original integrator
  and applicable independent decision/evidence; no automatic normalization.

Original lock order, same-inner-FD borrowing, fixed marker identity and exact two
byte states, r2 immutable receipt origin/whole-byte proof, source/config pins,
five-target journal, historical originals, source modes, timestamps, receipt and
queue preservation all remain. The wrapper differs from r3 ONLY in installer
SHA. Normal completed inverse install still uses a NEW original transaction;
recover(NO_PENDING) is never called rollback.

Runtime closure: two new candidate files plus the ALREADY pinned r2 receiver,
30464B/bcfecafc6cf8d87d4cd5ee8979f4c383b18b86fb84263be5bc64e8317d676f7f
at1b66af78c7fa915b1ee46b0e1f55d53be0200de1:
evidence/github-delivery-queue-r2-20261006/candidate/hub_github_delivery.py.
Use actual verified custody paths, not guessed production prefixes. Original
config/source/observer/binding/journal and locks still require fresh onsite pins.

## Narrow offline checks

7 NEW checks passed in0.333s; shell dc4cc0 exit0. Includes preserved r3 negative,
new exact interruption recovery, intent failures before/after rename, false
terminal status, pending-intent exclusion and invalid transition rejection.
Temporary filesystem only; synthetic identities and preimages, real rename/
fsync/flock, no Provider/network/subprocess. No old17/author13/r1/r2 tests run.
The old test module is imported ONLY for its isolated fixture setup, not its
test methods. `QF_ADOPTION_R3` points to the fixed r3 materialization; its fixed
test fixture prerequisites remain the r3 source-index references. `QF_R2_FIXTURES`,
`QF_QUEUE_R1`, `QF_QUEUE_PARENT` are explicit isolated source mappings.

```sh
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_commit_ack
```

Original Mac remains sole onsite integrator. Next: original independent narrow
review of these exact files, then same-protection onsite actual-byte qualification.
No production installation, queue/marker write, Provider/Worker/001/002, new grant,
signature or budget occurred. financeHELD and historical feesUNKNOWN remain.
Natural queue return and subsequent readonly visibility/real resource governance
are distinct not-yet-proven stages. Visibility design is saved separately; this
bundle adds no visibility execution or new scheduler/service.
