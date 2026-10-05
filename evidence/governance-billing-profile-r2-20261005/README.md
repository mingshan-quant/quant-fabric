# Source-bound billing profile / quote r2

Same Cloud Source24 task and branch; additive engineering candidate only.
Prior 6477e493 payload/metadata, one-send wrapper, CAS, financial HELD and all
historical failures/costs are unchanged. This is not a provider entry or grant.

The r1 producer accepted only None or a synthetic profile. The new
`billing_profile.build_profile` uses the public **real** deepseek-recipe ABI:

`exact final body -> ChatCompletionRequest -> ConversionOptions -> complete
conversation -> DeepseekV41Encoding -> Tokenizer.from_str -> complete token IDs`.

It also renders the full prompt and cross-checks those IDs against
`Tokenizer.encode(prompt)` (the official binding disables extra special tokens).
Roles, system text, reasoning prefix, generation header and special tokens are
counted; it does not sum message text alone or estimate tokens from bytes.
The full supplied profile is recomputed on consumption; caller-written bounds,
updated checksums or a future signature cannot replace this computation.

`quote` accepts a verified real release and can produce a numeric
`SOURCE_BOUND_QUOTE_FINANCIAL_HELD`. `verify_quote` reconstructs it. The numeric
amount is conditional on the independently bound model/renderer/tokenizer and
observed tariff window; it is not an immutable future provider price promise.
Financial admission and provider permission stay HELD/false even when a quote
exists. Actual cost stays null/UNKNOWN; no native SDK or provider observation is
claimed. No AIAgent, sockets, downloads, queue, new ledger or finance backend.

## Sources actually checked

- [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/)
  documents the generated-completion cap and reasoning within completion usage.
  Real path therefore accepts **max_tokens only**; the r1 compatibility alias is
  preserved in the old code, not silently treated as an equal provider cap.
- [Current model card](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash)
  points to its reference encoder and official recipe. Jinja is not required.
