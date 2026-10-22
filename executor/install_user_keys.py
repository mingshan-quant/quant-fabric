"""USER RUN ONLY in the Hub terminal. Hidden input, no arguments/history echo."""
import argparse
import getpass
import json
import os
from pathlib import Path
import stat


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", type=Path, required=True)
    a = p.parse_args()
    if not os.isatty(0) or not os.isatty(2):
        p.error("native_interactive_terminal_required")
    directory = a.directory.absolute()
    if directory.exists() and (directory.is_symlink() or directory.resolve() != directory):
        p.error("physical_directory_required")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.stat().st_uid != os.getuid() or stat.S_IMODE(directory.stat().st_mode) != 0o700:
        p.error("owner_only_directory_required")
    target = directory / "user-exchange-keys.json"
    if target.exists(): p.error("existing_key_file_not_overwritten")
    # Main must never call this program or inspect its resulting file.
    api = getpass.getpass("Exchange API key (hidden): ")
    secret = getpass.getpass("Exchange secret (hidden): ")
    if not api or not secret: p.error("empty_input")
    raw = json.dumps({"api_key": api, "secret": secret}).encode()
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    del api, secret, raw
    print(json.dumps({"status": "INSTALLED_OWNER_ONLY", "values_printed": False}))


if __name__ == "__main__": main()
