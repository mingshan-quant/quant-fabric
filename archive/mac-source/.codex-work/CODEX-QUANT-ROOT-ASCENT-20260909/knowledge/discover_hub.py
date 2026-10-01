#!/usr/bin/env python3
"""Read-only bounded discovery; report names/booleans, never credential values."""
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import urllib.request


def run(args):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, timeout=15)
    return p.stdout if p.returncode == 0 else ""


def main():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    identity = {"hostname": socket.gethostname(), "uid": os.getuid()}
    for name in ("instance-id", "region-id", "eipv4"):
        try:
            with opener.open("http://100.100.100.200/latest/meta-data/" + name, timeout=3) as r:
                identity[name] = r.read(256).decode().strip()
        except Exception:
            identity[name] = "UNVERIFIED"
    expected = {"hostname": "cloud-hub-01", "uid": 0,
                "instance-id": "i-j6c5p1lit9c8w4oq4wlr", "region-id": "cn-hongkong",
                "eipv4": "47.239.19.85"}
    if identity != expected:
        print(json.dumps({"identity": identity, "status": "IDENTITY_CONFLICT"}))
        return 2
    os.environ["PATH"] += ":/root/.local/bin:/usr/local/bin:/root/.cargo/bin"
    commands = {n: shutil.which(n) for n in
                ("rclone", "gdrive", "gws", "gog", "drive", "gcloud", "insync", "node", "python3")}
    pattern = re.compile(r"google|gdrive|rclone|gws|obsidian|knowledge|publish|sync|compliance", re.I)
    bases = {"/opt/quant-fabric/09_configs": 3, "/opt/quant-fabric/10_scripts": 1,
             "/opt/quant-fabric/06_services": 2, "/etc/systemd/system": 2,
             "/root/.config": 2, "/root/.hermes": 1}
    names, bounded = [], {}
    for base, maxdepth in bases.items():
        count = 0
        for root, dirs, files in os.walk(base, followlinks=False):
            depth = len(Path(root).relative_to(base).parts)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in
                             {"node_modules", "venv", "__pycache__", "logs", "sessions", "cache"})
            if depth >= maxdepth:
                dirs[:] = []
            for name in sorted(dirs + files):
                count += 1
                if pattern.search(name):
                    names.append(str(Path(root) / name))
                if count >= 2500:
                    dirs[:] = []
                    break
            if count >= 2500:
                break
        bounded[base] = {"max_depth": maxdepth, "entries": count, "cap": 2500}
    units_raw = run(["systemctl", "list-unit-files", "--no-legend", "--no-pager"])
    units = [line.split()[0] for line in units_raw.splitlines()
             if line and pattern.search(line.split()[0])]
    service_paths = {}
    for unit in sorted(set(units + ["hermes-gateway-cloud-hub.service", "cloud-hub-api.service"])):
        raw = run(["systemctl", "show", unit, "--property=EnvironmentFiles,WorkingDirectory,FragmentPath"])
        service_paths[unit] = raw.strip().splitlines()
    candidates = ["/root/.config/rclone/rclone.conf", "/root/.config/gws/credentials.json",
                  "/root/.config/gws/credentials.enc", "/root/.config/gws/client_secret.json",
                  "/root/.config/gdrive3/accounts.json", "/root/.config/gogcli/config.json",
                  "/root/.config/gcloud/application_default_credentials.json",
                  "/root/.hermes/.env", "/opt/quant-fabric/09_configs/hermes/.env"]
    auth = []
    keypattern = re.compile(r"google|gdrive|drive|rclone|gws|gog|compliance", re.I)
    for filename in candidates:
        p = Path(filename)
        row = {"path": filename, "exists": p.exists()}
        if p.is_file():
            row["mode"] = oct(p.stat().st_mode & 0o777)
            if p.name == ".env" and p.stat().st_size < 262144:
                keys = re.findall(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=", p.read_text(), re.M)
                row["matching_env_names"] = [k for k in keys if keypattern.search(k)]
            elif p.suffix == ".json" and p.stat().st_size < 262144:
                try:
                    value = json.loads(p.read_text())
                    row["top_level_keys"] = sorted(value) if isinstance(value, dict) else []
                except Exception:
                    row["parse"] = "UNREADABLE"
        auth.append(row)
    config_signals = []
    extra_bases = [Path("/opt/quant-fabric/09_configs/hermes"), Path("/root/.hermes")]
    for base in extra_bases:
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            if not p.is_file() or p.suffix not in {".json", ".yaml", ".yml", ".toml"} or p.stat().st_size > 262144:
                continue
            source = p.read_text(errors="replace")
            categories = [k for k in ("google", "rclone", "gdrive", "gws", "gog", "obsidian", "compliance")
                          if k in source.lower()]
            if categories:
                config_signals.append({"path": str(p), "categories": categories})
    hermes_home = None
    envpath = Path("/opt/quant-fabric/09_configs/hermes/.env")
    if envpath.is_file():
        for line in envpath.read_text().splitlines():
            key, sep, val = line.partition("=")
            if sep and key.strip() == "HERMES_HOME":
                value = val.strip().strip("\"'")
                if value.startswith("/") and re.fullmatch(r"/[A-Za-z0-9_./-]+", value):
                    hermes_home = value
    hits = []
    scripts = Path("/opt/quant-fabric/10_scripts")
    for p in sorted(scripts.iterdir()):
        if p.suffix not in {".py", ".sh"} or not p.is_file() or p.stat().st_size > 2000000:
            continue
        source = p.read_text(errors="replace")
        matched = [k for k in ("rclone", "googleapis.com/drive", "google_drive", "gdrive", "obsidian", "knowledge_sync")
                   if k in source.lower()]
        if matched:
            hits.append({"path": str(p), "categories": matched})
    print(json.dumps({"identity": identity, "status": "READ_ONLY_DISCOVERY",
                      "commands": commands, "matching_names": names, "bounds": bounded,
                      "units": units, "service_paths": service_paths,
                      "auth_paths": auth, "script_reference_hits": hits,
                      "config_signals": config_signals, "hermes_home": hermes_home}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
