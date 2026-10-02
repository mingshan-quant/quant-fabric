# Independent limited technical review: disposable delivery cache ref

Review completed UTC: 2026-10-02T18:51:27Z.
Role: independent technical reviewer; no implementation ownership, deployment, or production acceptance.
Root: `/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs`.

## Findings first

1. **[P2, pre-existing] Automatic failure rollback does not restore the installation receipt.** In `deploy/hub_github/install.py:141-149`, only receiver, config, and observer are included in the rollback preimages/transaction targets. At lines 161-163, `receipt.json` is replaced before the COMMITTED journal write. If failure occurs after receipt replacement, lines 164-172 restore those three targets but leave the new receipt. Similarly, `recover()` at lines 177-216 restores only those three targets. The hook at lines 19-28 then rejects the stale receipt's ROLLED_BACK/RECOVERED_ROLLBACK transaction or receiver hash, returning CONSUMER_FAILURE instead of restoring the previous consumer's operation. Independently reproduced both ordinary commit-journal failure and hard stop immediately after receipt replacement, on an already installed hook. The receiver/observer/config bytes were restored; the receipt was not; the mocked runner was never invoked. This is fail-closed availability loss, not acceptance bypass. Installer bytes are identical to the local baseline, so this is NOT introduced by the refspec patch. No fix made. A claim of complete automatic rollback at every failure boundary is **NO_GO**.

2. **No blocking regression found in the narrow production diff.** The new `delivery_refspec()` at `tools/hub_github_delivery.py:84-86` validates the source branch and emits exactly `+refs/heads/<validated branch>:refs/remotes/delivery`. Its only production call is the existing source FETCH at line 454. The plus permits replacement of a disposable local tracking ref; it is not a force push, remote rewrite, request identity rewrite, or bypass of commit/manifest verification. The changed test at `tests/test_hub_github_delivery.py:70-100` is correctly placed and does not reference `first` from the preceding test.

## Verdict and rollback qualification

**GO -- limited technical correctness/regression verdict for the reviewed cache-ref patch and explicit CAS reverse-install rollback path.** The latest bounded repository suites passed independently: 24 delivery tests and 6 installer tests. Five additional temporary-fixture checks completed; two establish the pre-existing rollback defect above rather than certify fault rollback.

This GO is conditional on the deployment owner using exact live observer/receiver CAS identities, unchanged live configuration, the existing exclusion lock, verified retained preimages, and readback of a consistent receiver/config/observer receipt plus COMMITTED transaction. The parent's production identity/preimage preparation was reported by the user, not independently inspected here. No deployment occurred in this review.

**Qualified rollback:** for a successfully committed receiver-only upgrade, reverse-install the verified receiver preimage through the same installer, with expected observer = exact current observer hash and expected receiver = exact patched receiver hash, and unchanged config bytes. This produces a new consistent COMMITTED binding and preserves the already installed observer hook. The newly added repository test independently verifies old/new/old function behavior; the supplemental reverse-install check verifies the actual baseline/reviewed receiver bytes, preserved observer/config bytes and receiver mode, and hook binding/runner invocation using a mocked runner. It does not execute the real receiver or connect to GitHub.

**Not qualified:** treating `--recover-transaction` as rollback for a COMMITTED upgrade (it returns NO_PENDING_INSTALL_RECOVERY), copying only the old receiver while leaving a patched receipt binding, or claiming automatic exception/crash rollback always restores service. For a PREPARED transaction, recovery is required before any retry; after recovery, receipt/COMMITTED binding must also be verified or re-established through an authorized CAS install. Do not erase old journals/receipts, task bindings, staged evidence, or published facts. Reverting receiver code also intentionally reintroduces the divergent-branch fetch bug. Local cache-ref movement and previously published remote receipts are not undone by code rollback.

This verdict is NOT Hermes independent signature, Registry consumption, canonical/root authorization, production adoption, end-to-end remote acceptance, or economic evidence. It does not replace those gates or transfer implementation ownership.

## Exact reviewed identities

Latest files, SHA-256:

| File | SHA-256 |
| --- | --- |
| `tools/hub_github_delivery.py` | `e3f17ebaf956fb9257716117b5630f96403cfdd5617ab26917dfc3725b89fda4` |
| `tests/test_hub_github_delivery.py` | `d3a5c1870078ae63e1deedf24429382e945460dfc81f7ee7c4d7fbd2a204cdf9` |
| `deploy/hub_github/install.py` | `a1d98adf6049388ddad52c7242da15f4bb656b719e9e6d8d956e665de37509e8` |
| `tests/test_hub_github_install.py` | `027cb1d6f3aadfbf9304b0cd638f36a13ec4d4e32a277c85d6663625d940e4a9` |

Local comparison object: `290b0b8ac468702343aa8d0246984c8b76ca1c4a`, already present; read via `git show`, never fetched. This is a source comparator, NOT an attested production preimage. The production script diff adds only the validated helper and replaces only the delivery-fetch refspec expression. The installer implementation is byte-identical to that local comparator. Delivery test diff adds only the divergent-ref test; the later installer test addition is included in this final review/hash. No broader old PR/global audit was conducted.