- [Official recipe](https://github.com/deepseek-ai/deepseek-recipe/tree/8cadfede7063c896b944e7bae05daa3549ae97ea)
  source and Python/Rust binding signatures were fetched at that exact commit.
  See source-index.json for every original path/blob/SHA; bodies are not repeated.
- Recipe's `static/tokenizers/v41/README.md` says its bundled tokenizer came from
  **DeepSeek-V4-Flash-Vision-Exp**, comparison revision
  `6821d6ad3681a4b137b066b76094fa82ebd0a380`, with an image-token change; published
  local SHA `81f64d1248a68ce3663e07ab3ee48b851e5df0e32d27cb98e4c9a268151e8d99`.
  This is not a verified byte-equivalence binding to today's V4.1-Flash artifact.
- Official token-usage page links a demo ZIP but does not identify its tokenizer
  as a version-pinned complete V4.1 chat-input binding. No demo/context example or
  bytes-per-token heuristic supplies a live bound here. list-models example was
  not queried as an actual model response or used as a spending cap.

## Concrete remaining technical inputs

1. Current model's **tokenizer.json original bytes and immutable provenance**,
   including normalization/pre-tokenization/added special tokens. Inspected model
   encoding revision is `dba1be0a40aa45a94ad051997016db3960a90277`; the exact desired
   source is `https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/resolve/` plus
   the verified model revision plus `/tokenizer.json`. A proven equivalence between
   that original and recipe's bundle could also settle the semantic question,
   but must not be inferred from the folder name. Config/Jinja is not a blanket
   additional requirement: the loaded tokenizer JSON plus official recipe must
   cover this deliberately narrow text-only request surface.
2. Local offline **deepseek-recipe 0.1.0** built from the fixed source, with
   `deepseek_recipe/__init__.py` and its actual `_native` extension fingerprint and
   build provenance. It is absent in this Cloud environment. No package install,
   model weights, full environment copy or provider call was performed.
3. An independently fixed release index binding these originals, the API alias
   observation and tariff observation to their applicable time window. This is
   technical provenance input, not spending permission or the candidate's future
   acceptance. Profiles cannot provide their own trust pin. The integrator must
   obtain expected release SHA from separately fixed originals/configuration.

Shell's bounded public HF metadata download failed with
`URLError: Tunnel connection failed: 403 Forbidden`; no file was written and no
retry/escalation/alternate-route download was performed. Web reads of the pinned
tokenizer/config pages were inaccessible. These conditions do not prove files
are absent at the provider. The public model card and official recipe sources
above were independently readable. Chat-completion and token-usage docs now
read successfully, so the earlier generic output-semantics gap is reduced.

## Executable interface and release trust

```sh
python billing_profile.py --r1-source PINNED_R1_COST_PREPARATION \
  --material ACTUAL_MATERIAL --final-body ACTUAL_FINAL_WIRE_BODY \
  --intent INTENT_JSON --tariff OBSERVED_TARIFF_JSON \
  --release-index FIXED_RELEASE_INDEX --release-index-sha INDEPENDENT_SHA \
  --release-root BOUND_COMMON_ROOT --out NEW_QUOTE_JSON
```

CLI performs only local reads/imports/calculation and exclusively creates the
output. Exit2 intentionally means financial HELD, including successful quotation.
Missing or drifting sources do not yield a numeric quote. It never invokes
`Tokenizer.from_pretrained` or downloads anything. Runtime and tokenizer may be
at distinct existing paths under the common root; no second installed identity
or environment copy is required. The actual package directory and loaded native
path must match their pins before AND after import/encoding.

Release index schema `quant-fabric/deepseek-release-binding/1` has:

| Field | Required evidence |
| --- | --- |
| model / served_version | deepseek-flash / DeepSeek-V4.1-Flash |
| recipe_source_commit / recipe_version | fixed 8cadfede… / 0.1.0 build provenance |
| not_before / expires_at | applicable source binding window; timezone required |
| synthetic_test_only | false for real verified sources; true never yields a real quote |
| tokenizer_revision / tokenizer_source_url | exact current-model immutable revision and resolve URL |
| api_model_binding_source | official pricing URL, independently checked alias in the fixed index |
| tokenizer | relative path, size_bytes, sha256 of the complete original JSON |
| package_directory | actual relative directory named deepseek_recipe |
| runtime_files | exact package __init__.py then native extension refs (path/bytes/SHA) |
| tariff_identity | exact observed tariff size_bytes/SHA, not caller-redated JSON |

Real __init__.py must equal published source SHA
`e52ab6b2dff1f2e33ef24ce346191b9a046de5c25b08a8c0f873293fe640cd5d`;
native extension additionally needs the trusted build identity. Pinning a binary
alone does not prove how it was built; that's part of the independent source
index qualification. The index is not a source of new funds or a signing key.

Intent adds `quote_constraints.maximum_tariff_age_seconds`, an explicit positive
age policy (supported ceiling 86400 seconds, no production default). Both that
age and release/request expiry bound quote validity. Model/tokenizer drift,
stale or redated tariff, changed wire bytes, profile integers, disabled thinking,
unknown request fields, message name, tools/media, padding or truncation refuse.
Current narrow real path intentionally rejects response_format and uncovered
fields rather than silently drop them from the measured input.

## Verification and retained boundaries

`QF_COST_R1_DIRECTORY=/path/to/fixed/r1 python -m unittest -v test_billing_profile`

17 **new** tests PASS on Cloud Python3.12.14. They use explicitly synthetic ABI
modules/tokenizers plus one measurement double proving the real quotation branch
is executable. This is structural compatibility evidence, not a real tokenizer
count or an independent review. Old CAS/27 tests were not run. R1 source/tests/
bridge are fixed dependencies, not duplicate exported bodies.

One forced wire request is already the inherited design. A failed/timed-out or
length-limited attempt keeps the entire computed input + max completion ceiling
reserved, actual cost UNKNOWN, no refund/retry; this does not require separate
failure receipts before a quote can be calculated. The module does not mutate
reservation records; actual reservation still belongs to original guard/CAS.
Provider price changes beyond the observed contract are not magically covered.

Applicable finite fees/deadline, real upstream resource and atomic finance
consumer remain an independent original Owner/Hermes decision. Nothing here
removes c5e5da2 financial HELD, substitutes wrapper for grant, extends old paid
group, sends QQ, releases002, modifies credentials, merges or deploys.
