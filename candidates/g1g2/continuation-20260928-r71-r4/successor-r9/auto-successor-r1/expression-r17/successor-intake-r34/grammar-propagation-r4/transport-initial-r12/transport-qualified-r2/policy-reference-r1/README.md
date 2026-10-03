The fixed assembler preserves the captured policy reference `{bytes, path,
sha256}`. The accepted transport resolver compared it with the Registry's
`{path, sha256}`, rejecting the same policy before authentication. The three
downstream descriptor references are already strict two-field references.

This version changes only the migration implementation. V4 policy references
may have exactly two fields, or three with an actual integer byte count. Path
and SHA must match the already checked current Registry policy; the byteful
form rereads bounded physical bytes and verifies both length and SHA. Other
migration schemas and the general reference reader retain their exact rules.

The real accepted policy/scope reproduces the parent failure; the candidate
reaches a deliberately stopped Source60 authentication checkpoint. Full
conditional parser success uses an explicit acceptance-boundary stub and
inert imports. These tests do not authenticate Source60 or a signature.

Run only the new, bounded tests from this directory:

```
QF_REFERENCE_RUNTIME=/workspace/quant-fabric/runtime/hub PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_reference
```

The override names the two pinned safe parser dependencies in this Cloud
workspace. A complete original-branch checkout can use `runtime/hub` without
the override. Governance source bodies are never imported by these tests.

`build_review.py` constructs five deterministic unsigned review outputs from
the fixed Git originals. It changes the migration SHA and the descriptor entries
that name migration; all three descriptor references use this review namespace.
Policy, old001, effects, other23 source
pins and original Source60 identity remain unchanged. Relative to Source60,
the replacement set remains exactly the original three permitted files.

The new scope is a proposal. Its source34 loader is the existing accepted
physical `grammar-propagation-r4/loader-integration-r1/installed_sources34.py`
(c367...), with no second physical copy or Root identity. The frozen R2 CAS
deployer cannot directly consume the proposal's new pins. The qualification
migration definition names the required reviewed CAS edges, current Root and
Registry, lock, preimages, recovery, and separate runtime qualification. Real
Hermes acceptance is needed before adoption; its future receipt is not needed
to construct or review this candidate. Original Mac retains onsite integration.

Production replay: `NOT_RUN_NO_ACCEPTED_V4_SCOPE` for this new version.
The separate owner-route proposal and complete bridge check remain independent.
No merge, deployment, queue registration, signing, Worker/model call, budget
change or request002 release occurred. The original51 and later16 custody
members and control a774e78 remain byte-for-byte unchanged.
