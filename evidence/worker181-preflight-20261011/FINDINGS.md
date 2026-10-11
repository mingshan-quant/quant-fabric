# Frozen181 Package Review

Verdict: **NO_GO_PACKAGE_R1**. One P2 defect class, two original consumers.
No Hermes/signature/grant, publication, native or engine qualification is issued.

## P2: Shared Helper Pins Break Preserved Consumers

The fixed ZIP is SHA256
`98280b54122b577e318d063ea8673423be16cb3603a34aaf7e370bed26f91136`;
raw manifest is `6125b184ab0a7183baf378ced082afae85fc0c5ccefdf5077ab6fb2b0d0aea58`.

- `qf_freqtrade_cost_consumer.py`: 42088B,
  `1f0d19d841fcc7f22732d1ddd5623a69824f288099f7403c91deb3a43d99da4d`.
  TREE_PINS lines393-396; original loop465-471 compares the manifest SHA
  against the static pin at469, raising `producer_provider_pin`.
- `qf_freqtrade_core_maintenance.py`: 64237B,
  `340ca68310e91d8c1ce08e2178b371d6229c8fb1d4106be64d0cee6567afdc98`.
  TREE_PROVIDER_PINS lines154-157; original _recheck799-800 compares
  actual helper bytes against the static pin, raising `tree_provider_changed`.

These consumers are exact unchanged180 members. Both retain process25827740
and health3d3d1885, but181 installs process1eabb641 and health997cc17c.
For each helper, the original two guards pass with180 bytes and reject181.
Prior custody/READY/claim predicates are assumed in the minimal reproduction;
this is not a claim that a live Windows task reached these guards.

The prior Cloud live-job R2 review94815226 qualified four sources: these
helpers **plus compatible cost/core consumers** (d8581cc6/8e8ba131).
It did not qualify retaining the pre-registry consumers with the new helpers.
Source owner must restore a coherent versioned closure or supply reviewed
isolation. Do not add an open whitelist or remove the original guards.

## What Passed

Independent8 groups pass, including the two tests that reproduce this defect.
123 members =110 unchanged +3 replaced +10 added; exact Worker branch/VERSION
reversal,33 source pins and old preimages match. Ordinary no-guard/callback
and actual readonly NativePages path pass with synthetic Windows Jobs;
limits remain0x2108/8 processes/1GiB per-process, not an engine RAM grant.
Unknown tree exit still refuses success. No actual child, Windows, network,
SDK, Provider, DB or production write occurred.

## Small Internal Reproduction

`counterexample/` contains six exact source members (179865B), source index,
portable AST-only probe and its result. It does not contain the package ZIP,
DB, secret config, task nonce or an execution bridge. Full consumer source is
included to avoid presenting a hand-written substitute as the original guard.

From this review directory, using Python>=3.9:

```sh
python3 -I -S -B counterexample/probe.py
```

Default invocation prints only; optional new output path is create-only.
It imports no candidate modules and does not run their top-level code.
Original8-check harness/results remain separate; no source suite was repeated.

Publisher/caller remains unreviewed while mutable. Package R1 must not be
published on this receipt. Future native evidence is not a prerequisite to
source repair; it remains a distinct later step under Main.

