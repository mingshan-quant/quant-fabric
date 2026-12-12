"""Baseline gate (path and claim-format check, not proof of effect).

A PR that changes a guarded module must carry a baseline claim in the right shape.

Guarded paths come from manifest entries with "baseline": true and the active
layout's directory guards. Such a PR must add or change at least one claim
file judge/baselines/*.json, or tools/repository_checks/baselines/*.json once the
checks move there (schema qf.baseline-claim.v0):

  kind "improvement": baseline (source + metrics) and candidate metrics measured
    on our own replay or backtest with fees, funding and slippage included. Passes
    when candidate net_return_after_costs beats the baseline by more than
    pass_line.min_net_gain (default 0) and max_drawdown is no worse.
  kind "equivalence": behaviour unchanged (move, refactor with identical
    replay output); needs data.method and evidence.
  kind "fix": a repair (recovery, compatibility, backup, wrong state) that need
    not raise profit; lists "tests", the regression tests this PR adds or changes
    under tests/ that fail on base and pass on head, plus evidence. The gate checks
    that each listed test is in this PR's diff; reviewers check it failed on base.

What this gate does NOT verify: that fix tests fail on base and pass on head, that
equivalence outputs match, or that improvement numbers come from the same inputs.
Substantive release stays with the independent reviewer rerunning from fixed
base/head. Its output says so in "verifies".
Exit 1 on any failure.
"""
import argparse, json, math, re, subprocess, sys
from pathlib import Path

# Both tree generations (DIRECTORY_MAP rule 1): judge/ now, tools/repository_checks/ after the move.
MANIFEST_PATHS = ("judge/path_manifest.json", "tools/repository_checks/path_manifest.json")
CLAIM_DIRS = ("judge/baselines/", "tools/repository_checks/baselines/")
COSTS = ("fees", "funding", "slippage")
FIX_TEST_PATH = re.compile(r"tests/(?:[A-Za-z0-9_-]+/)*test_[A-Za-z0-9_]+\.py")


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def guarded_prefixes(manifest, *, physical=False):
    prefixes = [entry["path"] for entry in manifest["entries"] if entry.get("baseline")]
    if physical:
        directories = manifest.get("physical_baseline_prefixes", [])
        if not isinstance(directories, list) or any(
            not isinstance(path, str) or re.fullmatch(r"(?:[A-Za-z0-9_-]+/)+", path) is None
            for path in directories
        ):
            raise ValueError("invalid physical baseline guard directories")
        prefixes.extend(directories)
    return prefixes


def is_guarded(path, prefixes):
    return any(path == p or path.startswith(p if p.endswith("/") else p + "/") for p in prefixes)


def check_claim(claim, changed=()):
    errs = []
    if claim.get("schema") != "qf.baseline-claim.v0":
        errs.append("schema must be qf.baseline-claim.v0")
    data = claim.get("data") or {}
    if not claim.get("evidence"):
        errs.append("evidence is required")
    kind = claim.get("kind")
    if kind == "fix":
        tests = claim.get("tests")
        if not isinstance(tests, list) or not tests:
            return errs + ["fix needs tests: regression tests that fail on base"]
        outside = [t for t in tests if not (isinstance(t, str) and FIX_TEST_PATH.fullmatch(t) and t in changed)]
        if outside:
            errs.append("fix tests must be test files changed in this PR: " + ", ".join(map(str, outside)))
        return errs
    if data.get("method") not in ("replay", "backtest"):
        errs.append("data.method must be replay or backtest")
    if kind == "equivalence":
        return errs
    if kind != "improvement":
        return errs + ["kind must be improvement, equivalence or fix"]
    if not claim.get("baseline", {}).get("source"):
        errs.append("baseline.source is required")
    missing = [c for c in COSTS if not (data.get("costs") or {}).get(c)]
    if missing:
        errs.append("costs not included: " + ", ".join(missing))
    try:
        b, c = claim["baseline"]["metrics"], claim["candidate"]["metrics"]
        nums = dict(b_ret=b["net_return_after_costs"], c_ret=c["net_return_after_costs"],
                    b_dd=b["max_drawdown"], c_dd=c["max_drawdown"],
                    need=(claim.get("pass_line") or {}).get("min_net_gain", 0))
        v = {k: float(x) for k, x in nums.items()}
        bad = sorted(k for k, x in v.items() if not math.isfinite(x))
        if bad:  # NaN compares false and Infinity always wins: neither proves anything
            raise ValueError("non-finite metrics: " + ", ".join(bad))
        if v["need"] < 0:
            errs.append("pass_line.min_net_gain must not be negative")
        gain = v["c_ret"] - v["b_ret"]
        if not math.isfinite(gain):  # finite inputs can still overflow when subtracted
            errs.append("net gain overflows to non-finite")
        if not gain > v["need"]:
            errs.append(f"net gain {gain:.6g} does not exceed pass line {v['need']:.6g}")
        if v["c_dd"] > v["b_dd"]:
            errs.append("candidate max_drawdown is worse than baseline")
    except (KeyError, TypeError, ValueError) as exc:
        errs.append(f"metrics incomplete: {exc}")
    return errs


