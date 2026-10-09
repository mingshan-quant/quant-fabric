# Original Cloud Diagnostic Handoff

This is a verified failure handoff, not an implementation, trust-policy change,
new task approval, or retry instruction. Main owns any subsequent live action.

## Exact Inputs

1. NATIVE007-6644-6656.json: 16e8b78ef5c9fe326718202525e81cfacb2045a9f46ae6bdeeb7ab66544315c0
2. native-report.raw.json: 6a83d9de04f69e4dceab03b2332642b0e698a35a5ab64b477c0af31444ba0fb7
3. terminal-release.raw.json: 96cd23f5f7fe36076c86689d952cf3b82a50d0faf7ad5f265e2f3e9729f08447

These are original bytes, not reconstructed synthetic fixtures. Files1-3 plus
REVIEW.md, RESULTS.json and SOURCE_MAP.json are sufficient for initial analysis.
No database, catalog body, executable body or private key copy is required.

Cloud payload e60ec8376c6e672c338030555149103325f96bce,
metadata c754c40278d745746d187065006fed63aa3219d0,
namespace evidence/windows-catalog-name-r5-20261009.
Actual package29d1e5c57fd2b21b046ea4f88d1c4a723ed45fede270c8964830848838b1a872;
client8b1b5f38abbbc0fe08bb10bc625413a1c2ccbd40cb3e959ce6299636d3316180;
custodyfe403e147143970af2abc9423f880278361ad445606f155937f0a9e1032d11dd.

## Known And Unknown

The original006 tilde path now passes unchanged on actualWindows. The next
refusal is system_executable_untrusted_write_acl in _hold_catalog or its final
held-record recheck. Catalog identity/trust fields are not populated. The exact
failing object, owner, SID, mask, flags and ACE index were NOT captured.
Do not label this an untrusted catalog, a knownWindowsSID compatibility bug,
or an ACL false positive without the missing observation.

## Narrow Next Source Work

Preserve acceptance behavior. Before the existing refusal, record a bounded
diagnostic tied to the held handle: fixed object path/role, first-read versus
recheck stage, identity if already obtained, ownerSID and rejected ACE index,
kind, flags, length, mask, matchedWRITE bits and parsedSID. Distinguish actual
native API/parse errors from policy refusal. Use existing exact path scope and
ACL count/size bounds; export no secret file/catalog/executable bodies.

Keep current root, no-reparse, held identity, ACL rechecks, original TRUSTED set,
cache-only Microsoft FILE/catalog/MEMBER validation and cleanup behavior. Do not
add guessed SID exceptions, suppress unknown bits, bypass the failing check, or
replace member trust with path acceptance. Test diagnostic failure preserves the
primary and cleanup, and distinguish ancestor/file/recheck with targeted doubles.
Synthetic observations must never be presented as this missing real ACE.

Any changed source needs a new fixed successor and applicable independent review.
No007 replay, no task reset, no service or filesystem ACL mutation is authorized
by this handoff. Terminal release retains failed result and does not sign native
success or financial/Hermes governance. Main forwards these originals; this
review has not sent a message to Cloud or dispatched a new task.
