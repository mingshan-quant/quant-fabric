# Fixed PowerShell offline catalog-member custody r3

Same Cloud task/branch, engineering candidate only. No Windows DLL, PowerShell,
Worker task, production mutation, model, paid call, resource or signature was
invoked. R2/private003/private004 and all original failures remain unchanged.

## Evidence received and root-cause levels

Main commit 80e15defb018a5c3acdfa5671bd62eb96d25fabe:
evidence/worker157-diagnostic-20261009/worker157/NATIVE004-6551-6555.json,
60547B/SHA25639691f977c6cef5cf471b89903d5a05fa0f68144f2cf72eb7e0206f70edf234a.
The full capture was actually read, parsed, and hashed. Its original UTF8 report
5288B/SHA2560d21e3394169302e04b1768a9b4765a51987b04c4ae46fc463124eb7835e952e
also matched. No original report/capture body is redundantly exported here.

Actual FILE verify LONG=-2146762496/0x800B0100 TRUST_E_NOSIGNATURE;
CLOSE=0, choice1, ui2/revoke1/flags12416, catalog_evaluated=false. The held file
identity/ACL guards completed; query PID=null/query_process_started=false;
handles_closed=true and content_read=false are OLD004 observations. Actual x64
pointer8/LONG4/wchar2/TrustFile32/TrustData88 and their field offsets match the
documented layout. No demonstrated ABI/path mismatch or account/login cause.
This proves an embedded-FILE coverage gap, NOT tampering or absence of a valid
catalog signature. Windows catalog availability/member/publisher/cache status
remain UNTESTED. Native return codes are authoritative; supplementary GetLastError
is not substituted. A 7-character git/commits read returned404; the existing
branch ref provided the full matching commit, and exact reads succeeded. This
was not a permission denial; the failed read is retained locally.

Actual Worker157 system-custody source at that commit is byte-identical to r2:
15674B/SHA1c552c292501da0de22b442829e04fdf8e6a17974ed5caea4ee27bb468d372cc.
Actual Worker157 private helper differs from r2 only in Main-owned contract/task
v3/003 -> v4/004 and one final blank line. This candidate changes ONLY custody.

## Minimal supported verification

Native.signature retains the existing embedded FILE verification first. Only
exact NOSIGNATURE with successful CLOSE and a bound PowerShellCustody permits
the separate catalog representation of the SAME held executable. Every other
code, exception, publisher failure or CLOSE failure still refuses; no new EXE,
no SignTool subprocess, remote download, catalog registration or network refresh.

CryptCATAdminAcquireContext2 binds the OS-component DRIVER_ACTION_VERIFY subsystem
f750e6c3-38ee-11d1-85e5-00c04fc295ee and explicit SHA256. Native hash calculation
uses the same read-share-only held member handle. Hash bytes and uppercase member
tag are recorded. Enumeration consults ONLY the local installed store, chooses
one candidate, and never searches additional catalogs or weak hash algorithms.
There is no SHA1 fallback. No candidate -> HELD, not proof of tampering.

The enumerated path must be a direct .cat member of
C:\Windows\System32\CatRoot\{f750e6c3-38ee-11d1-85e5-00c04fc295ee}.
No task/caller catalog path, UNC/device/ADS/alias/reparse/escape/extra directory,
CatRoot2, or arbitrary store is accepted. All catalog parent components and
the catalog file have native held identity and trusted-writer ACL checks. The
file is bounded16MiB and opened with FILE_SHARE_READ only, retained through use.

The catalog file itself must pass cached FILE Authenticode with the existing
Microsoft Windows/Microsoft Corporation leaf-name restriction; then the member
must separately pass WINTRUST_CATALOG_INFO/WTD_CHOICE_CATALOG, carrying the actual
catalog path, fixed member path/handle, calculated SHA256/member tag and same
HCATADMIN. A trusted catalog signature ALONE is insufficient. Member and catalog
signer names must agree. Both use the same GENERIC_VERIFY_V2, ui2/revoke1/0x3080
cache-only/revocation/MD2-MD4 protections. No positive nonzero status is accepted.
Native state VERIFY always has CLOSE; catalog and admin contexts always release.
Any unsuccessful cleanup refuses; first exception/cancellation survives secondary
cleanup failures, which remain independently recorded.

