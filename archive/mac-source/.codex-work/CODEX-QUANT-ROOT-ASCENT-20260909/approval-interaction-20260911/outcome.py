"""Deterministic, stdlib-only observation reducer. NOT an acceptance authority.

Interface
---------
reduce_outcome(expected, scopes, observation, *, previously_seen,
               trusted_receipt_sha256s=frozenset()) -> Outcome

Pass one complete snapshot of ONE fresh launch. Bind expected Identity to the
launcher/request bytes and uniquely matched native session, not model text or
the first nearby DB session. session_id=None is allowed before session discovery
but cannot verify a receipt. NativeInteraction entries are ordered requests from
the native runtime; ToolResult is its actual structured response, never assistant
text. Match request_id to the native tool_call_id. Keep model_text only as custody
data; the reducer ignores it. claimed_pass_scopes can report an untrusted claim
but can never verify it. launch_failure is a local observation: LAUNCH_FAILED,
TTY_UNAVAILABLE, STDIN_EOF, or OBSERVATION_FAILED. Exit status is a separate fact.
scanner_failure is an optional identity-bound ScannerFailure carrying the hash
of independently observed runtime diagnostics (e.g. a loader/version-probe
failure). Do not infer it from scan exit 1 or empty findings: neither proves
danger, safety, approval, nor scanner operability. It reports operational failure
while retaining the actual native_states; it never evaluates or changes policy.

Receipt observation schema (JSON UTF-8 bytes, not a production signer API):
  schema: "approval-outcome-receipt/v1"
  kind: "verdict" or "consumption"; receipt_id: unique nonempty string
  identity: {mission_id, launch_id, session_id, request_sha256}
  scope_id, delivery_identity, manifest_sha256: exact frozen Scope binding
  verdict: PASS, REJECT, PARTIAL, or MISSING_EVIDENCE
  evidence_sha256: SHA-256 of the qualified review's bound raw evidence
Consumption additionally requires consumed=true and verdict_receipt_sha256,
the exact previously observed verdict receipt bytes' hash. Its verdict and
evidence hash must match that receipt. Receipt order is verdict then consumption.

verify_bound_receipt checks structure, exact bindings, and membership of the raw
bytes' digest in trusted_receipt_sha256s. Those pins MUST come from an existing
qualified, independent provenance/signature verifier and controlled readback,
NEVER from hashing candidate/model/Builder content and trusting that same hash.
An adapter must preserve these bindings and provenance when normalizing existing
receipts; this module does NOT assert compatibility with a production schema or
verify a cryptographic signature itself. Without trusted pins, nothing verifies.

previously_seen is a required custody snapshot of (kind, id) replay keys from
prior attempts; None means unavailable and fails closed. Outcome.replay_keys
contains the current observed keys for a caller-owned journal. Re-evaluating the
same snapshot with the same history is pure and deterministic; supplying its
keys as prior history rejects replay. This function does not reserve keys or
provide cross-process exactly-once execution. An existing consumer must check
and persist its own replay ledger atomically under its own authorization.

Outcome.state reports operational failure before scoped receipt observations;
Outcome.scopes keeps separately verified scopes distinct from pending scopes.
An aggregate VERIFIED_SCOPED_* state means AT LEAST ONE scope, never all scopes.
Integrity failures clear all verified results. A verified REJECT is still REJECT,
not PASS; verified consumption is observed historical truth, NOT an instruction
to consume. No output grants acceptance, tool approval, retry, canonical writes,
signing, funding, or trading authority. There is no I/O, clock, or model call.

Minimal use (records supplied by the caller's read-only runtime adapter):
  observed = Observation(identity, process_exit_code=0)
  result = reduce_outcome(identity, frozen_scopes, observed,
                          previously_seen=frozenset())
  assert result.state == "PROCESS_EXIT_WITHOUT_VERDICT"
"""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re
from typing import FrozenSet, Optional, Tuple


ReplayKey = Tuple[str, str]
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_LAUNCH_FAILURES = frozenset({
    "LAUNCH_FAILED", "TTY_UNAVAILABLE", "STDIN_EOF", "OBSERVATION_FAILED",
})
_VERDICTS = frozenset({"PASS", "REJECT", "PARTIAL", "MISSING_EVIDENCE"})
_NATIVE_STOPS = frozenset({"NATIVE_DENIED", "NATIVE_TIMEOUT", "NATIVE_BLOCKED"})


