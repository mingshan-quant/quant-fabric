#!/usr/bin/env python3
"""One-way, fixed-target SSH projection into one explicitly owned vault note."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import shlex
import sys
import time

from publication_contract import (ContractError, MISSION, MAX_BYTES, bounded_read, digest,
                                  validate_document, load_projection, atomic_write, write_json)

HERE = Path(__file__).resolve().parent
STATE_DIR = HERE / "runtime"
ENTRY = Path("/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md")
LABEL = "com.dengmingshan.quant-root-ascent-20260909.knowledge-pull"
KEY = "/Users/dengmingshan/.ssh/aliyun_cloud_hub_01"


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def lock(directory):
    if directory.is_symlink() or directory.resolve() != directory.absolute():
        raise ContractError("STATE_PATH_REJECTED")
    directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(str(directory / "pull.lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ContractError("WRITER_BUSY") from None
        yield
    finally:
        os.close(fd)


def state_read(directory):
    path = directory / "pull-state.json"
    if not path.exists():
        return {}
    state = json.loads(bounded_read(path))
    if not isinstance(state, dict) or state.get("mission") != MISSION:
        raise ContractError("CHECKPOINT_REJECTED")
    return state


def render(content, source, received):
    heading = ("<!-- managed quant handoff mirror: " + MISSION + " -->\n"
               + "> Mirror status: " + source + ". Last content received: " + received + ".\n"
               + "> Hub work is independent of this Mac. This note is a derivative, not canonical.\n\n")
    return heading.encode("utf-8") + content


def initialize(entry=ENTRY, directory=STATE_DIR, manifest=HERE / "publication.json"):
    _, documents = load_projection(manifest)
    source = next(d for d in documents if d["key"] == "latest_handoff")
    with lock(directory):
        state = state_read(directory)
        if entry.exists():
            if state.get("entry_sha256") == digest(bounded_read(entry, MAX_BYTES + 1024)):
                return {"status": "ALREADY_INITIALIZED"}
            raise ContractError("EXISTING_ENTRY_NOT_OWNED")
        if not entry.parent.is_dir() or entry.parent.is_symlink():
            raise ContractError("EXISTING_VAULT_REQUIRED")
        content = render(source["content"], "LOCAL_WIP_NOT_YET_PULLED_FROM_HUB", now())
        # Exclusive create prevents replacing a concurrently created owner note.
        fd = os.open(str(entry), os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        state = {"mission": MISSION, "entry_sha256": digest(content), "remote_sha256": None,
                 "remote_revision": None, "initialized_at": now()}
        write_json(directory / "pull-state.json", state)
        result = {"status": "INITIALIZED_LOCAL_WIP", "checked_at": now(), "hub_sync_verified": False}
        write_json(directory / "last-run.json", result)
        return result


def ssh_read(last_sha, since=None):
    contract = (HERE / "publication_contract.py").read_text()
    reader = (HERE / "remote_handoff_reader.py").read_text()
    reconciliation = (HERE / 'offline_reconcile.py').read_text()
    # Modules are evaluated from stdin only; no remote install/cache/file writes.
    program = ("import sys, types\nsys.dont_write_bytecode = True\n"
               "mod = types.ModuleType('publication_contract')\n"
               "sys.modules['publication_contract'] = mod\n"
               "exec(compile(" + repr(contract) + ", '<contract>', 'exec'), mod.__dict__)\n"
               + "off = types.ModuleType('offline_reconcile')\n"
               + "sys.modules['offline_reconcile'] = off\n"
               + "exec(compile(" + repr(reconciliation) + ", '<offline-reconcile>', 'exec'), off.__dict__)\n"
               + reader)
    args = ["/usr/bin/ssh", "-F", "/dev/null", "-p", "443", "-i", KEY,
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
            "-o", "StrictHostKeyChecking=yes", "-o", "ClearAllForwardings=yes",
            "-o", "RequestTTY=no", "-o", "ConnectTimeout=8", "-o", "LogLevel=ERROR",
            "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2",
            "root@47.239.19.85", "/usr/bin/python3", "-", shlex.quote(last_sha or ""), shlex.quote(since or "")]
    try:
        proc = subprocess.run(args, input=program, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=35)
    except subprocess.TimeoutExpired:
        raise ContractError("SSH_TIMEOUT") from None
    if proc.returncode != 0:
        raise ContractError("SSH_UNAVAILABLE")
    if len(proc.stdout.encode("utf-8")) > MAX_BYTES * 6 + 4096:
        raise ContractError("SSH_RESPONSE_TOO_LARGE")
    try:
        result = json.loads(proc.stdout)
    except ValueError:
        raise ContractError("SSH_PROTOCOL_REJECTED") from None
    if not isinstance(result, dict):
        raise ContractError("SSH_PROTOCOL_REJECTED")
    return result


def pull_once(entry=ENTRY, directory=STATE_DIR, transport=ssh_read, sleep=time.sleep):
    with lock(directory):
        state = state_read(directory)
        status = {"checked_at": now(), "transport": "read_only_dedicated_ssh", "attempts": 0,
                  "hub_sync_verified": False, "entry_modified": False}
        try:
            control = directory / 'receiver-control.json'
            if control.exists():
                ctl = json.loads(bounded_read(control))
                if ctl.get('mission') != MISSION or ctl.get('state') not in {'READ_ONLY_ENABLED', 'STOPPED'}:
                    raise ContractError('RECEIVER_CONTROL_REJECTED')
                if ctl['state'] == 'STOPPED':
                    raise ContractError('OWNER_STOP_PERSISTED')
            if not state or not entry.exists():
                raise ContractError("INITIALIZATION_REQUIRED")
            current = bounded_read(entry, MAX_BYTES + 1024)
            pending = state.get("pending_mirror")
            if pending and digest(current) == pending.get("entry_sha256"):
                state.update(pending)
                state.pop("pending_mirror", None)
                write_json(directory / "pull-state.json", state)
                status["recovered_interrupted_commit"] = True
            if digest(current) != state.get("entry_sha256"):
                raise ContractError("LOCAL_EDIT_CONFLICT")
            for attempt in range(2):
                status["attempts"] += 1
                try:
                    if transport is ssh_read:
                        from offline_reconcile import stamp
                        last = stamp(state.get('last_reconciled_at'))
                        since = state.get('reconciliation_window_start')
                        if last and (datetime.now(timezone.utc)-last).total_seconds() >= 86400:
                            since = last.isoformat()
                        result = transport(state.get('remote_sha256'), since)
                    else:
                        result = transport(state.get("remote_sha256"))
                    break
                except ContractError as exc:
                    if str(exc) not in {"SSH_TIMEOUT", "SSH_UNAVAILABLE"} or attempt == 1:
                        raise
                    sleep(1)
            remote_status = result.get("status")
            if result.get("host_identity_verified") is not True:
                raise ContractError("REMOTE_IDENTITY_OR_CONTRACT_REJECTED")
            if remote_status == "MISSING":
                raise ContractError("WAITING_FOR_MAIN_HANDOFF")
            if remote_status not in {"CONTENT", "UNCHANGED"}:
                raise ContractError("REMOTE_SURFACE_REJECTED")
            remote_revision = result.get("revision")
            previous_revision = state.get("remote_revision") or 0
            if type(remote_revision) is not int or remote_revision < previous_revision:
                raise ContractError("STALE_REMOTE_REVISION")
            reconciliation = result.get('reconciliation')
            if reconciliation is not None:
                from offline_reconcile import validate, stamp, render as render_reconciliation
                validate(reconciliation)
                cutoff = stamp(reconciliation['cutoff'])
                previous = stamp(state.get('last_reconciled_at'))
                if previous and cutoff < previous:
                    raise ContractError('STALE_RECONCILIATION_RESPONSE')
                if abs((datetime.now(timezone.utc)-cutoff).total_seconds()) > 120:
                    raise ContractError('STALE_RECONCILIATION_CUTOFF')
            if remote_status == "UNCHANGED":
                if (result.get("sha256") != state.get("remote_sha256")
                        or remote_revision != state.get("remote_revision")
                        or result.get("content_transferred") is not False):
                    raise ContractError("UNCHANGED_CHECKPOINT_MISMATCH")
                status.update(status="UNCHANGED", hub_sync_verified=True, transferred_bytes=0)
            else:
                content = result.get("content", "").encode("utf-8")
                meta = validate_document(content)
                sha = digest(content)
                if sha != result.get("sha256") or meta["revision"] != remote_revision:
                    raise ContractError("REMOTE_HASH_OR_REVISION_MISMATCH")
                if remote_revision == previous_revision and sha != state.get("remote_sha256"):
                    raise ContractError("SAME_REVISION_CONTENT_CONFLICT")
                rendered = render(content, "VERIFIED_HUB_HANDOFF", now())
                # Check again immediately before replacing the owned note.
                if digest(bounded_read(entry, MAX_BYTES + 1024)) != state["entry_sha256"]:
                    raise ContractError("LOCAL_EDIT_CONFLICT")
                pending = {"entry_sha256": digest(rendered), "remote_sha256": sha,
                           "remote_revision": remote_revision, "last_content_received": now()}
                state["pending_mirror"] = pending
                write_json(directory / "pull-state.json", state)
                atomic_write(entry, rendered)
                if digest(bounded_read(entry, MAX_BYTES + 1024)) != pending["entry_sha256"]:
                    raise ContractError("LOCAL_READBACK_FAILED")
                state.update(pending)
                state.pop("pending_mirror", None)
                write_json(directory / "pull-state.json", state)
                status.update(status="UPDATED", hub_sync_verified=True, entry_modified=True,
                              transferred_bytes=len(content), remote_sha256=sha, remote_revision=remote_revision)
            if reconciliation is not None:
                # Journal covers the note and checkpoint. A crash after replace is reconciled above.
                current = bounded_read(entry, MAX_BYTES + 1024)
                if digest(current) != state['entry_sha256']:
                    raise ContractError('LOCAL_EDIT_CONFLICT')
                marker = b'\n## Offline Return Reconciliation'
                body = current.split(marker, 1)[0] + render_reconciliation(reconciliation)
                if len(body) > MAX_BYTES + 1024:
                    raise ContractError('COMBINED_NOTE_TOO_LARGE')
                window = reconciliation['since']
                pending = {'entry_sha256': digest(body), 'last_reconciled_at': reconciliation['cutoff'],
                           'reconciliation_window_start': window}
                write_json(directory/'return-summary.json', reconciliation)
                state['pending_mirror'] = pending
                write_json(directory/'pull-state.json', state)
                atomic_write(entry, body)
                if digest(bounded_read(entry, MAX_BYTES+1024)) != pending['entry_sha256']:
                    raise ContractError('LOCAL_READBACK_FAILED')
                state.update(pending)
                state.pop('pending_mirror', None)
                write_json(directory/'pull-state.json', state)
                status.update(reconciliation='RECEIVED_RECONCILED_READ_BACK',
                              reconciliation_cutoff=reconciliation['cutoff'],
                              reconciliation_sha256=digest(json.dumps(reconciliation,sort_keys=True).encode()),
                              merged_issue_count=len(reconciliation['issues']), model_calls=0, task_dispatches=0,
                              entry_modified=digest(body)!=digest(current))
            state["last_verified_check"] = now()
            write_json(directory / "pull-state.json", state)
        except ContractError as exc:
            status["status"] = str(exc)
        except Exception:
            status["status"] = "PULL_FAILURE_REDACTED"
        write_json(directory / "last-run.json", status)
        return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    try:
        result = initialize() if args.initialize else pull_once()
    except ContractError as exc:
        result = {"status": str(exc), "hub_sync_verified": False}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in {"INITIALIZED_LOCAL_WIP", "ALREADY_INITIALIZED", "UPDATED", "UNCHANGED"} else 3


if __name__ == "__main__":
    raise SystemExit(main())
