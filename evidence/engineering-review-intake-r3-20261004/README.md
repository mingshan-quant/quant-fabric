# Original-resource byte binding repair, r3

This candidate repairs two r2 construction cycles. It does not establish an
applicable resource or a generic GitHub review dispatcher. The old r2 files,
receipts, failed assumptions and all prior packages remain unchanged.

In r2, `revision.manifest == permission_manifest` made A contain H(R) while R
contained H(A). The original guard already avoids this problem by projecting R
without `schema_version` and `manifest`. R2 also put balance B in configuration
C while B contained H(R), making R -> C -> B -> R. Updating either side changes
the hash required by the other. The regression tests reproduce both failures
with actual files and the pinned source's readers/checks.

R3 consumes distinct objects in a finite order:

| Object | Purpose | Frozen dependencies |
| --- | --- | --- |
| U / Q | Original upper and provider price | Existing governance / provider originals |
| C | Original configuration, argv, static cost specification | U / Q and earlier code/request inputs |
| M | Original resource manifest | Exact original R projection and C body |
| R | Original resource revision | M / C / U; never supplemental A or B |
| B | Post-freeze resource balance | Full exact R reference |
| A | Supplemental technical admission | R / M / B, sources, request and limits |

`native_resource.resource_manifest` is M's original two-field reference. The
technical admission A is a different manifest, accepted through the existing
Root/Registry before claim. A cannot grant resource authority. The target must
be M and the original role must be `qualification`; an arbitrary technical
review target or role is rejected. The static cost specification in C has no
balance reference. A's `cost_balance` pins B, which still pins the entire R.
Original guard source, actual Root, revision paths, projections, upper cap,
inventory, reservation, invocation, claim, capture and result stages are retained.

The positive probe runs the unchanged pinned guard's actual `checked`, `decode`,
`physical`, plus exact selected original AST statements for legacy/epoch paths
and manifest/configuration projections. It then calls the candidate's actual
binding stage. Synthetic documents include a syntactically complete A, but not
accepted signatures, a valid live resource, or real provider/balance evidence.
No positive `validate`, `reserve`, `invocation` or `submission_window` stub is
used. The full real validator still rejects the temporary root; that early
rejection is explicitly not evidence for later authority checks. Full real
authorization, source closure, runtime sandbox compatibility and native execution
remain NOT_TESTED / NOT_GRANTED.

Run the isolated tests using the original pinned files from `source-index.json`:

```sh
QF_ORIGINAL_GUARD=/path/to/bounded_receiver_resource34_r2.py \
QF_INTAKE_R2=/path/to/engineering-review-intake-r2 \
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_byte_graph
QF_ORIGINAL_GUARD=/path/to/bounded_receiver_resource34_r2.py \
PYTHONDONTWRITEBYTECODE=1 python byte_graph_probe.py
```

The actual saved commands/results are in `engineering-receipt.json` and
`tests-final.txt`. Temporary absolute CLI paths make per-run synthetic hashes
different; each saved run proves its own exact byte relationships.

Only the new receiver replaces its predecessor in a prospective installation.
The notifier is borrowed unchanged from the fixed r2 payload; original guard,
Root, Registry and capture stay original identities. The existing r2 claim
journal is retained for recovery, without resetting claims or adding a scheduler.
See `qualification-migration-definition.json` for explicit missing originals and
stage order. This bundle is engineering custody only. No control queue, Hub
probe, deployment, signature, provider call, new budget or request002 occurs.