@dataclass(frozen=True)
class Identity:
    mission_id: str
    launch_id: str
    session_id: Optional[str]
    request_sha256: str


@dataclass(frozen=True)
class Scope:
    scope_id: str
    delivery_identity: str
    manifest_sha256: str


@dataclass(frozen=True)
class ToolResult:
    message_id: str
    identity: Identity
    request_id: str
    content: str


@dataclass(frozen=True)
class NativeInteraction:
    identity: Identity
    request_id: str
    result: Optional[ToolResult] = None


@dataclass(frozen=True)
class ScannerFailure:
    identity: Identity
    evidence_sha256: str


@dataclass(frozen=True)
class Observation:
    identity: Identity
    launch_failure: Optional[str] = None
    process_exit_code: Optional[int] = None
    interactions: Tuple[NativeInteraction, ...] = ()
    model_text: Tuple[str, ...] = ()
    claimed_pass_scopes: Tuple[str, ...] = ()
    receipts: Tuple[bytes, ...] = ()
    scanner_failure: Optional[ScannerFailure] = None


@dataclass(frozen=True)
class VerifiedReceipt:
    kind: str
    receipt_id: str
    scope_id: str
    digest: str
    verdict: str
    evidence_sha256: str
    verdict_receipt_sha256: Optional[str] = None


@dataclass(frozen=True)
class ScopeOutcome:
    scope_id: str
    state: str = "NO_VERDICT"
    verdict: Optional[str] = None
    verdict_receipt_sha256: Optional[str] = None
    consumption_receipt_sha256: Optional[str] = None


@dataclass(frozen=True)
class Outcome:
    state: str
    process_exit_code: Optional[int]
    native_states: Tuple[Tuple[str, str], ...]
    scopes: Tuple[ScopeOutcome, ...]
    replay_keys: FrozenSet[ReplayKey]
    issues: Tuple[str, ...] = ()
    observation_only: bool = True
    scanner_failure_evidence_sha256: Optional[str] = None


class InvalidObservation(ValueError):
    """Stable fail-closed reason; contains no raw tool or receipt content."""


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _hash(value):
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def _validate_bindings(expected, scopes):
    if (not _text(expected.mission_id) or not _text(expected.launch_id)
            or not _hash(expected.request_sha256)
            or (expected.session_id is not None and not _text(expected.session_id))):
        raise InvalidObservation("MISSING_IDENTITY")
    if not scopes or len({s.scope_id for s in scopes}) != len(scopes):
        raise InvalidObservation("INVALID_SCOPE_SET")
    if any(not _text(s.scope_id) or not _hash(s.delivery_identity)
           or not _hash(s.manifest_sha256) for s in scopes):
        raise InvalidObservation("INVALID_SCOPE_SET")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidObservation("DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _invalid_constant(value):
    raise InvalidObservation("NONFINITE_JSON_VALUE")


def _object(raw):
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object,
                           parse_constant=_invalid_constant)
    except (ValueError, TypeError, UnicodeError, RecursionError) as error:
        raise InvalidObservation("INVALID_JSON_OBJECT") from error
    if not isinstance(value, dict):
        raise InvalidObservation("INVALID_JSON_OBJECT")
    return value


def classify_tool_result(content: str) -> str:
    """Classify only a native tool response; tool success is never a verdict.

    The legacy native BLOCKED prefix below is taken from runtime-capture.json.
    Unknown block wording stays NATIVE_BLOCKED, not a guessed denial/timeout.
    A command timeout without a native block is TOOL_FAILED, not approval timeout.
    """
    result = _object(content)
    status = result.get("status")
    error = result.get("error")
    native_error = error if isinstance(error, str) else ""
    blocked = status in ("blocked", "denied", "approval_timeout") or (
        native_error.startswith("BLOCKED:"))
    if blocked:
        if status == "approval_timeout" or native_error.startswith(
                "BLOCKED: Command timed out without user response."):
            return "NATIVE_TIMEOUT"
        if status == "denied" or native_error.startswith(
                "BLOCKED: Command denied by user."):
            return "NATIVE_DENIED"
        return "NATIVE_BLOCKED"
    code = result.get("exit_code")
    if error or status in ("error", "failed"):
        return "TOOL_FAILED"
    if type(code) is not int:
        return "TOOL_RESULT_UNKNOWN"
    return "TOOL_COMPLETED" if code == 0 else "TOOL_FAILED"


