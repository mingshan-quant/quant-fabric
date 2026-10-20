"""Metadata-only settlement of original ACKed reservations, never execution."""
from contextlib import contextmanager
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import Checkpoint, decode, plain


class MetadataCheckpoint(Checkpoint):
    def ack(self, record):
        ref = record.get("ack")
        c.require(ref is not None, "original_success_ACK_missing")
        raw = self.read(ref["path"])
        receipt = decode(raw)
        c.require(c.digest(receipt) == ref["sha256"] and c.encoded(receipt) == raw
                  and receipt.get("source") == "original_lifecycle.post_result"
                  and receipt.get("original_hub_ack_verified") is True
                  and receipt.get("result_status") == "success"
                  and receipt.get("claim_id") == record["claim_id"]
                  and receipt.get("worker_generation") == record["generation"]
                  and receipt.get("input_sha256") == record["request"]["input_sha256"],
                  "original_success_ACK_custody_changed")
        return receipt

    @contextmanager
    def metadata_owned(self, task_id, guard):
        with guard(task_id) as boundary:
            c.require(boundary.get("scope_sha256") == self.scope_hash
                      and boundary.get("task_id") == task_id
                      and boundary.get("metadata_only") is True
                      and boundary.get("new_execution_permission") is False
                      and boundary.get("source"), "metadata_only_owner_required")
            yield boundary

    def ensure_settlement_custody(self, task_id, guard):
        with self.metadata_owned(task_id, guard) as boundary:
            plain(self.path / "pending.json")
            c.require(not (self.path / "pending.json").exists(), "unreconciled_checkpoint_intent")
            state, head = self.load()
            record = state["reservations"][task_id]
            receipt = self.ack(record)
            c.require(receipt["task_id"] == task_id, "ACK_task_changed")
            custody = {"schema": "original_ACK_metadata_settlement_custody_r2",
                "scope_sha256": self.scope_hash, "task_id": task_id,
                "claim_id": record["claim_id"], "original_generation": record["generation"],
                "request_sha256": c.digest(record["request"]),
                "input_sha256": record["request"]["input_sha256"], "ack": record["ack"],
                "metadata_only": True, "new_execution_permission": False,
                "live_lease_issued": False}
            if record.get("settlement_custody") is not None:
                prior = decode(self.read(record["settlement_custody"]["path"]))
                c.require(prior == custody and c.digest(prior) == record["settlement_custody"]["sha256"],
                          "metadata_settlement_custody_changed")
                return receipt
            c.require(record["status"] == "STARTED", "metadata_custody_requires_ACKed_start")
            record["settlement_custody"] = self.immutable("settlement-custody", custody)
            self.commit(state, head, boundary, "preserve_ACK_settlement_custody:" + task_id)
            return receipt

    def save_original_success_ack(self, task_id, receipt, guard):
        with self.metadata_owned(task_id, guard) as boundary:
            plain(self.path / "pending.json")
            c.require(not (self.path / "pending.json").exists(), "unreconciled_checkpoint_intent")
            state, head = self.load()
            record = state["reservations"][task_id]
            c.require(record["status"] in ("STARTED", "TERMINAL")
                      and receipt["task_id"] == task_id
                      and receipt["claim_id"] == record["claim_id"]
                      and receipt["worker_generation"] == record["generation"]
                      and receipt["input_sha256"] == record["request"]["input_sha256"],
                      "original_ACK_reservation_identity_changed")
            if record.get("ack") is not None:
                prior = self.ack(record)
                c.require(prior["result_sha256"] == receipt["result_sha256"], "success_ACK_conflict")
                return prior
            c.require(receipt.get("source") == "original_lifecycle.post_result"
                      and receipt.get("original_hub_ack_verified") is True
                      and receipt.get("result_status") == "success", "original_success_ACK_required")
            record["ack"] = self.immutable("ack", receipt)
            self.commit(state, head, boundary, "success_ACK:" + task_id)
        return self.ensure_settlement_custody(task_id, guard)

    def accept_terminal_metadata(self, task_id, sample, guard):
        with self.metadata_owned(task_id, guard) as boundary:
            plain(self.path / "pending.json")
            c.require(not (self.path / "pending.json").exists(), "unreconciled_checkpoint_intent")
            state, head = self.load()
            record = state["reservations"][task_id]
            receipt = self.ack(record)
            custody = decode(self.read(record["settlement_custody"]["path"]))
            c.require(c.digest(custody) == record["settlement_custody"]["sha256"]
                      and custody["ack"] == record["ack"]
                      and custody["request_sha256"] == c.digest(record["request"])
                      and custody["task_id"] == task_id and custody["metadata_only"] is True
                      and custody["new_execution_permission"] is False,
                      "metadata_only_settlement_binding_required")
            if record["status"] == "TERMINAL":
                return {"storage_settled": True, "replay": True, "new_execution_permission": False}
            c.require(record["status"] == "STARTED" and sample["status"] == "COMPLETE"
                      and sample["scope_sha256"] == self.scope_hash
                      and c.instant(sample["started_at"]) >= c.instant(receipt["finished_at"]),
                      "complete_post_ACK_sample_required")
            decision = decode(self.read(record["decision"]["path"]))
            c.require(c.digest(decision) == record["decision"]["sha256"], "reservation_decision_changed")
            before = decode(self.read("sample-" + decision["original_sample_sha256"] + ".json"))
            c.require(c.digest(before) == decision["original_sample_sha256"]
                      and before["volume"]["volume_id"] == sample["volume"]["volume_id"]
                      and before["volume"]["capacity_bytes"] == sample["volume"]["capacity_bytes"],
                      "original_D_volume_identity_changed")
            record.update(status="TERMINAL", terminal=self.immutable("terminal", receipt),
                          post_terminal_sample=self.immutable("sample", sample))
            state["latest_sample"] = record["post_terminal_sample"]
            self.commit(state, head, boundary, "ACK_metadata_terminal:" + task_id)
            return {"storage_settled": True, "new_execution_permission": False}
