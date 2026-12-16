"""Build a Hub source release from a pinned Git commit and an existing release manifest."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
from runpy import run_path
import tarfile
from tempfile import TemporaryDirectory
import sys

from tools.repository_layout import GitSource, LayoutError, load_map


def _publisher_contract():
    root = Path(__file__).resolve().parents[1]
    paths = [root / folder / "qf_live_development.py"
             for folder in ("runtime/hub", "deploy/hub/bin")]
    # Bind the contract to exactly one file in this checkout or its restored view.
    source, = [path for path in paths if path.is_file()]
    publisher = run_path(str(source))
    return tuple(publisher[name] for name in ("HEX40", "HEX64", "MANIFEST", "MODULES", "PROFILE"))


HEX40, HEX64, MANIFEST, MODULES, PROFILE = _publisher_contract()


def _read_template(raw, pin):
    if sha256(raw).hexdigest() != pin:
        raise ValueError("Hub baseline manifest hash mismatch")
    template = json.loads(raw)
    if not isinstance(template, dict) or template.get("runtime_financial_profile_separate") is not True:
        raise ValueError("Hub baseline requires a separate financial profile")
    members = template.get("files")
    sources = template.get("component_sources")
    financial_source = template.get("source_commit")
    execution_source = template.get("execution_source_commit")
    if (not isinstance(members, dict) or not isinstance(sources, dict) or not sources
            or set(members) != set(sources) | {PROFILE} or PROFILE in sources
            or not isinstance(financial_source, str) or not HEX40.fullmatch(financial_source)
            or not isinstance(execution_source, str) or not HEX40.fullmatch(execution_source)
            or any(value != execution_source for value in sources.values())
            or template.get("live_prepare_profile_sha256") != members[PROFILE]
            or any(not isinstance(value, str) or not HEX64.fullmatch(value) for value in members.values())):
        raise ValueError("Hub baseline source or financial identity is incomplete")
    for name in sources:
        path = PurePosixPath(name)
        if (not path.parts or path.parts[0] not in MODULES or path.as_posix() != name
                or ".." in path.parts or "\\" in name):
            raise ValueError(f"Invalid Hub installation member: {name}")
    return template


def build(source, template_raw, template_pin, tag, output):
    """Write the original installer inputs and a separate Git provenance record."""
    template = _read_template(template_raw, template_pin)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", tag):
        raise ValueError("Invalid Hub release tag")
    output = Path(output)
    new_files = {PROFILE: template["files"][PROFILE]}
    origins = {}
    with TemporaryDirectory(prefix=".hub-source-", dir=output.parent) as staging:
        staged = Path(staging)
        with tarfile.open(staged / "source.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
            for member in sorted(template["component_sources"]):
                path, mode = source.position(member)
                data = source.read(member, max_bytes=1_048_576)
                if not data:
                    raise ValueError(f"Empty Hub source: {member}")
                checksum = sha256(data).hexdigest()
                info = tarfile.TarInfo(member)
                info.size = len(data)
                info.mode = int(mode, 8) & 0o777
                archive.addfile(info, BytesIO(data))
                new_files[member] = checksum
                origins[member] = {"git_path": path, "mode": mode, "sha256": checksum}
        manifest = dict(template, tag=tag, base_manifest_sha256=template_pin,
                        base_git_source=template["execution_source_commit"],
                        execution_source_commit=source.commit, files=new_files,
                        component_sources=dict.fromkeys(origins, source.commit))
        (staged / MANIFEST).write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n")
        (staged / "SOURCE_ORIGINS.json").write_text(json.dumps({
            "execution_source_commit": source.commit,
            "files": origins,
        }, sort_keys=True, separators=(",", ":")) + "\n")
        output.mkdir(mode=0o700)
        for name in ("source.tar", "SOURCE_ORIGINS.json", MANIFEST):
            (staged / name).rename(output / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--layout-map", type=Path)
    parser.add_argument("--baseline-manifest", type=Path, required=True)
    parser.add_argument("--baseline-manifest-sha256", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        rules = load_map(args.layout_map) if args.layout_map else ()
        build(GitSource(args.repo, args.source_commit, rules), args.baseline_manifest.read_bytes(),
              args.baseline_manifest_sha256, args.tag, args.out)
    except (LayoutError, ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
