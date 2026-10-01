"""Fetch the official stable source and record immutable local provenance."""
import hashlib
import json
from pathlib import Path
import subprocess
import urllib.request
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
EXPECTED = "939e45c91d751fadd94dcd1b873ac3cb44846213"
TAG = "v2026.9.11"


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "QuantFabric-upgrade-audit"}), timeout=60) as r:
        return json.load(r)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


if __name__ == "__main__":
    attachment = Path("/Users/dengmingshan/Downloads/Codex_原Mission与SOP_离线补交_只发送这一份.txt")
    raw = attachment.read_bytes()
    components = []
    for begin, end, name, length, sha in [
        (b"=== BEGIN ORIGINAL MISSION R1 ===\n", b"=== END ORIGINAL MISSION R1 ===", "MISSION_R1", 12141, "283b4b1c0d1e3e07213bfe8ae1f1dc75b5ba8d7d3bbe44027cbdffea57394c68"),
        (b"=== BEGIN SOP 2.11 SNAPSHOT ===\n", b"=== END SOP 2.11 SNAPSHOT ===", "SOP_2.11", 30854, "b15fd46c15f90fdffda3f1534f7bdae1f43d3956f56e25d32f7369a87fd061f4"),
    ]:
        section = raw.split(begin, 1)[1].split(end, 1)[0]
        content = section[:length]
        assert not section[length:].strip(), "unexpected component suffix"
        assert hashlib.sha256(content).hexdigest() == sha
        components.append(dict(name=name, bytes=length, sha256=sha))
    release = get("https://api.github.com/repos/NousResearch/hermes-agent/releases/latest")
    assert release["tag_name"] == TAG and not release["draft"] and not release["prerelease"]
    commit = get("https://api.github.com/repos/NousResearch/hermes-agent/commits/" + TAG)
    assert commit["sha"] == EXPECTED
    source = BASE / "candidate"
    if not source.exists():
        subprocess.run(["git", "clone", "--depth", "1", "--branch", TAG, "--single-branch", "https://github.com/NousResearch/hermes-agent.git", str(source)], check=True)
    actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    assert actual == EXPECTED
    tracked = subprocess.check_output(["git", "-C", str(source), "ls-files", "-z"]).decode().split("\0")
    files = {n: digest(source / n) for n in tracked if n}
    result = dict(mission="CODEX-QUANT-ROOT-ASCENT-20260909", record="QF-20260912-INTEGRATED-ASCENT-R1",
                  generated_at=datetime.now(timezone.utc).isoformat(), attachment_sha256=hashlib.sha256(raw).hexdigest(),
                  attachment_components=components, release=release, commit=actual, source_files=files,
                  production_mutation=False, independence="BUILDER_CANDIDATE_ONLY")
    (BASE / "provenance.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(dict(commit=actual, tag=TAG, files=len(files), provenance_sha256=digest(BASE / "provenance.json"))))
