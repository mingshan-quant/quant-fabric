"""Run only local unit contracts under OS-enforced network denial."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

B = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('upstream', 'runtime-paths'), default='upstream')
    args = parser.parse_args()
    script = 'offline_contracts.py' if args.suite == 'upstream' else 'test_runtime_path_probe.py'
    run = B / "test-results" / dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run.mkdir(parents=True, mode=0o700)
    home = run / "empty-home"
    home.mkdir(mode=0o700)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "HERMES_HOME": str(home / "hermes"),
           "TMPDIR": str(home), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
           "HERMES_DISABLE_LAZY_INSTALLS": "1", "QF_OFFLINE_CONTRACT_SANDBOX": "1"}
    if sys.platform == "darwin":
        policy = '(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath ' + json.dumps(str(run), ensure_ascii=False) + '))'
        prefix = ["/usr/bin/sandbox-exec", "-p", policy]
    elif sys.platform.startswith("linux") and shutil.which("unshare"):
        env["QF_PARENT_NETNS"] = os.readlink("/proc/self/ns/net")
        prefix = [shutil.which("unshare"), "--net", "--fork", "--"]
    else:
        raise SystemExit("No supported OS network isolation; refusing unsandboxed fallback")
    result = subprocess.run(prefix + [sys.executable, "-I", "-B", str(B / script)],
                            cwd=B, env=env, capture_output=True, text=True, timeout=60)
    (run / "stdout.txt").write_text(result.stdout)
    (run / "stderr.txt").write_text(result.stderr)
    print(result.stderr, end="")
    print(result.stdout, end="")
    print(json.dumps({"returncode": result.returncode, "result_directory": str(run)}))
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
