# R3: Actual Cross-Directory Shell Target

This is a narrow candidate repair, not a publication. Preserve every R2 byte,
its frozen identity and actual failed prepare. The actual exception occurred
before PREPARED_SPEC creation: R2 guessed the shell was inside 10_scripts.
No application/PM/factory probe or production operation was repeated here.
Main alone routes this repair to the same Laplace reviewer and deploys later.

## Actual Target And Original Atomic Contract

Main's ACTUAL_SHELL_TARGET.json identifies:

- report directory: `/opt/quant-fabric/10_scripts`;
- report lock: `/opt/quant-fabric/10_scripts/.qf-report-closure/entry.lock`;
- shell: `/opt/quant-fabric/09_configs/hermes/scripts/daily_report_deliver_existing.sh`;
- shell preimage: 964 bytes, mode755, root:root, SHA
  `c77e6ec2743a016aa3dd0daebf8f3f40594474243199821be62a4d11687cbd0e`.

DEFINITION.json now explicitly lists all those target relationships. CLI root
is fixed; there is no arbitrary --shell-target or alias exception. The old
guessed shell path is never created or consulted.

Original closure_publish.atomic accepts a path separate from the lock's live
directory, but its guard validates ONLY the report lock and 10_scripts identity.
It does not pin the foreign shell parent or anchor rename through its FD. Thus
merely substituting a path would overstate that guard's protection.

R3 retains the unchanged original publisher and original shared report lock.
Only shell pairing uses a bounded companion CAS: open each target ancestor with
O_DIRECTORY|O_NOFOLLOW; retain the actual parent FD; bind those identities and
the original shell inode/owner/group/mode during prepare; recheck under the
original report writer lock; create a same-directory exclusive temporary file;
fsync, recheck exact bytes/objects/lock, replace through held directory FDs, then
fsync/read back. No new production lock, ledger or maintenance bus is introduced.
Original read_pin still validates canonical paths and exact hashes. Alias and
hardlink targets are refused. Unknown bytes and changed parents/locks are held.
Out-of-protocol writers remain unsupported: Main still owns the bounded window
for this one job. The report entry lock is not a global execution fence.

## Fixed Scope And Transport

New runtime files only: DEFINITION.json, targets.py, prepare_publication.py,
shell_pair.py. IDENTITY.json lists their hashes and all reused R2 dependency
pins. Reuse the existing sibling closure-candidate-r2's five candidate members,
three original upgrade files, two shell images and invoke_upgrade.py; verify
their exact hashes. Do NOT use R2 prepare_publication.py or shell_pair.py again.
No duplicate ZIP, five-member copy or historical directory transfer is needed.

Report source, all five member pins, wrapper preview and spec ID are unchanged:
`0f61d9b073b39a2ba29039189255a5be994fec4a20a4dea8f4216ef307945bca`.
This is a new transport/target-binding identity, not another report-code version.
The accepted R2 source GO and actual isolated PM result remain applicable to
their original scopes. Final R3 target/CAS qualification is pending review.

## Exact Main Commands

After the same reviewer's affected review, stage the four new files create-only
in the new directory and verify IDENTITY. Keep prior failures untouched.

```sh
D=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/daily-natural-20261011
C="$D/closure-candidate-r3"
B="$D/closure-candidate-r2"
PY=/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11
"$PY" -I -S -B "$C/prepare_publication.py"
```

Prepare is read-only on production and writes only new C/PREPARED_SPEC.json and
C/PREPARE_RECEIPT.json. Both are necessary: the original publisher uses the spec;
R3 shell pairing uses the receipt's exact foreign-parent/object binding. Neither
file is guessed or copied from R2. Existing output means inspect, not overwrite.
Prepare can use Main's prior read-only-root envelope with only C writable.

Main's actual 08:30 job snapshot says scheduled, next2026-10-12 06:05. It is a
dated observation, not a permanent grant or an all-writer fence. Under Main's
affected-job window, run each step only after the preceding success:

```sh
"$PY" -I -S -B "$B/invoke_upgrade.py" publish --live /opt/quant-fabric/10_scripts --candidate "$B/candidate" --spec "$C/PREPARED_SPEC.json"
"$PY" -I -S -B "$C/shell_pair.py" apply
"$PY" -I -S -B "$B/invoke_upgrade.py" capture-current --live /opt/quant-fabric/10_scripts
```

Expected pair result names the actual 09_configs/hermes/scripts target, new
closure/generation and shell SHA
`841fbe513404eeca743d769ceca2e19e3c55026c1b73b2865cfc64911e9ff5af`.
Capture stdout/exit for each step and both prepared files. Do not execute the
report as an identity probe. No manual delivery, old seal rewrite or resend.

## Recovery

For an actually created transaction, retain the same job window. Restore the
whole old report closure through the original protocol, then pair the old real
shell with the R3 receipt (parent/lock drift still refuses):

```sh
"$PY" -I -S -B "$B/invoke_upgrade.py" recover --live /opt/quant-fabric/10_scripts --spec "$C/PREPARED_SPEC.json"
"$PY" -I -S -B "$C/shell_pair.py" restore
"$PY" -I -S -B "$B/invoke_upgrade.py" capture-current --live /opt/quant-fabric/10_scripts
```

Original recovery keeps the new wrapper with generation=old. It does not claim
restoration of the previous wrapper hash. The old shell bytes and prepared mode
are restored only at the actual scripts path. Unknown targets are never reset.
If no transaction exists, inspect first; do not blindly publish/recover/retry.
No PM state, prior result, UNKNOWN delivery intent or historical failure is erased.
