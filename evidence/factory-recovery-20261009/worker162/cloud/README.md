# Fixed CatRoot CryptSvc writer compatibility R7

Isolated candidate, not Windows qualification or acceptance. Native008 remains
FAILED/HELD and is not replayed. Cloud made no Windows API, query, Provider, Worker,
financial, governance or production call. Main owns independent review and onsite
qualification. Current actually read rules are SOP2.19; RECEIVED.json distinguishes
those rules from the frozen R6 source baseline and actual008 evidence.

The original report shows a successfully parsed effective write ACE on the fixed
CatRoot directory for the SID reproduced from CryptSvc. The existing fixed policy
has only SYSTEM, Administrators and TrustedInstaller. Its refusal is consequently
correct under that policy; this is not evidence of damaged signatures, failed
Windows API, invalid credentials, or a tampered service. The independent review
explicitly leaves the service meaning and trust treatment unresolved. Cloud's
service-name calculation matches the actual SID and the existing TrustedInstaller
control. It is not native evidence of this machine's service executable or token.

Microsoft's [system-service description](https://learn.microsoft.com/en-us/windows-server/security/windows-services/security-guidelines-for-disabling-system-services-in-windows-server#cryptographic-services)
identifies CryptSvc as the service providing catalog-database management and Windows
file signature checks. [Catalog-file documentation](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/catalog-files)
identifies CatRoot as the installed catalog location. Microsoft's
[service SID contract](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_sid_info)
describes `NT SERVICE\SvcName` and using native SID/name translation; its
[service-account guidance](https://learn.microsoft.com/en-us/sql/database-engine/configure-windows/configure-windows-service-accounts-and-permissions)
states that a per-service SID derives from the service name. These sources support
a separate, narrow catalog-manager role rather than expanding the global TRUSTED
set. They do not assert that every service or every write permission is safe.

Only qf_system_executable_custody.py changes at runtime. The default two-argument
validate_acl behavior, global TRUSTED set, WRITE mask, owner restriction and parser
bounds remain. The versioned exception is reachable only for the exact canonical
CatRoot directory, with its existing held-handle identity independently checked
again before ACL reading. It never uses the mutable diagnostic dictionary as an
authorization input. It accepts only the exact CryptSvc SID as an additional
effective writer, after a bounded native name check returns `CryptSvc` in the
`NT SERVICE` domain. Other writers, CryptSvc ownership, catalog files, subsystem
directories, CatRoot2, PowerShell, parent directories and path normalization
substitutions retain the original refusal. These exclusions are intentional; a
later native refusal on another object is separate evidence, not a reason to
silently extend this policy to all catalog paths.

The native check uses the already held ACE's SID pointer and the already fixed
Advapi32 library. [LookupAccountSidW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-lookupaccountsidw)
uses two fixed 256-character buffers, no growth/retry, no shell or account changes.
Its return/length/matching predicates and supplementary last error are recorded;
actual returned account strings are not exported. NULL starts translation on the
local system. The Microsoft API can consult domains for unresolved names; this
candidate does not promise an OS network sandbox or nonexistent local-only DLL
export. Applicable onsite network protection and actual local resolution remain
Main qualification inputs. Mapping zero, overflow, mismatch or interruption holds
the operation and closes existing handles. Mapping is repeated on recheck.

Catalog identity, digest, cache-only Microsoft FILE/catalog/member trust, final
member hash, held-file identity/ACL checks, deadline and cleanup are unchanged.
Allowing a directory's catalog-manager writer is not acceptance of a catalog or
executable. The full synthetic chain and failing catalog/member/publisher/digest
controls exercise those retained gates. This introduces a scoped trust role and a
new native read ABI, so it requires independent review and onsite qualification
before Main may decide adoption. No such qualification is fabricated here.

Run from this complete delivery root:

```text
python -B tests/test_cryptsvc_scope.py
```

14 new test methods pass on Cloud CPython3.12.14/Linux, using the real parser,
custody, native-call ABI and signature logic with synthetic buffers/API doubles.
These are not native Windows results. Original R6/008 artifacts and their tests
were not rewritten or rerun. No future signature is a candidate construction gate.

Fee CNY1.60 remains HELD; there is no CNY2.17 approval here. Cost R4 remains custody
only/inactive by Main's report. No Root, Registry, old scope, grant, queue, ACL,
service settings or research001/002 was changed. Model routing was not exposed.
