#!/usr/bin/env python3
"""Publish only explicit, hash-bound, main-designated sanitized references.

Default preflight never authenticates or writes. --apply requires native Hub
offline authorization, one writer, explicit manifest and existing state directory.
"""
import argparse
from contextlib import contextmanager
import fcntl
import io
import json
import os
from pathlib import Path
import signal
import sys
import time

import marker_candidate as native
from publication_contract import (MISSION, FOLDER, MAX_BYTES, ContractError, digest,
                                  validate_document, load_projection, bounded_read, write_json)


def properties(doc):
    return {"qf_mission": MISSION, "qf_key": doc["key"],
            "qf_revision": str(doc["revision"]), "qf_sha256": doc["sha256"]}


class NativePublicationDrive(native.HermesDrive):
    def metadata(self, file_id):
        return self.execute(self.service.files().get(fileId=file_id,
            fields="id,name,mimeType,size,parents,driveId,shared,trashed,permissions(type,role),capabilities(canShare),appProperties"))

    def siblings(self, name):
        return self.execute(self.service.files().list(
            q="'%s' in parents and name = '%s' and trashed = false" % (FOLDER, name),
            pageSize=100, fields="files(id),nextPageToken"))

    def reserve_id(self):
        return self.execute(self.service.files().generateIds(count=1, space="drive", type="files"))["ids"][0]

    def read(self, file_id):
        request = self.service.files().get_media(fileId=file_id)
        request.headers["Range"] = "bytes=0-%d" % MAX_BYTES
        return self.execute(request)

    def write(self, file_id, doc, create):
        from googleapiclient.http import MediaIoBaseUpload
        mime = "text/markdown" if doc["name"].endswith(".md") else "application/json"
        body = {"appProperties": properties(doc)}
        media = MediaIoBaseUpload(io.BytesIO(doc["content"]), mimetype=mime, resumable=False)
        if create:
            body.update(id=file_id, name=doc["name"], parents=[FOLDER], mimeType=mime)
            return self.execute(self.service.files().create(body=body, media_body=media, fields="id"))
        return self.execute(self.service.files().update(fileId=file_id, body=body,
                            media_body=media, fields="id"))


def authenticated_preflight(api, documents, sleep=time.sleep):
    """Actual refresh/account/private-read proof, without Drive mutation."""
    api.refresh_readonly()
    call = lambda fn: native.retry(fn, sleep)
    if call(api.account) != native.ACCOUNT:
        raise ContractError('ACCOUNT_IDENTITY_MISMATCH')
    native.private_metadata(call(lambda: api.metadata(FOLDER)), FOLDER, True)
    receipts = []
    for doc in documents:
        file_id = doc.get('drive_file_id')
        if not file_id:
            raise ContractError('EXPLICIT_PREFLIGHT_FILE_BINDING_REQUIRED')
        listing = call(lambda: api.siblings(doc['name']))
        if listing.get('nextPageToken') or [x.get('id') for x in listing.get('files', [])] != [file_id]:
            raise ContractError('DUPLICATE_OR_BINDING_CONFLICT')
        private_file(call(lambda: api.metadata(file_id)), file_id, doc, True)
        content = call(lambda: api.read(file_id))
        meta = validate_document(content, Path(doc['name']).suffix)
        private_file(call(lambda: api.metadata(file_id)), file_id, doc, True)
        native.private_metadata(call(lambda: api.metadata(FOLDER)), FOLDER, True)
        if call(lambda: api.read(file_id)) != content:
            raise ContractError('PREFLIGHT_READBACK_CHANGED')
        receipts.append({'key': doc['key'], 'file_id': file_id, 'remote_revision': meta['revision'],
                         'remote_sha256': digest(content), 'private_readback_verified': True})
    return {'status': 'NATIVE_REFRESH_ACCOUNT_PRIVATE_READBACK_PASS', 'published': False,
            'offline_refresh_verified': True, 'drive_write_tested': False, 'documents': receipts}


def private_file(meta, file_id, doc, explicit_binding=False):
    permissions = meta.get("permissions", [])
    if (meta.get("id") != file_id or meta.get("parents") != [FOLDER]
            or meta.get("shared") is not False or meta.get("driveId")
            or meta.get("trashed") is not False or meta.get("capabilities", {}).get("canShare") is not True
            or len(permissions) != 1 or permissions[0].get("type") != "user"
            or permissions[0].get("role") != "owner" or meta.get("name") != doc["name"]
            or int(meta.get("size", MAX_BYTES + 1)) > MAX_BYTES):
        raise ContractError("PRIVATE_FILE_IDENTITY_REJECTED")
    if meta.get("mimeType") not in ({"text/markdown", "text/plain"} if doc["name"].endswith(".md") else {"application/json"}):
        raise ContractError("FILE_MIME_REJECTED")
    tags = meta.get("appProperties", {})
    if not explicit_binding and (tags.get("qf_mission") != MISSION or tags.get("qf_key") != doc["key"]):
        raise ContractError("FILE_NOT_BOUND_TO_PUBLICATION")


