"""Retrieve the small follow-up contract set at the already verified commit."""
import base64
import datetime as dt
import hashlib
import json
import subprocess

from fetch_official import API, RAW, B, OLD, NEW, OLD_SOURCE, fetch, write_once

FILES = (
    "tools/process_registry.py", "tools/environments/local.py",
    "tools/transcription_common.py", "hermes_cli/subcommands/_shared.py",
    "hermes_cli/gateway_multiplex_mode.py", "hermes_state_holders.py",
)


def main():
    target = B / "contract-sources-evidence.json"
    if target.exists():
        raise SystemExit("Follow-up evidence already exists; do not overwrite it")
    out = {"observed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "files": {}}
    for name in FILES:
        prior = subprocess.run(["git", "-C", str(OLD_SOURCE), "show", OLD + ":" + name], capture_output=True)
        if prior.returncode and name != "hermes_cli/gateway_multiplex_mode.py":
            raise RuntimeError("Unexpected missing baseline: " + name)
        old = prior.stdout if prior.returncode == 0 else None
        payload, receipt = fetch(API + "/contents/" + name + "?ref=" + NEW, cap=1_000_000)
        content = json.loads(payload)
        if content.get("encoding") != "base64" or content.get("size", 700001) > 700000:
            raise ValueError("Public-source response exceeds contract")
        raw = base64.b64decode(content["content"])
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if blob != content["sha"]:
            raise ValueError("Git blob mismatch")
        receipt.update({"api_response_sha256": receipt["sha256"], "sha256": hashlib.sha256(raw).hexdigest(),
                        "git_blob_sha": blob, "bytes": len(raw), "canonical_source_url": RAW + "/" + NEW + "/" + name})
        if old is not None:
            write_once(B / "sources/old" / name, old)
        write_once(B / "sources/new" / name, raw)
        out["files"][name] = {"new": receipt, "old": ({"commit": OLD, "bytes": len(old),
            "sha256": hashlib.sha256(old).hexdigest()} if old is not None else None), "changed": old != raw}
        print(json.dumps({"file": name, "changed": old != raw}), flush=True)
    write_once(target, (json.dumps(out, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
