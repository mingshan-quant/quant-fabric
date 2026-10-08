# Independent Final R4 Exact-Profile Review

## Finding

**R4-H1 / P3, helper-only boundary:** snapshot line 148 checks a decoded key with `_SECRET_KEY.fullmatch`, while plain JSON key validation at line 199 uses `_SECRET_KEY.search`. For the synthetic key `prefix_api_key_suffix`, plain JSON is held but Base64 encoding of that same key passes direct `_safe_json(raw, reviewed=True)`. `review.py` independent test 11 reproduces the distinction without any real secret and persists `R4_H1_HELPER_BOUNDARY.json`. This means an unconditional claim that every encoded sensitive JSON key is hard-rejected in reviewed mode is not established.

**Current exact-profile reachability is excluded:** only the three pre-reviewed fixed `.md` identities can obtain reviewed mode through `_entry`; there is no JSON profile. Caller `reviewed` metadata is rejected; changing release profile/root/path/size/SHA is rejected before root reads; an unknown JSON containing the same synthetic encoded key is held with zero originals and incomplete coverage. No approved identity, source table or scope is patched to make this example reachable. This is a bounded helper contract issue, not an observed Worker155 secret leak, and not a blocker for the unchanged three-document maintenance qualification. Do not add profiles or broaden reviewed JSON under this verdict; such a change needs repair and affected re-review.

## Decision

`QUALIFIED_LIMITED_R4_THREE_EXACT_SAFE_PROFILES_FOR_ONE155_TASK002_MAINTENANCE_QUALIFICATION`.

From this independent **source/scope review**, Main may proceed to exactly one Worker155/task002 maintenance qualification after Hooke's separate publisher/package review and the normal authenticated activation/claim gates. This is not production/economic/Hermes acceptance, not a publisher or typed-client review, and not proof that Worker155 has executed. No dispatch was performed here.

Required identity for that one test:

- source SHA `7b4511baf3bd2432bf0ee613d82bb40e78d48672d5ee5cc9c8f163a412fe42d4` (31955 bytes);
- tests SHA `e43672dba1e2b6601345ec52c84942ee9b31607c37c66137e7e0c1eb1c1a4226` (53882 bytes);
- exact scope SHA `d3a80152e988d6eec38b1f7a63a7dd1e8b3b2654ffef2aa7a28531c879ee6c43` (1871 bytes);
- task `qf-factory-integration-20261008-b-snapshot-002`, contract `qf-factory-maintenance-snapshot-20261008-v2`;
- the same three root0 path/SHA/size profiles only, PAGE_SIZE=64, hardlink exemptions zero. Do not reuse task001 or its completed package identity.

This source-delivery manifest is not a Worker155 package manifest. Main/Hooke must bind the final actual package and activated source pins, including the integrated client, and preserve the old result history. Actual native current claim, direct current-process SYSTEM-token reading, raw returned bytes, complete source pins, and finalizer/terminal result remain evidence to obtain during task002, not inferred from Mac fixtures. Missing or held entries must keep gaps; success envelope is not full coverage or formal acceptance.

## Independent Results

The frozen named author suite was independently rerun: **64 tests, exit 0**, 3.859 s. No whole-repository discovery was used. A further **11 independent cases, exit 0** includes ten positive/refusal regressions and one intentional helper-boundary counterexample; its PASS proves the boundary exists, not that a general reviewed-key guarantee passed. Exact commands and original output are in `AUTHOR_RAW.txt`, `INDEPENDENT_RAW.txt` and command/exit JSON.

The independent fixtures use the actual frozen R4 snapshot and byte-exact R3 custody/guarded/canary support bodies in their fixture package. Current claim, local client and direct SYSTEM identity remain synthetic fixture bindings. Author package fixtures have their original dummy source-body bindings; their PASS is not actual loaded-package authentication. No native Windows run or typed-client/publisher acceptance is asserted by either suite.

### Original Native Availability Counterexample

The three old native-held originals were reused from this reviewer's frozen known SAFE authority bytes, matching the author's copies and native task001 digests:

| Root | Path | Bytes | SHA256 |
| --- | --- | ---: | --- |
| 0 | hub-handoff/SOP.md | 48365 | c664affee9b28ddb0887bb7d9f0ada3a57ef87aabb3dff2b620708e90db0b0d2 |
| 0 | hub-handoff/SCOPE.md | 1020 | cb69c93287016603bd7d238fafc59091119c65001455c179b9bf5df4929a28f1 |
| 0 | reports/recon-snapshot.md | 24441 | 9d3c9cda888f76baa4bdb729d9415a7593b14417a5d094b87bee159c8e9c8ab7 |