After trust callbacks, revalidate every held identity/ACL, recompute the member
hash, compare catalog raw SHA256/size, and recheck held state. During Job use and
normal exit, recheck the executable raw SHA256 and held catalog raw SHA256/size
and every held identity/ACL. Caller must never replace those checks with a
trusted pathname or embedded result alone. Original query/Job and ordinary
single-link private-file custody are unchanged.

Native catalog-member hashing DOES read the executable through its held handle
before catalog trust completes. R3 reports this explicitly, even if catalog
lookup later refuses. It does not copy/export EXE contents. content_read_basis
distinguishes native member hashing from raw SHA256 after verified signature;
raw_content_exported=false. Do not copy OLD004's no-body-read claim onto r3.
Raw catalog SHA256 and member subject hash have DISTINCT roles and need not be
equal to the executable's full raw SHA256.

## Reusable API, test closure and Main integration

Existing ABI unchanged:

    with PowerShellCustody(fixed_powershell_path, absolute_monotonic_deadline) as bound:
        # Existing bounded query and Job lifecycle inside the held scope.
        bound.check()

signature evidence preserves original FILE code/CLOSE and adds catalog records,
validation_basis and native read classification. CACHED_AUTHENTICODE_VALID remains
the compatibility token, with CACHED_MICROSOFT_EMBEDDED or
CACHED_MICROSOFT_CATALOG_MEMBER as explicit basis. A native pass is not independent
candidate acceptance, fresh online revocation, or private-channel qualification.

Complete isolated test dependency closure is bundled: five runtime files plus
one test file. Only qf_system_executable_custody.py changes; the other four are
unchanged original r2 dependencies, mechanically mapped in SOURCE_INDEX.json.
The included private helper retains its historical v3/003 compile/test identity;
DO NOT dispatch it or re-run003/004. Main integrates the changed custody file
into its separately versioned/package-pinned next maintenance helper/task, preserving
Main's actual source/contract fence. Cloud does not edit Main's Worker client,
task registration, package publisher or active generation.

From this delivery namespace:

    python -B -m unittest discover -s tests -p 'test_catalog_custody.py' -v

17 tests passed: real adapter/control flow with synthetic native API doubles;
embedded success, precise NOSIGNATURE alternate representation, other failures,
missing catalog, catalog/member trust/publisher rejection, path/ACL/reparse/size
refusal, hash/ACL/bytes drift, first-cancel preservation, cleanup rejection,
handle lifetime, ABI layout, and no query after rejection. Linux Python3.12.14
has wchar4; actual Windows Native requires wchar2 and exact x64 sizes. No onsite
signature PASS is claimed. No old suite or original task is repeated.

Main's necessary NEW onsite qualification must bind the exact new package/runtime,
fixed executable's held identity/ACL, SHA256 member hash, actual catalog path/
identity/ACL/raw SHA, both trust code/CLOSE pairs and actual signer, post-checks,
all cleanup, query/Job containment and original no-network/maintenance scope.
The first SHA256 catalog/strict store/publisher/cache may genuinely be unavailable
or rejected; preserve that bounded failure, do not widen paths/algorithms or
open network just to pass. Native APIs are synchronous; outer process deadline
and Job remain required, not replaced by Python monotonic prechecks.

SOP2.19 actual prior read:52295B/SHA
dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9.
Actual Cloud model/routing NOT_EXPOSED. Fee1.60 remains HELD,2.17 unapproved,
Provider0. No Root/Registry/grant/production/SSH login/deploy or research001/002.

## Official Microsoft sources actually read

- FILE vs catalog objects / cache flags:
  https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-wintrust_data
- Embedded FILE example / signed section scope:
  https://learn.microsoft.com/en-us/windows/win32/seccrypto/example-c-program--verifying-the-signature-of-a-pe-file
- Catalog-signed system file verification:
  https://learn.microsoft.com/en-us/windows/win32/seccrypto/using-signtool-to-verify-a-file-signature
- LONG and exact-zero success:
  https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust
- Member parameters and same SHA256 admin handle:
  https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-wintrust_catalog_info
- Explicit algorithm/subsystem:
  https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatadminacquirecontext2
- Held-handle hash API:
  https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatadmincalchashfromfilehandle2
- Local catalog lookup and separate context types:
  https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatadminenumcatalogfromhash
- Path and releases:
  https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatcataloginfofromcontext
  https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatadminreleasecatalogcontext
  https://learn.microsoft.com/en-us/windows/win32/api/mscat/nf-mscat-cryptcatadminreleasecontext
