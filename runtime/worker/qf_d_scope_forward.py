"""Bounded metadata-only forward transition in the SAME original checkpoint.

Uses its immutable state/intent/CAS protocol. No new ledger, refund, engine,
baseline synthesis or path creation. Call only under the original live owner.
"""
from copy import deepcopy
import os
from pathlib import Path
import uuid

from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import Checkpoint, decode, plain, MAX_RECORD

OPERATION = "forward_scope_r10_r2"


def head(cp):
    reference = decode(cp.read("checkpoint.json"))
    raw = cp.read(reference["path"])
    state = decode(raw)
    c.require(c.digest(state) == reference["sha256"] and c.encoded(state) == raw,
              "forward_checkpoint_hash")
    return state, reference, c.digest(reference)


def promote_head(cp,reference,fault=lambda phase:None,prefix="recovery"):
    """Original durable head replacement, shared by recovery and precharge."""
    # One intent-bound temporary avoids accumulating uncharged files when
    # explicit recovery itself stops repeatedly before the head replacement.
    temporary=cp.path/(".head-forward-"+c.digest(reference)+".tmp")
    plain(temporary)
    if temporary.exists():
        c.require(cp.read(temporary.name)==c.encoded(reference),'forward_partial_head_requires_reconciliation')
        with temporary.open("rb") as stream:os.fsync(stream.fileno())
    else:
        with temporary.open("xb") as stream:
            stream.write(c.encoded(reference));stream.flush();os.fsync(stream.fileno())
    fault(prefix+"_head_prepared")
    plain(cp.path/"checkpoint.json")
    if os.name=="nt":
        import ctypes
        from ctypes import wintypes
        move=ctypes.WinDLL("kernel32",use_last_error=True).MoveFileExW
        move.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.DWORD]
        c.require(move(str(temporary),str(cp.path/"checkpoint.json"),9)!=0,"forward_move_unknown")
    else:
        os.replace(temporary,cp.path/"checkpoint.json");cp.sync_directory()
    fault(prefix+"_head_durable")


def validate_transition(before, after, transition, old_scope, new_scope):
    c.require(transition["schema"] == "original_checkpoint_scope_transition_v1"
        and transition["from_scope_sha256"] == c.scope_identity(old_scope)
        and transition["to_scope_sha256"] == c.scope_identity(new_scope),
        "forward_transition_scope")
    old_roots = old_scope["persistent_roots"]
    c.require(old_scope["project_id"] == new_scope["project_id"]
        and new_scope["persistent_roots"][:len(old_roots)] == old_roots
        and len(new_scope["persistent_roots"]) == len(old_roots)+3, "forward_not_additive")
    c.require(before["scope_sha256"] == transition["from_scope_sha256"]
        and after["scope_sha256"] == transition["to_scope_sha256"]
        and after["reservations"] == before["reservations"], "forward_reservations_changed")
    expected = deepcopy(before)
    expected.update(scope_sha256=transition["to_scope_sha256"], latest_sample=None,
                    active_boundary=None)
    # Retire only scope-specific current observations; their originals and exact
    # old state remain reachable from the transition's prior_state reference.
    expected.pop("last_native_observation", None)
    expected["scope_transitions"] = [*before.get("scope_transitions", []), transition]
    c.require(len(expected["scope_transitions"]) <= 8, "forward_history_bound")
    for key in ("sequence","previous_head_sha256","last_boundary","last_operation"):
        expected[key] = after.get(key)
    c.require(expected == after and after["sequence"] == before["sequence"]+1
        and after["last_operation"] == OPERATION, "forward_state_changed")


class TransitionCheckpoint(Checkpoint):
    """Allow precisely this proposed new state at original commit readback."""
    def load(self):
        state,reference,digest = head(self)
        if state["scope_sha256"] == self.scope_hash:
            return state,digest
        c.require(hasattr(self,"proposal") and state == self.proposal,
                  "forward_unexpected_head")
        return state,digest


