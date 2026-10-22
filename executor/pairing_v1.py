"""One Owner-pinned identity slot. HTTP receives proofs; only Main registers.

No credentials, arbitrary paths, commands, strategy execution or anonymous key
registration. The authority file is a local Main action and defaults closed.
"""
from datetime import datetime, timedelta, timezone
import base64
import json
import os
from pathlib import Path
import re
import secrets
import stat

from producer.contract_v1 import (ContractError, HEX64, IDENTIFIER, canonical,
    identity_hash, sha256, strict_json, utc, validate_manifest, verify)
from executor.intake_v1 import _json_data

LIMIT = 50_000
AUDIENCE = "https://47.239.19.85:18080"
HANDOFF_DOMAIN = "qf.research.pairing.handoff.v1"
PROOF_DOMAIN = "qf.research.pairing.proof.v1"


def stamp(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


class Pairing:
    def __init__(self, store, clock=None):
        self.store = store
        self.authority = store.directory / "pairing_authority.json"
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        with store.connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS pairing_slot (
                slot INTEGER PRIMARY KEY CHECK(slot=1), producer TEXT NOT NULL,
                handoff BLOB NOT NULL, handoff_hash TEXT NOT NULL,
                public_key TEXT NOT NULL, challenge BLOB NOT NULL,
                status TEXT NOT NULL, proof_hash TEXT NOT NULL DEFAULT '',
                proof BLOB NOT NULL DEFAULT X'', received_at TEXT NOT NULL DEFAULT '',
                receipt TEXT NOT NULL DEFAULT '', registration BLOB NOT NULL DEFAULT X'')""")

    def config(self, require_enabled=True):
        if not self.authority.exists():
            raise ContractError("pairing_closed_or_disabled")
        s = self.authority.lstat()
        if (not stat.S_ISREG(s.st_mode) or s.st_uid != os.geteuid()
                or stat.S_IMODE(s.st_mode) != 0o600 or s.st_nlink != 1):
            raise ContractError("pairing_authority_permissions")
        raw = self.authority.read_bytes()
        value = strict_json(raw)
        keys = {"schema_version", "enabled", "public_key", "handoff_sha256",
                "owner_source_sha256", "expires_at", "audience"}
        if (type(value) is not dict or set(value) != keys
                or type(value["schema_version"]) is not int or value["schema_version"] != 1
                or type(value["enabled"]) is not bool
                or value["audience"] != AUDIENCE):
            raise ContractError("pairing_authority_schema")
        for k in ("public_key", "handoff_sha256", "owner_source_sha256"):
            if type(value[k]) is not str or not HEX64.fullmatch(value[k]):
                raise ContractError("pairing_authority_identity")
        if require_enabled and (not value["enabled"] or utc(value["expires_at"]) <= self.clock()):
            raise ContractError("pairing_closed_or_disabled")
        return value, raw

    def info(self):
        try:
            config, _ = self.config(False)
            enabled = config["enabled"] and utc(config["expires_at"]) > self.clock()
            key_hash = sha256(bytes.fromhex(config["public_key"]))
        except ContractError:
            enabled, key_hash = False, "UNKNOWN"
        with self.store.connect() as c:
            row = c.execute("SELECT producer,status,receipt,registration FROM pairing_slot WHERE slot=1").fetchone()
        result = {"schema_version": 1, "pairing_enabled": enabled,
                  "approved_public_key_sha256": key_hash, "audience": AUDIENCE,
                  "max_request_bytes": LIMIT, "challenge_seconds": 600,
                  "phases": ["handoff", "proof"], "registration": "MAIN_LOCAL_ONLY"}
        if row:
            result.update(producer_id=row[0], status=row[1], receipt_id=row[2])
            if row[1] == "REGISTERED":
                result["registration_receipt"] = strict_json(bytes(row[3]))
        return result

    def receive(self, raw):
        value = strict_json(raw, limit=LIMIT)
        if type(value) is not dict:
            raise ContractError("pairing_object_required")
        config, _ = self.config()
        if value.get("public_key") != config["public_key"]:
            raise ContractError("pairing_key_not_owner_authorized")
        if type(value.get("producer_id")) is not str or not IDENTIFIER.fullmatch(value["producer_id"]):
            raise ContractError("pairing_producer_identity")
        verify(value, config["public_key"])
        phase = value.get("phase")
        if phase == "handoff":
            return self.handoff(value, config)
        if phase == "proof":
            return self.proof(value, config)
        raise ContractError("pairing_phase")

    def fresh(self, value):
        if abs((self.clock() - utc(value)).total_seconds()) > 300:
            raise ContractError("pairing_transport_time_window")

    def handoff(self, v, config):
        keys = {"phase", "domain", "producer_id", "public_key", "handoff_utf8",
                "handoff_sha256", "generated_at", "nonce", "signature"}
        if set(v) != keys or v["domain"] != HANDOFF_DOMAIN:
            raise ContractError("pairing_handoff_schema")
        self.fresh(v["generated_at"])
        if type(v["nonce"]) is not str or not IDENTIFIER.fullmatch(v["nonce"]):
            raise ContractError("pairing_nonce")
        if type(v["handoff_utf8"]) is not str:
            raise ContractError("pairing_handoff_bytes")
        raw = v["handoff_utf8"].encode("utf-8")
        if (not raw or len(raw) > 32_000 or sha256(raw) != v["handoff_sha256"]
                or v["handoff_sha256"] != config["handoff_sha256"]):
            raise ContractError("pairing_handoff_owner_hash_mismatch")
        original = _json_data(raw)
        if type(original) is not dict or original.get("producer_id") != v["producer_id"]:
            raise ContractError("pairing_handoff_producer_mismatch")
        original_key = original.get("public_key")
        if type(original_key) is dict:
            expected_b64u = base64.urlsafe_b64encode(bytes.fromhex(config["public_key"])).rstrip(b"=").decode()
            if (original_key.get("algorithm") != "Ed25519"
                    or original_key.get("raw_b64u") != expected_b64u
                    or original_key.get("fingerprint_sha256") != sha256(bytes.fromhex(config["public_key"]))):
                raise ContractError("pairing_handoff_public_key_mismatch")
        elif original_key != config["public_key"]:
            raise ContractError("pairing_handoff_public_key_mismatch")
        def private_path_metadata(value):
            # Public custody metadata observed in the Owner-hashed HANDOFF.
            # No file at this path is ever opened; no key material is allowed.
            return (type(value) is dict and set(value) == {"path", "stored_on_host", "transmitted", "note"}
                    and type(value["path"]) is str
                    and re.fullmatch(r"[A-Za-z]:[\\/][^\r\n]{1,240}\.pem", value["path"]) is not None
                    and value["stored_on_host"] is True and value["transmitted"] is False
                    and value["note"] == "private key stays on this host; only the public key above is handed off")
        def public_only(item):
            if type(item) is dict:
                for key, value in item.items():
                    if item is original and key == "private_key" and private_path_metadata(value):
                        continue
                    sensitive = any(word in key.lower() for word in ("private_key", "password", "api_key", "token", "secret", "seed"))
                    if sensitive and value not in (None, "", False, 0, [], {}):
                        raise ContractError("pairing_handoff_secret_field")
                    public_only(value)
            elif type(item) is list:
                for value in item:
                    public_only(value)
            elif type(item) is str and "PRIVATE KEY-----" in item:
                raise ContractError("pairing_handoff_private_material")
        public_only(original)
        now = self.clock()
        with self.store.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT producer,handoff_hash,public_key,challenge,status FROM pairing_slot WHERE slot=1").fetchone()
            if old:
                if (old[0], old[1], old[2]) != (v["producer_id"], v["handoff_sha256"], v["public_key"]):
                    raise ContractError("pairing_slot_already_bound")
                challenge = strict_json(bytes(old[3]))
                if old[4] != "CHALLENGED" or utc(challenge["expires_at"]) <= now:
                    raise ContractError("pairing_challenge_consumed_or_expired")
                return {"status": "CHALLENGED", "challenge": challenge, "duplicate": True}
            challenge = {"domain": "qf.research.pairing.challenge.v1",
                         "producer_id": v["producer_id"], "public_key": v["public_key"],
                         "handoff_sha256": v["handoff_sha256"],
                         "owner_source_sha256": config["owner_source_sha256"],
                         "challenge_id": secrets.token_hex(16), "nonce": secrets.token_hex(32),
                         "audience": AUDIENCE, "issued_at": stamp(now),
                         "expires_at": stamp(min(now + timedelta(seconds=600), utc(config["expires_at"])))}
            c.execute("INSERT INTO pairing_slot(slot,producer,handoff,handoff_hash,public_key,challenge,status) VALUES(1,?,?,?,?,?,?)",
                      (v["producer_id"], raw, v["handoff_sha256"], v["public_key"], canonical(challenge), "CHALLENGED"))
        return {"status": "CHALLENGED", "challenge": challenge, "duplicate": False}

    def proof(self, v, config):
        keys = {"phase", "domain", "producer_id", "public_key", "challenge",
                "sample_manifest", "generated_at", "signature"}
        if set(v) != keys or v["domain"] != PROOF_DOMAIN:
            raise ContractError("pairing_proof_schema")
        proof_hash = identity_hash(v)
        with self.store.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT producer,public_key,challenge,status,proof_hash,receipt FROM pairing_slot WHERE slot=1").fetchone()
            if not row or row[0] != v["producer_id"] or row[1] != v["public_key"]:
                raise ContractError("pairing_challenge_not_bound")
            if row[3] == "RECEIVED" and row[4] == proof_hash:
                return {"status": "RECEIVED", "receipt_id": row[5], "duplicate": True,
                        "registered": False}
            if row[3] != "CHALLENGED":
                raise ContractError("pairing_challenge_already_consumed")
            challenge = strict_json(bytes(row[2]))
            if canonical(v["challenge"]) != canonical(challenge):
                raise ContractError("pairing_challenge_changed")
            if utc(challenge["expires_at"]) <= self.clock():
                raise ContractError("pairing_challenge_expired")
            self.fresh(v["generated_at"])
            sample = validate_manifest(v["sample_manifest"], self.clock())
            if sample["producer_id"] != v["producer_id"]:
                raise ContractError("pairing_sample_producer")
            verify(sample, config["public_key"])
            receipt = "pairing-" + proof_hash
            c.execute("UPDATE pairing_slot SET status='RECEIVED',proof_hash=?,proof=?,received_at=?,receipt=? WHERE slot=1",
                      (proof_hash, canonical(v), stamp(self.clock()), receipt))
        return {"status": "RECEIVED", "receipt_id": receipt, "duplicate": False,
                "registered": False}

    def pending(self):
        """Main-local review only; deliberately never returned by an HTTP route."""
        with self.store.connect() as c:
            row = c.execute("SELECT producer,handoff,handoff_hash,public_key,proof_hash,proof,received_at,status FROM pairing_slot WHERE slot=1").fetchone()
        if not row or row[7] not in {"RECEIVED", "REGISTERED"}:
            return None
        return {"producer_id": row[0], "handoff_utf8": bytes(row[1]).decode(),
                "handoff_sha256": row[2], "public_key": row[3], "proof_sha256": row[4],
                "proof": strict_json(bytes(row[5])), "received_at": row[6], "status": row[7]}

    def register_pending(self, *, receiver, owner_source_sha256):
        """A Main-owned local operator; no request can call this method."""
        if receiver != "Main":
            raise ContractError("pairing_main_local_required")
        config, raw_config = self.config(False)
        if owner_source_sha256 != config["owner_source_sha256"]:
            raise ContractError("pairing_owner_source_not_confirmed")
        pending = self.pending()
        if not pending:
            raise ContractError("pairing_received_proof_required")
        if pending["status"] == "REGISTERED":
            registration = self.info()["registration_receipt"]
            self.close_authority(config, raw_config)
            return registration
        proof = pending["proof"]
        if (pending["public_key"] != config["public_key"]
                or pending["handoff_sha256"] != config["handoff_sha256"]
                or sha256(pending["handoff_utf8"].encode()) != config["handoff_sha256"]):
            raise ContractError("pairing_review_identity_changed")
        verify(proof, config["public_key"])
        source_receipt = {"domain": "qf.Main.independent_pairing_receipt.v1",
                          "producer_id": pending["producer_id"],
                          "owner_source_sha256": owner_source_sha256,
                          "handoff_sha256": pending["handoff_sha256"],
                          "public_key_sha256": sha256(bytes.fromhex(config["public_key"])),
                          "proof_sha256": pending["proof_sha256"],
                          "sample_manifest_sha256": identity_hash(proof["sample_manifest"]),
                          "received_at": pending["received_at"], "receiver": "Main"}
        source_hash = sha256(canonical(source_receipt))
        with self.store.connect() as c:
            existing = c.execute("SELECT pubkey,evidence FROM producers WHERE producer=?",
                                 (pending["producer_id"],)).fetchone()
        if existing:
            # Complete only an already committed, byte-identical registration.
            # This recovers a crash between producer commit and slot commit even
            # after expiry. It cannot authorize a fresh identity or rotate one.
            if existing != (config["public_key"], source_hash):
                raise ContractError("pairing_committed_identity_mismatch")
            registration = {"producer_id": pending["producer_id"],
                            "public_key_sha256": sha256(bytes.fromhex(config["public_key"])),
                            "registration_status": "REGISTERED", "handoff_receipt_sha256": source_hash}
        else:
            self.config()  # Stale authority never authorizes a new registration.
            registration = self.store.register(pending["producer_id"], config["public_key"],
                proof["sample_manifest"], trusted_receipt_sha256=source_hash, receiver="Main")
        registration.update(receipt_id="pairing-" + pending["proof_sha256"], source_receipt=source_receipt)
        with self.store.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("UPDATE pairing_slot SET status='REGISTERED',registration=? WHERE slot=1 AND proof_hash=?",
                      (canonical(registration), pending["proof_sha256"]))
        self.close_authority(config, raw_config)
        return registration

    def close_authority(self, config, raw_config):
        # Close after successful idempotent registration; never reactivate on restart.
        config["enabled"] = False
        if self.authority.read_bytes() != raw_config:
            raise ContractError("pairing_authority_changed_before_close")
        tmp = self.authority.with_name(".pairing_authority.close." + secrets.token_hex(8))
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as f:
            f.write(canonical(config)); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, self.authority)
