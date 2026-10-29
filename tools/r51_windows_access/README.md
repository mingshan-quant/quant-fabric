# Windows access R2 candidate: native contract checks

This candidate implements the six changes requested by the first production
high-risk review. It is not installable until the new fixed source passes its
actual high-risk review and target-node gates. No installation is run by CI.

The existing workflow pins the complete manifest, checks eight captured source
lengths/hashes and parses the same UTF-8 bytes in PowerShell 5.1. It compiles
three literal C# blocks and exercises selectors, expiry, synthetic SDDL, raw CIM
UInt16 status/GPO predicates and inert recovery-action isolation. The expected
58 cases are a source assertion until this new candidate actually runs. Earlier
PR108's 47 cases and 622 type resolutions do not transfer to these changed bytes.

An incorrect manifest must be refused. The separate firewall sampler reads only
existing runner rules/profiles; it changes nothing and proves no target-host
enforcement. No installer/recovery, project service/account/firewall mutation,
signer, target-node access or deployment entry is called by the tests. Scope is
source construction, not instrumentation of every operating-system API.

Server2025 CI does not certify the target Windows11 host's ACL, OpenSSH, real
expiry or signing context. All target acceptance remains NOT_RUN.
