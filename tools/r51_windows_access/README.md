# Windows access R2 candidate: native contract checks

This candidate implements the six changes requested by the first production
high-risk review. It is not installable until the new fixed source passes its
actual high-risk review and target-node gates. No installation is run by CI.

The existing workflow pins the complete manifest, checks ten captured source
lengths/hashes and parses the same UTF-8 bytes in PowerShell 5.1. It compiles
three literal C# blocks and exercises selectors, expiry, synthetic SDDL, raw CIM
UInt16 status/GPO predicates and inert recovery-action isolation. The expected
101 cases are a source assertion until this new candidate actually runs. Earlier
PR108's 47 cases and 622 type resolutions do not transfer to these changed bytes.

An incorrect manifest must be refused. The separate firewall sampler reads only
existing runner rules/profiles; it changes nothing and proves no target-host
enforcement. No installer/recovery, project service/account/firewall mutation,
signer, target-node access or deployment entry is called by the tests. Scope is
source construction, not instrumentation of every operating-system API.

Server2025 CI does not certify the target Windows11 host's ACL, OpenSSH, real
expiry or signing context. All target acceptance remains NOT_RUN.

The first PR109 native run failed on a nonexistent flat LocalAccounts manifest.
A separate read-only job then proved that the installed system manifest is
under version directory 1.0.0.0. The shared captured-SHA resolver now examines
only the two fixed system module roots, checks source owners/ACLs and caches
one selected absolute path/hash. Five pure selection cases cover version and
root priority, ambiguity and missing sources. This new cut has not run yet.

Native metadata then proved that every manifest is inside those fixed roots.
The first resolver used an ambiguous comma/addition expression, now replaced
by an explicit two-element function with an actual-value fixture. A separate
loaded-module rule permits only the evidenced CimCmdlets GAC DLL with its exact
module/type/implementing-assembly binding and trusted filesystem checks; it
does not add a discovery root. Six binding fixtures reject altered identities.
The new source is pending native execution and complete production review.

The next native check passed system-layout observation and recorded 60 imported
modules before refusing three further nested implementation assemblies. The
exact binding table now covers only the four observed Cim, Management, Utility
and Security binary identities and paths, with 28 pure identity/binding cases.
All other paths are still refused; native results for this new cut are pending.

The complete diagnostic observed 43 unique qualified commands; 15 legitimate
Functions are direct CDXML exports of the selected NetConnection, NetSecurity
or NetTCPIP manifest. The shared resolver now binds the selected parent,
export metadata and one protected direct Cim child. Object reference identity
is not used. CI aggregates the 43 observed rows plus eight rejection cases.
Production consumers use the same validator; native acceptance is pending.
