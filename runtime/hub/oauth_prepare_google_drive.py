#!/usr/bin/env python3
"""Receipt -> storage -> auth-URL for the Google Drive OAuth client (Hub side).

Run after the client-secret JSON has been dropped into the one-way intake dir:

    python3 10_scripts/oauth_prepare_google_drive.py

It:
  1. lands the file (validates it is a Desktop OAuth client, moves it to
     09_configs/hermes/google_client_secret.json, mode 0600, intake emptied),
  2. stores it with the bundled skill setup (no interactive prompts),
  3. prints ONLY the authorization URL the owner must open in a browser.

It never prints the client secret, the token, or any file body.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
HERMES = ROOT / "09_configs/hermes"
SETUP = HERMES / "skills/productivity/google-workspace/scripts/setup.py"
LAND = ROOT / "10_scripts/land_google_client_secret.py"
CLIENT = HERMES / "google_client_secret.json"
SCOPES_NOTE = "drive-only (narrowed in the profile copy; backup .pre_drive_only_scope)"


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(args, capture_output=True, text=True, cwd=str(ROOT), timeout=180)
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()


def main() -> int:
    if CLIENT.exists():
        print(json.dumps({"status": "already_landed", "path": str(CLIENT)}, ensure_ascii=False))
    else:
        code, out = run([sys.executable, str(LAND)])
        print("land:", out)
        if code != 0:
            return code

    code, out = run([sys.executable, str(SETUP), "--client-secret", str(CLIENT)])
    print("store:", out[:400])
    if code != 0:
        return code

    code, out = run([sys.executable, str(SETUP), "--auth-url"])
    url = ""
    try:
        url = (json.loads(out) or {}).get("auth_url", "")
    except Exception:
        for line in out.splitlines():
            if "accounts.google.com" in line:
                url = line.strip()
                break
    if not url:
        print("auth-url: FAILED ->", out[:400])
        return 1
    print("\nAUTHORIZATION_URL:")
    print(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