def adopt(directory, old_scope, new_scope, *, owner_guard, extension_sha256,
          old_binding_sha256, adopted_at, expected_head_sha256, fault=lambda phase:None):
    path = Path(directory)
    plain(path)
    c.require(path.is_dir() and (path/"checkpoint.json").is_file(),
              "forward_existing_checkpoint_required")
    c.instant(adopted_at)
    cp = TransitionCheckpoint(path, old_scope, owner_guard, fault)
    with cp.owned() as boundary:
        before,reference,old_head = head(cp)
        c.require(old_head == expected_head_sha256 and before["scope_sha256"] == cp.scope_hash,
                  "forward_pinned_head_changed")
        c.require(not before.get("scope_transitions"), "forward_already_adopted_no_replay")
        transition = {"schema":"original_checkpoint_scope_transition_v1",
            "from_scope_sha256":c.scope_identity(old_scope),
            "to_scope_sha256":c.scope_identity(new_scope),
            "extension_sha256":extension_sha256,
            "old_binding_sha256":old_binding_sha256,"original_adopted_at":adopted_at,
            "prior_state":reference,"prior_head_sha256":old_head,
            "previous_latest_sample":before.get("latest_sample"),
            "previous_active_boundary":before.get("active_boundary"),
            "previous_native_observation":before.get("last_native_observation"),
            "pending_reservations_sha256":c.digest(before["reservations"]),
            "baseline_reset":False,"refund":False,"new_execution_permission":False}
        proposed=deepcopy(before)
        proposed.update(scope_sha256=transition["to_scope_sha256"],latest_sample=None,
                        active_boundary=None,scope_transitions=[transition])
        proposed.pop("last_native_observation",None)
        # Original commit mutates these four fields. Preflight size and semantic
        # checks happen before durable intent creation.
        preview=deepcopy(proposed)
        preview.update(sequence=before["sequence"]+1,previous_head_sha256=old_head,
                       last_boundary=boundary,last_operation=OPERATION)
        validate_transition(before,preview,transition,old_scope,new_scope)
        c.require(len(c.encoded(preview)) <= MAX_RECORD//2,"forward_metadata_bound")
        cp.proposal=proposed
        result=cp.commit(proposed,old_head,boundary,OPERATION)
        validate_transition(before,head(cp)[0],transition,old_scope,new_scope)
        return {"status":"FORWARD_COMMITTED","checkpoint":result,
            "old_head_sha256":old_head,"new_scope_sha256":transition["to_scope_sha256"],
            "reservations_unchanged":True,"original_adopted_at":adopted_at,
            "baseline_reset":False,"budget_admission":False}


def recover(directory, old_scope, new_scope, *, owner_guard, extension_sha256,
            old_binding_sha256, finish_uncommitted=False, fault=lambda phase:None,
            initial_binding=None):
    """Explicit metadata continuation. Never replay the research or refund it."""
    path=Path(directory);plain(path)
    c.require(path.is_dir() and (path/"checkpoint.json").is_file(),"forward_existing_checkpoint_required")
    cp=Checkpoint(path,new_scope,owner_guard,fault)
    if initial_binding is not None:
        from qf_d_first_adopt import FIELD
        c.require(initial_binding['scope'] == new_scope and old_binding_sha256 is None
            and initial_binding[FIELD]['extension_sha256'] == extension_sha256,
            'first_recovery_scope_or_source_changed')
    with owner_guard() as boundary:
        c.require(boundary.get("scope_sha256") == c.scope_identity(new_scope)
                  and all(boundary.get(k) for k in ("source","task_id","claim_id","generation")),
                  "forward_recovery_original_owner_required")
        state,reference,current_head=head(cp)
        if not (path/"pending.json").exists():
            c.require(state["scope_sha256"]==c.scope_identity(new_scope),"forward_not_committed")
            if initial_binding is not None:
                from qf_d_first_adopt import lineage
                lineage(state, initial_binding)
            else:
                transition=(state.get("scope_transitions") or [{}])[-1]
                c.require(transition.get("extension_sha256")==extension_sha256
                    and transition.get("old_binding_sha256")==old_binding_sha256,
                    "forward_recovery_source_changed")
            return {"status":"FORWARD_ALREADY_COMMITTED","reservations_unchanged":True,
                    "new_execution_permission":False}
        raw=cp.read("pending.json");intent=decode(raw)
        proposed=intent["proposed_state"]
        is_page=intent["operation"]=="allocated-sampling-page"
        is_charge=intent["operation"]=="allocated-sampling-charge-r3"
        c.require(intent["operation"] in (OPERATION,"allocated-sampling-page","allocated-sampling-charge-r3")
                  and proposed["last_operation"]==intent["operation"]
                  and intent["after"]["sha256"]==c.digest(proposed),"forward_not_our_intent")
        if initial_binding is not None:
            from qf_d_first_adopt import lineage
            lineage(proposed, initial_binding)
            c.require(is_page or is_charge, "first_recovery_only_sampling_operations")
            transition = {}
        else:
            transition=proposed["scope_transitions"][-1]
            c.require(transition["extension_sha256"]==extension_sha256
                      and transition["old_binding_sha256"]==old_binding_sha256,
                      "forward_recovery_source_changed")
        oldref=(proposed["original_allocated_sampling_r2"]["prior_state"] if is_page else
                proposed["original_allocated_sampling_control_r3"]["prior_state"] if is_charge
                else transition["prior_state"])
        oldraw=cp.read(oldref["path"]);before=decode(oldraw)
        c.require(c.digest(before)==oldref["sha256"] and c.encoded(before)==oldraw
                  and c.digest(oldref)==intent["before_head"]
                  and (is_page or is_charge or intent["before_head"]==transition["prior_head_sha256"]),
                  "forward_prior_state_changed")
        if is_page or is_charge:
            from qf_d_paged_sampling import FIELD,CONTROL_FIELD,read_index,validate_charge
            changed=CONTROL_FIELD if is_charge else FIELD
            expected=deepcopy(before);expected[changed]=proposed[changed]
            for key in ("sequence","previous_head_sha256","last_boundary","last_operation"):
                expected[key]=proposed[key]
            c.require(expected==proposed and proposed["sequence"]==before["sequence"]+1
                and proposed["previous_head_sha256"]==intent["before_head"]
                and proposed["scope_sha256"]==c.scope_identity(new_scope),"forward_page_state_changed")
            if is_charge:validate_charge(before,proposed[CONTROL_FIELD])
            else:read_index(cp,proposed)
        else:
            validate_transition(before,proposed,transition,old_scope,new_scope)
        if current_head==intent["before_head"]:
            c.require(state==before,"forward_old_head_conflict")
            if not finish_uncommitted:
                return {"status":"EXPLICIT_METADATA_FINISH_REQUIRED","reservations_unchanged":True,
                        "new_execution_permission":False}
            cp.immutable("state",proposed)
            c.require(head(cp)[2]==current_head and cp.read("pending.json")==raw,"forward_recovery_CAS")
            promote_head(cp,intent["after"],fault)
        else:
            c.require(current_head==c.digest(intent["after"]) and state==proposed,
                      "forward_recovery_head_conflict")
        c.require(head(cp)[0]==proposed and cp.read("pending.json")==raw,"forward_recovery_readback")
        (path/"pending.json").unlink();cp.sync_directory()
        return {"status":"FORWARD_METADATA_RECOVERED","reservations_unchanged":True,
                "new_execution_permission":False,"refund":False}
