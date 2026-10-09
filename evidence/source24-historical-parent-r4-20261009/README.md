# Historical claim projection R4

Candidate only, no Provider/production write. R3 remains frozen with its actual
canonical_claim failure and14 successful author tests. Main fixed d6445eb supplies
the real target's same commit3969 claimed/running projections, subsequent renewal3970,
evidence3972, completion3973 and release3975. Existing current-expiry checks remain.

Only research_development_supply.py is a production replacement. It selects
exactly one claimed projection at the declared claim commit; the only optional
second projection is running. Both must share task/claim and complete non-state
payload, including generation/lease/task params and commit-level provenance.
Only state-transition fields and per-projection metadata may differ. Claim
actor and increasing projection ordinals are checked when present. Duplicate
claimed/running-only/extra/unknown states or conflicting identities reject.
Original unique evidence/attestation/body hash/lineage and disabled history
checks remain. This is not generic deduplication.

Run python -I -B tests/test_claim_projection_r4.py from this complete delivery.
Only8 affected new tests are selected; imported R3 test classes supply fixtures,
not an old suite replay. Actual installed controller source962cb523 and readonly
synthetic SQLite are used; economic math/native custody are doubles. Same commit
two projections now pass the real controller reader; conflicts reject. Actual
Hub delta/replay, qualified current scope and original independent Hermes/Registry
acceptance remain Main duties. Actual diagnostic has redacted identity metadata;
full metadata conflict tests are explicitly synthetic. No historical row changes.
