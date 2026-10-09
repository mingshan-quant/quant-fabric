# Exact Public Package Match

MATCHED. Current Worker-observed package.json7333B/SHA256
`0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac`
is byte-for-byte identical to package/package.json inside the official npm
`@deepseek-ai/dsh@0.2.0-rc.2` archive. This recovers the actual package metadata
without a new Windows task, reinstall or package execution:

```json
{"name":"@deepseek-ai/dsh","version":"0.2.0-rc.2","bin":{"dsh":"lib/bin.js"}}
```

## Provenance And Bounds

Candidate selection used only the existing fixed official handoff
`../freqtrade-upgrade-capacity-20261007/harness-official-20261008/OFFICIAL.json`:
0.2.1-alpha.1 and0.2.0-rc.2. Old0.1.5-rc.1 was the third permissible candidate
from the original recon, but it was NOT requested after the second matched.
No npm version enumeration or whole-cache scan occurred. Exact npm cache-key
lookups were misses; the scoped existing preparation directories contained no
package.json or archive cache. Four small HTTPS downloads totaled64874B.

Official fixed sources:
- [Version metadata](https://registry.npmjs.org/@deepseek-ai%2fdsh/0.2.0-rc.2)
- [Published archive](https://registry.npmjs.org/@deepseek-ai/dsh/-/dsh-0.2.0-rc.2.tgz)

Metadata:7910B, SHA256
`1510cc60fea3ecfd2aca2e4762e10a17ab2353b784a8cdef813b7a412e1c091e`.
Archive:24265B, SHA256
`bd27847c445cd68a565ac1f91c06bbbcc7639ef93071f678bb59c5ebaff38859`.
Both registry SHA1 and SHA512 SRI were verified against downloaded archive bytes.
The package member was read in memory, not unpacked or run. Its raw formatting
and line endings were retained, with no JSON reserialization before comparison.
This is source/integrity evidence, not verification of an npm publisher signature.

The first candidate0.2.1-alpha.1 has a7779B member SHA256
`dbb4a7c1d88c412278fc8baccac7553f6d2310e85f5ffea1470a30106e99c688`:
NOT MATCHED. Both candidates and their original metadata/archive/member bytes
are preserved. No additional candidate search is needed or authorized here.

## Precise Failure Attribution

Offline replay evaluates the unchanged original helper AST at line945 against
these exact bytes. Name mismatch=false; version mismatch=true; bin mismatch=false.
Thus this combined INSTALLATION_IDENTITY error is now specifically attributable
to installed metadata0.2.0-rc.2 versus the guard's reviewed0.1.5-rc.1, not a bin
mapping mismatch. It remains unknown who changed the installed package or when.

This supplements the earlier correct UNKNOWN field-level diagnosis; it does not
rewrite that historical report or failed001. It does NOT prove native lib/bin.js
bytes equal the published member, a fully consistent installation, transitive
dependency pins, profile compatibility, or authorization to loosen the version
gate. Cloud can use the actual package identity for a minimal compatibility delta
with the existing guard/pin controls, without asking Windows to report these same
three fields again. Frozen164 and all original sources remain unchanged.

`RESULT.json` contains public fetch/source receipts. `EXACT_GATE_REPLAY.json`
binds actual Worker raw evidence to archive equality and the original predicate.
`match_public.py` made the bounded public downloads; `verify_match.py` performed
only offline verification. No npm CLI, Node, SDK, Provider, model, remote Windows,
installation or Cloud source modification was performed.
