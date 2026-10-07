# Micro final receipt ordering r3

Parent original r2 payload540eaad52113a511b0b0b3f661263548a1d9306e/meta22f29eef7e4879f6fb156b6b250660f41859e3e9 stays frozen. Its process-cleanup limitedGO does not qualify file-only release. Original two controlled counterexamples show final scan/stat failure returningHELD with diskCOMPLETE. No real process was started by these cases.

Only run_comparison changes: remove the early final status save, perform directory/symlink/count/size postconditions first, then save their final outcome once, includingHELD on scan/stat failure. No fallible scan/stat follows that confirmed final save. Failed or potentially partial final save remainsUNKNOWN/FAILED_OR_PARTIAL_NO_RETRY, no retry; uncertain process cleanup remains unchanged. All other function ASTs are identical, including confirm_child_exit, request ABI, child, fixture, source/cost checks. Profiles/strategy are same-byte shared dependencies from r2.

Four new target tests pass: normal final-only save/returned-disk equality, final scan failureHELD equality, final explicit storage-stat failureHELD equality, partial final saveUNKNOWN/no retry. The old ten fault tests and real core/cashflow are not rerun. No Hub/Windows/model/exchange invocation. This is a new local candidate, not retroactive repair of frozen r2 or operational acceptance.

Consumer basis: fixed Mac branch9ffd4d1063f2a90eba5b64b73044aae4b266fa77 local_worker_client.py blobb3416a5bdf15ab3d0ad593d7dca4e66c6995ee46 has no named comparator/receipt calls in the listed bounded search; requested new runtime-binding path404. This cannot establish live consumer semantics or rule out dynamic loading. run_comparison_request returns final dict. The admitted handler must consume final return/exception; a disk receipt alone does not grant release. Final write uncertainty may leave partial or even parseable bytes, so UNKNOWN recovery remains mandatory. Actual installed caller source and appropriate qualification are still pending; no new consumer/glue is invented.

Core-r1 only uses the r2 helper's validation/measurement/exit functions, not its micro run_comparison. Frozen core/cashflow payloads/archives/manifests/source pins remain unchanged. This r3 is not silently substituted into them.

Git publication NOT_ATTEMPTED. Prior core github_create_tree aborted/UNKNOWN remains; no retry, alternate channel, commit/ref or Hub custody request. FinancialHELD, prior errors/fees,001/002 unchanged. Governance/independent technical acceptance and installation must follow the original line.
