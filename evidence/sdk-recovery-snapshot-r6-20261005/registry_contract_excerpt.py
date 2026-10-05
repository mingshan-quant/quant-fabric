# Offline source excerpt only: fixed397320214 runtime/hub/canonical_delivery_registry.py.
# Unchanged actual functions/constants, synthetic caller globals supplied by tests.
# Not an installation or canonical entry point.
ACCEPTANCE_SCHEMA_VERSION = "canonical_delivery_acceptance_v3"

ACCEPTANCE_REVIEWER_ALLOWLIST = frozenset({
    "cloud-hub-01 / Hermes",
    "cloud-hub-01/Hermes",
})

ACCEPTANCE_REQUIRED_FIELDS = frozenset({
    "schema_version",
    "decision",
    "delivery_id",
    "delivery_identity",
    "manifest_path",
    "manifest_sha256",
    "active_root_sha256",
    "p0_snapshot_sha256",
    "p0_snapshot_path",
    "p1_snapshot_sha256",
    "p1_snapshot_path",
    "p2_snapshot_sha256",
    "p2_snapshot_path",
    "reviewed_at",
    "reviewed_by",
    "signature_algorithm",
    "signature",
})

ACCEPTANCE_OPTIONAL_FIELDS = frozenset({
    "engineering_value_assessment_path",
    "engineering_value_assessment_sha256",
    "criteria_path",
    "criteria_sha256",
    "judge_runtime_attestation_path",
    "judge_runtime_attestation_sha256",
    "judge_runtime_mutated_after_criteria_freeze",
    "review_independence_state",
    "notes",
    "review_id",
})

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def path_is_within(path: Path, directory: Path) -> bool:
    try:
        path.resolve().relative_to(directory.resolve())
    except (OSError, ValueError):
        return False
    return True

def valid_sha256(value: Any) -> bool:
    text = str(value or "")
    return len(text) == 64 and text == text.lower() and all(
        character in "0123456789abcdef" for character in text
    )

def valid_utc_timestamp(value: Any) -> bool:
    text = str(value or "")
    if not text:
        return False
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None

def acceptance_signing_payload(payload: dict[str, Any]) -> bytes:
    unsigned = {key: value for key, value in payload.items() if key != "signature"}
    return json.dumps(
        unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")

def expected_acceptance_signature(payload: dict[str, Any]) -> str | None:
    signing_key = str(os.environ.get(ACCEPTANCE_SIGNING_KEY_ENV) or "").strip()
    if not signing_key:
        try:
            signing_key = ACCEPTANCE_SIGNING_KEY_FILE.read_text(
                encoding="utf-8"
            ).strip()
        except OSError:
            signing_key = ""
    if len(signing_key) < 64:
        return None
    return hmac.new(
        signing_key.encode("utf-8"),
        acceptance_signing_payload(payload),
        hashlib.sha256,
    ).hexdigest()

def acceptance_contract_errors(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    keys = set(payload)
    for field in sorted(ACCEPTANCE_REQUIRED_FIELDS - keys):
        errors.append(f"{field}_missing")
    for field in sorted(keys - ACCEPTANCE_REQUIRED_FIELDS - ACCEPTANCE_OPTIONAL_FIELDS):
        errors.append(f"unexpected_field:{field}")
    for field in sorted(ACCEPTANCE_REQUIRED_FIELDS & keys):
        if not isinstance(payload.get(field), str):
            errors.append(f"{field}_type_invalid")
    for field in sorted((ACCEPTANCE_OPTIONAL_FIELDS & keys) - {
        "notes", "judge_runtime_mutated_after_criteria_freeze",
    }):
        if not isinstance(payload.get(field), str):
            errors.append(f"{field}_type_invalid")
    if "judge_runtime_mutated_after_criteria_freeze" in payload and not isinstance(
        payload.get("judge_runtime_mutated_after_criteria_freeze"), bool
    ):
        errors.append("judge_runtime_mutated_after_criteria_freeze_type_invalid")
    notes = payload.get("notes")
    if notes is not None and not (
        isinstance(notes, str)
        or (
            isinstance(notes, list)
            and all(isinstance(note, str) for note in notes)
        )
    ):
        errors.append("notes_type_invalid")
    if payload.get("schema_version") != ACCEPTANCE_SCHEMA_VERSION:
        errors.append("schema_version_invalid")
    if str(payload.get("decision") or "") not in {"ACCEPTED", "ACCEPTED_WITH_NOTES"}:
        errors.append("decision_invalid")
    if str(payload.get("reviewed_by") or "") not in ACCEPTANCE_REVIEWER_ALLOWLIST:
        errors.append("reviewed_by_not_allowed")
    if not valid_utc_timestamp(payload.get("reviewed_at")):
        errors.append("reviewed_at_invalid")
    for field in (
        "delivery_identity",
        "manifest_sha256",
        "active_root_sha256",
        "p0_snapshot_sha256",
        "p1_snapshot_sha256",
        "p2_snapshot_sha256",
    ):
        if not valid_sha256(payload.get(field)):
            errors.append(f"{field}_invalid")
    if not str(payload.get("delivery_id") or ""):
        errors.append("delivery_id_empty")
    manifest_path = Path(str(payload.get("manifest_path") or ""))
    if not manifest_path.is_absolute():
        errors.append("manifest_path_not_absolute")
    elif not path_is_within(manifest_path, REPORTS):
        errors.append("manifest_path_outside_reports")
    if payload.get("signature_algorithm") != "HMAC-SHA256":
        errors.append("signature_algorithm_invalid")
    if not valid_sha256(payload.get("signature")):
        errors.append("signature_invalid")
    for layer in ("p0", "p1", "p2"):
        snapshot_path = Path(str(payload.get(f"{layer}_snapshot_path") or ""))
        expected_sha = str(payload.get(f"{layer}_snapshot_sha256") or "")
        if not snapshot_path.is_absolute():
            errors.append(f"{layer}_snapshot_path_not_absolute")
        elif not path_is_within(snapshot_path, ACCEPTANCE_SNAPSHOT_DIR):
            errors.append(f"{layer}_snapshot_path_outside_authority_dir")
        elif not snapshot_path.is_file():
            errors.append(f"{layer}_snapshot_missing")
        elif valid_sha256(expected_sha) and sha256_file(snapshot_path) != expected_sha:
            errors.append(f"{layer}_snapshot_sha256_mismatch")
    expected_signature = expected_acceptance_signature(payload)
    if expected_signature is None:
        errors.append("acceptance_signing_key_missing")
    elif valid_sha256(payload.get("signature")) and not hmac.compare_digest(
        str(payload["signature"]), expected_signature
    ):
        errors.append("signature_mismatch")
    assessment_path = str(payload.get("engineering_value_assessment_path") or "")
    assessment_sha = str(payload.get("engineering_value_assessment_sha256") or "")
    if bool(assessment_path) != bool(assessment_sha):
        errors.append("engineering_value_assessment_contract_incomplete")
    elif assessment_sha and not valid_sha256(assessment_sha):
        errors.append("engineering_value_assessment_sha256_invalid")
    return sorted(set(errors))
