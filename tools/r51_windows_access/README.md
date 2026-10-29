# Windows PowerShell 5.1 contract checks

This frozen source snapshot is for CI parsing, embedded C# compilation and pure
selector, expiry and in-memory service-descriptor tests. It is not an installable
Windows access release. The first high-risk review requested changes to protected
temporary compilation, the clean elevated host, challenge receipt timing,
effective firewall validation and the original-signer bridge load path. Those
production blockers remain open in this snapshot. The unsupported `[ulong]`
accelerator has been replaced by `[uint64]`; the test also resolves type literals.

The existing `r51-access` workflow invokes `test_windows_readonly.ps1` in
Windows PowerShell 5.1 on a disposable Windows Server 2025 runner. It parses eight
source files, compiles three literal C# blocks and calls only pure predicates and
the synthetic DACL transform. It invokes no installer, recovery, account/service/
firewall mutation, or signing entry. `windows_readonly_precheck.ps1` is parsed
but its target metadata collection is not run by CI. A separate step runs
`sample_firewall_metadata.ps1` to read existing runner profiles/rules and preserve
the actual CIM property values and types. It changes no rule or profile and makes
no enforcement claim about either the runner or the target node.

The workflow pins `PS51_CI_MANIFEST.json` by its full hash. The test checks that
hash and every source length/hash before parsing the same captured UTF-8 bytes.
Output records source hashes, runtime and counts. Its mutation scope is a source
construction claim, not instrumentation of every operating-system API. CI success
does not prove the target Windows 11 host's
ACL, firewall, OpenSSH, real expiry, signing context or migration acceptance.
Owner/platform action and an approved fixed production release remain separate.
