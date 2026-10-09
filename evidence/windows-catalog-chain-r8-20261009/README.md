# R8: one native-selected installed catalog chain

Engineering candidate only. Original task and Cloud branch continue. Main owns
package construction, native qualification and onsite adoption. No Windows task,
command, ACL change, service stop, production write, Provider or economic run was
performed by this delivery. No Root/Registry acceptance or new grant is asserted.

## Received failure and policy decision

Fixed Main commit `5135c5d45702227d1781b2989be7ecf903b66637` supplies native009.
Capture 90024B and report 12219B match SHA256 and original Git blobs. References and
exact observations are in RECEIVED.json. Existing failed009 and R7 remain intact.
The connector report bytes were restored to their original CRLF/no-final-newline
form; exact byte/hash/blob checks distinguish this from normalized display text.

009 rejected an effective CryptSvc write ACE on the fixed CatRoot GUID directory,
with SYSTEM owner. Its count of 17 observations is not 17 successful checks. The
root passage is only a control-flow inference; the report does not retain its
native name mapping. Catalog/member trust and query did not succeed or start.

Microsoft documents CryptSvc's catalog-management role and the installed catalog
store; these sources explain a bounded service-writer policy but do not prove all
ACL defaults on this Windows installation. Native EnumCatalogFromHash and
CatalogInfoFromContext already select a catalog for the held PowerShell hash.

- [Cryptographic Services](https://learn.microsoft.com/en-us/windows-server/security/windows-services/security-guidelines-for-disabling-system-services-in-windows-server#cryptographic-services)
- [Catalog files](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/catalog-files)
- [Native catalog enumeration](https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatadminenumcatalogfromhash)
- [Native catalog information](https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatcataloginfofromcontext)

The candidate changes R7's single-directory policy to exactly three objects:
CatRoot, its fixed allowed GUID directory, and the ONE file selected by those
native APIs. Other files in the same directory, descendants, other GUIDs, shared
ancestors and the executable receive the original policy. This is an explicit
versioned trust-policy delta requiring independent and real native qualification.

## Binding and retained checks

`_hold_catalog(path, member_handle=handle)` verifies the existing executable record
and stores one selection before fallible opens or ACL reads. Early refusal retains
that selection, without a second candidate/retry. There is no task-selected path.
Every scoped ACL call verifies that stored selection, bound Native object, existing
member, exact path/type and same held object's prior identity. The diagnostic dict
cannot authorize an exception. This is a trusted pinned Python-code boundary, not
protection from arbitrary malicious code modifying Python process objects.

CryptSvc stays outside global TRUSTED. Effective extra writes require the exact
SID and bounded native LookupAccountSidW translation to NT SERVICE/CryptSvc on
each current object and recheck. Its owner is still refused. Original SYSTEM,
Administrators/TrustedInstaller ownership, unsupported-ACE and other-write gates
are retained. Native translation with NULL starts with the local system and can
consult other lookup authorities; it is not an OS network-sandbox guarantee.

[LookupAccountSidW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-lookupaccountsidw)
documents the actual API used. No new nonexistent LocalW DLL export is assumed.

Original handles, resolved-path/reparse/type checks, ACL/identity comparisons,
catalog byte bounds/digest, cache-only Microsoft file AND member trust, publisher
match, member hash before/after and all resource cleanup remain. A signature alone
does not accept membership. Share modes are unchanged: file READ-sharing only;
directories READ/WRITE sharing without DELETE sharing. This is useful custody,
not complete filesystem isolation or prevention of every security-metadata change.
[CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)
defines those access/share semantics. Follow-up ACL/identity/digest checks remain
necessary. No evidence here certifies service binary identity or service behavior.

## Reproduce this affected scope

From this delivery directory:

```text
python -B tests/test_selected_catalog_chain.py
```

Complete test dependency closure is included: five runtime files and three fixture
files. No external original/report file is needed to run this test. Sixteen test
methods passed on Cloud CPython 3.12.14/Linux. They execute real Python custody,
catalog trust flow and ACL parser with explicitly synthetic Win32 buffers/APIs.
They do not load Windows DLLs, start processes or prove actual native ABI/trust.

Attempts 01 and 02 retain fixture-only errors in evidence; attempt03 is the final
successful run. The first cleanup assertion assumed initialization-only exception
metadata even for body failures; the second eagerly evaluated its missing fallback.
Both were corrected in the test, without further source change. All untouched
function AST pins and four runtime dependency byte pins match R7. Normalizing only
the added `member_handle` keyword reproduces the original catalog-signature AST.

## Main integration seam / remaining qualification

The Worker-facing `PowerShellCustody(PATH, deadline)` contract remains unchanged.
Main can pin SOURCE_INDEX.runtime_closure into its existing finite maintenance
package, preserving the other four runtime bytes. No new CLI, queue, task recipe,
arbitrary executable or path mode is introduced. Internal Native.acl context and
the internal catalog hold call are versioned together in the one custody file.

Independent source review must assess the three-object trust-policy delta. Main
must then verify actual source/package identity, same handles/resolved paths and
native CryptSvc translation on the selected objects, unchanged owner/other ACE
refusals, cache-only Microsoft catalog AND member signatures/publishers, final
hash/ACL/identity comparisons and cleanup. Real catalog-file ACL and trust have
not yet been observed as accepted. Synthetic acceptance cannot substitute them.

No automatic retry of008/009 is authorized by this package. Fees remain HELD,
Owner1.60 unchanged and2.17 unapproved. CostR4 remains staged/inactive. Formal
adoption and any applicable Root/Registry/resources belong to the original chain.