def gate(root, base, head, manifest_paths=MANIFEST_PATHS):
    root = Path(root)
    prefixes, physical_base = set(), False
    found = False
    for rev in (base, head):  # union: a PR cannot lift its own guard by editing the manifest
        for manifest_path in manifest_paths:
            try:
                raw = git(root, "show", f"{rev}:{manifest_path}")
            except subprocess.CalledProcessError:
                continue
            physical = manifest_path == MANIFEST_PATHS[1]
            prefixes.update(guarded_prefixes(json.loads(raw), physical=physical))
            physical_base |= rev == base and physical
            found = True
    legacy_names = {}
    if physical_base:
        try:
            layout = json.loads(git(root, "show", f"{base}:deploy/layout_map.json"))
            if layout["schema"] != 1 or not layout["rules"]:
                raise ValueError("unsupported layout map")
            legacy_names = {rule["to"]: rule["from"] for rule in layout["rules"]}
            if len(legacy_names) != len(layout["rules"]) or any(
                src.endswith("/") or dst.endswith("/") for dst, src in legacy_names.items()
            ):
                raise ValueError("expected distinct Stage A file mappings")
        except (KeyError, TypeError, ValueError, AttributeError, subprocess.CalledProcessError):
            return dict(schema="qf.baseline-gate.v0", ok=False,
                        error="valid Stage A file map required at base")
    # --no-renames keeps the guarded deletion visible during the transition.
    changed = [f for f in git(root, "diff", "--no-renames", "--name-only", f"{base}...{head}").split("\n") if f]
    touched = sorted(f for f in changed if is_guarded(f, prefixes) or is_guarded(legacy_names.get(f, f), prefixes))
    claims = sorted(f for f in changed if f.startswith(CLAIM_DIRS) and f.endswith(".json"))
    result = dict(schema="qf.baseline-gate.v0", verifies="paths_and_claim_format_only",
                  guarded_changes=touched, claims={}, ok=True)
    if not found:  # no manifest means no guard list: fail closed rather than pass everything
        result.update(ok=False, error="path manifest not found at base or head: " + ", ".join(manifest_paths))
        return result
    if not touched:
        return result
    live_claims = [f for f in claims if git(root, "ls-tree", "--name-only", head, f).strip()]
    in_head = {f for f in changed if git(root, "ls-tree", "--name-only", head, f).strip()}
    if not live_claims:
        result.update(ok=False, error="guarded paths changed without a claim in " + " or ".join(CLAIM_DIRS))
        return result
    for f in live_claims:
        try:
            errs = check_claim(json.loads(git(root, "show", f"{head}:{f}")), in_head)
        except json.JSONDecodeError as exc:
            errs = [f"invalid JSON: {exc}"]
        result["claims"][f] = errs
        if errs:
            result["ok"] = False
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    a = ap.parse_args()
    r = gate(a.root, a.base, a.head)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