def publish_projection(api, manifest, documents, state, persist, sleep=time.sleep):
    call = lambda fn: native.retry(fn, sleep)
    if state and (state.get("mission") != MISSION or state.get("folder_id") != FOLDER):
        raise ContractError("PUBLICATION_STATE_IDENTITY_REJECTED")
    if call(api.account) != native.ACCOUNT:
        raise ContractError("ACCOUNT_IDENTITY_MISMATCH")

    def folder_guard():
        native.private_metadata(call(lambda: api.metadata(FOLDER)), FOLDER, True)

    folder_guard()
    state.update(mission=MISSION, folder_id=FOLDER)
    bindings = state.setdefault("bindings", {})
    if len(bindings) > 64:
        raise ContractError("PUBLICATION_BINDINGS_LIMIT")
    outcomes = []
    for doc in documents:
        listing = call(lambda: api.siblings(doc["name"]))
        rows = listing.get("files", [])
        if listing.get("nextPageToken") or len(rows) > 1:
            raise ContractError("DUPLICATE_OR_INCOMPLETE_LIST")
        binding = bindings.get(doc["key"])
        explicit = doc.get("drive_file_id")
        if binding and (binding.get("name") != doc["name"] or explicit and binding.get("file_id") != explicit):
            raise ContractError("PUBLICATION_BINDING_CONFLICT")
        if not binding:
            file_id = explicit or (rows[0]["id"] if rows else call(api.reserve_id))
            binding = {"name": doc["name"], "file_id": file_id, "verified": False}
            bindings[doc["key"]] = binding
            # ID reservation is a derived checkpoint, committed BEFORE an upload.
            persist(state)
        file_id = binding["file_id"]
        if rows and rows[0].get("id") != file_id:
            raise ContractError("DUPLICATE_OR_BINDING_CONFLICT")
        writes = 0
        for attempt in range(4):
            folder_guard()
            try:
                meta = call(lambda: api.metadata(file_id))
            except native.ApiFailure as exc:
                if exc.status != 404:
                    raise
                if binding.get("verified") or explicit:
                    raise ContractError("BOUND_FILE_MISSING_OR_INACCESSIBLE") from None
                meta = None
            if meta is not None:
                private_file(meta, file_id, doc, explicit == file_id)
                remote = call(lambda: api.read(file_id))
                remote_meta = validate_document(remote, Path(doc["name"]).suffix)
                revision, sha = remote_meta["revision"], digest(remote)
                if revision > doc["revision"]:
                    raise ContractError("STALE_PUBLICATION_REVISION")
                if revision == doc["revision"] and sha != doc["sha256"]:
                    raise ContractError("SAME_REVISION_CONTENT_CONFLICT")
                if sha == doc["sha256"]:
                    folder_guard()
                    private_file(call(lambda: api.metadata(file_id)), file_id, doc, explicit == file_id)
                    if call(lambda: api.read(file_id)) != doc["content"]:
                        raise ContractError("PUBLICATION_READBACK_MISMATCH")
                    binding.update(verified=True, revision=doc["revision"], sha256=sha)
                    persist(state)
                    outcomes.append({"key": doc["key"], "file_id": file_id, "sha256": sha,
                                     "revision": doc["revision"], "readback_verified": True,
                                     "outcome": "UPDATED" if writes else "DEDUP_NOOP", "write_attempts": writes})
                    break
            if attempt == 3:
                raise ContractError("PUBLICATION_RETRY_EXHAUSTED")
            writes += 1
            try:
                api.write(file_id, doc, create=meta is None)
            except native.ApiFailure as exc:
                if not exc.transient and not (meta is None and exc.status == 409):
                    raise
            # Response loss/409 is resolved by the same reserved ID and readback.
            sleep(min(4, 2 ** attempt))
    return {"mission": MISSION, "projection_revision": manifest["revision"],
            "canonical": False, "readback_verified": True, "documents": outcomes}


@contextmanager
def writer(directory):
    if not directory.is_dir() or directory.resolve() != directory.absolute():
        raise ContractError("EXISTING_STATE_DIRECTORY_REQUIRED")
    fd = os.open(str(directory / "publication-writer.lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ContractError("WRITER_BUSY") from None
        yield
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state-dir", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--auth-preflight", action="store_true",
                      help="Actually refresh the native offline grant and read the exact private files; no Drive writes")
    args = parser.parse_args()
    def deadline(_signum, _frame):
        raise ContractError("PUBLICATION_DEADLINE_EXCEEDED")
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(90)
    try:
        manifest, docs = load_projection(args.manifest)
        if args.auth_preflight:
            from remote_handoff_reader import identity
            identity()
            result = authenticated_preflight(NativePublicationDrive(), docs)
            print(json.dumps(result, sort_keys=True))
            return 0
        if not args.apply:
            result = native.preflight()
            result.update(projection_valid=True, projection_revision=manifest["revision"],
                          documents=[{k: d[k] for k in ("key", "name", "sha256", "drive_file_id")} for d in docs],
                          mode="VALIDATED_PROJECTION_NATIVE_AUTH_PREFLIGHT", published=False)
            print(json.dumps(result, indent=2))
            return 3 if result["status"].startswith("EXTERNAL") else 0
        from remote_handoff_reader import identity
        identity()
        if args.state_dir is None:
            raise ContractError("EXPLICIT_STATE_DIRECTORY_REQUIRED")
        with writer(args.state_dir):
            state_path = args.state_dir / "publication-state.json"
            state = json.loads(bounded_read(state_path)) if state_path.exists() else {}
            result = publish_projection(NativePublicationDrive(), manifest, docs, state,
                                         lambda s: write_json(state_path, s))
            write_json(args.state_dir / "publication-last-verified.json", result)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ContractError, native.Gap, native.ApiFailure) as exc:
        print(json.dumps({"status": str(exc), "published": False, "readback_verified": False}))
        return 3
    except Exception:
        print(json.dumps({"status": "PUBLICATION_FAILURE_REDACTED", "published": False}))
        return 4
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    raise SystemExit(main())
