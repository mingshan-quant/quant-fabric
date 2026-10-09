# R7 CatRoot ACL Source Review

Verdict: **LIMITED_GO_EXACT_CATROOT_NATIVE_ACCOUNT_BOUND_ACL_SOURCE**. No blocking defect found in the affected source delta. This is not Windows native qualification, package approval,009 dispatch permission or governance acceptance.

## Fixed Source

Metadata `82455e415b75dcf80c86e4a3dda5fdbf0f87fea7`, payload `9b5e573867a98059056daa336943650c3f998ad0`, namespace `evidence/windows-cryptsvc-catroot-r7-20261009`. Manifest SHA256 `fc377dc7063b918baa710d2ea51d08636b1a12418b195638653c893c0bfa2f8f`; all16 files/185837B match sizes, SHA256 and Git blobs. Custody SHA256 `652b47eb11873eecab7bd10cb8578b6f7682b79045e3346ca79be6a0f7e85951`.

Relative to actual161 custody916d8245, only validate_acl, Native.acl and PowerShellCustody._read_acl change; Native._cryptsvc_account, _catalog_root_scope and the fixed SID constant are added. Global TRUSTED/WRITE, native identity/acquire, FILE/member/publisher trust, digest, held recheck and close functions retain their existing source.

## ABI and Authorization

LookupAccountSidW is obtained from the existing absolute-System32 advapi32 WinDLL. The declaration uses32-bit BOOL return; LPCWSTR system=NULL; PSID pointer from the same parsed ACE; two writable Unicode buffers; two32-bit DWORD length pointers; and a32-bit SID_NAME_USE output slot. The U32 output slot has the expected width/alignment for that enum; sid_name_use is diagnostic, not an authorization condition. ctypes array storage is supplied for each LPWSTR. Native.__init__ retains x64/2-byte-wchar guards. No shell, SID search loop, account mutation or caller-controlled computer name is introduced.

Each lookup allocates two256-character buffers, makes one call, and accepts only nonzero BOOL, returned lengths1..255 and case-insensitive exact CryptSvc / NT SERVICE strings. API failure, wrong strings, zero/overflow lengths and cancellation reject without a size retry. Tests exercise the declaration and real native method with inert callbacks; the Mac has4-byte wchar, so this is NOT a real Windows ABI execution result. Local-system resolution does not imply an OS network sandbox or trust in the service executable.

The exception is not a global trusted principal. Only canonical-spelled, case-insensitive exact `C:\Windows\System32\CatRoot` with directory=True reaches the scoped path. Native.acl independently calls real identity(handle,CATALOG_ROOT,True) and compares the original identity tuple before reading ACL. Tests use the actual Native.identity implementation,008's identity-shaped buffers and the same tracked handle; wrong final path, reparse/type mismatch or changed file index reject before LookupAccountSidW. No new handle substitutes for the held object.

Only the exact fixed SID on an effective allow ACE with WRITE bits can use the native binding. Owner still must be in original TRUSTED; service-owner, other untrusted writers, unsupported ACE kinds, executable/catalog file/subsystem/other ancestors remain refused. Successful binding is local to the ACL call and repeated during held rechecks; changed name/domain/ACL cannot reuse prior permission. Metadata dictionaries are not authority inputs. A failing diagnostic sink neither grants access nor replaces a native primary exception. Signature/publisher/member/digest/cleanup failures remain failures.

##008 and Test Boundaries

The raw actual008 report `5b55ea4e25571d29fc0c6661b2f9044061a8b874f548ddbf493eb9b335f2c3ca` establishes the rejected CatRoot ancestor SID and policy tuple only. The fixed SID is `S-1-5-80-242729624-280608522-2219052887-3187409060-2225943459`. R7 proposes a runtime native-name check for it. Neither008 nor author's deterministic service-name SID derivation proves the actual machine's LookupAccountSidW return. That actual mapping remains unproved; it is not retroactively inserted into008 evidence or demanded before source qualification.

Nine independent test methods pass, including9 lookup-negative vectors and15 scope-negative vectors, actual same-handle identity checks, real ACL parser/full custody with native substitutes, owner/other-ACE refusal, rechecks, diagnostic failure, cancellation and trust/cleanup refusal. Fourteen author synthetic methods replay separately and are not counted as independent cases. Python3.13 AST rendering uses show_empty=True to preserve author's3.12 pin format; fixed source/pins were not edited. The first independent run mistakenly resolved Native.identity through the author's constructor mock; the corrected fixture retains the actual class method and all tests pass. The original fixture failure is preserved, not a candidate counterexample.

Nonblocking evidence-label limitation: the inherited top-level success acl_policy still says TRUSTED_SYSTEM_WRITERS_ONLY. It is a generic legacy summary, not proof of this scoped exception. Actual native follow-up should rely on exact source identity and specific observations/outcomes, not that label alone.

## Allowed Transfer

Only this exact custody source and necessary downstream162/version/contract adaptations are source-qualified. The bundled historical private helper5ce13cccc is NOT the current161 baseline; actual161 helper is `ad4bc7d845ed06d65d5b7824c901c0e917fa386b985a3b5e9891ac24a846f094`. Do not overwrite it with the historical003 helper. Builder owns the new package/009 caller; their fixed byte identities need a separate small delta review, not a full-history rerun.

Actual Windows account resolution, held CatRoot compatibility, catalog/member signature acceptance, final custody and query/channel outcomes remain unproved. No future receipt is required to close this source review. Original008 stays failed/HELD; no replay or broadened trust is authorized. Reviewer performed local Git reads and offline fixtures only: no Windows/DLL loading, network/provider, SSH, task, production/repo edit, paid call or Hermes/Registry signature.
