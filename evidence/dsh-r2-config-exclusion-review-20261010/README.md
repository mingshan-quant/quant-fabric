# R2 Static Profile Config Exclusion: Independent Reproduction

Recorded during 2026-10-10 03:49 Asia/Shanghai (clock readback 2026-10-09 19:49:57 UTC). This is a synthetic, zero-network source review, not a Windows execution, production acceptance, or resource grant. The initial draft's 03:52 timestamp was not a measured event and is corrected here.

- Original Cloud payload: `8add176005f509811d7acdf68ef482417d77b8e2`.
- Metadata: `c5763dd5fd55b504fa24c0104162522d2d565d12`.
- Delivery manifest SHA-256: `d5645ec48628a91804d5c23c76edf7691e2b7578645c6e66d62e4ebc544152c9`.
- Source: `evidence/dsh-profile-rc2-selected-r2-20261010/runtime/worker/qf_dsh_rc2_profile_snapshot.py`, `patch_shape`, lines 97-107 and its consumers.
- Original Cloud remains source repair owner; Main remains Worker/Hub integrator. This review changes no Cloud implementation.

## Finding and Disposition

P1 R2-STATIC-01: quoted/spaced `config` keys and indentless config sequences leak the synthetic `SYNTHETIC_PRIVATE_VALUE` into public `entries` while claiming `config_values_output=false`. Unmodified R2 reproduced the same result on Python 3.9.6 and 3.13.3. Its original 16 tests passed; the independent eight-case suite has three failures in this single finding family. No real credentials or private configuration were used.

R2 is held from live collection. Main's strict public-schema projection cannot distinguish a private value already misclassified as a valid public ID. Preserve R2, repair only the affected source boundary in a successor, and rerun these synthetic cases. No Node, plugin, model, YAML expression execution, or relaxed original guard is needed.

`HANDOFF_MAIN.json`, `REVIEW.txt`, and `config-exclusion-reproduction.json` are unchanged reviewer originals. The three YAML files are exact failing synthetic inputs. `independent_tests.py` is the original review harness: it expects the delivered R2 tree in the sibling directory named `cloud-dsh-rc2-selected-r2`; its local path and output plumbing are not a production interface. `evidence-index.json` indexes the full local review, including raw originals retained by Main; only the relevant subset is copied here. It is not a claim that every indexed file is included in this Git directory.

Next consumer: original Cloud task `01a0fea2-92db-7268-a6ac-326d6661102f`; its source successor requires affected-scope independent verification before Main uses it in a new Worker package. The separately running bounded-runner and USN checks continue without production writes.