In an independent mixed corpus, all three return exactly their original UTF8 bytes and raw SHA, `REVIEWED_HASH_AND_SECRET_GUARD`, 73826 content bytes, 3 originals. Candidate invocation leaves all fixture/package files unchanged. Simultaneously, unknown OFFICIAL is unopened `UNREVIEWED_BODY_HELD`, without fabricated SHA; the original synthetic opaque long filename is unopened/redacted; secret filename stays metadata-only; two real local hardlinks remain rejected. The same result has `scope_complete=false`, `enumeration_complete=false`, `result_accepted=false`. Full local fixture output is preserved as `INDEPENDENT_MIXED_RETURN.json`, explicitly NOT Worker155 return.

Standalone SOP's exact 7-character first token, SCOPE/recon's exact shared 32-character token and recon's 40-hex collision remain held without reviewed identity. Only hashes/positions derived from the prior traces are used; no candidate token plaintext is printed. Ordinary-looking URI, Windows path or long engineering identifier remains opaque-held. There is no generic syntax exemption.

### Identity, Secrets And Drift

- Same bytes under another root/path do not inherit the profile. Changed bytes at the approved path lose the profile and, when opaque, are held. Normal harmless unknown plaintext may still return as `UNKNOWN_BYTES_VALIDATED`; that is detector validation, not public-profile authority. It must not override unrelated gaps.
- Rebound manifests with changed profile root/path/SHA/size fail `manifest_scope_required` before original root body reads. Caller-supplied `reviewed=true` fails fixed params before I/O. The source and authenticated scope have identical three-profile bodies.
- Eight synthetic late-secret cases after an earlier harmless opaque collision remain held in reviewed mode: literal credentials, short-padded `cHdkPTc=`, empty-pwd encoding, percent/hex escape, Base64 API key and URL/path-wrapped short credential. Original Base64/hex/Unicode sensitive JSON keys and short encoded JSON values remain held in both modes. R4-H1 is the explicitly retained composite-key limit to that coverage.
- A real `st_nlink=2` at the exact approved SOP path cannot bypass custody; only the other two independent files return and coverage stays incomplete. No lifecycle edits, hardlink bypass, native file rename or production copy was used.
- A known SCOPE file changed just after custody read fails the original post-read identity check and is not returned. Terminal snapshot source drift after three eligible reads fails package revalidation, withholds all 3 and clears discovery/body output.
- PAGE_SIZE=64, global256, depth2, file128KiB, content2MiB and 60s deadline are unchanged. Missing fixed root remains MISSING plus incomplete coverage. The named 64-test suite covers exact-page/global EOF uncertainty, held-read byte accounting, strict/nonfinite JSON, original F1-F5, source/claim/generation drift, native token loss, reparse, denied reads and terminal callback gates. These are local fixture regressions, not a new OS sandbox or atomic filesystem proof.

## Change And Freeze Boundaries

Ten critical R3/R4 function ASTs were independently compared, including claim/release/runtime identity/direct token reader/package/terminal gates/directory/metadata/collect/strict JSON; all match. `INDEPENDENT_GUARD_AST.json` is independently generated rather than copied from the author claim. Supporting custody, guarded and canary bytes match fixed R3 and the author's current corresponding source bytes; see `SUPPORTING_PINS_POSTCHECK.json`. Body/encoded scanning and profile/entry selection are the reviewed behavior delta. The module's new urllib.parse unquote is only stdlib in-memory decoding, not a network call.

Author delivery manifest artifacts/freeze were hash/size verified and captured before execution. Original task001 native result and diagnosis manifest remain byte-unchanged. The provisional R4 source and failed intermediate outputs remain author history, not the accepted package input. No old FAIL, native originals count or coverage was relabelled. `POSTCHECK.json` and `EVIDENCE_MANIFEST.json` bind this new independent directory separately.

No Cloud/Hub connection, model/QQ/payment, large-library scan, production write, source edit, package publication, task dispatch or Hermes signature occurred. Review test effects are limited by a local audit hook to this output directory; it is not a full OS sandbox claim. Hooke's publisher review, Main's actual155 authentication/task002 result, cost/governance and any subsequent production/economic acceptance remain separate.

## Reproduction

`review.py` carries the frozen-loader setup, exact fixtures and test11 helper counterexample. `AUTHOR_COMMAND.json` and `INDEPENDENT_COMMAND.json` preserve the run argv. Reproduce using the frozen candidate copies and a fresh output copy to preserve this evidence manifest; run only `review.py author` or `review.py independent`, not author freeze/build/publish scripts. All alleged sensitive values in the new counterexample are explicitly synthetic.