## Offline execution evidence

Runtime: Python 3.13.3; Git 2.49.0; macOS.
Both suites and supplemental checks ran under this execution envelope:

```sh
env PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
  GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null \
  sandbox-exec -p '(version 1) (allow default) (deny network*) (deny file-write*) (allow file-write* (subpath "/private/var/folders") (subpath "/private/tmp") (literal "/dev/null"))' \
  python3 -B -m unittest discover -s tests -p test_hub_github_delivery.py -v
```

Installer command: identical envelope, with only pattern `test_hub_github_install.py` substituted. Discovery was restricted to these exact two filenames, not whole-repository discovery. Source imports were examined first. Git fixture configuration/hooks were isolated; Python bytecode writes disabled. Network operations were denied at OS sandbox level, and filesystem writes allowed only in temporary fixture locations and `/dev/null` during test execution. Real Git fetches used only local temporary repositories. Feedback operations and hook child execution were mocked where applicable. No SSH invocation, external message, remote Git operation, live observer call, credential inspection, or production write was made.

Raw suite summaries:

```text
Delivery: Ran 24 tests in 19.539s; OK; exit 0.
Latest installer: Ran 6 tests in 0.022s; OK; exit 0.
Supplemental upgrade/fault checks: Ran 4 tests in 0.037s; OK; exit 0.
Supplemental actual-byte reverse install: Ran 1 test in 0.020s; OK; exit 0.
```

An earlier independent installer run had 5 tests/0.018s/OK before the parent added the sixth test. That earlier count is superseded by the independently run latest 6-test suite, not added to it.

The parent's first NameError(first) failure and its preservation are user-reported historical evidence, not a failure independently reproduced by this reviewer. Latest delivery source and 24-test execution independently verify the repaired placement. Expected CONSUMER_FAILURE logs from fault-injection tests are negative-case outcomes, not suite failures.

Supplemental checks executed from stdin only, with no persistent test-file edits:

- Existing-hook upgrade binds the reviewed receiver hash, leaves observer bytes unchanged, and permits the hook's mocked runner after a COMMITTED transaction.
- Wrong receiver preimage CAS rejects with RECEIVER_CAS_MISMATCH without changing target bytes or receipt.
- Inject OSError immediately before the upgraded transaction's COMMITTED journal write: three target preimages restore, journal becomes ROLLED_BACK, replacement receipt remains, hook returns CONSUMER_FAILURE and does not call runner.
- Inject KeyboardInterrupt immediately after replacement receipt is written: journal remains PREPARED; recover() restores target bytes and marks RECOVERED_ROLLBACK, but replacement receipt remains; hook returns CONSUMER_FAILURE and does not call runner.
- Install actual local baseline receiver bytes, upgrade to reviewed receiver bytes, then reverse-install baseline using exact receiver CAS. Receiver bytes/mode and observer/config identities restore; latest receipt points at baseline receiver and a COMMITTED transaction; hook accepts its binding with mocked runner.

## Regression checks and remaining limits

- Divergent fixture branches share a base but neither is an ancestor of the other. Existing unforced fetch to the reused local tracking ref is rejected and leaves A unchanged; forced helper fetch permits A to B, B replay, and B to A; source repository heads remain unchanged. Ref destination injection is rejected by the branch validator. This exercises the reported non-fast-forward failure family; it is not a test of rootless histories being accepted.
- `run()` still requires requested fixed commit to be an ancestor of fetched branch head and the verified ANCHOR to be an ancestor of that requested commit (`tools/hub_github_delivery.py:455-456`). Fully unrelated history outside that anchor still fails closed. Allowlist/prefix policy remains enforced before fetch.
- Manifest digest, schema/repository/task/scope, packet ancestry/tree, file hashes/sizes/modes, nested packet equality, task identity binding, staged bytes, receipt false acceptance/production/economic flags, and deduplication checks are unchanged. Existing negative tests passed. Fixed commit and manifest paths never switch to an unpinned branch head as packet identity.
- Feedback push remains unforced at line 389. Control and feedback fetch refspecs remain unchanged at lines 444 and 361; this patch does not address unrelated rewrites of those branches.
- Force-fetch can move disposable local tracking state before later validation fails, just as ordinary accepted fetch could previously. It does not produce a custody receipt unless subsequent pinned checks succeed. Existing state lock, time/output/cache/disk limits, protected SSH configuration, and cache config controls remain unchanged.
- The divergent test fetches a local fixture directly rather than executing the real SSH-based Git.run transport or full receiver cycle. Production call-site wiring was verified by reading the narrow diff; no claim of live transport/observer-cycle validation is made. Long-term cache garbage collection, global PR quality, production resources, live rollback identities, other services, and Hermes/canonical status are outside this review.

## Write boundary

Only this report was persistently created by the reviewer. No implementation/test/config files were edited; temporary test fixtures were isolated and cleaned up. No commit, deployment, external communication, production mutation, or wider acceptance action was performed. Local historical memory was used only to orient safety/phase boundaries; all code identities and test outcomes above were verified in this turn.