def verify_bound_receipt(raw: bytes, expected: Identity, scopes: Tuple[Scope, ...],
                         *, trusted_receipt_sha256s: FrozenSet[str]) -> VerifiedReceipt:
    """Return bound observation truth or raise InvalidObservation; never sign/write.

    The trust pins are external authenticated evidence, not self-certified hashes.
    Consumption-to-verdict linkage and duplicate checks happen in reduce_outcome.
    """
    _validate_bindings(expected, scopes)
    if not isinstance(raw, bytes):
        raise InvalidObservation("INVALID_RECEIPT_BYTES")
    receipt = _object(raw)
    if receipt.get("identity") != asdict(expected) or expected.session_id is None:
        raise InvalidObservation("IDENTITY_MISMATCH")
    scope = next((s for s in scopes if s.scope_id == receipt.get("scope_id")), None)
    if scope is None or any(receipt.get(k) != v for k, v in asdict(scope).items()):
        raise InvalidObservation("SCOPE_BINDING_MISMATCH")
    kind = receipt.get("kind")
    if (receipt.get("schema") != "approval-outcome-receipt/v1"
            or kind not in ("verdict", "consumption")
            or not _text(receipt.get("receipt_id"))
            or not isinstance(receipt.get("verdict"), str)
            or receipt["verdict"] not in _VERDICTS
            or not _hash(receipt.get("evidence_sha256"))):
        raise InvalidObservation("INVALID_RECEIPT")
    parent = receipt.get("verdict_receipt_sha256")
    if kind == "consumption" and (receipt.get("consumed") is not True or not _hash(parent)):
        raise InvalidObservation("INVALID_CONSUMPTION_RECEIPT")
    if kind == "verdict" and ("consumed" in receipt or parent is not None):
        raise InvalidObservation("INVALID_VERDICT_RECEIPT")
    digest = sha256(raw).hexdigest()
    if digest not in trusted_receipt_sha256s:
        raise InvalidObservation("UNTRUSTED_RECEIPT")
    return VerifiedReceipt(kind, receipt["receipt_id"], scope.scope_id, digest,
                           receipt["verdict"], receipt["evidence_sha256"], parent)


