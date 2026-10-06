# Receipt origin and exact remote bytes, r2

The r1 completion shortcut trusted a formatted local published marker and a
locally valid receipt time. Independent review found three valid-format
counterexamples: no remote push but invented marker, a changed40hex commit,
and a different valid past timestamp. R1 payload1460a251 and metadatae37ac152
remain unchanged and NOT_ACCEPTED. This candidate fixes only that evidence
gap while retaining r1's lossless queue and one-pending-request cycle.

A completed entry now reads one stable snapshot of the original feedback
branch. All completed entries share that snapshot. The receipt path is locally
derived from the request identity, not supplied as executable content. Git tree
mode, exact receipt bytes and the receipt's unique creation commit are checked.
The bounded two-entry path history detects modification, deletion/re-add and
multiple origins; creation must have zero/one parent with no previous receipt.
The local marker must name that creation commit, including when a later valid
feedback commit contains the same receipt. Local receipt bytes must exactly
equal remote bytes, including received_at_utc. Neither valid syntax nor an
unchanged identity excluding time is proof of completed remote publication.

No remote receipt, changed marker, time/byte drift, nonimmutable history or
unavailable/changing feedback snapshot returns FAILED_CLOSED with its specific
reason. The evidence is preserved; no payload stage/publish is invoked by this
completion check. A valid completed queue uses feedback reads only, without
payload fetch, redispatch, new receipt or push. This is a Git custody proof,
not a signature, role claim, independent acceptance or financial authority.

UNKNOWN with missing completion evidence uses the existing stage/publish path.
If a push succeeded, the original remote receipt is recovered without another
push, including its exact timestamp. Recovery now records the canonical
creation commit rather than whatever later branch head happened to be read.
Fresh successful publication still records its own commit. Remote receipt
mutation is refused rather than overwritten. The original queue, receipt
history,45s deadline,300s interval, lock, pins/manifest limits, source lineage,
path/refspec repairs and separate r5 capture protections remain unchanged.

Legacy note: the old publisher could record a later branch head during replay.
Such a noncanonical legacy marker is held explicitly, not silently accepted or
rewritten. Before onsite adoption the original integrator must inspect this
state and arrange any applicable evidence-preserving recovery/CAS. This
candidate supplies no automatic deletion, state reset or permission to alter
old evidence. It requires no future own signature to be constructed/reviewed.

Verification ran11 new synthetic tests through real run/stage/publish with
FakeGit and blocked network/subprocess. They preserve all three r1 bugs,
reject an actually existing descendant commit marker, prove exact timestamp
binding, completed no-payload behavior, retained old+one pending, identity
conflict, canonical UNKNOWN recovery, unavailable/changing feedback, immutable
remote history and unchanged lock/interval/deadline/functions. Two additional
real local-Git checks prove origin selection after an unrelated commit and
reject rewrite/delete-readd. LocalGit permits only fixed local object/index/
history commands in a temporary bare repository; it has no remote operation.

Actual commands/evidence:

```sh
QF_QUEUE_R1=/path/to/fixed/r1 \
QF_QUEUE_PARENT=/path/to/fixed/ebe9c588/tools/hub_github_delivery.py \
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_feedback_binding
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_local_git_history
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v \
  test_local_git_history.History.test_rewrite_and_delete_readd_fail_real_history_checks
```

R1's test module supplies fixture definitions only; its15 methods were not run.
The real-Git first run passed the origin check but failed constructing the
delete fixture because --force-remove needs a worktree. Original failure is in
tests-local-git-first-failure.txt. Only fixture deletion changed to --index-info;
the affected test then passed in tests-local-git-fixed.txt. Total13 distinct
new checks passed across these scoped runs; no claim of a final combined run.
Candidate code was unchanged by that fixture correction.

Mac remains onsite integrator. Independent narrow review, actual Hub Git/Python
and original observer qualification, legacy-marker assessment and a genuine
unattended append/return are pending. No live queue/state, credentials, service,
network policy, Root/Registry, grant, Provider, Worker,001/002 or production was
changed. Current SOP2.18 and historical engineering/rules identities are kept
distinct in source-index.json.
