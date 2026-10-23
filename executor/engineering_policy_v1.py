"""Main-frozen file policy on the existing engineering router; no HTTP approval."""
from datetime import datetime, timezone
import re

from pathlib import Path
from producer.contract_v1 import ContractError, strict_json, utc, sha256
from producer.engineering_inventory_v1 import validate_document
from executor.engineering_source_v1 import SourceReviewReceiver, path_name, ROLES

PRODUCER = "local-01-qfthin"
POLICY_KEYS = frozenset({"schema_version", "policy_state", "producer_id", "source_commit",
                        "inventory_sha256", "generated_at", "expires_at", "files", "entrypoints"})


def need(value, reason):
    if not value:
        raise ContractError(reason)


def validate_policy(raw, source_commit):
    p = strict_json(raw)
    need(type(p) is dict and set(p) == POLICY_KEYS and type(p["schema_version"]) is int
         and p["schema_version"] == 1 and p["producer_id"] == PRODUCER,
         "source_policy_schema")
    need(type(source_commit) is str and re.fullmatch(r"[0-9a-f]{40}", source_commit)
         and p["source_commit"] == source_commit, "source_policy_commit")
    start, end = utc(p["generated_at"]), utc(p["expires_at"])
    need(0 < (end - start).total_seconds() <= 7 * 86400, "source_policy_window")
    need(type(p["files"]) is dict and type(p["entrypoints"]) is list,
         "source_policy_files")
    if p["policy_state"] == "AWAITING_INVENTORY":
        need(p["inventory_sha256"] == "" and not p["files"] and not p["entrypoints"],
             "source_policy_pending_not_empty")
    else:
        need(p["policy_state"] == "FROZEN_BY_MAIN" and type(p["inventory_sha256"]) is str
             and re.fullmatch(r"[0-9a-f]{64}", p["inventory_sha256"])
             and 0 < len(p["files"]) <= 63, "source_policy_not_frozen")
        for name, role in p["files"].items():
            path_name(name)
            need(type(role) is str and role in ROLES, "source_policy_role")
        entries = p["entrypoints"]
        need(0 < len(entries) <= 16 and all(type(x) is str and x in p["files"]
             and p["files"][x] in ("code", "startup", "test") for x in entries)
             and len(set(entries)) == len(entries), "source_policy_entrypoints")
    return p


class PolicySourceReceiver:
    """Authenticate first; an unapproved/expired policy never reads request bodies.

    Policy is frozen from Main's fixed release bytes. Receiving a signed inventory
    cannot change it. A later policy is an ordinary Main-controlled release.
    """
    def __init__(self, directory, key_lookup, policy_bytes, *, source_commit, clock=None):
        self.policy = validate_policy(policy_bytes, source_commit)
        self.directory = Path(directory).absolute()
        self.producer_id = PRODUCER
        self.key_lookup = key_lookup
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.receiver = None
        if self.policy["policy_state"] == "FROZEN_BY_MAIN":
            self.receiver = SourceReviewReceiver(directory, key_lookup, producer_id=PRODUCER,
                frozen_files=self.policy["files"], policy_state="FROZEN_BY_MAIN", clock=self.clock)

    def authenticate(self, raw):
        envelope = SourceReviewReceiver.authenticate(self, raw)
        now = self.clock()
        need(utc(self.policy["generated_at"]) <= now < utc(self.policy["expires_at"]),
             "source_policy_expired_or_not_yet_valid")
        need(self.receiver is not None, "source_inventory_not_frozen")
        return envelope

    def receive(self, raw_envelope, raw):
        envelope = self.authenticate(raw_envelope)
        manifest = strict_json(self.receiver.validate_archive(raw, envelope))
        need(manifest["base_source_set_sha256"] == self.policy["inventory_sha256"]
             and manifest["entrypoints"] == self.policy["entrypoints"],
             "source_policy_inventory_binding")
        # The approved inventory identifies actual bytes, not just a list of
        # names. A producer cannot retain its old inventory hash while changing
        # source contents. Read only the already-received protected fixed path.
        from executor.read_projection_v1 import _file_snapshot
        try:
            inventory_raw = _file_snapshot(self.directory / PRODUCER / "inventories"
                                          / self.policy["inventory_sha256"] / "inventory.json")
        except (OSError, ContractError):
            raise ContractError("source_policy_inventory_unavailable") from None
        need(sha256(inventory_raw) == self.policy["inventory_sha256"],
             "source_policy_inventory_binding")
        inventory = validate_document(inventory_raw)
        approved = {x["path"]: {k: x[k] for k in ("bytes", "sha256", "role")}
                    for x in inventory["files"]}
        need({n: r["role"] for n, r in approved.items()} == self.policy["files"]
             and [x["path"] for x in inventory["entrypoints"]] == self.policy["entrypoints"]
             and {x["path"]: {k: x[k] for k in ("bytes", "sha256", "role")}
                  for x in manifest["files"]} == approved, "source_policy_inventory_content_binding")
        return self.receiver.receive(raw_envelope, raw)
