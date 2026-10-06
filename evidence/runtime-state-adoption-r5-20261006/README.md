# Typed state adoption r5 — bounded engineering stage

Same original Source24 task and branch. This package is engineering custody only,
not an adoption/replay/SDK/canonical/financial qualification. The material
InterfaceDrift r2 repair was delivered separately at payload 0ff8596873573b13319501748ca96e8eefdce1cd
and metadata 724950578b65134a21f1aa1a9b375cb7d1dc796f; it is not waiting for this stage.

`state_transaction.py` extends the byte-bound adoption-r4 atomic I/O and two
existing locks. It has a fixed set of 16 runtime/config/binding targets and three
private directories, a new schema4 journal, preimages, mode/hash CAS, durable
ROLLBACK_PREPARED before compensation, re-ACK recovery, and a NEW inverse
transaction for committed installs. Unknown target/mode/entry/preimage remains
held. Legacy marker and d86 journal are read-only shields, including marker inode,
owner/mode and timestamps. Current bcfe receiver/e052 binding are required, not
old 5256/f3df baselines. New private config preserves every original field and
adds only readonly_state/readonly_parent/readonly_launch. Config bytes are not
included in this package. No live files or private originals were read here.

`trusted_parent.py` verifies all eight mapped full source bytes before any role
executes; four reader files are also the parent's single physical source. It
rejects foreign cached modules, extra namespace files, source/path drift,
function/code object and transitive import rebinding. The original contextmanager
is checked as the exact standard-library wrapper plus its original source
function and closure. Source objects observed here are not runtime acceptance.

`shared_budget.py` borrows the existing Git.deadline, reserves feedback and cleanup
time, caps service/child phases, and borrows the outer supervisor's process group.
It creates no new deadline, scheduler, queue, process or subprocess itself. These
components have not yet been wired into the live observer/receiver. The shared
budget tests use a synthetic clock; full real-chain 45s/50s timing is NOT_RUN.

26 distinct new offline cases passed. First loader run's four errors are preserved;
final tests fix the standard-library wrapper false negative. No old suites rerun.
Fixtures override current file pins only inside isolated synthetic roots; they do
not manufacture a receipt, resource, runtime permission, or production signature.
No Provider/Worker calls or economic execution. Finance HELD; historical fees UNKNOWN.

Two bounded originals remain missing: the actual qualified 147-instruction child
filter implementation/serialization (reported filter SHA in readiness.json), and
the actual parent interpreter binary identity. Reader venv's c0b74 hash cannot
prove the different parent interpreter. parent_launch/child_entry/os_guard and
exact original hook integration are therefore not fabricated. This fixed stage
explicitly refuses install/recover/inverse under /opt/quant-fabric. It cannot be
used as the final runnable 16-target adoption package. Constructing/reviewing this
stage required no future receipt for its own acceptance.

Continue through the original Mac bounded-source handoff, then the original Cloud
candidate write surface for the complete protected closure and time-budget hook.
Real independent qualification/adoption remains with Mac/Hermes; Dot keeps the
existing control queue. Do not chmod canonical DB, create WAL/SHM, use immutable or
nolock, copy databases, alter d86/legacy marker, or re-queue old identities.

Selected tests (fixed originals must already be materialized; no tests fetch):

    python -B -m unittest -v test_transaction
    python -B -m unittest -v test_parent.ParentTests test_parent.AliasTests.test_transitive_module_rebinding_held
    python -B -m unittest -v test_budget_and_holds

Set QF_ADOPTION_R4_IO, QF_ADOPTION_R4_LOCKS, QF_STATE_R3_SOURCE,
QF_STATE_R4_SOURCE, QF_VISIBILITY_R2_SOURCE to exact byte-bound original local
paths. Defaults refer to this Cloud's existing caches; no production paths are
guessed. The old source bodies are referenced, not exported again.
