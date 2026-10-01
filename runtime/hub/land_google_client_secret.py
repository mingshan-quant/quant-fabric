#!/usr/bin/env python3
"""Land a pasted-in Google OAuth Desktop client JSON safely (Hub side).

Moves the file from the one-way intake dir to the profile path with 0600 and
prints METADATA ONLY - never the client secret, never the file body.
"""
import hashlib, json, os, stat, sys
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
INTAKE = ROOT / "09_configs/hermes/.oauth-intake"
FINAL = ROOT / "09_configs/hermes/google_client_secret.json"


def main() -> int:
    files = [p for p in INTAKE.iterdir() if p.is_file() and not p.name.startswith(".")]
    if len(files) != 1:
        print(json.dumps({"status": "need_exactly_one_file", "found": [p.name for p in files]}))
        return 1
    src = files[0]
    raw = src.read_bytes()
    try:
        payload = json.loads(raw)
    except Exception:
        print(json.dumps({"status": "not_json", "name": src.name}))
        return 1
    block = payload.get("installed") or payload.get("web") or {}
    ok = bool(block.get("client_id") and block.get("client_secret"))
    meta = {
        "status": "validated" if ok else "missing_client_fields",
        "type": "installed" if "installed" in payload else ("web" if "web" in payload else "unknown"),
        "has_redirect_uris": bool(block.get("redirect_uris")),
        "source_name": src.name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    if not ok:
        print(json.dumps(meta)); return 1
    os.chmod(src, 0o600)
    os.replace(src, FINAL)
    os.chmod(FINAL, 0o600)
    meta["final_path"] = str(FINAL)
    meta["final_mode"] = oct(stat.S_IMODE(FINAL.stat().st_mode))
    meta["intake_now_empty"] = not any(INTAKE.iterdir())
    print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
