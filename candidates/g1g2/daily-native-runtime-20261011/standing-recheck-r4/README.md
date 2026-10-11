# Standing Supply Readback R3

This is a fixed, deployed report-only delta, not a research grant or a new report
delivery. `RECONSTRUCTION_MANIFEST.json` binds the exact source, necessary local
fixtures, existing four unchanged closure members, and actual receipts.

- New snapshot: `repair-r3/candidate/reporting_snapshot.py`, SHA256
  `4e919fb084ae3d1c410a02c45121c0f0f33ed6cc584674c1725a542fba1da130`.
- Main published spec `6224ab5e18db5742439c9322217495ac01e1ee162415871e747daf4cb3ab642d`
  on 2026-10-11 at 21:00 BJT through the existing closure lock/CAS publisher.
- `review-r3/POSTPUBLICATION_VERDICT.json` accepts only the actual loaded closure
  and standing configuration. Natural 2026-10-12 06:05 delivery remains pending.
- The old R1/R2 refusals and original author claims remain historical. Later
  publication receipts do not retroactively change those source-time claims.

## Reproduce Without Production

From this directory, Python 3.13.3 can run `python3.13 -B repair-r3/tests/verify.py`.
It uses byte-pinned local fixtures, blocks producer/network/process execution,
and writes only under `repair-r3`. It intentionally reproduces two old R2
failures before checking R3. The prior author and independent 84-case results
are reused; the archive assembly is not a new full-suite acceptance.

## Rebuild and Recover

The runtime closure is the new snapshot plus the four unchanged files indexed
under `../closure-candidate-r2/candidate`. Reuse that directory's original
`invoke_upgrade.py` and `upgrade/` publisher; never substitute a new writer.
The retained `PREPARED_SPEC.json` is the historical publication contract, not
permission to repeat the completed operation. Capture current state before any
future change. Recovery is confined to the exact report closure transaction,
not old databases or a system snapshot. Never replay an old sealed report or
manually send the daily job to manufacture natural-cycle evidence.
