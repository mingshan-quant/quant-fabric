# R4 Fixed Publisher Handoff

Mechanical data-only R3 rebase. See sibling report-native-binding-home-noop-r4/DEPLOY_RESTORE.md for source contract, review boundary and full fixed pins.

Current input whole SHA: 4dd731ae2ce90591a3d5b25f25735d56864afaa0a842ab0bd65374ca50382b42.
Old spec a4b3267987bb5653a4e72ec3264a8985706673d3156fa7df57997ee58f809223.
New spec 63a2b4d6a95b57566a796af6d856db538919aea5fc353873a7c86d401af02ce2.

Initial undeployed spec 32899ae303c4538b6b6ccd845dc332d637fcb3c626f04733d69f8fae3b2df5fd and its publisher are retained in initial-r4-snapshot.tar. The coexistence repair changes only fixed NEW_ID/NEW_ENTRY here; every publisher definition remains exact initial R4. Current production preimage remains a4b326, not the initial R4 draft.

After Gauss affected review and Main SHA/size-verified protected transport, on the fixed Hub scope only:

```sh
"$physicalpy" -I -B "$newDir/report-closure-publication-r4/publish_closure.py" --publish
```

No flag observes; --restore-source is an explicit same-intent source-only recovery choice, not resend. Preserve failed/UNKNOWN/missing acknowledgements and reservations. No future success receipt or new approval is required for qualified source restoration. No production target override exists.

REBASE_RULES.json has the ten literal substitutions. PUBLISHER_R4_DELTA.patch and baseline/R3_publish_closure.py support exact transaction-AST review. baseline/R1_rebased_fixture.py is the old ack-loss failure reproducer with data-only test pins, not an executable production target.

18 reused transaction cases plus four R3/R4 applicability/trace cases run only against local temporary trees and read the supplied current preflight bytes. Source verification additionally has 13 original HOME cases and six real external-writer coexistence cases. Local test success does not attest Hub or sender success. No self-signature or independent approval is included.