def reduce_outcome(expected: Identity, scopes: Tuple[Scope, ...], observation: Observation,
                   *, previously_seen: Optional[FrozenSet[ReplayKey]],
                   trusted_receipt_sha256s: FrozenSet[str] = frozenset()) -> Outcome:
    """Reduce a complete snapshot without mutating inputs or any external state."""
    keys = set()
    native = []
    empty = tuple(ScopeOutcome(s.scope_id) for s in scopes)

    def remember(kind, value):
        if not _text(value):
            raise InvalidObservation("MISSING_IDENTITY")
        key = (kind, value)
        if key in keys or key in previously_seen:
            raise InvalidObservation("DUPLICATE_OR_REPLAY")
        keys.add(key)

    try:
        if previously_seen is None:
            raise InvalidObservation("REPLAY_HISTORY_UNAVAILABLE")
        _validate_bindings(expected, scopes)
        if observation.identity != expected:
            raise InvalidObservation("IDENTITY_MISMATCH")
        if (observation.process_exit_code is not None
                and type(observation.process_exit_code) is not int):
            raise InvalidObservation("INVALID_EXIT_CODE")
        remember("launch", expected.launch_id)
        if expected.session_id is not None:
            remember("session", expected.session_id)
        if observation.launch_failure is not None:
            if observation.launch_failure not in _LAUNCH_FAILURES:
                raise InvalidObservation("INVALID_LAUNCH_FAILURE")
            if (observation.launch_failure != "OBSERVATION_FAILED"
                    and (observation.interactions or observation.receipts)):
                raise InvalidObservation("CONTRADICTORY_LAUNCH_FAILURE")
        scanner = observation.scanner_failure
        if scanner is not None:
            if scanner.identity != expected:
                raise InvalidObservation("IDENTITY_MISMATCH")
            if not _hash(scanner.evidence_sha256):
                raise InvalidObservation("INVALID_SCANNER_EVIDENCE")
        pending = False
        for interaction in observation.interactions:
            if expected.session_id is None or interaction.identity != expected:
                raise InvalidObservation("IDENTITY_MISMATCH")
            if native and native[-1][1] in _NATIVE_STOPS:
                raise InvalidObservation("REQUEST_AFTER_NATIVE_STOP")
            if pending:
                raise InvalidObservation("REQUEST_WHILE_PENDING")
            remember("native_request", interaction.request_id)
            result = interaction.result
            if result is None:
                native.append((interaction.request_id, "NATIVE_PENDING"))
                pending = True
                continue
            if result.identity != expected or result.request_id != interaction.request_id:
                raise InvalidObservation("IDENTITY_MISMATCH")
            remember("native_message", result.message_id)
            native.append((interaction.request_id, classify_tool_result(result.content)))
        scope_ids = {s.scope_id for s in scopes}
        if any(s not in scope_ids for s in observation.claimed_pass_scopes):
            raise InvalidObservation("SCOPE_BINDING_MISMATCH")
        verdicts = {}
        consumptions = {}
        for raw in observation.receipts:
            receipt = verify_bound_receipt(raw, expected, scopes,
                                           trusted_receipt_sha256s=trusted_receipt_sha256s)
            remember("receipt", receipt.receipt_id)
            remember("receipt_sha256", receipt.digest)
            if receipt.kind == "verdict":
                if receipt.scope_id in verdicts:
                    raise InvalidObservation("DUPLICATE_OR_REPLAY")
                verdicts[receipt.scope_id] = receipt
            else:
                verdict = verdicts.get(receipt.scope_id)
                if (verdict is None or receipt.verdict_receipt_sha256 != verdict.digest
                        or receipt.verdict != verdict.verdict
                        or receipt.evidence_sha256 != verdict.evidence_sha256):
                    raise InvalidObservation("CONSUMPTION_BINDING_MISMATCH")
                if receipt.scope_id in consumptions:
                    raise InvalidObservation("DUPLICATE_OR_REPLAY")
                consumptions[receipt.scope_id] = receipt
    except InvalidObservation as error:
        return Outcome(str(error), observation.process_exit_code, tuple(native), empty,
                       frozenset(keys), (str(error),))

    scoped = []
    for scope in scopes:
        verdict = verdicts.get(scope.scope_id)
        consumed = consumptions.get(scope.scope_id)
        if verdict is not None:
            state = ("VERIFIED_SCOPED_VERDICT_AND_CONSUMPTION" if consumed is not None
                     else "VERIFIED_SCOPED_VERDICT")
            scoped.append(ScopeOutcome(scope.scope_id, state, verdict.verdict, verdict.digest,
                                       consumed.digest if consumed is not None else None))
        else:
            state = ("CLAIMED_PASS_MISSING_BOUND_RECEIPT"
                     if scope.scope_id in observation.claimed_pass_scopes else "NO_VERDICT")
            scoped.append(ScopeOutcome(scope.scope_id, state))
    native_failure = next((state for _, state in native if state in _NATIVE_STOPS), None)
    if observation.launch_failure:
        state = observation.launch_failure
    elif scanner is not None:
        state = "SCANNER_OPERATIONAL_FAILURE"
    elif native_failure:
        state = native_failure
    elif any(state == "TOOL_FAILED" for _, state in native):
        state = "TOOL_FAILED"
    elif any(state == "TOOL_RESULT_UNKNOWN" for _, state in native):
        state = "TOOL_RESULT_UNKNOWN"
    elif consumptions:
        state = "VERIFIED_SCOPED_VERDICT_AND_CONSUMPTION"
    elif verdicts:
        state = "VERIFIED_SCOPED_VERDICT"
    elif observation.claimed_pass_scopes:
        state = "CLAIMED_PASS_MISSING_BOUND_RECEIPT"
    elif observation.process_exit_code is not None:
        state = "PROCESS_EXIT_WITHOUT_VERDICT"
    else:
        state = "NATIVE_PENDING" if pending else "RUNNING_WITHOUT_VERDICT"
    return Outcome(state, observation.process_exit_code, tuple(native), tuple(scoped),
                   frozenset(keys), scanner_failure_evidence_sha256=(
                       scanner.evidence_sha256 if scanner is not None else None))
